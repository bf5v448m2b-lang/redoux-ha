"""Langues : les phrases du code sont écrites en français, et traduites au moment d'être affichées (module pur).

`textes/<langue>.json` associe à chaque phrase française sa traduction ; les parties variables y sont notées {0}, {1}… Une phrase
déjà composée (« Pluie annoncée vers 21 h : … ») retrouve son modèle, puis ses parties variables sont traduites à leur tour.
Ce qui n'est pas dans le catalogue reste en français. En français, rien n'est modifié. Les décisions ne lisent jamais un texte traduit.
Fichier identique dans Redoux et dans À la fraîche ; `outils/langues.py` prépare et contrôle les catalogues.
"""
import json
import logging
import re
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

DOSSIER = Path(__file__).parent / "textes"
SOURCE, SECOURS = "fr", "en"
LANGUES = ("en", "de", "nl", "it", "es", "pl")
MAX_CACHE, MAX_MANQUES, PROFONDEUR = 3000, 2000, 5
# Champs d'une page qui portent du texte ; les autres sont des identifiants ou des réglages.
CHAMPS_PAGE = frozenset({"title", "content", "heading", "name", "label", "subtitle", "text", "primary", "secondary", "action_name"})

_TROU = re.compile(r"\{(\d+)\}")
_VALEUR_JINJA = re.compile(r"\{\{.*?\}\}")
_COUPE = re.compile(r"(\{%.*?%\}|</?[a-zA-Z][^<>]*>)")
_PREFIXE = re.compile(r"^(?:\s*(?:[-*•✓✗–🔴🟠🟡🟢⚪→⚠️]+|#{1,6}|\d{1,2}\.|>|(?:[0-9]{2}/[0-9]{2} )?[0-9]{2}:[0-9]{2}(?: ·)?)\s+)+|^\s+")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]*/)([\w-]+\.svg)([^)]*)\)")
_LITTERAL = re.compile(r"""(["'])((?:(?!\1)[^{}])*)\1""")          # texte entre guillemets ou apostrophes dans une balise
_BALISE_LONGUE = re.compile(r"\{%[^%]*\n.*?%\}", re.S)
_MOT = re.compile(r"[^\W\d_]{3,}")
_PHRASE = re.compile(r"(?<=[.!?:;])\s+")
_A_HEURE = re.compile(r"(?:hier |demain )?à \{0\}")                # ces modèles très courts n'acceptent qu'une heure
_PLUSIEURS = re.compile(r"[.!?]\s+[^\W_a-zà-ÿ]")          # fin d'une phrase, puis début d'une autre
_DATE = re.compile(r"\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|janvier|février|mars|avril|mai|juin|juillet|août|"
                   r"septembre|octobre|novembre|décembre)\b", re.I)
_HEURE = re.compile(r"(?<![\d,.])(\d{1,2}) h (\d{2})(?!\d)")
_HEURE_RONDE = re.compile(r"(\d{1,2}) h")
_VIRGULE = re.compile(r"(?<=\d),(?=\d)")
_LETTRE = re.compile(r"[^\W\d_]")
_TETE = re.compile(r"\(tête (\d+)\)")
# Parties variables qui reçoivent une durée (« 3 h 20 »), jamais une heure : elle s'écrit « 3 h 20 min » dans toutes les langues.
_DUREE = re.compile(r"\{(\d+)\} de marche|(?:longue marche|sans arrêt depuis|de Claude depuis|du relais en|fois en) \{(\d+)\}")
_GUILLEMETS = re.compile(r"« ([^«»]*) »")
GUILLEMETS = {"en": "“\\1”", "de": "„\\1“", "nl": "“\\1”", "it": "«\\1»", "es": "«\\1»", "pl": "„\\1”"}
# « à une heure » : l'article change devant 1 h (« alle 21:15 », mais « all'1:15 » ; « a las 21:15 », mais « a la 1:15 »).
ACCORDS = {"it": ((re.compile(r"\b([Dd]?[Aa]ll|[DdNn]ell|[Ss]ull)e (?=1:\d\d\b)"), r"\1'"), (re.compile(r"\b(?:le|Le) (?=1:\d\d\b)"), "l'")),
           "es": ((re.compile(r"\b([Ll]a)s (?=1:\d\d\b)"), r"\1 "),)}


def choisir(langue):
    """Langue des textes pour une langue de Home Assistant (« de-CH » -> « de ») : l'anglais si elle n'est pas traduite."""
    court = str(langue or SOURCE).replace("_", "-").split("-")[0].lower()
    return court if court == SOURCE or court in LANGUES else SECOURS


def separer(texte):
    """(début, corps, fin) : puces, titres et espaces ne font pas partie de la phrase."""
    m = _PREFIXE.match(texte)
    debut = m.group(0) if m else ""
    corps = texte[len(debut):]
    net = corps.rstrip()
    return debut, net, corps[len(net):]


def morceaux(texte):
    """[(traduisible, morceau)] d'un texte sans valeur Jinja : lignes, balises, conditions Jinja et cellules de tableau séparées."""
    sortie = []
    for i, ligne in enumerate(texte.split("\n")):
        if i:
            sortie.append((False, "\n"))
        for bout in _COUPE.split(ligne):
            if _COUPE.fullmatch(bout):
                sortie.append((False, bout))
            elif bout.lstrip().startswith("|") or bout.rstrip().endswith("|"):
                for j, cellule in enumerate(re.split(r"(\|)", bout)):
                    sortie.append((j % 2 == 0, cellule))
            elif bout:
                sortie.append((True, bout))
    return sortie


class Traducteur:
    """Traduit une phrase composée d'après un catalogue {modèle français: modèle traduit}. Sans catalogue : texte inchangé."""

    def __init__(self, langue=SOURCE, catalogue=None):
        self.langue, self.actif, self.catalogue = langue, bool(catalogue), catalogue or {}
        self.exact, self.par_mot, self.sans_mot = {}, {}, []
        self.manques, self._cache = {}, {}
        self.exact_tete = self.catalogue.get("{0} (tête {1})")
        for source, cible in (catalogue or {}).items():
            if _TROU.search(source):
                self._ajouter(source, cible)
            else:
                self.exact[source] = cible

    def _ajouter(self, source, cible):
        parts, motif, libres, precedent = _TROU.split(source), "", [], ""
        for i, part in enumerate(parts):
            if i % 2:
                suite = parts[i + 1]
                libres.append(not (precedent.endswith("« ") and suite.startswith(" »")))    # un nom entre guillemets reste tel quel
                motif += "(.*?)"
            else:
                motif += re.escape(part)
                precedent = part
        if _A_HEURE.fullmatch(source):
            motif = motif.replace("(.*?)", "(\\d.*?)")
        # Mot le plus long du modèle, hors mots collés à une partie variable : il évite d'essayer tous les modèles.
        mots = _MOT.findall(re.sub(r"[^\W\d_]*\{\d+\}[^\W\d_]*", " ", source))
        durees = {int(a or b) for a, b in _DUREE.findall(source)}
        libres = [None if int(n) in durees else x for n, x in zip(parts[1::2], libres)]
        # `seule` : un modèle sans « : » (« Radiateur {0} du {1} ») ne prend pas ce qui suit un « : ».
        entree = (sum(map(len, parts[::2])), re.compile(motif), [int(n) for n in parts[1::2]], libres, cible, " : " not in source)
        liste = self.par_mot.setdefault(max(mots, key=len), []) if mots else self.sans_mot
        liste.append(entree)
        liste.sort(key=lambda e: -e[0])

    # ------------------------------------------------------------------ une phrase
    def _modele(self, texte, large=False):
        """(précision, parties variables, traduction) du modèle le plus précis qui correspond, ou None. Une partie variable n'avale
        pas la phrase suivante, sauf en dernier recours (`large`)."""
        candidats = list(self.sans_mot)
        for mot in set(_MOT.findall(texte)):
            candidats += self.par_mot.get(mot, ())
        for precision, motif, trous, libres, cible, seule in sorted(candidats, key=lambda e: -e[0]):
            m = motif.fullmatch(texte)
            if m and (large or not any([o and (_PLUSIEURS.search(v) or seule and " : " in v) for o, v in zip(libres, m.groups())])):
                return precision, list(zip(trous, libres, m.groups())), cible
        return None

    def _nom(self, nom):
        """Un nom choisi par la personne reste tel quel ; seul le « (tête 2) » ajouté par le code est traduit."""
        modele = self.exact_tete
        return _TETE.sub(lambda m: modele.replace("{0}", "").strip().replace("{1}", m.group(1)), nom) if modele else nom

    def _remplir(self, parties, cible, profondeur):
        valeurs = {}
        for trou, libre, valeur in parties:
            valeurs[trou] = self._phrase(valeur, profondeur + 1) if libre else self._nom(valeur) if libre is False \
                else re.sub(r"^(\d+ h \d{2})$", r"\1 min", valeur)
        return _TROU.sub(lambda t: valeurs.get(int(t.group(1)), ""), cible)

    def _direct(self, texte, profondeur, large=False):
        """Phrase entière du catalogue. Le code ajoute parfois une majuscule ou un point : la traduction les reçoit aussi. Entre
        plusieurs modèles, le plus précis gagne."""
        meilleur = None
        for minuscule in (False, True):
            for point in (False, True):
                if minuscule and not texte[:1].isupper() or point and not texte.endswith("."):
                    continue
                net = texte[:-1] if point else texte
                net = net[:1].lower() + net[1:] if minuscule else net
                if net in self.exact:
                    meilleur = (None, (), self.exact[net], minuscule, point)
                    break
                trouve = self._modele(net, large)
                if trouve and (meilleur is None or trouve[0] > meilleur[0]):
                    meilleur = trouve + (minuscule, point)
            if meilleur and meilleur[0] is None:
                break
        if meilleur is None:
            return None
        _precision, parties, cible, minuscule, point = meilleur
        rendu = self._remplir(parties, cible, profondeur) if parties else cible
        return (rendu[:1].upper() + rendu[1:] if minuscule else rendu) + ("." if point else "")

    def _phrase(self, texte, profondeur=0):
        """Une ligne sans balise : entière, sinon phrase par phrase, sinon seulement les nombres, les heures et les jours."""
        debut, corps, fin = separer(texte)
        if not corps or profondeur > PROFONDEUR:
            return texte
        trouve = self._direct(corps, profondeur)
        if trouve is None:
            trouve = self._suite(corps, profondeur) or self._direct(corps, profondeur, True)
        return debut + (self._reste(corps, profondeur) if trouve is None else trouve) + fin

    def _suite(self, texte, profondeur):
        """Plusieurs phrases à la suite : la plus longue connue d'abord."""
        if " | " in texte:                           # raisons mises bout à bout
            return " | ".join([self._phrase(p, profondeur + 1) for p in texte.split(" | ")])
        phrases = _PHRASE.split(texte)
        if len(phrases) < 2:
            elements = texte.split(", ")             # une énumération : « thermomètre, 3 têtes, humidité »
            connus = [self._direct(e, profondeur) for e in elements] if len(elements) > 1 else []
            return ", ".join([e if c is None else c for e, c in zip(elements, connus)]) if any([c is not None for c in connus]) else None
        sortie, i, connu = [], 0, False
        while i < len(phrases):
            for j in range(len(phrases), i, -1):
                bout = " ".join(phrases[i:j])
                # « Suivi des piles et du signal : » n'est qu'un début de phrase : la suite d'abord.
                trouve = self._direct(bout, profondeur) if j - i == 1 and bout[-1] not in ":;" else self.exact.get(bout)
                if trouve is not None:
                    connu = True
                    break
            else:
                j, trouve = i + 1, None
                for k in range(i + 2, len(phrases) + 1):         # une phrase avec « : » ou « ; » a été coupée trop tôt
                    trouve = self._direct(" ".join(phrases[i:k]), profondeur)
                    if trouve is not None:
                        j, connu = k, True
                        break
                if trouve is None:
                    trouve = self._direct(phrases[i], profondeur) or self._reste(phrases[i], profondeur)
            sortie.append(trouve)
            i = j
        return " ".join(sortie) if connu else None

    def _reste(self, texte, profondeur=0):
        """Texte inconnu du catalogue : un nom, un nombre, une heure. Il garde ses mots."""
        if _LETTRE.search(texte) and len(self.manques) < MAX_MANQUES:
            self.manques.setdefault(texte, None)
        heure = _HEURE_RONDE.fullmatch(texte)
        if heure:
            return heure.group(1) + ":00"
        texte = _GUILLEMETS.sub(GUILLEMETS.get(self.langue, r"\g<0>"), self._nom(_HEURE.sub(r"\1:\2", texte)))
        texte = _DATE.sub(lambda m: self.exact.get(m.group(1).lower(), m.group(1)), texte)
        return _VIRGULE.sub(".", texte) if self.langue == "en" else texte

    # ------------------------------------------------------------------ un texte complet
    def _jinja(self, bout):
        """Balise ou valeur Jinja : seuls ses textes affichés, entre guillemets ou apostrophes, sont traduits."""
        def litteral(m):
            marque = m.group(1)
            debut, corps, fin = separer(m.group(2))
            if not re.search(r"[ A-ZÀ-Ý]|[à-ÿ]", corps):             # « on », « reel », un nom d'attribut
                return m.group(0)
            trouve = self._direct(corps, 1) if corps else None
            return m.group(0) if trouve is None else marque + debut + trouve.replace(marque, "’" if marque == "'" else "”") + fin + marque
        bout = bout.replace("%-H h %M", "%-H:%M")
        if self.langue == "en":
            bout = bout.replace(" | replace('.', ',')", "")
        return _LITTERAL.sub(litteral, bout)

    def __call__(self, texte):
        if not self.actif or not isinstance(texte, str) or not _LETTRE.search(texte):
            return texte if not self.actif or not isinstance(texte, str) else self._reste(texte, 1)
        rendu = self._cache.get(texte)
        if rendu is None:
            valeurs = []

            def garder(m):
                valeurs.append(self._jinja(m.group(0)))
                return "\ue000%d\ue001" % (len(valeurs) - 1)

            def image(m):
                """Un dessin a sa version traduite dans le dossier de la langue."""
                valeurs.append("![%s](%s%s/%s%s)" % (self.exact.get(m.group(1), m.group(1)), m.group(2), self.langue, m.group(3), m.group(4)))
                return "\ue000%d\ue001" % (len(valeurs) - 1)
            bouts = [self._phrase(m) if oui and _LETTRE.search(m) else self._jinja(m) if m.startswith("{%") else m
                     for oui, m in morceaux(_VALEUR_JINJA.sub(garder, _BALISE_LONGUE.sub(garder, _IMAGE.sub(image, texte))))]
            rendu = re.sub("\ue000(\\d+)\ue001", lambda m: valeurs[int(m.group(1))], "".join(bouts))
            for motif, juste in ACCORDS.get(self.langue, ()):
                rendu = motif.sub(juste, rendu)
            if len(self._cache) >= MAX_CACHE:
                self._cache.clear()
            self._cache[texte] = rendu
        return rendu

    def tout(self, donnees):
        """Copie d'une donnée où chaque texte est traduit ; les clés, les nombres et les identifiants ne changent pas."""
        if not self.actif:
            return donnees
        if isinstance(donnees, str):
            return self(donnees)
        if isinstance(donnees, dict):
            return {c: self.tout(v) for c, v in donnees.items()}
        if isinstance(donnees, (list, tuple)):
            return [self.tout(v) for v in donnees]
        return donnees

    def page(self, donnees, champ=None):
        """Copie d'une page de tableau de bord : seuls les champs affichés sont traduits."""
        if not self.actif:
            return donnees
        if isinstance(donnees, dict):
            return {c: self.page(v, c) for c, v in donnees.items()}
        if isinstance(donnees, (list, tuple)):
            return [self.page(v, champ) for v in donnees]
        return self(donnees) if champ in CHAMPS_PAGE else donnees


def charger(langue):
    """Traducteur d'une langue (lit un fichier : à appeler hors de la boucle de Home Assistant)."""
    langue = choisir(langue)
    if langue == SOURCE:
        return Traducteur()
    try:
        return Traducteur(langue, json.loads((DOSSIER / (langue + ".json")).read_text(encoding="utf-8")))
    except (OSError, ValueError) as erreur:
        _LOGGER.warning("Textes « %s » illisibles, affichage en français : %s", langue, erreur)
        return Traducteur()


# ---------------------------------------------------------------------- lien avec Home Assistant
async def preparer(hass, domaine):
    """Charge la langue du serveur ; à appeler avant tout affichage. Sans effet si elle est déjà chargée."""
    cle, langue = domaine + "_langue", choisir(hass.config.language)
    if cle not in hass.data or hass.data[cle].voulue != langue:
        traducteur = await hass.async_add_executor_job(charger, langue)
        traducteur.voulue = langue
        hass.data[cle] = traducteur
    return hass.data[cle]


def de(hass, domaine):
    """Traducteur déjà chargé ; en français tant que `preparer` n'est pas passé."""
    return hass.data.get(domaine + "_langue") or _FRANCAIS


_FRANCAIS = Traducteur()
