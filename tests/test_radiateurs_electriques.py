"""Banc des radiateurs électriques par relais (radiateurs_electriques.py) : règle de décision du relais, noms d'usage,
identifiants des têtes virtuelles, relais partagés, type de chauffage. Sans Home Assistant."""
import importlib
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
rad = importlib.import_module(P + ".radiateurs_electriques")
cm = importlib.import_module(P + ".config_modele")
cf = moteur_importable.chauffage_fiche()
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("--- Règle de décision du relais ---")
check(rad.relais_ferme(30) is True and rad.relais_ferme(5) is False, "consigne d'ouverture : relais fermé ; de fermeture : ouvert")
check(rad.relais_ferme(17.5) is False and rad.relais_ferme(17.5, temperature=21) is False,
      "consigne intermédiaire sans mesure ou pièce chaude : relais ouvert")
check(rad.relais_ferme(18, temperature=17.5) is True and rad.relais_ferme(18, temperature=18.3) is False,
      "consigne Éco : thermostat simple (sous 17,7 fermé, au-dessus de 18,2 ouvert)")
check(rad.relais_ferme(18, temperature=18.0, ferme_actuel=True) is True and rad.relais_ferme(18, temperature=18.0) is False,
      "dans l'hystérésis : le relais garde son état")
check(rad.relais_ferme(29.6) is True and rad.relais_ferme(5.4) is False, "ordres du moteur reconnus à 0,5 °C près")
check(rad.relais_ferme(20, 25, 15, temperature=22) is False and rad.relais_ferme(24.6, 25, 15) is True,
      "seuils réglés : ordre d'ouverture et thermostat simple")
check(rad.consigne_intermediaire(18) and not rad.consigne_intermediaire(30) and not rad.consigne_intermediaire(5)
      and not rad.consigne_intermediaire(None), "plage du thermostat simple")
check(rad.relais_ferme(None) is None and rad.relais_ferme("abc") is None and rad.relais_ferme(20, None, 5) is None, "consigne illisible : rien décidé")
check(rad.relais_ferme("30") is True, "consigne en texte lue")
check(rad.consignes_tetes({"tetes": {"consigne_ouverture": 28, "consigne_fermeture": 8}}) == (28.0, 8.0)
      and rad.consignes_tetes({}) == (30.0, 5.0) and rad.consignes_tetes({"tetes": {"consigne_ouverture": "x"}}) == (30.0, 5.0),
      "consignes lues dans les options, défauts du moteur sinon")
check(rad.OUVERTURE_DEFAUT_C == cf.CONSIGNE_OUVERTURE_DEFAUT and rad.FERMETURE_DEFAUT_C == cf.CONSIGNE_FERMETURE_DEFAUT,
      "consignes par défaut = celles du moteur")

print("--- Noms d'usage et identifiants ---")
check(rad.nom_tete("séjour", 1) == "Radiateur du séjour" and rad.nom_tete("séjour", 2) == "Radiateur 2 du séjour", "noms de la spécification")
check(rad.nom_tete("cuisine", 1) == "Radiateur de la cuisine" and rad.nom_tete("entrée", 1) == "Radiateur de l'entrée"
      and rad.nom_tete("la salle", 3) == "Radiateur 3 de la salle" and rad.nom_tete("bureau", 1) == "Radiateur du bureau",
      "article selon le nom de la pièce")
check(rad.entite_tete("sejour", 2) == "climate.chauffage_predictif_radiateur_sejour_2", "identifiant fixe de la tête")
check(rad.identifiant_unique("abc", "sejour", 1) == "abc_radiateur_sejour_1", "identifiant unique")
tetes = rad.tetes_virtuelles("sejour", "séjour", ["switch.a", "switch.b"])
check([t["nom"] for t in tetes] == ["Radiateur du séjour", "Radiateur 2 du séjour"] and len(tetes) == 2, "une tête par relais")

print("--- Pièces, relais partagés, type ---")
p = rad.piece_electrique({"nom": "séjour"}, ["switch.a", "switch.a", "switch.b", None, ""], "sejour")
check(p["relais_radiateurs"] == ["switch.a", "switch.b"] and len(p["tetes"]) == 2, "doublons de relais écartés dans une pièce")
pieces = {"sejour": p, "chambre": {"relais_radiateurs": ["switch.b", "switch.c"]}, "bureau": {}}
check(rad.relais_en_double(pieces) == {"switch.b": ["sejour", "chambre"]}, "relais partagé entre deux pièces repéré")
check(rad.relais_pris_ailleurs(["switch.b", "switch.z"], pieces, "sejour") == ["switch.b"]
      and rad.relais_pris_ailleurs(["switch.a"], pieces, "sejour") == [], "relais pris par une autre pièce")
check(rad.tous_les_relais(list(pieces.values())) == ["switch.a", "switch.b", "switch.c"], "tous les relais, sans doublon")
check(rad.type_chauffage({"type_chauffage": "electrique", "emetteur": "radiateurs"}) == "electrique"
      and rad.type_chauffage({"emetteur": "radiateurs"}) == "radiateurs" and rad.type_chauffage({}) == "plancher"
      and rad.type_chauffage({"type_chauffage": "bizarre", "emetteur": "plancher"}) == "plancher"
      and rad.est_electrique({"type_chauffage": "electrique"}) and not rad.est_electrique({"emetteur": "plancher"}), "type de chauffage")

print("--- Fiche du moteur ---")
sous = [{"subentry_type": "piece", "title": "Séjour", "unique_id": "sejour",
         "data": dict(p, cle="sejour", sonde="sensor.test_sejour", calendrier=None)},
        {"subentry_type": "zone", "title": "Jour", "unique_id": "JOUR", "data": {"nom": "Jour", "code": "JOUR", "pieces": ["sejour"]}}]
options = {"emetteur": "radiateurs", "chaudiere": {"commande": "aucune"}, "type_chauffage": "electrique",
           "calendrier": {"entite": "calendar.test"}, "meteo": {"previsions": "weather.test"}}
brut = cm.entree_vers_fiche({}, options, sous)
check("relais_radiateurs" not in brut["pieces"]["sejour"], "relais retirés de la fiche du moteur")
fiche, erreurs = cf.charger(brut)
check(erreurs == [] and [t["entite"] for t in fiche["pieces"]["sejour"]["tetes"]] == [x["entite"] for x in p["tetes"]],
      "fiche valide : les têtes virtuelles sont les têtes du moteur %s" % erreurs[:1])
check(fiche["chaudiere"]["commande"] == "aucune" and fiche["tetes"]["role"] == "vanne" and fiche["tetes"]["confirmation"] == "hvac_action",
      "aucune chaudière commandée, têtes en rôle vanne avec confirmation par hvac_action")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
