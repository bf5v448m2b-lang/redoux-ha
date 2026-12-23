"""Banc d'essai de l'apprentissage de l'écart tête/pièce (têtes en rôle « consigne », lot M5).

Une tête qui règle sur sa propre mesure s'arrête avant que la pièce atteigne la cible : l'écart « mesure de la tête -
mesure de la pièce » est appris (médiane par cycle de chauffe, puis médiane des derniers cycles) et publié dans l'état
du modèle sous zones.<pièce>.ecart_tetes.<tête> ; le régulateur l'ajoute à la consigne envoyée.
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
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "apprentissage.py")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_consigne_autonome.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=1))
MINUTE = real_dt.timedelta(minutes=1)
DEBUT = real_dt.datetime(2055, 1, 5, 8, 0, tzinfo=TZ)


class Clock:
    t = DEBUT


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Val(str):
    last_updated = None


class State:
    def __init__(self):
        self.values, self.attrs = {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        v = self.values.get(e)
        if v is None:
            return None
        val = Val(v)
        val.last_updated = Clock.t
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
    def info(self, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute, etat=None):
    etat = etat or State()
    etat.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "math": math,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("apprentissage", espace)
    return etat, espace


ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ECHEC ") + msg)
    if not cond:
        ok = False


ZONE, TETE = "bureau", "climate.test_tete_bureau_1"                    # tête sans sonde déportée
ZONE_S, TETE_S = "sejour", "climate.test_tete_sejour_1"               # sonde déportée + interrupteur de choix
ZONE_L, TETE_L = "chambre", "climate.test_tete_chambre_1"             # sonde déportée + liste de choix
CIBLE = 20.0


def neuf():
    """Module neuf, apprentissage autorisé, régulateur en pilotage réel."""
    st, g = charger_module(copy.deepcopy(FICHE_BRUTE))
    st.values.update({"input_boolean.chauffage_learning_enable": "on",
                      "input_boolean.chauffage_apprentissage_perturbe": "off", g["NUAGES"]: "20"})
    st.attrs[g["LEARNING_GUARD"]] = {}
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {}
    Clock.t = DEBUT
    return st, g


def regler(st, g, zone, tete, chauffe=True, temperature=19.8, cible=CIBLE, heating=True, courant=21.3, fenetre="non",
           douche=False, ecartee=None, consigne="auto"):
    if consigne == "auto":                 # par défaut la tête est près de sa consigne (lecture = consigne)
        consigne = courant if courant is not None else CIBLE
    """Publie l'état du régulateur et de la tête pour un passage."""
    zr = {"chauffe": chauffe, "vanne_ouverte": chauffe, "temperature": temperature, "cible_optimisee": cible,
          "eau": "confirmee", "fenetre": fenetre, "douche": douche, "consigne_tete": {tete: consigne}}
    if ecartee:
        zr["mesure_ecartee"] = ecartee
    st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": chauffe, "zones": {zone: zr}}
    st.values[tete] = "heat"
    attrs = {"hvac_action": "heating" if heating else "idle", "target_temp_step": 0.5}
    if courant is not None:
        attrs["current_temperature"] = courant
    st.attrs[tete] = attrs


def passe(st, g, minutes):
    Clock.t = DEBUT + minutes * MINUTE
    g["cycle"](None, None, Clock.t)


def suivi(st, g, zone=ZONE, tete=TETE):
    return st.attrs[g["MEMOIRE"]]["zones"][zone]["ecart_tetes"][tete]


def modele_ecart(st, g, zone=ZONE, tete=TETE):
    return st.attrs[g["MODELE"]]["zones"][zone]["ecart_tetes"][tete]


def echantillons_apres(minutes, **kw):
    """Nombre d'échantillons pris par un passage de chauffe de `minutes` minutes (une tête qui chauffe depuis 0)."""
    st, g = neuf()
    zone, tete = kw.pop("zone", ZONE), kw.pop("tete", TETE)
    avant = kw.pop("avant", None)
    if avant:
        avant(st, g)
    for m in range(0, minutes + 1, 5):
        regler(st, g, zone, tete, **kw)
        if avant:
            avant(st, g)
        passe(st, g, m)
    return len(suivi(st, g, zone, tete)["echantillons"])


# --- Référence : toutes les conditions réunies, des échantillons sont pris
print("CONDITIONS DE REJET D'UN ÉCHANTILLON")
check(g_ok := (echantillons_apres(60) >= 3), "référence : tête qui chauffe depuis 30 min, pièce près de la cible : échantillons pris")
check(echantillons_apres(60, heating=False) == 0, "tête au repos : aucun échantillon")
check(echantillons_apres(25) == 0, "moins de 30 min de chauffe : aucun échantillon")
check(echantillons_apres(60, courant=22.5, consigne=CIBLE) == 0, "lecture de la tête à plus de 1 °C de la consigne envoyée : aucun échantillon")
check(echantillons_apres(60, temperature=18.5, courant=20.4, consigne=CIBLE) >= 3, "pièce loin de la cible mais tête près de sa consigne : échantillons pris")
check(echantillons_apres(60, consigne=None) == 0, "consigne envoyée à la tête inconnue : aucun échantillon")
check(echantillons_apres(60, ecartee="piles") == 0, "mesure de la pièce écartée : aucun échantillon")
check(echantillons_apres(60, fenetre="ouverte") == 0, "fenêtre ouverte : aucun échantillon")
check(echantillons_apres(60, douche=True) == 0, "douche : aucun échantillon")
check(echantillons_apres(60, courant=None) == 0, "mesure de la tête absente : aucun échantillon")
check(echantillons_apres(60, chauffe=False) == 0, "zone qui ne demande pas de chaleur : aucun échantillon")


def sonde_active(st, g):
    """Sonde déportée du séjour : envoi récent et interrupteur sur « externe »."""
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"sondes_deportees": {TETE_S: {"envoyee": (Clock.t - 5 * MINUTE).isoformat()}}}
    st.values["switch.test_tete_sejour_1_sonde_externe"] = "on"


check(echantillons_apres(60, zone=ZONE_S, tete=TETE_S, avant=sonde_active) == 0,
      "sonde déportée active (interrupteur sur externe) : aucun échantillon")


def sonde_secours(st, g):
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"sondes_deportees": {TETE_S: {"envoyee": (Clock.t - 5 * MINUTE).isoformat()}}}
    st.values["switch.test_tete_sejour_1_sonde_externe"] = "off"


check(echantillons_apres(60, zone=ZONE_S, tete=TETE_S, avant=sonde_secours) >= 3,
      "secours « interne » (interrupteur éteint) : la tête règle sur sa mesure, échantillons pris")


def sonde_ancienne(st, g):
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"sondes_deportees": {TETE_S: {"envoyee": (Clock.t - 45 * MINUTE).isoformat()}}}
    st.values["switch.test_tete_sejour_1_sonde_externe"] = "on"


check(echantillons_apres(60, zone=ZONE_S, tete=TETE_S, avant=sonde_ancienne) >= 3,
      "dernier envoi de plus de 2 renouvellements : sonde plus active, échantillons pris")


def liste_externe(st, g):
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"sondes_deportees": {TETE_L: {"envoyee": (Clock.t - 5 * MINUTE).isoformat()}}}
    st.values["select.test_tete_chambre_1_choix_sonde"] = "external"


def liste_interne(st, g):
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"sondes_deportees": {TETE_L: {"envoyee": (Clock.t - 5 * MINUTE).isoformat()}}}
    st.values["select.test_tete_chambre_1_choix_sonde"] = "internal"


check(echantillons_apres(60, zone=ZONE_L, tete=TETE_L, avant=liste_externe) == 0, "choix par liste « externe » : aucun échantillon")
check(echantillons_apres(60, zone=ZONE_L, tete=TETE_L, avant=liste_interne) >= 3, "choix par liste « internal » : échantillons pris")

# Zone en rôle vanne : l'apprentissage de l'écart ne s'applique pas
with open(os.path.join(RACINE, "tests", "fiches", "mixte_relais.yaml"), encoding="utf-8") as f:
    mixte = yaml.safe_load(f)
st_m, g_m = charger_module(mixte)
roles = g_m["ROLES"]
vanne = [z for z in roles if roles[z] == "vanne"][0]
check("consigne" in roles.values() and roles[vanne] == "vanne", "fiche mixte : une pièce consigne et au moins une pièce vanne")

# --- Médiane par cycle, cycles trop courts ignorés
print("\nMÉDIANE PAR CYCLE")


def cycle_de_chauffe(st, g, debut_min, ecarts, zone=ZONE, tete=TETE, temperature=19.8, pas_relatif=0):
    """Un cycle : la tête chauffe depuis `debut_min`, un échantillon par entrée de `ecarts` à partir de 30 min, puis arrêt.
    Renvoie la minute du passage qui conclut le cycle."""
    m = debut_min
    for i in range(6):                                      # 30 min de chauffe sans échantillon (tête pas encore stable)
        regler(st, g, zone, tete, temperature=temperature, courant=temperature + 9.0)
        passe(st, g, m)
        m += 5
    for e in ecarts:
        regler(st, g, zone, tete, temperature=temperature, courant=round(temperature + e, 3))
        passe(st, g, m)
        m += 5
    regler(st, g, zone, tete, temperature=temperature, heating=False, courant=temperature + 1.0)
    passe(st, g, m)
    return m + 30


st, g = neuf()
fin = cycle_de_chauffe(st, g, 0, [1.0, 2.0, 3.0, 1.0, 1.5])
s = suivi(st, g)
check(s["cycles"] == [1.5], "médiane des échantillons d'un cycle (1, 2, 3, 1, 1.5 -> 1.5) : %s" % s["cycles"])
fin = cycle_de_chauffe(st, g, fin, [4.0, 4.0])
check(suivi(st, g)["cycles"] == [1.5], "cycle de moins de 3 échantillons : ignoré")
check(suivi(st, g)["echantillons"] == [], "échantillons d'un cycle ignoré : remis à zéro")

# --- Avant 3 cycles : 0, source « defaut » ; puis écart appris
print("\nCYCLES, ÉCART APPRIS ET APPLIQUÉ")
check(modele_ecart(st, g)["applique"] == 0.0 and modele_ecart(st, g)["source"] == "defaut" and modele_ecart(st, g)["cycles"] == 1,
      "1 cycle : écart appliqué 0, source « defaut »")
fin = cycle_de_chauffe(st, g, fin, [1.5, 1.5, 1.5])
check(modele_ecart(st, g)["source"] == "defaut" and modele_ecart(st, g)["applique"] == 0.0, "2 cycles : toujours 0 (source « defaut »)")
fin = cycle_de_chauffe(st, g, fin, [1.5, 1.5, 1.5])
me = modele_ecart(st, g)
check(me["cycles"] == 3 and me["source"] == "apprise" and me["appris"] == 1.5 and me["applique"] == 1.5,
      "3 cycles : écart appris et appliqué 1,5 (%s)" % me)
check(set(me.keys()) == {"appris", "applique", "cycles", "source", "maj"}, "publication : appris, applique, cycles, source, maj")

# --- Médiane des 10 derniers cycles
st, g = neuf()
fin = 0
valeurs = [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4]
for v in valeurs:
    fin = cycle_de_chauffe(st, g, fin, [v, v, v])
s = suivi(st, g)
check(len(s["cycles"]) == 10 and s["cycles"][0] == 0.6 and s["cycles"][-1] == 2.4, "seuls les 10 derniers cycles sont gardés")
check(s["appris"] == 1.5, "écart appris = médiane des 10 derniers cycles (1,5) : %s" % s["appris"])

# --- Bornes : 0 et 3 °C
st, g = neuf()
fin = 0
for _ in range(3):
    fin = cycle_de_chauffe(st, g, fin, [5.0, 5.0, 5.0])
check(modele_ecart(st, g)["applique"] == 3.0 and modele_ecart(st, g)["appris"] == 5.0, "écart de 5 °C : appliqué plafonné à 3 °C, appris conservé")
st, g = neuf()
fin = 0
for _ in range(3):
    fin = cycle_de_chauffe(st, g, fin, [-1.0, -1.0, -1.0])
check(modele_ecart(st, g)["applique"] == 0.0 and modele_ecart(st, g)["source"] == "apprise",
      "écart négatif : appliqué 0 (jamais une consigne abaissée)")

# --- Arrondi au pas de la tête
st, g = neuf()
fin = 0
for _ in range(3):
    fin = cycle_de_chauffe(st, g, fin, [1.3, 1.3, 1.3])
check(modele_ecart(st, g)["applique"] == 1.5 and modele_ecart(st, g)["appris"] == 1.3, "écart appliqué arrondi au pas de 0,5 de la tête (1,3 -> 1,5)")

# --- Variation limitée à 0,5 °C par jour
print("\nVARIATION JOURNALIÈRE")
st, g = neuf()
Clock.t = DEBUT
suivi_essai = {"cycles": [3.0, 3.0, 3.0], "applique": 1.0, "applique_le": (DEBUT - 60 * MINUTE).isoformat()}
g["actualiser_ecart_applique"](suivi_essai, 0.5, DEBUT)
check(suivi_essai["applique"] == 1.0, "modifié il y a 1 h : écart appliqué conservé")
suivi_essai["applique_le"] = (DEBUT - 25 * 60 * MINUTE).isoformat()
g["actualiser_ecart_applique"](suivi_essai, 0.5, DEBUT)
check(suivi_essai["applique"] == 1.5, "24 h plus tard : +0,5 au plus (1,0 -> 1,5 pour une visée à 3,0)")
g["actualiser_ecart_applique"](suivi_essai, 0.5, DEBUT + 60 * MINUTE)
check(suivi_essai["applique"] == 1.5, "dans la journée : plus de changement")
suivi_essai["cycles"] = [0.0, 0.0, 0.0]
g["actualiser_ecart_applique"](suivi_essai, 0.5, DEBUT + 26 * 60 * MINUTE)
check(suivi_essai["applique"] == 1.0, "baisse limitée aussi à 0,5 par jour (1,5 -> 1,0)")

# --- Mémoire persistée, jamais effacée
print("\nMÉMOIRE PERSISTÉE")
st, g = neuf()
fin = 0
for _ in range(3):
    fin = cycle_de_chauffe(st, g, fin, [1.5, 1.5, 1.5])
avant = copy.deepcopy(modele_ecart(st, g))
st2 = State()
st2.values.update(st.values)
st2.attrs.update(copy.deepcopy(st.attrs))
st2, g2 = charger_module(copy.deepcopy(FICHE_BRUTE), st2)           # rechargement du module : la mémoire est relue
regler(st2, g2, ZONE, TETE, chauffe=False, heating=False)
Clock.t = Clock.t + 10 * MINUTE
g2["cycle"](None, None, Clock.t)
apres = modele_ecart(st2, g2)
check(apres["applique"] == avant["applique"] == 1.5 and apres["cycles"] == 3 and apres["source"] == "apprise",
      "après rechargement du module : écart appris conservé (%s)" % apres)
for quoi in ["chauffe", "pertes", "solaire", "tout"]:
    g2["chauffage_apprentissage_reinitialiser"](quoi=quoi)
    check(suivi(st2, g2)["cycles"] == [1.5, 1.5, 1.5], "réinitialisation « %s » : mémoire de l'écart intacte" % quoi)
    check(st2.attrs[g2["MODELE"]]["zones"][ZONE]["ecart_tetes"][TETE]["applique"] == 1.5, "réinitialisation « %s » : écart publié conservé" % quoi)
g2["cycle"](None, None, Clock.t + 5 * MINUTE)
check(modele_ecart(st2, g2)["applique"] == 1.5, "après réinitialisation et nouveau passage : écart toujours publié")

# --- Sonde déportée active : appliqué 0, source « sonde_deportee », valeur apprise gardée en mémoire
st, g = neuf()
fin = 0
for _ in range(3):
    fin = cycle_de_chauffe(st, g, fin, [1.5, 1.5, 1.5], zone=ZONE_S, tete=TETE_S)
check(modele_ecart(st, g, ZONE_S, TETE_S)["applique"] == 1.5, "séjour : écart appris sans sonde active")
sonde_active(st, g)
regler(st, g, ZONE_S, TETE_S, chauffe=False, heating=False)
sonde_active(st, g)
g["cycle"](None, None, Clock.t + 5 * MINUTE)
me = modele_ecart(st, g, ZONE_S, TETE_S)
check(me["source"] == "sonde_deportee" and me["applique"] == 0.0, "sonde déportée active : appliqué 0, source « sonde_deportee »")
sonde_secours(st, g)
g["cycle"](None, None, Clock.t + 10 * MINUTE)
check(modele_ecart(st, g, ZONE_S, TETE_S)["applique"] == 1.5, "secours « interne » : la valeur apprise s'applique de nouveau")

# --- Bout à bout : une tête simulée qui lit plus chaud que la pièce
print("\nBOUT À BOUT AVEC UNE TÊTE SIMULÉE")


def simuler(ecart_vrai, nb_cycles):
    """Pièce qui monte de 1 °C/h depuis 16,5 °C ; la tête (lit pièce + écart) chauffe tant que sa lecture est sous la
    consigne reçue = cible + écart appliqué publié par l'apprentissage. Renvoie (consigne, température d'arrêt) par cycle."""
    st, g = neuf()
    fin = 0
    sorties = []
    for _ in range(nb_cycles):
        try:
            applique = st.attrs[g["MODELE"]]["zones"][ZONE]["ecart_tetes"][TETE]["applique"]
        except Exception:
            applique = 0.0
        consigne = CIBLE + applique
        temperature, m, arret = 16.5, fin, None
        for _i in range(80):
            lecture = round(temperature + ecart_vrai, 3)
            heating = lecture < consigne
            regler(st, g, ZONE, TETE, temperature=round(temperature, 2), heating=heating, courant=lecture, consigne=consigne)
            passe(st, g, m)
            if not heating:
                arret = temperature
                break
            temperature += 1.0 * 5 / 60.0
            m += 5
        sorties.append((consigne, arret))
        fin = m + 60
    return sorties


for ecart_vrai in [0.5, 1.5]:
    sorties = simuler(ecart_vrai, 5)
    print("   écart %s : (consigne reçue, pièce à l'arrêt de la tête) par cycle : %s" % (ecart_vrai, [(c, round(t, 2)) for c, t in sorties]))
    check(sorties[0][0] == CIBLE and sorties[0][1] < CIBLE - 0.3, "écart %s, avant apprentissage : la tête s'arrête avant la cible" % ecart_vrai)
    check(sorties[3][0] == CIBLE + ecart_vrai and abs(sorties[3][1] - CIBLE) <= 0.2 and abs(sorties[4][1] - CIBLE) <= 0.2,
          "écart %s, après 3 cycles : consigne = cible + %s, la pièce atteint la cible (±0,2)" % (ecart_vrai, ecart_vrai))

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
