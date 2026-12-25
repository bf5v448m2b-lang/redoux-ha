"""Banc du raccordement de la pompe à chaleur air/air (pac.py, essai_pac.py et les variantes de textes et d'écrans) : ce que le
moteur publie devient l'entrée de `pac_pur.cycle`, un ordre devient un ou deux appels, une pièce garde ses unités hors de la fiche.
Sans Home Assistant."""
import asyncio
import importlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
pac = importlib.import_module(P + ".pac")
pur = importlib.import_module(P + ".pac_pur")
rad = importlib.import_module(P + ".radiateurs_electriques")
cm = importlib.import_module(P + ".config_modele")
fp = importlib.import_module(P + ".flux_pur")
fonctions = importlib.import_module(P + ".fonctions")
mes = importlib.import_module(P + ".mise_en_service")
ti = importlib.import_module(P + ".textes_info")
schemas = importlib.import_module(P + ".schemas")
tableau = importlib.import_module(P + ".tableau")
controles = importlib.import_module(P + ".controles")
rc = importlib.import_module(P + ".reglages_conseilles")
essai = importlib.import_module(P + ".essai_pac")
cf = moteur_importable.chauffage_fiche()
ok = True
PARIS = timezone(timedelta(hours=1))
H = datetime(2043, 1, 12, 10, 0, tzinfo=PARIS)
PAC = {"type_chauffage": "pac", "emetteur": "radiateurs"}


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


def ev(mode, debut_h, fin_h):
    return {"mode": mode, "start": (H + timedelta(hours=debut_h)).isoformat(), "end": (H + timedelta(hours=fin_h)).isoformat()}


print("--- États du moteur -> demande de chauffage ---")
with open(os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "moteur", "regulateur.py"), encoding="utf-8") as f:
    corps = f.read()
corps = corps[corps.index("def decider_zone("):corps.index("# CONSIGNE DES TETES")]
publies = set(re.findall(r'(?<!_)etat = "([A-Z_]+)"', corps)) | {"CHAUFFE", "PRECHAUFFE", "CIBLE_ATTEINTE", "HORS_GEL"}
connus = set(pac.ETATS_CHAUDS) | set(pac.ETATS_SANS_CHAUFFAGE)
check(publies == connus and not set(pac.ETATS_CHAUDS) & set(pac.ETATS_SANS_CHAUFFAGE), "tous les états du moteur sont classés %s" % sorted(publies ^ connus))


def demande(etat, general=True, **k):
    zone = {"etat": etat, "cible_optimisee": 21.0, "temperature": 20.0, "source_temperature": "sonde", "mode_calendrier": "CONFORT"}
    recente = k.pop("clim_recente", False)
    return pac.demande_piece(dict(zone, **k), [], H, general, 21.0, recente)


check(all(demande(e)["chaud"] == 21.0 for e in pac.ETATS_CHAUDS), "pièce chauffée ou tenue : la consigne du moteur")
check(all(demande(e)["chaud"] is None for e in pac.ETATS_SANS_CHAUFFAGE + ("ETAT_NOUVEAU", None)), "soleil, fin anticipée, fenêtre, état inconnu : pas de chauffage")
check(demande("CHAUFFE", general=False)["chaud"] is None, "chauffage général éteint : pas de chauffage")
check(demande("CIBLE_ATTEINTE", tolerance_piece_ouverte=1.5)["chaud"] == demande("TOLERANCE_PIECE_OUVERTE", tolerance_piece_ouverte=1.5)["chaud"] == 19.5,
      "pièce ouverte sur une voisine : même consigne abaissée dans les deux états")
check(demande("FENETRE_OUVERTE")["fenetre"] and not demande("FENETRE_OUVERTE", clim_recente=True)["fenetre"], "baisse due à la climatisation : pas une fenêtre")
check(demande("CHAUFFE", source_temperature="estimation_autres_zones")["temperature"] is None and demande("CHAUFFE")["temperature"] == 20.0,
      "température estimée : pas une mesure")
# Au début d'un Confort, le mode publié par le moteur a jusqu'à 5 minutes de retard : le calendrier fait foi à l'instant même.
passage = [ev("ECO", -8, 0), ev("CONFORT", 0, 5), ev("CONFORT", 21, 23)]
juste_apres = pac.demande_piece({"etat": "CIBLE_ATTEINTE", "mode_calendrier": "ECO"}, passage, H + timedelta(minutes=1), True, 21.0)
check(juste_apres["mode"] == "CONFORT", "une minute après le début du Confort : Confort, même si le moteur dit encore Éco")
check(pac.demande_piece({"mode_calendrier": "ECO"}, passage, H - timedelta(minutes=1), True, 21.0)["mode"] == "ECO"
      and pac.demande_piece({"mode_calendrier": "ABSENT"}, [], H, True, 21.0)["mode"] == "ABSENT", "sinon le mode en cours ; sans événement lisible, celui du moteur")
check(demande("HORS_GEL", mode_calendrier="AUCUN")["mode"] is None and pac.demande_piece(None, None, H, True, None)["chaud"] is None, "sans calendrier ni zone : rien")

print("--- Prochain Confort, prévisions ---")
check(pac.confort_dans_h([ev("ECO", -2, 3), ev("CONFORT", 3, 8)], H) == 3.0, "Confort dans 3 h")
check(pac.confort_dans_h([ev("CONFORT", 3, 8), ev("ABSENT", -1, 5)], H) == 5.0, "une absence masque le Confort jusqu'à sa fin")
check(pac.confort_dans_h([ev("CONFORT", 3, 8), ev("ABSENT", -1, 30)], H) is None and pac.confort_dans_h([ev("CONFORT", 25, 30)], H) is None, "absence longue, ou plus de 24 h : rien")
check(pac.confort_dans_h([{"mode": "CONFORT", "start": "?", "end": None}, None], H) is None and pac.confort_dans_h(None, H) is None, "calendrier illisible")
prev = [{"datetime": (H + timedelta(hours=i)).isoformat(), "temperature": float(i)} for i in range(48)]
check(pac.dehors_moyen(prev, H) == 12.0, "moyenne prévue sur 24 h %s" % pac.dehors_moyen(prev, H))
check(pac.dehors_moyen(prev[:4], H) is None and pac.dehors_moyen(None, H) is None, "prévisions trop courtes : pas de moyenne")

print("--- Unités : liaison, plages, pas ---")
check(pac.par_nuage("daikin_onecta", "local_polling") and pac.par_nuage("autre", "cloud_push") and pac.par_nuage(None, None)
      and pac.par_nuage("autre", "calculated") and not pac.par_nuage("daikin", "local_polling") and not pac.par_nuage("mqtt", "local_push"),
      "nuage : Onecta et l'inconnu ; local : ce qui se déclare local")
check(pac.plage({"min_temp": 7, "max_temp": 35}, pur.PLAGE_CHAUD) == (10.0, 30.0) and pac.plage({"min_temp": 16, "max_temp": 30}, pur.PLAGE_FROID) == (18.0, 30.0)
      and pac.plage({}, pur.PLAGE_FROID) == (18.0, 32.0) and pac.plage({"min_temp": 40, "max_temp": 50}, pur.PLAGE_FROID) == (18.0, 32.0), "plages du constructeur, resserrées par l'unité")
check(pac.pas({"target_temp_step": 1}) == 1 and pac.pas({}) == 0.5 and pac.pas({"target_temp_step": 0}) == 0.5, "pas de consigne")
UNITE = {"hvac_modes": ["off", "heat", "cool", "dry"]}
check(pac.est_unite(UNITE) and pac.est_unite({"hvac_modes": ["off", "heat"], "fan_modes": ["auto"]}) and not pac.est_unite({"hvac_modes": ["off", "heat", "auto"]})
      and not pac.est_unite({"hvac_modes": ["off", "cool"]}) and not pac.est_unite({}), "une tête thermostatique n'est pas une unité")

print("--- Ordres : appels réels ---")
froid = {"mode": "cool", "consigne": 26.0}
check([s for s, _d in pac.appels("climate.a", froid, "off", "daikin_onecta")] == ["set_hvac_mode", "set_temperature"], "liaison inconnue ou nuage : mode puis température")
check(pac.appels("climate.a", froid, "off", "daikin") == [("set_temperature", {"entity_id": "climate.a", "temperature": 26.0, "hvac_mode": "cool"})], "Daikin local : un seul appel")
check([s for s, _d in pac.appels("climate.a", froid, "cool", None)] == ["set_temperature"], "même mode : la température seule")
check(pac.appels("climate.a", {"mode": "off", "consigne": None}, "heat", None) == [("set_hvac_mode", {"entity_id": "climate.a", "hvac_mode": "off"})], "arrêt : un appel")
check(pac.appels("climate.a", {"mode": "auto", "consigne": 21}, "off", None) == [] and pac.appels("climate.a", {"mode": "heat_cool", "consigne": 21}, "off", None) == [], "jamais « auto » ni « heat_cool »")

print("--- Veille, chaleur réelle, mesures mises de côté ---")
check(pac.en_veille("heat", ["cool"]) and pac.en_veille("cool", ["heat"]) and not pac.en_veille("heat", ["heat", "off", "fan_only"]) and not pac.en_veille("off", ["cool"]), "la première allumée impose son mode")
check(pac.chauffe_reelle("heat", {}) and pac.chauffe_reelle("heat", {"hvac_action": "defrosting"}) and not pac.chauffe_reelle("heat", {"hvac_action": "idle"})
      and not pac.chauffe_reelle("cool", {"hvac_action": "cooling"}), "dégivrage : l'unité est toujours en chauffage")
FROID_AUTO, CHAUD_AUTO = {"hvac_action": "cooling"}, {"hvac_action": "heating"}
check(all(pac.rafraichit(m, a) for m, a in (("cool", {}), ("dry", {}), ("auto", FROID_AUTO), ("heat_cool", {"hvac_action": "drying"})))
      and not any(pac.rafraichit(m, a) for m, a in (("auto", CHAUD_AUTO), ("auto", {}), ("heat", FROID_AUTO), ("off", {}), ("fan_only", {}))), "l'unité rafraîchit, mode automatique compris")
check(all(pac.mesures_faussees(m, a, {"chauffe": True}, True) for m, a in (("auto", FROID_AUTO), ("heat_cool", FROID_AUTO))) and pac.chauffe_reelle("auto", CHAUD_AUTO)
      and pac.mesures_faussees("auto", CHAUD_AUTO, {"chauffe": False}, True) and not pac.chauffe_reelle("auto", {}), "mode automatique : mêmes règles pour les mesures et la chaleur")
check(pac.mesures_faussees("cool", {}, {"chauffe": True}, True) and pac.mesures_faussees("heat", {}, {"chauffe": False}, True)
      and pac.mesures_faussees("heat", {}, {"chauffe": True}, False) and not pac.mesures_faussees("heat", {}, {"chauffe": True}, True)
      and not pac.mesures_faussees("off", {}, {}, True), "mesures fausses : clim, consigne tenue sans demande, unité réglée à la main")

print("--- Réparations et lignes ---")
u = {"nom": "Unité du séjour", "groupe": "1", "voulu": "heat", "raison": "besoin de chaleur", "ne_suit_pas": True, "disponible": True}
pub = {"unites": {"a": u, "b": dict(u, nom="Unité de la chambre", ne_suit_pas=False)}, "groupes": {"1": {"mode": "heat", "raison": "besoin de chaleur", "conflit": False}}, "reel": True, "ordres_jour": 12}
etats = {"a": {"mode": "off", "consigne": None}, "b": {"mode": "heat", "consigne": 21.5}}
check([p[0] for p in pac.problemes(pub, {}, H, etats)] == ["pac_ne_suit_pas"], "unité qui ne suit pas")
check(pac.problemes(pub, {}, H, dict(etats, b={"mode": "cool", "consigne": 26})) == [], "unité en veille : pas une unité qui ne suit pas")
check([p[0] for p in pac.problemes(dict(pub, unites={"b": pub["unites"]["b"]}), {"b": (H - timedelta(minutes=61)).isoformat()}, H, etats)] == ["pac_injoignable"]
      and pac.problemes(dict(pub, unites={"b": pub["unites"]["b"]}), {"b": (H - timedelta(minutes=30)).isoformat()}, H, etats) == [], "injoignable depuis 1 h")
check(pac.lignes_unites(pub, etats)[1] == "**Unité de la chambre** : chauffage à 21,5 °C. Besoin de chaleur.", "ligne d'une unité")
check(pac.lignes_groupes(pub) == ["**Chauffage** : besoin de chaleur."] and pac.mode_affiche(pub) == "chauffage" and pac.mode_affiche({}) == "arret", "mode et raison")

besoin = {"chaud": 21.0, "mode": "CONFORT", "confort_dans_h": 1.0, "temperature": 20.0}
check(pac.piece_vue("chambre", besoin, True, True) == ("chambre", besoin), "unité complète : la pièce telle quelle")
sans_froid, vue_chaud = pac.piece_vue("chambre", besoin, True, False)
sans_chaud, vue_froid = pac.piece_vue("chambre", besoin, False, True)
check(vue_chaud["chaud"] == 21.0 and vue_chaud["mode"] is None and vue_froid["chaud"] is None and vue_froid["mode"] == "CONFORT" and besoin["chaud"] == 21.0
      and sans_froid != sans_chaud and {pac.cle_piece(c) for c in (sans_froid, sans_chaud, "chambre")} == {"chambre"}, "unité limitée : jamais la demande qu'elle ne sait pas satisfaire")
chaude = dict(pub, unites={"a": dict(u, piece="sejour"), "b": dict(pub["unites"]["b"], piece=sans_froid)})
check(len(pac.lignes_unites(chaude, etats, "sejour")) == 1 and pac.lignes_unites(chaude, etats, "chambre")[0].startswith("**Unité de la chambre**")
      and pac.lignes_unites(chaude, etats, "bureau") == [], "lignes d'une pièce, même pour une unité qui ne refroidit pas")

print("--- Avertissements du moteur : ni chaudière, ni têtes, ni gaz ---")
MOTEUR = os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "moteur")
sources = "".join(open(os.path.join(MOTEUR, n + ".py"), encoding="utf-8").read() for n in ("regulateur", "garde_fou", "piles", "chauffage_fiche"))
for texte in pac.TITRES_SANS_OBJET + (pac.TITRE_SANS_EFFET, pac.TITRE_FENETRE, pac.DEBUT_FENETRE, pac.TITRE_SONDE, pac.FIN_SONDE, pac.TITRE_PILES,
                                      pac.DEBUT_PILES):
    check(texte in sources, "toujours dans le moteur : « %s »" % texte)


def avertir(titre, message, temperature=20.0, chauffe=True, rafraichies=()):
    return pac.avertissement(titre, message, {"sejour": {"chauffe": chauffe, "temperature": temperature, "cible_optimisee": 21.0}}, rafraichies, ["Unité du séjour"])


SANS_EFFET = "1.5 h de chauffe pour 0.05 °C de gain. La chaudière n'est pas commandée par le chauffage : vérifie qu'elle tourne, ainsi que les têtes et les sondes."
check(avertir("Chauffage - chauffe sans effet", SANS_EFFET, 20.6) is None and avertir("Chauffage - chauffe sans effet", SANS_EFFET, 15.0, chauffe=False) is None,
      "pièce tenue à 0,4 °C de sa cible : pas d'alerte, l'unité module")
loin = avertir("Chauffage - chauffe sans effet", SANS_EFFET, 17.0)
check(loin == "1.5 h de chauffe pour 0.05 °C de gain. Vérifiez que les unités soufflent de l'air chaud, qu'aucune fenêtre n'est ouverte, et que l'œil intelligent et Econo sont éteints.", "pièce loin de sa cible : alerte sans chaudière ni têtes")
check(avertir("Têtes : ouvertures répétées", "séjour : vanne ouverte") is None, "vannes : sans objet")
ouverte = "Fenêtre probablement ouverte : séjour (chute de 0.9 °C)."
check(avertir("Chauffage - fenêtre", ouverte, rafraichies=["séjour"]) is None and avertir("Chauffage - fenêtre", ouverte, rafraichies=["chambre"]) == ouverte, "baisse due à la climatisation : pas d'alerte de fenêtre")
muet = avertir("Chauffage - sonde", "Thermomètre du séjour indisponible : pas de chauffe en séjour tant qu'il ne répond pas.")
check(muet.startswith("Thermomètre du séjour indisponible. ") and "règle seule" in muet, "thermomètre muet : l'unité règle seule")
check(avertir("Chauffage - piles", "Tête Unité du séjour : aucun message depuis 24 h, piles vides.") is None
      and avertir("Chauffage - piles", "Thermomètre du séjour : aucun message depuis 24 h, piles vides.") is not None, "une unité n'a pas de pile, un thermomètre si")
check(avertir("Dépassement : séjour", "séjour est à 22.4 °C") == "séjour est à 22.4 °C" and avertir(None, "x") == "x", "les autres avertissements passent tels quels")

print("--- Le texte « limite atteinte » du cœur est bien celui des réparations ---")
cfg = {"splits": {"a": {"piece": "s", "nom": "Unité", "groupe": "1", "nuage": True, "chaud": (10, 30), "froid": (18, 32), "pas": 0.5}}, "clim": {}}
ent = {"maintenant": H, "reel": True, "dehors": 5.0, "dehors_moyen": 5.0, "pieces": {"s": demande("CHAUFFE")}, "splits": {"a": pac.etat_unite("off", {"current_temperature": 20})}}
commandes, sortie = pur.cycle(cfg, ent, {"jour": H.date().isoformat(), "ordres_jour": 60})
check(commandes == [] and [p[0] for p in pac.problemes(sortie, {}, H, ent["splits"])] == ["pac_limite_ordres"], "60 échanges : plus d'ordre, une réparation")
commandes, _s = pur.cycle(cfg, ent, {})
check(commandes == [("a", {"mode": "heat", "consigne": 21.0})], "la demande du moteur devient un ordre")

print("--- Climatisation : réglages et volets ---")
clim = dict(PAC, pac={"clim": {"active": True, "confort": 25.5}})
check(pac.clim(clim) == {"active": True, "confort": 25.5, "eco": 28.0, "auto": True} and pac.clim(PAC)["active"] is False, "26 et 28 °C par défaut, éteinte par défaut")
check(pac.limite_volets(clim) == 24.5 and pac.limite_volets(clim, confort_chaud=24.0) == 26.0, "volets : 1 °C sous la climatisation réellement appliquée")
check(pac.limite_volets(PAC) is None and pac.limite_volets(dict(clim, type_chauffage="electrique")) is None and pac.limite_volets(None) is None,
      "volets : rien à changer sans climatisation")

print("--- Groupes extérieurs ---")
opts = dict(PAC, pac={"groupes": {"2": ["climate.b"], "3": []}})
check(pac.groupe_de(opts, "climate.b") == "2" and pac.groupe_de(opts, "climate.a") == "1" and pac.groupes_saisis(opts) == {"2": ["climate.b"]}, "un seul groupe par défaut")
check(pac.erreurs_groupes({"groupe_2": ["x"], "groupe_3": ["x"]}) == {"groupe_3": "unite_deux_groupes"} and pac.erreurs_groupes({"groupe_2": ["x"]}) == {}, "une unité, un groupe")

print("--- Fiche du moteur ---")
piece = pac.piece_pac({"nom": "séjour"}, ["climate.a", "climate.a", "climate.b", None], "sejour")
check(piece["unites_pac"] == ["climate.a", "climate.b"] and [t["nom"] for t in piece["tetes"]] == ["Unité du séjour", "Unité 2 du séjour"], "une tête virtuelle par unité")
sous = [{"subentry_type": "piece", "title": "Séjour", "unique_id": "sejour", "data": dict(piece, cle="sejour", sonde="sensor.test_sejour")},
        {"subentry_type": "zone", "title": "Jour", "unique_id": "JOUR", "data": {"nom": "Jour", "code": "JOUR", "pieces": ["sejour"]}}]
options = dict(PAC, chaudiere={"commande": "aucune"}, tetes=dict(fp.TETES_PAC), calendrier={"entite": "calendar.test"}, meteo={"previsions": "weather.test"})
brut = cm.entree_vers_fiche({}, options, sous)
fiche, erreurs = cf.charger(brut)
check(erreurs == [] and "unites_pac" not in brut["pieces"]["sejour"] and fiche["tetes"]["role"] == "consigne" and fiche["tetes"]["confirmation"] == "hvac_action"
      and fiche["chaudiere"]["commande"] == "aucune", "fiche valide, rôle consigne, aucune chaudière %s" % erreurs[:1])
check(rad.type_chauffage(PAC) == "pac" and rad.sans_eau(PAC) and not rad.est_electrique(PAC) and not rad.sans_eau({"emetteur": "plancher"}), "type de chauffage")
usages = dict(controles.references_entites(dict(options, pac={"groupes": {"2": ["climate.a", "climate.partie"]}}), sous))
check(usages["climate.a"] == "une unité de la pompe à chaleur de la pièce « séjour »" and "climate.partie" not in usages,
      "entité disparue : nommée comme une unité de sa pièce ; un groupe extérieur ne cite pas une unité retirée")

print("--- Écrans ---")
noms = [c["nom"] for c in fp.f_piece(unites=["climate.a"], valeurs={"unites": ["climate.b"]}, autres_pieces=[("x", "x")])]
check("unites" in noms and not set(noms) & {"tetes", "appareils_tetes", "relais", "chaudiere_seule_limitee"}, "écran d'une pièce : des unités, ni têtes ni relais")
champ = [c for c in fp.f_piece(unites=["climate.a"], valeurs={"unites": ["climate.b"]}) if c["nom"] == "unites"][0]
check(champ["inclure"] == ["climate.a", "climate.b"], "une unité déjà choisie reste proposée")
CHAUD_SEUL = {"hvac_modes": ["off", "heat"]}
registres = {"etats": [{"entity_id": "climate.a", "attributes": UNITE}, {"entity_id": "climate.simple", "attributes": CHAUD_SEUL}, {"entity_id": "climate.tete", "attributes": CHAUD_SEUL},
                       {"entity_id": "climate.muette", "attributes": {}}, {"entity_id": "climate.froid", "attributes": {"hvac_modes": ["off", "cool"]}},
                       {"entity_id": "sensor.tete_pile", "attributes": {"device_class": "battery"}}],
             "entites": [{"entity_id": "climate.a", "device_id": "d"}, {"entity_id": "climate.simple", "device_id": "d"}, {"entity_id": "climate.tete", "device_id": "t"},
                         {"entity_id": "sensor.tete_pile", "device_id": "t"}], "appareils": [{"id": "d", "area_id": "zone"}]}
check(pac.unites_detectees(registres) == [("climate.a", "zone")], "proposition automatique : seulement les unités reconnues")
check(pac.unites_possibles(registres) == ["climate.a", "climate.muette", "climate.simple"], "choix à la main : tout ce qui sait chauffer, sauf les têtes à pile")
check(pac.unites_proposees(registres, "zone", {}, "s") == ["climate.a"] and pac.unites_proposees(registres, "zone", {"c": {"unites_pac": ["climate.a"]}}, "s") == []
      and pac.unites_proposees(registres, None, {}, "s") == [], "déjà cochées : celles de la même pièce, sauf si une autre pièce les a prises")
check(fp.erreurs_unites(["climate.simple"], {}, "s", registres) == {}, "une unité qui n'annonce que l'arrêt et le chauffage est acceptée")
check(fp.erreurs_unites([], {}, "s", registres) == {"unites": "unites_manquantes"} and fp.erreurs_unites(["climate.froid"], {}, "s", registres) == {"unites": "unite_sans_chauffage"}
      and fp.erreurs_unites(["climate.a"], {"c": {"unites_pac": ["climate.a"]}}, "s", registres) == {"unites": "unite_deja_utilisee"}
      and fp.erreurs_unites(["climate.a", "climate.muette"], {}, "s", registres) == {}, "erreurs de l'écran d'une pièce")
fr = json.load(open(os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "translations", "fr.json"), encoding="utf-8"))
for section, etapes in (("config", ("piece_pac", "pac_groupes", "pac_regroupement")),
                        ("options", ("pac_groupes", "pac_regroupement", "essai_pac", "essai_pac_en_cours", "essai_pac_rapport", "mise_en_service_pac"))):
    check(all(e in fr[section]["step"] for e in etapes), "textes des écrans : " + section)
check(all(p in fr["issues"] for p in pac.IDS_REPARATIONS + ("chauffage_arrete_pac", "commande_concurrente_pac", "tete_echouee_pac")), "textes des réparations")

print("--- Fonctions, mise en service, panneau ---")
check(fonctions.pertinentes("pac")[0] == "clim" and "gaz" not in fonctions.pertinentes("pac") and all("clim" not in fonctions.pertinentes(t) for t in ("plancher", "radiateurs", "electrique", None)),
      "climatisation : pour une pompe à chaleur seulement ; pas de gaz")
apres = fonctions.options_apres("clim", True, clim | {"pac": {"clim": {"confort": 25.0}, "groupes": {"2": ["x"]}}}, {})
check(apres["pac"] == {"clim": {"confort": 25.0, "active": True}, "groupes": {"2": ["x"]}} and fonctions.est_active("clim", apres), "activer la climatisation garde ses températures et les groupes")
check(not fonctions.est_active("clim", dict(apres, type_chauffage="electrique")) and fonctions.refus("clim", {}, PAC, {})[0] == "clim_sans_unite" and fonctions.refus("clim", {"unites_froid": 1}, PAC, {}) is None,
      "refus sans unité qui refroidit")
check("1 unité qui sait refroidir" in fonctions.etat_prerequis("clim", {"unites_froid": 1})[0] and "3 unités qui savent refroidir" in fonctions.etat_prerequis("clim", {"unites_froid": 3})[0],
      "unités trouvées : accords")
piles = fonctions.description("piles", PAC, {})
check("tête" not in json.dumps(piles, ensure_ascii=False).lower() and "têtes" in json.dumps(fonctions.description("piles", {"type_chauffage": "radiateurs"}, {}), ensure_ascii=False),
      "suivi des piles : les thermomètres seulement, inchangé pour les autres types")
check(mes.cases_requises(PAC) == ["programmations_eteintes"] and "programmations_eteintes" not in mes.cases_requises({"type_chauffage": "electrique"}), "mise en service : les programmations éteintes")
reste = " ".join(mes.etat(dict(PAC, mode="actif"), H, [{"entite": "climate.x", "nom": "radiateur séjour", "piece": "séjour"}])["reste_a_faire"])
check("Essai des unités" in reste and "programmations" in reste and "tête" not in reste.lower() and "relais" not in reste, "reste à faire : %s" % reste[:90])
check(rc.utiles({"cycle_min": 5, "fenetre_delta": 0.2}, "pac") == {"fenetre_delta": 0.2} and "cycle_min" in rc.utiles({"cycle_min": 5}, "electrique"), "durée de cycle : sans effet, pas signalée")


def panneau(options):
    return tableau.configuration_tableau({"options": options}, [{"cle": "sejour", "nom": "Séjour"}], ["JOUR"])


vues = {v["title"]: v for v in panneau(dict(clim, options={}))["views"]}
check("Pompe à chaleur" in vues and "Gaz" not in vues and "Pompe à chaleur" not in {v["title"] for v in panneau({"type_chauffage": "electrique"})["views"]}, "onglet pour ce type seulement")
texte = json.dumps(vues["Pompe à chaleur"], ensure_ascii=False)
check("number.chauffage_predictif_clim_confort" in texte and "journal" in texte and "ordres_jour" in texte, "onglet : clim, ordres, journal")
sans = json.dumps({v["title"]: v for v in panneau(PAC)["views"]}["Pompe à chaleur"], ensure_ascii=False)
pieces = json.dumps(vues["Pièces"], ensure_ascii=False)
check("Consigne de chauffage" in pieces and "'pieces'" in pieces and "Consigne appliquée" not in pieces and "au frais l'été" in json.dumps(vues["Programme"], ensure_ascii=False),
      "Pièces et Programme : la clim est dite, la consigne est celle du chauffage")
autre = {v["title"]: v for v in panneau({"type_chauffage": "electrique"})["views"]}
check("Consigne appliquée" in json.dumps(autre["Pièces"], ensure_ascii=False) and "avoir chaud" in json.dumps(autre["Programme"], ensure_ascii=False), "Pièces et Programme : inchangés pour l'électrique")
check("clim_confort" not in sans and "onglet Fonctions" in sans, "climatisation éteinte : l'onglet dit où l'activer")
libelles = [ligne["name"] for v in vues.values() for c in v["cards"] for c2 in [c] + c.get("cards", []) for ligne in c2.get("entities", []) if isinstance(ligne, dict) and "name" in ligne]
check(max(len(x) for x in libelles) <= 26, "libellés de 26 caractères au plus")
INTERDITS = re.compile(r"\btêtes?\b|chaudière|vanne|plancher|\bgaz\b|radiateur", re.I)
aide = json.dumps(vues["Aide"], ensure_ascii=False) + json.dumps(vues["Maison"], ensure_ascii=False)
aide = aide.replace(json.dumps(ti.PRESENTATION, ensure_ascii=False)[1:-1], "").replace(schemas.image("presentation"), "")
check(not INTERDITS.search(aide), "Aide et Maison : aucun mot des autres types %s" % [aide[max(0, m.start() - 40):m.end() + 20] for m in INTERDITS.finditer(aide)][:3])
for t in (ti.prerequis("pac"), ti.securite(False, "pac"), ti.donnees("pac")):
    check(not re.search(r"\btêtes?\b|chaudière|vanne|plancher|radiateur|—|–|http", t, re.I), "page d'information : %s" % t[:40].replace("\n", " "))
check("pas encore sur un vrai appareil" in ti.securite(False, "pac") and "local prioritaire" in ti.securite(False, "pac") and "200 échanges" in ti.prerequis("pac"), "sécurité et liaison dites clairement")
for nom in ("principe", "securite", "essai_tetes", "mise_en_service", "decouverte", "piles"):
    check(schemas.pour_type(nom, "pac") != nom and schemas.pour_type(nom, "pac") in schemas.SCHEMAS, "image propre : " + nom)

print("--- Essai d'une unité (monde simulé) ---")


class Monde:
    def __init__(self, etats, suit=True, refus=()):
        self.t, self.etats, self.suit, self.refus, self.appels = 0, etats, suit, refus, []

    def etat(self, e):
        return self.etats.get(e)

    async def appeler(self, _domaine, service, donnees):
        self.appels.append((service, dict(donnees)))
        if len(self.appels) in self.refus:
            raise RuntimeError("refusé")
        if self.suit:
            mode, attributs = self.etats[donnees["entity_id"]]
            self.etats[donnees["entity_id"]] = (donnees.get("hvac_mode", mode), dict(attributs, **({"temperature": donnees["temperature"]} if "temperature" in donnees else {})))

    async def dormir(self, s):
        self.t += s
        await asyncio.sleep(0)

    def maintenant(self):
        return self.t

    def horodatage(self):
        return H.isoformat()


A = dict(UNITE, temperature=19.0, min_temp=10, max_temp=30)
TETE = {"entite": "climate.v", "nom": "Unité du séjour", "piece": "séjour", "role": "consigne", "sonde_piece": "sensor.t", "unite": "climate.a", "voisines": ["climate.b"], "nuage": False, "plateforme": None}


def essayer(monde, actif=True, abandon=None):
    e = essai.EssaiPac(monde, [TETE], actif)

    async def jouer():
        tache = asyncio.ensure_future(e.lancer())
        while not tache.done():
            if abandon is not None and monde.t >= abandon:
                e.abandonner()
            await asyncio.sleep(0)
        return tache.result()
    return asyncio.run(jouer())


m = Monde({"climate.a": ("off", dict(A)), "climate.b": ("off", dict(A)), "sensor.t": ("20.2", {})})
r = essayer(m)["climate.v"]
check(r["etat"] == "reussi" and m.appels[0][1]["hvac_mode"] == "heat" and m.appels[1][1]["temperature"] == 22.0 and m.t >= 180, "réussi : %s" % r["raison"])
check(m.etats["climate.a"][0] == "off" and m.etats["climate.a"][1]["temperature"] == 19.0 and m.appels[-1][1].get("hvac_mode") == "off", "état d'avant rendu, l'arrêt en dernier")
check(r["raison"].endswith("Elle a retrouvé son état d'avant.") and "vérifier" not in r["raison"], "tout est rendu : le rapport le dit")


def rapport(mode, temperature, **k):
    monde = Monde({"climate.a": (mode, dict(A, temperature=temperature)), "climate.b": ("off", dict(A)), "sensor.t": ("20.2", {})}, **k)
    return essayer(monde)["climate.v"], monde


r, m = rapport("heat", 22.0)
check(r["etat"] == "reussi" and m.appels[0][1]["temperature"] == 24.0 and m.etats["climate.a"][1]["temperature"] == 22.0, "chauffe déjà à la température d'essai : une autre, pour que l'essai prouve quelque chose")
r, m = rapport("heat", 25.0)
check(m.appels[0][1]["temperature"] == 22.0 and m.appels[-1][1]["temperature"] == 25.0, "chauffe à une autre température : l'essai ordinaire")
RESTE = "la température réglée pour l'essai est restée"
for libelle, mode, temperature, k, attendu in (
        ("déjà en chauffage, température d'avant inconnue", "heat", None, {}, RESTE),
        ("en ventilation, température inconnue", "fan_only", None, {}, RESTE),
        ("en ventilation, température affichée", "fan_only", 24.0, {}, RESTE),
        ("température d'avant refusée", "heat", 19.0, {"refus": (2,)}, RESTE),
        ("arrêt refusé", "off", 19.0, {"refus": (4,)}, "l'unité est restée en chauffage")):
    r, m = rapport(mode, temperature, **k)
    check(r["etat"] == "reussi" and "à vérifier : " + attendu in r["raison"] and "état d'avant" not in r["raison"], "%s : à vérifier" % libelle)
r, m = rapport("off", None)
check("vérifier" not in r["raison"] and m.etats["climate.a"][0] == "off", "éteinte sans température connue : l'arrêt suffit")
r, m = rapport("fan_only", 24.0)
check(m.etats["climate.a"][0] == "fan_only", "en ventilation : le mode, lui, est rendu")
m = Monde({"climate.a": ("off", dict(A)), "climate.b": ("cool", dict(A)), "sensor.t": ("20", {})})
check(essayer(m)["climate.v"]["etat"] == "echoue" and m.appels == [], "une voisine en climatisation : aucun ordre")
m = Monde({"climate.a": ("off", dict(A)), "climate.b": ("off", dict(A)), "sensor.t": ("20", {})}, suit=False)
r = essayer(m)["climate.v"]
check(r["etat"] == "echoue" and "n'a pas montré" in r["raison"] and m.appels[-1][1].get("hvac_mode") == "off", "unité muette : échec, et l'arrêt est renvoyé")
m = Monde({"climate.a": ("heat", dict(A)), "climate.b": ("off", dict(A)), "sensor.t": ("20", {})})
check(essayer(m, abandon=30) == {} and m.etats["climate.a"][1]["temperature"] == 19.0 and m.t < 60, "écran quitté : l'unité retrouve sa température")
m = Monde({"climate.a": ("off", dict(A)), "climate.b": ("off", dict(A)), "sensor.t": ("unavailable", {})})
check(essayer(m)["climate.v"]["etat"] == "echoue" and m.appels == [], "thermomètre muet : aucun ordre")
try:
    essayer(Monde({}), actif=False)
    check(False, "observation : refus")
except essai.RefusObservation:
    check(True, "observation : refus")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
