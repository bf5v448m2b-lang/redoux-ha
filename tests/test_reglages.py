"""Banc des réglages depuis le tableau de bord (reglages_pur.py, cartes du tableau). Sans Home Assistant."""
import importlib
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
INTEGRATION = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.chauffage_fiche()

rp = importlib.import_module("custom_components.chauffage_predictif.reglages_pur")
tableau = importlib.import_module("custom_components.chauffage_predictif.tableau")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("--- Titres du calendrier ---")
check(rp.nouveau_titre("Vie - Confort", "Vie", "Z1") == "Z1 - Confort", "Confort renommé")
check(rp.nouveau_titre("VIE – Éco", "Vie", "Z1") == "Z1 - Éco", "casse et tiret long : comme le moteur")
check(rp.nouveau_titre("vie - hors-gel", "VIE", "Z1") == "Z1 - hors-gel", "Hors-gel (deux tirets) reconnu")
check(rp.nouveau_titre("Vie - Absent", "Vie", "Z1") == "Z1 - Absent", "Absent")
check(rp.nouveau_titre("Vie - Anniversaire", "Vie", "Z1") is None, "mode inconnu : jamais touché")
check(rp.nouveau_titre("Vie", "Vie", "Z1") is None, "sans tiret : jamais touché")
check(rp.nouveau_titre("Viens - Confort", "Vie", "Z1") is None, "autre code : jamais touché")
check(rp.nouveau_titre("Dentiste", "Vie", "Z1") is None and rp.nouveau_titre(None, "Vie", "Z1") is None, "événement personnel")

print("--- Renommages en attente ---")
a = rp.fusionner_renommage([], "VIE", "Z1")
check(a == [{"ancien": "VIE", "nouveau": "Z1"}], "un renommage")
b = rp.fusionner_renommage(a, "Z1", "Z2")
check(b == [{"ancien": "VIE", "nouveau": "Z2"}], "A->B puis B->C devient A->C")
check(rp.fusionner_renommage(b, "Z2", "VIE") == [], "A->B puis B->A disparaît")
check(rp.fusionner_renommage([], "Z1", "z1") == [], "même repère calendrier : rien")
check(rp.phrase_renommage("Vie", "Z1", 7) == "Le repère calendrier Vie est devenu Z1. 7 événements du calendrier commencent par « Vie - ».",
      "phrase de la spécification")
check("1 événement du calendrier commence" in rp.phrase_renommage("A", "B", 1), "singulier")
check("peuvent commencer" in rp.phrase_renommage("A", "B", None), "nombre inconnu : pas inventé")
check(rp.phrase_resultat(7) == "7 événements renommés." and rp.phrase_resultat(1) == "1 événement renommé.", "résultat")

print("--- Validation ---")
zones = [{"code": "Z1", "nom": "Jour", "pieces": ["a", "b"]}, {"code": "Z2", "nom": "Nuit", "pieces": ["c"]}]
check(rp.valider_nom_court("z3", zones, "Z1") == ("Z3", None), "minuscules mises en majuscules")
check(rp.valider_nom_court("Z 3", zones, "Z1")[1] is not None, "espace refusé")
check(rp.valider_nom_court("é", zones, "Z1")[1] is not None, "accent refusé")
check(rp.valider_nom_court("Z2", zones, "Z1")[1] is not None, "doublon refusé")
check(rp.valider_nom_court("Z1", zones, "Z1")[1] is None, "son propre nom accepté")
check(rp.valider_nom_court("", zones, "Z1")[1] is not None and rp.valider_nom_court("A" * 21, zones, "Z1")[1] is not None,
      "vide et trop long refusés")
check(rp.valider_nom_zone("  Zone   jour ") == ("Zone jour", None) and rp.valider_nom_zone("  ")[1] is not None, "nom de zone")
check(rp.prix_valide("0.1234") == (0.123, None) and rp.prix_valide(0)[1] and rp.prix_valide("x")[1] and rp.prix_valide(3)[1],
      "prix : borné et arrondi")

print("--- Déplacement d'une pièce ---")
check(rp.zone_de_piece(zones, "c") == "Z2" and rp.zone_de_piece(zones, "x") is None, "zone d'une pièce")
check(rp.zones_apres_deplacement(zones, "a", "Z2") == [("Z2", ["c", "a"]), ("Z1", ["b"])], "a passe de Z1 à Z2")
check(rp.zones_apres_deplacement(zones, "a", "Z1") == [], "déjà dans la zone : rien")
check(rp.zones_apres_deplacement(zones, "a", "ZZ") == [], "zone inconnue : rien")
doublons = [{"code": "Z1", "nom": "Jour"}, {"code": "Z2", "nom": "Jour"}, {"code": "Z3", "nom": "Nuit"}]
check(rp.libelles_zones(doublons) == {"Jour (Z1)": "Z1", "Jour (Z2)": "Z2", "Nuit": "Z3"}, "noms identiques distingués")

print("--- Tableau ---")
conf = tableau.configuration_tableau({"options": {}}, [{"cle": "sejour", "nom": "Séjour", "sonde": None}], ["Z1"], None,
                                     {"pieces": [("sejour", "Séjour")], "zones": [("ABC", "Jour"), ("DEF", "Nuit")]})
texte = json.dumps(conf, ensure_ascii=False)
for e in ["select.chauffage_predictif_sejour_zone", "text.chauffage_predictif_zone_nom_abc",
          "text.chauffage_predictif_zone_code_abc", "button.chauffage_predictif_renommer_evenements",
          "binary_sensor.chauffage_predictif_renommage_en_attente"]:
    check(e in texte, "tableau : " + e)
check("conditional" in tableau.types_de_cartes(conf) and set(tableau.types_de_cartes(conf)) <= set(tableau.TYPES_CARTES),
      "carte conditionnelle, cartes du cœur seulement")
sans = json.dumps(tableau.configuration_tableau({"options": {}}, [], [], None, {"pieces": [], "zones": []}))
check("prix_kwh" not in sans and "suivi_piles" not in sans, "ni prix ni suivi des piles dans le tableau sans ces fonctions (ils ont leur onglet)")
check("prix_kwh" not in texte and "suivi_piles" not in texte, "ni prix ni suivi des piles dans la vue Maison")
gaz_conf = json.dumps(tableau.configuration_tableau({"options": {"options": {"gaz": {"gazpar": "sensor.g", "prix_kwh": 0.1}}}}, [], []))
check("number.chauffage_predictif_prix_kwh" in gaz_conf, "le prix du kWh est dans l'onglet Gaz")
check("Paramètres" not in texte, "aucun renvoi vers « Paramètres »")

print("--- Traductions ---")
tr = json.load(open(os.path.join(INTEGRATION, "translations", "fr.json"), encoding="utf-8"))
for plateforme, cle in [("number", "prix_kwh"), ("switch", "suivi_piles"), ("button", "renommer_evenements"),
                        ("binary_sensor", "renommage_en_attente")]:
    check(bool(tr["entity"][plateforme][cle]["name"]), "traduction " + cle)

print("RESULTAT: " + ("OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)

# Carte des modes : le nom de la zone (pas son repère calendrier), intitulé clair
conf_modes = tableau.configuration_tableau({"options": {}}, [], ["Z1"], None,
                                           {"pieces": [], "zones": [], "noms_zones": {"Z1": "Vie"}})
txt_modes = json.dumps(conf_modes, ensure_ascii=False)
check("Mode de chaque zone" in txt_modes and '"name": "Vie"' in txt_modes and "Mode en cours par zone" not in txt_modes,
      "carte des modes : intitulé clair et nom de la zone")
check("nom court" not in txt_modes.lower(), "aucun « nom court » visible")
