"""Banc de compatibilité du moteur déplacé : les 12 fichiers sont de vrais modules Python.

Règles (spécification, lot 1) : pas d'`exec`/`eval`/`open`/`requests`/`time.sleep` ; importations limitées à `math`,
`datetime`, `chauffage_fiche` et `._env` ; aucun `datetime.now()` (ni équivalent) au niveau du module ; l'en-tête
`from ._env import ...` est la première instruction du module et ne cite que les noms réellement utilisés.
Les fichiers de colle (`runtime.py`, `_env.py`, `correspondance.py`) n'importent jamais Home Assistant ; aucun appel
d'`exec`/`eval` n'existe dans `custom_components/` (hors `exec_module` du chargeur standard).
"""
import ast
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
INTEGRATION = os.path.join(RACINE, "custom_components")
DOSSIER = os.path.join(INTEGRATION, "chauffage_predictif", "moteur")
GLUE = ["__init__.py", "_env.py", "runtime.py", "correspondance.py"]
NOMS_ENV = ["state", "service", "log", "task", "pyscript", "time_trigger", "state_trigger", "pyscript_compile"]
IMPORTS_PERMIS = ["math", "datetime", "chauffage_fiche"]
APPELS_INTERDITS = ["exec", "eval", "open", "print", "input", "compile", "__import__"]
MODULES_INTERDITS = ["requests", "urllib", "subprocess", "socket", "aiohttp", "threading", "asyncio", "time", "os", "sys", "io"]
HORLOGES = ["now", "utcnow", "today"]

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


fichiers = sorted(f for f in os.listdir(DOSSIER) if f.endswith(".py") and f not in GLUE)
check(len(fichiers) == 12, "12 fichiers de moteur (%d)" % len(fichiers))
for f in fichiers:
    chemin = os.path.join(DOSSIER, f)
    with open(chemin, "rb") as fichier:
        brut = fichier.read()
    arbre = ast.parse(brut.decode("utf-8"), f)
    problemes = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Call):
            if isinstance(noeud.func, ast.Name) and noeud.func.id in APPELS_INTERDITS:
                problemes.append("ligne %d : %s()" % (noeud.lineno, noeud.func.id))
            if isinstance(noeud.func, ast.Attribute) and noeud.func.attr in ("sleep", "exec", "eval", "exec_module"):
                problemes.append("ligne %d : .%s()" % (noeud.lineno, noeud.func.attr))
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                if alias.name not in IMPORTS_PERMIS:
                    problemes.append("ligne %d : import %s" % (noeud.lineno, alias.name))
        if isinstance(noeud, ast.ImportFrom):
            if noeud.level == 1 and noeud.module == "_env":
                for alias in noeud.names:
                    if alias.name not in NOMS_ENV:
                        problemes.append("ligne %d : nom d'environnement inconnu %s" % (noeud.lineno, alias.name))
            elif noeud.level == 0 and noeud.module in IMPORTS_PERMIS:
                pass
            else:
                problemes.append("ligne %d : from %s%s import" % (noeud.lineno, "." * noeud.level, noeud.module))
    # Aucun appel d'horloge au niveau du module (hors corps de fonctions et de classes).
    for noeud in arbre.body:
        if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for sous in ast.walk(noeud):
            if isinstance(sous, ast.FunctionDef):
                continue
            if isinstance(sous, ast.Call) and isinstance(sous.func, ast.Attribute) and sous.func.attr in HORLOGES:
                problemes.append("ligne %d : appel d'horloge au niveau du module (.%s)" % (sous.lineno, sous.func.attr))
    check(not problemes, "%s : aucune construction interdite %s" % (f, problemes))
    if f == "chauffage_fiche.py":
        check(not any(isinstance(n, ast.ImportFrom) and n.module == "_env" for n in ast.walk(arbre)),
              "chauffage_fiche.py : module pur, sans en-tête d'environnement")
        continue
    # En-tête : première instruction, noms exactement utilisés.
    premiere = arbre.body[0]
    entete = isinstance(premiere, ast.ImportFrom) and premiere.level == 1 and premiere.module == "_env"
    check(entete, "%s : l'en-tête `from ._env import ...` est la première instruction" % f)
    if entete:
        importes = [a.name for a in premiere.names]
        utilises = set()
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Name) and noeud.id in NOMS_ENV:
                utilises.add(noeud.id)
        check(set(importes) == utilises, "%s : en-tête = noms utilisés (%s)" % (f, ", ".join(importes)))

print("--- Colle du runtime et intégration entière ---")
for f in GLUE:
    chemin = os.path.join(DOSSIER, f)
    with open(chemin, encoding="utf-8") as fichier:
        arbre = ast.parse(fichier.read(), f)
    ha = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                if alias.name.split(".")[0] == "homeassistant":
                    ha.append(alias.name)
        if isinstance(noeud, ast.ImportFrom) and (noeud.module or "").split(".")[0] == "homeassistant":
            ha.append(noeud.module)
    check(not ha, "%s : aucune importation de homeassistant" % f)
brut_ha = []
for dossier, _, noms in os.walk(DOSSIER):
    for n in noms:
        if n.endswith(".py"):
            with open(os.path.join(dossier, n), encoding="utf-8") as fichier:
                if re.search(r"homeassistant", fichier.read()):
                    brut_ha.append(n)
check(brut_ha == [], "aucune mention de homeassistant dans moteur/ %s" % brut_ha)
interdits = []
for dossier, _, noms in os.walk(INTEGRATION):
    for n in noms:
        if n.endswith(".py"):
            chemin = os.path.join(dossier, n)
            with open(chemin, encoding="utf-8") as fichier:
                for i, ligne in enumerate(fichier, 1):
                    if re.search(r"(^|[^_.])exec\(", ligne):
                        interdits.append("%s:%d" % (n, i))
check(interdits == [], "aucun appel d'exec( dans custom_components/ (exec_module du chargeur standard exclu) %s" % interdits)

print()
print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
