"""Banc de la protection solaire en période « Automatique » : copie exacte du cœur, modèle tiré du moteur, températures de repli,
Météo-France sans nébulosité, mi-saison, froid, réouverture, voisinage avec « Protection thermique ». Monde simulé, sans HA."""
import datetime as dt
import hashlib
import importlib
import os
import sys
import time
import zoneinfo

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable  # noqa: E402

moteur_importable.moteur()
PAQUET = "custom_components.chauffage_predictif."
ps = importlib.import_module(PAQUET + "protection_solaire")
vp = importlib.import_module(PAQUET + "volets_pur")
coeur = ps.coeur
PARIS = zoneinfo.ZoneInfo("Europe/Paris")
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


def t(mois, jour, h, m=0):
    return dt.datetime(2043, mois, jour, h, m, tzinfo=PARIS)


print("--- Cœur : copie exacte de « Protection thermique » ---")
EMPREINTE = "eb5d2210f2f6fef9"             # 16 premiers caractères
COPIE = os.path.join(moteur_importable.DOSSIER_INTEGRATION, "protection_coeur.py")
ORIGINAL = os.path.join(ICI, "..", "..", "protection_thermique", "custom_components", "protection_thermique", "coeur.py")
contenu = open(COPIE, "rb").read()
if os.path.exists(ORIGINAL):
    check(contenu == open(ORIGINAL, "rb").read(), "protection_coeur.py identique à coeur.py")
check(hashlib.sha256(contenu).hexdigest()[:16] == EMPREINTE, "empreinte de protection_coeur.py")

EST, OUEST, NUIT = "cover.est", "cover.ouest", "cover.nuit"
VOLETS = {EST: ("vie", "Baie est", 4.0, 100.0, False), OUEST: ("vie", "Baie ouest", 4.0, 280.0, False),
          NUIT: ("nuit", "Fenêtre de la chambre", 1.5, 100.0, True)}


def configuration(**extra):
    cfg = {"latitude": 47.0, "longitude": -1.5, "heure_vie": "07:30", "heure_chambres": "09:00", "soir_avant_min": 30,
           "plafond_chaud": 25.0, "confort": 20.0, "periode": "auto", "presence_choisie": False,
           "volets": {e: {"piece": p, "nom_piece": {"vie": "Séjour", "nuit": "Chambre"}[p], "libelle": lib,
                          "vitrages": [[s, o, 0.15]], "chambre": ch, "pilote": True, "ouvert_absence": e == EST}
                      for e, (p, lib, s, o, ch) in VOLETS.items()}}
    cfg.update(extra)
    return cfg


def previsions(maintenant, mini, maxi, condition="sunny", nuages=None, heures=72):
    """Prévisions horaires : minimum à 5 h, maximum à 17 h ; nébulosité absente par défaut, comme chez Météo-France."""
    debut = maintenant.replace(minute=0, second=0, microsecond=0)
    liste = []
    for x in range(heures):
        moment = debut + dt.timedelta(hours=x)
        ecart = min(abs(moment.hour - 17), 24 - abs(moment.hour - 17)) / 12.0
        point = {"datetime": moment.isoformat(), "temperature": maxi - (maxi - mini) * ecart, "condition": condition}
        if nuages is not None:
            point["cloud_coverage"] = nuages
        liste.append(point)
    return liste


class Monde:
    def __init__(self, etat="open"):
        self.memoire = {}
        self.etats = {e: (etat, 100 if etat == "open" else 0) for e in VOLETS}
        self.ordres = []

    def poser(self, entite, etat):
        self.etats[entite] = (etat, 100 if etat == "open" else 0)

    def passe(self, maintenant, dedans, mini, maxi, cfg=None, liste=None, reel=True, pieces=None, **extra):
        cfg = cfg or configuration()
        liste = previsions(maintenant, mini, maxi) if liste is None else liste
        if pieces is None:
            pieces = {p: {"temperature": dedans, "k": 0.02, "g_solaire": g, "apports_internes": 0.03}
                      for p, g in (("vie", 0.165), ("nuit", 0.33))}
        ent = {"maintenant": maintenant, "reel": reel, "etats": dict(self.etats), "exterieur": None, "nuages": None,
               "previsions": vp.previsions_horaires(liste, maintenant), "serie_nuages": [], "presence": False, "absence": [],
               "pieces": pieces, "points_meteo": ps.points_meteo(liste, maintenant)}
        ent.update(extra)
        ent["protection"] = ps.calculer(cfg, ent, self.memoire) if cfg["periode"] == "auto" else None
        commandes, pub = vp.cycle(cfg, ent, self.memoire)
        for entite, service in commandes:
            self.ordres.append((maintenant, entite, service))
            self.poser(entite, "closed" if service == "close_cover" else "open")
        return commandes, pub

    def journal(self):
        return [j["t"] for j in self.memoire.get("journal", [])]


FERMER, OUVRIR = "close_cover", "open_cover"

print("--- Modèle d'une pièce ---")
GRANDE = [(4.0, 100.0), (4.0, 280.0)]
MIDI = t(5, 12, 0)
SOLEILS = {n: ps.soleil_du_jour(MIDI, 47.0, -1.5, [(15.0, n)] * coeur.ETAPES) for n in (0, 50, 90)}
m = ps.modele_piece({"k": 0.018, "g_solaire": 0.3, "apports_internes": 0.02}, GRANDE, SOLEILS[0])
check(m["k"] == 0.018 and m["b"] == 0.02, "k et apports du moteur")
for nuages, soleils in SOLEILS.items():
    # Chaleur d'une journée selon le moteur (°C) : g_solaire x soleil sur la vitre ; selon le cœur : g x soleil entré. Elles doivent être égales.
    moteur = 0.3 * sum(vp.exposition_a([[s, o]], h, a, n) for s, o in GRANDE for h, a, n in soleils)
    m = ps.modele_piece({"g_solaire": 0.3}, GRANDE, soleils)
    neuf = m["g"] * sum(0.6 * s * coeur.soleil_sur_vitre({"orientation": o}, h, a, n)[0] for s, o in GRANDE for h, a, n in soleils)
    check(abs(neuf / moteur - 1) < 0.01 and m["g"] < 0.5, "nuages %d %% : même chaleur que le moteur (%.2f °C, g %.2f au lieu de 0,50)" % (nuages, neuf, m["g"]))
check(ps.rapport_soleils([(1.0, 0.0)], SOLEILS[90]) <= 3.0 and ps.rapport_soleils([], SOLEILS[0]) == 1.0 and ps.rapport_soleils(GRANDE, []) == 1.0,
      "rapport des soleils borné, sans vitre ou sans soleil : 1")
check(vp.exposition([[2.0, 180.0, 0.1]], t(5, 12, 13), 30, 47.0, -1.5)
      == vp.exposition_a([[2.0, 180.0, 0.1]], *vp.position_soleil(t(5, 12, 13), 47.0, -1.5), 30), "formule du moteur inchangée")
m = ps.modele_piece({"k": 0.018}, GRANDE, SOLEILS[0])
check(m["k"] == 0.018 and m["g"] == coeur.modele_depart(80.0)["g"] and m["b"] == coeur.APPORTS_DEPART, "g inconnu : surface déduite des vitres")
check(ps.surface_deduite(0.6) == 10.0 and ps.surface_deduite(3.0) == 30.0, "surface déduite : dix fois le vitrage, 10 m² au moins")
m = ps.modele_piece({"k": 5, "g_solaire": 50, "apports_internes": -3}, GRANDE, SOLEILS[0])
check(m == {"k": 0.12, "g": 6.0, "b": -0.02}, "valeurs aberrantes bornées")
cfg2 = configuration()
cfg2["volets"][EST]["vitrages"] = [[2.0, 100.0, 0.15], [1.0, 100.0, 0.15], [1.0, 190.0, 0.15]]
cfg2["vitrages_sans_volet"] = {"vie": [(1.2, 180.0)]}
f, par = ps.fenetres_piece("vie", cfg2, {"etats": {}, "reel": True}, {}, set(), [])
check([x["surface"] for x in f] == [3.0, 1.0, 4.0, 1.2] and len(par[EST]) == 2 and not f[-1]["pilotable"],
      "vitres regroupées par orientation, fenêtre sans volet comptée mais jamais pilotée")

check(sum(s for s, _o in ps.vitrages_piece("vie", cfg2)) == 9.2 and len(ps.vitrages_piece("vie", cfg2)) == 5, "surface vitrée : toutes les fenêtres de la pièce")
soir_ete = t(7, 14, 23)
points = coeur.serie_meteo(ps.points_meteo([{"datetime": (soir_ete + dt.timedelta(hours=h)).isoformat(),
                                            "temperature": 20 + 8 * (8 <= (23 + h) % 24 <= 20), "condition": "sunny"} for h in range(60)], soir_ete), soir_ete)
for etats, pilotes in (({}, [EST, OUEST]), ({EST: ("closed", 0), OUEST: ("closed", 0)}, [EST]), ({OUEST: ("closed", 0)}, [])):
    cfg3 = configuration()
    for e in (EST, OUEST):
        cfg3["volets"][e]["pilote"] = e in pilotes
    f, _par = ps.fenetres_piece("vie", cfg3, {"etats": etats, "reel": True}, {}, set(), [])
    modele = ps.modele_piece({}, GRANDE, SOLEILS[0])
    plan = coeur.planifier({"temperature": 24.0, "limite": 25.0, "modele": modele}, f, soir_ete, 47.0, -1.5, points)
    check(abs(max(ps.serie_sans_protection(plan, f, 24.0, modele, points)) - plan["sans"]) < 1e-9, "même maximum que le cœur (%.1f °C)" % plan["sans"])
f, _par = ps.fenetres_piece("vie", configuration(), {"etats": {}, "reel": True}, {}, set(), ["Jour"])
check([(x["surface"], x["pilotable"]) for x in f] == [(4.0, True), (0.6, False)], "absence : le volet maintenu fermé ne laisse passer que sa part")
f, _par = ps.fenetres_piece("vie", configuration(), {"etats": {EST: ("open", 100)}, "reel": False}, {"volets": {EST: {"etat_simule": "closed"}}}, set(), [])
check(f[0]["ferme"] and not f[1]["ferme"], "sans pilotage réel : l'état simulé compte")

print("--- Mi-saison : la pièce qui surchauffe est protégée, l'autre garde son soleil ---")
mai = t(5, 12, 9)
mo = Monde()
chaud = {"vie": {"temperature": 24.6, "k": 0.02, "g_solaire": 0.165, "apports_internes": 0.03},
         "nuit": {"temperature": 19.0, "k": 0.02, "g_solaire": 0.165, "apports_internes": 0.03}}
cmd, pub = mo.passe(mai, 0, 11, 20, pieces=chaud)
check(cmd == [(EST, FERMER)], "seule la baie au soleil de la pièce chaude se ferme : %s" % cmd)
check(pub["periode"] == "chaude" and "Séjour atteindrait" in pub["periode_raison"] and "limite de 25 °C" in pub["periode_raison"],
      pub["periode_raison"])
check("°C prévus" in mo.journal()[0] and "au-dessus de la limite de 25 °C" in mo.journal()[0], mo.journal()[0])
check(pub["volets"][NUIT]["raison_gains"].endswith("sous la limite de 25 °C") and pub["volets"][NUIT]["gains_souhaites"], "chambre : le soleil entre")

print("--- Le réglage « Température d'activation » agit ---")
juin = t(6, 20, 9)
for plafond, attendu in ((23.0, True), (29.0, False)):
    cmd, pub = Monde().passe(juin, 23.0, 17, 26, cfg=configuration(plafond_chaud=plafond))
    check(((EST, FERMER) in cmd) == attendu and (pub["periode"] == "chaude") == attendu, "limite %s : %s" % (plafond, pub["periode_raison"]))
_c, pub = Monde().passe(juin, 24.0, 19, 28, cfg=configuration(plafond_chaud=18.0, confort=21.0))
check(pub["plafond_confort"] == 23.0, "la limite reste au moins 2 °C au-dessus de Confort")

print("--- Temps froid : jamais de fermeture pour le soleil ---")
cmd, pub = Monde().passe(t(1, 12, 11), 27.0, 2, 8)
check(cmd == [] and pub["periode"] == "froide" and "temps froid" in pub["periode_raison"], pub["periode_raison"])

print("--- Besoin de chaleur : le soleil remplace le chauffage jusqu'à 25 °C ---")
serre = {p: {"temperature": 20.3, "k": 0.018, "g_solaire": 0.30, "apports_internes": 0.015} for p in ("vie", "nuit")}
bas = configuration(plafond_chaud=20.0)                                # réglage d'origine : 22 °C avec Confort à 20 °C
for mois, mini, maxi in ((3, 7, 19), (4, 8, 19), (10, 9, 19)):
    cmd, pub = Monde().passe(t(mois, 12, 9), 0, mini, maxi, cfg=bas, pieces=serre)
    p = ps.calculer(bas, {"maintenant": t(mois, 12, 9), "reel": True, "etats": {}, "pieces": serre,
                          "points_meteo": ps.points_meteo(previsions(t(mois, 12, 9), mini, maxi), t(mois, 12, 9))}, {})["pieces"]["vie"]
    check(cmd == [] and p["limite"] == 25.0 and p["sans"] > 22 and "besoin de chaleur" in pub["periode_raison"], "mois %d, réglage d'origine : le soleil entre (%.1f °C prévus, limite %s)" % (mois, p["sans"], p["limite"]))
tiede = {p: {"temperature": 24.4, "k": 0.018, "g_solaire": 0.25, "apports_internes": 0.015} for p in ("vie", "nuit")}
cmd, pub = Monde().passe(t(4, 12, 9), 0, 9, 21, cfg=bas, pieces=tiede)
check((EST, FERMER) in cmd and "25 °C" in pub["periode_raison"], "avril : au-delà de 25 °C, on protège quand même")
ete = {p: {"temperature": 23.5, "k": 0.018, "g_solaire": 0.12, "apports_internes": 0.015} for p in ("vie", "nuit")}
cmd, pub = Monde().passe(t(7, 14, 9), 0, 18, 28, cfg=bas, pieces=ete)
check((EST, FERMER) in cmd and "22 °C" in pub["periode_raison"], "été sans besoin de chauffage : la limite réglée s'applique : %s" % pub["periode_raison"])
cmd, pub = Monde().passe(t(4, 12, 9), 0, 8, 19, cfg=configuration(plafond_chaud=20.0, confort=None), pieces=serre)
check(cmd != [] or pub["periode"] == "froide", "consigne Confort inconnue : la limite réglée, sans erreur")

print("--- Climatisation active : les volets se ferment avant elle ---")


def limite_de(jour, cfg, pieces, mini, maxi, **ent):
    p = ps.calculer(cfg, dict({"maintenant": jour, "reel": True, "etats": {}, "pieces": pieces, "points_meteo": ps.points_meteo(previsions(jour, mini, maxi), jour)}, **ent), {})
    return p["pieces"]["vie"]["limite"], p["pieces"]["vie"]["precision"], p["volets"][EST]["raison"]


avec_clim = configuration(plafond_chaud=23.0, limite_clim=23.0)        # réglage 28 °C, climatisation à 24 °C (voir `volets_ha.py`)
limite, precision, raison = limite_de(t(7, 14, 9), avec_clim, ete, 18, 28)
check((limite, precision) == (23.0, "1 °C sous la climatisation") and "limite de 23 °C (1 °C sous la climatisation)" in raison, raison)
check(limite_de(t(7, 14, 9), configuration(plafond_chaud=22.0, limite_clim=25.0), ete, 18, 28)[:2] == (22.0, None), "réglage plus bas que la climatisation : il est gardé")
check(limite_de(t(3, 12, 9), avec_clim, serre, 7, 19)[0] == 23.0, "pièce qui a besoin de chaleur : le soleil n'y fait pas démarrer la climatisation")
check(limite_de(t(3, 12, 9), configuration(plafond_chaud=22.0, limite_clim=24.0), serre, 7, 19)[:2] == (24.0, "relevée tant que la pièce a besoin de chaleur"),
      "il entre jusqu'à 1 °C sous la climatisation")

print("--- Forte chaleur annoncée : protection au maximum ---")
jours = [{"datetime": (t(6, 10, 12) + dt.timedelta(days=j)).isoformat(), "temperature": x, "templow": n} for j, (x, n) in enumerate([(23, 14), (31, 18), (33, 20), (34, 21)])]
frais = {p: {"temperature": 22.0, "k": 0.02, "g_solaire": 0.165, "apports_internes": 0.015} for p in ("vie", "nuit")}
liste = previsions(t(6, 10, 9), 13, 23)
sans_annonce = Monde().passe(t(6, 10, 9), 0, 0, 0, pieces=frais, liste=liste)[0]
avec_annonce = Monde().passe(t(6, 10, 9), 0, 0, 0, pieces=frais, liste=liste, previsions_jour=jours)[0]
check(len(avec_annonce) > len(sans_annonce), "annonce de forte chaleur : plus de volets fermés dès maintenant (%d puis %d)" % (len(sans_annonce), len(avec_annonce)))
r1, r2 = [ps.calculer(configuration(), {"maintenant": t(6, 10, 9), "reel": True, "etats": {}, "pieces": frais, "previsions_jour": j,
                                        "points_meteo": ps.points_meteo(liste, t(6, 10, 9))}, {})["pieces"]["vie"]["limite"] for j in ([], jours)]
check(r2 == r1 - 1, "limite abaissée d'un degré : %s puis %s °C" % (r1, r2))

print("--- Rien d'appris : les valeurs de départ ne ferment pas à tort ---")
ignorees = {p: {"temperature": 20.0} for p in ("vie", "nuit")}
cmd, pub = Monde().passe(t(4, 12, 9), 0, 8, 18, pieces=ignorees)
check(cmd == [] and pub["periode"] == "froide", "avril doux et ensoleillé, 20 °C dedans : %s" % pub["periode_raison"])
cmd, pub = Monde().passe(t(7, 14, 9), 0, 21, 35, pieces=ignorees)
check((EST, FERMER) in cmd and (NUIT, FERMER) in cmd, "canicule : protégé dès le premier jour")

print("--- Canicule : tout ce qui reçoit du soleil se ferme avant lui, puis se rouvre ---")
mo = Monde()
jour = {}
for pas in range(0, 15 * 12):
    maintenant = t(7, 14, 6, 30) + dt.timedelta(minutes=5 * pas)
    cmd, pub = mo.passe(maintenant, 24.5, 21, 35)
    for c in cmd if maintenant < t(7, 14, 21, 24) else []:             # ensuite, la fermeture du soir
        jour.setdefault(c, []).append(maintenant.strftime("%H:%M"))
print("   ", jour)
check(all(len(jour.get((e, s), [])) == 1 for e in VOLETS for s in (FERMER, OUVRIR)), "un seul aller-retour par volet")
check(jour[(EST, FERMER)][0] < "08:00" and "13:00" < jour[(EST, OUVRIR)][0] < "15:30" and "13:00" < jour[(OUEST, FERMER)][0] < "15:00", "aux bonnes heures")

faible = {p: {"temperature": 26.0, "k": 0.02, "g_solaire": g, "apports_internes": 0.03} for p, g in (("vie", 0.165), ("nuit", 0.08))}
cmd, pub = Monde().passe(t(7, 14, 9), 0, 21, 35, pieces=faible)
check(cmd == [(EST, FERMER)] and "presque pas" in pub["volets"][NUIT]["raison_gains"], "petite fenêtre qui chauffe à peine sa pièce : laissée ouverte")

print("--- Météo-France : sans nébulosité, le temps annoncé compte ---")
sans = {c: ps.calculer(configuration(), {"maintenant": mai, "reel": True, "etats": {}, "pieces": chaud, "points_meteo":
                                         ps.points_meteo(previsions(mai, 11, 20, condition=c), mai)}, {})["pieces"]["vie"]["sans"]
        for c in ("sunny", "rainy")}
check(sans["sunny"] > sans["rainy"] + 1.0, "maximum prévu : %(sunny)s °C au soleil, %(rainy)s °C sous la pluie" % sans)
check(ps.completer_nebulosite([{"condition": "rainy"}, {"condition": "sunny", "cloud_coverage": 60}, "x"])
      == [{"condition": "rainy", "cloud_coverage": 95}, {"condition": "sunny", "cloud_coverage": 60}], "la nébulosité donnée est gardée")

print("--- Pièce sans thermomètre : protégée avec une température de repli ---")
juillet = t(7, 14, 9)
vie = {"vie": {"temperature": 26.0, "k": 0.02}}
cmd, pub = Monde().passe(juillet, 0, 19, 32, pieces=vie)
check((NUIT, FERMER) in cmd and "moyenne des autres pièces" in pub["volets"][NUIT]["motif"], pub["volets"][NUIT]["motif"])
cmd, pub = Monde().passe(juillet, 0, 19, 32, pieces={})
check((NUIT, FERMER) in cmd and "météo" in pub["volets"][NUIT]["motif"], "aucune mesure du tout : estimation d'après la météo")
mo = Monde()
mo.memoire["temperatures"] = {"nuit": {"h": vp.iso(juillet - dt.timedelta(hours=5)), "t": 24.0}}
_c, pub = mo.passe(juillet, 0, 19, 32, pieces=vie)
check("dernière mesure connue" in pub["volets"][NUIT]["raison_gains"], "dernière mesure de moins de 24 h d'abord")
check(ps.temperature_piece("nuit", {"pieces": vie}, mo.memoire, [(20, 0)] * 48, juillet + dt.timedelta(hours=30)) == (26.0, "moyenne des autres pièces"),
      "mesure de plus de 24 h oubliée")

print("--- Sans prévisions exploitables : ancienne détection ---")
for liste in ([], previsions(mai, 11, 20, heures=5)):
    _c, pub = Monde().passe(mai, 24.6, 0, 0, liste=liste)
    check(pub["periode"] == "froide" and "indisponibles" in pub["periode_raison"], "%d points : %s" % (len(liste), pub["periode_raison"]))
debut_h = mai.replace(minute=30)
pts = ps.points_meteo(previsions(debut_h, 11, 20), debut_h)
check(pts[0][0] == -0.5, "l'heure en cours est gardée : la mesure extérieure se compare à la prévision du moment")
_t = coeur._interpoler(pts, 0.0)[0]
check(coeur.serie_meteo(pts, debut_h, _t) == coeur.serie_meteo(pts, debut_h), "mesure égale à la prévision du moment : aucune correction")
for heures, utile in ((16, False), (21, True)):
    r = ps.calculer(configuration(), {"maintenant": mai, "reel": True, "etats": {}, "pieces": chaud,
                                      "points_meteo": ps.points_meteo(previsions(mai, 11, 20, heures=heures), mai)}, {})
    check((r is not None) == utile, "%d h de prévisions : %s" % (heures, "plan" if utile else "ancienne détection"))
snap = {}
for h in vp.SECOURS_ECHEANCES_H:
    snap["meteo_prevision_%dh_temperature" % h], snap["meteo_prevision_%dh_condition" % h] = 30.0, "sunny"
check(len(ps.points_meteo([], mai, snap)) == 6 and ps.points_meteo([], mai, snap)[0] == (1.0, 30.0, 5), "six échéances de la collecte en secours")

print("--- Périodes imposées et ancienne mémoire ---")
cmd, pub = Monde().passe(mai, 19.0, 11, 14, cfg=configuration(periode="chaude"))
check((EST, FERMER) in cmd and "réglée" in pub["periode_raison"], "toujours chaude : fermeture comme avant")
cmd, pub = Monde().passe(juillet, 27.0, 21, 35, cfg=configuration(periode="froide"))
check(cmd == [], "toujours froide : aucune fermeture")
mo = Monde()
mo.memoire = {"periode": {"valeur": "chaude", "depuis": "2043-05-10T10:00:00+02:00", "dernier_critere": "2043-05-10T10:00:00+02:00"},
              "maxi_exterieur": {"2043-05-11": 26.0}, "volets": {EST: {"ferme_par_nous": True, "etat_observe": "closed"}}, "journal": []}
mo.poser(EST, "closed")
cmd, pub = mo.passe(mai, 19.0, 11, 18)
check(pub["periode"] == "froide" and cmd == [] and mo.memoire["periode"]["valeur"] in ("chaude", "froide"), "ancienne mémoire lue sans erreur")

print("--- Réouverture au soleil : 60 min sans besoin et 60 min de soleil restant ---")
mo = Monde()
mo.passe(t(5, 12, 8), 24.8, 11, 20)
check(mo.etats[EST][0] == "closed", "fermé à 8 h")
rouvert = None
for pas in range(1, 40):
    maintenant = t(5, 12, 8) + dt.timedelta(minutes=5 * pas)
    cmd, _p = mo.passe(maintenant, 19.0, 9, 16)
    if (EST, OUVRIR) in cmd and rouvert is None:
        rouvert = maintenant
check(rouvert == t(5, 12, 9, 5), "besoin disparu à 8 h 05 : rouvert à %s" % rouvert)
mo = Monde()
mo.passe(t(5, 12, 12), 25.5, 11, 20)
fin = [mo.passe(t(5, 12, 12) + dt.timedelta(minutes=5 * p), 19.0, 9, 16)[1]["volets"][EST] for p in range(1, 15)]
check(fin[-1]["expose"] and mo.etats[EST][0] == "closed" and "encore en face" in fin[-1]["motif"], "fin de passage : pas de réouverture pour moins d'une heure de soleil")

print("--- L'aération n'est jamais tenue pour acquise ---")
FROID, CHAUD = [(8.0, 50.0)] * coeur.ETAPES, [(21.0, 50.0)] * coeur.ETAPES
check(ps.pertes_retenues(0.018, None, FROID) == (0.018, 0.018), "temps froid, fenêtres fermées : les pertes du moteur servent et sont gardées")
check(ps.pertes_retenues(0.08, 0.018, CHAUD) == (0.018, 0.018), "été : des pertes gonflées par les fenêtres ouvertes la nuit ne servent pas")
check(ps.pertes_retenues(0.08, None, CHAUD) == (coeur.K_DEPART["moyenne"], None), "premier été sans hiver connu : pertes plafonnées à la valeur de départ")
check(ps.pertes_retenues(0.012, 0.018, CHAUD) == (0.012, 0.018) and ps.pertes_retenues(None, 0.018, CHAUD) == (0.018, 0.018)
      and ps.pertes_retenues(None, None, CHAUD) == (None, None), "pertes plus faibles gardées ; moteur sans mesure : celles de l'hiver")
check(ps.pertes_retenues(0.08, 0.018, [(12.0, 50.0)] * coeur.ETAPES) == (0.018, 0.018), "jour frais en plein été : la valeur de l'hiver n'est pas remplacée")
mo = Monde()
mo.passe(t(1, 12, 11), 20.0, 2, 8)
check(mo.memoire["k_froid"] == {"vie": 0.02, "nuit": 0.02}, "gardées d'un passage à l'autre")

print("--- Protection solaire éteinte, geste humain, absence ---")
cmd, pub = Monde().passe(juillet, 26.0, 21, 35, cfg=configuration(fonctions={"solaire": False}))
check(cmd == [], "fonction éteinte : aucune fermeture")
mo = Monde()
mo.passe(juillet, 26.0, 21, 35)
mo.poser(EST, "open")
cmd, pub = mo.passe(juillet + dt.timedelta(minutes=30), 26.0, 21, 35)
check((EST, FERMER) not in cmd and "action manuelle" in pub["volets"][EST]["motif"], "geste respecté 2 h")
cmd, pub = Monde().passe(mai, 19.0, 11, 18, absence=["Jour"])
check(sorted(cmd) == [(NUIT, FERMER), (OUEST, FERMER)], "absence inchangée")

print("--- Matin : pas d'ouverture d'un volet qu'il faudrait refermer dans les 2 h ---")
mo = Monde("closed")
cmd, pub = mo.passe(t(7, 14, 7, 35), 25.0, 21, 35)
check((OUEST, OUVRIR) in cmd and EST not in [c[0] for c in cmd], "ouest ouvert, est laissé fermé")
check(pub["volets"][OUEST]["raison_gains"].startswith("fermeture prévue vers 1"), "la prochaine fermeture est annoncée : %s" % pub["volets"][OUEST]["raison_gains"])
cmd, _p = Monde("closed").passe(t(5, 12, 7, 35), 19.0, 9, 16)
check((EST, OUVRIR) in cmd, "sans besoin de protection : ouverture normale")

print("--- « Protection thermique » s'occupe du soleil ---")
tout = {"pilotes": list(VOLETS), "fermes": [EST]}
for periode in ("auto", "chaude"):
    cmd, pub = Monde().passe(juillet, 26.0, 21, 35, cfg=configuration(periode=periode), soleil_autre=tout)
    check(cmd == [], "période %s : aucune fermeture pour le soleil" % periode)
_c, pub = Monde().passe(juillet, 26.0, 21, 35, soleil_autre=tout)
check(pub["periode"] == "froide" and "Protection thermique" in pub["periode_raison"], pub["periode_raison"])
mo = Monde()
mo.passe(juillet, 26.0, 21, 35)
check(mo.etats[EST][0] == "closed", "fermé par Redoux avant la prise en charge")
cmd, _p = mo.passe(t(7, 14, 16), 26.0, 21, 35, soleil_autre={"pilotes": [EST], "fermes": []})
check(EST not in [c[0] for c in cmd] and (NUIT, OUVRIR) in cmd, "pas de réouverture solaire d'un volet pris en charge, les autres suivent")
mo = Monde("closed")
cmd, pub = mo.passe(t(7, 14, 9, 30), 26.0, 21, 35, soleil_autre=tout)
check(sorted(cmd) == [(NUIT, OUVRIR), (OUEST, OUVRIR)] and "Protection thermique" in pub["volets"][EST]["motif"], "matin : le volet gardé reste fermé")
check(pub["protections_actives"] == ["Baie est"], "il est affiché comme fermé pour le soleil")
cmd, _p = mo.passe(t(7, 14, 15), 26.0, 21, 35, soleil_autre={"pilotes": list(VOLETS), "fermes": []})
check(cmd == [(EST, OUVRIR)], "soleil passé : l'ouverture du matin reprend")
chaine = configuration(fonctions={"chaine_matin": True, "matin": False}, chaine_matin=[{"declencheurs": [OUEST], "cibles": [EST, NUIT]}])
mo = Monde("closed")
mo.passe(t(7, 14, 8), 26.0, 21, 35, cfg=chaine, soleil_autre=tout)
mo.poser(OUEST, "open")
cmd, _p = mo.passe(t(7, 14, 8, 5), 26.0, 21, 35, cfg=chaine, soleil_autre=tout)
check(cmd == [(NUIT, OUVRIR)], "chaîne du matin : les autres volets s'ouvrent, pas celui qui est gardé")
soir = vp.coucher_soleil(t(7, 14, 12), 47.0, -1.5) - dt.timedelta(minutes=25)
cmd, _p = Monde().passe(soir, 26.0, 21, 35, soleil_autre=tout)
check(len(cmd) == 3 and {c[1] for c in cmd} == {FERMER}, "la fermeture du soir continue")

print("--- Un ordre de l'autre intégration n'est jamais un geste ---")
for reel in (True, False):
    for pilote in (True, False):
        for ordre, attendu in (({"h": juillet + dt.timedelta(minutes=4), "etat": "closed"}, False), (None, True),
                               ({"h": juillet + dt.timedelta(minutes=4), "etat": "open"}, True),
                               ({"h": juillet + dt.timedelta(minutes=1), "etat": "closed"}, True)):
            cfg = configuration(periode="froide")
            cfg["volets"][EST]["pilote"] = pilote
            mo = Monde()
            mo.passe(juillet, 22.0, 18, 26, cfg=cfg, reel=reel)
            mo.poser(EST, "closed")
            mo.passe(juillet + dt.timedelta(minutes=5), 22.0, 18, 26, cfg=cfg, reel=reel, ordres_autres={EST: ordre} if ordre else {})
            check(bool(mo.memoire.get("derniere_action_manuelle")) == attendu and bool(mo.memoire.get("gestes")) == attendu,
                  "réel %s, piloté %s, ordre %s : geste %s" % (reel, pilote, ordre and (ordre["etat"], ordre["h"].strftime("%H:%M")), attendu))
mo = Monde()
mo.passe(juillet, 22.0, 18, 26, cfg=configuration(periode="froide"))
mo.poser(EST, "closed")
mo.passe(juillet + dt.timedelta(minutes=9), 22.0, 18, 26, cfg=configuration(periode="froide"),
         ordres_autres={EST: {"h": juillet + dt.timedelta(minutes=1), "etat": "closed"}},
         changements={EST: juillet + dt.timedelta(minutes=2)})
check(not mo.memoire.get("derniere_action_manuelle"), "passage tardif : c'est l'heure du changement qui compte")

print("--- Défauts trouvés à la relecture ---")
loin = [{"datetime": (t(3, 20, 12) + dt.timedelta(days=j)).isoformat(), "temperature": 32 if j in (7, 8, 9) else 15, "templow": 19 if j in (7, 8, 9) else 7}
        for j in range(12)]
proche = [dict(j, temperature=32, templow=19) if rang in (1, 2) else j for rang, j in enumerate(loin)]
serre_mars = {p: {"temperature": 20.3, "k": 0.018, "g_solaire": 0.30, "apports_internes": 0.015} for p in ("vie", "nuit")}
limites = [ps.calculer(bas, {"maintenant": t(3, 20, 9), "reel": True, "etats": {}, "pieces": serre_mars, "previsions_jour": j,
                             "points_meteo": ps.points_meteo(previsions(t(3, 20, 9), 7, 19), t(3, 20, 9))}, {})["pieces"]["vie"] for j in (loin, proche)]
check(limites[0]["limite"] == 25.0 and "besoin de chaleur" in limites[0]["precision"], "canicule dans une semaine : le soleil de mars entre encore")
check(limites[1]["limite"] == 21.0 and "forte chaleur" in limites[1]["precision"], "canicule demain : protection au maximum")

# Ordre de l'autre système resté sans effet, puis geste de la personne vu juste après.
ordre = {EST: {"h": juillet, "etat": "closed"}}
for change, attendu, quoi in ((juillet + dt.timedelta(minutes=1), True, "changement dans les 3 min : son ordre"),
                              (juillet + dt.timedelta(minutes=5), False, "changement après 3 min : un geste, même vu aussitôt"),
                              (juillet - dt.timedelta(minutes=2), False, "changement avant l'ordre : un geste")):
    vu = juillet + dt.timedelta(minutes=2)
    check(vp.ordre_d_un_autre({"ordres_autres": ordre, "changements": {EST: change}}, EST, "closed", vu) == attendu, quoi)

# Volet sans vitre utile : aucun plan, donc aucune fermeture avec la limite d'une autre pièce.
cfg = configuration()
cfg["volets"][NUIT]["vitrages"] = [[0.0, 100.0, 0.15]]
cmd, pub = Monde().passe(juillet, 27.0, 21, 35, cfg=cfg)
check((EST, FERMER) in cmd and NUIT not in [c[0] for c in cmd], "vitre de surface nulle : le volet reste ouvert")

# Nuit du passage à l'heure d'été : la position du soleil ne saute pas d'une heure.
veille = t(3, 28, 20)
locale = ps.soleil_du_jour(veille, 47.0, -1.5, [(10.0, 0)] * coeur.ETAPES)
universelle = ps.soleil_du_jour(veille.astimezone(dt.timezone.utc), 47.0, -1.5, [(10.0, 0)] * coeur.ETAPES)
check(len(locale) == len(universelle) and max(abs(x[0] - y[0]) for x, y in zip(locale, universelle)) < 0.05, "changement d'heure : même soleil")

debut = time.perf_counter()
Monde().passe(juillet, 26.0, 21, 35)
duree = time.perf_counter() - debut
check(duree < 0.5, "un passage en %d ms" % (duree * 1000))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
