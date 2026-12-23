"""Banc d'essai du module gaz : heures de marche par jour, kWh GRDF, base eau chaude, coût d'une heure de chauffe."""
import datetime as real_dt
import copy
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "gaz.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
# Prix de l'exemple du banc : 0,47 € pour 4,43 kWh (valeurs attendues plus bas).
PRIX_BANC = 0.47 / 4.43
FICHE_BRUTE["options"]["gaz"]["prix_kwh"] = PRIX_BANC
TZ = real_dt.timezone(real_dt.timedelta(hours=2))


class Clock:
    t = real_dt.datetime(2054, 10, 12, 10, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class State:
    def __init__(self):
        self.values, self.attrs = {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        return self.values.get(e)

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


def charger_module(fiche_brute):
    """Exécute gaz.py avec la fiche donnée ; renvoie (état simulé, espace de noms du module)."""
    etat = State()
    vus = []

    def declencheur(*a, **k):
        vus.append(a)
        return lambda f: f

    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": declencheur,
              "DECLENCHEURS_VUS": vus, "datetime": FakeDatetime, "timedelta": real_dt.timedelta,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("gaz", espace)
    return etat, espace


st, g = charger_module(FICHE_BRUTE)

ok = True


def check(cond, msg):
    global ok
    print(("OK  " if cond else "ÉCHEC ") + msg)
    if not cond:
        ok = False


def a(h, m=0, jour=12):
    return real_dt.datetime(2054, 10, jour, h, m, tzinfo=TZ)


def attr():
    return st.attrs[g["GAZ"]]


def mem():
    return st.attrs[g["MEMOIRE"]]


# 1. Cumul du relais par journée gazière GRDF (06:00 -> 06:00) : marche 10:00 -> 12:30,
#    puis marche à cheval sur minuit (même journée gazière), puis à cheval sur 06:00.
st.values["switch.test_chaudiere"] = "off"
Clock.t = a(9)
g["cycle"]()
check(st.values[g["GAZ"]] == "en_attente", "sans données GRDF : état en_attente")
Clock.t = a(10)
g["gaz_relais"](value="on")
st.values["switch.test_chaudiere"] = "on"
Clock.t = a(11)
g["gaz_periodique"]()
Clock.t = a(12, 30)
g["gaz_relais"](value="off")
st.values["switch.test_chaudiere"] = "off"
check(abs(mem()["heures"]["2054-10-12"] - 2.5) < 1e-6, "2 h 30 de marche comptées le 2054-10-12 (avec un passage périodique au milieu)")
check(attr()["heures_marche_aujourdhui"] == 2.5, "heures du jour publiées")
Clock.t = a(23)
g["gaz_relais"](value="on")
Clock.t = a(1, 30, jour=13)
g["gaz_relais"](value="off")
check(abs(mem()["heures"]["2054-10-12"] - 5.0) < 1e-6, "marche 23:00 -> 01:30 : toute dans la journée gazière du 2054-10-12")
check("2054-10-13" not in mem()["heures"], "rien compté pour le 2054-10-13 avant 06:00")
check(attr()["heures_marche_aujourdhui"] == 5.0, "à 01:30, « aujourd'hui » = journée gazière du 2054-10-12")
Clock.t = a(5, jour=13)
g["gaz_relais"](value="on")
Clock.t = a(7, jour=13)
g["gaz_relais"](value="off")
check(abs(mem()["heures"]["2054-10-12"] - 6.0) < 1e-6, "marche 05:00 -> 07:00 : 1 h pour la journée gazière du 2054-10-12")
check(abs(mem()["heures"]["2054-10-13"] - 1.0) < 1e-6, "... et 1 h pour celle du 2054-10-13 (coupure à 06:00)")
check(attr()["heures_marche_aujourdhui"] == 1.0, "à 07:00, « aujourd'hui » = journée gazière du 2054-10-13")
check(g["jour_gazier"](a(5, 59, jour=13)) == "2054-10-12" and g["jour_gazier"](a(6, 0, jour=13)) == "2054-10-13",
      "journée gazière : 05:59 -> veille, 06:00 -> jour même")

# 2. Arrêt manqué pendant un arrêt de HA : coupé au dernier passage où le relais était vu allumé.
Clock.t = a(8, jour=13)
g["gaz_relais"](value="on")
Clock.t = a(8, 10, jour=13)
st.values["switch.test_chaudiere"] = "on"
g["gaz_periodique"]()
st.values["switch.test_chaudiere"] = "off"
Clock.t = a(11, jour=13)
g["gaz_demarrage"]()
check(abs(mem()["heures"]["2054-10-13"] - (1.0 + 10 / 60.0)) < 1e-3, "redémarrage relais éteint : seules les 10 min vues allumées comptent")
check(mem().get("allume_depuis") is None, "plus de marche en cours après le redémarrage")

# 3. Import de l'historique, puis données GRDF : base eau chaude et coût d'une heure de chauffe.
g["chauffage_gaz_importer_heures"](heures={"2054-10-05": 0, "2054-10-06": 0, "2054-10-07": 0,
                                           "2054-10-08": 0, "2054-10-10": 6.0, "2054-10-11": 7.43})
daily = [
    {"time_period": "11/10/2054", "energy_kwh": 3.0 + 7.43 * 9.0, "temperature_degC": 9.5, "type": "Mesuré"},
    {"time_period": "10/10/2054", "energy_kwh": 3.0 + 6.0 * 9.0, "temperature_degC": 11.0, "type": "Mesuré"},
    {"time_period": "08/10/2054", "energy_kwh": 3.09, "temperature_degC": 11.18, "type": "Mesuré"},
    {"time_period": "07/10/2054", "energy_kwh": 4.43, "temperature_degC": 15.83, "type": "Mesuré"},
    {"time_period": "06/10/2054", "energy_kwh": 3.81, "temperature_degC": 20.89, "type": "Mesuré"},
    {"time_period": "05/10/2054", "energy_kwh": 0.67, "temperature_degC": 20.75, "type": "Mesuré"},
    {"time_period": "04/10/2054", "energy_kwh": 9.0, "temperature_degC": 19.76, "type": "Mesuré"},
]
st.values["sensor.test_gazpar"] = "34546.2"
st.attrs["sensor.test_gazpar"] = {"daily": daily}
g["gaz_gazpar"]()
r = attr()
check(r["base_eau_chaude_kwh_jour"] == 3.0, "base eau chaude = moyenne des 4 jours sans chauffe connus (3,0 kWh), le 2054-10-04 sans heures connues est ignoré")
check(r["base_jours"] == 4, "4 jours de base")
check(r["kwh_par_heure_marche"] == 9.0, "9 kWh par heure de marche retrouvés")
check(abs(r["euros_par_heure_marche"] - 9.0 * PRIX_BANC) < 0.001, "euros par heure = kWh/h x prix")
check(st.values[g["GAZ"]] == r["euros_par_heure_marche"], "état = euros par heure de marche")
check(r["dernier_jour_grdf"] == "2054-10-11", "dernier jour GRDF")
ligne = [x for x in r["jours"] if x["jour"] == "2054-10-07"][0]
check(ligne["euros"] == 0.47, "4,43 kWh = 0,47 € (exemple)")
ligne = [x for x in r["jours"] if x["jour"] == "2054-10-11"][0]
check(ligne["kwh_chauffage"] == round(7.43 * 9.0, 2) and ligne["t_ext_grdf"] == 9.5, "jour de chauffe : kWh chauffage et température GRDF")

# 4. Le capteur ne montre plus les anciens jours : la mémoire les garde.
st.attrs["sensor.test_gazpar"] = {"daily": daily[:2]}
g["gaz_gazpar"]()
check("2054-10-05" in mem()["grdf"] and attr()["kwh_par_heure_marche"] == 9.0, "anciens relevés GRDF gardés en mémoire")

# 5. Données absentes ou abîmées : pas de plantage.
st.attrs["sensor.test_gazpar"] = {"daily": [None, {"time_period": "xx", "energy_kwh": "?"}, {"time_period": "12/10/2054"}]}
g["gaz_gazpar"]()
check(attr()["kwh_par_heure_marche"] == 9.0, "relevés illisibles ignorés")
st.attrs["sensor.test_gazpar"] = {}
g["gaz_periodique"]()
check(attr()["version"] == 2, "capteur Gazpar absent : publication normale")
check(appels == [], "aucun service appelé (lecture seule)")

# 6. Base eau chaude en saison de chauffe : jours à 0 kWh (absence) écartés, jour suivi sans marche = 0 h
#    (aucune entrée n'est créée), base cherchée au-delà de la fenêtre de 30 jours, jour antérieur au suivi ignoré.
heures6 = {"2054-09-20": 0.0, "2054-10-11": 7.43, "2054-11-01": 8.61, "2054-11-02": 15.53}
grdf6 = {"2054-09-15": {"kwh": 9.0}, "2054-09-27": {"kwh": 1.75}, "2054-09-28": {"kwh": 1.44},
         "2054-09-29": {"kwh": 1.34}, "2054-10-02": {"kwh": 1.03}, "2054-10-05": {"kwh": 2.47},
         "2054-10-06": {"kwh": 3.81}, "2054-10-07": {"kwh": 4.43}, "2054-10-08": {"kwh": 3.09},
         "2054-10-11": {"kwh": 27.03}, "2054-11-01": {"kwh": 34.52}, "2054-11-02": {"kwh": 36.27}}
for jour6 in range(13, 32):
    grdf6["2054-10-%02d" % jour6] = {"kwh": 0.0}
r6 = g["calculer"]({"heures": heures6, "grdf": grdf6}, real_dt.datetime(2054, 11, 10, 1, 0, tzinfo=TZ))
base6 = (1.75 + 1.44 + 1.34 + 1.03 + 2.47 + 3.81 + 4.43 + 3.09) / 8.0
check(r6["base_eau_chaude_kwh_jour"] == round(base6, 2) and r6["base_jours"] == 8,
      "base = 8 jours sans chauffe avec gaz (%s kWh/jour), hors fenêtre de 30 jours" % r6["base_eau_chaude_kwh_jour"])
check(r6["jours_sans_gaz_ecartes"] == 19 and r6["base_du"] == "2054-09-27" and r6["base_au"] == "2054-10-08",
      "19 jours d'absence à 0 kWh écartés ; 2054-09-15, antérieur au suivi, ignoré")
attendu6 = ((27.03 - base6) + (34.52 - base6) + (36.27 - base6)) / (7.43 + 8.61 + 15.53)
check(r6["kwh_par_heure_marche"] == round(attendu6, 2), "coût d'une heure de relais calculé (%s kWh/h)" % r6["kwh_par_heure_marche"])
ligne6 = [x for x in r6["jours"] if x["jour"] == "2054-10-20"][0]
check(ligne6["heures_marche"] == 0.0 and ligne6["kwh"] == 0.0, "jour suivi sans marche : 0 h publiées (et non « inconnu »)")
grdf6b = dict(grdf6)
for jour6 in range(3, 8):
    heures6["2054-11-%02d" % jour6] = 0.0
    grdf6b["2054-11-%02d" % jour6] = {"kwh": 5.0}
r6b = g["calculer"]({"heures": heures6, "grdf": grdf6b}, real_dt.datetime(2054, 11, 10, 1, 0, tzinfo=TZ))
check(r6b["base_jours"] == 10 and r6b["base_du"] == "2054-10-02" and r6b["base_au"] == "2054-11-07",
      "au plus les 10 derniers jours sans chauffe (%s → %s)" % (r6b["base_du"], r6b["base_au"]))

# 7. Fiche : option gaz, prix, début de journée, module désactivé, fiche invalide
print("\nFICHE : OPTION GAZ")
check(g["GAZ_ACTIF"] and g["GAZPAR"] == "sensor.test_gazpar" and g["RELAIS"] == "switch.test_chaudiere"
      and abs(g["PRIX_KWH"] - PRIX_BANC) < 1e-12 and g["DEBUT_JOURNEE_GAZIERE_H"] == 6, "option gaz lue dans la fiche")
check(attr().get("empreinte_fiche") == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "l'état publie l'empreinte de la fiche")

brut7 = copy.deepcopy(FICHE_BRUTE)
brut7["options"]["gaz"] = {"gazpar": "sensor.autre_gazpar", "prix_kwh": 0.2, "debut_journee_h": 7}
st7, g7 = charger_module(brut7)
check(g7["GAZPAR"] == "sensor.autre_gazpar" and g7["PRIX_KWH"] == 0.2 and g7["DEBUT_JOURNEE_GAZIERE_H"] == 7,
      "prix, capteur et début de journée de la fiche")
check(g7["jour_gazier"](real_dt.datetime(2054, 10, 12, 6, 30, tzinfo=TZ)) == "2054-10-11", "journée gazière commençant à 7 h : 6 h 30 appartient à la veille")

brut_sans = copy.deepcopy(FICHE_BRUTE)
brut_sans["options"]["gaz"] = None
st_d, g_d = charger_module(brut_sans)
check(st_d.values[g_d["GAZ"]] == "desactive" and st_d.attrs[g_d["GAZ"]].get("empreinte_fiche") == g_d["EMPREINTE_FICHE"],
      "option absente : état « desactive » publié dès le chargement")
check(not g_d["GAZ_ACTIF"] and g_d["GAZPAR"] is None, "option absente : module inactif, aucun capteur")
check(g_d["DECLENCHEURS_VUS"] == [(["input_boolean.chauffage_general"],), (["input_boolean.chauffage_general"],)],
      "option absente : aucun déclencheur sur le compteur ni le relais (interrupteur général seul)")
check(g["DECLENCHEURS_VUS"] == [(["switch.test_chaudiere"],), (["sensor.test_gazpar"],)], "option présente : déclencheurs sur le relais et le compteur")
st_d.values[g_d["RELAIS"]] = "on"
g_d["gaz_demarrage"]()
g_d["gaz_relais"](value="on")
g_d["gaz_gazpar"]()
g_d["gaz_periodique"]()
g_d["chauffage_gaz_importer_heures"](heures={"2054-10-11": 3.0})
check(st_d.values[g_d["GAZ"]] == "desactive" and g_d["MEMOIRE"] in st_d.attrs and st_d.attrs[g_d["MEMOIRE"]] == {},
      "option absente : aucune mémoire ni calcul, état toujours « desactive »")

st_i, g_i = charger_module(None)
g_i["gaz_demarrage"]()
g_i["gaz_periodique"]()
g_i["gaz_relais"](value="on")
check(bool(g_i["ERREURS_FICHE"]) and not g_i["GAZ_ACTIF"] and st_i.attrs[g_i["GAZ"]] == {} and st_i.values[g_i["GAZ"]] == "ok",
      "fiche invalide : rien n'est publié ni calculé")


# 8. Chaudière autonome (commande « aucune ») : source des heures
print("\nCHAUDIÈRE AUTONOME : SOURCE DES HEURES")
check(attr().get("source_heures") == "relais" and attr().get("cout_horaire_estimation") is False, "commande relais : source_heures « relais », coût non estimé")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_consigne_autonome.yaml"), encoding="utf-8") as f:
    brut8 = yaml.safe_load(f)
brut8["options"]["gaz"] = {"gazpar": "sensor.test_gazpar", "prix_kwh": 0.1, "debut_journee_h": 6}
st8, g8 = charger_module(copy.deepcopy(brut8))
st8.values[g8["MARCHE"]] = "off"
Clock.t = a(10)
g8["gaz_demarrage"]()
check(g8["SOURCE_HEURES"] == "marche" and st8.attrs[g8["GAZ"]].get("source_heures") == "marche", "aucune avec capteur : heures de marche du capteur")
check(g8["DECLENCHEURS_VUS"][0] == ([g8["MARCHE"]],), "aucune avec capteur : déclencheur sur le capteur de marche")
st8.values[g8["MARCHE"]] = "on"
Clock.t = a(10)
g8["gaz_relais"](value="on")
Clock.t = a(12, 30)
st8.values[g8["MARCHE"]] = "off"
g8["gaz_relais"](value="off")
heures8 = st8.attrs[g8["MEMOIRE"]]["heures"]
check(abs(sum(heures8.values()) - 2.5) < 1e-3, "aucune avec capteur : 2 h 30 de marche comptées (%s)" % heures8)
check(st8.attrs[g8["GAZ"]].get("cout_horaire_estimation") is False, "aucune avec capteur : coût horaire mesuré (non marqué estimation)")

brut9 = copy.deepcopy(brut8)
brut9["chaudiere"].pop("marche")
st9, g9 = charger_module(brut9)
Clock.t = a(10)
g9["gaz_demarrage"]()
check(g9["SOURCE_HEURES"] == "demande_tetes" and st9.attrs[g9["GAZ"]].get("source_heures") == "demande_tetes"
      and st9.attrs[g9["GAZ"]].get("cout_horaire_estimation") is True,
      "aucune sans capteur : source_heures « demande_tetes », coût horaire marqué estimation")
check(g9["DECLENCHEURS_VUS"][0] == (["pyscript.chauffage_regulateur.relais_souhaite"],), "aucune sans capteur : déclencheur sur la demande de chaleur du régulateur")
st9.attrs[g9["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True}
Clock.t = a(10)
g9["gaz_relais"](value=True)
st9.attrs[g9["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": False}
Clock.t = a(13)
g9["gaz_relais"](value=False)
heures9 = st9.attrs[g9["MEMOIRE"]]["heures"]
check(abs(sum(heures9.values()) - 3.0) < 1e-3, "aucune sans capteur : 3 h de demande de chaleur comptées (%s)" % heures9)

print("RÉSULTAT :", "TOUT OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
