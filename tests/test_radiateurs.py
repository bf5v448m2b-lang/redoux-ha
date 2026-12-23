"""Banc d'essai de l'émetteur « radiateurs » (fiche tests/fiches/radiateurs_3_pieces.yaml).

Les valeurs « radiateurs » de la table des constantes sont des points de départ, jamais mesurés : ce banc vérifie
que les modules les lisent bien et que, avec elles, la mécanique tient à l'échelle des radiateurs (réaction en
quelques minutes, montée de l'ordre de 1,5 °C/h) là où les valeurs d'un plancher donneraient des durées absurdes.
Une comparaison avec la fiche plancher sert de témoin.
"""
import copy
import datetime as real_dt
import math
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SCRIPTS = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    FICHE_RADIATEURS = yaml.safe_load(f)
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_PLANCHER = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=1))


class Clock:
    t = real_dt.datetime(2054, 12, 10, 8, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Val(str):
    last_updated = None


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


appels = []


class Service:
    def call(self, domaine, action, **kw):
        appels.append((domaine, action, kw))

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


class Pyscript:
    """Remplace `pyscript.config` (dictionnaire de la configuration YAML de HA)."""

    def __init__(self, config):
        self.config = config


def charger(nom_module, fiche_brute):
    """Exécute un module avec la fiche donnée ; renvoie (état simulé, espace de noms)."""
    chemin = os.path.join(SCRIPTS, nom_module + ".py")
    etat = State()
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "pyscript_compile": deco, "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "math": math,
              "__name__": "banc", "pyscript": Pyscript({"chauffage": copy.deepcopy(fiche_brute)})}
    espace = moteur_importable.charger_module(nom_module, espace)
    return etat, espace


ok = True


def check(cond, msg):
    global ok
    print(("OK  " if cond else "ÉCHEC ") + msg)
    if not cond:
        ok = False


def T(h, m=0):
    return real_dt.datetime(2054, 12, 10, h, m, tzinfo=TZ)


def minutes(n):
    return real_dt.timedelta(minutes=n)


# ---------------------------------------------------------------------------------------------------------------
print("1. Constantes de l'émetteur lues par chaque module")
st_r, reg = charger("regulateur", FICHE_RADIATEURS)
st_p, reg_p = charger("regulateur", FICHE_PLANCHER)
check(reg["ERREURS_FICHE"] == [] and reg["FICHE"]["emetteur"] == "radiateurs", "fiche radiateurs valide")
attendu_reg = {"RETARD_REPONSE_DEFAUT_H": 0.25, "VITESSE_MONTEE_DEFAUT": 1.5, "DALLE_FROIDE_MIN": 0.0,
               "DERIVE_FENETRE_MIN": 30.0, "DERIVE_FENETRE_MAX_MIN": 120.0, "CHAUFFE_SANS_PROGRES_H": 1.5,
               "MARGE_PROGRES_APRES_RETARD_H": 0.5, "SAUT_BRUSQUE_C": 1.0, "PRECHAUFFE_MAX_H": 8.0, "DALLE_BORNE_H": 1.0}
manque = [n for n in attendu_reg if reg[n] != attendu_reg[n]]
check(not manque, "régulateur : constantes E de la table (écarts : %s)" % manque)
check(reg_p["RETARD_REPONSE_DEFAUT_H"] == 1.5 and reg_p["PRECHAUFFE_MAX_H"] == 30.0, "témoin : le plancher garde ses valeurs")
_, app = charger("apprentissage", FICHE_RADIATEURS)
attendu_app = {"DALLE_FROIDE_MIN": 0.0, "RESTITUTION_DALLE_MIN": 90.0, "DERIVE_PLATEAU_MIN": 30.0, "DERIVE_VITESSE_MAX": 4.0,
               "VITESSE_MAX": 6.0, "SAUT_BRUSQUE_C": 1.0}
manque = [n for n in attendu_app if app[n] != attendu_app[n]]
check(not manque, "apprentissage : constantes E de la table (écarts : %s)" % manque)
_, dal = charger("modele_dalle", FICHE_RADIATEURS)
attendu_dal = {"FENETRE_APRES_ARRET_MIN": 120.0, "RELANCE_CLOT_APRES_MIN": 45.0, "INITIALISATION_MIN": 120.0,
               "DALLE_VIDE_H": 4.0, "VITESSE_MAX_SANS_SOURCE": 4.0, "HORIZON_SIMULATION_H": 8.0, "MARGE_ARRIVEE_MIN": 10.0,
               "ARRIVEE_ERREUR_MAX_MIN": 20.0, "SAUT_BRUSQUE_C": 1.0,
               "GRILLE_Q": [0.5, 0.8, 1.2, 1.6, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5],
               "GRILLE_TAU": [0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0], "GRILLE_THETA": [0, 1, 2, 3, 4, 6]}
manque = [n for n in attendu_dal if dal[n] != attendu_dal[n]]
check(not manque, "modèle air + dalle : constantes E de la table (écarts : %s)" % manque)
_, gf = charger("garde_fou", FICHE_RADIATEURS)
check(gf["MARCHE_CONTINUE_ALERTE_H"] == 4.0 and gf["OSCILLATION_DEMARRAGES"] == 8 and gf["DEMARRAGES_JOUR_ALERTE"] == 40,
      "garde-fou : seuils de l'émetteur")
check(dal["HISTORIQUE_U"] >= max(dal["GRILLE_THETA"]) + 1, "historique des commandes (%d pas) couvre le plus grand délai de la grille" % dal["HISTORIQUE_U"])

# ---------------------------------------------------------------------------------------------------------------
print("2. Préchauffe : écart de 2 °C")
for etat in [st_r, st_p]:
    etat.values.update({"input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
                        "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0"})
evenements = [{"mode": "ECO", "start": T(0).isoformat(), "end": T(18).isoformat()},
              {"mode": "CONFORT", "start": T(18).isoformat(), "end": T(23).isoformat()}]
duree_r, plafonnee_r, _ = reg["duree_prechauffe"](18.0, 5.0, reg["K_DEFAUT"], 20.0, 4.0, evenements, T(14), reg["VITESSE_MONTEE_DEFAUT"],
                                                  modele={}, nom="sejour", retard=reg["RETARD_REPONSE_DEFAUT_H"])
check(1.0 <= duree_r <= 3.0 and not plafonnee_r, "radiateurs, 18 °C pour 20 °C : préchauffe de %.2f h (entre 1 et 3 h, pas 10 h)" % duree_r)
duree_p, _, _ = reg_p["duree_prechauffe"](18.0, 5.0, reg_p["K_DEFAUT"], 20.0, 4.0, evenements, T(14), reg_p["VITESSE_MONTEE_DEFAUT"],
                                          modele={}, nom="sejour", retard=reg_p["RETARD_REPONSE_DEFAUT_H"])
check(duree_p > 2 * duree_r, "témoin : mêmes conditions avec un plancher, %.1f h" % duree_p)
duree_r3, _, _ = reg["duree_prechauffe"](17.0, 5.0, reg["K_DEFAUT"], 20.0, 6.0, evenements, T(12), reg["VITESSE_MONTEE_DEFAUT"],
                                         modele={}, nom="sejour", retard=reg["RETARD_REPONSE_DEFAUT_H"])
check(duree_r3 < reg["PRECHAUFFE_MAX_H"] and duree_r3 > duree_r - 0.5, "écart de 3 °C : %.2f h, sous le plafond de %.0f h" % (duree_r3, reg["PRECHAUFFE_MAX_H"]))
# Retard et vitesse par défaut, sans rien appris
retard_h, source, detail = reg["retard_reponse"]({}, "sejour", True)
vitesse, source_v = reg["vitesse_montee"]({}, "sejour", 15.0)
check(retard_h == 0.25 and source == "defaut" and vitesse == 1.5 and source_v == "defaut",
      "sans apprentissage : retard de 15 min et montée de 1,5 °C/h par défaut")

# ---------------------------------------------------------------------------------------------------------------
print("3. Chauffe sans effet : déclarée après 1,5 h + retard, pas avant")


def essai_sans_effet(espace, etat, retard_plancher_h, duree_h):
    """Zone ouverte, température plate : renvoie la liste (minutes, défaut déclaré) aux passages de 5 min."""
    memoire = {}
    journal = []
    zones = {"sejour": {"temperature": 17.0, "retard_plancher_h": retard_plancher_h, "mesure_ecartee": False}}
    vannes = {"sejour": {"ouverte": True}}
    debut = T(8, 0)
    premier = None
    for n in range(0, int(duree_h * 60) + 6, 5):
        bloque, raison = espace["surveiller_progres"](zones, vannes, memoire, True, debut + minutes(n), journal)
        if bloque and premier is None:
            premier = n
            break
    return premier, journal, memoire


premier, journal, memoire = essai_sans_effet(reg, st_r, 0.25, 4)
check(premier == 90, "radiateurs, retard 0,25 h : déclarée à 90 min (1,5 h), pas avant (obtenu : %s min)" % premier)
check([e["evenement"] for e in journal] == ["CHAUFFE_SANS_EFFET"] and memoire["defauts_chauffe"] == 1, "un défaut compté, événement journalisé")
premier, journal, memoire = essai_sans_effet(reg, st_r, 2.0, 5)
check(premier == 150, "radiateurs, retard appris de 2 h : déclarée à 150 min (retard + 0,5 h), pas avant (obtenu : %s min)" % premier)
premier, _, _ = essai_sans_effet(reg_p, st_p, 0.25, 5)
check(premier == 180, "témoin plancher : 3 h (obtenu : %s min)" % premier)
# Une chauffe qui progresse n'est jamais déclarée
memoire = {}
zones = {"sejour": {"temperature": 17.0, "retard_plancher_h": 0.25, "mesure_ecartee": False}}
vannes = {"sejour": {"ouverte": True}}
declaree = False
for n in range(0, 250, 5):
    zones["sejour"]["temperature"] = 17.0 + 0.02 * n
    bloque, _ = reg["surveiller_progres"](zones, vannes, memoire, True, T(8, 0) + minutes(n), [])
    declaree = declaree or bloque
check(not declaree, "chauffe qui progresse : jamais déclarée sans effet")

# ---------------------------------------------------------------------------------------------------------------
print("4. Arrêt anticipé et fenêtre de dérive à l'échelle des radiateurs")
evt = [{"mode": "CONFORT", "start": T(6).isoformat(), "end": T(22).isoformat()},
       {"mode": "ECO", "start": T(22).isoformat(), "end": T(23, 59).isoformat()}]
avant = reg["fin_anticipee"](evt, T(21, 40), 20.0, T(6), 0.25, 20.0, 5.0, 0.025, 1.5, 0.0)
apres = reg["fin_anticipee"](evt, T(21, 50), 20.0, T(6), 0.25, 20.0, 5.0, 0.025, 1.5, 0.0)
check(avant is not None and avant["arret_calcule"] == T(21, 45).isoformat() and avant["active"] is False,
      "fin de Confort à 22:00, retard 15 min : arrêt calculé à 21:45")
check(apres is not None and apres["active"] is True, "après 21:45 : consigne de la période suivante retenue")
plancher = reg_p["fin_anticipee"](evt, T(21, 40), 20.0, T(6), 1.5, 20.0, 5.0, 0.025, 0.4, 0.0)
check(plancher["arret_calcule"] == T(20, 30).isoformat(), "témoin : le plancher (retard 1,5 h) coupe à 20:30")
zone_derive = {"zones": {"sejour": {"derive_en_cours_depuis": (T(12) - minutes(100)).isoformat()}}}
check(reg["derive_mesure_en_cours"](zone_derive, "sejour", T(12)) is True, "dérive suivie depuis 100 min : encore en cours (fenêtre de 120 min)")
zone_derive = {"zones": {"sejour": {"derive_en_cours_depuis": (T(12) - minutes(130)).isoformat()}}}
check(reg["derive_mesure_en_cours"](zone_derive, "sejour", T(12)) is False, "dérive suivie depuis 130 min : terminée pour des radiateurs")
check(reg_p["derive_mesure_en_cours"](zone_derive, "sejour", T(12)) is True, "témoin : 130 min est encore dans la fenêtre d'un plancher (360 min)")
check(reg["DERIVE_FENETRE_MIN"] == 30.0 and reg["DERIVE_FENETRE_MAX_MIN"] == 120.0, "fenêtre de dérive : 30 à 120 min")
check(app["DERIVE_MESURE_MAX_MIN"] == app["RESTITUTION_DALLE_MIN"] == 90.0, "apprentissage : mesures de pertes exclues 90 min après une chauffe")

# ---------------------------------------------------------------------------------------------------------------
print("5. Une seule catégorie « départ à froid »")
check(reg["DALLE_FROIDE_MIN"] == 0.0 and app["DALLE_FROIDE_MIN"] == 0.0, "seuil de départ à froid à 0 dans le régulateur et l'apprentissage")
for inactif_min in [5, 40, 600]:
    froide = inactif_min > reg["DALLE_FROIDE_MIN"]
    check(froide is True, "arrêt depuis %d min : départ à froid (régime unique)" % inactif_min)
froide_plancher = 40 > reg_p["DALLE_FROIDE_MIN"]
check(froide_plancher is False, "témoin : plancher, arrêt depuis 40 min = départ tiède")
# Décision réelle d'une zone : le régulateur publie la catégorie utilisée
st_r.values.update({"input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
                    "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
                    "input_boolean.chauffage_general": "on", "switch.test_chaudiere": "off"})
st_r.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {"Z1": {"events": [
    {"mode": "CONFORT", "start": T(0).isoformat(), "end": T(23).isoformat()}]}}}
st_r.attrs[reg["METEO"]] = {"temperature": 5.0}
for nom in reg["ZONES"]:
    st_r.values[reg["ZONES"][nom]["sonde"]] = "18.0"
Clock.t = T(9, 0)
reg["executer_regulateur"]()
memoire = st_r.attrs[reg["MEMOIRE"]]
memoire["zones"]["sejour"]["derniere_chauffe"] = (T(9, 0) + minutes(-25)).isoformat()
Clock.t = T(9, 5)
reg["executer_regulateur"]()
sejour = st_r.attrs["pyscript.chauffage_regulateur"]["zones"]["sejour"]
check(sejour["dalle_froide"] is True, "zone arrêtée depuis 25 min : départ à froid (une seule catégorie)")

# ---------------------------------------------------------------------------------------------------------------
print("6. Modèle air + dalle : grille radiateurs, cycle simulé (montée de 1,5 °C/h, eau en 10 min)")
st_d, dal = charger("modele_dalle", FICHE_RADIATEURS)
check(len(dal["CANDIDATS"]) == 10 * 8 * 6, "grille : 10 x 8 x 6 = 480 candidats")
PIECE = "sejour"
SONDE = dal["ZONES"][PIECE]["sonde"]
VRAI = {"Q": 1.5, "tau": 0.3, "theta_min": 10}
K, APPORTS = 0.022, 0.05


class Maison:
    """Pièce chauffée par radiateurs : puissance Q (°C/h), constante de temps τ, eau en theta_min ; thermostat simple."""

    def __init__(self, t=17.0):
        self.t, self.x, self.u, self.historique_u = t, 0.0, 0, []
        self.bruit = 0

    def avancer(self, exterieur):
        self.historique_u.append(self.u)
        retard = VRAI["theta_min"]
        u = self.historique_u[-1 - retard] if len(self.historique_u) > retard else 0
        self.x = VRAI["Q"] * u + (self.x - VRAI["Q"] * u) * math.exp(-(1 / 60.0) / VRAI["tau"])
        self.t += (1 / 60.0) * (self.x - K * (self.t - exterieur) + APPORTS)

    def releve(self):
        self.bruit = (self.bruit * 7 + 3) % 5
        return round(self.t + (self.bruit - 2) * 0.01, 2)


def cible_a(moment):
    h = moment.hour + moment.minute / 60.0
    return 20.5 if (6.0 <= h < 8.0 or 17.0 <= h < 22.5) else 17.0


def exterieur_de(moment):
    return 10.0 + 3.0 * math.sin((moment.hour - 9) / 24.0 * 2 * math.pi)


def poser_regulateur(maison, cible, exterieur):
    zones = {}
    for zone in dal["ZONES"]:
        zones[zone] = {"vanne_ouverte": False, "cible_optimisee": 17.0, "fenetre": "non", "douche": False,
                       "mode_calendrier": "ABSENT", "temperature": 19.0}
    zones[PIECE].update({"vanne_ouverte": bool(maison.u), "cible_optimisee": cible, "arret_avant_cible": 0.2,
                         "vitesse_montee": 1.5, "retard_plancher_h": 0.25, "temperature": maison.t,
                         "prediction_sans_chauffe_3h": round(exterieur + (maison.t - exterieur) * math.exp(-K * 3) + APPORTS * 3, 2)})
    st_d.attrs[dal["REGULATEUR"]] = {"mode": "REEL", "temperature_exterieure": exterieur, "zones": zones}
    st_d.values[dal["RELAIS"]] = "on" if maison.u else "off"


st_d.values[dal["LEARNING_ENABLE"]] = "on"
st_d.values[dal["PERTURBATION"]] = "off"
st_d.attrs[dal["LEARNING_GUARD"]] = {"cooldown_until": None}
st_d.attrs[dal["MODELE"]] = {"zones": {z: {"k": K, "apports_internes": APPORTS} for z in dal["ZONES"]}}
st_d.attrs[dal["SOLAIRE"]] = {"pas_minutes": 30, "zones": {}}
st_d.attrs[dal["PREVISIONS_METEO"]] = {}
for zone, config in dal["ZONES"].items():
    st_d.values[config["sonde"]] = "17.0"

maison = Maison()
debut = real_dt.datetime(2055, 1, 4, 0, 0, tzinfo=TZ)
for minute in range(3 * 24 * 60):
    moment = debut + minutes(minute)
    ext = exterieur_de(moment)
    cible = cible_a(moment)
    if minute % 5 == 0:
        if maison.u and maison.t >= cible - 0.2:
            maison.u = 0
        elif not maison.u and maison.t < cible - 0.4:
            maison.u = 1
    maison.avancer(ext)
    if minute % 15 == 0:
        st_d.values[SONDE] = "%.2f" % maison.releve()
        st_d.maj[SONDE] = moment
    if minute % 60 == 0:
        prevision = []
        for h in range(1, 15):
            plus_tard = moment + real_dt.timedelta(hours=h)
            prevision.append({"datetime": plus_tard.isoformat(), "temperature": round(exterieur_de(plus_tard), 1)})
        st_d.attrs[dal["PREVISIONS_METEO"]] = {"forecast": prevision}
    if minute % 5 == 0:
        Clock.t = moment
        poser_regulateur(maison, cible, ext)
        dal["executer"](moment)

m = st_d.attrs[dal["MEMOIRE"]]["pieces"][PIECE]
indice, nettete = dal["meilleur"](m)
q, tau, theta = dal["CANDIDATS"][indice]
print("   meilleur candidat : Q %s °C/h, τ %s h, θ %s pas (vrai : Q %s, τ %s, θ %d pas) ; netteté %s ; cycles %s"
      % (q, tau, theta, VRAI["Q"], VRAI["tau"], VRAI["theta_min"] // 5, nettete, m.get("poids")))
check(indice is not None and (m.get("poids") or 0) > 0, "des cycles de chauffe ont été appris en 3 jours simulés")
check(theta <= 2, "délai retrouvé : θ = %s pas de 5 min (≤ 2, soit 10 min)" % theta)
check(tau <= 0.5, "constante de temps retrouvée : τ = %s h (≤ 0,5 h ; un plancher serait à 1 h ou plus)" % tau)
check(1.2 <= q <= 2.0, "puissance retrouvée : Q = %s °C/h (vrai : 1,5)" % q)
etat = st_d.attrs[dal["ETAT"]]["pieces"][PIECE]
check(etat.get("delai_eau_min") == theta * 5 and etat.get("puissance_dalle_c_h") == q, "état publié cohérent avec le candidat retenu")

print("RÉSULTAT :", "TOUT OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
