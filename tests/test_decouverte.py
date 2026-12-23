"""Banc de la découverte des pièces (decouverte.py) sur des registres fictifs (tests/donnees/registres_fictifs.json)."""
import importlib
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
dec = importlib.import_module("custom_components.chauffage_predictif.decouverte")

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


# Les adresses IEEE ne sont pas écrites dans le dépôt : le fichier porte des repères remplacés ici.
IEEE = {}
for i, repere in enumerate(["THERMO_SALON", "TETE_SALON_1", "TETE_SALON_2", "THERMO_CHAMBRE", "TETE_CHAMBRE",
                            "TETE_BUREAU", "THERMO_CAVE", "RELAIS"]):
    IEEE["IEEE_" + repere] = ":".join(["%02x" % (16 * i + j + 1) for j in range(8)])
with open(os.path.join(ICI, "donnees", "registres_fictifs.json"), encoding="utf-8") as f:
    texte = f.read()
for repere in IEEE:
    texte = texte.replace(repere, IEEE[repere])
R = json.loads(texte)
reg = {"entites": R["entites"], "appareils": R["appareils"], "etats": R["etats"], "areas": R["areas"]}

p = dec.proposer(R["areas"], R["appareils"], R["entites"], R["etats"], R["services"])
cles = [x["cle"] for x in p["pieces"]]
check(sorted(cles) == ["chambre_test", "salon_test"], "deux pièces proposées : %s" % cles)
par_cle = {x["cle"]: x for x in p["pieces"]}
salon = par_cle["salon_test"]
check(salon["sonde"] == "sensor.exemple_salon_temperature", "sonde du salon = le thermomètre de la pièce")
check(salon["humidite"] == "sensor.exemple_salon_humidite", "humidité sur l'appareil du thermomètre")
check(salon["sonde_batterie"] == "sensor.exemple_salon_batterie" and salon["sonde_rssi"] == "sensor.exemple_salon_signal",
      "batterie et signal du thermomètre")
check([t["entite"] for t in salon["tetes"]] == ["climate.test_tete_salon_1", "climate.test_tete_salon_2"], "deux têtes")
check(salon["libelle"] == "Salon test : thermomètre + 2 têtes + humidité", "libellé : %s" % salon["libelle"])
check(par_cle["chambre_test"]["libelle"] == "Chambre test : thermomètre + 1 tête" and par_cle["chambre_test"]["humidite"] is None,
      "libellé sans humidité")
check(salon["tetes"][0]["hvac_action"] and not salon["tetes"][1]["hvac_action"], "hvac_action lu par tête")
check(salon["tetes"][0]["batterie"] == "sensor.exemple_tete_salon_1_batterie"
      and salon["tetes"][0]["defaut"] == "binary_sensor.exemple_tete_salon_1_defaut", "capteurs facultatifs de la tête")

# Jamais une température d'appareil de tête comme sonde.
toutes = [x["sonde"] for x in p["pieces"]]
check("sensor.exemple_tete_salon_1_temperature" not in toutes and "sensor.exemple_tete_bureau_temperature" not in toutes,
      "température d'une tête jamais retenue comme sonde")
check(sorted(p["ecartes_tetes"]) == ["sensor.exemple_tete_bureau_temperature", "sensor.exemple_tete_salon_1_temperature"],
      "températures de têtes écartées listées")
manques = {x["zone_ha"]: x["libelle"] for x in p["incompletes"]}
check(manques.get("Bureau test") == "Bureau test : pas de thermomètre", "bureau : seul le thermomètre d'une tête -> pas de thermomètre")
check(manques.get("Cave test") == "Cave test : pas de tête", "cave : thermomètre sans tête")
check("bureau_test" not in cles, "pièce incomplète non proposée")

check(p["relais"] == ["switch.exemple_autre", "switch.exemple_faux", "switch.exemple_relais"],
      "relais candidats (interrupteur de tête écarté) : %s" % p["relais"])
check(p["meteo"] == ["weather.exemple_commune"] and p["calendriers"] == ["calendar.exemple_chauffage"]
      and p["volets"] == ["cover.exemple_volet"] and p["zone_home"], "météo, calendrier, volets, zone")
check(p["notifications"] == ["notify.mobile_app_exemple"], "notifications vers un téléphone seulement")

print("--- Têtes d'une zone sans thermomètre, météo recommandée ---")
orph = [x for x in p["incompletes"] if x["manque"] == "thermometre"]
check(len(orph) == 1 and orph[0]["zone_ha"] == "Bureau test" and [t["entite"] for t in orph[0]["tetes"]] != []
      and all(t.get("appareil") for t in orph[0]["tetes"]), "zone sans thermomètre : ses têtes sont proposées au rattachement")
check(all("tetes" not in x for x in p["incompletes"] if x["manque"] == "tete"), "zone sans tête : aucune tête")
check(p["meteo_france"] == [], "pas de météo recommandée par défaut")
etats_mf = R["etats"] + [{"entity_id": "weather.exemple_france", "state": "sunny", "attributes": {}}]
entites_mf = R["entites"] + [{"entity_id": "weather.exemple_france", "device_id": None, "area_id": None, "platform": "meteo_france"}]
p_mf = dec.proposer(R["areas"], R["appareils"], entites_mf, etats_mf, R["services"])
check(p_mf["meteo_france"] == ["weather.exemple_france"] and "weather.exemple_france" in p_mf["meteo"],
      "météo de la plateforme recommandée en France repérée")

# Clés uniques et valides.
check(dec._cle_unique("Salon!", ["salon"]) == "salon_2" and dec.slug("Éco 1er") == "eco_1er", "clés de pièce uniques")
check(dec.slug("") == "piece" and dec.slug("12") == "piece_12", "clé valide même sans lettre")

# Entités associées à une tête.
a1 = dec.entites_associees("climate.test_tete_salon_1", reg)
check(a1.get("sonde_deportee") == "number.exemple_t1_sonde" and a1.get("sonde_deportee_choix") == "switch.exemple_t1_choix"
      and a1.get("type_choix") == "switch", "tête 1 : sonde déportée et interrupteur de choix")
check(a1.get("decalage_entite") == "number.exemple_t1_decalage", "tête 1 : décalage local")
check(a1.get("batterie") == "sensor.exemple_tete_salon_1_batterie" and a1.get("lqi") == "sensor.exemple_tete_salon_1_lqi"
      and a1.get("defaut") == "binary_sensor.exemple_tete_salon_1_defaut" and "rssi" not in a1, "tête 1 : batterie, lqi, défaut")
a2 = dec.entites_associees("climate.test_tete_salon_2", reg)
check(a2.get("sonde_deportee_choix") == "select.exemple_tete_salon_2_sonde" and a2["type_choix"] == "select"
      and a2["choix_externe"] == "External" and a2["choix_interne"] == "Internal"
      and a2["options"] == ["Internal", "External", "External_2"], "tête 2 : choix par liste, options lues")
check(a2.get("sonde_deportee") == "number.exemple_t2_sonde" and "decalage_entite" not in a2, "tête 2 : sonde seule")
check(dec.entites_associees("climate.test_tete_chambre", reg) == {}, "tête sans entité associée : vide")
check(dec.entites_associees("climate.inconnue", reg) == {}, "tête inconnue : vide")

# Adresse IEEE ZHA.
check(dec.ieee_zha("switch.exemple_relais", reg) == IEEE["IEEE_RELAIS"], "IEEE lue dans le registre des appareils")
check(dec.ieee_zha("switch.exemple_autre", reg) is None, "relais non ZHA : pas d'IEEE")
check(dec.ieee_zha("switch.exemple_faux", reg) is None, "identifiant ZHA mal formé : pas d'IEEE")
check(dec.ieee_zha("switch.inconnu", reg) is None, "entité inconnue : pas d'IEEE")

# Radiateurs électriques : toute zone qui a un thermomètre devient une pièce, sans tête ; rien n'est deviné pour les relais.
pe = dec.proposer(R["areas"], R["appareils"], R["entites"], R["etats"], R["services"], electrique=True)
par_cle_e = {x["cle"]: x for x in pe["pieces"]}
check({"salon_test", "chambre_test"} <= set(par_cle_e) and all(x["tetes"] == [] for x in pe["pieces"]),
      "électrique : pièces avec thermomètre, sans tête")
check(par_cle_e["salon_test"]["libelle"] == "Salon test : thermomètre + humidité" and par_cle_e["chambre_test"]["libelle"] == "Chambre test : thermomètre",
      "électrique : libellé sans tête")
check(par_cle_e["salon_test"]["sonde"] == salon["sonde"] and all(i["manque"] != "tete" for i in pe["incompletes"]),
      "électrique : aucune zone « pas de tête »")

# Registres vides : aucune exception.
v = dec.proposer([], [], [], [], [])
check(v["pieces"] == [] and v["incompletes"] == [] and v["zone_home"] is False, "registres vides")
v = dec.proposer(None, None, None, None)
check(v["pieces"] == [], "registres absents")

print()
print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
