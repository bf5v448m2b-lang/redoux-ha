"""Catalogues de traduction : liste des phrases françaises, contrôle, assemblage (outil de développement).

  langues.py extraire SORTIE            phrases du code et de `translations/fr.json`, une par ligne : « numéro<TAB>texte »
  langues.py assembler LANGUE FICHIER   traductions (mêmes numéros) -> `textes/<langue>.json` et `translations/<langue>.json`
  langues.py verifier LANGUE FICHIER    contrôle un fichier de traductions, sans rien écrire
  langues.py corriger LANGUE FICHIER    ajoute ou remplace des traductions : JSON {phrase française: traduction}
  langues.py controler                  chaque langue a toutes les phrases, avec les mêmes parties variables

`assembler` écrit aussi les dessins traduits (`<dossier>/<langue>/*.svg`). Dans les fichiers de travail, un retour à la ligne s'écrit « \\n ». `outils/langues_en_plus.txt` ajoute des phrases que la lecture du
code ne trouve pas ; `outils/langues_sans.txt` retire celles que personne ne voit (journal technique).
"""
import ast
import html
import importlib.util
import itertools
import json
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
COMPOSANT = next(p.parent for p in sorted((RACINE / "custom_components").glob("*/manifest.json")))
_spec = importlib.util.spec_from_file_location("langues_pur", COMPOSANT / "langues.py")
pur = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pur)

SPECIF = re.compile(r"%(?:\(\w+\))?[-+0#]*\d*(?:\.\d+)?[sdfgi]")
FRANCAIS = re.compile(r"[à-ÿÀ-Ý]|[a-zA-Z']{2,}[ ,:;]+[a-zA-Z«'({]")
TITRE = re.compile(r"[A-Z][a-zà-ÿ]{2,}(?:-[a-zà-ÿ]+)*")        # un seul mot avec une majuscule : le titre d'une page ou d'une carte
JOURNAUX = {"debug", "info", "warning", "error", "exception", "critical"}
NOMS = json.loads((RACINE / "outils" / "langues_noms.json").read_text(encoding="utf-8"))


def lignes_de(nom):
    f = RACINE / "outils" / nom
    return [x.replace("\\n", "\n") for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []


def _docs(arbre):
    return {id(n.body[0].value) for n in ast.walk(arbre) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}


def _ignores(arbre):
    """Constantes jamais affichées : documentation, journal technique, erreurs de programmation."""
    res = _docs(arbre)
    for n in ast.walk(arbre):
        appel = isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in JOURNAUX
        erreur = isinstance(n, ast.Raise) and not (isinstance(n.exc, ast.Call) and getattr(n.exc.func, "id", "").endswith("ValidationError"))
        if appel or erreur:
            res |= {id(x) for x in ast.walk(n) if isinstance(x, ast.Constant)}
    return res


CHOIX_MAX = 3                          # au-delà, une phrase aurait trop de variantes : ses morceaux sont traduits séparément
HEURE = re.compile(r"%-?[HMYmdSj]")


def trous(texte):
    """Modèle « %s » ou date « %d/%m » du code -> même texte, chaque partie variable remplacée par un trou."""
    if re.search(r"%-?[HMYm]", texte):
        return HEURE.sub("\ue000", texte)
    return SPECIF.sub("\ue000", texte.replace("%%", "\ue002")).replace("\ue002", "%")


def cles_de(texte):
    """Clés du catalogue pour un texte du code, trous compris (mêmes coupes que `langues.Traducteur`)."""
    litteraux = []

    def valeur(m):
        litteraux.extend([x[1] for x in pur._LITTERAL.findall(m.group(0))])
        return "\ue000"
    texte = pur._VALEUR_JINJA.sub(valeur, texte)
    for oui, m in pur.morceaux(texte):
        if not oui:
            if m.startswith("{%"):
                litteraux.extend([x[1] for x in pur._LITTERAL.findall(m)])
            continue
        corps = re.sub("\ue000+", "\ue000", pur.separer(m)[1])
        for i in range(corps.count("\ue000")):
            corps = corps.replace("\ue000", "{%d}" % i, 1)
        if re.search(r"[^\W\d_]{2,}", re.sub(r"\{\d+\}", "", corps)):
            if "{%" not in corps:
                yield corps
    for x in litteraux:
        x = pur.separer(x)[1]
        if re.search(r"[ A-ZÀ-Ý]|[à-ÿ]", x) and re.search(r"[^\W\d_]{2,}", x) and "\ue000" not in x and "%" not in x:
            yield x


class Lecteur(ast.NodeVisitor):
    """Textes d'un fichier : constantes, modèles « … » % valeurs, sommes « … » + valeur + « … », textes f"…"."""

    def __init__(self, arbre):
        self.ignores, self.textes = _ignores(arbre), []
        # Constantes nommées, employées plus loin comme modèles : « TEXTE % valeurs ».
        noms = {n.left.id for n in ast.walk(arbre) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Name)}
        self.modeles = {id(x) for n in ast.walk(arbre) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in noms for t in n.targets)
                        for x in ast.walk(n.value) if isinstance(x, ast.Constant)}

    def composer(self, n, restes):
        """Suite de morceaux d'une expression, ou None si elle ne contient pas directement de texte : une chaîne, un trou (None), ou un
        choix (condition, morceaux si vrai, morceaux si faux). `restes` reçoit les parties variables à visiter à leur tour."""
        if isinstance(n, ast.Constant):
            return [n.value] if isinstance(n.value, str) and id(n) not in self.ignores else None
        if isinstance(n, ast.JoinedStr):
            res = []
            for v in n.values:
                res += [v.value] if isinstance(v, ast.Constant) else self.partie(v.value, restes)
            return res
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
            dedans = []
            gauche = self.composer(n.left, dedans)
            if gauche is not None:
                restes.extend(dedans)
                valeurs = n.right.elts if isinstance(n.right, ast.Tuple) else [n.right]
                res = []
                for m in gauche:
                    morceaux = trous(m).split("\ue000") if isinstance(m, str) else [m]
                    for i, x in enumerate(morceaux):
                        res += ([None] if i else []) + [x]
                # Chaque trou du modèle reçoit sa valeur, si leur nombre correspond.
                if res.count(None) == len(valeurs) and not isinstance(n.right, ast.Dict):
                    suite = iter(valeurs)
                    return [y for x in res for y in (self.partie(next(suite), restes) if x is None else [x])]
                restes.append(n.right)
                return res
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            essais = [self.composer(cote, []) for cote in (n.left, n.right)]
            if any([t is not None for t in essais]):
                return self.partie(n.left, restes) + self.partie(n.right, restes)
        return None

    def partie(self, n, restes):
        """Morceaux d'une valeur mise dans une phrase : un texte, un choix entre deux textes, sinon un trou."""
        if isinstance(n, ast.IfExp):
            choix = [self.composer(x, []) for x in (n.body, n.orelse)]
            if None not in choix:
                return [(ast.dump(n.test), self.composer(n.body, restes), self.composer(n.orelse, restes))]
        if isinstance(n, (ast.BinOp, ast.JoinedStr)) or isinstance(n, ast.Constant) and isinstance(n.value, str):
            res = self.composer(n, restes)
            if res is not None:
                return res
        restes.append(n)
        return [None]

    @staticmethod
    def conditions(morceaux):
        return {t for m in morceaux if isinstance(m, tuple) for t in {m[0]} | Lecteur.conditions(m[1]) | Lecteur.conditions(m[2])}

    @staticmethod
    def rendre(morceaux, choix):
        """Texte d'une suite de morceaux ; un choix non fixé reste un trou."""
        return "".join(["\ue000" if m is None or isinstance(m, tuple) and m[0] not in choix else m if isinstance(m, str)
                        else Lecteur.rendre(m[1] if choix[m[0]] else m[2], choix) for m in morceaux])

    def visit(self, n):
        restes = []
        morceaux = self.composer(n, restes)
        if morceaux is None:
            return self.generic_visit(n)
        tests = sorted(self.conditions(morceaux))
        if len(tests) <= CHOIX_MAX:                  # une phrase entière par cas : « 1 tête trouvée », « 2 têtes trouvées »
            cas = [dict(zip(tests, c)) for c in itertools.product((True, False), repeat=len(tests))]
        else:
            cas = [{}]
            for m in morceaux:
                if isinstance(m, tuple):
                    self.textes += [self.rendre(x, {}) for x in m[1:]]
        for c in cas:
            texte = self.rendre(morceaux, c)
            if id(n) in self.modeles or re.search(r"%(?:\(\w+\))?(?:\.\d+)?[sd](?![a-zà-ÿ])", texte) or isinstance(n, ast.Constant) and re.search(r"%[HMYm]", texte):
                texte = trous(texte)
            self.textes.append(texte)
        for reste in restes:
            self.visit(reste)


def du_code():
    """{phrase: fichier} de tout ce que le code peut afficher."""
    vues, exclues = {}, set(lignes_de("langues_sans.txt"))
    for f in sorted(COMPOSANT.rglob("*.py")):
        if f.name in ("langues.py", "modes_calendrier.py"):
            continue
        arbre = ast.parse(f.read_text(encoding="utf-8"))
        lecteur = Lecteur(arbre)
        lecteur.visit(arbre)
        for texte in lecteur.textes:
            if TITRE.fullmatch(texte) or FRANCAIS.search(texte.replace("\ue000", " ")) and not re.fullmatch(r"[a-z_]+:[a-z0-9-]+", texte):
                for c in cles_de(texte):
                    vues.setdefault(c, f.name)
    for c in lignes_de("langues_en_plus.txt"):
        vues.setdefault(c, "en_plus")
    return {c: v for c, v in vues.items() if c not in exclues and c not in (NOMS["fr"], NOMS.get("manifest"))}


def feuilles(arbre, chemin=()):
    for cle, v in arbre.items():
        if isinstance(v, dict):
            yield from feuilles(v, chemin + (cle,))
        else:
            yield chemin + (cle,), v


def interface():
    """Textes de l'interface en français, sans le nom de l'intégration (il vient de `langues_noms.json`)."""
    return {c: v for c, v in json.loads((COMPOSANT / "translations" / "fr.json").read_text(encoding="utf-8")).items() if c != "title"}


def toutes():
    """Toutes les phrases à traduire, sans doublon, dans un ordre stable : {phrase: origine}. L'interface, le code, puis les dessins."""
    vues = {}
    for _chemin, v in feuilles(interface()):
        vues.setdefault(v, "interface")
    for c in du_code():
        vues.setdefault(c, "code")
    for source in dessins():
        for _debut, _fin, texte in textes_dessin(source.read_text(encoding="utf-8")):
            vues.setdefault(texte, "dessins")
    return vues


# ---------------------------------------------------------------------- dessins (SVG)
TEXTE_SVG = re.compile(r"<(text|title|desc)\b([^>]*)>([^<]*)</\1>")
ETROITS, LARGES = set("iljtfrI.,;:'’!|()[] "), set("mwMWOQGD@%")


def dessins():
    return sorted((COMPOSANT / "schemas").glob("*.svg")) + sorted((RACINE / "docs" / "images").glob("*.svg"))


def textes_dessin(svg):
    """[(début, fin, texte)] des textes d'un dessin qui contiennent un mot."""
    return [(m.start(3), m.end(3), html.unescape(m.group(3))) for m in TEXTE_SVG.finditer(svg)
            if re.search(r"[^\W\d_]{2,}|\d h\b", m.group(3))]


def largeur(texte, taille, gras=False):
    """Largeur estimée d'un texte sans empattement, en unités du dessin."""
    n = sum([0.31 if c in ETROITS else 0.86 if c in LARGES else 0.68 if c.isupper() else 0.55 for c in texte])
    return n * taille * (1.06 if gras else 1)


def _attribut(attributs, nom, defaut=None):
    m = re.search(r'(?<![\w-])%s="([^"]*)"' % nom, attributs)
    return m.group(1) if m else defaut


def _etendue(attributs, texte):
    x, taille = float(_attribut(attributs, "x", 0)), float(_attribut(attributs, "font-size", 13))
    l, ancre = largeur(texte, taille, _attribut(attributs, "font-weight") == "bold"), _attribut(attributs, "text-anchor", "start")
    return (x - l / 2, x + l / 2) if ancre == "middle" else (x - l, x) if ancre == "end" else (x, x + l)


def place(svg, attributs, autres):
    """Largeur disponible : la plus petite case qui contient le texte, sans toucher ses voisins de la même ligne."""
    x, y = float(_attribut(attributs, "x", 0)), float(_attribut(attributs, "y", 0))
    cadre = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    gauche, droite = 6, cadre[2] - 6
    for m in re.finditer(r"<rect\b([^>]*)>", svg):
        try:
            rx, ry, rl, rh = [float(_attribut(m.group(1), n, 0)) for n in ("x", "y", "width", "height")]
        except ValueError:
            continue
        if rx <= x <= rx + rl and ry <= y <= ry + rh and rl >= 40 and rl < droite - gauche:
            gauche, droite = rx + 5, rx + rl - 5
        elif rl >= 20 and rx > x and ry <= y - 4 <= ry + rh:                # une case à droite, sur la même ligne
            droite = min(droite, rx - 5)
    # Pictogrammes : groupes centrés de 48 unités, et pastilles numérotées.
    obstacles = [(float(gx), float(gy), 24 * float(e or 1)) for gx, gy, e in re.findall(
        r'<g transform="translate\(([\d.]+)[ ,]([\d.]+)\)(?: scale\(([\d.]+)\))?"', svg)]
    obstacles += [(float(cx), float(cy), float(r)) for cx, cy, r in re.findall(r'<circle\b[^>]*?cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', svg)
                  if float(r) >= 10]
    autres = autres + [(ox - r, ox + r) for ox, oy, r in obstacles if abs(oy - (y - 5)) < r + 4 and abs(ox - x) > r]
    for g, d in autres:
        if d <= x:
            gauche = max(gauche, d + 5)
        elif g >= x:
            droite = min(droite, g - 5)
    ancre = _attribut(attributs, "text-anchor", "start")
    return 2 * min(x - gauche, droite - x) if ancre == "middle" else x - gauche if ancre == "end" else droite - x


# Initiales des jours, du lundi au dimanche, là où un dessin les écrit une par une.
INITIALES = {"en": "MTWTFSS", "de": "MDMDFSS", "nl": "MDWDVZZ", "it": "LMMGVSD", "es": "LMXJVSD", "pl": "PWŚCPSN"}


def traduire_dessin(svg, trad, nom="", langue=None):
    """Dessin traduit : un texte trop long pour sa case est écrit un peu plus petit. Renvoie (dessin, textes à raccourcir)."""
    textes, serres = [], []
    for m in TEXTE_SVG.finditer(svg):
        texte = html.unescape(m.group(3))
        textes.append([m, texte, trad.get(texte, texte)])

    jours = [m.start() for m in TEXTE_SVG.finditer(svg) if m.group(1) == "text" and re.fullmatch(r"[LMJVSD]", m.group(3))]

    def remplacer(m):
        if m.start() in jours and langue in INITIALES:
            return "<text%s>%s</text>" % (m.group(2), INITIALES[langue][jours.index(m.start()) % 7])
        texte = html.unescape(m.group(3))
        neuf, attributs = trad.get(texte, texte), m.group(2)
        if langue == "en" and texte not in trad:     # « 28,0 » et « 1,2 m » : le point décimal
            neuf = pur._VIRGULE.sub(".", neuf)
        if m.group(1) == "text" and neuf != texte and "transform" not in attributs:
            y = float(_attribut(attributs, "y", 0))
            voisins = [_etendue(a.group(2), t) for a, _t, t in textes if a.group(1) == "text" and a.start() != m.start()
                       and abs(float(_attribut(a.group(2), "y", 0)) - y) < 8]
            taille, gras = float(_attribut(attributs, "font-size", 13)), _attribut(attributs, "font-weight") == "bold"
            # Le texte français tient : la place vaut au moins la sienne.
            libre, besoin = max(place(svg, attributs, voisins), largeur(texte, taille, gras)), largeur(neuf, taille, gras)
            if besoin > libre:
                voulue = max(taille * libre / besoin, 9, taille * 0.72)
                attributs = re.sub(r'font-size="[^"]*"', 'font-size="%g"' % round(voulue, 1), attributs)
                if largeur(neuf, voulue, gras) > libre * 1.06:
                    serres.append("%s : « %s » (%d caractères, place pour %d)" % (nom, neuf, len(neuf), int(len(neuf) * libre / largeur(neuf, voulue, gras))))
        return "<%s%s>%s</%s>" % (m.group(1), attributs, html.escape(neuf, quote=False), m.group(1))
    return TEXTE_SVG.sub(remplacer, svg), serres


def marques(texte):
    """Ce qu'une traduction doit garder : parties variables, gras, liens, retours à la ligne."""
    return (sorted(re.findall(r"\{[^{}]*\}", texte)), texte.count("**"), len(re.findall(r"\]\(", texte)), texte.count("\n"))


def lire(fichier):
    res = {}
    for ligne in Path(fichier).read_text(encoding="utf-8").splitlines():
        if "\t" in ligne:
            n, t = ligne.split("\t", 1)
            if n.strip().isdigit():
                res[int(n)] = t.replace("\\n", "\n")
    return res


def reconstruire(arbre, trad):
    """Interface traduite ; une phrase sans traduction n'est pas écrite (Home Assistant affiche alors l'anglais)."""
    res = {c: reconstruire(v, trad) if isinstance(v, dict) else trad.get(v) for c, v in arbre.items()}
    return {c: v for c, v in res.items() if v is not None and v != {}}


PAGES = {"FONCTIONNEMENT": "HOW_IT_WORKS", "GUIDE_EAU": "GUIDE_WATER", "GUIDE_ELECTRIQUE": "GUIDE_ELECTRIC", "GUIDE_PAC": "GUIDE_HEAT_PUMP",
         "MATERIEL_EAU": "WATER_HARDWARE", "POURQUOI": "WHY", "UTILISATION": "DAILY_USE", "VOLETS": "SHUTTERS"}


def liens(texte, langue):
    """Les liens vers la documentation mènent à la page de la même langue (l'ancre, elle, est retirée : les titres ont changé)."""
    return re.sub(r"(/blob/main/docs/)([A-Z_]+)\.md(#[^)\s]*)?", lambda m: "%s%s/%s.md" % (
        m.group(1), langue, PAGES.get(m.group(2), m.group(2))), texte)


def _html(texte):
    """L'inverse de `sans_html`, pour relire `en.json` : son titre en gras redevient un texte repliable."""
    suite = re.search(r"((?:\{\w+\})*)$", texte).group(1)
    corps = re.sub(r"\*\*([^*]+)\*\*", r"'<details><summary>'\1'</summary>'", texte[:len(texte) - len(suite)], count=1)
    return corps + "\n\n'</details>'" + suite


def connues(langue):
    """{phrase française: traduction} de tout ce qui est déjà traduit : interface, code, dessins."""
    res = {}
    textes, ecran, images = (COMPOSANT / "textes" / (langue + ".json"), COMPOSANT / "translations" / (langue + ".json"),
                             RACINE / "outils" / "langues_dessins" / (langue + ".json"))
    for f in (images, textes):
        if f.exists():
            res.update(json.loads(f.read_text(encoding="utf-8")))
    if ecran.exists():
        lues = dict(feuilles(json.loads(ecran.read_text(encoding="utf-8"))))
        res.update({v: lues[c] for c, v in feuilles(interface()) if c in lues and (langue != "en" or sans_html(v) == v)})
        res.update({v: _html(lues[c]) for c, v in feuilles(interface()) if c in lues and langue == "en" and sans_html(v) != v})
    return res


def sans_html(texte):
    """Texte repliable -> titre en gras. Le contrôle de Home Assistant (hassfest) refuse le HTML dans `en.json`, et seulement là."""
    texte = re.sub(r"'<details><summary>'(.*?)'</summary>'", r"**\1**", texte)
    return re.sub(r"\n*'</details>'", "", texte)


def ecrire_langue(langue, trad):
    """Écrit les catalogues, l'interface et les dessins d'une langue depuis {français: traduction}. Renvoie les étiquettes trop longues."""
    code, sources = du_code(), toutes()
    ecrire(COMPOSANT / "textes" / (langue + ".json"), dict({NOMS["fr"]: NOMS[langue]}, **{c: trad[c] for c in code if c in trad}))
    arbre = reconstruire(interface(), {k: sans_html(v) for k, v in trad.items()} if langue == "en" else trad)
    ecrire(COMPOSANT / "translations" / (langue + ".json"), dict({"title": NOMS[langue]}, **arbre))
    images = {t: trad[t] for f in dessins() for _a, _b, t in textes_dessin(f.read_text(encoding="utf-8")) if t in trad}
    ecrire(RACINE / "outils" / "langues_dessins" / (langue + ".json"), images)
    serres = []
    for source in dessins():
        neuf, longs = traduire_dessin(source.read_text(encoding="utf-8"), images, source.name, langue)
        serres += longs
        cible = source.parent / langue / source.name
        cible.parent.mkdir(exist_ok=True)
        cible.write_text(neuf, encoding="utf-8")
    absentes = [c for c in sources if c not in trad]
    print("%s : %d phrases, %d dessins%s" % (langue, len(sources) - len(absentes), len(dessins()), ", %d absentes" % len(absentes) if absentes else ""))
    print("\n".join(["  trop long, " + x for x in serres] + ["  absente : " + x[:150] for x in absentes[:20]]))
    return serres


def assembler(langue, *fichiers, essai=False):
    """Fichiers « numéro<TAB>traduction » d'une extraction complète."""
    lues, manque = {}, []
    for f in fichiers:
        lues.update(lire(f))
    trad = {}
    for i, source in enumerate(toutes()):
        if i not in lues:
            manque.append((i, "absente", source))
        elif marques(source) != marques(lues[i]):
            manque.append((i, "marques", source + "  =>  " + lues[i]))
        else:
            trad[source] = liens(lues[i], langue)
    if manque:
        for m in manque[:60]:
            print("%d %s : %s" % (m[0], m[1], m[2].replace("\n", "\\n")[:400]))
        sys.exit("%d phrases à revoir" % len(manque))
    if essai:
        serres = [x for source in dessins() for x in traduire_dessin(source.read_text(encoding="utf-8"), trad, source.name)[1]]
        print("\n".join(["trop long, " + x for x in serres]) or "Fichier complet")
        return
    ecrire_langue(langue, trad)


def corriger(langue, fichier):
    """Ajoute ou remplace des traductions : fichier JSON {phrase française: traduction}."""
    neuves = json.loads(Path(fichier).read_text(encoding="utf-8"))
    fautes = [c for c, v in neuves.items() if marques(c) != marques(v)]
    for c in fautes:
        print("marques : %s  =>  %s" % (c[:200], neuves[c][:200]))
    ecrire_langue(langue, dict(connues(langue), **{c: liens(v, langue) for c, v in neuves.items() if c not in fautes}))


def ecrire(chemin, donnees):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def controler():
    """Liste des défauts : phrases sans traduction, ou dont les parties variables ont changé."""
    defauts, code, fr = [], du_code(), dict(feuilles(interface()))
    for langue in pur.LANGUES:
        textes = json.loads((COMPOSANT / "textes" / (langue + ".json")).read_text(encoding="utf-8"))
        ecran = dict(feuilles(json.loads((COMPOSANT / "translations" / (langue + ".json")).read_text(encoding="utf-8"))))
        defauts += ["%s, code : %s" % (langue, c) for c in code if c not in textes or marques(c) != marques(textes[c])]
        defauts += ["%s, en trop : %s" % (langue, c) for c in textes if c not in code and c != NOMS["fr"]]
        defauts += ["%s, interface : %s" % (langue, ".".join(c)) for c, v in fr.items()
                    if c != ("title",) and (c not in ecran or marques(sans_html(v) if langue == "en" else v) != marques(ecran[c]))]
        defauts += ["%s, clé inconnue : %s" % (langue, ".".join(c)) for c in ecran if c not in fr and c != ("title",)]
    return defauts


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "controler"
    if action == "extraire":
        liste, sortie, section = toutes(), [], None
        for i, (t, origine) in enumerate(liste.items()):
            if origine != section:
                section = origine
                sortie.append("# %s\n" % section)
            sortie.append("%d\t%s\n" % (i, t.replace("\n", "\\n")))
        Path(sys.argv[2]).write_text("".join(sortie), encoding="utf-8")
        print("%d phrases, %d caractères" % (len(liste), sum(map(len, liste))))
    elif action in ("assembler", "verifier"):
        assembler(*sys.argv[2:], essai=action == "verifier")
    elif action == "corriger":
        corriger(*sys.argv[2:])
    else:
        problemes = controler()
        print("\n".join(problemes[:80]) or "Traductions complètes")
        sys.exit(1 if problemes else 0)
