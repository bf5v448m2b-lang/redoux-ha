"""Banc pur des suites de l'audit : valeurs de départ des réglages, tolérance d'arrivée, pièce de sécurité,
décalage des têtes appris, appareils des piles à la reprise de mémoire, compte des jours de la dalle, anciens noms d'états.
Aucune importation de Home Assistant. Dates d'exemple en 2043."""
import copy
import importlib
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
rc = importlib.import_module(P + ".reglages_conseilles")
dt_ = importlib.import_module(P + ".decalage_tetes")
cm = importlib.import_module(P + ".config_modele")
tm = importlib.import_module(P + ".transfert_memoire")
descriptions = importlib.import_module(P + ".descriptions")
tableau = importlib.import_module(P + ".tableau")
controles = importlib.import_module(P + ".controles")
fp = importlib.import_module(P + ".flux_pur")
runtime = moteur_importable.runtime()
cf = moteur_importable.chauffage_fiche()
RACINE = os.path.join(ICI, "..")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("--- 1. Valeurs de départ et valeurs conseillées ---")
attendu = {"cycle_min": 15.0, "fenetre_delta": 0.8, "fenetre_duree": 10.0, "attente_solaire": 45.0, "essais_budget_h": 6.0,
           "confort": 20.5, "eco": 17.0, "absent": 10.5, "hors_gel": 10.0}
for ligne in descriptions.NOMBRES:
    suffixe, _nom, mini, maxi, pas, _u, _i, _c = ligne
    d = rc.valeur_depart(suffixe, mini)
    check(d == attendu[suffixe], "%s : départ %s" % (suffixe, d))
    check(mini <= d <= maxi, "%s : départ dans les bornes %s à %s" % (suffixe, mini, maxi))
    check(abs(round(d / pas) * pas - d) < 1e-9, "%s : départ sur un pas de %s" % (suffixe, pas))
check(rc.valeur_depart("inconnu", 7) == 7.0, "réglage sans valeur conseillée : le minimum")
check(rc.valeur_depart("essais_budget_h", 0) == 6.0 and rc.ecarts({"essais_budget_h": 1}) == [] and rc.ecarts({"essais_budget_h": 0}) == [],
      "budget des essais : 6 h au départ, aucun avertissement de valeur basse")
check(rc.ecarts({"cycle_min": 15, "fenetre_delta": 0.8, "fenetre_duree": 10, "attente_solaire": 45}) == [],
      "valeurs conseillées : aucun avertissement")
check(rc.ecarts({"cycle_min": 20, "fenetre_delta": 1.5, "fenetre_duree": 30, "attente_solaire": 90}) == [],
      "valeurs plus hautes : aucun avertissement")
e = rc.ecarts({"cycle_min": "5", "fenetre_delta": 0.3, "fenetre_duree": 10, "attente_solaire": None})
check([x["suffixe"] for x in e] == ["cycle_min", "fenetre_delta"], "cycle et baisse de fenêtre sous le conseil, valeur absente ignorée")
check("Un cycle court fait démarrer la chaudière plus souvent." in e[0]["texte"] and "15 min" in e[0]["texte"],
      "texte du cycle avec la valeur conseillée")
check("prise pour une fenêtre ouverte" in e[1]["texte"] and "0,8 °C" in e[1]["texte"], "texte de la fenêtre avec la valeur conseillée")
check(any("Le chauffage peut démarrer alors que le soleil allait suffire." in x["texte"]
          for x in rc.ecarts({"attente_solaire": 30})), "texte de l'attente du soleil")
check(rc.ecarts({"fenetre_duree": 2})[0]["suffixe"] == "fenetre_duree", "durée de fenêtre sous le conseil signalée")
check(rc.ecarts({"cycle_min": "abc"}) == [] and rc.ecarts(None) == [], "valeur illisible ou absente : aucun avertissement")
p = rc.probleme({"cycle_min": 5})
check(len(p) == 1 and p[0]["id"] == controles.ID_REGLAGE_BAS and p[0]["gravite"] == controles.AVERTISSEMENT
      and not p[0]["corrigeable"], "réparation : avertissement non bloquant")
check(rc.probleme({"cycle_min": 15}) == [], "réparation absente quand la valeur est remontée")
check(controles.est_gere(controles.ID_REGLAGE_BAS), "réparation effacée par le contrôle périodique quand elle disparaît")
texte = p[0]["marqueurs"]["liste"]
for mot in ("input_number", "number.", "sensor.", "cycle_min"):
    check(mot not in texte, "texte sans « %s »" % mot)
check("—" not in texte and "–" not in texte, "texte sans tiret cadratin")

carte = tableau.carte_reglages_bas()
check(carte["type"] == "conditional" and carte["conditions"][0]["condition"] == "or"
      and len(carte["conditions"][0]["conditions"]) == 4, "carte : conditionnelle « ou » sur les quatre réglages")
check(carte["card"]["type"] == "markdown" and "{%" in carte["card"]["content"], "carte : markdown à gabarit")
for c in carte["conditions"][0]["conditions"]:
    check(c["condition"] == "numeric_state" and c["entity"].startswith("number.chauffage_predictif_")
          and c["below"] == rc.conseillee(c["entity"].split("chauffage_predictif_")[1]), "carte : seuil %s" % c["entity"])
check("number." not in carte["card"]["title"], "carte : titre sans identifiant")
carte_e = tableau.carte_reglages_bas(True)
check("chaudière" not in carte_e["card"]["content"] and "relais des radiateurs" in carte_e["card"]["content"],
      "radiateurs électriques : aucune chaudière citée")
check("chaudière" not in rc.liste_texte({"cycle_min": 5}, True) and "chaudière" in rc.liste_texte({"cycle_min": 5}),
      "radiateurs électriques : phrase du cycle adaptée")

print("--- 2. Tolérance d'arrivée 0,5 °C par défaut ---")
check(cm.TOLERANCE_ARRIVEE_DEFAUT == 0.5, "constante de la colle : 0,5")
check(cf.CONSTANTES_PLANCHER["TOLERANCE_ARRIVEE"] == 0.3, "le moteur figé garde 0,3")
sous = [{"subentry_type": "piece", "title": "Salon", "unique_id": "salon",
         "data": {"cle": "salon", "nom": "Salon", "sonde": "sensor.t", "tetes": [{"entite": "climate.a"}]}}]
brut = cm.entree_vers_fiche({}, {"chaudiere": {"relais": "switch.r"}}, sous)
check(brut["reglages"]["TOLERANCE_ARRIVEE"] == 0.5, "rien saisi : 0,5 écrit dans la fiche")
brut = cm.entree_vers_fiche({}, {"reglages": {"TOLERANCE_ARRIVEE": 0.9}}, sous)
check(brut["reglages"]["TOLERANCE_ARRIVEE"] == 0.9, "valeur saisie conservée")
brut = cm.entree_vers_fiche({}, {"reglages": {"TOLERANCE_ARRIVEE": 0.0}}, sous)
check(brut["reglages"]["TOLERANCE_ARRIVEE"] == 0.0, "zéro saisi conservé (limite basse)")
brut = cm.entree_vers_fiche({}, {"reglages": {"VITESSE_MAX": 5, "TOLERANCE_ARRIVEE": None}}, sous)
check(brut["reglages"] == {"VITESSE_MAX": 5, "TOLERANCE_ARRIVEE": 0.5}, "autres réglages avancés conservés, tolérance vide : 0,5")
options = {"reglages": {"VITESSE_MAX": 5}}
cm.entree_vers_fiche({}, options, sous)
check(options == {"reglages": {"VITESSE_MAX": 5}}, "options d'origine non modifiées")

print("--- 3. Pièce de sécurité : une pièce de vie ---")
for texte_, attendu_ in [("Salon", True), ("séjour", True), ("SEJOUR", True), ("Salle à manger", True), ("Pièce de vie", True),
                         ("Living", True), ("Salle de séjour", True), ("salle commune", True), ("Chambre 1", False),
                         ("Cuisine", False), ("Salle de bain", False), ("Salons de jardin", True), ("", False), (None, False),
                         ("Sa lon", False), ("Resalon", False)]:
    check(cm.evoque_piece_de_vie(texte_) is attendu_, "« %s » : pièce de vie %s" % (texte_, attendu_))
P1 = {"chambre": {"nom": "Chambre 1"}, "salon": {"nom": "Salon"}, "cuisine": {"nom": "Cuisine"}}
check(cm.piece_securite_par_defaut(P1) == "salon", "salon avant la première pièce de la liste")
check(cm.piece_securite_par_defaut({"a": {"nom": "Chambre"}, "b": {"nom": "Séjour"}, "c": {"nom": "Salon"}}) == "b",
      "la première pièce de vie de la liste")
check(cm.piece_securite_par_defaut({"a": {"nom": "Pièce A", "zone_ha": "Salle à manger"}, "b": {"nom": "B"}}) == "a",
      "pièce de Home Assistant évoquant une pièce de vie")
check(cm.piece_securite_par_defaut({"a": {"nom": "Chambre"}, "sejour": {"nom": "Pièce"}}) == "sejour", "clé de la pièce")
vitrees = {"a": {"nom": "Chambre", "fenetres": [{"surface": 1.0}]}, "b": {"nom": "Bureau", "fenetres": [{"surface": 2.0}, {"surface": 1.5}]},
           "c": {"nom": "Cuisine", "fenetres": [{"surface": 1.0}]}}
check(cm.piece_securite_par_defaut(vitrees) == "b", "à défaut, la pièce la plus vitrée")
check(cm.piece_securite_par_defaut({"a": {"nom": "A"}, "b": {"nom": "B"}}) == "a", "à défaut, la première pièce")
check(cm.piece_securite_par_defaut({}) is None and cm.piece_securite_par_defaut(None) is None, "aucune pièce : None")
sous2 = [{"subentry_type": "piece", "title": "Chambre", "unique_id": "chambre", "data": {"cle": "chambre", "nom": "Chambre"}},
         {"subentry_type": "piece", "title": "Salon", "unique_id": "salon", "data": {"cle": "salon", "nom": "Salon"}}]
check(cm.entree_vers_fiche({}, {"chaudiere": {"relais": "switch.r"}}, sous2)["chaudiere"]["piece_securite"] == "salon",
      "fiche : pièce de sécurité = salon sans choix")
check(cm.entree_vers_fiche({}, {"chaudiere": {"relais": "switch.r", "piece_securite": "chambre"}}, sous2)["chaudiere"]["piece_securite"]
      == "chambre", "choix de la personne conservé")
check("chaudiere" not in cm.entree_vers_fiche({}, {}, sous2), "pas de section chaudière créée")
champs = fp.f_chaudiere(None, None, None, [("chambre", "Chambre"), ("salon", "Salon")], "salon")
ps = [c for c in champs if c["nom"] == "piece_securite"][0]
check(ps["valeur"] == "salon", "assistant : pièce de vie présélectionnée")
check("Automatique" in dict(ps["options"])[fp.AUCUNE], "libellé du choix automatique")

print("--- 4. Décalage des têtes appris ---")
pieces = {"salon": {"nom": "Salon", "tetes": [{"entite": "climate.t1", "decalage_entite": "number.d1", "nom": "Tête du salon"},
                                              {"entite": "climate.t2"}]},
          "chambre": {"nom": "Chambre", "tetes": [{"entite": "climate.t3", "decalage_entite": "number.d3"}], "role_tetes": "consigne"}}
tetes = dt_.tetes_a_decalage({}, pieces)
check([t["tete"] for t in tetes] == ["climate.t1"], "seules les têtes de rôle vanne avec entité de décalage")
check(dt_.tetes_a_decalage({"type_chauffage": "electrique"}, pieces) == [], "jamais un radiateur électrique")
check(dt_.tetes_a_decalage({"tetes": {"role": "consigne"}}, {"s": pieces["salon"]}) == [], "rôle commun « consigne » : rien")
check(dt_.actif({}, tetes) is True, "cochée par défaut quand une tête a une entité de décalage")
check(dt_.actif({}, []) is False, "pas d'entité de décalage : fonction absente")
check(dt_.actif({"decalage_appris": {"actif": False}}, tetes) is False, "case décochée respectée")
check(dt_.actif({"decalage_appris": {"actif": True}}, tetes) is True, "case cochée respectée")

OK_MESURE = dict(jours_chauffe=["2043-02-08", "2043-02-09", "2043-02-10"], aujourdhui="2043-02-10", temp_tete=26.0, age_tete_min=5.0,
                 temp_piece=20.3, age_piece_min=3.0, consigne_confort=20.5, fenetre_ouverte=False, decalage_actuel=-3.0)


def mesure(**ch):
    d = dict(OK_MESURE)
    d.update(ch)
    return dt_.evaluer_mesure(**d)


check(mesure() == (round((26.0 - 20.3) - (-3.0), 2), None), "mesure valide : écart brut = (tête - pièce) - décalage actuel")
check(mesure(jours_chauffe=["2043-02-10"])[0] is None, "pièce chauffée 1 jour sur 3 : refusée")
check(mesure(jours_chauffe=["2043-02-05", "2043-02-06", "2043-02-10"])[0] is None, "jours trop anciens : refusée")
check(mesure(jours_chauffe=["2043-02-09", "2043-02-10"])[0] is not None, "2 jours sur 3 : acceptée")
check(mesure(age_tete_min=15.0)[0] is None and mesure(age_tete_min=14.9)[0] is not None, "tête : 15 minutes au plus")
check(mesure(age_piece_min=20.0)[0] is None and mesure(age_piece_min=None)[0] is None, "pièce : mesure trop ancienne ou sans âge")
check(mesure(temp_piece=21.1)[0] is None and mesure(temp_piece=20.0)[0] is not None, "pièce à 0,5 °C de la consigne Confort")
check(mesure(temp_piece=19.9)[0] is None, "pièce trop froide : refusée")
check(mesure(fenetre_ouverte=True)[0] is None, "fenêtre ouverte : refusée")
check(mesure(temp_tete=None)[0] is None and mesure(decalage_actuel=None)[0] is None, "mesure manquante : refusée")

m = []
for jour, v in [("2043-02-01", 5.0), ("2043-02-02", 6.0), ("2043-02-03", 5.5), ("2043-02-04", 5.0), ("2043-02-05", 7.0),
                ("2043-02-06", 5.5)]:
    m = dt_.ajouter_mesure(m, jour, v)
check(len(m) == 5 and m[0]["jour"] == "2043-02-02", "5 dernières mesures gardées")
check(dt_.valeur_apprise(m[:2]) is None, "moins de 3 mesures : pas de valeur")
check(dt_.valeur_apprise(m[:3]) == -5.5, "3 mesures : médiane 5,5 -> décalage -5,5")
check(dt_.valeur_apprise(m) == -5.5, "médiane des 5 dernières (6, 5,5, 5, 7, 5,5) = 5,5")
check(dt_.valeur_apprise([{"jour": "j", "valeur": 5.3}] * 3) == -5.5, "arrondi au pas de 0,5 par défaut")
check(dt_.valeur_apprise([{"jour": "j", "valeur": 5.3}] * 3, 1.0) == -5.0, "arrondi au pas de l'entité (1)")
check(dt_.valeur_apprise([{"jour": "j", "valeur": 5.3}] * 3, 0.1) == -5.3, "arrondi au pas de l'entité (0,1)")
check(dt_.valeur_apprise([{"jour": "j", "valeur": 14.0}] * 3, 0.5, -10, 10) == -10.0, "borne basse de l'entité")
check(dt_.valeur_apprise([{"jour": "j", "valeur": -14.0}] * 3, 0.5, -10, 10) == 10.0, "borne haute de l'entité")
check(dt_.valeur_apprise([{"jour": "j", "valeur": 0.1}] * 3) == 0.0 and str(dt_.valeur_apprise([{"jour": "j", "valeur": 0.1}] * 3)) == "0.0",
      "zéro sans signe")
check(dt_.mediane([1, 3]) == 2.0 and dt_.mediane([]) is None, "médiane de deux valeurs et de rien")
check(dt_.a_changer(None, -5.5) and not dt_.a_changer(-5.5, -5.5) and not dt_.a_changer(-5.5, -5.0, 1.0)
      and dt_.a_changer(-5.5, -4.5, 1.0) and dt_.a_changer(-5.5, -5.0, 0.5) and not dt_.a_changer(-5.5, None),
      "changement appliqué seulement s'il atteint un pas")

ENT = {"number.d1", "number.d2"}
APP = {"number.d1": -5.5}
appel = {"entity_id": "number.d1", "value": 0.0}
check(dt_.traiter_appel("number", "set_value", appel, ENT, APP, False, None) == {"entity_id": "number.d1", "value": -5.5},
      "la valeur apprise remplace celle du moteur")
check(appel == {"entity_id": "number.d1", "value": 0.0}, "appel d'origine non modifié")
check(dt_.traiter_appel("number", "set_value", appel, ENT, APP, False, -5.5) is None, "déjà à la valeur apprise : rien n'est envoyé")
check(dt_.traiter_appel("number", "set_value", appel, ENT, APP, False, -5.495) is None, "écart d'arrondi : rien n'est envoyé")
check(dt_.traiter_appel("number", "set_value", appel, ENT, APP, False, -6.0)["value"] == -5.5, "valeur affichée différente : envoi")
sans = {"entity_id": "number.d2", "value": -6.0}
check(dt_.traiter_appel("number", "set_value", sans, ENT, APP, True, None) == sans, "sans valeur apprise : décalage fixe de la personne")
check(dt_.traiter_appel("number", "set_value", sans, ENT, APP, False, None) is None, "sans valeur apprise ni décalage fixe : rien")
autre = {"entity_id": "climate.t1", "temperature": 30}
check(dt_.traiter_appel("climate", "set_temperature", autre, ENT, APP, False, None) == autre, "autre appel : inchangé")
hors = {"entity_id": "number.autre", "value": 1}
check(dt_.traiter_appel("number", "set_value", hors, ENT, APP, False, None) == hors, "autre entité number : inchangée")
check(dt_.traiter_appel("number", "set_value", {"value": 1}, ENT, APP, False, None) == {"value": 1}, "appel sans entité : inchangé")
check(dt_.texte_nombre(-5.5) == "−5,5" and dt_.texte_nombre(0) == "0" and dt_.texte_nombre(1.5) == "1,5", "nombre à la française")
check(dt_.texte_tete(-5.5, [1, 2, 3, 4]) == "Décalage appris : −5,5 °C (4 mesures)", "phrase : valeur apprise")
check(dt_.texte_tete(None, [1]) == "Décalage en cours d'apprentissage (1 mesure sur 3)", "phrase : en cours d'apprentissage")
check(dt_.texte_tete(-3.0, [1]) == "Décalage appris : −3 °C (1 mesure)", "phrase : singulier")
jours = []
for j in ["2043-02-10", "2043-02-10", "2043-02-09"]:
    jours = dt_.noter_chauffe(jours, j)
check(jours == ["2043-02-09", "2043-02-10"], "jours de chauffe sans doublon")
for i in range(1, 12):
    jours = dt_.noter_chauffe(jours, "2043-03-%02d" % i)
check(len(jours) == dt_.JOURS_GARDES, "jours de chauffe gardés : %d" % dt_.JOURS_GARDES)

# Fiche transmise au moteur : valeur de passage seulement si la fonction est active et qu'aucun décalage fixe n'est saisi.
dh = importlib.util.spec_from_file_location("dh_pur", os.path.join(RACINE, "custom_components", "chauffage_predictif", "decalage_tetes_ha.py"))
dh_texte = open(dh.origin, encoding="utf-8").read()
check("DECALAGE_DE_PASSAGE = 0.0" in dh_texte, "valeur de passage nommée et commentée")
check("async_remove" not in dh_texte, "le Store des décalages n'est jamais effacé")

print("--- 5. Appareils des piles à la reprise de mémoire ---")
VIES = [{"id": "tete_atelier_2043-01-05T10:00", "appareil": "tete_atelier", "libelle": "Tête atelier", "famille": "tete", "jours": 40.0},
        {"id": "tete_bureau_2043-01-05T10:00", "appareil": "tete_bureau", "libelle": "Tête bureau", "famille": "tete", "jours": 44.0},
        {"id": "tete_sdb_2043-01-06T09:00", "appareil": "tete_sdb", "libelle": "Tête salle de bain", "famille": "tete", "jours": 38.0}]
suivi = {"pose": "2043-01-05T10:00:00+01:00", "rssi_ref": -58.0, "lqi_ref": 168.0, "bandes": [10, 0, 0, 0]}
mem = {"version_moteur": runtime.VERSION_PERSISTANCE, "enregistre_le": "2043-02-10T08:00:00+01:00",
       "reglages": {"input_button.piles_tete_bureau": {"v": "2043-01-05T10:00:00+01:00", "a": {}, "maj": "2043-01-05T10:00:00+01:00"}},
       "cles": {
           "pyscript.chauffage_modele": {"v": "ok", "maj": "2043-02-10T08:00:00+01:00", "a": {"zones": {"bureau": {"k": 1}}}},
           "pyscript.chauffage_piles_memoire": {"v": "ok", "maj": "2043-02-10T08:00:00+01:00", "a": {
               "version": 2, "alerte_active": "tete_bureau", "maj": "2043-02-10T08:00:00+01:00",
               "appareils": {"tete_bureau": dict(suivi), "tete_atelier": dict(suivi, rssi_ref=-59.0), "tete_sdb": dict(suivi, rssi_ref=-67.0),
                             "thermometre_atelier": dict(suivi, rssi_ref=-64.0), "tete_cuisine_1": dict(suivi)},
               "vies": copy.deepcopy(VIES),
               "annulation": {"appareil": "tete_bureau", "moment": "2043-02-09T08:00:00+01:00"},
               "derniere_reinitialisation": {"appareil": "tete_sdb", "libelle": "Tête salle de bain"}}}}}
CONNUS = {"tete_bureau_1": "Tête Thermostat bureau", "tete_bureau_2": "Tête Thermostat atelier", "tete_cuisine_1": "Tête Cuisine",
          "tete_salle_de_bain_1": "Tête Salle de bain", "thermometre_bureau": "Thermomètre bureau", "thermometre_cuisine": "Thermomètre cuisine"}
inc, lib = tm.appareils_a_rapprocher(mem, CONNUS)
check(inc == ["tete_atelier", "tete_bureau", "tete_sdb", "thermometre_atelier"], "appareils sans équivalent : %s" % inc)
check(lib == ["tete_bureau_1", "tete_bureau_2", "tete_salle_de_bain_1", "thermometre_bureau", "thermometre_cuisine"],
      "appareils configurés sans mémoire : %s" % lib)
prop = tm.proposer_appareils(mem, CONNUS)
check(prop["tete_bureau"] == "tete_bureau_1", "tête du bureau : première tête de la pièce (rang 1)")
check(prop["tete_atelier"] == "tete_bureau_2", "tête de l'atelier : par le nom de la tête (rang 2)")
check(prop["tete_sdb"] == "tete_salle_de_bain_1", "abréviation « sdb » reconnue")
check(prop["thermometre_atelier"] == "thermometre_bureau" or prop["thermometre_atelier"] is None, "thermomètre : proposé ou laissé au choix")
check(all(v is None or v in lib for v in prop.values()) and len(set(v for v in prop.values() if v)) == len([v for v in prop.values() if v]),
      "chaque appareil configuré proposé une seule fois")
check(tm.proposer_appareils(mem, {"thermometre_cuisine": "Thermomètre cuisine"})["tete_bureau"] is None,
      "une tête n'est jamais proposée pour un thermomètre")
choix = {"tete_bureau": "tete_bureau_1", "tete_atelier": "tete_bureau_2", "tete_sdb": "tete_salle_de_bain_1", "thermometre_atelier": None}
r = tm.renommer_appareils(mem, choix)
a = r["cles"]["pyscript.chauffage_piles_memoire"]["a"]
check(sorted(a["appareils"]) == ["tete_bureau_1", "tete_bureau_2", "tete_cuisine_1", "tete_salle_de_bain_1", "thermometre_atelier"],
      "clés d'appareils renommées, appareil non rapproché conservé : %s" % sorted(a["appareils"]))
check(a["appareils"]["tete_bureau_2"]["rssi_ref"] == -59.0 and a["appareils"]["tete_salle_de_bain_1"]["rssi_ref"] == -67.0,
      "signal de référence repris par appareil")
check(a["appareils"]["tete_bureau_1"]["pose"] == "2043-01-05T10:00:00+01:00", "date de pose reprise")
check([v["appareil"] for v in a["vies"]] == ["tete_bureau_2", "tete_bureau_1", "tete_salle_de_bain_1"], "durées de vie rattachées aux nouvelles clés")
check(a["vies"][0]["id"] == "tete_bureau_2_2043-01-05T10:00" and a["vies"][2]["id"] == "tete_salle_de_bain_1_2043-01-06T09:00",
      "identifiants de vie renommés (date gardée)")
check(a["vies"][0]["jours"] == 40.0, "durée de vie reprise telle quelle")
check(a["alerte_active"] == "tete_bureau_1" and a["annulation"]["appareil"] == "tete_bureau_1"
      and a["derniere_reinitialisation"]["appareil"] == "tete_salle_de_bain_1", "alerte, annulation et remise à zéro suivent")
check("input_button.piles_tete_bureau_1" in r["reglages"] and "input_button.piles_tete_bureau" not in r["reglages"], "bouton renommé")
check("tete_bureau" in json.dumps(mem) and "tete_bureau_1" not in json.dumps(mem), "mémoire d'origine non modifiée")
check(set(r["cles"]) == set(mem["cles"]), "noms d'états du moteur intacts")
check(tm.renommer_appareils(mem, {"tete_bureau": None}) == mem and tm.renommer_appareils(mem, {}) == mem, "ne pas reprendre : rien ne change")


def refuse(f, *args):
    try:
        f(*args)
    except tm.ErreurImport as e:
        return str(e)
    return None


check(refuse(tm.renommer_appareils, mem, {"tete_bureau": "tete_cuisine_1"}) is not None, "appareil qui a déjà sa mémoire refusé")
check(refuse(tm.renommer_appareils, mem, {"tete_bureau": "tete_bureau_1", "tete_atelier": "tete_bureau_1"}) is not None,
      "un appareil ne reçoit qu'une mémoire")
phrases = tm.phrases_appareils(choix, tm.libelles_appareils(mem), CONNUS)
check("Suivi des piles de « Tête atelier » repris pour : Tête Thermostat atelier" in phrases
      and "Suivi des piles de « thermometre atelier » : non repris" in phrases, "phrases du résumé : %s" % phrases)
res = tm.resume(r, {"salon": "Salon"}, None, phrases)
check(all(p in res["texte"] for p in phrases), "résumé : phrases des appareils ajoutées")
check("tete_bureau" not in res["texte"], "résumé sans clé d'appareil")
# Collision de clés dans le renommage des pièces : aucune donnée écrasée.
mem_c = {"version_moteur": runtime.VERSION_PERSISTANCE, "reglages": {}, "cles": {"pyscript.chauffage_modele": {"v": "ok", "a": {
    "zones": {"salon": {"k": 1}, "autre": {"k": 2}}, "bilan": {"tete_salon": 1, "tete_autre": 2}}}}}
rc_ = tm.renommer_pieces(mem_c, {"salon": "nouvelle"})
check(rc_["cles"]["pyscript.chauffage_modele"]["a"]["bilan"] == {"tete_nouvelle": 1, "tete_autre": 2}, "renommage de pièce : clés composées")
mem_c["cles"]["pyscript.chauffage_modele"]["a"]["bilan"] = {"tete_salon": 1, "tete_nouvelle": 9}
rc_ = tm.renommer_pieces(mem_c, {"salon": "nouvelle"})
check(rc_["cles"]["pyscript.chauffage_modele"]["a"]["bilan"] == {"tete_salon": 1, "tete_nouvelle": 9}, "clé renommée déjà présente : rien d'écrasé")

print("--- 6. Compte des jours de la dalle repart à la reprise ---")
NOM_DALLE = tm.correspondance.PREFIXE_INTERNE + "modele_dalle_memoire"
mem_d = {"version_moteur": runtime.VERSION_PERSISTANCE, "reglages": {}, "cles": {NOM_DALLE: {"v": "ok", "maj": "2043-02-10T08:00:00+01:00", "a": {
    "demarrage": "2042-09-01T00:00:00+02:00", "jours_absence": ["2043-01-01"], "jours_apprentissage": ["2043-02-01", "2043-02-02"]}}}}
rd = tm.repartir_compte_jours(mem_d)
check(rd["cles"][NOM_DALLE]["a"]["jours_apprentissage"] == [], "jours d'apprentissage remis à zéro")
check(rd["cles"][NOM_DALLE]["a"]["demarrage"] == "2042-09-01T00:00:00+02:00" and rd["cles"][NOM_DALLE]["a"]["jours_absence"] == ["2043-01-01"],
      "le reste de la mémoire de la dalle est repris tel quel")
check(mem_d["cles"][NOM_DALLE]["a"]["jours_apprentissage"] == ["2043-02-01", "2043-02-02"], "mémoire d'origine non modifiée")
sans_cle = copy.deepcopy(mem_d)
del sans_cle["cles"][NOM_DALLE]["a"]["jours_apprentissage"]
check(tm.repartir_compte_jours(sans_cle)["cles"][NOM_DALLE]["a"]["jours_apprentissage"] == [],
      "clé absente (ancien moteur) : liste vide, donc pas de migration depuis la date de mise en route")
check(tm.repartir_compte_jours({"cles": {}, "reglages": {}}) == {"cles": {}, "reglages": {}}, "sans mémoire de la dalle : inchangée")

print("--- F06 : suivi partageable et outils sans ancien nom d'état ---")
anciens = ("tolerance_piece_de_vie", "TOLERANCE_PIECE_DE_VIE")
trouves = []
for dossier in ("suivi", "outils"):
    for racine, _d, fichiers in os.walk(os.path.join(RACINE, dossier)):
        if "__pycache__" in racine:
            continue
        for f in fichiers:
            chemin = os.path.join(racine, f)
            try:
                texte = open(chemin, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            if any(a in texte for a in anciens):
                trouves.append(chemin)
check(trouves == [], "aucun ancien nom d'état dans suivi/ et outils/ %s" % trouves)
check(os.path.exists(os.path.join(RACINE, "suivi", "suivi_chauffe.py")), "outil de suivi présent")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
