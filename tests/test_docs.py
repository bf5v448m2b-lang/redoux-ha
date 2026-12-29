"""Banc du manuel : mots interdits et images interdites par fichier, liens et images existants, longueurs maximales,
aucun tiret long. Sans Home Assistant."""
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.abspath(os.path.join(ICI, ".."))
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def lire(chemin):
    return open(os.path.join(RACINE, chemin), encoding="utf-8").read()


def mots(texte):
    """Mots du texte : images, marqueurs de liste et signes seuls exclus (le texte alternatif d'une image n'est pas du texte)."""
    texte = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texte)
    return len([m for m in texte.split() if re.search(r"[A-Za-zÀ-ÿ0-9]", m) and not re.fullmatch(r"\d+[.)]", m)])


def sans_encadres(texte):
    """Texte commun : sans les encadrés (lignes commençant par « > ») ni les lignes de tableau des guides à choisir."""
    return "\n".join(l for l in texte.split("\n") if not l.startswith(">") and not l.startswith("| Votre chauffage")
                     and "GUIDE_" not in l)


# Longueurs maximales (mots).
LIMITES = {"docs/GUIDE_EAU.md": 1100, "docs/GUIDE_ELECTRIQUE.md": 900, "docs/GUIDE_PAC.md": 1550, "docs/UTILISATION.md": 1200, "docs/VOLETS.md": 950, "docs/PRESENCE.md": 700,
           "docs/MATERIEL_EAU.md": 1100, "docs/FONCTIONNEMENT.md": 2200, "docs/POURQUOI.md": 900, "README.fr.md": 720}
for f, m in LIMITES.items():
    texte = lire(f)
    if f == "README.fr.md":     # hors blocs de sécurité
        a, b = texte.index("## Sécurité"), texte.index("## Aide de Claude")
        texte = texte[:a] + texte[b:]
    check(mots(texte) <= m, "%s : %d mots sur %d au plus" % (f, mots(texte), m))

# Mots interdits.
ELEC = re.compile(r"tête|thermostatique|chaudière|vanne|plancher|\beau\b|\bgaz\b|circulateur|chauffagiste", re.I)
EAU = re.compile(r"relais (de|des) radiateurs?|relais d'un radiateur", re.I)
guide = lire("docs/GUIDE_ELECTRIQUE.md")
# Le renvoi d'une ligne vers l'autre guide est permis.
corps = "\n".join(l for l in guide.split("\n") if "GUIDE_EAU.md" not in l)
check(not ELEC.search(corps), "GUIDE_ELECTRIQUE : aucun mot du chauffage à eau %s" % set(m.lower() for m in ELEC.findall(corps)))
for f in ("docs/GUIDE_EAU.md", "docs/MATERIEL_EAU.md"):
    corps = "\n".join(l for l in lire(f).split("\n") if "GUIDE_ELECTRIQUE.md" not in l)
    check(not EAU.search(corps), "%s : aucun relais de radiateur électrique" % f)
COMMUNS = ("README.fr.md", "docs/UTILISATION.md", "docs/VOLETS.md", "docs/FONCTIONNEMENT.md")
for f in COMMUNS:
    reste = sans_encadres(lire(f))
    # Les lignes d'images portent un texte alternatif : elles sont contrôlées avec les images.
    reste = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", reste)
    trouves = set(m.lower() for m in ELEC.findall(reste))
    # « eau » et « plancher » sont permis pour nommer le type de chauffage et le plancher chauffant en tant que type.
    trouves -= {"eau", "plancher"}
    check(not trouves, "%s : texte commun sans vocabulaire d'un seul type %s" % (f, trouves))
    check(not EAU.search(reste), "%s : texte commun sans relais de radiateur" % f)

# Images : existence, et textes des SVG selon le fichier.
def texte_svg(chemin):
    return " ".join(re.findall(r">([^<]+)<", open(chemin, encoding="utf-8").read()))


tous = ["README.fr.md"] + [os.path.join("docs", n) for n in sorted(os.listdir(os.path.join(RACINE, "docs"))) if n.endswith(".md")]
for f in tous:
    texte = lire(f)
    base = os.path.dirname(os.path.join(RACINE, f))
    for alt, cible in re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", texte):
        chemin = os.path.normpath(os.path.join(base, cible))
        check(cible.startswith("https:") or os.path.exists(chemin), "%s : image %s existe" % (f, cible))
        check(len(alt.split()) >= 4, "%s : texte alternatif utile pour %s" % (f, os.path.basename(cible)))
        if f == "docs/GUIDE_ELECTRIQUE.md" and os.path.exists(chemin):
            interdit = ELEC.findall(texte_svg(chemin) + " " + alt)
            check(not interdit, "GUIDE_ELECTRIQUE : image %s sans vocabulaire à eau %s" % (os.path.basename(cible), interdit))
        if f in ("docs/GUIDE_EAU.md", "docs/MATERIEL_EAU.md") and os.path.exists(chemin):
            interdit = EAU.findall(texte_svg(chemin) + " " + alt)
            check(not interdit, "%s : image %s sans relais de radiateur" % (f, os.path.basename(cible)))
    # Liens : fichiers et ancres de fichiers.
    for cible in re.findall(r"(?<!!)\[[^\]]*\]\(([^)#]+)(?:#[^)]*)?\)", texte):
        if cible.startswith("http"):
            continue
        check(os.path.exists(os.path.normpath(os.path.join(base, cible))), "%s : lien %s existe" % (f, cible))
    # Jamais deux images de suite.
    lignes = [l for l in texte.split("\n") if l.strip()]
    deux = any(lignes[i].startswith("![") and lignes[i + 1].startswith("![") for i in range(len(lignes) - 1))
    check(not deux, "%s : jamais deux images de suite" % f)
    check("—" not in texte and "–" not in texte, "%s : aucun tiret long ni moyen" % f)
    interdits = re.findall(r"\b(simplement|crucial|afin de|il est important de|Voici|Voyons)\b", texte)
    check(not interdits, "%s : aucun mot interdit du style %s" % (f, interdits))

for f, (mini, maxi) in {"docs/GUIDE_EAU.md": (3, 6), "docs/GUIDE_ELECTRIQUE.md": (3, 6), "docs/GUIDE_PAC.md": (3, 6)}.items():
    n = len(re.findall(r"!\[", lire(f)))
    check(mini <= n <= maxi, "%s : %d images (3 à 6)" % (f, n))
check(not os.path.exists(os.path.join(RACINE, "docs", "INSTALLATION.md")) and not os.path.exists(os.path.join(RACINE, "docs", "MATERIEL.md")),
      "INSTALLATION.md et MATERIEL.md supprimés")
# Aucune mention des anciens fichiers.
for f in tous + [g for g in ("CLAUDE.md",) if os.path.exists(os.path.join(RACINE, g))]:      # absent du dépôt public
    check(not re.search(r"INSTALLATION\.md|[^_]MATERIEL\.md", lire(f)), "%s : aucun renvoi aux fichiers supprimés" % f)

# Mots de l'interface : les noms cités en gras existent dans fr.json, tableau.py ou les scripts du panneau.
import json
sources = lire("custom_components/chauffage_predictif/translations/fr.json") + lire("custom_components/chauffage_predictif/tableau.py") \
    + lire("custom_components/chauffage_predictif/frontend/grille.js") + lire("custom_components/chauffage_predictif/frontend/fonctions.js") \
    + lire("custom_components/chauffage_predictif/volets_pur.py") \
    + lire("custom_components/chauffage_predictif/flux_pur.py") + lire("custom_components/chauffage_predictif/flux_calendrier.py") \
    + lire("custom_components/chauffage_predictif/fonctions.py") + lire("custom_components/chauffage_predictif/textes_info.py")
EXTERNES = {"Paramètres, Marketplace", "Paramètres, Appareils et services, Ajouter une intégration", "Paramètres, Réparations",
            "Paramètres, Appareils et services", "Reconfigurer", "Reprendre", "Réarmer", "Désactiver", "Mettre à jour",
            "Marketplace", "Radiateurs électriques", "Chauffage à eau"}
for f in ("docs/GUIDE_EAU.md", "docs/GUIDE_ELECTRIQUE.md", "docs/GUIDE_PAC.md", "docs/UTILISATION.md", "docs/VOLETS.md"):
    inconnus = []
    for nom in set(re.findall(r"\*\*([^*]+)\*\*", lire(f))):
        if nom in EXTERNES or nom in sources:
            continue
        if all(part.strip() in sources or part.strip() in EXTERNES for part in nom.split(",")):
            continue
        inconnus.append(nom)
    check(not inconnus, "%s : noms en gras trouvés dans l'application %s" % (f, inconnus))

# Les autres langues : mêmes titres, tableaux, listes et images que la page française ; liens et ancres valides ; aucune page oubliée.
LANGUES = ("en", "de", "nl", "it", "es", "pl")
PAGES = {"FONCTIONNEMENT": "HOW_IT_WORKS", "GUIDE_EAU": "GUIDE_WATER", "GUIDE_ELECTRIQUE": "GUIDE_ELECTRIC", "GUIDE_PAC": "GUIDE_HEAT_PUMP",
         "MATERIEL_EAU": "WATER_HARDWARE", "POURQUOI": "WHY", "UTILISATION": "DAILY_USE", "VOLETS": "SHUTTERS", "PRESENCE": "PRESENCE"}


def lisezmoi(langue):
    return "README.md" if langue == "en" else "docs/%s/README.md" % langue


def ancres(texte):
    return {"".join(x for x in t.lower() if x.isalnum() or x in " -_").replace(" ", "-") for t in re.findall(r"^#+ (.+)$", texte, re.M)}


traduites = ["CHANGELOG.md", "llms.txt"]
for langue in LANGUES:
    for source, page in [("README.fr.md", lisezmoi(langue))] + [("docs/%s.md" % a, "docs/%s/%s.md" % (langue, b)) for a, b in PAGES.items()]:
        a, b = lire(source), lire(page)
        traduites.append(page)
        ecarts = [m for m in (r"^#+ ", r"^\|", r"^[-*] ", r"^\d+\. ", r"!\[") if len(re.findall(m, a, re.M)) != len(re.findall(m, b, re.M))]
        check(not ecarts, "%s : même structure que %s %s" % (page, source, ecarts))
for page in traduites + ["README.fr.md", "CHANGELOG.fr.md"]:
    texte, dossier, morts = lire(page), os.path.dirname(page), []
    for lien in re.findall(r"\]\(([^)\s]+)\)", texte) + re.findall(r'src="([^"]+)"', texte):
        if lien.startswith("http"):
            continue
        fichier, _, ancre = lien.partition("#")
        cible = os.path.normpath(os.path.join(dossier, fichier)) if fichier else page
        if not os.path.exists(os.path.join(RACINE, cible)) or ancre and ancre not in ancres(lire(cible)):
            morts.append(lien)
    check(not morts, "%s : liens et ancres valides %s" % (page, morts))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
