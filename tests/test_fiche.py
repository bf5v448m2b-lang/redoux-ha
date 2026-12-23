"""Banc d'essai de la fiche de la maison (chauffage_fiche.py) : validation, défauts, constantes, dérivations."""
import ast
import copy
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
import chauffage_fiche as cf  # noqa: E402

ok = True


def check(condition, message):
    global ok
    print(("OK  " if condition else "ÉCHEC ") + message)
    if not condition:
        ok = False


def lire(chemin):
    with open(os.path.join(RACINE, chemin), encoding="utf-8") as f:
        return yaml.safe_load(f)


def a_erreur(brut, morceau):
    """Vrai si charger(brut) échoue avec une phrase contenant `morceau`."""
    fiche, erreurs = cf.charger(brut)
    texte = " | ".join(erreurs)
    return len(erreurs) > 0 and morceau in texte and len(fiche["pieces"]) == 0


def variante(base, modif):
    brut = copy.deepcopy(base)
    modif(brut)
    return brut


def poser(chemin, valeur):
    """Fabrique une modification : brut[a][b]... = valeur (valeur "SUPPRIMER" retire la clé)."""
    def f(brut):
        cur = brut
        for k in chemin[:-1]:
            cur = cur[k]
        if valeur == "SUPPRIMER":
            del cur[chemin[-1]]
        else:
            cur[chemin[-1]] = valeur
    return f


PLANCHER = lire("tests/fiches/plancher_5_pieces.yaml")
RADIATEURS = lire("tests/fiches/radiateurs_3_pieces.yaml")
EXEMPLE = lire("tests/fiches/exemple.yaml")

# ------------------------------------------------------------
# Cas valides
# ------------------------------------------------------------
fp, ep = cf.charger(PLANCHER)
fr, er = cf.charger(RADIATEURS)
fe, ee = cf.charger(EXEMPLE)
check(ep == [], "fiche plancher valide (%s)" % ep)
check(er == [], "fiche radiateurs valide (%s)" % er)
check(ee == [], "fiche exemple valide (%s)" % ee)
check(list(fp["pieces"]) == ["piece_de_vie", "cuisine", "chambre_1", "chambre_2", "salle_de_bain"], "5 pièces dans l'ordre")
check(list(fr["pieces"]) == ["sejour", "chambre", "bureau"], "3 pièces radiateurs")
check(list(fe["pieces"]) == ["sejour", "chambre", "bureau"], "3 pièces dans l'exemple")
check(fe["emetteur"] == "radiateurs", "exemple : émetteur radiateurs")

# ------------------------------------------------------------
# Défauts
# ------------------------------------------------------------
check(fr["chaudiere"]["piece_securite"] == "sejour", "défaut : pièce de sécurité = 1re pièce")
check(fr["tetes"]["consigne_ouverture"] == 30.0 and fr["tetes"]["consigne_fermeture"] == 5.0, "défaut : consignes 30 / 5")
check(fr["tetes"]["decalage"] is None, "défaut : décalage None")
check(fr["tetes"]["confirmation"] == "aucune", "confirmation lue")
check(fr["chaudiere"]["minuterie_interne"] == {"actif": False, "minutes": 10, "ieee": None}, "défaut : minuterie inactive")
check(fr["options"]["gaz"] is None and fr["options"]["piles"] is False and fr["options"]["essais"] is True, "défauts des options")
check(fr["options"]["piece_reference_humidite"] == "sejour", "défaut : référence d'humidité = 1re pièce (sans humidité)")
check(fr["notifications"]["services"] == [] and fr["exterieur"]["sonde"] is None, "défauts : notifications et sonde extérieure")
check(fr["meteo"]["nebulosite"] is None and fr["meteo"]["uv"] is None, "défauts : météo facultative")
check(fr["pieces"]["bureau"]["nom"] == "bureau" and fr["pieces"]["bureau"]["sonde_nom"] == "Thermomètre bureau",
      "défaut : nom et nom de sonde")
check(fr["pieces"]["bureau"]["tolerance_ouverte"] == 1.5 and fr["pieces"]["bureau"]["g_transmis"] == "auto", "défauts d'une pièce")
check(fr["pieces"]["sejour"]["tetes"][1]["decalage_entite"] is None, "défaut : tête sans entité de décalage")
check(fr["pieces"]["chambre"]["fenetres"][0]["transmission_volet_ferme"] == 0.15, "défaut : transmission volet fermé 0,15")
check(fe["options"]["piece_reference_humidite"] == "sejour", "exemple : référence d'humidité = séjour")
check(fp["options"]["piece_reference_humidite"] == "piece_de_vie", "plancher : référence d'humidité explicite")
# Référence d'humidité par défaut : 1re pièce qui a un capteur d'humidité
brut = variante(RADIATEURS, poser(["options", "humidite"], True))
brut["pieces"]["chambre"]["humidite"] = "sensor.test_chambre_humidite"
f, e = cf.charger(brut)
check(e == [] and f["options"]["piece_reference_humidite"] == "chambre", "référence d'humidité par défaut = 1re pièce avec capteur")
# Normalisation des booléens
brut = variante(PLANCHER, poser(["options", "volets"], "oui"))
brut["options"]["piles"] = "Off"
brut["options"]["essais"] = "ON"
f, e = cf.charger(brut)
check(e == [] and f["options"]["volets"] is True and f["options"]["piles"] is False and f["options"]["essais"] is True,
      "booléens « oui / Off / ON » normalisés (%s)" % e)
brut = variante(PLANCHER, poser(["pieces", "cuisine", "g_transmis"], "AUTO"))
f, e = cf.charger(brut)
check(e == [] and f["pieces"]["cuisine"]["g_transmis"] == "auto", "g_transmis « AUTO » accepté")
# Entiers et flottants : mêmes dérivations
brut = variante(PLANCHER, poser(["tetes", "consigne_ouverture"], 30.0))
f, e = cf.charger(brut)
check(e == [] and cf.empreinte(f) == cf.empreinte(fp), "30 et 30.0 : même empreinte")

# ------------------------------------------------------------
# Règles de validation : un cas invalide par règle
# ------------------------------------------------------------
check(a_erreur(None, "Fiche absente"), "fiche None -> « Fiche absente »")
check(a_erreur(variante(PLANCHER, poser(["version_fiche"], 2)), "version_fiche"), "version_fiche inconnue")
check(a_erreur(variante(PLANCHER, poser(["version_fiche"], True)), "version_fiche"), "version_fiche booléenne")
check(a_erreur(variante(PLANCHER, poser(["emetteur"], "vapeur")), "emetteur"), "émetteur inconnu")
check(a_erreur(variante(PLANCHER, poser(["emetteur"], "SUPPRIMER")), "emetteur"), "émetteur absent")
check(a_erreur(variante(PLANCHER, poser(["pieces"], {})), "au moins une pièce"), "0 pièce")
trop = {}
for i in range(13):
    trop["p%d" % i] = copy.deepcopy(PLANCHER["pieces"]["chambre_2"])
    trop["p%d" % i]["tetes"][0]["entite"] = "climate.test_x_%d" % i
    trop["p%d" % i]["tetes"][0]["decalage_entite"] = "number.test_x_%d" % i
check(a_erreur(variante(PLANCHER, poser(["pieces"], trop)), "maximum"), "13 pièces : trop")
douze = {}
for i in range(12):
    douze["p%d" % i] = copy.deepcopy(PLANCHER["pieces"]["chambre_2"])
    douze["p%d" % i]["tetes"][0]["entite"] = "climate.test_x_%d" % i
    douze["p%d" % i]["tetes"][0]["decalage_entite"] = "number.test_x_%d" % i
    douze["p%d" % i]["chaudiere_seule_limitee"] = False
brut = variante(PLANCHER, poser(["pieces"], douze))
brut["chaudiere"]["piece_securite"] = "p0"
brut["options"]["piece_reference_humidite"] = "p0"
f, e = cf.charger(brut)
check(e == [] and len(f["pieces"]) == 12, "12 pièces valides (%s)" % e)
check(a_erreur(variante(PLANCHER, lambda b: b["pieces"].update({"Mauvaise-Cle": b["pieces"]["cuisine"]})), "Clé de pièce invalide"),
      "clé de pièce invalide (majuscule, tiret)")
check(a_erreur(variante(PLANCHER, lambda b: b["pieces"].update({"1abc": copy.deepcopy(b["pieces"]["cuisine"])})), "Clé de pièce invalide"),
      "clé de pièce commençant par un chiffre")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "sonde"], "SUPPRIMER")), "cuisine.sonde"), "pièce sans sonde")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes"], [])), "cuisine.tetes"), "pièce sans tête")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "calendrier"], "Z9")), "cuisine.calendrier"),
      "calendrier de pièce hors calendrier.zones")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "sonde"], "climate.test_cuisine")), "cuisine.sonde"),
      "domaine de la sonde (sensor attendu)")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "relais"], "sensor.test_chaudiere")), "chaudiere.relais"),
      "domaine du relais (switch attendu)")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "relais"], "SUPPRIMER")), "chaudiere.relais"), "relais obligatoire")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "relais"], "switch.Test Chaudiere")), "chaudiere.relais"),
      "identifiant d'entité mal formé")
check(a_erreur(variante(PLANCHER, poser(["calendrier", "entite"], "switch.test_chauffage")), "calendrier.entite"),
      "domaine du calendrier")
check(a_erreur(variante(PLANCHER, poser(["calendrier", "zones"], [])), "calendrier.zones"), "zones de calendrier vides")
check(a_erreur(variante(PLANCHER, poser(["calendrier", "zones"], ["Z1", "Z1", "Z2", "Z3"])), "double"), "zone en double")
check(a_erreur(variante(PLANCHER, poser(["meteo", "previsions"], "sensor.test_previsions")), "meteo.previsions"),
      "domaine des prévisions (weather)")
check(a_erreur(variante(PLANCHER, poser(["meteo", "previsions"], "SUPPRIMER")), "meteo.previsions"), "prévisions obligatoires")
check(a_erreur(variante(PLANCHER, poser(["meteo", "nebulosite"], "sensor.test_nebulosite")), "meteo.nebulosite"),
      "domaine de la nébulosité (weather)")
check(a_erreur(variante(PLANCHER, poser(["notifications", "services"], ["mobile_app_test"])), "notifications.services"),
      "service de notification sans domaine notify")
check(a_erreur(variante(PLANCHER, poser(["notifications", "services"], "notify.mobile_app_test")), "notifications.services"),
      "services de notification : liste attendue")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes"], [{"entite": "climate.test_tete_piece_de_vie_1"}])),
               "deux pièces"), "une tête dans deux pièces")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes"], [{"entite": "cover.test_tete"}])), "tetes[1].entite"),
      "domaine de la tête (climate)")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes", 0, "decalage_entite"], "sensor.test_d")), "decalage_entite"),
      "domaine du décalage (number)")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "ouverte_sur"], "salon")), "ouverte_sur"),
      "ouverte_sur : pièce inexistante")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "ouverte_sur"], "cuisine")), "ouverte_sur"),
      "ouverte_sur : elle-même")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "piece_securite"], "garage")), "piece_securite"),
      "piece_securite : pièce inexistante")
check(a_erreur(variante(PLANCHER, poser(["options", "piece_reference_humidite"], "garage")), "piece_reference_humidite"),
      "piece_reference_humidite : pièce inexistante")
brut = variante(PLANCHER, poser(["pieces", "cuisine", "humidite"], "SUPPRIMER"))
brut["options"]["piece_reference_humidite"] = "cuisine"
check(a_erreur(brut, "piece_reference_humidite"), "piece_reference_humidite : pièce sans capteur d'humidité")
check(a_erreur(variante(PLANCHER, poser(["options", "humidite"], False)), "exige"), "douche sans options.humidite")
check(a_erreur(variante(PLANCHER, poser(["pieces", "salle_de_bain", "humidite"], "SUPPRIMER")), "douche"), "douche sans capteur")
brut = variante(PLANCHER, poser(["pieces", "chambre_1", "humidite"], "SUPPRIMER"))
check(a_erreur(brut, "occupation_nuit"), "occupation_nuit sans capteur d'humidité")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 0, "orientation": 10}])), "surface"),
      "surface nulle")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": -1, "orientation": 10}])), "surface"),
      "surface négative")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": "2", "orientation": 10}])), "surface"),
      "surface en texte")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 1, "orientation": 361}])), "orientation"),
      "orientation > 360")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 1, "orientation": -5}])), "orientation"),
      "orientation négative")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 1}])), "orientation"),
      "orientation absente")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 1, "orientation": 9, "volet": "switch.a"}])),
               "volet"), "domaine du volet (cover)")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"],
                                        [{"surface": 1, "orientation": 9, "transmission_volet_ferme": 1.5}])),
               "transmission_volet_ferme"), "transmission de volet fermé > 1")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "g_transmis"], "peut-etre")), "g_transmis"), "g_transmis inconnu")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tolerance_ouverte"], -1)), "tolerance_ouverte"),
      "tolérance négative")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "douche"], "peut-etre")), "douche"), "booléen invalide")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "dush"], True)), "Clé inconnue"), "faute de frappe dans une pièce")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "relai"], "switch.x")), "Clé inconnue"), "faute de frappe dans chaudiere")
check(a_erreur(variante(PLANCHER, poser(["optionss"], {})), "Clé inconnue"), "faute de frappe à la racine")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes", 0, "nomm"], "x")), "Clé inconnue"),
      "faute de frappe dans une tête")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "fenetres"], [{"surface": 1, "orientation": 9, "volett": None}])),
               "Clé inconnue"), "faute de frappe dans une fenêtre")
check(a_erreur(variante(PLANCHER, poser(["tetes", "confirmation"], "peut-etre")), "confirmation"), "confirmation inconnue")
check(a_erreur(variante(PLANCHER, poser(["tetes", "consigne_ouverture"], 3)), "consigne_ouverture"),
      "consigne d'ouverture <= fermeture")
check(a_erreur(variante(PLANCHER, poser(["tetes", "decalage"], "moins six")), "tetes.decalage"), "décalage en texte")
brut = variante(PLANCHER, poser(["chaudiere", "minuterie_interne"], {"actif": True, "minutes": 10}))
check(a_erreur(brut, "ieee"), "minuterie active sans ieee")
brut = variante(PLANCHER, poser(["chaudiere", "minuterie_interne"], {"actif": True, "minutes": 0, "ieee": "aa"}))
check(a_erreur(brut, "minutes"), "minuterie de 0 minute")
brut = variante(PLANCHER, poser(["chaudiere", "minuterie_interne"], {"actif": True, "minutes": 5, "ieee": "aa"}))
check(a_erreur(brut, "minutes"), "minuterie de 5 minutes : inférieure au minimum de 6 (renvoi toutes les 5 min)")
brut = variante(PLANCHER, poser(["chaudiere", "minuterie_interne"], {"actif": True, "minutes": 6, "ieee": "aa:bb"}))
f, e = cf.charger(brut)
check(e == [] and f["chaudiere"]["minuterie_interne"] == {"actif": True, "minutes": 6, "ieee": "aa:bb"}, "minuterie active valide (minimum 6 min)")
brut = variante(PLANCHER, poser(["chaudiere", "minuterie_interne"], {"actif": True, "minutes": 110, "ieee": "aa:bb"}))
check(a_erreur(brut, "minutes"), "minuterie de 110 minutes : au-delà de la limite du relais (65535 dixièmes de seconde)")
check(a_erreur(variante(PLANCHER, poser(["options", "gaz"], {"gazpar": "sensor.g"})), "prix_kwh"), "gaz sans prix")
check(a_erreur(variante(PLANCHER, poser(["options", "gaz"], {"gazpar": "sensor.g", "prix_kwh": -1})), "prix_kwh"),
      "gaz : prix négatif")
check(a_erreur(variante(PLANCHER, poser(["options", "gaz"], {"prix_kwh": 0.1})), "gazpar"), "gaz sans capteur")
check(a_erreur(variante(PLANCHER, poser(["options", "gaz"], {"gazpar": "sensor.g", "prix_kwh": 0.1, "debut_journee_h": 25})),
               "debut_journee_h"), "gaz : heure de début > 23")
check(a_erreur(variante(PLANCHER, poser(["options", "gaz"], {"gazpar": "sensor.g", "prix_kwh": 0.1, "prix": 1})), "Clé inconnue"),
      "gaz : clé inconnue")
f, e = cf.charger(variante(PLANCHER, poser(["options", "gaz"], {"gazpar": "sensor.g", "prix_kwh": 0.1})))
check(e == [] and f["options"]["gaz"] == {"gazpar": "sensor.g", "prix_kwh": 0.1, "debut_journee_h": 6}, "gaz : début de journée 6 h par défaut")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"CONSTANTE_INCONNUE": 1})), "reglages"), "reglages : nom inconnu")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"VITESSE_MAX": "vite"})), "reglages.VITESSE_MAX"), "reglages : valeur en texte")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"VITESSE_MAX": [1, 2]})), "reglages.VITESSE_MAX"), "reglages : liste pour un scalaire")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"GRILLE_Q": 3})), "reglages.GRILLE_Q"), "reglages : scalaire pour une grille")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"GRILLE_Q": []})), "reglages.GRILLE_Q"), "reglages : grille vide")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"GRILLE_Q": [1, "a"]})), "reglages.GRILLE_Q"), "reglages : grille non numérique")
check(a_erreur(variante(PLANCHER, poser(["reglages"], {"VITESSE_MAX": True})), "reglages.VITESSE_MAX"), "reglages : booléen refusé")
check(a_erreur(variante(PLANCHER, poser(["reglages"], "x")), "reglages"), "reglages : bloc attendu")

# ------------------------------------------------------------
# Aucune exception sur des entrées absurdes
# ------------------------------------------------------------
absurdes = [[], [1, 2], 42, 3.14, "texte", True, {}, {"pieces": []}, {"pieces": 3}, {"pieces": {"a": 1}},
            {"pieces": {"a": {"tetes": 5, "fenetres": 6}}}, {"calendrier": "x", "chaudiere": 3, "options": [], "meteo": 1},
            {"version_fiche": 1, "emetteur": "plancher", "pieces": {"a": {"tetes": [None, 3, {"entite": 5}],
                                                                         "fenetres": [None, 5, {"surface": []}]}}},
            {1: 2, None: 3}, float("nan"), {"reglages": {"VITESSE_MAX": float("inf")}}]
for valeur in absurdes:
    try:
        fiche, erreurs = cf.charger(valeur)
        # Les fonctions de dérivation doivent aussi rester appelables sur le résultat
        cf.constantes(fiche)
        cf.zones_regulateur(fiche)
        cf.zones_apprentissage(fiche)
        cf.appareils_piles(fiche)
        cf.empreinte(fiche)
        check(len(erreurs) > 0 or valeur == {}, "entrée absurde %r : pas d'exception, erreurs signalées" % (str(valeur)[:40],))
    except Exception as exc:
        check(False, "entrée absurde %r : exception %r" % (str(valeur)[:40], exc))
for valeur in [None, [], 3, "x", {"pieces": 3}]:
    try:
        for nom in ["zones_regulateur", "tetes_regulateur", "decalages", "boutons_thermometres", "thermometres_interieurs",
                    "zones_apprentissage", "transmissions_volet", "zones_dalle", "zones_collecte", "zone_thermique",
                    "zones_calendrier", "petites_pieces", "pieces_ouvertes", "appareils_piles", "services_notification",
                    "constantes", "empreinte"]:
            getattr(cf, nom)(valeur)
        check(True, "dérivations sur %r : pas d'exception" % (valeur,))
    except Exception as exc:
        check(False, "dérivations sur %r : exception %r" % (valeur, exc))

# ------------------------------------------------------------
# Constantes selon l'émetteur
# ------------------------------------------------------------
cp = cf.constantes(fp)
cr = cf.constantes(fr)
# Valeurs du code d'origine (plancher), relevées avant la généralisation
ATTENDU_PLANCHER = {
    "RETARD_REPONSE_DEFAUT_H": 1.5, "VITESSE_MONTEE_DEFAUT": 0.4, "DALLE_FROIDE_MIN": 360.0, "RESTITUTION_DALLE_MIN": 360.0,
    "DERIVE_FENETRE_MIN": 90.0, "DERIVE_FENETRE_MAX_MIN": 360.0, "DERIVE_PLATEAU_MIN": 90.0, "DERIVE_VITESSE_MAX": 1.5,
    "VITESSE_MAX": 3.0, "CHAUFFE_SANS_PROGRES_H": 3.0, "MARGE_PROGRES_APRES_RETARD_H": 2.0, "SAUT_BRUSQUE_C": 0.5,
    "PRECHAUFFE_MAX_H": 30.0, "DALLE_BORNE_H": 2.0,
    "GRILLE_Q": [0.3, 0.45, 0.6, 0.8, 1.0, 1.25, 1.5, 1.8, 2.2, 2.7],
    "GRILLE_TAU": [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.5, 6.0], "GRILLE_THETA": [0, 6, 12, 18, 24],
    "FENETRE_APRES_ARRET_MIN": 360.0, "RELANCE_CLOT_APRES_MIN": 120.0, "INITIALISATION_MIN": 360.0, "DALLE_VIDE_H": 24.0,
    "VITESSE_MAX_SANS_SOURCE": 1.5, "HORIZON_SIMULATION_H": 30.0, "MARGE_ARRIVEE_MIN": 20.0, "ARRIVEE_ERREUR_MAX_MIN": 45.0,
    "MARCHE_CONTINUE_ALERTE_H": 6.0, "OSCILLATION_DEMARRAGES": 5, "DEMARRAGES_JOUR_ALERTE": 20,
    "TOLERANCE_ARRIVEE": 0.3, "MARCHE_JOUR_ALERTE_H": 12.0, "JOURS_APPRENTISSAGE_MIN": 7,     # correctif M2 (P5)
}
ATTENDU_RADIATEURS = {
    "RETARD_REPONSE_DEFAUT_H": 0.25, "VITESSE_MONTEE_DEFAUT": 1.5, "DALLE_FROIDE_MIN": 0, "RESTITUTION_DALLE_MIN": 90,
    "DERIVE_FENETRE_MIN": 30, "DERIVE_FENETRE_MAX_MIN": 120, "DERIVE_PLATEAU_MIN": 30, "DERIVE_VITESSE_MAX": 4.0,
    "VITESSE_MAX": 6.0, "CHAUFFE_SANS_PROGRES_H": 1.5, "MARGE_PROGRES_APRES_RETARD_H": 0.5, "SAUT_BRUSQUE_C": 1.0,
    "PRECHAUFFE_MAX_H": 8, "DALLE_BORNE_H": 1.0,
    "GRILLE_Q": [0.5, 0.8, 1.2, 1.6, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5],
    "GRILLE_TAU": [0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0], "GRILLE_THETA": [0, 1, 2, 3, 4, 6],
    "FENETRE_APRES_ARRET_MIN": 120, "RELANCE_CLOT_APRES_MIN": 45, "INITIALISATION_MIN": 120, "DALLE_VIDE_H": 4,
    "VITESSE_MAX_SANS_SOURCE": 4.0, "HORIZON_SIMULATION_H": 8, "MARGE_ARRIVEE_MIN": 10, "ARRIVEE_ERREUR_MAX_MIN": 20,
    "MARCHE_CONTINUE_ALERTE_H": 4, "OSCILLATION_DEMARRAGES": 8, "DEMARRAGES_JOUR_ALERTE": 40,
    "TOLERANCE_ARRIVEE": 0.3, "MARCHE_JOUR_ALERTE_H": 12.0, "JOURS_APPRENTISSAGE_MIN": 7,     # correctif M2 (P5)
}
check(cp == ATTENDU_PLANCHER, "constantes plancher = valeurs du code d'origine")
check(cr == ATTENDU_RADIATEURS, "constantes radiateurs = table de la spécification")
check(set(cp) == set(cr), "mêmes noms de constantes pour les deux émetteurs")
cp["GRILLE_Q"].append(99)
check(cf.constantes(fp)["GRILLE_Q"][-1] == 2.7, "constantes() renvoie des copies (grille non partagée)")

brut = variante(RADIATEURS, poser(["reglages"], {"RETARD_REPONSE_DEFAUT_H": 0.5, "GRILLE_THETA": [0, 2, 4]}))
f, e = cf.charger(brut)
c = cf.constantes(f)
check(e == [] and c["RETARD_REPONSE_DEFAUT_H"] == 0.5 and c["GRILLE_THETA"] == [0, 2, 4], "reglages surchargent les constantes")
check(c["VITESSE_MONTEE_DEFAUT"] == 1.5, "reglages : les autres constantes restent celles de l'émetteur")

# ------------------------------------------------------------
# Dérivations pour la fiche plancher = anciens dictionnaires (aux noms d'entités près)
# ------------------------------------------------------------
check(cf.zones_regulateur(fp) == {
    "piece_de_vie": {"libelle": "pièce de vie", "sonde_libelle": "Thermomètre séjour", "calendrier": "Z1",
                     "sonde": "sensor.test_piece_de_vie_temperature",
                     "tetes": ["climate.test_tete_piece_de_vie_1", "climate.test_tete_piece_de_vie_2"], "modele": "piece_de_vie"},
    "cuisine": {"libelle": "cuisine", "sonde_libelle": "Thermomètre cuisine", "calendrier": "Z1",
                "sonde": "sensor.test_cuisine_temperature", "tetes": ["climate.test_tete_cuisine_1"], "modele": "cuisine"},
    "chambre_1": {"libelle": "chambre 1", "sonde_libelle": "Thermomètre chambre 1", "calendrier": "Z1",
                  "sonde": "sensor.test_chambre_1_temperature", "tetes": ["climate.test_tete_chambre_1_1"], "modele": "chambre_1"},
    "chambre_2": {"libelle": "chambre 2", "sonde_libelle": "Capteur chambre 2", "calendrier": "Z2",
                  "sonde": "sensor.test_chambre_2_temperature", "tetes": ["climate.test_tete_chambre_2_1"], "modele": "chambre_2"},
    "salle_de_bain": {"libelle": "salle de bain", "sonde_libelle": "Thermomètre salle de bain", "calendrier": "Z3",
                      "sonde": "sensor.test_salle_de_bain_temperature", "tetes": ["climate.test_tete_salle_de_bain_1"],
                      "modele": "salle_de_bain", "humidite_douche": "sensor.test_salle_de_bain_humidite"},
}, "zones_regulateur = regulateur.ZONES")
check(cf.tetes_regulateur(fp) == {
    "climate.test_tete_piece_de_vie_1": {"libelle": "salon", "pile": "tete_piece_de_vie_1", "bouton": "input_button.piles_tete_piece_de_vie_1"},
    "climate.test_tete_piece_de_vie_2": {"libelle": "séjour", "pile": "tete_piece_de_vie_2", "bouton": "input_button.piles_tete_piece_de_vie_2"},
    "climate.test_tete_cuisine_1": {"libelle": "cuisine", "pile": "tete_cuisine_1", "bouton": "input_button.piles_tete_cuisine_1"},
    "climate.test_tete_chambre_1_1": {"libelle": "chambre 1", "pile": "tete_chambre_1_1", "bouton": "input_button.piles_tete_chambre_1_1"},
    "climate.test_tete_chambre_2_1": {"libelle": "chambre 2", "pile": "tete_chambre_2_1", "bouton": "input_button.piles_tete_chambre_2_1"},
    "climate.test_tete_salle_de_bain_1": {"libelle": "salle de bain", "pile": "tete_salle_de_bain_1",
                                          "bouton": "input_button.piles_tete_salle_de_bain_1"},
}, "tetes_regulateur = regulateur.TETES (forme)")
check(cf.decalages(fp) == {
    "climate.test_tete_piece_de_vie_1": "number.test_tete_piece_de_vie_1_decalage",
    "climate.test_tete_piece_de_vie_2": "number.test_tete_piece_de_vie_2_decalage",
    "climate.test_tete_cuisine_1": "number.test_tete_cuisine_1_decalage",
    "climate.test_tete_chambre_1_1": "number.test_tete_chambre_1_1_decalage",
    "climate.test_tete_chambre_2_1": "number.test_tete_chambre_2_1_decalage",
    "climate.test_tete_salle_de_bain_1": "number.test_tete_salle_de_bain_1_decalage",
}, "decalages = regulateur.DECALAGES")
check(cf.decalages(fr) == {}, "decalages : aucune entité déclarée -> {}")
attendus_boutons = {}
for piece_b in ["piece_de_vie", "cuisine", "chambre_1", "chambre_2", "salle_de_bain"]:
    attendus_boutons["input_button.piles_" + "thermometre_" + piece_b] = piece_b
check(cf.boutons_thermometres(fp) == attendus_boutons, "boutons_thermometres = PILES_BOUTONS_THERMOMETRES")
check(cf.thermometres_interieurs(fp) == ["thermometre_piece_de_vie", "thermometre_cuisine", "thermometre_chambre_1",
                                         "thermometre_chambre_2", "thermometre_salle_de_bain"], "thermometres_interieurs")
check(cf.zones_apprentissage(fp) == {
    "piece_de_vie": {"sonde": "sensor.test_piece_de_vie_temperature", "humidite": "sensor.test_piece_de_vie_humidite",
                     "vitrages": [[2.8, 117, "cover.test_piece_de_vie_1"], [4.6, 304, "cover.test_piece_de_vie_2"]]},
    "cuisine": {"sonde": "sensor.test_cuisine_temperature", "humidite": "sensor.test_cuisine_humidite",
                "vitrages": [[1.33, 208, "cover.test_cuisine_1"], [0.84, 293, "cover.test_cuisine_2"]]},
    "chambre_1": {"sonde": "sensor.test_chambre_1_temperature", "humidite": "sensor.test_chambre_1_humidite",
                  "vitrages": [[0.66, 310, "cover.test_chambre_1_1"]], "g_transmis": False, "occupation_nuit": True},
    "chambre_2": {"sonde": "sensor.test_chambre_2_temperature", "humidite": "sensor.test_chambre_2_humidite",
                  "vitrages": [[0.66, 120, "cover.test_chambre_2_1"]], "g_transmis": False},
    "salle_de_bain": {"sonde": "sensor.test_salle_de_bain_temperature", "humidite": "sensor.test_salle_de_bain_humidite",
                      "vitrages": [[0.44, 310, "cover.test_salle_de_bain_1"]], "g_transmis": False},
}, "zones_apprentissage = apprentissage.ZONES (g_transmis « auto » : faux sous 1 m² de vitrage)")
sans_volets = cf.zones_apprentissage(cf.charger(variante(PLANCHER, poser(["options", "volets"], False)))[0])
check(sans_volets["cuisine"]["vitrages"] == [[1.33, 208, None], [0.84, 293, None]], "options.volets faux : volet None")
check(cf.transmissions_volet(fp)["piece_de_vie"] == [0.15, 0.15], "transmissions_volet : 0,15 par défaut")
brut = variante(PLANCHER, poser(["pieces", "cuisine", "g_transmis"], False))
check("g_transmis" in cf.zones_apprentissage(cf.charger(brut)[0])["cuisine"], "g_transmis false explicite : clé publiée")
brut = variante(PLANCHER, poser(["pieces", "chambre_2", "g_transmis"], True))
check("g_transmis" not in cf.zones_apprentissage(cf.charger(brut)[0])["chambre_2"], "g_transmis true : clé absente (défaut du code)")
check(cf.zones_dalle(fp) == {
    "piece_de_vie": {"sonde": "sensor.test_piece_de_vie_temperature", "humidite": "sensor.test_piece_de_vie_humidite"},
    "cuisine": {"sonde": "sensor.test_cuisine_temperature", "humidite": "sensor.test_cuisine_humidite"},
    "chambre_1": {"sonde": "sensor.test_chambre_1_temperature", "humidite": "sensor.test_chambre_1_humidite"},
    "chambre_2": {"sonde": "sensor.test_chambre_2_temperature", "humidite": "sensor.test_chambre_2_humidite"},
    "salle_de_bain": {"sonde": "sensor.test_salle_de_bain_temperature", "humidite": "sensor.test_salle_de_bain_humidite"},
}, "zones_dalle = modele_dalle.ZONES")
check(cf.zones_dalle(fr)["sejour"] == {"sonde": "sensor.test_sejour_temperature", "humidite": None},
      "zones_dalle : sans humidité -> None")
check(cf.zones_collecte(fp) == {
    "piece_de_vie_1": {"sonde": "sensor.test_piece_de_vie_temperature", "thermostat": "climate.test_tete_piece_de_vie_1"},
    "piece_de_vie_2": {"sonde": "sensor.test_piece_de_vie_temperature", "thermostat": "climate.test_tete_piece_de_vie_2"},
    "cuisine_1": {"sonde": "sensor.test_cuisine_temperature", "thermostat": "climate.test_tete_cuisine_1"},
    "chambre_1_1": {"sonde": "sensor.test_chambre_1_temperature", "thermostat": "climate.test_tete_chambre_1_1"},
    "chambre_2_1": {"sonde": "sensor.test_chambre_2_temperature", "thermostat": "climate.test_tete_chambre_2_1"},
    "salle_de_bain_1": {"sonde": "sensor.test_salle_de_bain_temperature", "thermostat": "climate.test_tete_salle_de_bain_1"},
}, "zones_collecte : une entrée par tête")
check(cf.zone_thermique(fp) == {"piece_de_vie_1": "piece_de_vie", "piece_de_vie_2": "piece_de_vie", "cuisine_1": "cuisine",
                                "chambre_1_1": "chambre_1", "chambre_2_1": "chambre_2", "salle_de_bain_1": "salle_de_bain"},
      "zone_thermique = THERMAL_ZONE")
check(cf.zones_calendrier(fp) == ["Z1", "Z2", "Z3"] and cf.zones_calendrier(fr) == ["Z1"], "zones_calendrier")
check(cf.petites_pieces(fp) == ["cuisine", "chambre_2"] and cf.petites_pieces(fr) == [], "petites_pieces = PETITES_PIECES")
check(cf.pieces_ouvertes(fp) == {"cuisine": ["piece_de_vie", 1.5]} and cf.pieces_ouvertes(fr) == {}, "pieces_ouvertes")
check(cf.services_notification(fp) == ["mobile_app_test"] and cf.services_notification(fr) == [], "services_notification")
ap = cf.appareils_piles(fp)
check(list(ap) == ["tete_piece_de_vie_1", "tete_piece_de_vie_2", "tete_cuisine_1", "tete_chambre_1_1", "tete_chambre_2_1",
                   "tete_salle_de_bain_1", "thermometre_piece_de_vie", "thermometre_cuisine", "thermometre_chambre_1",
                   "thermometre_chambre_2", "thermometre_salle_de_bain", "thermometre_exterieur"], "appareils_piles : clés")
check(ap["tete_cuisine_1"]["principale"] == "climate.test_tete_cuisine_1" and ap["tete_cuisine_1"]["famille"] == "tete"
      and ap["tete_cuisine_1"]["entites"] == ["climate.test_tete_cuisine_1", "number.test_tete_cuisine_1_decalage"],
      "appareils_piles : tête")
check(ap["thermometre_cuisine"]["entites"] == ["sensor.test_cuisine_temperature", "sensor.test_cuisine_humidite"]
      and ap["thermometre_exterieur"]["famille"] == "exterieur", "appareils_piles : thermomètres")
check("thermometre_exterieur" not in cf.appareils_piles(fr), "appareils_piles : pas de sonde extérieure -> pas d'appareil")
check(ap["tete_cuisine_1"]["rssi"] == "sensor.test_tete_cuisine_1_rssi" and ap["tete_cuisine_1"]["defaut"] == "binary_sensor.test_tete_cuisine_1_defaut"
      and ap["tete_cuisine_1"]["batterie"] is None and ap["thermometre_cuisine"]["batterie"] == "sensor.test_cuisine_batterie"
      and ap["thermometre_exterieur"]["lqi"] == "sensor.test_exterieur_lqi", "appareils_piles : capteurs de batterie, de signal et de défaut de la fiche")
apr = cf.appareils_piles(fr)
check(apr["tete_sejour_1"]["rssi"] is None and apr["thermometre_sejour"]["batterie"] is None, "appareils_piles : capteurs facultatifs absents -> None")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "sonde_rssi"], "switch.mauvais")), "sonde_rssi"), "capteur de signal : mauvais domaine refusé")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "tetes", 0, "defaut"], "sensor.x")), "defaut"), "capteur de défaut : binary_sensor exigé")
# Les boutons de piles cités par tetes_regulateur et boutons_thermometres sont tous distincts
boutons = []
for t in cf.tetes_regulateur(fp).values():
    boutons.append(t["bouton"])
for b in cf.boutons_thermometres(fp):
    boutons.append(b)
check(len(boutons) == len(set(boutons)), "boutons de piles distincts")

# ------------------------------------------------------------
# Empreinte
# ------------------------------------------------------------
check(isinstance(cf.empreinte(fp), int) and cf.empreinte(fp) == cf.empreinte(cf.charger(PLANCHER)[0]), "empreinte stable")
check(cf.empreinte(fp) != cf.empreinte(fr) and cf.empreinte(fr) != cf.empreinte(fe), "empreintes différentes selon la fiche")
brut = variante(PLANCHER, poser(["tetes", "decalage"], -5))
check(cf.empreinte(cf.charger(brut)[0]) != cf.empreinte(fp), "empreinte change avec une valeur")
brut = copy.deepcopy(PLANCHER)
brut["pieces"] = {k: brut["pieces"][k] for k in reversed(list(brut["pieces"]))}
check(cf.empreinte(cf.charger(brut)[0]) == cf.empreinte(fp), "empreinte indépendante de l'ordre des clés de dictionnaire")

# ------------------------------------------------------------
# Modes de chauffe : rôle des têtes, commande de la chaudière, sonde déportée
# ------------------------------------------------------------
AUTONOME = lire("tests/fiches/radiateurs_consigne_autonome.yaml")
MIXTE = lire("tests/fiches/mixte_relais.yaml")
fa, ea = cf.charger(AUTONOME)
fm, em = cf.charger(MIXTE)
check(ea == [], "fiche radiateurs consigne + chaudière autonome valide (%s)" % ea)
check(em == [], "fiche mixte vanne/consigne + relais valide (%s)" % em)

# Défauts : une fiche sans les clés nouvelles = vanne + relais
for nom, fiche in [["plancher", fp], ["radiateurs", fr], ["exemple", fe]]:
    check(fiche["chaudiere"]["commande"] == "relais" and fiche["chaudiere"]["marche"] is None, "défaut %s : commande relais, pas de capteur de marche" % nom)
    check(fiche["tetes"]["role"] == "vanne", "défaut %s : rôle vanne" % nom)
    check(cf.commande_chaudiere(fiche) == "relais", "défaut %s : commande_chaudiere = relais" % nom)
    roles = cf.roles_zones(fiche)
    tous_vanne = True
    for cle in fiche["pieces"]:
        if roles.get(cle) != "vanne" or fiche["pieces"][cle]["role_tetes"] is not None:
            tous_vanne = False
    check(tous_vanne and list(roles) == list(fiche["pieces"]), "défaut %s : toutes les pièces en rôle vanne" % nom)
    check(cf.sondes_deportees(fiche) == {}, "défaut %s : aucune sonde déportée" % nom)
check(list(cf.decalages(fp)) == list(cf.tetes_regulateur(fp)), "défaut plancher : décalages de toutes les têtes (identique à avant)")
vide, _ = cf.charger({})
check(vide["chaudiere"]["commande"] == "relais" and vide["tetes"]["role"] == "vanne" and cf.commande_chaudiere(vide) == "relais"
      and cf.roles_zones(vide) == {} and cf.sondes_deportees(vide) == {}, "fiche vide : défauts des modes, dérivations sans exception")
# L'empreinte d'une fiche qui n'emploie pas les modes ne dépend pas des clés par défaut ajoutées
fp_sans = copy.deepcopy(fp)
del fp_sans["chaudiere"]["commande"], fp_sans["chaudiere"]["marche"], fp_sans["tetes"]["role"]
for cle in fp_sans["pieces"]:
    del fp_sans["pieces"][cle]["role_tetes"]
    for t in fp_sans["pieces"][cle]["tetes"]:
        for k in ["sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"]:
            del t[k]
check(cf.empreinte(fp) == cf.empreinte(fp_sans), "empreinte : inchangée par les clés des modes à leur défaut")
check(cf.empreinte(fa) != cf.empreinte(fr) and cf.empreinte(fm) != cf.empreinte(fp), "empreinte : change quand un mode est employé")

# Dérivations sur les fiches de modes
check(fa["chaudiere"]["commande"] == "aucune" and fa["chaudiere"]["relais"] is None
      and fa["chaudiere"]["marche"] == "binary_sensor.test_chaudiere_marche", "autonome : commande aucune, pas de relais, capteur de marche lu")
check(cf.commande_chaudiere(fa) == "aucune" and cf.commande_chaudiere(fm) == "relais", "commande_chaudiere")
check(cf.roles_zones(fa) == {"sejour": "consigne", "chambre": "consigne", "bureau": "consigne"}, "roles_zones : rôle commun consigne")
check(cf.roles_zones(fm) == {"sejour": "vanne", "chambre": "vanne", "bureau": "consigne"}, "roles_zones : surcharge par pièce")
check(cf.sondes_deportees(fa) == {
    "climate.test_tete_sejour_1": {"piece": "sejour", "valeur": "number.test_tete_sejour_1_sonde",
                                   "choix": "switch.test_tete_sejour_1_sonde_externe", "externe": None, "interne": None},
    "climate.test_tete_chambre_1": {"piece": "chambre", "valeur": "number.test_tete_chambre_1_sonde",
                                    "choix": "select.test_tete_chambre_1_choix_sonde", "externe": "external", "interne": "internal"}},
      "sondes_deportees : sonde + interrupteur, sonde + liste, tête sans sonde absente")
check(cf.sondes_deportees(fm) == {"climate.test_tete_bureau_1": {"piece": "bureau", "valeur": "number.test_tete_bureau_1_sonde",
                                                                  "choix": None, "externe": None, "interne": None}},
      "sondes_deportees : sonde sans entité de choix")
check(list(cf.decalages(fm)) == ["climate.test_tete_sejour_1", "climate.test_tete_chambre_1"],
      "decalages : la tête de rôle consigne est écartée, les têtes vanne gardées")
check(cf.decalages(fa) == {}, "decalages : aucune tête vanne, aucun décalage")
check(cf.petites_pieces(fa) == [] and len(cf.tetes_regulateur(fa)) == 3, "autres dérivations inchangées sur la fiche autonome")

# Validation : chaque règle, un cas accepté et un cas refusé
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "commande"], "radio")), "chaudiere.commande"), "commande inconnue refusée")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "relais"], "SUPPRIMER")), "chaudiere.relais"), "commande relais sans relais refusée (règle d'avant)")
check(cf.charger(variante(PLANCHER, poser(["chaudiere", "commande"], "relais")))[1] == [], "commande relais explicite acceptée")
check(a_erreur(variante(AUTONOME, poser(["chaudiere", "relais"], "switch.test_chaudiere")), "interdit"), "aucune + relais refusé")
check(cf.charger(variante(AUTONOME, poser(["chaudiere", "relais"], None)))[1] == [], "aucune + relais nul accepté")
check(cf.charger(variante(AUTONOME, poser(["chaudiere", "marche"], "SUPPRIMER")))[1] == [], "aucune sans capteur de marche acceptée")
check(cf.charger(variante(AUTONOME, poser(["chaudiere", "marche"], "SUPPRIMER")))[0]["chaudiere"]["marche"] is None, "capteur de marche absent : None")
check(a_erreur(variante(AUTONOME, poser(["chaudiere", "marche"], "sensor.test_chaudiere_marche")), "binary_sensor"), "marche d'un autre domaine refusé")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "marche"], "binary_sensor.test_chaudiere_marche")), "inutile avec un relais"), "marche avec relais refusée")
check(a_erreur(variante(AUTONOME, poser(["chaudiere", "minuterie_interne"], {"actif": True, "ieee": "00:11"})), "impossible"), "minuterie active + aucune refusée")
check(cf.charger(variante(AUTONOME, poser(["chaudiere", "minuterie_interne"], {"actif": False})))[1] == [], "minuterie inactive + aucune acceptée")
check(a_erreur(variante(PLANCHER, poser(["tetes", "role"], "pilote")), "tetes.role"), "rôle inconnu refusé")
check(a_erreur(variante(PLANCHER, poser(["pieces", "cuisine", "role_tetes"], "pilote")), "role_tetes"), "rôle de pièce inconnu refusé")
check(cf.charger(variante(PLANCHER, poser(["pieces", "cuisine", "role_tetes"], "vanne")))[1] == [], "rôle de pièce vanne accepté")
check(cf.charger(variante(PLANCHER, poser(["pieces", "cuisine", "role_tetes"], None)))[1] == [], "rôle de pièce nul accepté (rôle commun)")
check(a_erreur(variante(RADIATEURS, poser(["tetes", "role"], "consigne")), "hvac_action"), "confirmation aucune + rôle commun consigne refusée")
check(a_erreur(variante(RADIATEURS, poser(["pieces", "chambre", "role_tetes"], "consigne")), "pièce chambre"), "confirmation aucune + une pièce consigne refusée")
check(cf.charger(variante(variante(RADIATEURS, poser(["tetes", "role"], "consigne")), poser(["tetes", "confirmation"], "hvac_action")))[1] == [],
      "rôle consigne avec hvac_action accepté")
tete_vanne = variante(PLANCHER, poser(["pieces", "cuisine", "tetes"], [{"entite": "climate.test_tete_cuisine_1", "sonde_deportee": "number.test_x"}]))
check(a_erreur(tete_vanne, "sonde_deportee"), "sonde déportée sur une tête vanne refusée")
tete_ok = variante(MIXTE, poser(["pieces", "bureau", "tetes", 0, "sonde_deportee"], "sensor.test_x"))
check(a_erreur(tete_ok, "number"), "sonde déportée d'un autre domaine que number refusée")
check(a_erreur(variante(AUTONOME, poser(["pieces", "sejour", "tetes", 0, "sonde_deportee"], None)), "exige"), "choix sans sonde déportée refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "sejour", "tetes", 0, "sonde_deportee_choix"], "number.test_x")), "sonde_deportee_choix"), "choix d'un domaine inconnu refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "tetes", 0, "choix_externe"], "SUPPRIMER")), "obligatoires"), "select sans choix_externe refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "tetes", 0, "choix_interne"], "SUPPRIMER")), "obligatoires"), "select sans choix_interne refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "tetes", 0, "choix_interne"], "  ")), "obligatoires"), "select avec option vide refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "tetes", 0, "choix_interne"], "external")), "différents"), "options identiques refusées")
check(a_erreur(variante(AUTONOME, poser(["pieces", "sejour", "tetes", 0, "choix_externe"], "external")), "select"), "switch avec option refusé")
check(a_erreur(variante(AUTONOME, poser(["pieces", "bureau", "tetes", 0, "choix_externe"], "external")), "exigent"), "option sans choix refusée")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "tetes", 0, "choix_externe"], 5)), "texte non vide"), "option non textuelle refusée")
check(a_erreur(variante(MIXTE, poser(["pieces", "bureau", "tetes", 0, "mode"], "x")), "Clé inconnue"), "clé de tête inconnue toujours refusée")
check(a_erreur(variante(PLANCHER, poser(["chaudiere", "mode"], "x")), "Clé inconnue"), "clé de chaudière inconnue toujours refusée")
check(cf.charger(variante(AUTONOME, poser(["pieces", "sejour", "tetes", 0, "sonde_deportee_choix"], "SUPPRIMER")))[1] == [], "sonde déportée sans choix acceptée")
check(a_erreur(variante(AUTONOME, poser(["pieces", "chambre", "role_tetes"], "vanne")), "sonde_deportee"), "sonde déportée sur une pièce repassée en vanne refusée")
check(cf.constantes(fa)["VITESSE_MONTEE_DEFAUT"] == cf.CONSTANTES_RADIATEURS["VITESSE_MONTEE_DEFAUT"], "constantes de l'émetteur inchangées en mode consigne")

# ------------------------------------------------------------
# Script fiche.py (avec un pyscript simulé)
# ------------------------------------------------------------
class FakeState:
    def __init__(self):
        self.valeurs, self.attrs = {}, {}

    def set(self, entite, valeur, new_attributes=None):
        self.valeurs[entite] = valeur
        self.attrs[entite] = new_attributes


def executer_script(config):
    st = FakeState()

    class Pyscript:
        pass
    py = Pyscript()
    py.config = config
    g = {"state": st, "pyscript": py, "time_trigger": lambda *a: (lambda f: f), "service": lambda f: f,
         "__name__": "fiche_test"}
    g = moteur_importable.charger_module("fiche", g)
    return st, g


st, g = executer_script({"chauffage": PLANCHER})
etat = st.valeurs.get("pyscript.chauffage_fiche")
attrs = st.attrs.get("pyscript.chauffage_fiche") or {}
check(etat == "ok" and attrs.get("erreurs") == [], "fiche.py : état ok publié dès le chargement")
check(attrs.get("empreinte") == cf.empreinte(fp) and attrs.get("emetteur") == "plancher"
      and attrs.get("pieces") == list(fp["pieces"]) and attrs.get("version_fiche") == 1 and attrs.get("version_code"),
      "fiche.py : attributs (empreinte, émetteur, pièces, versions)")
st, g = executer_script({})
check(st.valeurs.get("pyscript.chauffage_fiche") == "erreur" and "Fiche absente" in " ".join(st.attrs["pyscript.chauffage_fiche"]["erreurs"]),
      "fiche.py : fiche absente -> état erreur")
st, g = executer_script({"chauffage": {"emetteur": "x"}})
check(st.valeurs.get("pyscript.chauffage_fiche") == "erreur" and len(st.attrs["pyscript.chauffage_fiche"]["erreurs"]) > 1,
      "fiche.py : fiche invalide -> état erreur, erreurs listées")
st.valeurs.clear()
g["chauffage_fiche_publier"]()
check(st.valeurs.get("pyscript.chauffage_fiche") == "erreur", "fiche.py : service de republication")

# ------------------------------------------------------------
# Compatibilité pyscript du module et du script (analyse statique)
# ------------------------------------------------------------
for chemin in ["custom_components/chauffage_predictif/moteur/chauffage_fiche.py", "custom_components/chauffage_predictif/moteur/fiche.py"]:
    with open(os.path.join(RACINE, chemin), "rb") as fichier:
        brut_octets = fichier.read()
    texte = brut_octets.decode("utf-8")
    check(not brut_octets.startswith(b"\xef\xbb\xbf"), "%s : pas de BOM" % chemin)
    check(" " not in texte, "%s : pas d'espace insécable" % chemin)
    arbre = ast.parse(texte)
    interdits = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.GeneratorExp, ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await)) or type(noeud).__name__ == "Match":
            interdits.append(type(noeud).__name__)
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Name) and noeud.func.id in ["open", "print", "input", "exec", "eval"]:
            interdits.append(noeud.func.id)
        if isinstance(noeud, ast.ImportFrom) and noeud.level == 1 and noeud.module == "_env":
            continue        # en-tête d'environnement du moteur (seul ajout par rapport à la version pyscript)
        if isinstance(noeud, (ast.Import, ast.ImportFrom)):
            for alias in noeud.names:
                if alias.name.split(".")[0] not in ["math", "chauffage_fiche"]:
                    interdits.append("import " + alias.name)
    check(interdits == [], "%s : aucune construction interdite %s" % (chemin, interdits))
module = open(os.path.join(RACINE, "custom_components/chauffage_predictif/moteur/chauffage_fiche.py"), encoding="utf-8").read()
check("state." not in module and "service." not in module and "log." not in module, "module pur : aucun accès à state / service / log")

print("\nTOUT OK" if ok else "\nÉCHECS")
sys.exit(0 if ok else 1)
