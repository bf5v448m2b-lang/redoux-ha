"""Banc d'essai du modèle « air + dalle » (modele_dalle.py).

Une maison simulée dont on connaît la dalle (Q = 0,6 °C/h, τ = 2 h, eau en 30 min) chauffe matin et soir
pendant 10 jours ; ses relevés arrivent toutes les 15 min, arrondis et légèrement bruités. On vérifie que le
module retrouve la dalle, prévoit l'arrivée et le pic mieux que l'ancien calcul (vitesse constante + retard),
écarte les cycles perturbés, n'autorise la prise de main qu'après 7 jours d'apprentissage, et extrapole au froid.
"""
import datetime as real_dt
import json
import math
import os
import sys
import time

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "modele_dalle.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    FICHE_RADIATEURS = yaml.safe_load(f)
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


journaux = []


class Log:
    def info(self, fmt, *a):
        journaux.append(fmt % a if a else fmt)

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    """Variable globale « pyscript » des modules : seule la configuration est utilisée."""

    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute):
    """Exécute modele_dalle.py avec la fiche donnée ; renvoie (état simulé, espace de noms du module)."""
    etat = State()
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "pyscript_compile": deco, "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "math": math,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("modele_dalle", espace)
    return etat, espace


st, g = charger_module(FICHE_BRUTE)

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


PV = "piece_de_vie"
SONDE = g["ZONES"][PV]["sonde"]
VRAI = {"Q": 0.6, "tau": 2.0, "theta_min": 30}
K, APPORTS = 0.022, 0.05


class Maison:
    """Pièce de vie « réelle » : dalle Q, τ, délai θ ; thermostat simple (marche sous cible - 0,2, arrêt à cible - 0,2)."""

    def __init__(self, t=19.0):
        self.t, self.x, self.u, self.historique_u = t, 0.0, 0, []
        self.bruit = 0

    def avancer(self, minutes, exterieur):
        for _ in range(minutes):
            self.historique_u.append(self.u)
            retard = VRAI["theta_min"]
            u = self.historique_u[-1 - retard] if len(self.historique_u) > retard else 0
            self.x = VRAI["Q"] * u + (self.x - VRAI["Q"] * u) * math.exp(-(1 / 60.0) / VRAI["tau"])
            self.t += (1 / 60.0) * (self.x - K * (self.t - exterieur) + APPORTS)

    def releve(self):
        self.bruit = (self.bruit * 7 + 3) % 5          # bruit déterministe -0,02 … +0,02
        return round(self.t + (self.bruit - 2) * 0.01, 2)


REDUIT = {"valeur": 17.0}


def cible_a(moment):
    h = moment.hour + moment.minute / 60.0
    return 20.5 if (6.0 <= h < 8.0 or 17.0 <= h < 22.5) else REDUIT["valeur"]


def poser_previsions(debut, exterieur_de):
    """Prévisions horaires Météo-France : la vraie température extérieure des 14 h suivantes."""
    prevision = []
    for h in range(1, 15):
        moment = debut + real_dt.timedelta(hours=h)
        prevision.append({"datetime": moment.isoformat(), "temperature": round(exterieur_de(moment), 1)})
    st.attrs[g["PREVISIONS_METEO"]] = {"forecast": prevision}


def poser_regulateur(maison, cible, exterieur, fenetre="non", absent=True):
    zones = {}
    for zone in g["ZONES"]:
        zones[zone] = {"vanne_ouverte": False, "cible_optimisee": 17.0, "fenetre": "non", "douche": False,
                       "mode_calendrier": "ABSENT" if absent else "CONFORT", "temperature": 19.0}
    libre = exterieur + (maison.t - exterieur) * math.exp(-K * 3) + APPORTS * 3
    zones[PV].update({"vanne_ouverte": bool(maison.u), "cible_optimisee": cible, "fenetre": fenetre,
                      "arret_avant_cible": 0.2, "vitesse_montee": 0.4, "retard_plancher_h": 1.5,
                      "prediction_sans_chauffe_3h": round(libre, 2), "temperature": maison.t})
    st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "temperature_exterieure": exterieur, "zones": zones}
    st.values[g["RELAIS"]] = "on" if maison.u else "off"


def preparer():
    st.values[g["LEARNING_ENABLE"]] = "on"
    st.values[g["PERTURBATION"]] = "off"
    st.attrs[g["LEARNING_GUARD"]] = {"cooldown_until": None}
    st.attrs[g["MODELE"]] = {"zones": {z: {"k": K, "apports_internes": APPORTS} for z in g["ZONES"]}}
    st.attrs[g["SOLAIRE"]] = {"pas_minutes": 30, "zones": {}}
    st.attrs[g["PREVISIONS_METEO"]] = {}
    for zone, config in g["ZONES"].items():
        st.values[config["sonde"]] = "19.0"
        st.values[config["humidite"]] = "50"


def jouer(maison, debut, jours, exterieur_de, perturbations=None, absent=True):
    """Simule minute par minute ; le module passe toutes les 5 min, la sonde relève toutes les 15 min."""
    perturbations = perturbations or {}
    duree = int(jours * 24 * 60)
    for minute in range(duree):
        moment = debut + real_dt.timedelta(minutes=minute)
        ext = exterieur_de(moment)
        cible = cible_a(moment)
        if minute % 5 == 0:
            # thermostat du « régulateur actuel »
            if maison.u and maison.t >= cible - 0.2:
                maison.u = 0
            elif not maison.u and maison.t < cible - 0.4:
                maison.u = 1
        maison.avancer(1, ext)
        if minute % 15 == 0:
            st.values[SONDE] = "%.2f" % maison.releve()
            st.maj[SONDE] = moment
            sursaut = perturbations.get(moment.strftime("%m-%d %H:%M"))
            if sursaut:
                maison.t += sursaut
        if minute % 60 == 0:
            poser_previsions(moment, exterieur_de)
        if minute % 5 == 0:
            Clock.t = moment
            fenetre = "ouverte" if perturbations.get("fenetre_" + moment.strftime("%m-%d %H")) else "non"
            poser_regulateur(maison, cible, ext, fenetre, absent)
            g["executer"](moment)


preparer()
maison = Maison()
debut = real_dt.datetime(2055, 1, 4, 0, 0, tzinfo=TZ)


def doux(moment):
    return 10.0 + 3.0 * math.sin((moment.hour - 9) / 24.0 * 2 * math.pi)


print("APPRENTISSAGE : 10 jours de chauffe, extérieur 7 à 13 °C")
chrono = time.time()
# Jour 3 : fenêtre ouverte le soir ; jour 5 : cuisson (+0,6 °C en 15 min) après l'arrêt du soir
perturbations = {"fenetre_01-06 18": True, "fenetre_01-06 19": True, "01-08 22:45": 0.6}
jouer(maison, debut, 6, doux, perturbations)
etat = st.attrs[g["ETAT"]]["pieces"][PV]
print("   après 6 jours : jours d'absence %s | prêt %s | raisons %s"
      % (st.attrs[g["ETAT"]]["jours_absence_appris"], etat["pret_a_prendre_la_main"], etat["raisons"][:2]))
check(etat["pret_a_prendre_la_main"] is False and any("jour(s) sur 7" in r for r in etat["raisons"]),
      "moins de 7 jours d'apprentissage : pas de prise de main, quelle que soit la précision")
jouer(maison, debut + real_dt.timedelta(days=6), 4, doux)
duree = time.time() - chrono
memoire = st.attrs[g["MEMOIRE"]]
m = memoire["pieces"][PV]
etat = st.attrs[g["ETAT"]]["pieces"][PV]
print("   appris : Q %s °C/h (vrai %s) | τ %s h (vrai %s) | eau %s min (vrai %s) | netteté %s | cycles %s"
      % (etat.get("puissance_dalle_c_h"), VRAI["Q"], etat.get("temps_charge_dalle_h"), VRAI["tau"],
         etat.get("delai_eau_min"), VRAI["theta_min"], etat.get("nettete"), etat["cycles_appris"]))
check(abs(etat["puissance_dalle_c_h"] - VRAI["Q"]) <= 0.2, "puissance de la dalle retrouvée (à un pas de grille près)")
check(abs(etat["temps_charge_dalle_h"] - VRAI["tau"]) <= 1.0, "temps de charge de la dalle retrouvé")
check(etat["delai_eau_min"] == VRAI["theta_min"], "délai d'arrivée de l'eau chaude retrouvé (30 min)")
ecartes = [c for c in m["comparaisons"] if c.get("ecarte")]
print("   cycles écartés :", [(c["debut"][5:16], c["ecarte"]) for c in ecartes])
check(any(c["ecarte"] == "fenetre_ouverte" and c["debut"][5:10] == "01-06" for c in ecartes), "fenêtre ouverte : cycle écarté")
check(any(c.get("tronque") == "montee_rapide" and c["debut"][5:10] == "01-08" and not c.get("ecarte") for c in m["comparaisons"]),
      "cuisson après l'arrêt (+0,6 °C en 15 min) : cycle tronqué à ce relevé et appris jusque-là, plus écarté en entier")
print("   écarts moyens (10 derniers cycles) :", etat["ecarts_moyens"])
for c in m["comparaisons"][-4:]:
    print("     %s arrivée réelle %s min : écart dalle %s / ancien %s | pic %s : écart dalle %s / ancien %s"
          % (c["debut"][5:16], c.get("arrivee_reelle_min"), c.get("arrivee_ecart_dalle"), c.get("arrivee_ecart_ancien"),
             c.get("pic_reel"), c.get("pic_ecart_dalle"), c.get("pic_ecart_ancien")))
moy = etat["ecarts_moyens"]
check(moy["arrivee_ecart_dalle"] is not None and moy["arrivee_ecart_dalle"] < moy["arrivee_ecart_ancien"],
      "arrivée : le modèle air + dalle est plus précis que vitesse constante + retard")
check(moy["pic_ecart_dalle"] is not None and moy["pic_ecart_dalle"] < moy["pic_ecart_ancien"],
      "pic après l'arrêt : plus précis que « arrêt anticipé = dérive »")
print("   évolution libre à 3 h :", etat["ecarts_libres_3h"])
check(etat["ecarts_libres_3h"].get("n", 0) > 10 and etat["ecarts_libres_3h"]["dalle"] < etat["ecarts_libres_3h"]["ancien"],
      "évolution libre à 3 h (dérive comprise) : plus juste que le modèle actuel")
print("   10 jours : prêt %s | raisons %s | jours d'absence %s" % (etat["pret_a_prendre_la_main"], etat["raisons"],
                                                                st.attrs[g["ETAT"]]["jours_absence_appris"]))
check(etat["pret_a_prendre_la_main"] is True, "7 jours d'apprentissage et plus précis : prêt à prendre la main")
check(etat.get("pic_si_arret_maintenant") is not None, "pic prévu si la chauffe s'arrêtait maintenant : publié")

# --- Extrapolation au froid : appris entre 7 et 13 °C, essai à 0 °C
print("\nEXTRAPOLATION AU FROID (appris entre 7 et 13 °C, réduit à 17 °C) : 4 °C dehors, réduit à 19,5 °C")
avant = len(m["comparaisons"])
REDUIT["valeur"] = 19.5
jouer(maison, debut + real_dt.timedelta(days=10), 3, lambda moment: 4.0)
REDUIT["valeur"] = 17.0
debut_froid = (debut + real_dt.timedelta(days=10)).isoformat()
toutes = [c for c in st.attrs[g["MEMOIRE"]]["pieces"][PV]["comparaisons"] if c["debut"] >= debut_froid]
print("     cycles du froid :", [(c["debut"][5:16], c.get("ecarte") or "noté", c.get("arrivee_reelle_min")) for c in toutes])
nouvelles = [c for c in toutes if not c.get("ecarte")]
for c in nouvelles:
    print("     %s ext %s : arrivée écart dalle %s / ancien %s min | pic écart dalle %s / ancien %s"
          % (c["debut"][5:16], c.get("exterieur_moyen"), c.get("arrivee_ecart_dalle"), c.get("arrivee_ecart_ancien"),
             c.get("pic_ecart_dalle"), c.get("pic_ecart_ancien")))
arrivees = [abs(c["arrivee_ecart_dalle"]) for c in nouvelles if c.get("arrivee_ecart_dalle") is not None]
pics = [abs(c["pic_ecart_dalle"]) for c in nouvelles if c.get("pic_ecart_dalle") is not None]
check(arrivees and max(arrivees) <= 15, "à 4 °C, arrivée prévue à ± 15 min sans avoir jamais vu ce froid")
check(pics and max(pics) <= 0.1, "à 4 °C, pic prévu à ± 0,1 °C")

# --- Humidité, troncature, recommandation, critère, arrivée conservée
print("\nLOT F : HUMIDITÉ ET TRONCATURE")
HUM = g["ZONES"][PV]["humidite"]
T0 = real_dt.datetime(2055, 3, 1, 12, 0, tzinfo=TZ)
mh = {}
st.values[HUM] = "50.0"; st.maj[HUM] = T0
check(g["perturbe"](PV, mh, {"fenetre": "non"}, None, False, T0, 0) is None, "premier relevé d'humidité : rien")
st.values[HUM] = "50.7"; st.maj[HUM] = T0 + real_dt.timedelta(minutes=15)
resultats = [g["perturbe"](PV, mh, {"fenetre": "non"}, None, False, T0 + real_dt.timedelta(minutes=15 + 5 * i), 0) for i in range(3)]
check(resultats == [None, None, None], "+ 0,7 point entre deux relevés espacés de 15 min, vu sur 3 passages de 5 min : pas de perturbation")
st.values[HUM] = "53.7"; st.maj[HUM] = T0 + real_dt.timedelta(minutes=30)
resultats = [g["perturbe"](PV, mh, {"fenetre": "non"}, None, False, T0 + real_dt.timedelta(minutes=30 + 5 * i), 0) for i in range(3)]
check(resultats == ["humidite_rapide", None, None], "+ 3 points en 15 min : « humidité rapide » une seule fois, au passage du nouveau relevé")


def jouer_hum(maison, debut, jours, exterieur_de, hum_pts):
    """Comme jouer(), avec un capteur d'humidité qui relève toutes les 15 min (hum_pts : « mm-jj hh:mm » → valeur)."""
    courante = 50.0
    for minute in range(int(jours * 24 * 60)):
        moment = debut + real_dt.timedelta(minutes=minute)
        ext = exterieur_de(moment)
        cible = cible_a(moment)
        if minute % 5 == 0:
            if maison.u and maison.t >= cible - 0.2:
                maison.u = 0
            elif not maison.u and maison.t < cible - 0.4:
                maison.u = 1
        maison.avancer(1, ext)
        if minute % 15 == 0:
            st.values[SONDE] = "%.2f" % maison.releve()
            st.maj[SONDE] = moment
            courante = hum_pts.get(moment.strftime("%m-%d %H:%M"), courante)
            st.values[HUM] = str(courante)
            st.maj[HUM] = moment
        if minute % 60 == 0:
            poser_previsions(moment, exterieur_de)
        if minute % 5 == 0:
            Clock.t = moment
            poser_regulateur(maison, cible, ext, "non", True)
            g["executer"](moment)


debut_t = debut + real_dt.timedelta(days=13)
# jour 1 : vapeur 15 min après le début de la chauffe du soir (cycle tronqué trop tôt) ; jour 2 : vapeur à 19:15, 2 h après
hum_pts = {"01-18 17:15": 58.0, "01-18 17:30": 50.0, "01-19 19:15": 58.0, "01-19 19:30": 50.0}
jouer_hum(maison, debut_t, 4, doux, hum_pts)
comp = st.attrs[g["MEMOIRE"]]["pieces"][PV]["comparaisons"]
tr = [c for c in comp if c.get("tronque") == "humidite_rapide"]
print("     cycles tronqués :", [(c["debut"][5:16], c.get("ecarte") or "appris", c.get("n")) for c in tr])
check(any(c["debut"][5:10] == "01-18" and c.get("ecarte") == "tronque_trop_tot" for c in tr), "vapeur 15 min après le début de la chauffe : cycle écarté (tronque_trop_tot)")
check(any(c["debut"][5:10] == "01-19" and not c.get("ecarte") and c.get("appris") for c in tr),
      "vapeur 2 h après le début de la chauffe : cycle tronqué et appris jusque-là")
check(not any(c.get("ecarte") == "humidite_rapide" for c in comp if c["debut"] >= debut_t.isoformat()), "plus aucun cycle écarté en entier pour la vapeur")

print("\nLOT F : RECOMMANDATION, CRITÈRE, ARRIVÉE CONSERVÉE")
mp_f = st.attrs[g["MEMOIRE"]]["pieces"][PV]
indice_f = g["meilleur"](mp_f)[0]
t_reco = real_dt.datetime(2055, 3, 2, 3, 0, tzinfo=TZ)
st.attrs[g["PREVISIONS_METEO"]] = {}
evenement = t_reco + real_dt.timedelta(hours=9)
zr_f = {"prochaine_relance": {"debut_evenement": evenement.isoformat(), "cible": 20.5, "cible_prechauffe": 19.7}, "arret_avant_cible": 0.2}
m_vierge = dict(mp_f)
m_vierge["x"] = [0.0] * len(g["CANDIDATS"])
m_vierge["u"] = [0] * 13
reco = g["recommander"](PV, m_vierge, indice_f, zr_f, 17.0, K, APPORTS, 0.0, 10.0, t_reco)
print("     recommandation :", reco)
seuil_f = 19.7 - 0.25
maison_f = Maison(17.0)
minutes_reelles = 0
while maison_f.t < seuil_f and minutes_reelles < 1800:
    maison_f.u = 1
    maison_f.avancer(1, 10.0)
    minutes_reelles += 1
check(reco is not None and abs(reco["duree_montee_min"] - minutes_reelles) <= 15,
      "durée de montée simulée (%s min) à 15 min près de la maison réelle (%d min)" % (reco and reco["duree_montee_min"], minutes_reelles))
arrivee_reelle = g["parse_time"](reco["demarrage"]) + real_dt.timedelta(minutes=minutes_reelles)
avance = (evenement - arrivee_reelle).total_seconds() / 60.0
check(5 <= avance <= 35, "démarrage recommandé : seuil atteint %.0f min avant la période (marge 20 min)" % avance)
zr_chaud = {"prochaine_relance": zr_f["prochaine_relance"], "arret_avant_cible": 0.2}
reco2 = g["recommander"](PV, m_vierge, indice_f, zr_chaud, 20.0, K, APPORTS, 0.0, 10.0, t_reco)
check(reco2["demarrage"] == evenement.isoformat() and reco2["duree_montee_min"] == 0, "pièce déjà au-dessus du seuil : démarrage = début de la période")
check(g["recommander"](PV, m_vierge, indice_f, {"prochaine_relance": None}, 17.0, K, APPORTS, 0.0, 10.0, t_reco) is None, "aucune période annoncée : pas de recommandation")


def comp_f(d, a, pic=None):
    c = {"debut": "x", "arrivee_ecart_dalle": d, "arrivee_ecart_ancien": a}
    if pic is not None:
        c["pic_ecart_dalle"] = pic
    return c


ok_f, rais_f, moy_f, n_f = g["critere"]({"comparaisons": [comp_f(10, 40), comp_f(-20, -50), comp_f(30, 60)]}, 21)
check(ok_f and n_f == 3 and moy_f["arrivee_mediane_dalle"] == 20.0 and moy_f["arrivee_mediane_ancien"] == 50.0, "3 arrivées à 10, 20, 30 min contre 40, 50, 60 : prêt")
check(not g["critere"]({"comparaisons": [comp_f(60, 70), comp_f(60, 70), comp_f(60, 70)]}, 21)[0], "médiane de 60 min : pas prêt")
ok_f, rais_f, _, _ = g["critere"]({"comparaisons": [comp_f(10, 40), comp_f(20, 50)]}, 21)
check(not ok_f and "2 arrivée(s) comparée(s) sur 3" in rais_f[0], "2 arrivées comparées : pas prêt (%s)" % rais_f)
check(g["critere"]({"comparaisons": [comp_f(10, 40, 1.0), comp_f(20, 50, -1.0), comp_f(30, 60, 2.0)]}, 21)[0], "un pic faux de 1 à 2 °C ne change rien")
check(not g["critere"]({"comparaisons": [comp_f(30, 10), comp_f(30, 10), comp_f(30, 10)]}, 21)[0], "moins précis que le modèle actuel : pas prêt")
check(not g["critere"]({"comparaisons": [comp_f(10, 40), comp_f(20, 50), comp_f(30, 60)]}, 3)[0], "moins de 7 jours d'apprentissage : pas prêt")
cycle_f = {"arrivee": {"debut": t_reco.isoformat(), "seuil": 19.4, "t_debut": 17.0, "reelle_min": 90}}
g["demarrer_arrivee"](PV, mp_f, cycle_f, {"cible_optimisee": 20.5, "arret_avant_cible": 0.2}, 18.0, K, APPORTS, 0.0, 10.0, t_reco)
check(cycle_f["arrivee"]["reelle_min"] == 90 and cycle_f["arrivee"]["seuil"] == 19.4 and cycle_f["cible"] == 20.5,
      "arrivée déjà mesurée : conservée quand la cible remonte")
print()

# --- Redémarrage : mémoire récente gardée ; mémoire ancienne → état de dalle remis à zéro, 6 h d'initialisation
print("\nREDÉMARRAGE")
x_avant = list(st.attrs[g["MEMOIRE"]]["pieces"][PV]["x"])
fin_essai = real_dt.datetime.fromisoformat(st.attrs[g["MEMOIRE"]]["maj"])
Clock.t = fin_essai + real_dt.timedelta(minutes=5)
g["modele_dalle_demarrage"]()
check(st.attrs[g["MEMOIRE"]]["pieces"][PV]["x"] == x_avant, "rechargement de pyscript (mémoire récente) : état de la dalle conservé")
Clock.t = fin_essai + real_dt.timedelta(hours=2)
g["modele_dalle_demarrage"]()
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
check(max(mp["x"]) == 0.0 and mp["cycle"] is None, "après 2 h d'arrêt de HA : état de la dalle inconnu, remis à zéro")
check(st.attrs[g["MEMOIRE"]]["pieces"][PV]["poids"] > 5, "apprentissage (cycles notés) conservé")


def passage(moment, chauffe):
    Clock.t = moment
    maison.u = 1 if chauffe else 0
    poser_regulateur(maison, 20.5, 8.0, absent=False)
    st.values[SONDE] = "%.2f" % maison.releve()
    st.maj[SONDE] = moment
    g["executer"](moment)


# Chauffe 2 h avant l'arrêt de HA : dalle encore chaude, état inconnu → pas de cycle pendant 6 h.
reprise = fin_essai + real_dt.timedelta(hours=2, minutes=5)
st.attrs[g["MEMOIRE"]]["pieces"][PV]["derniere_chauffe"] = fin_essai.isoformat()
passage(reprise, True)
passage(reprise + real_dt.timedelta(minutes=5), True)
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
check(mp["cycle"] is None and not mp["vide_au_demarrage"], "chauffe récente avant l'arrêt : pas de cycle noté avant 6 h")
# Arrêt de HA après 3 jours sans chauffe → dalle vide, état connu : la première remontée est notée tout de suite.
redemarrage = reprise + real_dt.timedelta(days=3)
st.attrs[g["MEMOIRE"]]["maj"] = (redemarrage - real_dt.timedelta(hours=1)).isoformat()
Clock.t = redemarrage
g["modele_dalle_demarrage"]()
passage(redemarrage + real_dt.timedelta(minutes=5), False)
passage(redemarrage + real_dt.timedelta(minutes=10), True)
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
check(mp["vide_au_demarrage"] and mp["cycle"] is not None,
      "3 jours sans chauffe avant le redémarrage : dalle vide, cycle noté dès la première chauffe")
autre = st.attrs[g["MEMOIRE"]]["pieces"]["cuisine"]
check(autre["vide_au_demarrage"], "pièce jamais chauffée depuis l'installation du module : dalle vide aussi")

# --- Contrôle du pilotage : l'eau ne compte que si une tête de la pièce confirme son ouverture.
#     Sans ce contrôle, une zone dont la tête reste fermée (HA affichant 30 °C) serait comptée chauffée.
print("\nCONTRÔLE DU PILOTAGE")
check(g["eau_vers_piece"]({"vanne_ouverte": True}) is True, "régulateur sans état de l'eau : comme avant")
check(g["eau_vers_piece"]({"eau": "confirmee"}) and g["eau_vers_piece"]({"eau": "en_attente"})
      and not g["eau_vers_piece"]({"eau": "non_confirmee"}) and not g["eau_vers_piece"]({"eau": "fermee"}),
      "eau comptée si la tête confirme (ou commande de moins de 3 min)")


def passage_eau(moment, eau, journal=None):
    Clock.t = moment
    maison.u = 1
    poser_regulateur(maison, 20.5, 8.0, absent=False)
    st.attrs[g["REGULATEUR"]]["zones"][PV]["eau"] = eau
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"journal": journal or []}
    st.values[SONDE] = "%.2f" % maison.releve()
    st.maj[SONDE] = moment
    g["executer"](moment)
    return st.attrs[g["MEMOIRE"]]["pieces"][PV]


soir = redemarrage + real_dt.timedelta(hours=8)
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
mp["cycle"] = None
mp["vide_au_demarrage"] = True
passage(soir - real_dt.timedelta(minutes=5), False)
mp = passage_eau(soir, "non_confirmee")
check(mp["u"][-1] == 0 and mp["cycle"] is None, "vanne commandée, relais en marche, tête au repos : pas d'eau, pas de cycle")
mp = passage_eau(soir + real_dt.timedelta(minutes=5), "confirmee")
check(mp["u"][-1] == 1 and mp["cycle"] is not None and not mp["cycle"].get("perturbe"),
      "tête confirmée : eau comptée, cycle ouvert")
mp = passage_eau(soir + real_dt.timedelta(minutes=10), "non_confirmee")
check(mp["cycle"].get("perturbe") == "tete_ne_suit_pas", "tête qui ne suit plus pendant le cycle : cycle écarté")
# Cycle ouvert sans eau publiée : écarté si le régulateur a signalé la tête pendant le cycle.
mp["cycle"] = None
mp = passage_eau(soir + real_dt.timedelta(minutes=15), "confirmee")
debut_cycle = mp["cycle"]["debut"]
signal = [{"heure": (soir + real_dt.timedelta(minutes=17)).isoformat(), "zone": PV, "evenement": "TETE_NE_SUIT_PAS",
           "detail": "commandée ouverte mais rapporte repos"}]
ancien = [{"heure": (soir - real_dt.timedelta(hours=2)).isoformat(), "zone": PV, "evenement": "TETE_NE_SUIT_PAS",
           "detail": "commandée fermée mais rapporte chauffe"}]
mp = passage_eau(soir + real_dt.timedelta(minutes=20), "confirmee", ancien)
check(not mp["cycle"].get("perturbe"), "tête signalée avant le début du cycle : sans effet")
mp = passage_eau(soir + real_dt.timedelta(minutes=25), "confirmee", ancien + signal)
check(mp["cycle"].get("perturbe") == "tete_ne_suit_pas" and mp["cycle"]["debut"] == debut_cycle,
      "tête signalée par le régulateur pendant le cycle : cycle écarté")
st.attrs[g["REGULATEUR_MEMOIRE"]] = {}

# --- Défaut de chauffe : le modèle n'apprend pas pendant une pause ni pendant un défaut vu
#     par le régulateur ; un défaut repéré après coup s'écarte avec le service (cycles appris depuis une date).
print("\nDÉFAUT DE CHAUFFE")
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
check(len(mp.get("cycles_appris", [])) == g["CYCLES_APPRIS_GARDES"]
      and len(mp["cycles_appris"][-1]["contribution"]) == len(g["CANDIDATS"]),
      "contribution des 4 derniers cycles appris gardée")
mp["cycle"] = None
mp["vide_au_demarrage"] = True
nuit = soir + real_dt.timedelta(hours=6)
st.values[g["PERTURBATION"]] = "on"
mp = passage_eau(nuit, "confirmee")
check(mp["cycle"] is not None and mp["cycle"].get("perturbe") == "apprentissage_en_pause"
      and st.attrs[g["ETAT"]]["apprentissage"].startswith("en pause"),
      "pause de l'apprentissage (panne) : cycle ouvert mais écarté d'avance, état publié « en pause »")
st.values[g["PERTURBATION"]] = "off"
st.attrs[g["LEARNING_GUARD"]] = {"cooldown_until": (nuit + real_dt.timedelta(minutes=60)).isoformat()}
mp["cycle"] = None
mp = passage_eau(nuit + real_dt.timedelta(minutes=5), "confirmee")
check(mp["cycle"].get("perturbe") == "stabilisation_apres_pause", "60 min de stabilisation après la pause : écarté aussi")
st.attrs[g["LEARNING_GUARD"]] = {"cooldown_until": None}
mp["cycle"] = None
mp = passage_eau(nuit + real_dt.timedelta(minutes=70), "confirmee")
check(not mp["cycle"].get("perturbe") and st.attrs[g["ETAT"]]["apprentissage"].startswith("actif"),
      "pause terminée : cycle appris normalement")
sans_effet = [{"heure": (nuit + real_dt.timedelta(minutes=72)).isoformat(), "zone": "chaudiere",
               "evenement": "CHAUFFE_SANS_EFFET", "detail": "3.0 h de chauffe pour 0.0 °C de gain"}]
mp = passage_eau(nuit + real_dt.timedelta(minutes=75), "confirmee", sans_effet)
check(mp["cycle"].get("perturbe") == "defaut_chauffe", "chauffe sans effet signalée par le régulateur : cycle écarté")
check(g["defaut_regulateur"](None, {"regulateur": {"verrou_chauffe": True}}) == "defaut_chauffe"
      and g["defaut_regulateur"](None, {"regulateur": {"relais_raison": "Pause de sécurité après une chauffe sans effet"}}) == "defaut_chauffe"
      and g["defaut_regulateur"](nuit.isoformat(), {"regulateur": {}, "journal_regulateur": []}) is None,
      "verrou ou pause de sécurité : défaut ; rien de signalé : pas de défaut")
st.values[g["LEARNING_ENABLE"]] = "off"
check(g["apprentissage_bloque"](nuit) == "apprentissage_desactive", "apprentissage désactivé : bloqué aussi")
st.values[g["LEARNING_ENABLE"]] = "on"
mp["cycle"] = None

# Tri après coup : les 2 derniers cycles appris retirés un à un, l'apprentissage d'avant est gardé.
memoire_t = json.loads(json.dumps(st.attrs[g["MEMOIRE"]]))
m_t = memoire_t["pieces"][PV]
appris_t = [c for c in m_t["comparaisons"] if not c.get("ecarte") and c.get("appris") is not None]
depuis_t = g["parse_time"](appris_t[-2]["fin"])
poids_avant, meilleur_avant = m_t["poids"], g["meilleur"](m_t)[0]
derniere_t = g["parse_time"](m_t["derniere_maj"])
attendu = sum(0.5 ** (((derniere_t - g["parse_time"](c["fin"])).total_seconds() / 86400.0) / g["DEMI_VIE_JOURS"])
              for c in appris_t[-2:])
bilan = g["ecarter_cycles"](memoire_t, depuis_t, "defaut_chauffe", nuit)
print("   tri depuis %s : %s" % (depuis_t.isoformat()[5:16], bilan[PV]))
check("2 cycle(s) retiré(s)" in bilan[PV] and abs((poids_avant - m_t["poids"]) - attendu) < 1e-6,
      "2 cycles retirés : poids diminué de leur part exacte (%.3f)" % attendu)
check(g["meilleur"](m_t)[0] == meilleur_avant, "la dalle apprise avant le défaut reste la même")
check(all(c.get("ecarte") == "defaut_chauffe" for c in m_t["comparaisons"] if c.get("fin") in [x["fin"] for x in appris_t[-2:]])
      and len(m_t["cycles_appris"]) == 2, "cycles marqués « écartés » dans l'historique (rien d'effacé)")
check(bilan["cuisine"] == "rien à écarter", "pièce sans cycle appris : rien à écarter")
memoire_i = json.loads(json.dumps(st.attrs[g["MEMOIRE"]]))
bilan_i = g["ecarter_cycles"](memoire_i, g["parse_time"](appris_t[0]["fin"]), "defaut_chauffe", nuit)
check(bilan_i[PV].startswith("impossible") and memoire_i["pieces"][PV]["poids"] == st.attrs[g["MEMOIRE"]]["pieces"][PV]["poids"],
      "cycles trop anciens pour être retirés un à un : rien de changé (%s)" % bilan_i[PV])
# Panne : tous les cycles appris d'une pièce sont pendant la panne → apprentissage remis à zéro.
memoire_z = json.loads(json.dumps(st.attrs[g["MEMOIRE"]]))
m_z = memoire_z["pieces"][PV]
fin1, fin2 = (nuit - real_dt.timedelta(days=3)).isoformat(), (nuit - real_dt.timedelta(days=1)).isoformat()
m_z["comparaisons"] = [{"debut": fin1, "fin": fin1, "n": 8, "appris": [0.3, 0.25, 0]},
                       {"debut": fin2, "fin": fin2, "n": 50, "appris": [0.6, 1.5, 0]},
                       {"debut": fin2, "fin": fin2, "n": 5, "ecarte": "humidite_rapide"}]
m_z["cycles_appris"] = []
m_z["derniere_maj"] = fin2
m_z["poids"] = 0.5 ** (2.0 / g["DEMI_VIE_JOURS"]) + 1.0
bilan_z = g["ecarter_cycles"](memoire_z, nuit - real_dt.timedelta(days=4), "defaut_chauffe", nuit)
check(bilan_z[PV].startswith("apprentissage remis à zéro") and m_z["poids"] == 0.0 and max(m_z["cout_total"]) == 0.0
      and g["meilleur"](m_z)[0] is None, "tous les cycles pendant la panne : apprentissage remis à zéro (%s)" % bilan_z[PV])
check([c.get("ecarte") for c in m_z["comparaisons"]] == ["defaut_chauffe", "defaut_chauffe", "humidite_rapide"],
      "comparaisons gardées, marquées écartées")
check(memoire_z["dernier_tri"]["raison"] == "defaut_chauffe", "tri noté dans la mémoire")

# --- Piles et variations brusques : mesures mises de côté par le régulateur
print("\nPILES ET VARIATIONS BRUSQUES")


def passage_ecart(moment, ecartee=None, brute=None, maj=None, source="sonde"):
    """Un passage avec la décision du régulateur sur la mesure de la pièce de vie (mesure_ecartee)."""
    Clock.t = moment
    maison.u = 1
    poser_regulateur(maison, 20.5, 8.0, absent=False)
    st.attrs[g["REGULATEUR"]]["zones"][PV]["eau"] = "confirmee"
    st.attrs[g["REGULATEUR"]]["zones"][PV]["mesure_ecartee"] = ecartee
    st.attrs[g["REGULATEUR"]]["zones"][PV]["source_temperature"] = source
    st.attrs[g["REGULATEUR"]]["updated_at"] = (maj or moment).isoformat()
    st.values[SONDE] = "%.2f" % (brute if brute is not None else maison.releve())
    st.maj[SONDE] = moment
    g["executer"](moment)
    return st.attrs[g["MEMOIRE"]]["pieces"][PV]


st.attrs[g["REGULATEUR_MEMOIRE"]] = {}
base = soir + real_dt.timedelta(hours=4)
mp = st.attrs[g["MEMOIRE"]]["pieces"][PV]
mp["cycle"] = None
mp["vide_au_demarrage"] = True
passage(base - real_dt.timedelta(minutes=5), False)
mp = passage_ecart(base)
mp = passage_ecart(base + real_dt.timedelta(minutes=5))
check(mp["cycle"] is not None and not mp["cycle"].get("perturbe"), "cycle ouvert, aucune mesure écartée")
n_avant = mp["cycle"]["n"]
# a) Variation brusque en attente : le relevé ne compte pas (traité comme une sonde muette), le cycle reste appris.
mp = passage_ecart(base + real_dt.timedelta(minutes=10), "variation_brusque", brute=mp["releve_precedent"]["t"] + 0.9)
check(mp["cycle"]["n"] == n_avant and not mp["cycle"].get("perturbe"), "variation brusque en attente : relevé non compté, cycle non écarté")
# b) Relevé qui saute avant que le régulateur l'ait jugé (publié il y a 5 min) : mis en attente, revu au passage suivant.
t_b = base + real_dt.timedelta(minutes=15)
retenue = st.attrs[g["REGULATEUR"]]["zones"][PV]["temperature"]
mp = passage_ecart(t_b, None, brute=retenue + 0.9, maj=t_b - real_dt.timedelta(minutes=5))
n_b = mp["cycle"]["n"]
check(mp["cycle"]["n"] == n_avant and mp["dernier_releve"] != t_b.isoformat(), "saut non encore jugé : relevé ni compté ni marqué vu")
# c) Piles : le cycle est écarté en entier (raison « piles »).
mp = passage_ecart(base + real_dt.timedelta(minutes=20), "piles")
check(mp["cycle"].get("perturbe") == "piles", "piles : cycle de chauffe écarté (raison « piles »)")
st.attrs[g["REGULATEUR"]]["zones"][PV].pop("mesure_ecartee", None)
mp["cycle"] = None

# --- Taille et coût
taille_memoire = len(json.dumps(st.attrs[g["MEMOIRE"]]))
taille_etat = len(json.dumps(st.attrs[g["ETAT"]]))
print("\n   mémoire %d octets | état publié %d octets | %.1f s pour 13 jours simulés (%d passages)"
      % (taille_memoire, taille_etat, duree, 13 * 288))
check(taille_etat < 16000, "état publié sous 16 Ko")
check(taille_memoire < 120000, "mémoire de travail raisonnable (non enregistrée par le recorder)")

# --- Grille élargie, apprentissage conservé par valeurs (q, τ, θ)
print("\nLOT K : MIGRATION DE LA GRILLE (210 -> 400 candidats)")
check(len(g["CANDIDATS"]) == 400 and g["GRILLE_THETA"][-1] == 24 and g["GRILLE_TAU"][-1] == 6.0 and g["ARRIVEE_MONTEE_MIN"] == 0.25,
      "grille 10 x 8 x 5, θ jusqu'à 120 min, τ jusqu'à 6 h, montée minimale 0,25 °C")
anciens = g["ANCIENS_CANDIDATS"]
check(len(anciens) == 210, "ancienne grille reconstituée : 210 candidats")
notes = [round(1.0 + 0.01 * i, 6) for i in range(210)]
m_ancien = {"x": [round(0.001 * i, 4) for i in range(210)], "u": [1, 0], "cout_total": list(notes), "poids": 7.5,
            "cycle": {"t_sim": [18.0 + 0.001 * i for i in range(210)], "cout": [0.5 + 0.001 * i for i in range(210)], "n": 3},
            "cycles_appris": [{"debut": "a", "fin": "b", "contribution": [0.1 + 0.001 * i for i in range(210)]}],
            "comparaisons": [{"fin": "b"}], "previsions_libres": [], "ecarts_libres": {}, "derniere_maj": "2054-12-11T10:00:00+01:00"}
memoire_k = {"pieces": {PV: m_ancien}}
m_nouveau = g["memoire_piece"](memoire_k, PV)
check(m_nouveau is m_ancien and len(m_nouveau["x"]) == 400 and len(m_nouveau["cout_total"]) == 400 and m_nouveau["poids"] == 7.5
      and m_nouveau["comparaisons"] == [{"fin": "b"}], "migration : mémoire gardée (poids, comparaisons), listes à 400")
parfait = True
nouveaux = 0
mediane_k = g["mediane_liste"](notes)
for i, (q, tau, theta) in enumerate(g["CANDIDATS"]):
    if [q, tau, theta] in anciens:
        j = anciens.index([q, tau, theta])
        parfait = parfait and m_nouveau["cout_total"][i] == notes[j] and m_nouveau["x"][i] == round(0.001 * j, 4)
    else:
        nouveaux += 1
        parfait = parfait and abs(m_nouveau["cout_total"][i] - mediane_k) < 1e-9
check(parfait and nouveaux == 190, "les 210 candidats existants gardent note et état, les 190 nouveaux démarrent à la note médiane (%d nouveaux)" % nouveaux)
check(len(m_nouveau["cycle"]["t_sim"]) == 400 and len(m_nouveau["cycle"]["cout"]) == 400
      and len(m_nouveau["cycles_appris"][0]["contribution"]) == 400, "cycle en cours et contributions des cycles gardés migrés (400)")
indice_k, _ = g["meilleur"](m_nouveau)
check(g["CANDIDATS"][indice_k] == anciens[0], "le meilleur reste un candidat de l'ancienne grille (les nouveaux n'ont aucun avantage)")
g["migrer_piece"](m_nouveau)
check(len(m_nouveau["x"]) == 400, "migration idempotente")
# Un redémarrage de HA ne perd pas les notes
memoire_k2 = {"pieces": {PV: {"x": [0.0] * 210, "u": [], "cout_total": list(notes), "poids": 3.0, "cycle": None}}, "maj": "2054-12-11T10:00:00+01:00"}
st.attrs[g["MEMOIRE"]] = memoire_k2
Clock.t = real_dt.datetime(2054, 12, 13, 4, 0, tzinfo=TZ)
g["modele_dalle_demarrage"]()
mk = st.attrs[g["MEMOIRE"]]["pieces"][PV]
check(len(mk["x"]) == 400 and len(mk["cout_total"]) == 400 and mk["cout_total"][0] == notes[0], "démarrage du module : notes migrées avant la remise à zéro de l'état de la dalle")
# Nouveau candidat : θ de 90 min ou τ de 6 h apprenables (un cycle simulé les départage sans erreur d'indice)
check(max(c[2] for c in g["CANDIDATS"]) * g["PAS_MIN"] == 120.0, "délai maximal de l'eau : 120 min")

# ============================================================
# BRANCHEMENT SUR LA FICHE
# ============================================================
print("\nFICHE : ZONES, RELAIS, CONSTANTES, GRILLES")
import copy

check(g["RELAIS"] == "switch.test_chaudiere", "relais lu dans la fiche")
check(sorted(g["ZONES"].keys()) == ["chambre_1", "chambre_2", "cuisine", "piece_de_vie", "salle_de_bain"]
      and g["ZONES"][PV] == {"sonde": "sensor.test_piece_de_vie_temperature", "humidite": "sensor.test_piece_de_vie_humidite"},
      "pièces et sondes lues dans la fiche")
check(st.attrs[g["ETAT"]].get("empreinte_fiche") == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "l'état publie l'empreinte de la fiche")
check(g["GRILLE_Q"][0] == 0.3 and g["FENETRE_APRES_ARRET_MIN"] == 360.0 and g["HORIZON_SIMULATION_H"] == 30.0
      and g["INITIALISATION_MIN"] == 360.0 and g["DALLE_VIDE_H"] == 24.0 and g["MARGE_ARRIVEE_MIN"] == 20.0
      and g["ARRIVEE_ERREUR_MAX_MIN"] == 45.0 and g["VITESSE_MAX_SANS_SOURCE"] == 1.5, "plancher : constantes d'origine")

# Sans capteur d'humidité (options.humidite: false) : aucune lecture, jamais « humidité rapide »
brut_sh = copy.deepcopy(FICHE_BRUTE)
brut_sh["options"]["humidite"] = False
brut_sh["options"]["piece_reference_humidite"] = None
for cle in brut_sh["pieces"]:
    brut_sh["pieces"][cle]["douche"] = False
    brut_sh["pieces"][cle]["occupation_nuit"] = False
st_sh, g_sh = charger_module(brut_sh)
check(g_sh["ZONES"][PV]["humidite"] is None, "options.humidite faux : pas de sonde d'humidité")
check(g_sh["lecture_sonde"](None, Clock.t) == (None, None), "sonde non déclarée : lecture vide sans exception")
m_sh = {}
st_sh.values[g_sh["ZONES"][PV]["sonde"]] = "19.0"
check(g_sh["perturbe"](PV, m_sh, {}, 19.0, False, Clock.t, 0) is None, "sans humidité : aucune perturbation par la vapeur")

# Émetteur radiateurs : grilles, constantes, pas de migration de la mémoire d'un plancher
st_rd, g_rd = charger_module(FICHE_RADIATEURS)
check(len(g_rd["CANDIDATS"]) == 10 * 8 * 6 and g_rd["GRILLE_THETA"] == [0, 1, 2, 3, 4, 6], "radiateurs : grille 10 x 8 x 6")
check(g_rd["FENETRE_APRES_ARRET_MIN"] == 120.0 and g_rd["HORIZON_SIMULATION_H"] == 8.0 and g_rd["INITIALISATION_MIN"] == 120.0
      and g_rd["DALLE_VIDE_H"] == 4.0 and g_rd["RELANCE_CLOT_APRES_MIN"] == 45.0 and g_rd["MARGE_ARRIVEE_MIN"] == 10.0
      and g_rd["ARRIVEE_ERREUR_MAX_MIN"] == 20.0 and g_rd["VITESSE_MAX_SANS_SOURCE"] == 4.0 and g_rd["SAUT_BRUSQUE_C"] == 1.0,
      "radiateurs : constantes de l'émetteur reprises")
check(g_rd["correspondance_grille"]() is None, "radiateurs : aucune correspondance avec l'ancienne grille du plancher")
m_vieux = {"x": [0.0] * 210, "cout_total": [1.0] * 210, "u": []}
check(g_rd["migrer_piece"](m_vieux) is False and len(m_vieux["x"]) == 210, "radiateurs : mémoire de 210 candidats non migrée, sans exception")
memoire_rd = {"pieces": {"sejour": dict(m_vieux)}}
m_rd = g_rd["memoire_piece"](memoire_rd, "sejour")
check(len(m_rd["x"]) == len(g_rd["CANDIDATS"]) and m_rd["poids"] == 0.0, "radiateurs : mémoire d'une autre grille repartie de zéro")
check("sejour" in g_rd["ZONES"] and g_rd["ZONES"]["sejour"]["humidite"] is None, "radiateurs : pièces de la fiche, sans humidité")

# Fiche invalide : rien n'est lu ni écrit
st_inv, g_inv = charger_module(None)
check(bool(g_inv["ERREURS_FICHE"]) and g_inv["ZONES"] == {}, "fiche absente : erreurs relevées, aucune pièce")
g_inv["modele_dalle_demarrage"]()
g_inv["modele_dalle_periodique"]()
g_inv["chauffage_modele_dalle_etat"]()
g_inv["chauffage_modele_dalle_ecarter"](depuis="2055-01-01T00:00:00+01:00")
check(g_inv["ETAT"] in st_inv.attrs and st_inv.attrs[g_inv["ETAT"]] == {} and st_inv.attrs[g_inv["MEMOIRE"]] == {},
      "fiche invalide : aucun passage, rien d'écrit")

# Minuterie interne du relais : son échéance n'est pas un défaut de chauffe (le cycle reste appris)
debut_cycle = "2055-01-04T08:00:00+01:00"
contexte_minuterie = {"journal_regulateur": [{"heure": "2055-01-04T08:30:00+01:00", "zone": "chaudiere", "evenement": "MINUTERIE_ECHUE"}]}
check(g["defaut_regulateur"](debut_cycle, contexte_minuterie) is None, "MINUTERIE_ECHUE dans le journal : pas un défaut de chauffe")
contexte_minuterie["journal_regulateur"].append({"heure": "2055-01-04T08:40:00+01:00", "zone": "chaudiere", "evenement": "CHAUFFE_SANS_EFFET"})
check(g["defaut_regulateur"](debut_cycle, contexte_minuterie) == "defaut_chauffe", "témoin : CHAUFFE_SANS_EFFET reste un défaut")

# Chaudière autonome et tête « consigne » (lot M5)
check(not g["eau_vers_piece"]({"eau": "satisfaite"}), "eau « satisfaite » (tête qui s'est coupée) : pas d'eau chaude reçue par la pièce")
Clock.t = real_dt.datetime(2055, 1, 4, 12, 0, tzinfo=TZ)
st.values["input_boolean.chauffage_apprentissage_perturbe"] = "off"
zone_s = {"vanne_ouverte": True, "eau": "satisfaite", "fenetre": "non"}
check(g["perturbe"](PV, {}, zone_s, None, False, Clock.t, 0, {"relais": True}) is None,
      "eau « satisfaite » : pas une tête douteuse (cycle non écarté)")
check(g["perturbe"](PV, {}, dict(zone_s, eau="non_confirmee"), None, False, Clock.t, 0, {"relais": True}) == "tete_ne_suit_pas",
      "témoin : « non_confirmee » écarte toujours le cycle")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_consigne_autonome.yaml"), encoding="utf-8") as f:
    fiche_aut = yaml.safe_load(f)
st_au, g_au = charger_module(copy.deepcopy(fiche_aut))
check(g_au["COMMANDE"] == "aucune" and g_au["MARCHE"] == "binary_sensor.test_chaudiere_marche", "fiche autonome : commande et capteur de marche lus")
st_au.values[g_au["MARCHE"]] = "on"
check(g_au["chaudiere_demandee"]({"relais_souhaite": True}) is True, "aucune avec capteur : demande et marche allumée")
check(g_au["chaudiere_demandee"]({"relais_souhaite": False}) is False, "aucune : pas de demande, pas de chaleur")
st_au.values[g_au["MARCHE"]] = "off"
check(g_au["chaudiere_demandee"]({"relais_souhaite": True}) is False, "aucune avec capteur : demande mais chaudière à l'arrêt, pas d'eau chaude")
fiche_sans = copy.deepcopy(fiche_aut)
fiche_sans["chaudiere"].pop("marche")
st_sm, g_sm = charger_module(fiche_sans)
check(g_sm["chaudiere_demandee"]({"relais_souhaite": True}) is True and g_sm["chaudiere_demandee"]({}) is False,
      "aucune sans capteur : la demande de chaleur tient lieu de marche")
st.values[g["RELAIS"]] = "on"
check(g["chaudiere_demandee"]({"relais_souhaite": False}) is True, "commande relais : l'état du relais, comme avant")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
