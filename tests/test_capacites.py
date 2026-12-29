"""Banc de la détection des capacités (capacites.py) sur des registres fictifs ZHA et Zigbee2MQTT (tests/donnees/).

Les résultats attendus sont écrits à la main d'après la construction des registres."""
import copy
import importlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
cap = importlib.import_module("custom_components.chauffage_predictif.capacites")
dec = importlib.import_module("custom_components.chauffage_predictif.decouverte")
fp = importlib.import_module("custom_components.chauffage_predictif.flux_pur")

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def charger(nom):
    """Les adresses IEEE ne sont pas écrites dans le dépôt : les repères `IEEE_x` sont remplacés ici."""
    with open(os.path.join(ICI, "donnees", nom), encoding="utf-8") as f:
        texte = f.read()
    reperes = sorted(set(re.findall(r"IEEE_[A-Z_]+", texte)))
    for i, r in enumerate(reperes):
        texte = texte.replace(r, ":".join(["%02x" % (16 * (i % 15) + j + 1) for j in range(8)]))
    R = json.loads(texte)
    return {"areas": R["areas"], "appareils": R["appareils"], "entites": R["entites"], "etats": R["etats"]}


ZHA = charger("registres_zha.json")
Z2M = charger("registres_z2m.json")

for nom, reg, source, pref in (("ZHA", ZHA, "zha", "sensor.sejour_signal_strength"), ("Z2M", Z2M, "zigbee2mqtt", None)):
    print("--- %s ---" % nom)
    # Thermomètres
    t = cap.thermometre("d_sej_th", reg)
    check(t["entite"] == "sensor.sejour_temperature" and t["humidite"] == "sensor.sejour_humidity"
          and t["batterie"] == "sensor.sejour_battery" and t["source"] == source, "thermomètre + humidité + batterie")
    if nom == "ZHA":
        check(t["rssi"] is None and t["lqi"] is None and t["signal_desactive"] is True, "signal désactivé noté")
    else:
        check(t["lqi"] == "sensor.sejour_linkquality" and t["signal_desactive"] is False, "LQI suivi")
    s = cap.thermometre("d_cha_th", reg)
    check(s["humidite"] is None and s["batterie"] is None and s["signal_desactive"] is False, "thermomètre simple")
    check(cap.thermometre("d_cha_tete", reg) is None, "une tête n'est pas un thermomètre")
    check(cap.thermometre("d_inconnu", reg) is None, "appareil inconnu : None")
    # Fréquence observée
    lent = {"sensor.bureau_temperature": [0, 3000, 6000, 9000, 12000]}
    vif = {"sensor.bureau_temperature": [0, 300, 600, 900, 1200]}
    check(cap.thermometre("d_bur_th", reg, lent)["releve_min"] == 50, "relevés lents : 50 min")
    check(cap.thermometre("d_bur_th", reg, vif)["releve_min"] == 5, "relevés rapides : 5 min")
    check(cap.thermometre("d_bur_th", reg, {"sensor.bureau_temperature": [0, 3000]})["releve_min"] is None,
          "trop peu de relevés : rien d'affirmé")
    check(cap.thermometre("d_bur_th", reg)["releve_min"] is None, "sans historique : pas de fréquence")
    # Têtes
    sj = cap.tete("d_sej_tete", reg)
    check(sj["entite"] == "climate.sejour_trv" and sj["hvac_action"] and sj["current_temperature"]
          and sj["decalage_entite"] == "number.sejour_trv_local_temperature_calibration"
          and sj["batterie"] == "sensor.sejour_trv_battery" and not sj["sonde_utilisable"], "tête Tuya : hvac_action et décalage")
    check((sj["min_temp"], sj["max_temp"], sj["pas"]) == (5.0, 30.0, 0.5), "bornes et pas lus")
    ch = cap.tete("d_cha_tete", reg)
    check(ch["sonde_deportee"] == "number.chambre_trv_external_temperature" or ch["sonde_deportee"] == "number.chambre_trv_external_temperature_input",
          "tête Sonoff : sonde externe (nombre)")
    if nom == "ZHA":
        check(ch["sonde_deportee_choix"] == "switch.chambre_trv_external_temperature_sensor" and ch["type_choix"] == "switch"
              and ch["sonde_utilisable"], "Sonoff ZHA : interrupteur de choix")
    else:
        check(ch["sonde_deportee_choix"] == "select.chambre_trv_temperature_sensor_select" and ch["type_choix"] == "select"
              and ch["options"] == ["internal", "external"] and ch["choix_externe"] == "external"
              and ch["choix_interne"] == "internal" and ch["sonde_utilisable"], "Sonoff Z2M : sélecteur et options")
    check(ch["lqi"] == "sensor.chambre_trv_linkquality" and ch["batterie"] == "sensor.chambre_trv_battery"
          and ch["decalage_entite"] == "number.chambre_trv_local_temperature_calibration", "Sonoff : signal, batterie, décalage")
    bu = cap.tete("d_bur_tete", reg)
    check(bu["hvac_action"] is False and bu["current_temperature"] and bu["decalage_entite"] is None, "tête sans hvac_action")
    check(cap.tete("d_sej_th", reg) is None, "un thermomètre n'est pas une tête")
    check(cap.appareils_thermometres(reg) == ["d_bur_th", "d_cha_th", "d_sej_th"], "appareils thermomètres")
    check(cap.appareils_tetes(reg) == ["d_bur_tete", "d_cha_tete", "d_sej_tete"], "appareils têtes")
    check(cap.appareils_de_zone("a_chambre", reg) == ("d_cha_th", ["d_cha_tete"]), "appareils d'une zone")
    check(cap.appareils_de_zone("a_vide", reg) == (None, []), "zone sans appareil")

    # Réglages proposés
    sj, ch, bu = cap.tete("d_sej_tete", reg), cap.tete("d_cha_tete", reg), cap.tete("d_bur_tete", reg)
    r = cap.proposer_reglages("radiateurs", [ch])
    check(r["confirmation"] == "hvac_action" and r["role"] == "consigne" and r["consigne_ouverture"] == 30.0
          and r["consigne_fermeture"] == 5.0 and r["decalage"], "chambre seule en radiateurs : consigne, hvac_action")
    r = cap.proposer_reglages("radiateurs", [sj, ch])
    check(r["role"] == "vanne" and r["confirmation"] == "hvac_action", "une tête sans sonde utilisable : vanne")
    r = cap.proposer_reglages("radiateurs", [sj, ch, bu])
    check(r["confirmation"] == "aucune" and r["role"] == "vanne" and r["sans_confirmation"] == ["Tête bureau"],
          "une tête sans hvac_action : confirmation « aucune », tête nommée")
    check(cap.proposer_reglages("plancher", [ch])["role"] == "vanne", "plancher : vanne")
    t28 = dict(ch, max_temp=28.0, min_temp=7.0, pas=1.0)
    r = cap.proposer_reglages("radiateurs", [t28, dict(sj, max_temp=27.5, min_temp=6.0, pas=0.5)])
    check(r["consigne_ouverture"] == 27.0 and r["consigne_fermeture"] == 7.0, "bornes : la plus restrictive")
    r = cap.proposer_reglages("radiateurs", [dict(ch, max_temp=27.5, pas=1.0)])
    check(r["consigne_ouverture"] == 27.0, "arrondi au pas (vers le bas pour l'ouverture)")
    r = cap.proposer_reglages("radiateurs", [dict(ch, min_temp=6.2, pas=1.0)])
    check(r["consigne_fermeture"] == 7.0, "arrondi au pas (vers le haut pour la fermeture)")
    check(cap.proposer_reglages("radiateurs", [])["confirmation"] == "hvac_action", "aucune tête : défaut de la fiche")
    pp = cap.proposer_pour_pieces("radiateurs", {"sejour": [sj], "chambre": [ch]})
    check(pp["commun"]["role"] == "vanne" and pp["role_tetes"] == {"chambre": "consigne"}, "rôle par pièce")
    pp = cap.proposer_pour_pieces("radiateurs", {"chambre": [ch]})
    check(pp["commun"]["role"] == "consigne" and pp["role_tetes"] == {}, "toutes les pièces en consigne : rôle commun")
    pp = cap.proposer_pour_pieces("radiateurs", {"chambre": [ch], "bureau": [bu]})
    check(pp["commun"]["confirmation"] == "aucune" and pp["role_tetes"] == {} and pp["commun"]["role"] == "vanne",
          "confirmation impossible quelque part : tout en vanne")

    # Résolution d'une pièce
    z = cap.resoudre_piece(reg, zone_ha="a_chambre")
    check(z["erreurs"] == {} and z["sonde"] == "sensor.chambre_essai_temperature" and [x["entite"] for x in z["tetes"]] == ["climate.chambre_trv"],
          "pièce par zone de Home Assistant")
    a = cap.resoudre_piece(reg, appareil_sonde="d_sej_th", appareils_des_tetes=["d_sej_tete"])
    check(a["sonde"] == "sensor.sejour_temperature" and a["humidite"] == "sensor.sejour_humidity"
          and a["sonde_batterie"] == "sensor.sejour_battery" and a["tetes"][0]["batterie"] == "sensor.sejour_trv_battery",
          "pièce par appareils : humidité, batterie, têtes")
    sur = cap.resoudre_piece(reg, zone_ha="a_chambre", surcharges={"sonde": "sensor.sejour_temperature"})
    check(sur["sonde"] == "sensor.sejour_temperature" and sur["sonde_nom"] == "Thermomètre séjour température",
          "« Avancé » l'emporte sur la zone")
    e = cap.resoudre_piece(reg, appareil_sonde="d_cha_tete", appareils_des_tetes=["d_cha_tete"])
    check(e["erreurs"] == {"appareil_sonde": "sonde_est_une_tete"} and e["sonde"] is None, "une tête n'est jamais la sonde")
    e = cap.resoudre_piece(reg, zone_ha="a_vide")
    check(e["erreurs"] == {"appareil_sonde": "sonde_introuvable", "appareils_tetes": "tetes_introuvables"}, "zone vide : deux erreurs")
    e = cap.resoudre_piece(reg, appareil_sonde="d_cha_th", appareils_des_tetes=["d_cha_th"])
    check(e["erreurs"] == {"appareils_tetes": "tetes_introuvables"}, "un thermomètre n'est pas une tête")
    sans = cap.resoudre_piece(reg, surcharges={"sonde": "sensor.inconnue", "tetes": ["climate.inconnue"]})
    check(sans["erreurs"] == {} and sans["sonde"] == "sensor.inconnue" and sans["tetes"][0]["entite"] == "climate.inconnue",
          "entités sans appareil connu : gardées telles quelles")

    # Bilan
    b = cap.bilan_piece("Bureau", cap.thermometre("d_bur_th", reg, lent), [bu])
    textes = [x["texte"] for x in b]
    check("Thermomètre de « Bureau » : une mesure toutes les 50 min (conseillé : 15 min au plus)" in textes
          and any(x["texte"].startswith("Tête bureau : ne dit pas si elle chauffe") for x in b), "bilan du bureau : deux points orange")
    check(all(x["niveau"] == "a_verifier" and x["action"] for x in b), "chaque ligne orange a une action")
    b = cap.bilan_piece("Chambre", cap.thermometre("d_cha_th", reg, vif), [ch])
    check(b == [{"niveau": "pret", "texte": "Prêt", "action": None}], "chambre : prête")
    b = cap.bilan_piece("Séjour", cap.thermometre("d_sej_th", reg), [sj])
    if nom == "ZHA":
        check(len(b) == 1 and b[0]["texte"] == "Signal non suivi : Thermomètre séjour"
              and "activez les capteurs de signal" in b[0]["action"], "signal désactivé : à vérifier, facultatif")
    else:
        check(b[0]["niveau"] == "pret", "séjour Z2M : prêt")
    resumes = [cap.resume_piece("Chambre", cap.bilan_piece("Chambre", cap.thermometre("d_cha_th", reg), [ch]),
                                cap.thermometre("d_cha_th", reg), [ch], "consigne"),
               cap.resume_piece("Bureau", cap.bilan_piece("Bureau", cap.thermometre("d_bur_th", reg, lent), [bu]),
                                cap.thermometre("d_bur_th", reg, lent), [bu], "vanne")]
    texte = cap.texte_constat(resumes)
    check(texte.startswith("- **Chambre** : prêt (thermomètre, 1 tête)\n- **Bureau** : à vérifier (thermomètre, 1 tête, humidité)\n"),
          "texte du constat : une ligne par pièce")
    check("climate." not in texte and "sensor." not in texte, "aucun identifiant d'entité dans le constat")
    check(texte.count("\n") == 3 and all(len(x) < 400 for x in texte.split("\n")), "constat court")

    # Re-détection
    piece = {"cle": "chambre", "nom": "Chambre", "sonde": "sensor.chambre_essai_temperature",
             "tetes": [{"entite": "climate.chambre_trv", "nom": "Tête chambre"}]}
    ec = cap.ecarts(piece, reg)
    champs = sorted([x["champ"] for x in ec])
    check(champs == (["batterie", "choix_externe", "choix_interne", "decalage_entite", "lqi", "sonde_deportee", "sonde_deportee_choix"]
               if nom == "Z2M" else ["batterie", "decalage_entite", "lqi", "sonde_deportee", "sonde_deportee_choix"]),
          "capacités apparues détectées")
    check(all(x["genre"] == "apparu" for x in ec) and "decalage_entite" in champs and "batterie" in champs, "genre « apparu »")
    p2 = cap.appliquer_ecarts(piece, ec)
    check(p2["tetes"][0]["batterie"] == "sensor.chambre_trv_battery" and cap.ecarts(p2, reg) == [], "appliquer : plus d'écart ensuite")
    check("batterie" not in piece["tetes"][0], "appliquer ne modifie pas l'original")
    check(all("climate." not in x["texte"] and "sensor." not in x["texte"] for x in ec), "textes d'écart sans identifiant")
    # Disparition : la batterie de la tête est supprimée du registre
    reg2 = copy.deepcopy(reg)
    reg2["entites"] = [x for x in reg2["entites"] if x["entity_id"] != "sensor.chambre_trv_battery"]
    reg2["etats"] = [x for x in reg2["etats"] if x["entity_id"] != "sensor.chambre_trv_battery"]
    ec2 = cap.ecarts(p2, reg2)
    check(len(ec2) == 1 and ec2[0]["genre"] == "disparu" and ec2[0]["champ"] == "batterie" and ec2[0]["nouvelle"] is None,
          "capacité disparue")
    p3 = cap.appliquer_ecarts(p2, ec2)
    check("batterie" not in p3["tetes"][0], "disparue : retirée de la pièce")
    # Une entité choisie à la main qui existe toujours n'est jamais remise en cause
    p4 = copy.deepcopy(p2)
    p4["tetes"][0]["batterie"] = "sensor.sejour_trv_battery"
    check(cap.ecarts(p4, reg) == [], "choix manuel existant : respecté")
    # Remplacement : l'ancienne entité a disparu, une autre la remplace
    reg3 = copy.deepcopy(reg2)
    reg3["entites"].append({"entity_id": "sensor.chambre_trv_pile", "device_id": "d_cha_tete", "platform": "zha", "area_id": None})
    reg3["etats"].append({"entity_id": "sensor.chambre_trv_pile", "state": "90", "attributes": {"device_class": "battery"}})
    ec3 = cap.ecarts(p2, reg3)
    check(len(ec3) == 1 and ec3[0]["genre"] == "remplace" and ec3[0]["nouvelle"] == "sensor.chambre_trv_pile", "entité renommée")
    # Pièce périmée : appliquer ignore un changement dont l'ancienne valeur n'est plus la bonne
    p5 = copy.deepcopy(p2)
    p5["tetes"][0]["batterie"] = "sensor.autre"
    check(cap.appliquer_ecarts(p5, ec2) == p5, "valeur modifiée entre-temps : changement ignoré")
    check(cap.ecarts({"cle": "x", "sonde": "sensor.inconnue", "tetes": [{"entite": "climate.inconnue"}]}, reg) == [],
          "entités inconnues : aucun écart")

# Aller-retour : la nouvelle résolution produit exactement la pièce de l'ancien chemin (registres existants)
print("--- aller-retour ---")
with open(os.path.join(ICI, "donnees", "registres_fictifs.json"), encoding="utf-8") as f:
    texte = f.read()
for i, r in enumerate(sorted(set(re.findall(r"IEEE_[A-Z_]+", texte)))):
    texte = texte.replace(r, ":".join(["%02x" % (16 * i + j + 1) for j in range(8)]))
RF = json.loads(texte)
regf = {"areas": RF["areas"], "appareils": RF["appareils"], "entites": RF["entites"], "etats": RF["etats"]}
prop = dec.proposer(RF["areas"], RF["appareils"], RF["entites"], RF["etats"], RF["services"])
for role in ("vanne", "consigne"):
    for p in prop["pieces"]:
        assoc = {t["entite"]: dec.entites_associees(t["entite"], regf) for t in p["tetes"]}
        ancien = fp.piece_depuis_saisie({"nom": p["nom"], "sonde": p["sonde"], "tetes": [t["entite"] for t in p["tetes"]],
                                         "humidite": p["humidite"]}, role, p["cle"], p, None, assoc)
        saisie = fp.saisie_piece_proposee(p)
        saisie["nom"] = p["nom"]
        plat, detectee, err = fp.saisie_resolue(saisie, regf)
        assoc2 = {e: dec.entites_associees(e, regf) for e in plat["tetes"]}
        nouveau = fp.piece_depuis_saisie(plat, role, p["cle"], detectee, None, assoc2)
        check(err == {} and nouveau == ancien, "aller-retour identique : %s (%s)" % (p["cle"], role))

print()
print("--- relais de la chaudière : seulement de vrais interrupteurs ---")
R = {"entites": [], "etats": []}
for eid, nom_e, platform, categorie in (("switch.exemple_chaudiere", "Exemple chaudière", "zha", None), ("switch.exemple_chaudiere_turbo", "Exemple chaudière Mode turbo", "zha", "config"),
                                        ("switch.prise", "Prise", "zha", None), ("switch.a_la_fraiche_pilotage", "Pilotage", "a_la_fraiche", None)):
    R["entites"].append({"entity_id": eid, "device_id": None, "area_id": None, "platform": platform, "categorie": categorie})
    R["etats"].append({"entity_id": eid, "state": "off", "attributes": {"friendly_name": nom_e}})
p = dec.proposer([], [], R["entites"], R["etats"], [])
check(p["relais"] == ["switch.exemple_chaudiere", "switch.prise"], "ni réglage d'appareil, ni interrupteur d'À la fraîche : %s" % p["relais"])
check(fp.valeurs_initiales(p)["relais"] == "switch.exemple_chaudiere", "le seul qui parle de la chaudière est proposé")
deux = dict(p, relais_chaudiere=["switch.a", "switch.b"])
check(fp.valeurs_initiales(deux)["relais"] is None, "deux possibles : la personne choisit")
relais = [c for c in fp.f_chaudiere(p, {"relais": "switch.ancien"}) if c["nom"] == "relais"][0]
check(relais["valeur"] == "switch.ancien" and "switch.ancien" in relais["inclure"] and "switch.ancien" not in p["relais"], "un relais déjà choisi reste possible")

print("--- décalage d'une tête, nommé dans la langue de Home Assistant ---")
for nom_e in ("Local temperature offset", "Décalage de température locale", "Lokale Temperaturkalibrierung", "Calibración de temperatura local",
              "Calibrazione della temperatura locale", "Lokale temperatuurkalibratie", "Kalibracja temperatury lokalnej"):
    check(dec._decalage_local("number.exemple_tete", {"friendly_name": nom_e}), nom_e)
check(not dec._decalage_local("number.exemple_tete", {"friendly_name": "Température de consigne éco"}), "une consigne n'est pas un décalage")

print("--- une prévision rangée dans la pièce n'est pas son thermomètre ---")
for platform, attendu in (("a_la_fraiche", "jamais"), ("template", "après la mesure")):
    R = copy.deepcopy(ZHA)
    zone = [a for a in R["areas"] if a["area_id"] == [x for x in R["appareils"] if x["id"] == "d_sej_th"][0]["area_id"]][0]["area_id"]
    R["appareils"].insert(0, {"id": "a_prevision", "area_id": zone, "identifiers": [[platform, "sejour"]], "name": "séjour"})
    R["entites"].insert(0, {"entity_id": "sensor.a_maximum_prevu", "device_id": "a_prevision", "area_id": None, "platform": platform,
                            "disabled_by": None, "device_class": "temperature"})
    R["etats"].insert(0, {"entity_id": "sensor.a_maximum_prevu", "state": "24", "attributes": {"device_class": "temperature"}})
    for e in R["etats"]:
        if e["entity_id"] == "sensor.sejour_temperature":
            e["attributes"]["state_class"] = "measurement"
    check(cap.appareils_de_zone(zone, R)[0] == "d_sej_th", "thermomètre de la zone : le vrai (%s)" % platform)
    p = dec.proposer(R["areas"], R["appareils"], R["entites"], R["etats"], [])
    piece = [x for x in p["pieces"] if x["zone_ha_id"] == zone][0]
    check(piece["sonde"] == "sensor.sejour_temperature" and piece["appareil_sonde"] == "d_sej_th" and piece["humidite"] == "sensor.sejour_humidity",
          "assistant : le vrai thermomètre et son humidité (%s, %s)" % (platform, attendu))
    check(("sensor.a_maximum_prevu" in p["ecartes_tetes"]) == (platform == "a_la_fraiche"), "liste des capteurs écartés (%s)" % platform)
check(cap.thermometre("a_prevision", dict(ZHA, entites=[{"entity_id": "sensor.x", "device_id": "a_prevision", "platform": "a_la_fraiche",
                                                         "device_class": "temperature"}])) is None, "choisi à la main : refusé, pas pris pour un thermomètre")
check(fp.erreurs_humidite({"douche": True}) == {"douche": "humidite_manquante"} and fp.erreurs_humidite({"douche": True, "humidite": "x"}) == {}
      and fp.erreurs_humidite({"occupation_nuit": True, "humidite": "x"}, False) == {"occupation_nuit": "humidite_eteinte"}
      and fp.erreurs_humidite({}, False) == {}, "douche ou nuit : message clair sans humidité")
check(fp.erreur_option_humidite({"humidite": False}, [{"douche": True}]) == {"humidite": "humidite_necessaire"}
      and fp.erreur_option_humidite({"humidite": True}, [{"douche": True}]) == {} and fp.erreur_option_humidite({}, [{}]) == {}, "option « Humidité » gardée si besoin")

print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
