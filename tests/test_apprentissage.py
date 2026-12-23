"""Banc d'essai du module d'apprentissage.

On simule une maison dont on connaît les coefficients, on lui fait produire des
relevés au rythme réel des thermomètres à pile (~15 min), et on vérifie que le module
retrouve k, les apports internes et le gain solaire.
"""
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
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=1))


class Clock:
    t = real_dt.datetime(2055, 1, 5, 0, 0, tzinfo=TZ)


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
    """Variable globale « pyscript » des modules : seule la configuration est utilisée."""

    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute, position=True):
    """Exécute apprentissage.py avec la fiche donnée ; `position` : zone.home renseignée (47,0 N ; 2,0 E)."""
    etat = State()
    if position:
        etat.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "math": math,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("apprentissage", espace)
    return etat, espace


st, g = charger_module(FICHE_BRUTE)

SONDE = "sensor.test_piece_de_vie_temperature"
ZONE = "piece_de_vie"

# --- Vérité terrain de la maison simulée
K_VRAI = 0.025
APPORTS_VRAIS = 0.05
G_VRAI = 0.30

st.values.update({
    "input_boolean.chauffage_learning_enable": "on",
    "input_boolean.chauffage_apprentissage_perturbe": "off",
    g["NUAGES"]: "20",
})
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
st.attrs[g["LEARNING_GUARD"]] = {}
# Volets ouverts pendant l'apprentissage simulé
for zone_config in g["ZONES"].values():
    for vitrage in zone_config["vitrages"]:
        if len(vitrage) > 2:
            st.values[vitrage[2]] = "open"
            st.attrs[vitrage[2]] = {"current_position": 100}


def exterieur(t):
    heures = (t - real_dt.datetime(2055, 1, 5, tzinfo=TZ)).total_seconds() / 3600.0
    return 6.0 - 4.0 * math.cos(2 * math.pi * (heures - 3) / 24.0)


def soleil(t):
    return g["ensoleillement"](ZONE, t, 20.0)


PAS_MIN = 5
RELEVE_MIN = 15
interieur = 19.0
t = Clock.t
fin = t + real_dt.timedelta(days=14)
mesures = 0
while t < fin:
    Clock.t = t
    ext = exterieur(t)
    st.values[g["SONDE_EXTERIEURE"]] = "%.2f" % ext
    st.attrs[g["METEO"]] = {"temperature": round(ext, 1)}
    # évolution physique de la maison
    pas_h = PAS_MIN / 60.0
    interieur += pas_h * (-K_VRAI * (interieur - ext) + APPORTS_VRAIS + G_VRAI * soleil(t))
    if int((t - Clock.t.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 60) % RELEVE_MIN == 0:
        st.values[SONDE] = "%.2f" % interieur          # résolution réelle des sondes
        g["cycle"](ZONE, round(interieur, 2), t)
        mesures += 1
    t += real_dt.timedelta(minutes=PAS_MIN)

modele = st.attrs[g["MODELE"]]["zones"][ZONE]
memoire_zone = st.attrs[g["MEMOIRE"]]["zones"][ZONE]

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("mesures traitées :", mesures)
print("k mesuré = %s (vrai %.4f) | r2=%s | n=%s" % (modele.get("k"), K_VRAI, modele.get("k_r2"), modele.get("k_n")))
print("apports internes = %s (vrai %.3f)" % (modele.get("apports_internes"), APPORTS_VRAIS))
print("g solaire = %s (vrai %.2f) | r2=%s | n=%s" % (modele.get("g_solaire"), G_VRAI, modele.get("g_r2"), modele.get("g_n")))
print("erreur de prédiction 1 h = %s °C | 3 h = %s °C | confiance = %s %%"
      % (modele.get("erreur_1h"), modele.get("erreur_3h"), modele.get("confiance")))
print("constante de temps = %s h" % modele.get("constante_temps_h"))

check(modele.get("k") is not None and abs(modele["k"] - K_VRAI) / K_VRAI < 0.25, "k retrouvé à moins de 25 %")
check(modele.get("apports_internes") is not None and abs(modele["apports_internes"] - APPORTS_VRAIS) < 0.05, "apports internes retrouvés")
check(modele.get("g_solaire") is not None and abs(modele["g_solaire"] - G_VRAI) / G_VRAI < 0.45, "gain solaire retrouvé à moins de 45 %")
check(modele.get("erreur_1h") is not None and modele["erreur_1h"] < 0.25, "erreur de prédiction à 1 h sous 0,25 °C")
check(modele.get("confiance", 0) > 50, "confiance supérieure à 50 %")

# --- Robustesse : mesures pendant une fenêtre ouverte ignorées
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {ZONE: {"fenetre": "ouverte"}}}
avant = st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"]
Clock.t = t
g["cycle"](ZONE, 12.0, t)
apres = st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"]
check(apres <= avant, "fenêtre ouverte : mesure non apprise")

# --- Robustesse : vapeur d'eau (cuisson, douche)
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
st.values[g["ZONES"][ZONE]["humidite"]] = "50"
t += real_dt.timedelta(minutes=20)
Clock.t = t
g["cycle"](ZONE, 19.5, t)
avant = st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"]
st.values[g["ZONES"][ZONE]["humidite"]] = "62"   # +12 points en 20 min
t += real_dt.timedelta(minutes=20)
Clock.t = t
g["cycle"](ZONE, 19.6, t)
print("   classement :", st.attrs[g["MEMOIRE"]]["zones"][ZONE].get("dernier_classement"), "| mémoire humidité :", st.attrs[g["MEMOIRE"]]["zones"][ZONE].get("derniere_humidite"))
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["dernier_classement"] == "humidite_rapide", "montée d'humidité détectée")
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"] == avant, "mesure écartée pendant la vapeur")
st.values[g["ZONES"][ZONE]["humidite"]] = "62"

# --- Robustesse : apprentissage coupé
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
st.values["input_boolean.chauffage_learning_enable"] = "off"
avant = st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"]
t += real_dt.timedelta(minutes=20)
Clock.t = t
g["cycle"](ZONE, 18.5, t)
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"] <= avant, "apprentissage désactivé : rien n'est appris")

# --- Volets : l'apport solaire doit suivre leur position
Clock.t = real_dt.datetime(2055, 1, 5, 12, 0, tzinfo=TZ)
st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 100}
st.attrs["cover.test_piece_de_vie_2"] = {"current_position": 100}
ouvert = g["ensoleillement"](ZONE, Clock.t, 20.0)
st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 0}
st.attrs["cover.test_piece_de_vie_2"] = {"current_position": 0}
st.values["cover.test_piece_de_vie_1"] = st.values["cover.test_piece_de_vie_2"] = "closed"
ferme = g["ensoleillement"](ZONE, Clock.t, 20.0)
st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 50}
mi = g["ensoleillement"](ZONE, Clock.t, 20.0)
print("\nensoleillement pièce de vie : volets ouverts %.3f kW | fermés %.3f | salon à 50 %% %.3f" % (ouvert, ferme, mi))
check(ouvert > 0.1, "apport solaire non nul volets ouverts")
residuel = g["VOLET_FERME_RESIDUEL"]
check(abs(ferme - residuel * ouvert) < 0.02 * ouvert, "volets fermés : %d %% de l'apport (gris clair)" % (residuel * 100))
check(ferme < mi < ouvert, "position intermédiaire prise en compte")
st.values["cover.test_piece_de_vie_1"] = "unavailable"
check(g["ensoleillement"](ZONE, Clock.t, 20.0) is None, "volet indisponible -> apport inconnu")
avant = st.attrs[g["MEMOIRE"]]["zones"][ZONE]["solaire"]["n"]
g["cycle"](ZONE, 19.0, Clock.t + real_dt.timedelta(minutes=20))
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["solaire"]["n"] == avant, "volet indisponible : rien n'est appris")
st.values["cover.test_piece_de_vie_1"] = "open"
st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 100}
st.values["cover.test_piece_de_vie_2"] = "open"
st.attrs["cover.test_piece_de_vie_2"] = {"current_position": 100}

# --- Remise à zéro sélective du solaire
g["chauffage_apprentissage_reinitialiser"](quoi="solaire")
modele_apres = st.attrs[g["MODELE"]]["zones"][ZONE]
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["solaire"]["n"] == 0, "solaire remis à zéro")
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"] > 0, "pertes conservées")
check(modele_apres.get("g_solaire") is None and modele_apres.get("k") is not None, "g effacé, k conservé")

# --- Amorçage du gain solaire après une remise à zéro
g["chauffage_apprentissage_amorcer_solaire"](zone=ZONE, gain=0.2776, poids=20)
modele_amorce = st.attrs[g["MODELE"]]["zones"][ZONE]
print("\ngain amorcé : %s (attendu 0.2776) sur %s échantillons synthétiques"
      % (modele_amorce.get("g_solaire"), st.attrs[g["MEMOIRE"]]["zones"][ZONE]["solaire"]["n"]))
check(abs(modele_amorce.get("g_solaire", 0) - 0.2776) < 0.001, "gain solaire amorcé à la valeur demandée")
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["solaire"]["n"] == 20, "poids de 20 échantillons")
check(modele_amorce.get("k") is not None, "pertes toujours intactes")
g["chauffage_apprentissage_amorcer_solaire"](zone="inconnue", gain=0.3)
check(True, "zone inconnue : refus sans plantage")

# --- Inertie de chauffe : apprise dès la première mise en chauffe
print("\nPREMIÈRE MISE EN CHAUFFE")
st.values["input_boolean.chauffage_learning_enable"] = "on"
base = real_dt.datetime(2055, 1, 20, 0, 0, tzinfo=TZ)     # nuit : aucune mesure écartée pour cause de soleil
st.values[g["SONDE_EXTERIEURE"]] = "2.0"
st.attrs[g["METEO"]] = {"temperature": 2.0}
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True,
                             "relais_depuis": base.isoformat(),
                             "zones": {ZONE: {"vanne_ouverte": True, "fenetre": "non"}}}
mesures = [(0, 19.00), (20, 19.03), (40, 19.30), (60, 19.62), (80, 19.95), (100, 20.28), (120, 20.60)]
for minutes, valeur in mesures:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE] = "%.2f" % valeur
    g["cycle"](ZONE, valeur, Clock.t)
modele_chauffe = st.attrs[g["MODELE"]]["zones"][ZONE]
print("   retard=%s min (n=%s) | vitesse moyenne=%s °C/h | n chauffe=%s"
      % (modele_chauffe.get("retard_reponse_min"), modele_chauffe.get("retard_reponse_min_n"),
         modele_chauffe.get("chauffe_vitesse_moyenne"), modele_chauffe.get("chauffe_n")))
check(modele_chauffe.get("retard_reponse_min") is not None, "retard du plancher appris dès la première montée")
check(18 <= modele_chauffe["retard_reponse_min"] <= 45, "retard cohérent avec la simulation (20 min)")
check(modele_chauffe.get("chauffe_n", 0) >= 5, "échantillons de chauffe accumulés")
check(modele_chauffe.get("chauffe_vitesse_moyenne") is not None, "vitesse de montée publiée dès 3 mesures")
check(0.5 <= modele_chauffe["chauffe_vitesse_moyenne"] <= 1.2, "vitesse cohérente avec la simulation (~1 °C/h)")
check(modele_chauffe.get("chauffe_pente_ecart") is None, "pas de régression sur l'écart tant que les données sont pauvres")

# arrêt de la chauffe : la dalle continue, on mesure la dérive
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": False,
                             "zones": {ZONE: {"vanne_ouverte": False, "fenetre": "non"}}}
# Plateau de 90 min (et non 60) pour clore la mesure : un relevé de plus à 300 min.
apres = [(140, 20.75), (160, 20.88), (180, 20.94), (200, 20.95), (240, 20.93), (260, 20.92), (300, 20.92)]
for minutes, valeur in apres:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE] = "%.2f" % valeur
    g["cycle"](ZONE, valeur, Clock.t)
modele_chauffe = st.attrs[g["MODELE"]]["zones"][ZONE]
print("   dérive après arrêt = %s °C (n=%s)" % (modele_chauffe.get("derive_apres_arret"), modele_chauffe.get("derive_apres_arret_n")))
check(modele_chauffe.get("derive_apres_arret") is not None, "dérive après arrêt mesurée")
check(modele_chauffe.get("retard_dalle_froide_min") is not None, "retard appris comme départ à froid")
check(modele_chauffe.get("retard_dalle_tiede_min") is None, "aucun départ à tiède pour l'instant")

# --- Deuxième chauffe 2 h plus tard : la dalle est encore tiède
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True,
                             "relais_depuis": (base + real_dt.timedelta(minutes=360)).isoformat(),
                             "zones": {ZONE: {"vanne_ouverte": True, "fenetre": "non"}}}
for minutes, valeur in [(360, 20.90), (370, 21.05), (385, 21.30)]:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE] = "%.2f" % valeur
    g["cycle"](ZONE, valeur, Clock.t)
modele_chauffe = st.attrs[g["MODELE"]]["zones"][ZONE]
print("   retard dalle froide=%s min | dalle tiède=%s min"
      % (modele_chauffe.get("retard_dalle_froide_min"), modele_chauffe.get("retard_dalle_tiede_min")))
check(modele_chauffe.get("retard_dalle_tiede_min") is not None, "retard appris comme départ à tiède")
check(modele_chauffe["retard_dalle_tiede_min"] < modele_chauffe["retard_dalle_froide_min"], "la dalle tiède réagit plus vite")
check(0.2 <= modele_chauffe["derive_apres_arret"] <= 0.6, "dérive cohérente (environ +0,35 °C)")

# --- Zone ouverte alors que le relais tourne déjà depuis 2 h pour une autre zone :
# le retard se compte depuis l'ouverture de SA vanne, pas depuis le démarrage du relais.
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": False,
                             "zones": {ZONE: {"vanne_ouverte": False, "fenetre": "non"}}}
for minutes, valeur in [(400, 21.30), (420, 21.25), (800, 20.40), (1200, 19.90), (1250, 19.88)]:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE] = "%.2f" % valeur
    g["cycle"](ZONE, valeur, Clock.t)
retard_tiede_avant = st.attrs[g["MODELE"]]["zones"][ZONE]["retard_dalle_tiede_min"]
retard_froid_avant = st.attrs[g["MODELE"]]["zones"][ZONE]["retard_dalle_froide_min"]
ouverture = base + real_dt.timedelta(minutes=1260)      # 21:00, nuit : aucune mesure écartée pour le soleil
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True,
                             "relais_depuis": (ouverture - real_dt.timedelta(minutes=120)).isoformat(),
                             "zones": {ZONE: {"vanne_ouverte": True, "fenetre": "non"}}}
st.attrs[g["REGULATEUR_MEMOIRE"]] = {"vannes": {ZONE: {"ouverte": True, "depuis": ouverture.isoformat()}}}
for minutes, valeur in [(1270, 19.87), (1290, 19.87), (1310, 20.05), (1330, 20.30)]:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE] = "%.2f" % valeur
    g["cycle"](ZONE, valeur, Clock.t)
modele_chauffe = st.attrs[g["MODELE"]]["zones"][ZONE]
print("   vanne ouverte 2 h après le relais : retard dalle froide %s → %s min (réaction vue 50 min après l'ouverture)"
      % (retard_froid_avant, modele_chauffe.get("retard_dalle_froide_min")))
check(modele_chauffe["retard_dalle_froide_min"] != retard_froid_avant, "le retard de cette chauffe est bien enregistré")
check(modele_chauffe["retard_dalle_froide_min"] < 40,
      "retard compté depuis l'ouverture de la vanne (50 min), pas depuis le relais (170 min)")
check(modele_chauffe["retard_dalle_tiede_min"] == retard_tiede_avant, "départ après 10 h d'arrêt : classé dalle froide")
st.attrs[g["REGULATEUR_MEMOIRE"]] = {}

# --- Évaluation de prévision écartée si un volet a bougé
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
memoire_eval = st.attrs[g["MEMOIRE"]]
Clock.t = real_dt.datetime(2055, 1, 25, 10, 0, tzinfo=TZ)
st.values["cover.test_piece_de_vie_1"] = "open"; st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 100}
st.values["cover.test_piece_de_vie_2"] = "open"; st.attrs["cover.test_piece_de_vie_2"] = {"current_position": 100}
memoire_eval["predictions"] = [{"zone": ZONE, "horizon": 1.0, "echeance": (Clock.t).isoformat(),
                                "prevu": 30.0, "depart": 19.0, "volets": g["signature_volets"](ZONE)}]
st.attrs["cover.test_piece_de_vie_1"] = {"current_position": 0}      # le volet s'est fermé entre-temps
erreur_avant = st.attrs[g["MODELE"]]["zones"][ZONE].get("erreur_1h")
g["evaluer_predictions"](memoire_eval, st.attrs[g["MODELE"]], Clock.t)
modele_eval = st.attrs[g["MODELE"]]["zones"][ZONE]
check(modele_eval.get("erreur_1h") == erreur_avant, "prévision non jugée : un volet a bougé (erreur inchangée malgré 11 °C d'écart)")
check(modele_eval.get("evaluations_ecartees_volets", 0) >= 1, "évaluation comptée comme écartée")

# --- Chauffe : les mesures prises avant la réaction du plancher ne comptent pas dans la vitesse
print("\nVITESSE MESURÉE APRÈS LA RÉACTION DU PLANCHER")
CUISINE = "cuisine"
SONDE_CUISINE = g["ZONES"][CUISINE]["sonde"]
base = real_dt.datetime(2055, 2, 1, 2, 0, tzinfo=TZ)      # nuit : pas de soleil
st.values[g["SONDE_EXTERIEURE"]] = "3.0"
st.attrs[g["METEO"]] = {"temperature": 3.0}
Clock.t = base - real_dt.timedelta(minutes=20)
g["cycle"](CUISINE, 18.0, Clock.t)
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True, "relais_depuis": base.isoformat(),
                             "zones": {CUISINE: {"vanne_ouverte": True, "fenetre": "non"}}}
serie = [(0, 18.00), (20, 17.98), (40, 17.97), (60, 18.10), (80, 18.40), (100, 18.70), (120, 19.00)]
classements = []
for minutes, valeur in serie:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    st.values[SONDE_CUISINE] = "%.2f" % valeur
    g["cycle"](CUISINE, valeur, Clock.t)
    classements.append(st.attrs[g["MEMOIRE"]]["zones"][CUISINE]["dernier_classement"])
mc = st.attrs[g["MODELE"]]["zones"][CUISINE]
print("   classements :", classements)
print("   retard=%s min | vitesse moyenne=%s °C/h (n=%s)" % (mc.get("retard_reponse_min"), mc.get("chauffe_vitesse_moyenne"), mc.get("chauffe_n")))
check(classements[1] == "chauffe_avant_reaction" and classements[2] == "chauffe_avant_reaction", "mesures pendant le retard du plancher écartées de la vitesse")
check(55 <= mc.get("retard_reponse_min", 0) <= 65, "retard mesuré : 60 min")
check(mc.get("chauffe_vitesse_moyenne", 0) >= 0.7, "vitesse non diluée par le retard (≈ 0,9 °C/h)")

# --- Restitution de la dalle : pas d'apprentissage des pertes pendant 6 h après une chauffe
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": False, "zones": {CUISINE: {"vanne_ouverte": False, "fenetre": "non"}}}
avant = st.attrs[g["MEMOIRE"]]["zones"][CUISINE]["pertes"]["n"]
for minutes, valeur in [(140, 19.10), (160, 19.15), (230, 19.10), (300, 19.00), (320, 18.98)]:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    g["cycle"](CUISINE, valeur, Clock.t)
check(st.attrs[g["MEMOIRE"]]["zones"][CUISINE]["dernier_classement"] == "restitution_dalle", "3 h après la chauffe : restitution de la dalle, pas une mesure des pertes")
check(st.attrs[g["MEMOIRE"]]["zones"][CUISINE]["pertes"]["n"] <= avant, "pertes non apprises pendant la restitution")
for minutes, valeur in [(500, 18.60), (515, 18.55)]:
    Clock.t = base + real_dt.timedelta(minutes=minutes)
    g["cycle"](CUISINE, valeur, Clock.t)
classement = st.attrs[g["MEMOIRE"]]["zones"][CUISINE]["dernier_classement"]
print("   classement 8 h après la chauffe :", classement)
check(classement not in ["restitution_dalle", "inertie_apres_chauffe"], "au-delà de 6 h : la mesure est de nouveau exploitée")

# --- Prévision « sans chauffe » non jugée si la zone a chauffé pendant l'horizon
memoire_eval = st.attrs[g["MEMOIRE"]]
Clock.t = base + real_dt.timedelta(minutes=100)
memoire_eval["predictions"] = [{"zone": CUISINE, "horizon": 1.0, "echeance": Clock.t.isoformat(),
                                "prevu": 25.0, "depart": 18.0, "volets": g["signature_volets"](CUISINE)}]
st.values[SONDE_CUISINE] = "18.70"
erreur_avant = st.attrs[g["MODELE"]]["zones"][CUISINE].get("erreur_1h")
memoire_eval["zones"][CUISINE]["fin_chauffe"] = (base + real_dt.timedelta(minutes=90)).isoformat()
g["evaluer_predictions"](memoire_eval, st.attrs[g["MODELE"]], Clock.t)
check(st.attrs[g["MODELE"]]["zones"][CUISINE].get("erreur_1h") == erreur_avant, "prévision non jugée : la zone a chauffé pendant l'horizon")
check(st.attrs[g["MODELE"]]["zones"][CUISINE].get("evaluations_ecartees_chauffe", 0) == 1, "évaluation comptée comme écartée (chauffe)")

# --- Nébulosité prévue heure par heure (et non plus celle du moment pour toute la journée)
print("\nNÉBULOSITÉ ET VOLETS DANS LA PRÉVISION SOLAIRE")
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
nuit = real_dt.datetime(2055, 2, 2, 3, 0, tzinfo=TZ)
st.values[g["NUAGES"]] = "100"                       # nuit couverte
prevision = []
for heure in range(0, 30):
    moment = nuit + real_dt.timedelta(hours=heure)
    prevision.append({"datetime": moment.astimezone(real_dt.timezone.utc).isoformat(), "cloud_coverage": 0 if 8 <= moment.hour <= 17 else 100})
st.attrs[g["PREVISIONS_METEO"]] = {"forecast": prevision}
for vitrage in g["ZONES"][ZONE]["vitrages"]:
    st.values[vitrage[2]] = "open"; st.attrs[vitrage[2]] = {"current_position": 100}
Clock.t = nuit
g["publier_prevision_solaire"](nuit)
midi = int(9 / 0.5)                                  # 12:00 = 9 h après 03:00
avec_prevision = st.attrs[g["SOLAIRE"]]["zones"][ZONE][midi]
st.attrs[g["PREVISIONS_METEO"]] = {"forecast": []}
g["publier_prevision_solaire"](nuit)
sans_prevision = st.attrs[g["SOLAIRE"]]["zones"][ZONE][midi]
print("   pièce de vie à midi : %.3f kW avec la nébulosité horaire, %.3f kW sans prévision" % (avec_prevision, sans_prevision))
check(avec_prevision > 0.3, "ciel dégagé prévu à midi : la nuit couverte ne masque plus le soleil du lendemain")
check(sans_prevision == 0.0, "sans nébulosité prévue : aucun soleil supposé (pas de pari)")
check(st.attrs[g["SOLAIRE"]]["pas_sans_nebulosite"] == 45, "seule l'heure qui vient reprend la couverture observée (3 pas sur 48)")

# --- Volets fermés : la prévision suit leur position réelle, sans supposer de réouverture
st.attrs[g["PREVISIONS_METEO"]] = {"forecast": prevision}
for vitrage in g["ZONES"][ZONE]["vitrages"]:
    st.values[vitrage[2]] = "closed"; st.attrs[vitrage[2]] = {"current_position": 0}
g["publier_prevision_solaire"](nuit)
fermes = st.attrs[g["SOLAIRE"]]["zones"][ZONE][midi]
print("   midi, volets fermés au moment du calcul : %.3f kW (%.0f %% de l'apport volets ouverts)" % (fermes, 100 * fermes / avec_prevision))
check(abs(fermes - g["VOLET_FERME_RESIDUEL"] * avec_prevision) < 0.01, "volets fermés : seule la part résiduelle est prévue (position réelle)")
for vitrage in g["ZONES"][ZONE]["vitrages"]:
    st.values[vitrage[2]] = "open"; st.attrs[vitrage[2]] = {"current_position": 100}

# --- Chauffe au soleil : mesure écartée, retard non enregistré
print("\nCHAUFFE AU SOLEIL")
SDB = "salle_de_bain"
SONDE_SDB = g["ZONES"][SDB]["sonde"]
midi_jour = real_dt.datetime(2055, 6, 21, 18, 0, tzinfo=TZ)      # soleil d'ouest sur la fenêtre nord-ouest
st.values[g["NUAGES"]] = "0"
Clock.t = midi_jour - real_dt.timedelta(minutes=20)
g["cycle"](SDB, 20.0, Clock.t)
soleil_sdb = g["ensoleillement"](SDB, midi_jour, 0.0)
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True, "relais_depuis": midi_jour.isoformat(),
                             "zones": {SDB: {"vanne_ouverte": True, "fenetre": "non"}}}
classements = []
for minutes, valeur in [(0, 20.0), (20, 20.2), (40, 20.5)]:
    Clock.t = midi_jour + real_dt.timedelta(minutes=minutes)
    g["cycle"](SDB, valeur, Clock.t)
    classements.append(st.attrs[g["MEMOIRE"]]["zones"][SDB]["dernier_classement"])
ms = st.attrs[g["MODELE"]]["zones"][SDB]
print("   soleil %.3f kW | classements : %s | retard enregistré : %s" % (soleil_sdb, classements, ms.get("retard_reponse_min")))
check(soleil_sdb > g["SOLAIRE_NEGLIGEABLE"], "le soleil frappe bien la fenêtre pendant cette chauffe")
check(classements[-1] == "chauffe_avec_soleil", "mesure de chauffe au soleil écartée (aucun apport solaire estimé n'est retranché)")
check(ms.get("retard_reponse_min") is None, "montée possiblement due au soleil : retard du plancher non enregistré")
st.values[g["NUAGES"]] = "20"
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}

# --- Gain solaire des petites fenêtres : analysé et publié, transmis seulement s'il est significatif
print("\nGAIN SOLAIRE DES PETITES FENÊTRES")
mem = st.attrs[g["MEMOIRE"]]
mod = st.attrs[g["MODELE"]]
bruit = g["sommes_vides"]()
for i in range(20):                                   # cas de la salle de bain : pente forte noyée dans le bruit
    x = 0.04 + 0.01 * (i % 5)
    y = 4.0 * x + (0.25 if (i // 5) % 2 else -0.25) + (0.1 if i % 2 else -0.1)
    g["ajouter"](bruit, x, y, Clock.t)
mem["zones"]["chambre_1"] = {"pertes": g["sommes_vides"](), "solaire": bruit, "chauffe": g["sommes_vides"]()}
g["recalculer"]("chambre_1", mem, mod, Clock.t)
z1 = mod["zones"]["chambre_1"]
print("   bruit : g_analyse=%s t=%s n=%s | g_solaire=%s" % (z1.get("g_analyse"), z1.get("g_analyse_t"), z1.get("g_analyse_n"), z1.get("g_solaire")))
check(z1.get("g_analyse_n") == 20.0 and "g_analyse" in z1, "analyse publiée même sur peu de mesures")
check(z1.get("g_solaire") is None, "pente non significative : non transmise au régulateur")
propre = g["sommes_vides"]()
for i in range(40):
    x = 0.02 + 0.004 * i
    g["ajouter"](propre, x, 0.8 * x + (0.004 if i % 2 else -0.004), Clock.t)
mem["zones"]["cuisine"] = {"pertes": g["sommes_vides"](), "solaire": dict(propre), "chauffe": g["sommes_vides"]()}
g["recalculer"]("cuisine", mem, mod, Clock.t)
zc = mod["zones"]["cuisine"]
print("   signal net (cuisine) : g_analyse=%s t=%s | g_solaire=%s" % (zc.get("g_analyse"), zc.get("g_analyse_t"), zc.get("g_solaire")))
check(zc.get("g_solaire") is not None and abs(zc["g_solaire"] - 0.8) < 0.05, "pente nette sur 40 mesures : transmise au régulateur")
# Petite fenêtre : même pente nette, jamais transmise
mem["zones"]["chambre_1"]["solaire"] = propre
z1["g_solaire"] = 3.7                                  # valeur héritée d'une version précédente
g["recalculer"]("chambre_1", mem, mod, Clock.t)
print("   signal net (chambre 1) : g_analyse=%s t=%s | g_solaire=%s" % (z1.get("g_analyse"), z1.get("g_analyse_t"), z1.get("g_solaire")))
check(z1.get("g_analyse") is not None and z1.get("g_solaire") is None,
      "chambre 1 : pente analysée et publiée, jamais transmise (soleil de toute la maison)")
for petite in ["chambre_2", "salle_de_bain"]:
    check(g["ZONES"][petite].get("g_transmis") is False, petite + " : g jamais transmis")

# --- Après la mise en service progressive du plancher : effacer l'inertie seule
print("\nEFFACEMENT DE L'INERTIE DE CHAUFFE SEULE")
avant = dict(st.attrs[g["MODELE"]]["zones"][ZONE])
print("   avant : k=%s g=%s vitesse=%s retard=%s dérive=%s" % (avant.get("k"), avant.get("g_solaire"), avant.get("chauffe_vitesse_moyenne"), avant.get("retard_reponse_min"), avant.get("derive_apres_arret")))
g["chauffage_apprentissage_reinitialiser"](zone=ZONE, quoi="chauffe")
apres = st.attrs[g["MODELE"]]["zones"][ZONE]
check(avant.get("chauffe_vitesse_moyenne") is not None and avant.get("retard_reponse_min") is not None, "inertie présente avant l'effacement")
check(apres.get("chauffe_vitesse_moyenne") is None and apres.get("retard_reponse_min") is None and apres.get("derive_apres_arret") is None, "vitesse, retards et dérive effacés")
check(apres.get("k") == avant.get("k") and apres.get("g_solaire") == avant.get("g_solaire") and apres.get("erreur_1h") == avant.get("erreur_1h"), "pertes, soleil et erreurs de prévision conservés")
check(st.attrs[g["MEMOIRE"]]["zones"][ZONE]["pertes"]["n"] > 0 and st.attrs[g["MEMOIRE"]]["zones"][ZONE]["chauffe"]["n"] == 0, "sommes des pertes intactes, sommes de chauffe vidées")

# --- Chambre 1 : nuits classées le matin selon la vapeur des occupants, aération écartée
print("\nOCCUPANTS DE LA CHAMBRE 1")
mem = st.attrs[g["MEMOIRE"]]
mod = st.attrs[g["MODELE"]]
mem["zones"]["chambre_1"] = {"pertes": g["sommes_vides"](), "solaire": g["sommes_vides"](), "chauffe": g["sommes_vides"]()}
m1 = g["memoire_zone"](mem, "chambre_1")
z1 = g["modele_zone"](mod, "chambre_1")
z1.update({"k": 0.017, "apports_internes": 0.04})
soir = real_dt.datetime(2055, 1, 11, 0, 0, tzinfo=TZ)
check(g["nuit_de"](soir.replace(hour=23)) == "2055-01-11" and g["nuit_de"](soir.replace(hour=3)) == "2055-01-10"
      and g["nuit_de"](soir.replace(hour=12)) is None, "nuit rattachée au soir du coucher, rien le jour")


def nuit(date, gain, residu):
    debut = real_dt.datetime.fromisoformat(date + "T00:00:00+01:00")
    m1["nuit_en_cours"] = {
        "date": date, "debut": (debut + real_dt.timedelta(hours=22)).isoformat(),
        "humidite": [[(debut + real_dt.timedelta(hours=22, minutes=45)).isoformat(), 0.2]]
                    + ([[(debut + real_dt.timedelta(hours=28, minutes=30)).isoformat(), 0.2 + gain]] if gain is not None else []),
        "mesures": [[(debut + real_dt.timedelta(hours=23 + i * 0.5)).isoformat(), 10.0, -0.017 * 10.0 + 0.04 + residu] for i in range(12)]}
    g["cloturer_nuit"]("chambre_1", m1, z1, debut + real_dt.timedelta(hours=32))


nuit("2055-01-11", 1.2, 0.07)
check(z1["derniere_nuit"]["classement"] == "occupee" and m1["pertes"]["n"] == 0, "forte vapeur : nuit occupée, mesures hors des pertes")
nuit("2055-01-12", 0.1, 0.0)
check(z1["derniere_nuit"]["classement"] == "libre" and abs(m1["pertes"]["n"] - 12) < 0.01, "sans vapeur : nuit libre, ses 12 mesures vont aux pertes")
nuit("2055-01-13", None, 0.0)
check(z1["derniere_nuit"]["classement"] == "indeterminee" and abs(m1["pertes"]["n"] - 12) < 0.01, "humidité inconnue : nuit écartée")
for i in range(8):
    nuit("2055-01-%02d" % (14 + i), 1.0 if i % 2 == 0 else 0.0, 0.07 if i % 2 == 0 else 0.0)
g["recalculer"]("chambre_1", mem, mod, real_dt.datetime(2055, 1, 22, 9, 0, tzinfo=TZ))
print("   apport des occupants : %s °C/h (%s nuits occupées, %s libres)" % (z1.get("apport_occupants"), z1.get("nuits_occupees_n"), z1.get("nuits_libres_n")))
check(z1.get("apport_occupants") is not None and abs(z1["apport_occupants"] - 0.07) < 0.005, "apport des occupants mesuré : 0,07 °C/h")
check("apport_occupants" not in g["simuler"].__code__.co_names, "apport publié pour suivi, non utilisé dans les prévisions")
# Aération : l'humidité chute de 60 à 50 % en une heure à 20 °C, pièce de vie stable
ref = g["ZONES"]["piece_de_vie"]
st.values[ref["sonde"]] = "20.0"
st.values[ref["humidite"]] = "55"
m1["humidite_recente"] = []
t0 = real_dt.datetime(2055, 1, 18, 9, 0, tzinfo=TZ)
g["suivre_humidite"]("chambre_1", m1, z1, 20.0, 60.0, t0)
check(not g["aeration_en_cours"](m1, t0), "pas d'aération sans chute d'humidité")
g["suivre_humidite"]("chambre_1", m1, z1, 19.0, 50.0, t0 + real_dt.timedelta(minutes=60))
check(g["aeration_en_cours"](m1, t0 + real_dt.timedelta(minutes=61)), "chute de 1,9 g/m³ en 1 h : aération détectée")
check(not g["aeration_en_cours"](m1, t0 + real_dt.timedelta(minutes=125)), "mesures de nouveau prises 1 h après")

# --- Douche : signalée par le régulateur, mesures et prévisions de la salle de bain écartées
print("\nDOUCHE")
sdb = g["ZONES"]["salle_de_bain"]
mem["zones"]["salle_de_bain"] = {"pertes": g["sommes_vides"](), "solaire": g["sommes_vides"](), "chauffe": g["sommes_vides"]()}
regulateur_avant = st.attrs[g["REGULATEUR"]]
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {"salle_de_bain": {"douche": True}}}
t0 = real_dt.datetime(2055, 1, 20, 23, 0, tzinfo=TZ)
st.values[sdb["humidite"]] = "70"
mem["predictions"] = [{"zone": "salle_de_bain", "horizon": 1.0, "echeance": (t0 + real_dt.timedelta(minutes=15)).isoformat(),
                       "prevu": 19.0, "depart": 19.0, "volets": None}]
Clock.t = t0
st.values[sdb["sonde"]] = "19.0"
g["cycle"]("salle_de_bain", 19.0, t0)
Clock.t = t0 + real_dt.timedelta(minutes=15)
st.values[sdb["sonde"]] = "19.3"
g["cycle"]("salle_de_bain", 19.3, Clock.t)
ms = mem["zones"]["salle_de_bain"]
zs = st.attrs[g["MODELE"]]["zones"]["salle_de_bain"]
check(ms["dernier_classement"] == "douche" and ms["pertes"]["n"] == 0 and ms["solaire"]["n"] == 0,
      "douche en cours : la montée de 0,3 °C n'est apprise ni comme pertes ni comme soleil")
check(zs.get("evaluations_ecartees_douche", 0) >= 1 and zs.get("erreur_1h") is None, "prévision couvrant la douche non jugée")
st.attrs[g["REGULATEUR"]] = regulateur_avant

# --- Dérive après arrêt mesurée jusqu'au pic réel
# Pièce de vie arrêtée à 20,27 °C (18:27), encore en hausse 2 h après (+0,76 °C) ; l'ancienne
# fenêtre fixe de 90 min n'a retenu que +0,55 °C. Scénario du même ordre, la nuit (aucun soleil).
print("\nDÉRIVE JUSQU'AU PIC")
PV = "piece_de_vie"
st.values["input_boolean.chauffage_learning_enable"] = "on"
st.values[g["ZONES"][PV]["humidite"]] = "50"
st.values[g["NUAGES"]] = "20"
st.values[g["SONDE_EXTERIEURE"]] = "2.0"
st.attrs[g["METEO"]] = {"temperature": 2.0}
st.attrs[g["LEARNING_GUARD"]] = {}
st.attrs[g["REGULATEUR_MEMOIRE"]] = {}
for vitrage in g["ZONES"][PV]["vitrages"]:
    if len(vitrage) > 2:
        st.values[vitrage[2]] = "open"; st.attrs[vitrage[2]] = {"current_position": 100}


def regulateur(debut, chauffe, fenetre="non"):
    st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": chauffe, "relais_depuis": debut.isoformat(),
                                 "zones": {PV: {"vanne_ouverte": chauffe, "fenetre": fenetre}}}


def repartir(zone=PV):
    st.attrs[g["MEMOIRE"]]["zones"][zone] = {"pertes": g["sommes_vides"](), "solaire": g["sommes_vides"](),
                                            "chauffe": g["sommes_vides"]()}
    st.attrs[g["MODELE"]]["zones"][zone] = {}


def jouer(debut, releves, fenetre="non"):
    """releves : (minutes, température, chauffe en cours). Renvoie les classements."""
    classements = []
    for minutes, valeur, chauffe in releves:
        Clock.t = debut + real_dt.timedelta(minutes=minutes)
        regulateur(debut, chauffe, fenetre)
        st.values[g["ZONES"][PV]["sonde"]] = "%.2f" % valeur
        g["cycle"](PV, valeur, Clock.t)
        classements.append(st.attrs[g["MEMOIRE"]]["zones"][PV]["dernier_classement"])
    return classements


def zone_modele():
    return st.attrs[g["MODELE"]]["zones"][PV]


nuit_1 = real_dt.datetime(2055, 1, 21, 0, 0, tzinfo=TZ)
repartir()
montee = []
for i in range(17):                                    # 4 h de chauffe, 18,5 → 20,27 °C
    montee.append((15 * i, round(18.5 + 1.77 * i / 16.0, 2), True))
derive_11_10 = [(255, 20.40), (270, 20.50), (285, 20.60), (300, 20.68), (315, 20.76), (330, 20.83), (345, 20.89),
                (360, 20.94), (375, 20.99), (390, 21.02), (405, 21.04), (420, 21.05), (435, 21.04), (450, 21.02)]
jouer(nuit_1, montee)
classements = jouer(nuit_1, [(m, v, False) for m, v in derive_11_10])
zm = zone_modele()
print("   2 h 30 après l'arrêt : classement %s, mesure en cours depuis %s, dérive enregistrée %s"
      % (classements[-1], zm.get("derive_en_cours_depuis"), zm.get("derive_apres_arret")))
check(classements[-1] == "inertie_apres_chauffe" and zm.get("derive_apres_arret") is None,
      "pièce encore au voisinage du pic : la mesure continue au-delà de 90 min")
check(zm.get("derive_en_cours_depuis") == (nuit_1 + real_dt.timedelta(minutes=240)).isoformat(),
      "mesure en cours publiée pour le régulateur (heure de l'arrêt)")
jouer(nuit_1, [(465, 21.00, False)])
zm = zone_modele()
dd = zm.get("derive_derniere", {})
print("   pic confirmé : dérive %s °C (n=%s), pic %s min après l'arrêt, après %s min de chauffe | %s"
      % (zm.get("derive_apres_arret"), zm.get("derive_apres_arret_n"), dd.get("delai_pic_min"),
         dd.get("duree_chauffe_min"), dd))
check(zm.get("derive_apres_arret") == 0.78, "dérive enregistrée jusqu'au pic : +0,78 °C (la fenêtre fixe de 90 min gardait +0,49)")
check(dd.get("enregistree") is True and dd.get("delai_pic_min") == 180 and dd.get("duree_chauffe_min") == 240,
      "pic à 180 min, durée de chauffe publiée (suivi prévu / réalisé)")
check(zm.get("derive_delai_pic_min") == 180, "délai du pic appris")
check(zm.get("derive_en_cours_depuis") is None, "fin de mesure publiée : le régulateur reprend son seuil habituel")

# Plateau : pic atteint puis la pièce reste stable (ni nouveau maximum ni baisse de 0,05 °C) pendant 1 h
nuit_2 = real_dt.datetime(2055, 1, 22, 0, 0, tzinfo=TZ)
jouer(nuit_2, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True), (45, 20.15, True)])
classements = jouer(nuit_2, [(60, 20.25, False), (75, 20.33, False), (90, 20.32, False), (105, 20.32, False),
                             (120, 20.31, False), (135, 20.32, False), (150, 20.32, False),
                             (165, 20.32, False)])      # plateau de 90 min après le pic de 75 min
dd = zone_modele().get("derive_derniere", {})
print("   plateau : %s | %s" % (classements, dd))
check(classements[-1] != "inertie_apres_chauffe" and dd.get("derive") == 0.18 and dd.get("enregistree") is True,
      "1 h 30 sans nouveau maximum : pic confirmé (+0,18 °C)")
check(zone_modele().get("derive_apres_arret_n") == 2, "deuxième dérive enregistrée")

# Pas de pic au bout de 6 h : ce n'est plus la dalle (occupants, cuisine voisine) → écartée
nuit_3 = real_dt.datetime(2055, 1, 23, 0, 0, tzinfo=TZ)
avant = zone_modele().get("derive_apres_arret")
jouer(nuit_3, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True)])
jouer(nuit_3, [(30 + 15 * i, round(20.10 + 0.02 * i, 2), False) for i in range(1, 26)])
dd = zone_modele().get("derive_derniere", {})
print("   hausse continue 6 h 15 : %s" % dd)
check(dd.get("ecartee") == "pic_non_atteint" and zone_modele().get("derive_apres_arret") == avant
      and zone_modele().get("derive_apres_arret_n") == 2, "aucun pic en 6 h : mesure écartée, dérive apprise inchangée")

# Relance avant le pic : dérive de la chauffe précédente non mesurable
nuit_4 = real_dt.datetime(2055, 1, 24, 2, 0, tzinfo=TZ)
jouer(nuit_4, [(0, 20.00, True), (15, 20.05, True)])
jouer(nuit_4, [(30, 20.12, False), (45, 20.20, False)])
jouer(nuit_4, [(60, 20.26, True)])
dd = zone_modele().get("derive_derniere", {})
check(dd.get("ecartee") == "relance_avant_pic" and zone_modele().get("derive_apres_arret_n") == 2,
      "relance pendant la hausse : dérive écartée")
# Relance juste après le pic (le relevé de la relance est 0,05 °C sous le maximum) : dérive enregistrée
jouer(nuit_4, [(75, 20.30, True), (90, 20.35, True)])
jouer(nuit_4, [(105, 20.45, False), (120, 20.50, False), (135, 20.48, False)])
jouer(nuit_4, [(150, 20.45, True)])
dd = zone_modele().get("derive_derniere", {})
print("   relance après le pic : %s" % dd)
check(dd.get("enregistree") is True and dd.get("derive") == 0.15, "relevé de la relance sous le pic : dérive +0,15 °C enregistrée")

# Fenêtre ouverte pendant la mesure : écartée
repartir()
nuit_5 = real_dt.datetime(2055, 1, 25, 1, 0, tzinfo=TZ)
jouer(nuit_5, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True)])
jouer(nuit_5, [(45, 20.20, False)])
jouer(nuit_5, [(60, 20.25, False)], fenetre="ouverte")
jouer(nuit_5, [(75, 20.30, False), (90, 20.31, False), (105, 20.24, False)])
dd = zone_modele().get("derive_derniere", {})
check(dd.get("ecartee") == "fenetre_ouverte" and zone_modele().get("derive_apres_arret") is None,
      "fenêtre ouverte pendant la dérive : mesure écartée")

# Soleil pendant la mesure : zone sans gain solaire appris, le soleil ne perturbe plus ;
# zone avec gain appris, l'apport estimé est retranché au pic, et la mesure est écartée au-delà de 0,3 °C.
repartir()
soir = real_dt.datetime(2055, 6, 21, 16, 0, tzinfo=TZ)
st.values[g["NUAGES"]] = "0"
soleil_pv = g["ensoleillement"](PV, soir + real_dt.timedelta(minutes=90), 0.0)
apres_soleil = [(45, 20.20, False), (60, 20.30, False), (75, 20.32, False), (90, 20.33, False), (105, 20.27, False)]
jouer(soir, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True)])
jouer(soir, apres_soleil)
dd = zone_modele().get("derive_derniere", {})
print("   soleil %.3f kW pendant la dérive, sans gain appris : %s" % (soleil_pv, dd))
check(soleil_pv > g["SOLAIRE_NEGLIGEABLE"], "le soleil frappe bien la pièce pendant la dérive")
check(dd.get("enregistree") is True and dd.get("derive_soleil") == 0.0 and zone_modele().get("derive_apres_arret") == 0.23,
      "sans gain solaire appris : le soleil ne perturbe plus la mesure (+0,23 °C enregistrés)")
# Avec gain appris faible : apport cumulé retranché au pic
repartir()
zone_modele()["g_solaire"] = 0.05
jouer(soir, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True)])
jouer(soir, apres_soleil)
dd = zone_modele().get("derive_derniere", {})
print("   avec gain 0,05 : %s" % dd)
attendu_soleil = dd.get("derive_soleil")
check(dd.get("enregistree") is True and attendu_soleil is not None and 0.0 < attendu_soleil <= 0.3
      and abs(zone_modele().get("derive_apres_arret") - round(0.23 - attendu_soleil, 2)) <= 0.011,
      "avec gain appris : apport solaire estimé %s °C retranché au pic (%s retenu)" % (attendu_soleil, zone_modele().get("derive_apres_arret")))
# Gain fort : apport estimé > 0,3 °C : écartée
repartir()
zone_modele()["g_solaire"] = 2.0
jouer(soir, [(0, 20.00, True), (15, 20.05, True), (30, 20.10, True)])
jouer(soir, apres_soleil)
dd = zone_modele().get("derive_derniere", {})
print("   avec gain 2,0 : %s" % dd)
check(dd.get("ecartee") == "soleil" and zone_modele().get("derive_apres_arret") is None and dd.get("derive_soleil") > 0.3,
      "apport solaire estimé > 0,3 °C : mesure écartée (« soleil »)")
st.values[g["NUAGES"]] = "20"

# Mesure commencée avant la mise à jour (ni heure de pic ni publication) : reprise sans erreur
repartir()
nuit_6 = real_dt.datetime(2055, 1, 26, 3, 0, tzinfo=TZ)
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
mp.update({"chauffe_en_cours": False, "fin_chauffe": (nuit_6 - real_dt.timedelta(minutes=100)).isoformat(),
           "temperature_arret": 20.0, "derive_max": 0.3, "debut_chauffe": (nuit_6 - real_dt.timedelta(minutes=300)).isoformat(),
           "derniere_mesure": {"temperature": 20.30, "horodatage": (nuit_6 - real_dt.timedelta(minutes=15)).isoformat()}})
c1 = jouer(nuit_6, [(0, 20.32, False)])
c2 = jouer(nuit_6, [(15, 20.26, False)])
dd = zone_modele().get("derive_derniere", {})
print("   ancienne mesure en cours : %s puis %s | %s" % (c1, c2, dd))
check(c1 == ["inertie_apres_chauffe"] and dd.get("enregistree") is True and dd.get("derive") == 0.32,
      "mesure commencée par l'ancienne version poursuivie jusqu'au pic (+0,32 °C)")
# Cuisine (relevés réels) : arrêt à 20,52 °C à 21:20, cuisson → 22,23 °C à 21:39, relevés toutes les
# 2 à 6 min, humidité +5 points/h (sous le seuil de la vapeur). Ce n'est pas la dalle : mesure écartée.
repartir()
soir_11 = real_dt.datetime(2055, 1, 27, 21, 20, tzinfo=TZ)
jouer(soir_11, [(-60, 19.98, True), (-45, 20.10, True), (-30, 20.25, True), (-15, 20.40, True), (0, 20.52, True)])
c = jouer(soir_11, [(5, 20.84, False), (11, 21.44, False), (13, 21.81, False), (19, 22.23, False)])
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
print("   cuisson après l'arrêt : %s | mesure perturbée : %s" % (c, mp.get("derive_perturbee")))
check(mp.get("derive_max") is not None and zone_modele().get("derive_en_cours_depuis") is not None,
      "mesure de dérive commencée dès le premier relevé après l'arrêt, même rapproché (5 min)")
check(mp.get("derive_perturbee") == "montee_rapide", "+1,7 °C en 20 min : montée trop rapide pour la dalle, mesure marquée")
jouer(soir_11, [(35, 22.10, False), (50, 21.95, False)])
dd = zone_modele().get("derive_derniere", {})
check(dd.get("ecartee") == "montee_rapide" and zone_modele().get("derive_apres_arret") is None,
      "cuisson : dérive écartée, rien d'appris (l'arrêt anticipé n'est pas faussé)")

# Même cas vu par la version précédente : arrêt non traité (relevés rapprochés), puis relevé 45 min plus tard
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
soir_12 = real_dt.datetime(2055, 1, 28, 21, 20, tzinfo=TZ)
mp.update({"chauffe_en_cours": True, "fin_chauffe": soir_12.isoformat(), "temperature_fin_chauffe": 20.52,
           "debut_chauffe": (soir_12 - real_dt.timedelta(hours=7)).isoformat(),
           "derniere_mesure": {"temperature": 22.23, "horodatage": (soir_12 + real_dt.timedelta(minutes=19)).isoformat()}})
jouer(soir_12, [(90, 21.85, False)])
check(mp.get("derive_perturbee") == "montee_rapide",
      "reprise 90 min après l'arrêt (1,1 °C/h en moyenne) : le relevé précédent, +1,7 °C en 19 min, marque la mesure")
# Dérive réelle de dalle (0,78 °C/h la 1re demi-heure) : jamais marquée
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
nuit_7 = real_dt.datetime(2055, 1, 29, 1, 0, tzinfo=TZ)
jouer(nuit_7, [(0, 20.00, True), (15, 20.10, True), (30, 20.33, True)])
jouer(nuit_7, [(45, 20.53, False), (60, 20.72, False), (75, 20.83, False), (90, 20.90, False), (105, 20.92, False),
               (120, 20.85, False)])
dd = zone_modele().get("derive_derniere", {})
check(dd.get("enregistree") is True and dd.get("derive") == 0.59, "dérive rapide mais plausible (0,8 °C/h) : enregistrée (+0,59 °C)")

# Mesure commencée avant la publication : publiée au relevé suivant
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
nuit_8 = real_dt.datetime(2055, 1, 30, 22, 0, tzinfo=TZ)
mp.update({"chauffe_en_cours": False, "fin_chauffe": (nuit_8 - real_dt.timedelta(minutes=120)).isoformat(),
           "temperature_arret": 20.29, "derive_max": 0.65, "derive_pic": (nuit_8 - real_dt.timedelta(minutes=15)).isoformat(),
           "derniere_mesure": {"temperature": 20.94, "horodatage": (nuit_8 - real_dt.timedelta(minutes=15)).isoformat()}})
jouer(nuit_8, [(0, 21.00, False)])
check(zone_modele().get("derive_en_cours_depuis") == mp["fin_chauffe"], "mesure en cours sans publication : publiée pour le régulateur")

# --- Contrôle du pilotage : une chauffe ne compte que si une tête de la zone confirme son ouverture.
#     Sans ce contrôle, une zone dont la tête reste fermée (HA affichant 30 °C) serait comptée en chauffe.
print("\nCHAUFFE CONFIRMÉE PAR LES TÊTES")


def regulateur_eau(relais_depuis, relais, vanne, eau, eau_depuis=None, anomalie=False, journal=None):
    st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": relais,
                                 "relais_depuis": relais_depuis.isoformat() if relais_depuis else None,
                                 "zones": {PV: {"vanne_ouverte": vanne, "fenetre": "non", "eau": eau,
                                                "eau_depuis": eau_depuis.isoformat() if eau_depuis else None,
                                                "anomalie_tete": anomalie}}}
    st.attrs[g["REGULATEUR_MEMOIRE"]] = {"journal": journal or []}


def releve(quand, valeur):
    Clock.t = quand
    st.values[g["ZONES"][PV]["sonde"]] = "%.2f" % valeur
    g["cycle"](PV, valeur, Clock.t)
    return st.attrs[g["MEMOIRE"]]["zones"][PV]["dernier_classement"]


repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
soir = real_dt.datetime(2055, 2, 5, 21, 0, tzinfo=TZ)            # nuit : aucun soleil
minute = real_dt.timedelta(minutes=1)
regulateur_eau(None, False, False, "fermee")
releve(soir, 18.00)
regulateur_eau(soir + 5 * minute, True, True, "non_confirmee")   # vanne commandée à 21:00, relais à 21:05, tête au repos
c1 = releve(soir + 15 * minute, 18.00)
c2 = releve(soir + 30 * minute, 17.99)
check(c1 == "tete_ne_suit_pas" and c2 == "tete_ne_suit_pas", "tête non confirmée, chaudière en marche : mesures écartées")
check(not mp.get("chauffe_en_cours"), "aucune chauffe comptée tant que la tête ne confirme pas")
regulateur_eau(soir + 5 * minute, True, True, "confirmee", eau_depuis=soir + 40 * minute)
c3 = releve(soir + 45 * minute, 17.99)
check(mp.get("chauffe_en_cours") and mp.get("debut_chauffe") == (soir + 40 * minute).isoformat(),
      "chauffe comptée depuis la confirmation de la tête (21:40), pas depuis le relais (21:05)")
releve(soir + 60 * minute, 17.99)
retard_avant = zone_modele().get("retard_reponse_min_n", 0)
releve(soir + 75 * minute, 18.12)
print("   retard mesuré : %s min" % zone_modele().get("retard_reponse_min"))
check(zone_modele().get("retard_reponse_min_n", 0) == retard_avant + 1
      and 30 <= zone_modele().get("retard_reponse_min", 0) <= 40,
      "retard du plancher compté depuis l'eau confirmée (35 min, et non 70 min)")

# Chauffe déjà comptée depuis 21:23 avec une « réaction » vue tête fermée ;
# le régulateur signale la tête à 21:28. La réaction est guettée de nouveau et son retard n'est pas enregistré.
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
nuit = real_dt.datetime(2055, 2, 6, 21, 0, tzinfo=TZ)
mp.update({"chauffe_en_cours": True, "depart_froid": True, "debut_chauffe": (nuit + 23 * minute).isoformat(),
           "temperature_debut_chauffe": 13.68, "reaction_vue": True, "reaction_perturbee": False,
           "fin_chauffe": (nuit + 46 * minute).isoformat(), "temperature_fin_chauffe": 13.76,
           "derniere_mesure": {"temperature": 13.76, "horodatage": (nuit + 46 * minute).isoformat()}})
signalement = [{"heure": (nuit + 28 * minute).isoformat(), "zone": PV, "evenement": "TETE_NE_SUIT_PAS",
                "detail": "commandée ouverte mais rapporte repos"}]
regulateur_eau(nuit + 23 * minute, True, True, "confirmee", eau_depuis=nuit + 18 * minute, journal=signalement)
c1 = releve(nuit + 61 * minute, 13.75)
c2 = releve(nuit + 76 * minute, 13.75)
check(c1 == "chauffe_avant_reaction" and c2 == "chauffe_avant_reaction",
      "tête signalée pendant la chauffe : les relevés d'avant la vraie réaction ne comptent plus dans la vitesse")
n_retard = zone_modele().get("retard_reponse_min_n", 0)
c3 = releve(nuit + 91 * minute, 13.86)
c4 = releve(nuit + 106 * minute, 13.97)
check(c3 == "chauffe" and c4 == "chauffe", "la montée réelle est ensuite mesurée")
check(zone_modele().get("retard_reponse_min_n", 0) == n_retard, "retard de cette chauffe non enregistré (départ incertain)")

# Tête restée ouverte alors que la vanne est commandée fermée, chaudière en marche pour une autre zone : rien d'appris.
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
nuit = real_dt.datetime(2055, 2, 7, 23, 0, tzinfo=TZ)
regulateur_eau(None, False, False, "fermee")
releve(nuit, 19.00)
regulateur_eau(nuit, True, False, "non_fermee")
pertes_avant = mp["pertes"]["n"]
c1 = releve(nuit + 20 * minute, 18.99)
check(c1 == "tete_ne_suit_pas" and mp["pertes"]["n"] == pertes_avant, "tête ouverte non commandée : ni pertes ni chauffe")
# Pièce de vie : le salon chauffe mais la tête du séjour est signalée : relevés écartés.
regulateur_eau(nuit, True, True, "confirmee", eau_depuis=nuit, anomalie=True)
c2 = releve(nuit + 40 * minute, 19.05)
check(c2 == "tete_ne_suit_pas", "une des deux têtes signalée : relevés écartés")
# Chauffe pendant laquelle une tête a été signalée, puis arrêt : la dérive qui suit n'est pas enregistrée.
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
nuit = real_dt.datetime(2055, 2, 8, 22, 0, tzinfo=TZ)
regulateur_eau(nuit, True, True, "confirmee", eau_depuis=nuit)
releve(nuit, 19.00)
releve(nuit + 15 * minute, 19.00)
releve(nuit + 30 * minute, 19.20)
releve(nuit + 45 * minute, 19.40)
regulateur_eau(nuit, True, True, "confirmee", eau_depuis=nuit, anomalie=True)
releve(nuit + 60 * minute, 19.60)
regulateur_eau(nuit, False, False, "fermee")
for minutes, valeur in [(75, 19.85), (90, 19.95), (105, 20.00), (120, 20.01), (135, 19.98), (150, 19.94)]:
    releve(nuit + minutes * minute, valeur)
dd = zone_modele().get("derive_derniere", {})
check(dd.get("enregistree") is False and dd.get("ecartee") == "tete_ne_suit_pas",
      "dérive après une chauffe où une tête n'a pas suivi : écartée")
# Version précédente du régulateur (pas d'état de l'eau publié) : comportement d'avant.
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True, "relais_depuis": nuit.isoformat(),
                             "zones": {PV: {"vanne_ouverte": True, "fenetre": "non"}}}
check(g["zone_en_chauffe"](PV) is True, "sans état de l'eau publié : vanne commandée et relais suffisent (comme avant)")
st.attrs[g["REGULATEUR_MEMOIRE"]] = {}
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}

# --- Piles et variations brusques : mesures mises de côté par le régulateur
print("\nPILES ET VARIATIONS BRUSQUES")
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
base = real_dt.datetime(2055, 2, 10, 22, 0, tzinfo=TZ)
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {PV: {"temperature": 18.0, "source_temperature": "sonde"}}}
releve(base, 18.00)
releve(base + 15 * minute, 18.00)
n_pertes = mp["pertes"]["n"]
# a) Saut de +0,8 °C en 15 min, pas encore jugé par le régulateur (temperature retenue = 18.0) : écarté d'office.
check(releve(base + 30 * minute, 18.80) == "variation_brusque" and mp["pertes"]["n"] == n_pertes,
      "saut de 0,8 °C en 15 min : écarté, aucun point de pertes ajouté")
check(mp["derniere_mesure"]["temperature"] == 18.00, "la mesure sautée ne devient pas la référence des relevés")
# b) Décision du régulateur : en attente.
st.attrs[g["REGULATEUR"]]["zones"][PV] = {"temperature": 18.0, "source_temperature": "derniere_valeur_validee",
                                         "mesure_ecartee": "variation_brusque"}
check(releve(base + 45 * minute, 18.80) == "variation_brusque" and mp["pertes"]["n"] == n_pertes, "mesure en attente : écartée")
# c) Retour à la normale : mesure apprise de nouveau.
st.attrs[g["REGULATEUR"]]["zones"][PV] = {"temperature": 18.0, "source_temperature": "sonde", "mesure_ecartee": None}
check(releve(base + 60 * minute, 17.95) not in ("variation_brusque", "piles"), "écart ignoré : la mesure suivante est apprise")
# d) Montée normale (0,2 °C par relevé) : jamais écartée.
st.attrs[g["REGULATEUR"]]["zones"][PV] = {"temperature": 17.95, "source_temperature": "sonde", "mesure_ecartee": None}
check(releve(base + 75 * minute, 18.15) not in ("variation_brusque", "piles"), "variation de 0,2 °C : non touchée")
# e) Piles : mesure écartée, mesure de dérive en cours perturbée, série repartie.
mp["derive_max"] = 0.1
st.attrs[g["REGULATEUR"]]["zones"][PV] = {"temperature": 18.15, "source_temperature": "derniere_mesure_avant_piles",
                                         "mesure_ecartee": "piles"}
check(releve(base + 90 * minute, 12.00) == "piles", "piles : mesure écartée")
check(mp.get("derive_perturbee") == "piles", "piles : la mesure de dérive en cours est écartée (raison « piles »)")
check(mp["derniere_mesure"] == {}, "piles : la série repart d'une première mesure")
st.attrs[g["REGULATEUR"]]["zones"][PV] = {"temperature": 18.2, "source_temperature": "sonde", "mesure_ecartee": None}
check(releve(base + 150 * minute, 18.20) == "premiere_mesure", "après la période : première mesure, puis apprentissage normal")
# f) Sonde extérieure mise de côté par le régulateur : Météo-France.
st.attrs[g["METEO"]] = {"temperature": 4.0}
st.values[g["SONDE_EXTERIEURE"]] = "6.0"
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}, "sonde_exterieure_ecartee": True}
check(g["temperature_exterieure"](Clock.t) == (4.0, "meteo_france"), "piles de la sonde extérieure : Météo-France")
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
st.attrs[g["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}

# --- Retard jusqu'à la remontée, vitesse du cycle, hausse après l'arrêt (cycle synthétique)
print("\nLOT L : RETARD JUSQU'À LA REMONTÉE ET VITESSE DU CYCLE")
st.values[g["NUAGES"]] = "20"
st.values[g["SONDE_EXTERIEURE"]] = "2.0"
st.attrs[g["METEO"]] = {"temperature": 2.0}
# Creux de 0,2 °C pendant 90 min, remontée de 0,15 °C/h pendant 60 min, arrêt, hausse de +0,5 °C en 3 h.
CREUX = [(0, 19.00), (15, 18.95), (30, 18.90), (45, 18.85), (60, 18.82), (75, 18.80), (90, 18.80), (105, 18.84),
         (120, 18.88), (135, 18.92), (150, 18.95)]
APRES = [(165, 19.05), (180, 19.15), (210, 19.28), (240, 19.38), (270, 19.43), (300, 19.45), (330, 19.45),
         (360, 19.44), (390, 19.44), (420, 19.43), (450, 19.43)]
def cycle_l(debut, creux=CREUX, apres=APRES, fenetre_a=None):
    jouer(debut, [(m, v, True) for m, v in creux])
    if fenetre_a is not None:
        pass
    jouer(debut, [(m, v, False) for m, v in apres])
repartir()
nuit_l = real_dt.datetime(2055, 1, 28, 0, 0, tzinfo=TZ)
cycle_l(nuit_l)
zl = zone_modele()
print("   retard remontée %s (froide %s) | ancien retard %s | vitesse cycle %s | dérive %s"
      % (zl.get("retard_remontee_min"), zl.get("retard_remontee_froide_min"), zl.get("retard_reponse_min"),
         zl.get("vitesse_cycle"), zl.get("derive_apres_arret")))
check(zl.get("retard_remontee_min") == 90.0 and zl.get("retard_remontee_min_n") == 1,
      "retard jusqu'à la remontée : 90 min (début de chauffe -> creux), pas le bruit du début")
check(zl.get("retard_remontee_froide_min") == 90.0 and zl.get("retard_remontee_tiede_min") is None, "départ à froid : clé froide seulement")
check(zl.get("retard_reponse_min") == 105.0,
      "ancien retard toujours calculé comme avant (%s min : premier relevé à plus de 0,05 °C/h)" % zl.get("retard_reponse_min"))
check(zl.get("vitesse_cycle") == 0.15 and zl.get("vitesse_cycle_n") == 1, "vitesse du cycle : (18,95 - 18,80) / 1 h = 0,15 °C/h")
check(zl.get("derive_apres_arret") == 0.5 and zl["derive_derniere"]["enregistree"] is True,
      "hausse après l'arrêt : +0,5 °C, pic à + 2 h 15 enregistrée malgré le plateau de 90 min")
# Remontée jamais confirmée (moins de 0,1 °C au-dessus du minimum) : ni retard ni vitesse
repartir()
cycle_l(nuit_l + real_dt.timedelta(days=1), creux=[(0, 19.00), (15, 18.95), (30, 18.90), (45, 18.85), (60, 18.84), (75, 18.88),
                                                   (90, 18.90)])
zl = zone_modele()
check(zl.get("retard_remontee_min") is None and zl.get("vitesse_cycle") is None, "remontée de 0,05 °C seulement : rien d'enregistré")
# Moins de 30 min entre le creux et l'arrêt : pas de vitesse, mais retard enregistré
repartir()
cycle_l(nuit_l + real_dt.timedelta(days=2), creux=[(0, 19.00), (15, 18.95), (30, 18.90), (45, 18.85), (60, 18.80), (75, 18.91)])
zl = zone_modele()
check(zl.get("retard_remontee_min") == 60.0 and zl.get("vitesse_cycle") is None,
      "arrêt 15 min après le creux : retard enregistré (60 min), pas de vitesse (30 min exigées)")
# Fenêtre ouverte pendant la chauffe : ni retard ni vitesse
repartir()
jouer(nuit_l + real_dt.timedelta(days=3), [(m, v, True) for m, v in CREUX[:5]])
jouer(nuit_l + real_dt.timedelta(days=3), [(75, 18.80, True)], fenetre="ouverte")
jouer(nuit_l + real_dt.timedelta(days=3), [(m, v, True) for m, v in CREUX[6:]])
jouer(nuit_l + real_dt.timedelta(days=3), [(m, v, False) for m, v in APRES])
zl = zone_modele()
check(zl.get("retard_remontee_min") is None and zl.get("vitesse_cycle") is None, "fenêtre ouverte pendant la chauffe : cycle mis de côté")
# Soleil pendant la chauffe : ni retard ni vitesse (même test que pour l'ancien retard)
repartir()
soir_l = real_dt.datetime(2055, 6, 22, 15, 0, tzinfo=TZ)
st.values[g["NUAGES"]] = "0"
cycle_l(soir_l)
zl = zone_modele()
check(zl.get("retard_remontee_min") is None and zl.get("vitesse_cycle") is None, "soleil pendant la chauffe : ni retard ni vitesse du cycle")
st.values[g["NUAGES"]] = "20"
# Tête douteuse : cycle mis de côté
repartir()
mp = st.attrs[g["MEMOIRE"]]["zones"][PV]
jouer(nuit_l + real_dt.timedelta(days=5), [(m, v, True) for m, v in CREUX[:3]])
mp["chauffe_douteuse"] = True
jouer(nuit_l + real_dt.timedelta(days=5), [(m, v, True) for m, v in CREUX[3:]])
jouer(nuit_l + real_dt.timedelta(days=5), [(m, v, False) for m, v in APRES])
zl = zone_modele()
check(zl.get("retard_remontee_min") is None and zl.get("vitesse_cycle") is None, "tête douteuse : cycle mis de côté")
# Lissage : deuxième cycle identique -> n = 2, valeur inchangée
repartir()
cycle_l(nuit_l + real_dt.timedelta(days=6))
cycle_l(nuit_l + real_dt.timedelta(days=7))
zl = zone_modele()
check(zl.get("retard_remontee_min_n") == 2 and zl.get("vitesse_cycle_n") == 2 and zl.get("vitesse_cycle") == 0.15,
      "deux cycles identiques : n = 2 pour le retard et la vitesse")
repartir()

# ============================================================
# BRANCHEMENT SUR LA FICHE : volets facultatifs, position, humidité, sonde extérieure, fiche invalide
# ============================================================
print("\nFICHE : OPTIONS ET CAS LIMITES")
import copy


def variante_fiche(modif):
    brut = copy.deepcopy(FICHE_BRUTE)
    modif(brut)
    return brut


def preparer(etat, espace, exterieur=5.0):
    """Réglages communs d'un module neuf : apprentissage actif, régulateur sans zone, météo."""
    etat.values.update({"input_boolean.chauffage_learning_enable": "on",
                        "input_boolean.chauffage_apprentissage_perturbe": "off"})
    etat.values[espace["NUAGES"]] = "20"
    etat.attrs[espace["REGULATEUR"]] = {"mode": "SIMULATION_AUCUNE_COMMANDE", "zones": {}}
    etat.attrs[espace["LEARNING_GUARD"]] = {}
    etat.attrs[espace["METEO"]] = {"temperature": exterieur}
    if espace["SONDE_EXTERIEURE"] is not None:
        etat.values[espace["SONDE_EXTERIEURE"]] = "%.1f" % exterieur


def deux_mesures(etat, espace, debut, t1, t2, humidites=None):
    """Deux relevés de la pièce de vie à 20 min ; renvoie le classement du second."""
    sonde = espace["ZONES"][ZONE]["sonde"]
    if humidites is not None:
        etat.values[espace["ZONES"][ZONE]["humidite"]] = humidites[0]
    Clock.t = debut
    etat.values[sonde] = "%.2f" % t1
    espace["cycle"](ZONE, t1, debut)
    if humidites is not None:
        etat.values[espace["ZONES"][ZONE]["humidite"]] = humidites[1]
    Clock.t = debut + real_dt.timedelta(minutes=20)
    etat.values[sonde] = "%.2f" % t2
    espace["cycle"](ZONE, t2, Clock.t)
    return etat.attrs[espace["MEMOIRE"]]["zones"][ZONE]["dernier_classement"]


NUIT = real_dt.datetime(2055, 2, 10, 2, 0, tzinfo=TZ)
MIDI = real_dt.datetime(2055, 2, 10, 12, 0, tzinfo=TZ)

# --- Sans volets (options.volets: false) : vitrages toujours découverts, jamais « volet_indisponible »
st_sv, g_sv = charger_module(variante_fiche(lambda b: b["options"].update({"volets": False})))
preparer(st_sv, g_sv)
check(all(v[2] is None for z in g_sv["ZONES"].values() for v in z["vitrages"]), "sans volets : aucun volet lu dans les vitrages")
Clock.t = MIDI
ouvert_sv = g_sv["ensoleillement"](ZONE, MIDI, 20.0)
check(ouvert_sv is not None and ouvert_sv > 0.1, "sans volets : apport solaire calculé sans aucun état de volet")
st.values["cover.test_piece_de_vie_1"] = st.values["cover.test_piece_de_vie_2"] = "open"
st.attrs["cover.test_piece_de_vie_1"] = st.attrs["cover.test_piece_de_vie_2"] = {"current_position": 100}
check(abs(ouvert_sv - g["ensoleillement"](ZONE, MIDI, 20.0)) < 1e-9, "sans volets : même apport que toutes les baies ouvertes")
check(g_sv["signature_volets"](ZONE) == "", "sans volets : aucune signature de volet")
classement = deux_mesures(st_sv, g_sv, MIDI, 19.0, 19.2)
check(classement != "volet_indisponible", "sans volets : jamais « volet_indisponible » (classement : %s)" % classement)

# --- Position de la maison absente (zone.home sans coordonnées)
st_np, g_np = charger_module(FICHE_BRUTE, position=False)
preparer(st_np, g_np)
Clock.t = MIDI
check(g_np["position_maison"]() is None, "zone.home absente : position inconnue")
check(g_np["ensoleillement"](ZONE, MIDI, 20.0) == 0.0, "position inconnue : apport solaire nul (aucun apport supposé)")
classement = deux_mesures(st_np, g_np, NUIT, 19.5, 19.45)
check(classement == "position_inconnue", "position inconnue : rien n'est appris (classement : %s)" % classement)
check(st_np.attrs[g_np["MODELE"]].get("position_inconnue") is True, "position inconnue publiée dans le modèle")
check(st_np.attrs[g_np["SOLAIRE"]].get("position_inconnue") is True, "position inconnue publiée avec la prévision solaire")
st_np.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
check(g_np["position_maison"]() == [47.0, 2.0], "position retrouvée dès que zone.home la donne")
st_np.attrs["zone.home"] = {}
check(g_np["position_maison"]() == [47.0, 2.0], "position gardée en cache une fois lue")
check(st.attrs[g["MODELE"]].get("position_inconnue") is False, "position connue : publiée à faux")

# --- Humidité désactivée : mesures gardées malgré une montée d'humidité
def sans_humidite(b):
    b["options"]["humidite"] = False
    b["options"]["piece_reference_humidite"] = None
    for cle in b["pieces"]:
        b["pieces"][cle]["douche"] = False
        b["pieces"][cle]["occupation_nuit"] = False


st_sh, g_sh = charger_module(variante_fiche(sans_humidite))
preparer(st_sh, g_sh)
check(all(z["humidite"] is None for z in g_sh["ZONES"].values()), "options.humidite faux : aucune sonde d'humidité lue")
classement = deux_mesures(st_sh, g_sh, NUIT, 19.5, 19.45, humidites=("50", "70"))
check(classement == "pertes", "humidité désactivée : mesure gardée malgré +20 points (classement : %s)" % classement)
st_ah, g_ah = charger_module(FICHE_BRUTE)
preparer(st_ah, g_ah)
classement = deux_mesures(st_ah, g_ah, NUIT, 19.5, 19.45, humidites=("50", "70"))
check(classement == "humidite_rapide", "humidité activée : même montée écartée (classement : %s)" % classement)

# --- Sonde extérieure absente de la fiche : Météo-France seule
st_se, g_se = charger_module(variante_fiche(lambda b: b["exterieur"].update({"sonde": None})))
preparer(st_se, g_se, exterieur=7.5)
st_se.values["sensor.test_exterieur_temperature"] = "-10.0"      # ne doit pas être lue
Clock.t = NUIT
check(g_se["SONDE_EXTERIEURE"] is None, "fiche sans sonde extérieure : constante à None")
check(g_se["temperature_exterieure"](NUIT) == (7.5, "meteo_france"), "sans sonde extérieure : Météo-France")
check(g["temperature_exterieure"](NUIT)[1] in ("sonde_exterieure", "meteo_france"), "avec sonde extérieure : règle habituelle conservée")

# --- Entités météo facultatives absentes (nuages)
st_sn, g_sn = charger_module(variante_fiche(lambda b: b["meteo"].update({"nuages": None, "uv": None})))
check(g_sn["NUAGES"] is None and g_sn["safe_state"](g_sn["NUAGES"]) is None, "sans capteur de nuages : lecture à None, aucune exception")

# --- g_transmis « auto » : faux sous 1 m² de vitrage, vrai au-dessus ; transmission d'un volet fermé par vitrage
check(g["ZONES"]["salle_de_bain"].get("g_transmis") is False and g["ZONES"]["chambre_1"].get("g_transmis") is False,
      "g_transmis auto : faux pour les pièces à moins de 1 m² de vitrage")
check("g_transmis" not in g["ZONES"]["piece_de_vie"] and "g_transmis" not in g["ZONES"]["cuisine"],
      "g_transmis auto : transmis pour les grandes baies")


def volets_a_moitie(b):
    for w in b["pieces"]["piece_de_vie"]["fenetres"]:
        w["transmission_volet_ferme"] = 0.5


st_tv, g_tv = charger_module(variante_fiche(volets_a_moitie))
preparer(st_tv, g_tv)
Clock.t = MIDI
for volet in ["cover.test_piece_de_vie_1", "cover.test_piece_de_vie_2"]:
    st_tv.values[volet] = "closed"
    st_tv.attrs[volet] = {"current_position": 0}
ferme_tv = g_tv["ensoleillement"](ZONE, MIDI, 20.0)
check(abs(ferme_tv - 0.5 * ouvert_sv) < 0.02 * ouvert_sv, "volet fermé : transmission propre au vitrage (50 %) et non la valeur par défaut")

# --- Pièce de référence de l'humidité
check(g["REFERENCE_HUMIDITE"] == "piece_de_vie", "référence d'humidité : pièce de la fiche")
st_rf, g_rf = charger_module(variante_fiche(lambda b: b["options"].update({"piece_reference_humidite": "cuisine"})))
check(g_rf["REFERENCE_HUMIDITE"] == "cuisine", "référence d'humidité : autre pièce choisie dans la fiche")

# --- Déclencheurs dérivés de la fiche
check(g["DECLENCHEURS_SONDES"][0] == "input_boolean.chauffage_general" and len(g["DECLENCHEURS_SONDES"]) == 6,
      "déclencheurs : interrupteur général + une sonde par pièce")
check(g["DECLENCHEURS_SONDES"][1:] == [g["ZONES"][z]["sonde"] for z in g["ZONES"]], "déclencheurs : sondes de la fiche")

# --- Empreinte de la fiche publiée
check(st.attrs[g["MODELE"]].get("empreinte_fiche") == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0,
      "l'état du modèle publie l'empreinte de la fiche")
check(st.attrs[g["SOLAIRE"]].get("empreinte_fiche") == g["EMPREINTE_FICHE"], "la prévision solaire publie l'empreinte de la fiche")

# --- Fiche invalide : aucune action, aucune exception
st_inv, g_inv = charger_module(None)
check(bool(g_inv["ERREURS_FICHE"]) and g_inv["ZONES"] == {}, "fiche absente : erreurs relevées, aucune zone")
g_inv["nouvelle_mesure"](var_name="sensor.test_piece_de_vie_temperature", value="19.0")
g_inv["apprentissage_periodique"]()
g_inv["chauffage_apprentissage_reinitialiser"]()
g_inv["chauffage_apprentissage_amorcer_solaire"](zone=ZONE, gain=0.2)
check(st_inv.attrs.get(g_inv["MODELE"], {}).get("zones") == {} and st_inv.attrs.get(g_inv["MEMOIRE"], {}).get("zones") is None,
      "fiche invalide : aucun apprentissage, rien d'écrit")

# --- Émetteur radiateurs : constantes lues dans la fiche
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    fiche_rad = yaml.safe_load(f)
st_rd, g_rd = charger_module(fiche_rad)
check(g_rd["VITESSE_MAX"] == 6.0 and g_rd["DERIVE_VITESSE_MAX"] == 4.0 and g_rd["RESTITUTION_DALLE_MIN"] == 90.0
      and g_rd["DERIVE_PLATEAU_MIN"] == 30.0 and g_rd["SAUT_BRUSQUE_C"] == 1.0 and g_rd["DALLE_FROIDE_MIN"] == 0.0,
      "radiateurs : constantes de l'émetteur reprises par le module")
check(g_rd["DERIVE_MESURE_MAX_MIN"] == g_rd["RESTITUTION_DALLE_MIN"], "radiateurs : durée maximale de dérive dérivée de la restitution")
check(g["VITESSE_MAX"] == 3.0 and g["RESTITUTION_DALLE_MIN"] == 360.0 and g["SAUT_BRUSQUE_C"] == 0.5,
      "plancher : constantes d'origine retrouvées")


# --- Modes de chauffe : têtes en rôle « consigne », chaudière autonome (lot M5)
print("\nRÔLE CONSIGNE ET CHAUDIÈRE AUTONOME")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_consigne_autonome.yaml"), encoding="utf-8") as f:
    fiche_consigne = yaml.safe_load(f)
st_c, g_c = charger_module(fiche_consigne)
ZC = "bureau"
st_c.values.update({"input_boolean.chauffage_learning_enable": "on", "input_boolean.chauffage_apprentissage_perturbe": "off"})
st_c.attrs[g_c["LEARNING_GUARD"]] = {}
st_c.attrs[g_c["METEO"]] = {"temperature": 2.0}
check(g_c["COMMANDE"] == "aucune" and g_c["ROLES"][ZC] == "consigne", "fiche consigne : commande « aucune » et rôle « consigne » lus")
check(g["COMMANDE"] == "relais" and g["ROLES"]["piece_de_vie"] == "vanne", "fiche plancher : défauts « relais » et « vanne »")
nuit_c = real_dt.datetime(2055, 3, 5, 22, 0, tzinfo=TZ)


def regl_c(st_x, g_x, eau, cible, journal=None, relais=True):
    st_x.attrs[g_x["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": relais, "relais_depuis": nuit_c.isoformat(),
                                    "zones": {ZC: {"vanne_ouverte": True, "chauffe": True, "fenetre": "non", "eau": eau,
                                                   "eau_depuis": nuit_c.isoformat(), "cible_optimisee": cible,
                                                   "role_tetes": "consigne"}}}
    st_x.attrs[g_x["REGULATEUR_MEMOIRE"]] = {"journal": journal or []}


def rel_c(st_x, g_x, minutes, valeur):
    Clock.t = nuit_c + minutes * minute
    st_x.values[g_x["ZONES"][ZC]["sonde"]] = "%.2f" % valeur
    g_x["cycle"](ZC, valeur, Clock.t)
    return st_x.attrs[g_x["MEMOIRE"]]["zones"][ZC]["dernier_classement"]


def serie_chauffe(cible, eau="confirmee"):
    """Chauffe de 18,0 °C à ~19,2 °C par relevés de 15 min ; renvoie les classements."""
    st_x, g_x = charger_module(fiche_consigne)
    st_x.values.update({"input_boolean.chauffage_learning_enable": "on", "input_boolean.chauffage_apprentissage_perturbe": "off"})
    st_x.attrs[g_x["LEARNING_GUARD"]] = {}
    st_x.attrs[g_x["METEO"]] = {"temperature": 2.0}
    regl_c(st_x, g_x, eau, cible)
    cl = []
    for i, valeur in enumerate([18.0, 18.0, 18.1, 18.3, 18.5, 18.7, 18.9, 19.1]):
        cl.append(rel_c(st_x, g_x, 15 * i, valeur))
    return st_x, g_x, cl


st_a, g_a, cl_a = serie_chauffe(cible=22.0)
check("chauffe" in cl_a and "chauffe_tete_regule" not in cl_a, "consigne : cible loin au-dessus de la pièce, vitesse apprise (%s)" % cl_a)
n_loin = st_a.attrs[g_a["MEMOIRE"]]["zones"][ZC]["chauffe"]["n"]
st_b, g_b, cl_b = serie_chauffe(cible=19.2)
n_pres = st_b.attrs[g_b["MEMOIRE"]]["zones"][ZC]["chauffe"]["n"]
check("chauffe_tete_regule" in cl_b and n_pres < n_loin,
      "consigne : cible à moins de 0,5 °C de la pièce au début du segment, vitesse ignorée (%s ; n %s contre %s)" % (cl_b, n_pres, n_loin))
st_n, g_n, cl_n = serie_chauffe(cible=None)
check("chauffe_tete_regule" in cl_n and "chauffe" not in cl_n, "consigne : cible inconnue, vitesse mise de côté (rien de supposé)")
# Zone vanne : aucune restriction (même série, même cible proche)
fiche_vanne = copy.deepcopy(fiche_consigne)
fiche_vanne["tetes"]["role"] = "vanne"
fiche_vanne["tetes"]["confirmation"] = "hvac_action"
for _piece in fiche_vanne["pieces"].values():
    for _tete in _piece["tetes"]:
        for _cle in ["sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"]:
            _tete.pop(_cle, None)
st_v, g_v = charger_module(fiche_vanne)
st_v.values.update({"input_boolean.chauffage_learning_enable": "on", "input_boolean.chauffage_apprentissage_perturbe": "off"})
st_v.attrs[g_v["LEARNING_GUARD"]] = {}
st_v.attrs[g_v["METEO"]] = {"temperature": 2.0}
regl_c(st_v, g_v, "confirmee", 19.2)
cl_v = []
for i, valeur in enumerate([18.0, 18.0, 18.1, 18.3, 18.5, 18.7, 18.9, 19.1]):
    cl_v.append(rel_c(st_v, g_v, 15 * i, valeur))
check(g_v["ROLES"][ZC] == "vanne" and "chauffe_tete_regule" not in cl_v and "chauffe" in cl_v, "rôle vanne : vitesse apprise comme avant (%s)" % cl_v)

# eau « satisfaite » : ni chauffe, ni tête douteuse
st_s, g_s = charger_module(fiche_consigne)
regl_c(st_s, g_s, "satisfaite", 20.0)
check(g_s["zone_en_chauffe"](ZC) is False, "eau « satisfaite » : la zone n'est pas comptée en chauffe")
check(g_s["zone_tete_douteuse"](ZC) is False, "eau « satisfaite » : pas de tête douteuse")
regl_c(st_s, g_s, "non_confirmee", 20.0)
check(g_s["zone_tete_douteuse"](ZC) is True, "témoin : « non_confirmee » reste une tête douteuse")
regl_c(st_s, g_s, "confirmee", 20.0)
check(g_s["zone_en_chauffe"](ZC) is True, "chaudière autonome : demande de chaleur + eau confirmée = zone en chauffe")

# Chaudière autonome : « chauffe sans effet » écarte le cycle en cours (rien à couper côté relais)
st_d, g_d = charger_module(fiche_consigne)
for cle, valeur in {"input_boolean.chauffage_learning_enable": "on", "input_boolean.chauffage_apprentissage_perturbe": "off"}.items():
    st_d.values[cle] = valeur
st_d.attrs[g_d["LEARNING_GUARD"]] = {}
st_d.attrs[g_d["METEO"]] = {"temperature": 2.0}
regl_c(st_d, g_d, "confirmee", 22.0)
for i, valeur in enumerate([18.0, 18.0, 18.0]):
    rel_c(st_d, g_d, 15 * i, valeur)
md = st_d.attrs[g_d["MEMOIRE"]]["zones"][ZC]
check(md.get("chauffe_en_cours") and not md.get("cycle_perturbe"), "cycle en cours, non perturbé avant le défaut")
journal_d = [{"heure": (nuit_c + 40 * minute).isoformat(), "zone": "chaudiere", "evenement": "CHAUFFE_SANS_EFFET", "detail": "essai"}]
regl_c(st_d, g_d, "confirmee", 22.0, journal=journal_d)
rel_c(st_d, g_d, 45, 18.0)
check(md.get("cycle_perturbe") and md.get("reaction_perturbee") and md.get("chauffe_douteuse"),
      "commande « aucune » : « chauffe sans effet » marque le cycle perturbé pour l'apprentissage")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
