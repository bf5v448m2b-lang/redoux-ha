"""Banc du calendrier des exceptions (calendrier_modele.py, flux_calendrier.py) : semaine de travail proposée, titres lus
par le moteur, traductions des trois écrans. Sans Home Assistant."""
import datetime as dt
import importlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.chauffage_fiche()      # met la racine du dépôt dans le chemin d'import

cm = importlib.import_module("custom_components.chauffage_predictif.calendrier_modele")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("--- Modèles ---")
t = cm.semaines_type("semaine_travail")
check(list(t) == cm.JOURS, "sept jours dans l'ordre")
check(t["lundi"] == [6, 7, 17, 18, 19, 20, 21] == t["vendredi"], "lun-ven : 6-8 h et 17-22 h")
check(t["samedi"] == list(range(8, 22)) == t["dimanche"], "sam-dim : 8-22 h")
check(all(v == [] for v in cm.semaines_type("vide").values()) and len(cm.semaines_type("vide")) == 7, "modèle vide")
check(all(v == [] for v in cm.semaines_type("inconnu").values()), "modèle inconnu = vide")

print("--- Heures et titre ---")
check(cm.heures_valides(["7", 25, -1, "x", None, 7.0, "0"]) == [0, 7], "heures invalides ignorées")
check(cm.titre_evenement("Z1") == "Z1 - Confort", "titre « Z1 - Confort »")
check(cm.titre_evenement("Z1", cm.MODE_ECO) == "Z1 - Éco", "titre « Z1 - Éco »")

print("--- Titre lu par le moteur ---")
src = open(os.path.join(INTEGRATION, "moteur", "calendrier.py"), encoding="utf-8").read()
m = re.search(r"def parse_message\(message\):.*?\n\n\ndef mode_retenu", src, re.S)
ns = {"VALID_ZONES": ["Z1", "CHAMBRES"], "VALID_MODES": ["CONFORT", "ECO", "ABSENT", "HORS_GEL"],
      "MODE_TITRES": {"CONFORT": "CONFORT", "ECO": "ECO", "ABSENT": "ABSENT", "HORSGEL": "HORS_GEL"}}
exec(m.group(0).rsplit("def mode_retenu", 1)[0], ns)
check(ns["parse_message"](cm.titre_evenement("Z1")) == ("Z1", "CONFORT"), "le moteur reconnaît le titre produit")
check(ns["parse_message"](cm.titre_evenement("CHAMBRES")) == ("CHAMBRES", "CONFORT"), "idem avec un code long")

check(ns["parse_message"]("Z1 - Éco") == ("Z1", "ECO") and ns["parse_message"](cm.titre_evenement("Z1", cm.MODE_ECO)) == ("Z1", "ECO"),
      "le moteur reconnaît le titre Éco produit")
for absent in ("evenements", "evenements_eco", "regrouper", "rrule", "occurrences", "nombre_evenements", "copier_lundi"):
    check(not hasattr(cm, absent), "plus de pré-remplissage : %s retiré" % absent)

print("--- Traductions ---")
tr = json.load(open(os.path.join(INTEGRATION, "translations", "fr.json"), encoding="utf-8"))
mixin = open(os.path.join(INTEGRATION, "flux_calendrier.py"), encoding="utf-8").read()
etapes = sorted(re.findall(r"async def async_step_(calendrier_\w+)", mixin))
check(etapes == ["calendrier_choix", "calendrier_creation", "calendrier_existant"], "trois écrans seulement : %s" % etapes)
check(all(e in tr["config"]["step"] and tr["config"]["step"][e] == tr["options"]["step"].get(e) for e in etapes),
      "une traduction par écran, assistant = options")
for ancien in ("calendrier_modele", "calendrier_semaine", "calendrier_confirmation", "calendrier_manuel", "calendrier_a_lire"):
    check(ancien not in tr["config"]["step"] and ancien not in tr["options"]["step"], "écran %s supprimé" % ancien)
check("calendrier_choix" not in tr["options"]["step"]["init"]["menu_options"], "plus de « Remplir le calendrier » dans Configurer")
manquantes = [c for c in ["calendrier_introuvable", "nom_vide", "nom_reserve", "creation_impossible"]
              if c not in tr["config"]["error"] or c not in tr["options"]["error"] or '"%s"' % c not in mixin]
check(not manquantes, "chaque erreur du mixin a son texte %s" % manquantes)
for nom, e in ((n, tr["config"]["step"][n]) for n in etapes):
    check(len(e["description"].split()) <= 25 or nom == "calendrier_choix", "intro de %s : 25 mots maximum (« calendrier_choix » porte aussi l'explication)" % nom)
    for champ, texte in e.get("data_description", {}).items():
        check(len(texte.split()) <= 17 and texte.count("(") == 0, "aide de %s.%s courte, sans parenthèse" % (nom, champ))
cal = tr["config"]["step"]["calendrier_choix"]["description"]
check("dans la grille" in cal and "exceptions" in cal and "{regle}" in cal and "{schema}" in cal and "alerte" not in cal
      and "calendrier" not in tr["config"]["step"], "écran « calendrier_choix » : image, grille pour la semaine, calendrier pour les exceptions, écran « calendrier » supprimé")
fin = tr["config"]["create_entry"]["default"]
check("{titres}" not in fin and "onglet Programme" in fin and "Enregistrer" in fin, "écran de fin : dernière étape dans l'onglet Programme")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
