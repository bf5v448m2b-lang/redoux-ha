"""Banc des correctifs délibérés du moteur partagé (moteur partagé, registre `correctifs` de `empreintes_moteur.json`).

M1 (P7) textes sans « Météo-France », « iCloud » ni renvoi au journal dans les messages ;
M2 (P5) constantes réglables TOLERANCE_ARRIVEE, MARCHE_JOUR_ALERTE_H, JOURS_APPRENTISSAGE_MIN ;
M3 (P6 / D3) historique de commande couvrant la grille θ + migration unique des notes ;
M4 (D1) prise de main du modèle air + émetteur après N jours d'apprentissage ;
M5 (D2) tolérance d'arrivée de 0,3 °C par défaut.
"""
import copy
import datetime as real_dt
import json
import math
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
MOTEUR = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur")
sys.path.insert(0, MOTEUR)
sys.path.insert(0, ICI)
import moteur_importable
import chauffage_fiche as cf

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def lire(nom):
    with open(os.path.join(MOTEUR, nom + ".py"), encoding="utf-8") as f:
        return f.read()


def fiche(nom):
    with open(os.path.join(ICI, "fiches", nom + ".yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


TZ = real_dt.timezone(real_dt.timedelta(hours=1))


class Clock:
    t = real_dt.datetime(2055, 1, 4, 0, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Val(str):
    last_updated = None
    last_reported = None


class State:
    def __init__(self):
        self.values, self.attrs, self.maj = {}, {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        v = self.values.get(e)
        if v is None:
            return None
        val = Val(v)
        val.last_updated = self.maj.get(e, Clock.t)
        return val

    def getattr(self, e):
        return self.attrs.get(e, {})

    def set(self, e, v, new_attributes=None):
        self.values[e] = v
        if new_attributes is not None:
            self.attrs[e] = new_attributes


class Service:
    def call(self, *a, **k):
        pass

    def __call__(self, f):
        return f


class Log:
    def info(self, fmt, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger(nom, brut, etat=None):
    etat = etat if etat is not None else State()
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "pyscript_compile": deco, "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "math": math,
              "pyscript": PyscriptSimule(brut)}
    return etat, moteur_importable.charger_module(nom, espace)


# ---------------------------------------------------------------------------------------------------------------
print("M1 / P7 : textes des messages")
for nom in ("regulateur", "garde_fou"):
    interdits = []
    for ligne in lire(nom).splitlines():
        sans = ligne.strip()
        if sans.startswith("#"):
            continue
        if "iCloud" in sans and "raise" not in sans:
            interdits.append(sans[:70])
        if "journal du régulateur" in sans:
            interdits.append(sans[:70])
        if "Météo-France" in sans and "journaliser(" not in sans and '"""' not in sans:
            interdits.append(sans[:70])
    check(not interdits, "%s : aucun message avec iCloud, Météo-France ou renvoi au journal %s" % (nom, interdits))
src_gf = lire("garde_fou")
check("OSCILLATION_DEMARRAGES) + \" ou plus)" in src_gf, "garde-fou : l'alerte d'oscillation donne le repère du seuil")

# ---------------------------------------------------------------------------------------------------------------
print("\nM2 / P5 : constantes réglables")
BORNES = {"TOLERANCE_ARRIVEE": (0.0, 1.5), "MARCHE_JOUR_ALERTE_H": (6.0, 24.0), "JOURS_APPRENTISSAGE_MIN": (1, 60)}
for nom_table, table in (("plancher", cf.CONSTANTES_PLANCHER), ("radiateurs", cf.CONSTANTES_RADIATEURS)):
    for nom in BORNES:
        check(nom in table, "table %s : %s présente" % (nom_table, nom))
check(cf.CONSTANTES_PLANCHER["MARCHE_JOUR_ALERTE_H"] == 12 and cf.CONSTANTES_RADIATEURS["JOURS_APPRENTISSAGE_MIN"] == 7,
      "valeurs par défaut de la maison : marche 12 h, 7 jours")
for nom in BORNES:
    for valeur, attendu in ((BORNES[nom][0], True), (BORNES[nom][1], True), (BORNES[nom][0] - 0.5, False),
                            (BORNES[nom][1] + 1, False)):
        brut = fiche("radiateurs_3_pieces")
        brut["reglages"] = {nom: valeur}
        _, erreurs = cf.charger(brut)
        check((not erreurs) == attendu, "réglage %s = %s %s" % (nom, valeur, "accepté" if attendu else "refusé (hors bornes)"))

# Le garde-fou lit MARCHE_JOUR_ALERTE_H dans CONST ; le régulateur lit TOLERANCE_ARRIVEE dans CONST.
brut = fiche("plancher_5_pieces")
brut["reglages"] = {"MARCHE_JOUR_ALERTE_H": 9.0, "TOLERANCE_ARRIVEE": 0.5}
_, g_gf = charger("garde_fou", brut)
check(g_gf["MARCHE_JOUR_ALERTE_H"] == 9.0, "garde-fou : MARCHE_JOUR_ALERTE_H réglée à 9 h")
etat_r, g_r = charger("regulateur", brut)
check(g_r["TOLERANCE_ARRIVEE"] == 0.5, "régulateur : TOLERANCE_ARRIVEE réglée à 0,5")
g_r["cible_pour_mode"] = (lambda mode: 20.0 if mode == "CONFORT" else 17.0)
debut = real_dt.datetime(2055, 1, 4, 7, 0, tzinfo=TZ)
evenements = [{"start": debut.isoformat(), "end": (debut + real_dt.timedelta(hours=8)).isoformat(),
               "mode": "CONFORT", "summary": "Confort"}]
g_r["mode_et_essai"] = (lambda events, instant: ("CONFORT", False))
rel = g_r["prochaine_relance"](evenements, real_dt.datetime(2055, 1, 4, 3, 0, tzinfo=TZ), 18.0, 5.0, 0.025, 17.0, 0.5, modele={}, nom="piece_de_vie")
check(rel is not None and rel["cible"] == 20.0 and rel["cible_prechauffe"] == 19.5,
      "réglage TOLERANCE_ARRIVEE = 0,5 : cible de préchauffe = consigne - 0,5 (%s)" % (rel and rel["cible_prechauffe"]))


def cible_prechauffe_avec(reglages):
    """Cible de préchauffe du régulateur chargé avec la fiche plancher et ces réglages (consigne 20,0 °C)."""
    brut_t = fiche("plancher_5_pieces")
    if reglages:
        brut_t["reglages"] = reglages
    _, gt = charger("regulateur", brut_t)
    gt["cible_pour_mode"] = (lambda mode: 20.0 if mode == "CONFORT" else 17.0)
    gt["mode_et_essai"] = (lambda events, instant: ("CONFORT", False))
    r_t = gt["prochaine_relance"](evenements, real_dt.datetime(2055, 1, 4, 3, 0, tzinfo=TZ), 18.0, 5.0, 0.025, 17.0, 0.5,
                                  modele={}, nom="piece_de_vie")
    return gt["TOLERANCE_ARRIVEE"], r_t["cible_prechauffe"]


# M5 / D2 : tolérance d'arrivée de 0,3 °C par défaut (0,8 = valeur de la maison de l'auteur, posée par réglage).
print("\nM5 / D2 : tolérance d'arrivée 0,3 par défaut")
check(cf.CONSTANTES_PLANCHER["TOLERANCE_ARRIVEE"] == 0.3 and cf.CONSTANTES_RADIATEURS["TOLERANCE_ARRIVEE"] == 0.3,
      "les deux tables : TOLERANCE_ARRIVEE = 0,3")
check(cible_prechauffe_avec(None) == (0.3, 19.7), "sans réglage : cible de préchauffe = consigne - 0,3 (19,7)")
check(cible_prechauffe_avec({"TOLERANCE_ARRIVEE": 0.3}) == (0.3, 19.7), "réglage 0,3 : même résultat que le défaut")
check(cible_prechauffe_avec({"TOLERANCE_ARRIVEE": 0.8}) == (0.8, 19.2), "réglage 0,8 (valeur de la maison) : cible 19,2")

# ---------------------------------------------------------------------------------------------------------------
# Maison simulée (même modèle que test_modele_dalle.py) : dalle Q, τ, délai θ ; thermostat simple matin et soir.
K, APPORTS = 0.022, 0.05
PV = "piece_de_vie"


class Maison:
    def __init__(self, vrai, t=19.0):
        self.vrai, self.t, self.x, self.u, self.hist, self.bruit = vrai, t, 0.0, 0, [], 0

    def avancer(self, minutes, exterieur):
        for _ in range(minutes):
            self.hist.append(self.u)
            retard = self.vrai["theta_min"]
            u = self.hist[-1 - retard] if len(self.hist) > retard else 0
            self.x = self.vrai["Q"] * u + (self.x - self.vrai["Q"] * u) * math.exp(-(1 / 60.0) / self.vrai["tau"])
            self.t += (1 / 60.0) * (self.x - K * (self.t - exterieur) + APPORTS)

    def releve(self):
        self.bruit = (self.bruit * 7 + 3) % 5
        return round(self.t + (self.bruit - 2) * 0.01, 2)


def cible_a(moment):
    h = moment.hour + moment.minute / 60.0
    return 20.5 if (6.0 <= h < 8.0 or 17.0 <= h < 22.5) else 17.0


def doux(moment):
    return 10.0 + 3.0 * math.sin((moment.hour - 9) / 24.0 * 2 * math.pi)


class Banc:
    """Module modele_dalle chargé avec sa maison simulée."""

    def __init__(self, brut, vrai, absent=True):
        self.st, self.g = charger("modele_dalle", brut)
        self.maison = Maison(vrai)
        self.absent = absent
        g, st = self.g, self.st
        st.values[g["LEARNING_ENABLE"]] = "on"
        st.values[g["PERTURBATION"]] = "off"
        st.attrs[g["LEARNING_GUARD"]] = {"cooldown_until": None}
        st.attrs[g["MODELE"]] = {"zones": {z: {"k": K, "apports_internes": APPORTS} for z in g["ZONES"]}}
        st.attrs[g["SOLAIRE"]] = {"pas_minutes": 30, "zones": {}}
        st.attrs[g["PREVISIONS_METEO"]] = {}
        for zone, config in g["ZONES"].items():
            st.values[config["sonde"]] = "19.0"
            if config.get("humidite"):
                st.values[config["humidite"]] = "50"
        self.sonde = g["ZONES"][PV]["sonde"]

    def poser_previsions(self, debut):
        prevision = []
        for h in range(1, 15):
            moment = debut + real_dt.timedelta(hours=h)
            prevision.append({"datetime": moment.isoformat(), "temperature": round(doux(moment), 1)})
        self.st.attrs[self.g["PREVISIONS_METEO"]] = {"forecast": prevision}

    def poser_regulateur(self, cible, ext):
        g, m = self.g, self.maison
        zones = {}
        for zone in g["ZONES"]:
            zones[zone] = {"vanne_ouverte": False, "cible_optimisee": 17.0, "fenetre": "non", "douche": False,
                           "mode_calendrier": "ABSENT" if self.absent else "CONFORT", "temperature": 19.0}
        libre = ext + (m.t - ext) * math.exp(-K * 3) + APPORTS * 3
        zones[PV].update({"vanne_ouverte": bool(m.u), "cible_optimisee": cible, "fenetre": "non", "arret_avant_cible": 0.2,
                          "vitesse_montee": 0.4, "retard_plancher_h": 1.5, "prediction_sans_chauffe_3h": round(libre, 2),
                          "temperature": m.t})
        self.st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "temperature_exterieure": ext, "zones": zones}
        self.st.values[g["RELAIS"]] = "on" if m.u else "off"

    def jouer(self, debut, jours):
        m, st, g = self.maison, self.st, self.g
        for minute in range(int(jours * 24 * 60)):
            moment = debut + real_dt.timedelta(minutes=minute)
            ext = doux(moment)
            cible = cible_a(moment)
            if minute % 5 == 0:
                if m.u and m.t >= cible - 0.2:
                    m.u = 0
                elif not m.u and m.t < cible - 0.4:
                    m.u = 1
            m.avancer(1, ext)
            if minute % 15 == 0:
                st.values[self.sonde] = "%.2f" % m.releve()
                st.maj[self.sonde] = moment
            if minute % 60 == 0:
                self.poser_previsions(moment)
            if minute % 5 == 0:
                Clock.t = moment
                self.poser_regulateur(cible, ext)
                g["executer"](moment)

    def etat(self):
        return self.st.attrs[self.g["ETAT"]]


DEBUT = real_dt.datetime(2055, 1, 4, 0, 0, tzinfo=TZ)

# ---------------------------------------------------------------------------------------------------------------
print("\nM3 / P6 + D3 : historique de commande couvrant le plus grand θ de la grille")
_, g_pl = charger("modele_dalle", fiche("plancher_5_pieces"))
check(g_pl["HISTORIQUE_U"] == int(max(g_pl["GRILLE_THETA"])) + 1 == 25, "plancher : HISTORIQUE_U = 25 pas (θ max 24 + 1)")
_, g_ra = charger("modele_dalle", fiche("radiateurs_3_pieces"))
check(g_ra["HISTORIQUE_U"] == 13, "radiateurs : HISTORIQUE_U reste à 13 pas")
banc = Banc(fiche("plancher_5_pieces"), {"Q": 0.6, "tau": 2.0, "theta_min": 90})
banc.jouer(DEBUT, 3)
etat = banc.etat()["pieces"][PV]
print("   après 3 jours : cycles %s | eau %s min | Q %s | τ %s" % (etat["cycles_appris"], etat.get("delai_eau_min"),
                                                                  etat.get("puissance_dalle_c_h"), etat.get("temps_charge_dalle_h")))
check(etat.get("delai_eau_min") == 90, "maison simulée θ = 90 min : θ = 18 pas retrouvé en 3 jours (%s min)" % etat.get("delai_eau_min"))
check(etat.get("historique_commande_pas") == 25 and etat.get("version_historique_u") == 1,
      "publié : historique_commande_pas 25, version_historique_u 1")

# Migration unique des notes des θ longs
CAND = g_pl["CANDIDATS"]
n = len(CAND)
notes = [1.0 + 0.01 * i for i in range(n)]
for i in range(n):
    if CAND[i][2] >= 13:
        notes[i] = 0.01                                  # notes faussées (jamais vu la chauffe) : très bonnes à tort
courtes = [notes[i] for i in range(n) if CAND[i][2] < 13]
mediane = round(g_pl["mediane_liste"](courtes), 6)
mem = {"x": [0.0] * n, "cout_total": list(notes), "cycle": {"cout": list(notes)},
       "cycles_appris": [{"contribution": list(notes)}, {"contribution": [0.0, 1.0]}]}
check(g_pl["migrer_historique"](mem) is True, "migration : exécutée une fois")
longs_ok = True
courts_ok = True
for i in range(n):
    if CAND[i][2] >= 13:
        longs_ok = longs_ok and mem["cout_total"][i] == mediane and mem["cycle"]["cout"][i] == mediane \
            and mem["cycles_appris"][0]["contribution"][i] == mediane
    else:
        courts_ok = courts_ok and mem["cout_total"][i] == notes[i]
check(longs_ok, "migration : notes des θ >= 13 pas remises à la médiane des autres (note cumulée, cycle, contributions)")
check(courts_ok and mem["cycles_appris"][1]["contribution"] == [0.0, 1.0], "migration : les autres notes et les listes d'une autre taille ne bougent pas")
check(mem["version_historique_u"] == 1 and g_pl["migrer_historique"](mem) is False, "migration : version posée, jamais refaite")
mem2 = {"cout_total": [0.0, 1.0]}
check(g_pl["migrer_historique"](mem2) is False and "version_historique_u" not in mem2, "mémoire pas à la grille actuelle : laissée telle quelle")
_, g_ra2 = charger("modele_dalle", fiche("radiateurs_3_pieces"))
nr = len(g_ra2["CANDIDATS"])
mem3 = {"cout_total": [0.5] * nr}
g_ra2["migrer_historique"](mem3)
check(mem3["cout_total"] == [0.5] * nr, "radiateurs : aucun candidat θ >= 13, notes inchangées")

# ---------------------------------------------------------------------------------------------------------------
print("\nM4 / D1 : jours d'apprentissage (prise de main après 7 jours depuis l'installation, absence ou non)")
for nom_f in ("plancher_5_pieces", "radiateurs_3_pieces"):
    _, gg = charger("modele_dalle", fiche(nom_f))
    check(gg["JOURS_APPRENTISSAGE_MIN"] == 7, "%s : critère de 7 jours (JOURS_APPRENTISSAGE_MIN)" % nom_f)
brut_j = fiche("plancher_5_pieces")
brut_j["reglages"] = {"JOURS_APPRENTISSAGE_MIN": 3}
_, g_j = charger("modele_dalle", brut_j)
check(g_j["JOURS_APPRENTISSAGE_MIN"] == 3, "critère réglable : 3 jours")
raisons = g_j["critere"]({}, 2)[1]
check(raisons and raisons[0] == "apprentissage : 2 jour(s) sur 3", "raison « apprentissage : N jour(s) sur 3 » (%s)" % raisons[:1])
check(g_pl["critere"]({}, 7)[1][0].startswith("0 arrivée"), "7 jours atteints : la raison jours disparaît")

# Chauffage présent (aucune absence) : les jours comptent quand même ; apprentissage bloqué : ils ne comptent pas.
presence = Banc(fiche("plancher_5_pieces"), {"Q": 0.6, "tau": 2.0, "theta_min": 30}, absent=False)
presence.jouer(DEBUT, 2)
mem_p = presence.st.attrs[presence.g["MEMOIRE"]]
check(mem_p.get("jours_apprentissage") == ["2055-01-04", "2055-01-05"],
      "sans absence : 2 jours d'apprentissage comptés (%s)" % mem_p.get("jours_apprentissage"))
check(presence.etat()["jours_apprentissage"] == 2 and presence.etat()["jours_absence_appris"] == 0,
      "publié : jours_apprentissage 2, jours_absence_appris conservé (0)")
check(any("jour(s) sur 7" in r for r in presence.etat()["pieces"][PV]["raisons"]) is True, "raison publiée : jour(s) sur 7")
presence.st.values[presence.g["LEARNING_ENABLE"]] = "off"
presence.jouer(DEBUT + real_dt.timedelta(days=2), 1)
check(len(presence.st.attrs[presence.g["MEMOIRE"]]["jours_apprentissage"]) == 2,
      "apprentissage en pause (désactivé) : le jour n'est pas compté")
presence.st.values[presence.g["LEARNING_ENABLE"]] = "on"
presence.jouer(DEBUT + real_dt.timedelta(days=3), 1)
check(len(presence.st.attrs[presence.g["MEMOIRE"]]["jours_apprentissage"]) == 3, "reprise : le jour est compté")

# Migration (clé absente) : dates de `demarrage` à la veille ; liste bornée à 60.
etat_m, g_m = charger("modele_dalle", fiche("plancher_5_pieces"))
maintenant = real_dt.datetime(2055, 2, 10, 14, 0, tzinfo=TZ)
migres = g_m["jours_apprentissage_migres"]("2055-02-07T10:00:00+01:00", maintenant)
check(migres == ["2055-02-07", "2055-02-08", "2055-02-09"], "migration : de la date de démarrage à la veille (%s)" % migres)
check(g_m["jours_apprentissage_migres"]("2055-02-10T01:00:00+01:00", maintenant) == [], "migration : démarrage aujourd'hui, liste vide")
check(g_m["jours_apprentissage_migres"](None, maintenant) == [], "migration : sans date de démarrage, liste vide")
longue = g_m["jours_apprentissage_migres"]("2054-10-01T00:00:00+01:00", maintenant)
check(len(longue) == 60 and longue[-1] == "2055-02-09", "migration : bornée aux 60 derniers jours")
Clock.t = maintenant
etat_m.attrs[g_m["MEMOIRE"]] = {"demarrage": "2055-02-07T10:00:00+01:00"}
etat_m.values[g_m["LEARNING_ENABLE"]] = "on"
etat_m.values[g_m["PERTURBATION"]] = "off"
etat_m.attrs[g_m["LEARNING_GUARD"]] = {"cooldown_until": None}
etat_m.attrs[g_m["REGULATEUR"]] = {"mode": "REEL", "zones": {}}
g_m["executer"](maintenant)
check(etat_m.attrs[g_m["MEMOIRE"]]["jours_apprentissage"] == ["2055-02-07", "2055-02-08", "2055-02-09", "2055-02-10"],
      "exécution sur une mémoire sans la clé : migration puis jour courant")

print()
print("RESULTAT : %s" % ("TOUT OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)
