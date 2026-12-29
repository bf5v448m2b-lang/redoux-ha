"""Banc de la logique pure des formulaires (flux_pur.py) : assistant simulé, erreurs par champ, orientation, zones,
clés de traduction. Sans Home Assistant."""
import copy
import importlib
import json
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

cf = moteur_importable.chauffage_fiche()
fp = importlib.import_module("custom_components.chauffage_predictif.flux_pur")
cm = importlib.import_module("custom_components.chauffage_predictif.config_modele")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    REF = yaml.safe_load(f)

print("--- Orientation ---")
attendu = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SO": 225, "O": 270, "NO": 315}
check(all(fp.orientation_vers_degres(k) == v for k, v in attendu.items()), "N..NO -> 0..315 degrés")
check(all(fp.degres_vers_orientation(v) == k for k, v in attendu.items()), "degrés -> code (aller-retour)")
check(fp.degres_vers_orientation(360) == "N", "360 degrés = Nord")
check(fp.degres_vers_orientation(117) == "117" and fp.orientation_vers_degres("117") == 117, "valeur hors liste conservée")
check(fp.options_orientation("117")[-1][0] == "117" and len(fp.options_orientation()) == 8, "option de la valeur actuelle ajoutée")

print("--- Assistant simulé = fiche radiateurs_3_pieces ---")
PROP = {"pieces": [
    {"cle": "sejour", "nom": "séjour", "zone_ha": "Séjour", "sonde": "sensor.test_sejour_temperature", "humidite": None,
     "tetes": [{"entite": "climate.test_tete_sejour_1", "nom": "séjour gauche"},
               {"entite": "climate.test_tete_sejour_2", "nom": "séjour droite"}]},
    {"cle": "chambre", "nom": "chambre", "zone_ha": "Chambre", "sonde": "sensor.test_chambre_temperature",
     "humidite": None, "tetes": [{"entite": "climate.test_tete_chambre_1"}]},
    {"cle": "bureau", "nom": "bureau", "zone_ha": "Bureau", "sonde": "sensor.test_bureau_temperature",
     "humidite": None, "tetes": [{"entite": "climate.test_tete_bureau_1"}]}],
    "relais": ["switch.test_chaudiere"], "marches": [], "meteo": ["weather.test_previsions"],
    "calendriers": ["calendar.test_chauffage"], "volets": [], "ecartes_tetes": []}
ini = fp.valeurs_initiales(PROP)
check(ini["relais"] == "switch.test_chaudiere" and ini["calendrier"] == "calendar.test_chauffage"
      and ini["previsions"] == "weather.test_previsions", "propositions : relais, calendrier, météo uniques préremplis")
b = fp.Brouillon()
b.sections["emetteur"] = "radiateurs"
b.sections["chaudiere"] = fp.section_chaudiere({"commande": "relais", "relais": ini["relais"]})
check(fp.erreurs_etape(b.brut_provisoire(), "chaudiere") == {}, "étape chaudière valide")
b.sections["tetes"] = fp.section_tetes({"role": "vanne", "consigne_ouverture": 30, "consigne_fermeture": 5,
                                        "avance": {"confirmation": "aucune"}})
meteo, ext = fp.sections_meteo({"previsions": ini["previsions"]})
cal = fp.section_calendrier({"calendrier": ini["calendrier"]})
b.sections.update({"calendrier": cal, "meteo": meteo, "exterieur": ext})
check(fp.erreurs_etape(b.brut_provisoire(), "calendrier_meteo") == {}, "étape calendrier et météo valide")
cles = [p["cle"] for p in PROP["pieces"]]
# Fenêtres saisies en cm (la fiche garde la surface) : 150 × 200 = 3 m², 100 × 120 = 1,2 m².
fenetres = {"sejour": [{"largeur": 150, "hauteur": 200, "orientation": "S"}],
            "chambre": [{"largeur": 100, "hauteur": 120, "orientation": "E"}], "bureau": []}
for p in PROP["pieces"]:
    # La pièce est désignée par ses entités dans « Avancé » (aucun appareil connu ici) : même pièce que l'ancien chemin.
    saisie = {"nom": p["nom"], "sonde": p["sonde"], "tetes": [t["entite"] for t in p["tetes"]], "avance_piece": {}}
    plat, detectee, err_app = fp.saisie_resolue(saisie, {})
    check(err_app == {} and plat["tetes"] == saisie["tetes"], "entités d'« Avancé » gardées pour %s" % p["cle"])
    piece = fp.piece_depuis_saisie(plat, "vanne", p["cle"], p, None, {})
    check(fp.erreurs_etape(b.brut_provisoire(piece, cles), "piece", p["cle"]) == {}, "étape pièce %s valide" % p["cle"])
    liste, err_f = fp.fenetres_depuis_saisie(fenetres[p["cle"]])
    check(err_f is None, "fenêtres de %s valides" % p["cle"])
    if liste:
        piece["fenetres"] = liste
    b.pieces[p["cle"]] = piece
b.zones = [{"nom": "Z1", "code": "Z1", "pieces": cles}]
opt, notif = fp.sections_options({"humidite": False, "volets": False, "essais": True, "piles": False})
b.sections["options"] = opt
b.sections["notifications"] = notif
fiche, erreurs = b.valider()
check(erreurs == [], "fiche complète valide %s" % erreurs[:1])
ref_fiche, _e = cf.charger(REF)
check(fiche == ref_fiche and cf.empreinte(fiche) == cf.empreinte(ref_fiche), "fiche et empreinte identiques à radiateurs_3_pieces")
data, options, sous = b.entree()
check(options["mode"] == "observation" and options["consignes"]["confort"] == 20.0, "mode observation et consignes de départ")
retour, e2 = cf.charger(cm.entree_vers_fiche(data, options, sous))
attendu = copy.deepcopy(ref_fiche)           # valeurs par défaut posées par la colle : tolérance 0,5 et pièce de vie
attendu["reglages"]["TOLERANCE_ARRIVEE"] = 0.5
attendu["chaudiere"]["piece_securite"] = cm.piece_securite_par_defaut(REF["pieces"])
check(e2 == [] and retour == attendu, "entrée construite -> fiche identique (valeurs par défaut de la colle près)")
check(len([s for s in sous if s["subentry_type"] == "piece"]) == 3 and cm.anomalies(sous) == [], "3 pièces, aucune anomalie")

print("--- Radiateurs électriques : une tête virtuelle par relais, aucune chaudière ---")
re_ = importlib.import_module("custom_components.chauffage_predictif.radiateurs_electriques")
be = fp.Brouillon()
be.type_chauffage = "electrique"
be.sections["emetteur"] = fp.EMETTEUR_DU_TYPE["electrique"]
be.sections["chaudiere"] = {"commande": "aucune"}
be.sections.update({"calendrier": cal, "meteo": meteo, "exterieur": ext})
be.sections["options"], be.sections["notifications"] = fp.sections_options({"essais": True}), {"services": []}
be.sections["options"] = be.sections["options"][0]
saisie_e = {"nom": "séjour", "sonde": "sensor.test_sejour_temperature", "avance_piece": {},
            "relais": ["switch.test_radiateur_1", "switch.test_radiateur_2"]}
plat_e, det_e, err_e = fp.saisie_resolue(saisie_e, {}, None, True)
check(err_e == {}, "sans tête à trouver : aucune erreur d'appareil des têtes %s" % err_e)
check("appareils_tetes" in fp.saisie_resolue({"nom": "x", "sonde": "sensor.a"}, {})[2], "à eau : sans tête, l'erreur est gardée")
piece_e = re_.piece_electrique(fp.piece_depuis_saisie(plat_e, "vanne", "sejour"), plat_e["relais"], "sejour", "séjour")
check([t["entite"] for t in piece_e["tetes"]] == ["climate.chauffage_predictif_radiateur_sejour_1",
                                                  "climate.chauffage_predictif_radiateur_sejour_2"]
      and piece_e["tetes"][1]["nom"] == "Radiateur 2 du séjour" and piece_e["relais_radiateurs"] == plat_e["relais"],
      "têtes virtuelles et relais gardés dans la pièce")
check(fp.erreurs_etape(be.brut_provisoire(piece_e, ["sejour"]), "piece", "sejour") == {}, "étape pièce électrique valide")
be.pieces["sejour"] = piece_e
be.zones = [{"nom": "Z1", "code": "Z1", "pieces": ["sejour"]}]
fiche_e, erreurs_e = be.valider()
check(erreurs_e == [] and "relais_radiateurs" not in be.brut()["pieces"]["sejour"], "fiche valide, relais absents de la fiche %s" % erreurs_e[:1])
check(fiche_e["chaudiere"]["commande"] == "aucune" and fiche_e["emetteur"] == "radiateurs", "commande « aucune », émetteur « radiateurs »")
data_e, options_e, sous_e = be.entree()
check(options_e["type_chauffage"] == "electrique" and sous_e[0]["data"]["relais_radiateurs"] == plat_e["relais"],
      "entrée : type et relais gardés")
check(cf.charger(cm.entree_vers_fiche(data_e, options_e, sous_e))[1] == [], "entrée -> fiche valide (relais retirés)")
check(fp.erreurs_relais([], {}, "a") == {"relais": "relais_manquants"}
      and fp.erreurs_relais(["switch.a"], {"b": {"relais_radiateurs": ["switch.a"]}}, "a") == {"relais": "relais_deja_utilise"}
      and fp.erreurs_relais(["switch.a"], {"a": {"relais_radiateurs": ["switch.a"]}}, "a") == {}, "relais : manquant ou pris par une autre pièce")
champs_e = fp.noms_champs(fp.f_piece(None, None, None, None, False, True))
check("relais" in champs_e and "appareils_tetes" not in champs_e and "tetes" not in champs_e
      and "chaudiere_seule_limitee" not in champs_e, "écran d'une pièce électrique : relais à la place des têtes")
check("gazpar" not in fp.noms_champs(fp.f_options(electrique=True)) and "gazpar" in fp.noms_champs(fp.f_options()), "électrique : pas de suivi du gaz")
check(fp.saisie_piece(piece_e, None, None)["relais"] == plat_e["relais"], "reconfiguration : relais réaffichés")

print("--- Erreurs rattachées aux bons champs ---")
b2 = copy.deepcopy(b)
b2.sections["chaudiere"] = fp.section_chaudiere({"commande": "relais"})
check("relais" in fp.erreurs_etape(b2.brut_provisoire(), "chaudiere"), "relais manquant -> champ relais")
b2.sections["tetes"] = fp.section_tetes({"consigne_ouverture": 5, "consigne_fermeture": 20})
check("consigne_ouverture" in fp.erreurs_etape(b2.brut_provisoire(), "tetes"), "ouverture <= fermeture -> champ consigne_ouverture")
mauvaise = fp.piece_depuis_saisie({"nom": "x", "sonde": "sensor.a", "tetes": ["climate.test_tete_sejour_1"]}, "vanne", "x")
check(fp.erreurs_etape(b.brut_provisoire(mauvaise, cles), "piece", "x") != {}, "tête déjà prise -> erreur sur la pièce")
fen = {"nom": "x", "sonde": "sensor.a", "tetes": ["climate.a"]}
p3 = fp.piece_depuis_saisie(fen, "vanne", "x")
p3["fenetres"] = [{"surface": -1, "orientation": 90}]
check("surface" in fp.erreurs_etape(b.brut_provisoire(p3, cles), "fenetre", "x"), "surface négative -> champ surface")
check("fenetres" in fp.erreurs_fenetres(b.brut_provisoire(p3, cles), "x"), "erreur de fenêtre rattachée au champ « fenetres » de la pièce")
b3 = copy.deepcopy(b)
b3.sections["options"], _n = fp.sections_options({"gazpar": "sensor.test_gaz"})
check("prix_kwh" in fp.erreurs_etape(b3.brut(), "options"), "prix du gaz manquant -> champ prix_kwh")
check(fp.section_reglages({"GRILLE_Q": "a, b"})[1] == {"GRILLE_Q": "liste_invalide"}, "grille illisible -> champ")
check(fp.section_reglages({"GRILLE_Q": "0,5 ; 1"})[0] == {} or fp.section_reglages({"GRILLE_Q": "1, 2"})[0] == {"GRILLE_Q": [1.0, 2.0]},
      "grille lue")

print("--- Zones ---")
pieces = [("sejour", "Séjour"), ("chambre", "Chambre"), ("bureau", "Bureau")]
z = fp.zones_automatiques("toutes", pieces)
check(len(z) == 1 and z[0]["code"] == "JOUR" and z[0]["pieces"] == cles, "une zone pour toutes les pièces")
z = fp.zones_automatiques("par_piece", pieces + [("chambre_2", "Chambre")])
check([x["code"] for x in z] == ["SE", "CH", "BU", "CH2"], "une zone par pièce, initiales uniques %s" % [x["code"] for x in z])
check(fp.code_zone_effectif({"nom": "Pièces de vie"}) == "PDV", "code déduit des initiales du nom")
check(fp.initiales_zone("Zone jour") == "ZJ" and fp.initiales_zone("Étage nord") == "EN", "initiales : Zone jour -> ZJ, Étage nord -> EN")
check(fp.initiales_zone("Étage nord", ["EN"]) == "EN2" and fp.initiales_zone("Étage nord", ["EN", "EN2"]) == "EN3", "initiales : doublon -> chiffre")
check(fp.initiales_zone("Séjour") == "SE" and fp.initiales_zone("Rez de chaussée sud ouest") == "RDCS", "initiales : un mot -> 2 lettres, au plus 4")
check(fp.initiales_zone("  --  ") == "" and fp.initiales_zone(None) == "", "initiales : rien d'utilisable -> vide")
check(cm.code_zone_valide(fp.initiales_zone("Chambre 2")) and fp.initiales_zone("Chambre 2") == "C2", "initiales : chiffres gardés, code valide")
zs = [{"code": "A", "pieces": ["x", "y"]}, {"code": "B", "pieces": ["z"]}]
check(fp.pieces_deplacees(zs, "B", ["z", "x"]) == [("x", "A")], "pièces qui quittent une autre zone")
check(fp.autres_zones_apres_deplacement(zs, "B", ["z", "x"]) == [("A", ["y"])], "l'autre zone perd la pièce déplacée")
check(fp.autres_zones_apres_deplacement(zs, "B", ["z"]) == [], "aucun déplacement : rien à changer")
check(fp.valider_zone({"nom": "A", "code": "ab c", "pieces": ["x"]}, []) == {"code": "code_invalide"}, "code invalide")
check(fp.valider_zone({"nom": "A", "code": "JOUR", "pieces": ["x"]}, ["JOUR"]) == {"code": "code_en_double"}, "code en double")
check(fp.valider_zone({"nom": "A", "code": "JOUR", "pieces": []}, []) == {"pieces": "zone_sans_piece"}, "zone sans pièce")
check(fp.repartition_zone([{"code": "A", "pieces": ["x"]}, {"code": "B", "pieces": []}], "x", "B")
      == [("A", []), ("B", ["x"])], "déplacement d'une pièce entre zones")
brut = fp.brut_avec_zone(options, sous, {"nom": "N", "code": "NUIT", "pieces": ["chambre"]})
check(brut["pieces"]["chambre"]["calendrier"] == "NUIT" and brut["pieces"]["sejour"]["calendrier"] == "Z1",
      "ajout d'une zone : la pièce change de zone")

print("--- Fenêtres : largeur × hauteur en cm ---")
check(fp.surface_fenetre(150, 200) == 3.0 and fp.surface_fenetre(120, 140) == 1.68, "surface = largeur × hauteur / 10000")
w, e = fp.fenetres_depuis_saisie([{"orientation": "SO", "largeur": 120, "hauteur": 140, "volet": "cover.v"}])
check(e is None and w == [{"surface": 1.68, "orientation": 225, "volet": "cover.v"}], "fenêtre : orientation en degrés, volet gardé")
for mauvaise in ({"orientation": "S", "largeur": 5, "hauteur": 100}, {"orientation": "S", "largeur": 100},
                 {"orientation": "Z?", "largeur": 100, "hauteur": 100}, {"orientation": "S", "largeur": 2000, "hauteur": 100}):
    check(fp.fenetres_depuis_saisie([mauvaise]) == ([], "fenetre_invalide"), "fenêtre incomplète ou hors bornes refusée %s" % mauvaise)
anciennes = [{"surface": 3.0, "orientation": 180, "transmission_volet_ferme": 0.1}, {"surface": 1.0, "orientation": 90, "volet": "cover.v"}]
prop = fp.saisie_fenetres(anciennes)
check(prop == [{"orientation": "S", "largeur": 173, "hauteur": 173}, {"orientation": "E", "largeur": 100, "hauteur": 100, "volet": "cover.v"}],
      "fiche en m² : fenêtre carrée équivalente reproposée %s" % prop)
rend, e = fp.fenetres_depuis_saisie(prop, anciennes)
check(e is None and rend == anciennes, "fenêtres non touchées : surface exacte et transmission conservées (aucune dérive)")
prop[0]["largeur"] = 200
rend, e = fp.fenetres_depuis_saisie(prop, anciennes)
check(rend[0]["surface"] == 3.46 and rend[0]["transmission_volet_ferme"] == 0.1 and rend[1] == anciennes[1],
      "fenêtre modifiée : nouvelle surface, transmission gardée, l'autre inchangée %s" % rend)
check(fp.saisie_fenetres([{"surface": 117.0, "orientation": 117}])[0]["orientation"] == "117", "orientation hors liste conservée")
check([c for c in fp.f_piece(None, {"fenetres": [{"orientation": "117"}]}, []) if c["nom"] == "fenetres"][0]["options"][-1][0] == "117",
      "orientation existante hors liste ajoutée aux options")
pc = fp.piece_depuis_saisie({"nom": "x", "sonde": "sensor.a", "tetes": ["climate.a"], "fenetres": prop}, "vanne", "x", None, {"fenetres": anciennes})
check(pc["fenetres"][1] == anciennes[1] and pc["fenetres"][0]["surface"] == 3.46, "pièce : fenêtres lues dans le formulaire")
check("fenetres" not in fp.piece_depuis_saisie({"nom": "x", "sonde": "sensor.a", "tetes": ["climate.a"]}, "vanne", "x", None,
                                               {"fenetres": anciennes}), "liste vidée : plus aucune fenêtre")
check(fp.saisie_piece({"nom": "x", "fenetres": anciennes}, "Z")["fenetres"] == prop[:0] + fp.saisie_fenetres(anciennes), "saisie de la pièce : fenêtres proposées")

print("--- Divers ---")
check(fp.moteur_pyscript_recent(True, 600) and not fp.moteur_pyscript_recent(True, 7200)
      and not fp.moteur_pyscript_recent(False, 10), "moteur pyscript récent (moins d'une heure)")
check(fp.etat_reel("reel") and fp.etat_reel("REEL") and fp.etat_reel("ok", "REEL") and not fp.etat_reel("simulation")
      and not fp.etat_reel("simulation", "SIMULATION") and not fp.etat_reel(None) and not fp.etat_reel("ok", ""),
      "autre moteur : « reel » seulement (insensible à la casse, état ou attribut mode)")
check(fp.moteur_pyscript_reel(True, 600, "reel") and not fp.moteur_pyscript_reel(True, 600, "simulation")
      and not fp.moteur_pyscript_reel(True, 7200, "reel") and not fp.moteur_pyscript_reel(False, 10, "reel")
      and fp.moteur_pyscript_reel(True, 600, "ok", "REEL"), "autre moteur qui pilote : récent ET réel")
check(fp.suggerer_meteo(["weather.a_test", "weather.meteo_france_x"]) == ("weather.a_test", None),
      "météo : la 1re entité, jamais choisie d'après son nom")
check(fp.suggerer_meteo(["weather.a_test", "weather.b"], ["weather.a_test"]) == ("weather.a_test", "weather.a_test"),
      "météo : même source pour la nébulosité si elle fournit la couverture nuageuse")
check(fp.suggerer_meteo(["weather.a_test", "weather.b"], ["weather.b"]) == ("weather.a_test", None),
      "météo : la nébulosité reste vide si la 1re entité ne la fournit pas")
check(fp.suggerer_meteo([]) == (None, None), "météo : aucune entité")
champs = fp.f_meteo({"ecartes_tetes": ["sensor.tete_t"]})
sonde = [c for c in champs if c["nom"] == "sonde_exterieure"][0]
check(sonde["classes"] == ["temperature"] and sonde["exclure"] == ["sensor.tete_t"], "sélecteur filtré : classe et exclusion")
check(fp.f_chaudiere(None, None, None)[-1]["nom"] != "minuterie", "minuterie masquée sans adresse ZHA")
check(fp.f_chaudiere(None, None, "aa:bb")[-1]["nom"] == "minuterie_minutes", "minuterie proposée avec adresse ZHA")

print("--- Clés de traduction (fr.json) ---")
chemin = os.path.join(INTEGRATION, "translations", "fr.json")
if os.path.exists(chemin):
    with open(chemin, encoding="utf-8") as f:
        tr = json.load(f)

    def fusionner(base, ajout):
        for k, v in ajout.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                fusionner(base[k], v)
            else:
                base[k] = v
    # Traductions d'un lot pas encore fusionnées dans fr.json (fichiers `_fr_<lot>.json`, supprimés à la fusion).
    for nom_partiel in sorted(os.listdir(os.path.dirname(chemin))):
        if nom_partiel.startswith("_fr_") and nom_partiel.endswith(".json"):
            with open(os.path.join(os.path.dirname(chemin), nom_partiel), encoding="utf-8") as f:
                fusionner(tr, json.load(f))

    def champs_de(champs):
        res = []
        for c in champs:
            res.append(c["nom"])
        return res

    def noms_section(champs):
        res = []
        for c in champs:
            if c.get("section") and c["section"] not in res:
                res.append(c["section"])
        return res

    ETAPES = {
        "config": {"user": fp.f_bienvenue(False), "besoins": fp.f_besoins(), "prerequis": fp.f_prerequis(), "chaudiere": fp.f_chaudiere(None, None, "x"),
                   "tetes": fp.f_tetes(), "constat": fp.f_constat(), "meteo": fp.f_meteo(), "calendrier_choix": [],
                   "consignes": fp.f_consignes(),
                   "pieces_trouvees": fp.f_pieces_trouvees({"pieces": [{"cle": "a", "libelle": "A"}]}),
                   "piece": fp.f_piece(None, None, [("a", "A")]),
                   "zones_choix": fp.f_zones_choix(), "zone": fp.f_zone_nom([("a", "A")]), "zone_code": fp.f_zone_code("ZJ"),
                   "options": fp.f_options()},
        "options": {"chaudiere": fp.f_chaudiere(None, None, "x", [("a", "A")]), "tetes": fp.f_tetes(),
                    "meteo": fp.f_meteo(), "options": fp.f_options(), "avance": fp.f_avance(),
                    "mode": fp.f_mode(False), "importer_fiche": fp.f_import(), "importer_confirmer": fp.f_confirmer()},
        "config_subentries.piece": {"constat": fp.f_constat(), "user": fp.f_choix_piece({"pieces": []}, []), "piece": fp.f_piece(None, None, [("a", "A")], [("z", "Z")]),
                                    "tete": fp.f_tete(True)},
        "config_subentries.zone": {"zone": fp.f_zone()},
    }
    manque = []
    for flux, etapes in ETAPES.items():
        bloc = tr
        for part in flux.split("."):
            bloc = bloc.get(part, {})
        for etape, champs in etapes.items():
            step = bloc.get("step", {}).get(etape)
            if not step or not step.get("title"):
                manque.append("%s/%s titre" % (flux, etape))
                continue
            data = step.get("data", {})
            for c in champs:
                if c.get("section"):
                    bloc_s = step.get("sections", {}).get(c["section"], {})
                    if not bloc_s.get("name"):
                        manque.append("%s/%s/section %s" % (flux, etape, c["section"]))
                    if c["nom"] not in bloc_s.get("data", {}):
                        manque.append("%s/%s/%s" % (flux, etape, c["nom"]))
                elif c["nom"] not in data:
                    manque.append("%s/%s/%s" % (flux, etape, c["nom"]))
    check(not manque, "tous les champs et étapes traduits %s" % manque[:8])
    # Retour en arrière : la case « Revenir » est traduite sur chaque écran de l'assistant sauf le premier, et sur les
    # écrans des options qui passent par le formulaire commun (les écrans Mémoire, Mise en service et Essai des têtes n'en ont pas).
    sans_revenir = ["config/" + e for e, s in tr["config"]["step"].items() if e != "user" and "revenir" not in s.get("data", {})]
    for e in ("constat", "chaudiere", "tetes", "meteo", "calendrier_choix", "calendrier_existant", "calendrier_creation", "options", "avance", "mode", "importer_fiche", "importer_confirmer"):
        if "revenir" not in tr["options"]["step"][e].get("data", {}):
            sans_revenir.append("options/" + e)
    check(not sans_revenir, "case « Revenir » traduite sur chaque écran %s" % sans_revenir)
    check(all("revenir" not in tr["options"]["step"][e].get("data", {})
              for e in ("memoire", "mise_en_service", "essai_tetes", "essai_tetes_en_cours", "essai_tetes_rapport")),
          "pas de libellé de retour sur les écrans qui n'en ont pas")
    check("revenir" not in tr["config"]["step"]["user"].get("data", {}) and "retour" not in tr["options"]["step"]["init"]["menu_options"],
          "ni sur le premier écran, ni dans le menu de départ")
    for cle in ("sonde_introuvable", "sonde_est_une_tete", "tetes_introuvables"):
        check(cle in tr["config"]["error"] and cle in tr["config_subentries"]["piece"]["error"], "erreur d'appareil traduite : " + cle)
    check(all(k in tr["config"]["error"] for k in ("humidite_manquante", "humidite_necessaire")) and "humidite_necessaire" in tr["options"]["error"]
          and all(k in tr["config_subentries"]["piece"]["error"] for k in ("humidite_manquante", "humidite_eteinte")), "messages d'humidité traduits")
    for cle in ("champ_invalide",):
        check(cle in tr["config"]["error"], "erreur de l'assistant traduite : " + cle)
    for cle in ("champ_invalide", "fichier_illisible", "fiche_invalide"):
        check(cle in tr["options"]["error"], "erreur des options traduite : " + cle)
    for cle in ("code_invalide", "code_en_double", "zone_sans_piece", "champ_invalide"):
        check(cle in tr["config_subentries"]["zone"]["error"], "erreur de zone traduite : " + cle)
    check("champ_invalide" in tr["config_subentries"]["piece"]["error"], "erreur de pièce traduite")
    check("default" in tr["config"]["create_entry"], "écran de fin traduit")
    # Les clés d'erreur utilisées par le code existent
    from_code = ("code_invalide", "code_en_double", "zone_sans_piece",
                 "liste_invalide", "fichier_illisible", "fiche_invalide", "fenetre_invalide", "nom_manquant")
    check(all(k in tr["options"]["error"] or k in tr["config"]["error"] or k in tr["config_subentries"]["zone"]["error"]
              for k in from_code), "toutes les clés d'erreur du code sont traduites")
else:
    check(False, "translations/fr.json présent")

print("--- Aucun champ texte libre pour une entité ---")
NOMS_ENTITES = ("sonde", "tetes", "humidite", "sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne",
                "decalage_entite", "relais", "marche", "calendrier", "previsions", "nebulosite", "nuages", "uv",
                "appareil_sonde", "appareils_tetes", "zone_ha", "volet", "gazpar", "sonde_exterieure")
tous = (fp.f_piece(None, None, [("a", "A")], [("z", "Z")]) + fp.f_tete(True, {"choix_externe": "e"}, ["e", "i"], ["number.x"])
        + fp.f_tete(False) + fp.f_tetes() + fp.f_chaudiere(None, None, "x", [("a", "A")]) + fp.f_meteo()
        + fp.f_calendrier() + fp.f_options())
libres = [c["nom"] for c in tous if c["nom"] in NOMS_ENTITES and c["genre"] == "texte"]
check(libres == [], "aucun champ texte libre pour une entité ou un appareil %s" % libres)
piece_champs = {c["nom"]: c for c in fp.f_piece(None, None, [], [])}
check(piece_champs["sonde"]["section"] == "avance_piece" and piece_champs["tetes"]["section"] == "avance_piece"
      and piece_champs["humidite"]["section"] == "avance_piece", "surcharges d'entités dans la section « Avancé »")
check(piece_champs["zone_ha"]["genre"] == "zone_ha" and piece_champs["appareil_sonde"]["genre"] == "appareil"
      and piece_champs["appareils_tetes"]["genre"] == "appareil", "pièce : zone ou appareils")
check(not any(c["nom"] in ("sonde", "tetes", "humidite") and c["genre"] == "entite" and not c["section"] for c in tous), "aucune entité hors « Avancé »")
tete_champs = {c["nom"]: c for c in fp.f_tete(True, {"choix_externe": "e"}, ["e", "i"], ["number.x"])}
check(tete_champs["choix_externe"]["genre"] == "choix" and [o[0] for o in tete_champs["choix_externe"]["options"]] == ["aucune", "e", "i"],
      "options du sélecteur de sonde : liste")
check(tete_champs["sonde_deportee"]["inclure"] == ["number.x"], "entités filtrées sur l'appareil de la tête")
check("choix_externe" not in [c["nom"] for c in fp.f_tete(True)], "sans options connues : pas de champ")
check("decalage" not in [c["nom"] for c in fp.f_tetes(None, False)] and "decalage" in [c["nom"] for c in fp.f_tetes()],
      "décalage proposé seulement si une tête l'a")
check(fp.saisie_piece_proposee({"nom": "x", "zone_ha_id": "a", "appareil_sonde": "d1", "tetes": [{"entite": "climate.x", "appareil": "d2"}]})
      == {"nom": "x", "zone_ha": "a", "appareil_sonde": "d1", "appareils_tetes": ["d2"]}, "pièce proposée : zone et appareils seulement")
check(fp.erreurs_vers_appareils({"sonde": "m", "tetes": "n", "zone": "o"}) == {"appareil_sonde": "m", "appareils_tetes": "n", "zone": "o"},
      "erreurs d'« Avancé » ramenées aux champs visibles")

print("--- Ergonomie : type de chauffage, voisine, têtes sans thermomètre, mémoire, météo, volets ---")
import datetime
em = fp.f_besoins()[0]
check(em["valeur"] is None and em["obligatoire"] is True and em["nom"] == "type_chauffage", "type de chauffage : aucune préselection")
libelles = dict(fp.TYPES_CHAUFFAGE)
check("sol tiède" in libelles["plancher"] and "chaleur lente" in libelles["plancher"]
      and "chaleur rapide" in libelles["radiateurs"] and "un relais par radiateur" in libelles["electrique"],
      "plancher, radiateurs et électrique : un indice concret chacun")
check(fp.f_besoins()[1]["nom"] == "volets_pilotes" and fp.f_besoins()[1]["valeur"] is False, "pilotage des volets : décoché au départ")
check(fp.EMETTEUR_DU_TYPE == {"plancher": "plancher", "radiateurs": "radiateurs", "electrique": "radiateurs"},
      "électrique : émetteur du moteur « radiateurs »")
pieces_ouv = {"salon": {"nom": "salon", "ouverte_sur": "cuisine"}, "cuisine": {"nom": "cuisine"}}
err = fp.erreur_suivi_reciproque("cuisine", "salon", pieces_ouv)
check(list(err) == ["ouverte_sur"] and "salon" in err["ouverte_sur"] and "suit déjà cette pièce" in err["ouverte_sur"],
      "A suit B et B suit A : erreur sur le champ")
check(fp.erreur_suivi_reciproque("salon", "cuisine", pieces_ouv) == {} and fp.erreur_suivi_reciproque("cuisine", None, pieces_ouv) == {}
      and fp.erreur_suivi_reciproque("cuisine", "cuisine", pieces_ouv) == {} and fp.erreur_suivi_reciproque("x", "inconnue", pieces_ouv) == {},
      "sans réciprocité : pas d'erreur")
zones_o = [{"zone_ha": "Séjour", "manque": "thermometre", "tetes": [{"entite": "climate.a", "nom": "tête a"}]},
           {"zone_ha": "Cave", "manque": "tete"}]
check(len(fp.zones_sans_thermometre({"incompletes": zones_o})) == 1, "seules les zones avec têtes sans thermomètre")
check(fp.question_tetes_sans_thermometre(zones_o[0]) == "Séjour : 1 tête sans thermomètre. À quelle pièce appartient-elle ?",
      "question au singulier")
check("2 têtes" in fp.question_tetes_sans_thermometre({"zone_ha": "Z", "tetes": [{}, {}]}), "question au pluriel")
base = [{"cle": "salon", "tetes": [{"entite": "climate.b"}]}, {"cle": "chambre", "tetes": [{"entite": "climate.c"}]}]
rat = fp.pieces_avec_tetes_rattachees(base, [zones_o[0]], {0: "salon"})
check([t["entite"] for t in rat[0]["tetes"]] == ["climate.b", "climate.a"] and len(base[0]["tetes"]) == 1,
      "tête rattachée à la pièce choisie, base intacte")
check(fp.pieces_avec_tetes_rattachees(base, [zones_o[0]], {0: fp.CLE_IGNORER}) == base, "« Ignorer » : rien ne change")
check(len(fp.pieces_avec_tetes_rattachees(rat, [zones_o[0]], {0: "salon"})[0]["tetes"]) == 2, "jamais deux fois la même tête")
check(fp.f_tete_sans_thermometre([("salon", "Salon")])[0]["valeur"] is None
      and fp.f_tete_sans_thermometre([("salon", "Salon")])[0]["options"][-1][0] == fp.CLE_IGNORER, "rattachement : pièces puis Ignorer, sans préselection")
check(fp.date_lisible(datetime.datetime(2054, 3, 7, 9, 5)) == "%d %s %d à 9 h 05" % (7, "mars", 2054) and fp.date_lisible(None) == "inconnue", "date lisible")
check(fp.texte_pieces_memoire(["sejour", "chambre_2"]) == "sejour, chambre 2" and fp.texte_pieces_memoire([]) == "aucune", "pièces de la mémoire")
check(fp.f_memoire_trouvee()[0]["valeur"] == fp.CHOIX_MEMOIRE_REPRENDRE, "mémoire : « la reprendre » proposé (sans risque)")
check(fp.suggerer_meteo(["weather.a", "weather.b"], (), ["weather.b"]) == ("weather.b", None)
      and fp.suggerer_meteo(["weather.a"], (), ["weather.absente"]) == ("weather.a", None), "météo recommandée préselectionnée")
check(fp.valeurs_initiales({"meteo": ["weather.a", "weather.b"], "meteo_france": ["weather.b"]})["previsions"] == "weather.b",
      "valeurs initiales : prévisions à l'heure préférées")
volets_champ = {c["nom"]: c for c in fp.f_options(None, None, False, True)}["volets"]
check(volets_champ["valeur"] is True and {c["nom"]: c for c in fp.f_options()}["volets"]["valeur"] is False, "option volets cochée d'office")

# ---- « Aucune », pièces qui se suivent, fenêtres en section, page sécurité
pieces_c = {"cuisine": {"nom": "Cuisine", "ouverte_sur": "sejour"}, "buanderie": {"nom": "Buanderie", "ouverte_sur": "sejour"},
            "sejour": {"nom": "Séjour"}}
check(fp.pieces_qui_suivent("sejour", pieces_c) == [("cuisine", "Cuisine"), ("buanderie", "Buanderie")]
      and fp.pieces_qui_suivent("cuisine", pieces_c) == [], "pièces qui suivent une pièce")
check(fp.texte_suivie_par([]) == "" and "« Cuisine » suit cette pièce : rien à régler ici." in fp.texte_suivie_par([("c", "Cuisine")])
      and "« Cuisine » et « Buanderie » suivent cette pièce" in fp.texte_suivie_par([("c", "Cuisine"), ("b", "Buanderie")]),
      "ligne « suivie par » : vide, singulier, pluriel")
check(fp.texte_fenetres_enregistrees(0) == "" and "1 fenêtre enregistrée." in fp.texte_fenetres_enregistrees(1)
      and "2 fenêtres enregistrées." in fp.texte_fenetres_enregistrees(2), "nombre de fenêtres enregistrées")
champs_p = {c["nom"]: c for c in fp.f_piece(None, {}, [("cuisine", "Cuisine")], None)}
check(champs_p["ouverte_sur"]["options"][0] == ("aucune", "Aucune (pièce indépendante)") and champs_p["ouverte_sur"]["valeur"] == "aucune",
      "ouverte_sur : « Aucune » en tête et par défaut")
check(champs_p["fenetres"]["section"] == fp.SECTION_FENETRES, "fenêtres dans leur propre section")
check(fp.nettoyer({"ouverte_sur": "aucune", "nom": "x"}) == {"nom": "x"} and fp.nettoyer({"commande": "aucune"}) == {"commande": "aucune"}
      and fp.nettoyer({"options_piece": {"ouverte_sur": "aucune"}}) == {}, "« aucune » enregistré comme rien, sauf pour un vrai choix")
pc_c = fp.piece_depuis_saisie({"nom": "x", "sonde": "sensor.a", "tetes": ["climate.a"], "ouverte_sur": "aucune"}, "vanne", "x")
check("ouverte_sur" not in pc_c, "pièce : « Aucune » donne aucun lien")
sc = fp.section_chaudiere({"commande": "relais", "relais": "switch.a", "piece_securite": "aucune"}, {"piece_securite": "sejour"})
check("piece_securite" not in sc, "chaudière : « Aucune » retire la pièce de sécurité")
sc2 = fp.section_chaudiere({"commande": "relais", "relais": "switch.a"}, {"piece_securite": "sejour"})
check(sc2["piece_securite"] == "sejour", "chaudière : champ absent, pièce gardée")
ch = {c["nom"]: c for c in fp.f_chaudiere(None, None, None, [("sejour", "Séjour")])}["piece_securite"]
check(ch["options"][0][0] == "aucune" and ch["valeur"] == "aucune", "pièce de sécurité : « Aucune » en tête et par défaut")
ft = {c["nom"]: c for c in fp.f_tete(True, None, ["a", "b"], None)}
check(ft["choix_externe"]["options"][0] == ("aucune", "Aucun") and fp.tete_depuis_saisie({"choix_externe": "aucune"}, {"choix_externe": "a"}, ["choix_externe"]).get("choix_externe") is None,
      "tête : « Aucun » retire l'option")
sec_c = fp.f_securite()
check(len(sec_c) == 1 and sec_c[0]["nom"] == "securite_lue" and sec_c[0]["obligatoire"] and sec_c[0]["valeur"] is False, "page sécurité : une case obligatoire")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
