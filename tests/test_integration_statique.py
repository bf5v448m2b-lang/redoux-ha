"""Banc statique de l'intégration : fichiers valides (Python, JSON, YAML), services <-> traductions <-> icônes,
règles de la colle (aucun texte du moteur pyscript hors correspondance/mémoire, aucun `open(`, aucun `exec`/`eval`,
aucune variable de module mutable dans l'adaptateur)."""
import ast
import json
import os
import py_compile
import re
import sys
import tempfile

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def charger_json(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def python_de(dossier):
    sortie = []
    for racine, _dossiers, fichiers in os.walk(dossier):
        if "__pycache__" in racine:
            continue
        for f in fichiers:
            if f.endswith(".py"):
                sortie.append(os.path.join(racine, f))
    return sorted(sortie)


print("--- Compilation de tous les fichiers Python ---")
fichiers = python_de(INTEGRATION)
erreurs = []
with tempfile.TemporaryDirectory() as tmp:
    for chemin in fichiers:
        try:
            py_compile.compile(chemin, cfile=os.path.join(tmp, "x.pyc"), doraise=True)
        except py_compile.PyCompileError as e:
            erreurs.append(str(e))
check(not erreurs and len(fichiers) > 15, "%d fichiers compilent %s" % (len(fichiers), erreurs[:1]))

print("--- Métadonnées ---")
manifest = charger_json(os.path.join(INTEGRATION, "manifest.json"))
for cle in ["domain", "name", "version", "codeowners", "config_flow", "single_config_entry", "integration_type", "iot_class",
            "requirements", "dependencies", "after_dependencies", "documentation", "issue_tracker"]:
    check(cle in manifest, "manifest : clé " + cle)
check(manifest["domain"] == "chauffage_predictif" and manifest["name"] == "Chauffage prédictif" and manifest["version"] == "0.3.0",
      "manifest : domaine, titre, version")
check(manifest["requirements"] == [] and manifest["single_config_entry"] is True and manifest["iot_class"] == "calculated",
      "manifest : sans bibliothèque externe, une seule entrée, calculé")
check(manifest["dependencies"] == ["frontend", "http", "lovelace", "file_upload"] and
      manifest["after_dependencies"] == ["calendar", "weather", "zha", "recorder"], "manifest : dépendances")
check(manifest["documentation"] == "https://github.com/bf5v448m2b-lang/chauffage-predictif-ha", "manifest : adresse du dépôt")
hacs = charger_json(os.path.join(RACINE, "hacs.json"))
check(hacs == {"name": "Chauffage prédictif", "homeassistant": "20" + "26.12.0", "render_readme": True}, "hacs.json")

print("--- Traductions, services, icônes ---")
fr = charger_json(os.path.join(INTEGRATION, "translations", "fr.json"))
# Textes d'un lot en cours, pas encore fusionnés dans fr.json par l'architecte : même structure, fusionnés ici.
LOT_B = os.path.join(INTEGRATION, "translations", "_fr_lotB.json")
if os.path.exists(LOT_B):
    for rubrique, contenu in charger_json(LOT_B).items():
        fr.setdefault(rubrique, {}).update(contenu)
# Idem pour les textes du pilotage des volets : fusion en profondeur (les écrans d'options existent déjà dans fr.json).
LOT_E = os.path.join(INTEGRATION, "translations", "_fr_lotE.json")


def fusionner(base, ajout):
    for cle, valeur in ajout.items():
        if isinstance(valeur, dict) and isinstance(base.get(cle), dict):
            fusionner(base[cle], valeur)
        else:
            base[cle] = valeur


if os.path.exists(LOT_E):
    fusionner(fr, charger_json(LOT_E))
for cle in ["config", "config_subentries", "options", "selector", "entity", "services", "issues", "exceptions"]:
    check(cle in fr, "fr.json : clé de premier niveau " + cle)
with open(os.path.join(INTEGRATION, "services.yaml"), encoding="utf-8") as f:
    services = yaml.safe_load(f)
with open(os.path.join(INTEGRATION, "const.py"), encoding="utf-8") as f:
    arbre_const = ast.parse(f.read())
valeurs = {}
for noeud in arbre_const.body:
    if isinstance(noeud, ast.Assign) and isinstance(noeud.targets[0], ast.Name):
        try:
            valeurs[noeud.targets[0].id] = ast.literal_eval(noeud.value)
        except ValueError:
            pass       # expression construite (ex. DOMAIN + ".memoire") : sans intérêt ici
attendus = sorted(list(valeurs["SERVICES_MOTEUR"].keys()) + list(valeurs["SERVICES_COLLE"]))
check(sorted(services.keys()) == attendus, "services.yaml : les %d services de la spécification" % len(attendus))
check(sorted(fr["services"].keys()) == attendus, "fr.json : un texte par service")
icones = charger_json(os.path.join(INTEGRATION, "icons.json"))
check(sorted(icones["services"].keys()) == attendus, "icons.json : une icône par service")
with open(os.path.join(INTEGRATION, "services_ha.py"), encoding="utf-8") as f:
    arbre_services = ast.parse(f.read())
schemas = []
for noeud in arbre_services.body:
    if isinstance(noeud, ast.Assign) and getattr(noeud.targets[0], "id", None) == "SCHEMAS":
        for cle in noeud.value.keys:
            schemas.append(cle.value)
check(sorted(schemas) == attendus, "services_ha.py : un schéma par service")
for nom in attendus:
    champs_yaml = sorted((services[nom] or {}).get("fields", {}).keys())
    champs_fr = sorted(fr["services"][nom].get("fields", {}).keys())
    check(champs_yaml == champs_fr, "service %s : champs identiques dans services.yaml et fr.json %s" % (nom, champs_yaml))
    check(bool(fr["services"][nom].get("name")) and bool(fr["services"][nom].get("description")), "service %s : nom et description" % nom)
for nom in attendus:
    for champ, definition in ((services[nom] or {}).get("fields", {}) or {}).items():
        cle = ((definition.get("selector") or {}).get("select") or {}).get("translation_key")
        if cle:
            check(cle in fr["selector"], "sélecteur traduit : " + cle)
            options = definition["selector"]["select"]["options"]
            check(sorted(fr["selector"][cle]["options"].keys()) == sorted(options), "options traduites : " + cle)

print("--- Clés d'exception utilisées dans le code ---")
utilisees = set()
for chemin in fichiers:
    if os.sep + "moteur" + os.sep in chemin:
        continue
    with open(chemin, encoding="utf-8") as f:
        utilisees.update(re.findall(r'translation_key="([a-z_]+)"', f.read()))
check("moteur_absent" in utilisees and "confirmation_requise" in utilisees, "clés d'exception relevées : %s" % sorted(utilisees))
for cle in utilisees:
    if cle not in ("apprentissage_quoi", "suivi_etat"):
        check(cle in fr["exceptions"] or cle in fr["issues"] or cle in fr["selector"], "traduction présente : " + cle)

print("--- Règles de la colle ---")
colle = []
for chemin in fichiers:
    if os.sep + "moteur" + os.sep not in chemin:
        colle.append(chemin)
for chemin in colle:
    nom = os.path.basename(chemin)
    with open(chemin, encoding="utf-8") as f:
        texte = f.read()
    arbre = ast.parse(texte)
    if nom != "memoire.py":
        check("pyscript." not in texte, nom + " : aucun nom interne du moteur pyscript en clair")
    appels = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Name):
            appels.append(noeud.func.id)
    check("open" not in appels and "exec" not in appels and "eval" not in appels, nom + " : ni open( ni exec( ni eval(")
    check("time.sleep" not in texte, nom + " : pas de time.sleep")
with open(os.path.join(INTEGRATION, "moteur_ha.py"), encoding="utf-8") as f:
    arbre = ast.parse(f.read())
mutables = []
globaux = []
for noeud in ast.walk(arbre):
    if isinstance(noeud, ast.Global):
        globaux.append(noeud.names)
for noeud in arbre.body:
    if isinstance(noeud, ast.Assign) and isinstance(noeud.value, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        mutables.append(noeud.targets[0].id)
    if isinstance(noeud, ast.Call):
        mutables.append("appel")
check(not mutables and not globaux, "moteur_ha.py : aucune variable de module mutable %s %s" % (mutables, globaux))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
