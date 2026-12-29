"""Banc des fonctions facultatives : fonctions facultatives activables depuis le panneau (module pur `fonctions`, textes, vues du tableau de
bord, traductions, carte JavaScript). Sans Home Assistant."""
import importlib
import json
import os
import re
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
INTEGRATION = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
fonctions = importlib.import_module(P + ".fonctions")
tableau = importlib.import_module(P + ".tableau")
textes_info = importlib.import_module(P + ".textes_info")
descriptions = importlib.import_module(P + ".descriptions")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


CTX = {"gazpar": [{"valeur": "sensor.gaz_a", "nom": "Compteur A"}], "fenetres_volets": 2, "humidites": 1,
       "thermometres": [{"valeur": "sensor.dehors", "nom": "Jardin"}, {"valeur": "sensor.abri", "nom": "Abri"}],
       "notifications": [{"valeur": "notify.mobile_app_pixel", "nom": "Application mobile : pixel"}]}
VIDE = {"gazpar": [], "fenetres_volets": 0, "humidites": 0, "thermometres": [], "notifications": []}
OPTIONS = {"emetteur": "radiateurs", "options": {"essais": True}, "exterieur": {"sonde": "sensor.vieux", "batterie": "sensor.b"},
           "notifications": {"services": []}}

print("--- Fonctions selon le type de chauffage ---")
check(fonctions.pertinentes("plancher") == list(fonctions.ORDRE) and len(fonctions.ORDRE) == 8, "chauffage à eau : huit fonctions, sans climatisation ni délestage")
check("gaz" not in fonctions.pertinentes("electrique") and len(fonctions.pertinentes("electrique")) == 8 and "delestage" in fonctions.pertinentes("electrique"), "électrique : pas de gaz, le délestage en plus")
check(all(fonctions.INFOS[c][0] and fonctions.INFOS[c][1].endswith(".") for c in fonctions.ORDRE), "un titre et une phrase par fonction")

print("--- Détection ---")
etats = [{"entity_id": "sensor.a", "attributes": {"friendly_name": "Gazpar A", "device_class": "energy", "daily": 12}},
         {"entity_id": "sensor.b", "attributes": {"device_class": "energy"}},
         {"entity_id": "sensor.c", "attributes": {"friendly_name": "Via l'intégration"}},
         {"entity_id": "sensor.d", "attributes": {"device_class": "gas", "daily": 3}},
         {"entity_id": "switch.e", "attributes": {"daily": 1, "device_class": "energy"}}]
trouves = fonctions.candidats_gazpar(etats, {"sensor.c": "gazpar", "sensor.b": "autre"})
check([t["valeur"] for t in trouves] == ["sensor.a", "sensor.c", "sensor.d"], "Gazpar : intégration gazpar ou énergie/gaz avec « daily »")
check(trouves[0]["nom"] == "Gazpar A" and trouves[2]["nom"] == "d", "Gazpar : nom d'usage, sinon l'identifiant sans le domaine")
thermos = [{"entite": "sensor.salon", "nom": "Salon"}, {"entite": "sensor.dehors", "nom": "Jardin"}, {"entite": "sensor.vieux", "nom": "Vieux"}]
cand = fonctions.candidats_thermometres(thermos, ["sensor.salon", None], "sensor.vieux")
check([c["valeur"] for c in cand] == ["sensor.dehors", "sensor.vieux"], "thermomètre extérieur : pas celui d'une pièce, le choix actuel reste")
check(fonctions.nom_service_notification("notify.mobile_app_pixel_8") == "Application mobile : pixel 8"
      and fonctions.nom_service_notification("notify.salon_tv") == "Salon tv"
      and fonctions.nom_service_notification("notify.notify") == "Notification par défaut", "noms d'usage des services de messages")
check("notify." not in json.dumps([fonctions.nom_service_notification(s) for s in ("notify.mobile_app_x", "notify.a_b")]), "aucun identifiant dans un nom d'usage")

print("--- Lignes trouvé / manquant ---")
for cle in fonctions.ORDRE:
    for ctx in (CTX, VIDE):
        lignes = fonctions.etat_prerequis(cle, ctx)
        check(lignes and all(l[0] in "✓✗" for l in lignes) and not re.search(r"\b(sensor|switch|cover|notify)\.\w", " ".join(lignes)),
              "%s : lignes ✓ ou ✗ sans identifiant (%s)" % (cle, "trouvé" if ctx is CTX else "rien trouvé"))
check(fonctions.etat_prerequis("gaz", VIDE)[0].startswith("✗") and "Marketplace" in fonctions.etat_prerequis("gaz", VIDE)[0], "gaz manquant : dit quoi installer")
check(fonctions.etat_prerequis("volets", VIDE)[0].startswith("✗") and "fenêtres" in fonctions.etat_prerequis("volets", VIDE)[0], "volets manquants : dit où les déclarer")
check(fonctions.etat_prerequis("gaz", dict(CTX, gazpar=CTX["gazpar"] * 2))[0].startswith("✓ 2 capteurs"), "gaz : plusieurs capteurs, il faut choisir")

print("--- Refus d'activation ---")
check(fonctions.refus("gaz", VIDE, OPTIONS, {})[0] == "fonction_gaz_sans_capteur", "gaz sans capteur : refus")
check(fonctions.refus("gaz", CTX, OPTIONS, {})[0] == "fonction_gaz_prix", "gaz avec un seul capteur mais sans prix : le prix manque")
check(fonctions.refus("gaz", CTX, OPTIONS, {"prix_kwh": 0.1}) is None, "gaz : l'unique capteur est choisi seul")
deux = dict(CTX, gazpar=[{"valeur": "sensor.gaz_a", "nom": "A"}, {"valeur": "sensor.gaz_b", "nom": "B"}])
check(fonctions.refus("gaz", deux, OPTIONS, {"prix_kwh": 0.1})[0] == "fonction_gaz_choix", "gaz : plusieurs capteurs, un choix est demandé")
check(fonctions.refus("gaz", deux, OPTIONS, {"prix_kwh": 0.1, "gazpar": "sensor.autre"})[0] == "fonction_gaz_choix", "gaz : un capteur inconnu est refusé")
check(fonctions.refus("gaz", deux, OPTIONS, {"prix_kwh": 0.1, "gazpar": "sensor.gaz_b"}) is None, "gaz : capteur choisi")
check(fonctions.refus("gaz", CTX, OPTIONS, {"prix_kwh": 9})[0] == "fonction_gaz_prix", "gaz : prix hors bornes refusé")
check(fonctions.refus("gaz", CTX, OPTIONS, {"prix_kwh": 0.1, "debut_journee_h": 30})[0] == "fonction_gaz_debut", "gaz : début de journée hors bornes refusé")
check(fonctions.refus("volets", VIDE, OPTIONS, {})[0] == "fonction_volets_sans_fenetre" and fonctions.refus("volets", CTX, OPTIONS, {}) is None,
      "volets : refus sans fenêtre avec volet")
check(fonctions.refus("humidite", VIDE, OPTIONS, {})[0] == "fonction_humidite_sans_capteur" and fonctions.refus("humidite", CTX, OPTIONS, {}) is None,
      "humidité : refus sans capteur d'humidité")
check(fonctions.refus("piles", VIDE, OPTIONS, {}) is None and fonctions.refus("essais", VIDE, OPTIONS, {}) is None, "piles et essais : rien à vérifier")
check(fonctions.refus("exterieur", CTX, OPTIONS, {"sonde": "sensor.abri"}) is None
      and fonctions.refus("exterieur", CTX, {}, {"sonde": "sensor.salon"})[0] == "fonction_exterieur_choix"
      and fonctions.refus("exterieur", CTX, {}, {})[0] == "fonction_exterieur_choix", "thermomètre extérieur : un candidat obligatoire")
check(fonctions.refus("notifications", CTX, OPTIONS, {"services": ["notify.mobile_app_pixel"]}) is None
      and fonctions.refus("notifications", CTX, OPTIONS, {"services": []})[0] == "fonction_notifications_choix"
      and fonctions.refus("notifications", CTX, OPTIONS, {"services": ["notify.inconnu"]})[0] == "fonction_notifications_choix",
      "notifications : au moins un service connu")

print("--- Options à écrire ---")
avant = json.dumps(OPTIONS, sort_keys=True)
n = fonctions.options_apres("gaz", True, OPTIONS, CTX, {"prix_kwh": "0,106".replace(",", ".")})
check(n["options"]["gaz"] == {"gazpar": "sensor.gaz_a", "prix_kwh": 0.106, "debut_journee_h": 6} and n["options"]["essais"] is True,
      "gaz activé : capteur unique, début de journée 6 h, le reste intact")
check(json.dumps(OPTIONS, sort_keys=True) == avant, "les options d'origine ne sont pas modifiées")
check("gaz" not in fonctions.options_apres("gaz", False, n, CTX)["options"], "gaz désactivé : l'option est retirée")
for cle in ("volets", "humidite", "piles", "essais"):
    on = fonctions.options_apres(cle, True, OPTIONS, CTX)
    off = fonctions.options_apres(cle, False, on, CTX)
    check(on["options"][cle] is True and off["options"][cle] is False and fonctions.est_active(cle, on) and not fonctions.est_active(cle, off),
          "%s : case cochée puis décochée" % cle)
pilote = {"options": {"volets": True}, "volets_pilotage": {"actif": True, "volets": ["cover.a"], "heure_vie": "07:30"}}
off = fonctions.options_apres("volets", False, pilote, CTX)
check(off["volets_pilotage"]["actif"] is False and off["volets_pilotage"]["volets"] == ["cover.a"] and off["volets_pilotage"]["heure_vie"] == "07:30",
      "volets désactivés : le pilotage s'arrête, ses réglages sont gardés")
e = fonctions.options_apres("exterieur", True, OPTIONS, CTX, {"sonde": "sensor.abri"})
check(e["exterieur"] == {"sonde": "sensor.abri"}, "thermomètre extérieur changé : les capteurs de l'ancien ne suivent pas")
e2 = fonctions.options_apres("exterieur", True, OPTIONS, CTX, {"sonde": "sensor.vieux"})
check(e2["exterieur"] == {"sonde": "sensor.vieux", "batterie": "sensor.b"}, "même thermomètre : ses capteurs sont gardés")
check("exterieur" not in fonctions.options_apres("exterieur", False, OPTIONS, CTX), "thermomètre extérieur retiré")
no = fonctions.options_apres("notifications", True, OPTIONS, CTX, {"services": ["notify.mobile_app_pixel"]})
check(no["notifications"] == {"services": ["notify.mobile_app_pixel"]} and fonctions.est_active("notifications", no)
      and fonctions.options_apres("notifications", False, no, CTX)["notifications"] == {"services": []}, "notifications : services écrits, puis vidés")
check(fonctions.reglages_actuels("gaz", {})["debut_journee_h"] == 6, "début de journée du gaz par défaut : 6 h")
d = fonctions.description("gaz", {}, CTX)
check(set(d) >= {"cle", "titre", "phrase", "prerequis", "active", "etat_prerequis", "reglages", "choix", "onglet", "onglet_titre"}
      and d["onglet"] == "gaz" and d["onglet_titre"] == "Gaz" and d["choix"] == CTX["gazpar"], "ligne de `fonctions_lire` complète")
check(fonctions.description("notifications", {}, CTX)["onglet"] is None, "notifications : aucun onglet")

print("--- Textes ---")
interdit = re.compile(r"—|–|\b(sensor|switch|cover|notify|binary_sensor|number|climate)\.\w|https?://|pas [^.]{1,40} mais ", re.I)
for cle in fonctions.ORDRE:
    texte = textes_info.prerequis_fonction(cle)
    tout = texte + " " + fonctions.INFOS[cle][1] + " " + " ".join(fonctions.etat_prerequis(cle, VIDE))
    check(texte.strip() and not interdit.search(tout), "%s : prérequis non vide, sans tiret cadratin ni identifiant" % cle)
check(textes_info.BLOC_GAZ[1] in textes_info.prerequis_fonction("gaz") and textes_info.BLOC_VOLETS[1] in textes_info.prerequis_fonction("volets"),
      "gaz et volets : les lignes de l'assistant sont reprises (une seule source)")

print("--- Vues du tableau ---")
PIECES = [{"cle": "salon", "nom": "Salon", "sonde": "sensor.t", "humidite": "sensor.h", "douche": False, "nuit": True},
          {"cle": "sdb", "nom": "Salle de bain", "sonde": "sensor.t2", "humidite": None, "douche": False, "nuit": False}]


def titres(options, type_="radiateurs", **extra):
    opts = {"emetteur": type_ if type_ != "electrique" else "radiateurs", "options": options}
    if type_ == "electrique":
        opts["type_chauffage"] = "electrique"
    return opts


def vues(opts, reglages=None, quand="chauffage"):
    conf = tableau.configuration_tableau({"options": opts}, PIECES, ["JOUR"], {}, reglages or {"volets": ["cover.test_a"]}, quand)
    return conf, [v["title"] for v in conf["views"]]


_c, t = vues(titres({}))
check(t == ["Accueil", "Pièces", "Programme", "Suivi", "Réglages", "Modèle", "Fonctions", "Aide"], "aucune fonction active : " + ", ".join(t))
_c, t = vues(titres({"gaz": {"gazpar": "sensor.g", "prix_kwh": 0.1}, "volets": True, "humidite": True, "piles": True, "essais": True}))
check(t == ["Accueil", "Pièces", "Programme", "Volets", "Suivi", "Réglages", "Gaz", "Piles et signal", "Essais", "Modèle", "Fonctions", "Aide"],
      "toutes actives : onglets dans l'ordre, puis Fonctions, puis Aide : " + ", ".join(t))
for cle, titre_ in (("gaz", "Gaz"), ("volets", "Volets"), ("piles", "Piles et signal"), ("essais", "Essais")):
    valeur = {"gazpar": "sensor.g", "prix_kwh": 0.1} if cle == "gaz" else True
    _c, t = vues(titres({cle: valeur}))
    check(titre_ in t and len(t) == 9, "%s : l'onglet n'existe que si la fonction est active" % cle)
    _c, t = vues(titres({cle: False if cle != "gaz" else None}))
    check(titre_ not in t, "%s : onglet absent quand la fonction est inactive" % cle)
_c, t = vues(titres({"humidite": True}))
check(len(t) == 8 and "Humidité" not in t and "humidite" not in fonctions.ONGLETS, "humidité active : aucun onglet propre, elle se règle dans Fonctions")
_c, t = vues(titres({"gaz": {"gazpar": "sensor.g", "prix_kwh": 0.1}}, "electrique"))
check("Gaz" not in t, "électrique : jamais d'onglet Gaz")
conf, t = vues(titres({"volets": True, "humidite": True, "essais": True}))
par_titre = {v["title"]: v for v in conf["views"]}
check(par_titre["Fonctions"]["path"] == "fonctions" and par_titre["Fonctions"]["icon"] == "mdi:puzzle-outline"
      and par_titre["Fonctions"]["subview"] is True and par_titre["Fonctions"]["cards"] == [{"type": "custom:chauffage-fonctions"}], "vue Fonctions : une seule carte, adresse et icône voulues")
check(tableau.types_de_cartes(conf) <= set(tableau.TYPES_CARTES), "types de cartes connus")
volets = json.dumps(par_titre["Volets"], ensure_ascii=False)
check("cover.test_a" in volets and "Configurer, Volets roulants" in volets and "Réglages détaillés (heures, température maximale, choix des volets, règles d'ouverture et de fermeture)" in volets
      and "pilotage_reel_volets" not in volets, "vue Volets : position des volets, renvoi vers Configurer, pas de pilotage tant qu'il est coupé")
pilotes = {"options": {"volets": True}, "volets_pilotage": {"actif": True, "volets": ["cover.test_a"]}}
conf_h, _t = vues(pilotes)
volets_h = json.dumps([v for v in conf_h["views"] if v["title"] == "Volets"][0], ensure_ascii=False)
check("Horaires du jour" in volets_h and not [x for x in ("Période en cours", "volets_periode", "plafond_chaud", "fonction_solaire", "chaleur") if x in volets_h],
      "vue Volets en chauffage : les horaires, rien sur la protection")
_c, t = vues({"options": {"volets": True, "piles": True, "essais": True, "gaz": {"gazpar": "sensor.g"}}, "volets_pilotage": pilotes["volets_pilotage"]}, quand="protection")
check(t == ["Accueil", "Volets", "Suivi", "Réglages", "Gaz", "Piles et signal", "Fonctions", "Aide"] and [v["title"] for v in _c["views"] if not v.get("subview")] == t[:4],
      "protection : quatre pages, rien du chauffage : " + ", ".join(t))
check(_c["views"][0]["cards"][0]["heading"] == "Prochaine aération", "protection : l'aération en tout premier")
boutons = {c["tap_action"]["navigation_path"].rsplit("/", 1)[1] for v in _c["views"] for c in v["cards"] if c.get("type") == "button"}
check(boutons == {v["path"] for v in _c["views"] if v.get("subview")} and all(v["back_path"].startswith("/chauffage-predictif/") for v in _c["views"] if v.get("subview")),
      "chaque page secondaire a son bouton et son retour")
for ailleurs in ("Consignes", "Confort temporaire", "Pilotage réel\"", "Chauffage général"):
    check(ailleurs not in json.dumps([v for v in _c["views"] if v["title"] in ("Accueil", "Réglages", "Suivi")], ensure_ascii=False), "protection : pas de « %s »" % ailleurs.strip('"\\'))
conf_p, _t = vues(pilotes, quand="protection")
volets_p = json.dumps([v for v in conf_p["views"] if v["title"] == "Volets"][0], ensure_ascii=False)
check("switch.chauffage_predictif_pilotage_reel_volets" in volets_p and "sensor.chauffage_predictif_volets" in volets_p
      and "binary_sensor.chauffage_predictif_commande_volets" in volets_p, "vue Volets : interrupteur du pilotage réel quand le pilotage est actif")
check("Humidité" not in par_titre, "humidité active : aucune vue Humidité (elle se règle dans Fonctions)")
vue_p = [v for v in conf_p["views"] if v["title"] == "Volets"][0]
titres_cartes = [c.get("title") for c in vue_p["cards"]]
check(titres_cartes[1:4] == ["Réglages", "Horaires du jour", "Période en cours"] and titres_cartes.index("Réglages") < titres_cartes.index("Vos volets"),
      "vue Volets : Réglages en haut, horaires du jour et période juste dessous : %s" % titres_cartes)
lignes_reglages = [e["name"] for e in vue_p["cards"][1]["entities"]]
check(lignes_reglages == ["Période", "Ouverture pièces de vie", "Ouverture chambres", "Fermer avant coucher (min)", "Température maximale (°C)",
                          "Pilotage réel des volets"] and all(len(n) <= 26 for n in lignes_reglages), "carte Réglages : noms courts, pilotage réel dedans")
check("select.chauffage_predictif_volets_periode" in json.dumps(vue_p) and "time.chauffage_predictif_volets_heure_vie" in json.dumps(vue_p)
      and "number.chauffage_predictif_volets_plafond_chaud" in json.dumps(vue_p), "réglages : entités select, time et number")
essais = json.dumps(par_titre["Essais"], ensure_ascii=False)
check("switch.chauffage_predictif_essais" in essais and "number.chauffage_predictif_essais_budget_h" in essais
      and "sensor.chauffage_predictif_essais_etat" in essais, "vue Essais : interrupteur, budget, état")
maison = json.dumps(par_titre["Accueil"], ensure_ascii=False)
check("prix_kwh" not in maison and "suivi_piles" not in maison, "vue Maison : plus de prix du kWh ni de suivi des piles")
aide = json.dumps(par_titre["Aide"], ensure_ascii=False)
check("Changer une pile" not in aide and "Essais pendant une absence" in aide, "Aide : rien sur les piles tant qu'elles ne sont pas suivies")

print("--- Traductions ---")
fr = json.load(open(os.path.join(INTEGRATION, "translations", "fr.json"), encoding="utf-8"))
en = json.load(open(os.path.join(INTEGRATION, "translations", "en.json"), encoding="utf-8"))
cles_refus = ("fonction_inconnue", "fonction_indisponible", "fonction_gaz_sans_capteur", "fonction_gaz_choix", "fonction_gaz_prix",
              "fonction_gaz_debut", "fonction_volets_sans_fenetre", "fonction_humidite_sans_capteur", "fonction_exterieur_choix",
              "fonction_notifications_choix", "fonction_configuration_invalide", "fonction_presence_sans_appareil", "fonction_delestage_a_regler")
check(all(fr["exceptions"].get(c, {}).get("message") for c in cles_refus), "un message pour chaque refus")
check(set(en["exceptions"]) == set(fr["exceptions"]) and set(en["selector"]) == set(fr["selector"]), "en.json : les mêmes messages, en anglais")
source = open(os.path.join(INTEGRATION, "fonctions.py"), encoding="utf-8").read() + open(os.path.join(INTEGRATION, "fonctions_ha.py"), encoding="utf-8").read()
utilisees = set(re.findall(r'"(fonction_[a-z_]+)"', source))
check(utilisees <= set(cles_refus), "toutes les clés de refus du code sont traduites %s" % sorted(utilisees - set(cles_refus)))
phrase = "Vous pourrez activer ces fonctions plus tard dans Redoux, page Réglages, bouton Fonctions."
check(textes_info.PHRASE_FONCTIONS_PLUS_TARD == phrase and phrase in fr["config"]["step"]["options"]["description"]
      and phrase in fr["options"]["step"]["options"]["description"], "écrans d'options : la phrase vers la page Fonctions")
check(not any(interdit.search(m["message"]) for m in fr["exceptions"].values()), "messages : ni tiret cadratin ni identifiant")

print("--- Carte JavaScript ---")
js = os.path.join(INTEGRATION, "frontend", "fonctions.js")
texte_js = open(js, encoding="utf-8").read()
check("http://" not in texte_js and "https://" not in texte_js and not re.search(r"^\s*import ", texte_js, re.M), "JavaScript pur : aucune adresse externe, aucun import")
check("customElements.define(\"chauffage-fonctions\"" in texte_js and "fonctions_lire" in texte_js and "fonction_regler" in texte_js
      and "location.reload()" in texte_js and "sessionStorage" in texte_js, "carte déclarée, services appelés, rechargement de la page")
check(texte_js.count("try {") >= 3 and "min-height: 44px" in texte_js, "sessionStorage dans un try/catch, boutons de 44 px au moins")
check(re.search(r"var\(--primary-text-color", texte_js) and re.search(r"var\(--card-background-color", texte_js), "thèmes clair et sombre : variables CSS de HA")
source_carte = open(os.path.join(INTEGRATION, "carte_grille.py"), encoding="utf-8").read()
check('"fonctions.js"' in source_carte, "la carte est servie avec grille.js")
if shutil.which("node"):
    r = subprocess.run(["node", os.path.join(ICI, "fonctions_cas.js")], capture_output=True, text=True)
    echecs = [l for l in r.stdout.splitlines() if l.startswith("ECHEC")]
    check(r.returncode == 0 and not echecs and r.stdout.count("OK") >= 10, "cas JavaScript (fonctions pures) : %d lignes OK %s" % (r.stdout.count("OK"), echecs))
else:
    print("  node absent : cas JavaScript sautés")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
