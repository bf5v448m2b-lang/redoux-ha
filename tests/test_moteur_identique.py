"""Preuve que le moteur déplacé est la même logique que les sources pyscript d'origine.

1. Empreintes SHA-256 figées au lot 1 (`tests/empreintes_moteur.json`) : les 12 fichiers du moteur ne doivent plus
   changer. Toute modification du moteur fait échouer ce banc et exige une mise à jour EXPLICITE de la liste
   par l'architecte (ne jamais régénérer la liste pour faire passer le banc).
2. Si l'historique git contient le commit d'origine (« Version initiale »), chaque source d'origine y est relue,
   son empreinte est comparée à la liste, et `outils/meme_ast.py --sans-entete` doit trouver les arbres
   syntaxiques identiques (hors commentaires, docstrings et en-tête d'import `from ._env import ...`).
3. Registre des correctifs (`"correctifs"` dans le JSON, liste ordonnée, seulement complétée, jamais réécrite) : un
   module corrigé après le lot 1 y a une entrée par correctif ; son empreinte courante doit être celle de la DERNIÈRE
   entrée du module (sinon celle du lot 1). La comparaison d'AST à l'origine ne vaut que pour les modules sans
   correctif. Un module qui change sans entrée de registre fait échouer le banc.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
sys.path.insert(0, os.path.join(RACINE, "outils"))
import meme_ast

DOSSIER = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur")
COMMIT_ORIGINE = "1b8808c"

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


with open(os.path.join(ICI, "empreintes_moteur.json"), encoding="utf-8") as f:
    EMPREINTES = json.load(f)
for _genre in ("origine", "moteur"):
    for _nom in EMPREINTES[_genre]:
        EMPREINTES[_genre][_nom] = "".join(EMPREINTES[_genre][_nom])     # moitiés recollées

# Registre des correctifs : dernière empreinte de chaque module corrigé (moitiés recollées).
CORRECTIFS = EMPREINTES.get("correctifs", [])
DERNIER_CORRECTIF = {}
for _c in CORRECTIFS:
    DERNIER_CORRECTIF[_c["module"]] = "".join(_c["empreinte"])

noms = sorted(EMPREINTES["moteur"])
check(len(noms) == 12, "12 fichiers dans la liste d'empreintes (11 modules + chauffage_fiche)")
for nom in noms:
    with open(os.path.join(DOSSIER, nom + ".py"), "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    if nom in DERNIER_CORRECTIF:
        check(sha == DERNIER_CORRECTIF[nom], "%s.py : empreinte conforme à la dernière entrée du registre des correctifs" % nom)
        check(sha != EMPREINTES["moteur"][nom], "%s.py : différent du lot 1 (le registre est donc utile)" % nom)
    else:
        check(sha == EMPREINTES["moteur"][nom], "%s.py : empreinte conforme à la liste figée" % nom)
check(sorted(f[:-3] for f in os.listdir(DOSSIER) if f.endswith(".py")
             and f not in ("__init__.py", "_env.py", "runtime.py", "correspondance.py")) == noms,
      "aucun fichier de moteur absent de la liste, aucun en trop")

for _c in CORRECTIFS:
    check(_c.get("module") in EMPREINTES["moteur"] and _c.get("etape") and _c.get("raison") and _c.get("references")
          and len(_c.get("empreinte", [])) == 2 and len("".join(_c["empreinte"])) == 64,
          "registre : entrée %s/%s complète" % (_c.get("etape"), _c.get("module")))

# Sources d'origine relues dans l'historique git (absentes d'un dépôt publié sans historique : étape alors ignorée).
try:
    subprocess.check_output(["git", "-C", RACINE, "cat-file", "-e", COMMIT_ORIGINE + "^{commit}"], stderr=subprocess.STDOUT)
    historique = True
except (OSError, subprocess.CalledProcessError):
    historique = False
if not historique:
    print("  (historique d'origine indisponible : comparaison à la source pyscript ignorée)")
else:
    for nom in noms:
        if nom in DERNIER_CORRECTIF:
            print("  (%s : corrigé après le lot 1, comparaison d'AST à l'origine sans objet)" % nom)
            continue
        chemin_origine = EMPREINTES["chemins_origine"][nom]
        source = subprocess.check_output(["git", "-C", RACINE, "show", "%s:%s" % (COMMIT_ORIGINE, chemin_origine)])
        check(hashlib.sha256(source).hexdigest() == EMPREINTES["origine"][nom], "%s : source d'origine conforme à la liste" % nom)
        with tempfile.TemporaryDirectory() as tmp:
            copie = os.path.join(tmp, nom + ".py")
            with open(copie, "wb") as f:
                f.write(source)
            nouveau = os.path.join(DOSSIER, nom + ".py")
            identique = meme_ast.empreinte(copie, True) == meme_ast.empreinte(nouveau, True)
            check(identique, "%s : arbre syntaxique identique à la source d'origine (--sans-entete)" % nom)
            if nom != "chauffage_fiche":
                check(meme_ast.empreinte(copie, False) != meme_ast.empreinte(nouveau, False),
                      "%s : sans --sans-entete, l'en-tête d'import est bien détecté comme seul ajout" % nom)

print()
print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
