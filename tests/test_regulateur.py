"""Banc d'essai hors ligne : simule l'API pyscript et joue des scénarios."""
import sys, types, datetime as real_dt

import os
import copy
import yaml
RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as _f:
    FICHE_BRUTE = yaml.safe_load(_f)


class Pyscript:
    """Remplace `pyscript.config` (dictionnaire de la configuration YAML de HA)."""
    def __init__(self, config):
        self.config = config


def charger_banc(fiche_brute, etat=None):
    """Exécute regulateur.py avec la fiche donnée (comme pyscript : `pyscript.config["chauffage"]`) ; renvoie son espace de noms."""
    espace = {"state": etat if etat is not None else st, "service": ServiceDeco(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "__name__": "reg",
              "pyscript": Pyscript({"chauffage": fiche_brute})}
    espace = moteur_importable.charger_module("regulateur", espace)
    return espace


SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom_components", "chauffage_predictif", "moteur", "regulateur.py")

class Clock:
    t = real_dt.datetime(2054, 12, 10, 6, 0, tzinfo=real_dt.timezone(real_dt.timedelta(hours=1)))

class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t

fake_mod = types.ModuleType("datetime")
fake_mod.datetime = FakeDatetime
fake_mod.timedelta = real_dt.timedelta
fake_mod.timezone = real_dt.timezone

class Val(str):
    last_updated = None


class State:
    def __init__(self):
        self.values = {}
        self.attrs = {}
        self.maj = {}
    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, default_attributes or {})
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

calls = []
class Service:
    def call(self, domain, name, **kw):
        calls.append((domain, name, kw))

logs = []
class Log:
    def info(self, fmt, *a): logs.append(fmt % a)
    def warning(self, fmt, *a): logs.append("WARN " + fmt % a)
    def error(self, fmt, *a): logs.append("ERR " + fmt % a)

def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f

st = State()
code = open(SRC, encoding="utf-8").read().replace("from datetime import datetime, timedelta", "")


# `service` est à la fois le décorateur et l'objet d'appel dans pyscript
class ServiceDeco(Service):
    def __call__(self, f): return f


g = charger_banc(copy.deepcopy(FICHE_BRUTE))
# Sections 1 à 30 : ancien calcul (interrupteurs de compatibilité à leur valeur d'origine).
g["TOLERANCE_ARRIVEE"] = 0.0
g["DEMARRAGE_TARDIF_MARGE_H"] = 0.0
g["PRECHAUFFE_ECART_MIN"] = 0.0
g["PRECHAUFFE_MAINTENUE"] = False
g["PRECHAUFFE_MAX_H"] = 12.0
g["PILOTAGE_DALLE"] = False
g["PRECHAUFFE_TENUE_RETARD"] = False     # testé à part, section 38
g["PRECHAUFFE_BAISSE_RETARD"] = False   # testé à part, section 38
# Sections 1 à 35 : scénarios sans filtre des sauts brusques (sauts de température de plusieurs °C entre deux passages de 5 min) ;
# la mise de côté des variations brusques est testée à part (section 36).
SAUT_REEL = g["SAUT_BRUSQUE_C"]
g["SAUT_BRUSQUE_C"] = 99.0

def T(h, m=0, day=10):
    return real_dt.datetime(2054, 12, day, h, m, tzinfo=real_dt.timezone(real_dt.timedelta(hours=1)))

st.values.update({
    "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
    "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
    "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
    "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
    "input_boolean.chauffage_general": "on", "sensor.test_exterieur_temperature": "5.0",
})
def ev(mode, a, b):
    return {"mode": mode, "start": a.isoformat(), "end": b.isoformat()}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0), T(19)), ev("CONFORT", T(19), T(23)), ev("ABSENT", T(12), T(14)),
                      ev("CONFORT", T(19, 0, 11), T(23, 0, 11))]},
    "Z2": {"events": [ev("ECO", T(0), T(23, 59))]},
    "Z3": {"events": []},
}}
st.attrs[g["METEO"]] = {"temperature": 5.0}
st.attrs["pyscript.chauffage_modele"] = {"zones": {
    "piece_de_vie": {"k": 0.0237, "k_n": 210, "k_r2": 0.6},
    "cuisine": {"k": 0.9},            # aberrant -> ignoré
}}
temps = {"sensor.test_piece_de_vie_temperature": 17.0, "sensor.test_cuisine_temperature": 17.0,
         "sensor.test_chambre_1_temperature": 17.0, "sensor.test_chambre_2_temperature": 17.0,
         "sensor.test_salle_de_bain_temperature": 16.0}

def step(t, **override):
    Clock.t = t
    for k, v in temps.items():
        st.values[k] = None if v is None else str(v)
    g["executer_regulateur"]()
    return st.attrs["pyscript.chauffage_regulateur"]

ok = True
def check(cond, msg):
    global ok
    print(("  OK  " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond

# 1. 06:00, ECO, pièce de vie 17.0 : pas de chauffe, relance planifiée
r = step(T(6))
pv = r["zones"]["piece_de_vie"]
print("1.", pv["etat"], pv["prochaine_relance"])
check(pv["chauffe"] is False, "ECO atteint à 17.0 : pas de chauffe")
check(pv["prochaine_relance"]["mode"] == "CONFORT", "relance CONFORT détectée (ABSENT ignoré car plus bas)")
check(r["zones"]["cuisine"]["k_source"] == "defaut", "k cuisine aberrant -> défaut")
check(r["zones"]["piece_de_vie"]["k_source"] == "mesure", "k pièce de vie mesuré")
check(r["zones"]["piece_de_vie"]["vitesse_source"] == "defaut", "vitesse de montée par défaut tant qu'aucune chauffe observée")
check(r["zones"]["salle_de_bain"]["etat"] == "HORS_GEL", "Z3 sans événement -> HORS_GEL")
check(any(c[1] == "create" and "Z3" in c[2]["message"] for c in calls), "notification programmation Z3")
check(r["zones"]["chambre_2"]["cible_demandee"] == 17.0, "Z2 ECO 17")
check(r["source_temperature_exterieure"] == "sonde_exterieure", "sonde extérieure utilisée")
st.maj["sensor.test_exterieur_temperature"] = T(0) - real_dt.timedelta(hours=5)
check(step(T(6, 1))["source_temperature_exterieure"] == "meteo_france", "sonde extérieure périmée -> Météo-France")
st.maj.pop("sensor.test_exterieur_temperature")
st.values["sensor.test_exterieur_temperature"] = "25.0"   # 20 °C au-dessus de la météo
del calls[:]
r = step(T(6, 2))
check(r["source_temperature_exterieure"] == "meteo_france", "sonde extérieure aberrante -> Météo-France")
check(any("sonde_exterieure" in str(c[2].get("notification_id")) for c in calls), "notification sonde extérieure")
st.values["sensor.test_exterieur_temperature"] = "5.0"
check(step(T(6, 3))["source_temperature_exterieure"] == "sonde_exterieure", "retour à la sonde extérieure")
del calls[:]
st.values["sensor.test_exterieur_temperature"] = "9.5"   # soleil sur la sonde : +4,5 °C
r = step(T(6, 4))
check(r["source_temperature_exterieure"] == "meteo_france", "écart de 4,5 °C -> Météo-France")
check(not any("sonde_exterieure" in str(c[2].get("notification_id")) for c in calls), "pas de notification sous 8 °C d'écart")
st.values["sensor.test_exterieur_temperature"] = "6.2"   # nuit : +1,2 °C
check(step(T(6, 5))["source_temperature_exterieure"] == "sonde_exterieure", "écart de 1,2 °C -> sonde conservée")
# sonde extérieure muette : notification une seule fois
st.values["sensor.test_exterieur_temperature"] = None
del calls[:]
r = step(T(6, 6))
check(r["source_temperature_exterieure"] == "meteo_france", "sonde muette -> Météo-France")
check(any("sonde_ext_muette" in str(c[2].get("notification_id")) for c in calls), "notification sonde extérieure muette")
msg = [c[2].get("message") for c in calls if "sonde_ext_muette" in str(c[2].get("notification_id"))][0]
check("page Piles" in msg and "portée" not in msg, "sonde muette sans suivi des piles -> renvoi vers la page Piles")
st.attrs["pyscript.chauffage_piles"] = {"appareils": {
    "thermometre_exterieur": {"rssi": -83.0, "signal": "faible", "pose_affichage": "le jour même à 10:41", "usure_pct": 125.0},
    "thermometre_piece_de_vie": {"rssi": -65.0}, "thermometre_chambre_1": {"rssi": -73.0}}}
msg = g["message_sonde_muette"]()
check("-83 dBm (faible)" in msg and "-73 à -65 dBm" in msg and "éloigner du métal" in msg and "usure estimée 125 %" in msg,
      "sonde muette : signal, repères et pile dans le message")
st.attrs["pyscript.chauffage_piles"]["appareils"]["thermometre_exterieur"]["rssi"] = -70.0
check("la pile est la cause" in g["message_sonde_muette"](), "signal correct -> la pile est désignée")
del st.attrs["pyscript.chauffage_piles"]
del calls[:]
step(T(6, 7))
check(not [c for c in calls if c[1] == "create"], "pas de répétition de la notification")
st.values["sensor.test_exterieur_temperature"] = "5.0"
del calls[:]
step(T(6, 8))
check(any(c[1] == "dismiss" for c in calls), "notification effacée au retour de la sonde")
st.values["sensor.test_exterieur_temperature"] = "5.0"

# 2. Avancer jusqu'au démarrage calculé : préchauffe
dem = real_dt.datetime.fromisoformat(pv["prochaine_relance"]["demarrage_calcule"])
temps["sensor.test_piece_de_vie_temperature"] = 16.6
r = step(dem + real_dt.timedelta(minutes=1))
pv = r["zones"]["piece_de_vie"]
print("2.", dem.time(), pv["etat"], pv["cible_optimisee"], r["relais_raison"])
check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"], "préchauffe active après démarrage calculé")
check(r["relais_souhaite"] is False, "relais attend l'ouverture des vannes")
check(pv["vanne_ouverte"] is True, "vanne pièce de vie ouverte")

# 3. +4 min : relais ON
r = step(dem + real_dt.timedelta(minutes=5))
check(r["relais_souhaite"] is True, "relais ON après délai vanne")

# 4. Température atteinte avant 15 min de marche : relais maintenu (cycle min)
for capteur in ["sensor.test_piece_de_vie_temperature", "sensor.test_cuisine_temperature", "sensor.test_chambre_1_temperature"]:
    temps[capteur] = 19.95
r = step(dem + real_dt.timedelta(minutes=10))
check(r["zones"]["piece_de_vie"]["chauffe"] is False, "arrêt chauffe zone à 19.95 (cible-0.1)")
check(r["relais_souhaite"] is True and "minimale" in r["relais_raison"], "relais maintenu : durée minimale de marche")
check(r["zones"]["piece_de_vie"]["vanne_ouverte"] is True, "vanne gardée ouverte tant que relais ON")

# 5. Après 15 min : relais OFF, vanne encore ouverte ce cycle
r = step(dem + real_dt.timedelta(minutes=25))
check(r["relais_souhaite"] is False, "relais OFF après cycle min")
check(r["zones"]["piece_de_vie"]["vanne_ouverte"] is True, "vanne encore ouverte le cycle de l'arrêt")
r = step(dem + real_dt.timedelta(minutes=30))
check(r["zones"]["piece_de_vie"]["vanne_ouverte"] is False, "vanne fermée au cycle suivant")

# 6. Redemande immédiate : durée minimale d'arrêt
temps["sensor.test_piece_de_vie_temperature"] = 19.5
r = step(dem + real_dt.timedelta(minutes=35))
check(r["relais_souhaite"] is False, "relais bloqué (durée min arrêt ou attente vanne)")

# 7. Fenêtre chambre 1 : chute 1.0 °C en 10 min, confirmée
base = T(20, 0)
temps["sensor.test_chambre_1_temperature"] = 19.8
step(base)
temps["sensor.test_chambre_1_temperature"] = 19.3
step(base + real_dt.timedelta(minutes=5))
temps["sensor.test_chambre_1_temperature"] = 18.8
r = step(base + real_dt.timedelta(minutes=10))
print("7a.", r["zones"]["chambre_1"]["fenetre"], r["zones"]["chambre_1"]["chute_recente"])
temps["sensor.test_chambre_1_temperature"] = 18.6
r = step(base + real_dt.timedelta(minutes=15))
c1 = r["zones"]["chambre_1"]
print("7b.", c1["etat"], c1["fenetre"], c1["chute_recente"])
check(c1["etat"] == "FENETRE_OUVERTE" and not c1["chauffe"], "fenêtre confirmée -> chauffe suspendue")
check(any(c[1] == "create" and "Fenêtre probablement ouverte : chambre 1 " in c[2]["message"] for c in calls),
      "notification fenêtre (nom d'usage de la pièce)")
# fermeture : stable pendant 30 min
for i in range(4, 11):
    temps["sensor.test_chambre_1_temperature"] = 18.6 + 0.02 * i
    r = step(base + real_dt.timedelta(minutes=5 * i))
check(r["zones"]["chambre_1"]["fenetre"] == "non", "fenêtre refermée après maintien + stabilité")

# 8. Panne de sonde : maintien, puis estimation, puis arrêt
temps["sensor.test_chambre_2_temperature"] = 18.0
step(T(20, 55))
temps["sensor.test_chambre_2_temperature"] = None
r = step(T(21, 0))
z = r["zones"]["chambre_2"]
check(z["source_temperature"] == "derniere_mesure" and z["temperature"] == 18.0, "coupure courte -> dernière mesure conservée")
r = step(T(21, 50))
z = r["zones"]["chambre_2"]
check(z["source_temperature"] == "estimation_autres_zones" and z["temperature"] is not None, "panne longue -> estimation par les autres zones")
sauvegarde = dict(temps)
for capteur in temps:
    temps[capteur] = None
step(T(21, 55))
r = step(T(22, 45))   # plus aucune mesure fraîche depuis 45 min
check(all(zone["etat"] == "SONDE_INDISPONIBLE" and not zone["chauffe"] for zone in r["zones"].values()), "plus aucune sonde -> aucune chauffe")
sondes = [c[2]["message"] for c in calls if c[1] == "create" and c[2].get("notification_id", "").startswith("chauffage_sonde_")]
check(any(m.startswith("Thermomètre séjour indisponible : pas de chauffe en pièce de vie") for m in sondes)
      and not any("sensor." in m for m in sondes), "notification sonde : nom d'usage du thermomètre, pas l'identifiant (%s)" % sondes[:1])
check(r["relais_souhaite"] is False, "plus aucune sonde -> relais coupé")
temps.update(sauvegarde)
step(T(22, 50))

# 9. Simulation : aucun appel switch/climate/number
step(T(21, 5))
check(all(c[0] in ("persistent_notification", "notify") for c in calls), "simulation : aucun appel switch/climate")

# 10. Hors-gel plancher absolu
st.values["input_number.chauffage_hors_gel"] = "8"
r = step(T(21, 10))
check(r["zones"]["salle_de_bain"]["cible_demandee"] == 10.0, "plancher absolu 10 °C")


# 11. PILOTAGE REEL
class ServiceReel(ServiceDeco):
    def call(self, domain, name, **kw):
        calls.append((domain, name, kw))
        e = kw.get("entity_id")
        if domain == "switch":
            st.values[e] = "on" if name == "turn_on" else "off"
        elif domain == "number":
            st.values[e] = str(kw["value"])
        elif domain == "climate" and st.values.get(e) == "unavailable":
            pass                                        # tête éteinte : la commande se perd
        elif domain == "climate" and name == "set_hvac_mode":
            st.values[e] = kw["hvac_mode"]
        elif domain == "climate" and name == "set_temperature":
            st.attrs.setdefault(e, {})["temperature"] = kw["temperature"]
g["service"] = ServiceReel()
tetes = ["climate.test_tete_piece_de_vie_1", "climate.test_tete_piece_de_vie_2", "climate.test_tete_cuisine_1", "climate.test_tete_chambre_1_1", "climate.test_tete_chambre_2_1", "climate.test_tete_salle_de_bain_1"]
for t_ in tetes:
    st.values[t_] = "heat"; st.attrs[t_] = {"temperature": 20.0, "hvac_action": "idle"}
    st.values[g["DECALAGES"][t_]] = "0"
st.values["switch.test_chaudiere"] = "off"
temps["sensor.test_chambre_2_temperature"] = 17.0
temps["sensor.test_chambre_1_temperature"] = 20.0
for capteur in ["sensor.test_piece_de_vie_temperature", "sensor.test_cuisine_temperature"]:
    temps[capteur] = 19.0   # CONFORT 19:00-23:00 -> chauffe
del calls[:]
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
base = T(20, 0, day=11)
r = step(base)
check(r["mode"] == "REEL", "mode REEL quand pilotage + général ON")
check(st.attrs["climate.test_tete_piece_de_vie_1"]["temperature"] == 30.0 and st.attrs["climate.test_tete_cuisine_1"]["temperature"] == 30.0, "têtes pièce de vie + cuisine -> 30 °C")
check(st.attrs["climate.test_tete_chambre_2_1"]["temperature"] == 5.0 and st.attrs["climate.test_tete_salle_de_bain_1"]["temperature"] == 5.0, "têtes sans demande -> 5 °C")
check(all(st.values[g["DECALAGES"][t_]] == "-6.0" for t_ in tetes), "décalage -6 appliqué aux 6 têtes")
check(st.values["switch.test_chaudiere"] == "off", "relais OFF au premier cycle")
# Durée min d'arrêt (reset au changement de mode) puis attente confirmation
r = step(base + real_dt.timedelta(minutes=20))
check(st.values["switch.test_chaudiere"] == "off" and "confirmée" in r["relais_raison"], "relais bloqué tant qu'aucune tête ne confirme")
st.attrs["climate.test_tete_cuisine_1"]["hvac_action"] = "heating"
r = step(base + real_dt.timedelta(minutes=25))
check(st.values["switch.test_chaudiere"] == "on", "relais ON après confirmation d'une tête")
n = len(calls)
r = step(base + real_dt.timedelta(minutes=26))
check(len([c for c in calls[n:] if c[0] not in ("persistent_notification", "notify")]) == 0, "idempotent : aucune commande répétée")
# Tête pièce de vie qui ne suit pas depuis > 10 min -> notification
r = step(base + real_dt.timedelta(minutes=40))
check(r["zones"]["piece_de_vie"]["anomalie_tete"] is True, "anomalie tête pièce de vie détectée")
# Contrôle du pilotage : une notification par tête (nom d'usage), après les renvois de la commande.
check(any(c[1] == "create" and c[2].get("message", "").startswith("Tête salon : commandée ouverte") for c in calls)
      and any(c[1] == "create" and c[2].get("message", "").startswith("Tête séjour : commandée ouverte") for c in calls),
      "notification par tête (nom d'usage de la tête)")
check(any(c[1] == "create" and "la pièce de vie ne reçoit pas d'eau chaude" in c[2].get("message", "") for c in calls),
      "notification : conséquence dite avec le nom d'usage de la pièce")
# Chauffage général OFF -> relais coupé immédiatement
st.values["input_boolean.chauffage_general"] = "off"
r = step(base + real_dt.timedelta(minutes=41))
check(r["mode"].startswith("REEL_SUSPENDU") and st.values["switch.test_chaudiere"] == "off", "général OFF -> relais coupé")
# Retour simulation : plus aucune commande
st.values["input_boolean.chauffage_general"] = "on"
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
step(base + real_dt.timedelta(minutes=42))
n = len(calls)
step(base + real_dt.timedelta(minutes=50))
check(len([c for c in calls[n:] if c[0] not in ("persistent_notification", "notify")]) == 0, "simulation : plus aucune commande")


# 12. PANNE DE CALENDRIER
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
temps["sensor.test_piece_de_vie_temperature"] = 19.0
base = T(20, 0, day=11)
bon = st.attrs["pyscript.chauffage_calendar_state"]
r = step(base)
check(r["planning_source"] == "calendrier" and r["zones"]["piece_de_vie"]["mode_demande"] == "CONFORT", "planning normal")
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": False, "zones": {}}
del calls[:]
r = step(base + real_dt.timedelta(minutes=5))
check(r["planning_source"] == "dernier_planning_connu", "panne calendrier -> dernier planning connu")
check(r["zones"]["piece_de_vie"]["mode_demande"] == "CONFORT" and r["zones"]["piece_de_vie"]["chauffe"], "la chauffe continue malgré la panne")
check(any("calendrier" in str(c[2].get("notification_id")) for c in calls), "notification calendrier")
r = step(base + real_dt.timedelta(hours=25))
check(r["planning_source"] == "aucun" and r["zones"]["piece_de_vie"]["cible_demandee"] == 10.0, "au-dela de 24 h -> hors-gel")
st.attrs["pyscript.chauffage_calendar_state"] = bon
r = step(base + real_dt.timedelta(hours=25, minutes=5))
check(r["planning_source"] == "calendrier", "retour a la normale")


# 13. SECURITE : chauffe sans effet
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.values["input_boolean.chauffage_general"] = "on"
base = T(19, 0, day=12)
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 12), T(23, 59, 14))]},
    "Z2": {"events": []}, "Z3": {"events": []}}}
for capteur in temps:
    temps[capteur] = 18.0
# On repart d'une mémoire propre : les scénarios précédents ont laissé des fenêtres ouvertes.
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["fenetre"] = "non"
    zone["fenetre_depuis"] = None
    zone["historique"] = []
step(base)
step(base + real_dt.timedelta(minutes=5))      # vannes ouvertes
r = step(base + real_dt.timedelta(minutes=20))  # relais en marche
check(r["relais_souhaite"] is True, "chauffe demandée")
del calls[:]
# Limite = max(3 h, retard du plancher 1,5 h + 2 h) = 3 h 30 après la mise en marche (+20 min)
r = step(base + real_dt.timedelta(hours=3, minutes=30))   # toujours 18 °C, 3 h 10 de marche
check(r["relais_souhaite"] is True, "dalle froide : pas de défaut avant retard + 2 h")
r = step(base + real_dt.timedelta(hours=3, minutes=55))   # 3 h 35 de marche
check(r["relais_souhaite"] is False and "sans effet" in r["relais_raison"], "3 h 30 sans montée -> chauffe coupée")
check(r["defauts_chauffe"] == 1, "défaut compté")
check(any("defaut" in str(c[2].get("notification_id")) for c in calls), "notification défaut")
r = step(base + real_dt.timedelta(hours=4, minutes=25))
check(r["relais_souhaite"] is False and "Pause" in r["relais_raison"], "pause de sécurité d'une heure")
r = step(base + real_dt.timedelta(hours=5, minutes=25))
check("Pause" not in r["relais_raison"] and "sans effet" not in r["relais_raison"], "chauffe réautorisée après la pause")
# deux défauts de plus -> verrou
for cycle in range(2):
    debut = base + real_dt.timedelta(hours=6 + 5 * cycle)
    step(debut)
    step(debut + real_dt.timedelta(minutes=5))
    step(debut + real_dt.timedelta(minutes=20))
    r = step(debut + real_dt.timedelta(hours=3, minutes=55))
check(r["verrou_chauffe"] is True and r["relais_souhaite"] is False, "3 défauts -> verrou")
st.values["input_boolean.chauffage_general"] = "off"
step(base + real_dt.timedelta(hours=17))
st.values["input_boolean.chauffage_general"] = "on"
r = step(base + real_dt.timedelta(hours=17, minutes=5))
check(r["verrou_chauffe"] is False and r["defauts_chauffe"] == 0, "bascule du chauffage général -> sécurité réarmée")


# 14. SONDE FIGÉE : valeur présente dans HA, mais plus aucun relevé depuis 3 h
moment = T(12, 0, day=14)
for capteur in temps:
    temps[capteur] = 20.0
step(moment)
dernier_releve = moment + real_dt.timedelta(minutes=5)
st.maj["sensor.test_chambre_2_temperature"] = dernier_releve
step(dernier_releve)
r = step(dernier_releve + real_dt.timedelta(hours=3))
z = r["zones"]["chambre_2"]
check(z["source_temperature"] == "estimation_autres_zones", "sonde figée depuis 3 h -> traitée comme muette")
check(r["sondes_valides"] == 4, "sonde figée exclue de la moyenne des autres pièces")
st.maj.pop("sensor.test_chambre_2_temperature")
r = step(dernier_releve + real_dt.timedelta(hours=3, minutes=5))
check(r["zones"]["chambre_2"]["source_temperature"] == "sonde", "retour à la sonde dès un nouveau relevé")


# 15. ANTICIPATION SOLAIRE
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 15), T(23, 59, 16))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {
    "piece_de_vie": {"k": 0.025, "k_n": 300, "g_solaire": 0.3, "apports_internes": 0.05},
    "cuisine": {"k": 0.025, "k_n": 300},
    "chambre_1": {"k": 0.02, "k_n": 300},
}}
base = T(9, 0, day=15)
for capteur in temps:
    temps[capteur] = 19.5
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["fenetre"] = "non"; zone["fenetre_depuis"] = None; zone["historique"] = []; zone["chauffe"] = False
# sans prévision solaire : la zone doit chauffer
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
r = step(base)
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "sans soleil : la chauffe est demandée")
# avec un fort ensoleillement prévu : le soleil suffit
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {
    "piece_de_vie": [4.0] * 24, "cuisine": [0.0] * 24, "chambre_1": [0.0] * 24}}
r = step(base + real_dt.timedelta(minutes=5))
z = r["zones"]["piece_de_vie"]
print("   soleil %s °C/h | état %s | %s" % (z["apport_solaire_actuel"], z["etat"], z["raison"]))
check(z["etat"] == "ATTENTE_SOLAIRE" and z["chauffe"] is False, "le soleil suffit : aucune chauffe")
check(z["attente_solaire"] is True, "attente solaire signalée")
check(r["zones"]["chambre_1"]["chauffe"] is True, "la chambre 1, sans soleil, chauffe toujours")
# la cuisine, ouverte sur la pièce de vie qui attend le soleil, profite de la tolérance de 1,5 °C.
check(r["zones"]["cuisine"]["chauffe"] is False and r["zones"]["cuisine"]["etat"] == "TOLERANCE_PIECE_OUVERTE",
      "la cuisine (19,5 °C, seuil 19,8 − 1,5) attend avec la pièce de vie : pas de chauffe")
# préchauffe : le soleil prévu doit retarder le démarrage
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 15), T(19, 0, 15)), ev("CONFORT", T(19, 0, 15), T(23, 0, 15))]},
    "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {
    "piece_de_vie": [0.0] * 24, "cuisine": [0.0] * 24, "chambre_1": [0.0] * 24}}
for capteur in temps:
    temps[capteur] = 17.0
# la chute de 2,5 °C serait vue comme une fenêtre ouverte : on repart propre
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["fenetre"] = "non"; zone["fenetre_depuis"] = None; zone["historique"] = []
r = step(base + real_dt.timedelta(minutes=10))
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["fenetre"] = "non"; zone["fenetre_depuis"] = None; zone["historique"] = []
sans_soleil = r["zones"]["piece_de_vie"]["prochaine_relance"]["demarrage_calcule"]
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {
    "piece_de_vie": [1.5] * 24, "cuisine": [0.0] * 24, "chambre_1": [0.0] * 24}}
r = step(base + real_dt.timedelta(minutes=15))
avec_soleil = r["zones"]["piece_de_vie"]["prochaine_relance"]["demarrage_calcule"]
print("   démarrage préchauffe : sans soleil %s | avec soleil %s" % (sans_soleil[11:16], avec_soleil[11:16]))
check(avec_soleil > sans_soleil, "le soleil prévu retarde le démarrage de la préchauffe")


# 16. INERTIE DE CHAUFFE UTILISÉE DÈS LA PREMIÈRE MESURE
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 17), T(23, 59, 18))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
base = T(8, 0, day=17)
for capteur in temps:
    temps[capteur] = 19.0
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["fenetre"] = "non"; zone["fenetre_depuis"] = None; zone["historique"] = []; zone["chauffe"] = False
# aucune chauffe observée : valeurs par défaut
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
z = step(base)["zones"]["piece_de_vie"]
print("   défaut : vitesse %s (%s) | retard %s h (%s) | arrêt %s °C avant la cible"
      % (z["vitesse_montee"], z["vitesse_source"], z["retard_plancher_h"], z["retard_source"], z["arret_avant_cible"]))
check(z["vitesse_source"] == "defaut" and z["retard_source"] == "defaut", "valeurs par défaut sans observation")
check(z["retard_plancher_h"] == 1.5 and z["arret_avant_cible"] == 0.1, "défauts prudents")
# première chauffe observée : 3 mesures suffisent à influencer la décision
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.025, "k_n": 300, "chauffe_n": 6, "chauffe_vitesse_moyenne": 0.8,
    "retard_reponse_min": 20, "retard_reponse_min_n": 1,
    "retard_dalle_froide_min": 120, "retard_dalle_froide_min_n": 4,
    "retard_dalle_tiede_min": 25, "retard_dalle_tiede_min_n": 4,
    "derive_apres_arret": 0.35, "derive_apres_arret_n": 1}}}
# dalle froide : aucune chauffe depuis longtemps
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["derniere_chauffe"] = None
z = step(base + real_dt.timedelta(minutes=5))["zones"]["piece_de_vie"]
print("   1re chauffe : vitesse %s (%s) | retard %s h (%s) | arrêt %s °C (%s)"
      % (z["vitesse_montee"], z["vitesse_source"], z["retard_plancher_h"], z["retard_source"], z["arret_avant_cible"], z["arret_source"]))
check(z["vitesse_source"] == "mixte" and 0.4 < z["vitesse_montee"] < 0.8, "vitesse mélangée dès la première chauffe")
check(z["retard_source"] == "mixte" and abs(z["retard_plancher_h"] - 1.79) < 0.1, "retard appris déjà pris en compte")
print("   retard mesuré sur : %s (dalle froide=%s)" % (z["retard_mesure_sur"], z["dalle_froide"]))
check(z["dalle_froide"] is True and "froid" in z["retard_mesure_sur"], "départ à froid reconnu (aucune chauffe récente)")
check(z["retard_plancher_h"] > 1.5, "dalle froide : anticipation allongée (120 min mesurées)")
# dalle tiède : chauffe il y a 30 min
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["derniere_chauffe"] = (base + real_dt.timedelta(minutes=-25)).isoformat()
z2 = step(base + real_dt.timedelta(minutes=7))["zones"]["piece_de_vie"]
print("   dalle tiède : retard %s h sur %s" % (z2["retard_plancher_h"], z2["retard_mesure_sur"]))
check(z2["dalle_froide"] is False and "chaud" in z2["retard_mesure_sur"], "départ à tiède reconnu")
check(z2["retard_plancher_h"] < z["retard_plancher_h"], "la dalle tiède donne un retard plus court")
check(z["arret_avant_cible"] > 0.1, "arrêt anticipé grâce à la dérive mesurée")
# après plusieurs jours de chauffe : les mesures dominent
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.025, "k_n": 300, "chauffe_n": 200, "chauffe_vitesse_moyenne": 0.8,
    "retard_reponse_min": 20, "retard_reponse_min_n": 60,
    "derive_apres_arret": 0.5, "derive_apres_arret_n": 60}}}
z = step(base + real_dt.timedelta(minutes=10))["zones"]["piece_de_vie"]
print("   rodé       : vitesse %s (%s) | retard %s h (%s) | arrêt %s °C"
      % (z["vitesse_montee"], z["vitesse_source"], z["retard_plancher_h"], z["retard_source"], z["arret_avant_cible"]))
check(z["vitesse_source"] == "mesure" and abs(z["vitesse_montee"] - 0.8) < 0.05, "vitesse mesurée dominante")
check(z["retard_source"] == "mesure" and abs(z["retard_plancher_h"] - 0.4) < 0.1, "retard mesuré dominant")
# la dérive fait couper la chauffe plus tôt
temps["sensor.test_piece_de_vie_temperature"] = 19.7
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["chauffe"] = True
    zone["historique"] = []
r = step(base + real_dt.timedelta(minutes=15))
z = r["zones"]["piece_de_vie"]
print("   à 19,7 °C pour une cible de 20 °C : chauffe=%s (arrêt à %s °C avant)" % (z["chauffe"], z["arret_avant_cible"]))
check(z["chauffe"] is False, "coupure anticipée : la dalle finira le travail")
# Passage suivant, dérive pas encore visible : la zone ne doit PAS repartir (19,7 °C est
# sous cible - 0,2 mais au-dessus du point d'arrêt cible - 0,5). Sinon marche/arrêt à chaque passage.
r = step(base + real_dt.timedelta(minutes=20))
z = r["zones"]["piece_de_vie"]
print("   5 min après l'arrêt, toujours 19,7 °C : chauffe=%s" % z["chauffe"])
check(z["chauffe"] is False, "pas de relance pendant la dérive (pas d'oscillation marche/arrêt)")
temps["sensor.test_piece_de_vie_temperature"] = 19.85
r = step(base + real_dt.timedelta(minutes=50))
check(r["zones"]["piece_de_vie"]["chauffe"] is False, "dérive en cours (19,85 °C) : toujours à l'arrêt")
# la dalle n'a pas fourni la dérive attendue : la pièce repasse sous le point d'arrêt → relance
temps["sensor.test_piece_de_vie_temperature"] = 19.35
r = step(base + real_dt.timedelta(minutes=60))
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "sous le point d'arrêt pendant la dérive : relance")
for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
    zone["chauffe"] = False
    zone["historique"] = []
    zone["derniere_chauffe"] = (base - real_dt.timedelta(minutes=120)).isoformat()
# fenêtre de dérive passée : même seuil de relance que pendant la dérive (ancien calcul :
# cible - 0,2, d'où un démarrage aussitôt annulé au passage suivant, voir section 30)
temps["sensor.test_piece_de_vie_temperature"] = 19.75
r = step(base + real_dt.timedelta(minutes=65))
check(r["zones"]["piece_de_vie"]["chauffe"] is False,
      "dérive terminée, 19,75 °C entre le point d'arrêt - 0,1 et cible - 0,2 : pas de démarrage (il serait annulé)")
temps["sensor.test_piece_de_vie_temperature"] = 19.35
r = step(base + real_dt.timedelta(minutes=70))
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "dérive terminée, sous le point d'arrêt - 0,1 : relance")


def repartir_propre():
    for zone in st.attrs["pyscript.chauffage_regulateur_memoire"].get("zones", {}).values():
        zone["fenetre"] = "non"; zone["fenetre_depuis"] = None; zone["historique"] = []; zone["chauffe"] = False


# 17. ATTENTE SOLAIRE : le soleil n'est pas encore là mais arrivera avant que le plancher réagisse
print("\nATTENTE SOLAIRE ÉTENDUE")
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 18), T(23, 59, 18))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {
    "piece_de_vie": {"k": 0.025, "k_n": 300, "g_solaire": 0.3, "apports_internes": 0.05}}}
soleil_dans_1h30 = [0.0, 0.0, 0.0] + [6.0] * 21
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": soleil_dans_1h30}}
for capteur in temps:
    temps[capteur] = 19.7
repartir_propre()
z = step(T(8, 55, day=18))["zones"]["piece_de_vie"]
print("   retard non mesuré, soleil dans 1 h 30 : %s | %s" % (z["etat"], z["raison"]))
check(z["chauffe"] is True, "plancher jamais chauffé : le retard par défaut ne sert pas à attendre le soleil")
st.attrs["pyscript.chauffage_modele"]["zones"]["piece_de_vie"].update({
    "retard_reponse_min": 90, "retard_reponse_min_n": 60})
repartir_propre()
z = step(T(9, 0, day=18))["zones"]["piece_de_vie"]
print("   retard mesuré 1,5 h, soleil dans 1 h 30 : %s | %s" % (z["etat"], z["raison"]))
check(z["etat"] == "ATTENTE_SOLAIRE" and z["chauffe"] is False, "retard mesuré : soleil attendu dans 1 h 30 (retard 1,5 h + 30 min), pas de chauffe")
st.values["input_number.chauffage_attente_solaire"] = "30"
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": [0.0] * 6 + [6.0] * 18}}
z = step(T(9, 5, day=18))["zones"]["piece_de_vie"]
check(z["chauffe"] is True, "soleil dans 3 h, au-delà de l'horizon : on chauffe")
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": soleil_dans_1h30}}
temps["sensor.test_piece_de_vie_temperature"] = 19.4
repartir_propre()
z = step(T(9, 10, day=18))["zones"]["piece_de_vie"]
check(z["chauffe"] is True, "garde-fou : 0,6 °C sous la cible, on chauffe malgré le soleil annoncé")
st.values.pop("input_number.chauffage_attente_solaire")


# 18. TÊTES REFERMÉES PENDANT LA CHAUFFE (eau chaude au collecteur)
print("\nSÉCURITÉS RELAIS")
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 19), T(23, 59, 20))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
for capteur in temps:
    temps[capteur] = 18.5
repartir_propre()
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"
st.values["switch.test_chaudiere"] = "off"
st.values["input_boolean.chauffage_general"] = "on"
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
base = T(8, 0, day=19)
step(base)
for t_ in ["climate.test_tete_piece_de_vie_1", "climate.test_tete_piece_de_vie_2", "climate.test_tete_cuisine_1", "climate.test_tete_chambre_1_1"]:
    st.attrs[t_]["hvac_action"] = "heating"
r = step(base + real_dt.timedelta(minutes=20))
check(st.values["switch.test_chaudiere"] == "on", "chauffe lancée, têtes confirmées")
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"          # l'eau chaude referme les têtes
del calls[:]
r = step(base + real_dt.timedelta(minutes=25))
check(st.values["switch.test_chaudiere"] == "on", "têtes refermées depuis moins de 5 min : on patiente")
r = step(base + real_dt.timedelta(minutes=31))
print("   ", r["relais_raison"])
check(st.values["switch.test_chaudiere"] == "off" and "aucune tête" in r["relais_raison"], "têtes refermées 6 min -> relais coupé malgré la durée minimale")
check(any("tetes_fermees" in str(c[2].get("notification_id")) for c in calls), "notification têtes refermées")
check(r["coupures_tetes_fermees"] == 1, "coupure comptée")
r = step(base + real_dt.timedelta(minutes=50))
check(st.values["switch.test_chaudiere"] == "off", "pas de relance tant qu'aucune tête ne se rouvre")
st.attrs["climate.test_tete_cuisine_1"]["hvac_action"] = "heating"
r = step(base + real_dt.timedelta(minutes=55))
check(st.values["switch.test_chaudiere"] == "on", "relance dès qu'une tête se rouvre")


# 19. RELAIS QUI NE RÉPOND PAS (indisponible, hors portée)
class ServiceRelaisMuet(ServiceReel):
    def call(self, domain, name, **kw):
        if domain == "switch":
            calls.append((domain, name, kw))
            return
        ServiceReel.call(self, domain, name, **kw)
g["service"] = ServiceRelaisMuet()
st.values["switch.test_chaudiere"] = "unavailable"
del calls[:]
step(base + real_dt.timedelta(minutes=60))
step(base + real_dt.timedelta(minutes=65))
check(not any(c[2].get("notification_id") == "chauffage_relais" for c in calls), "pas d'alerte avant 10 min")
r = step(base + real_dt.timedelta(minutes=71))
check(any(c[2].get("notification_id") == "chauffage_relais" for c in calls), "relais muet 10 min -> notification")
msg = [c[2].get("message") for c in calls if c[2].get("notification_id") == "chauffage_relais"][0]
check("ne communique plus" in msg and "Zigbee" not in msg.split("Aucun")[0] and "dBm" not in msg, "relais muet : message sans « liaison Zigbee », sans signal non mesuré")
_maintenant = base + real_dt.timedelta(minutes=71)
check("thermomètres répondent" in g["message_relais"]("on", "unavailable", 12, _maintenant), "relais muet, thermomètres présents -> alimentation du relais")
st.values["sensor.test_chaudiere_rssi"] = "-70"
check("dBm" not in g["message_relais"]("on", "unavailable", 12, _maintenant), "relais muet : aucun signal cité (capteur non lu, hors fiche)")
del st.values["sensor.test_chaudiere_rssi"]
check("Aucun thermomètre" in g["message_relais"]("on", "unavailable", 12, _maintenant + real_dt.timedelta(hours=5)), "rien ne répond -> clé Zigbee")
check("actionné à la main" in g["message_relais"]("off", "on", 12, _maintenant), "relais qui répond mais ne suit pas")
g["service"] = ServiceReel()
st.values["switch.test_chaudiere"] = "on"
del calls[:]
step(base + real_dt.timedelta(minutes=72))
check(any(c[1] == "dismiss" and c[2].get("notification_id") == "chauffage_relais" for c in calls), "relais revenu -> notification effacée")


# 20. PILOTAGE RÉEL ÉTEINT : le relais appartient à un autre chauffage, aucune commande ne part
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
step(base + real_dt.timedelta(minutes=80))           # sortie du pilotage : relais coupé
check(st.values["switch.test_chaudiere"] == "off", "sortie du pilotage réel -> relais coupé")
check(not st.attrs["pyscript.chauffage_regulateur_memoire"].get("relais_manuel"), "relais coupé par le régulateur : pas une prise en main")
salon = "climate.test_tete_piece_de_vie_1"
sejour = "climate.test_tete_piece_de_vie_2"
for t_ in tetes:
    st.attrs[t_]["temperature"] = 5.0
main = base + real_dt.timedelta(minutes=85)
step(main)                                            # arrêt constaté
check(st.attrs["pyscript.chauffage_regulateur_memoire"].get("relais_sortie") is None, "arrêt constaté : plus rien à renvoyer")
st.values["switch.test_chaudiere"] = "on"           # l'autre chauffage allume la chaudière
del calls[:]
for minute in (5, 9, 10, 12, 15, 30, 60, 180):
    step(main + real_dt.timedelta(minutes=minute, seconds=5))
check(st.values["switch.test_chaudiere"] == "on", "simulation : 3 h de chauffe d'un autre chauffage, relais jamais coupé")
check(not [c for c in calls if c[0] in ("switch", "climate", "number")], "simulation : aucune commande au relais ni aux têtes")
avis = [c for c in calls if "hors_pilotage" in str(c[2].get("notification_id"))]
check(len(avis) == 1 and avis[0][1] == "create" and "aucune commande" in avis[0][2]["message"], "simulation : un seul message, qui dit qu'aucune commande ne part")
check(st.attrs[salon]["temperature"] == 5.0 and st.attrs[sejour]["temperature"] == 5.0, "simulation : têtes intactes")
del calls[:]
st.values["switch.test_chaudiere"] = "off"
step(main + real_dt.timedelta(minutes=185))
check([c[1] for c in calls] == ["dismiss"], "relais éteint : message effacé, rien d'autre")
# Arrêt perdu à la sortie du pilotage : renvoyé, mais jamais au-delà de 15 min
sortie = main + real_dt.timedelta(minutes=200)
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
step(sortie)
g["service"] = ServiceRelaisMuet()
st.values["switch.test_chaudiere"] = "on"
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
del calls[:]
step(sortie + real_dt.timedelta(minutes=1))
step(sortie + real_dt.timedelta(minutes=6))
check([c[1] for c in calls if c[0] == "switch"] == ["turn_off", "turn_off"], "arrêt non constaté : renvoyé")
step(sortie + real_dt.timedelta(minutes=17))
del calls[:]
step(sortie + real_dt.timedelta(minutes=22))
check(not [c for c in calls if c[0] == "switch"], "au-delà de 15 min : plus aucune commande")
g["service"] = ServiceReel()
st.values["switch.test_chaudiere"] = "off"
# Prise en main en cours quand on éteint le pilotage : relais coupé une fois, message effacé
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
temps_avant = dict(temps)
for t_ in temps:
    temps[t_] = 25.0
step(sortie + real_dt.timedelta(minutes=30))
st.values["switch.test_chaudiere"] = "on"
step(sortie + real_dt.timedelta(minutes=35))
check(st.attrs["pyscript.chauffage_regulateur_memoire"].get("relais_manuel"), "pilotage réel : la prise en main existe toujours")
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
del calls[:]
step(sortie + real_dt.timedelta(minutes=36))
check(st.values["switch.test_chaudiere"] == "off", "sortie pendant une prise en main : relais coupé")
check(any(c[1] == "dismiss" and "hors_pilotage" in str(c[2].get("notification_id")) for c in calls), "message effacé")
temps.update(temps_avant)
step(sortie + real_dt.timedelta(minutes=40))
main = sortie + real_dt.timedelta(minutes=60)


# 21. ORDRE VANNE / RELAIS : à l'arrêt, relais d'abord, vanne 2 min après
print("\nTEMPORISATION DES VANNES")
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 21), T(23, 59, 21))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
for capteur in temps:
    temps[capteur] = 18.5
repartir_propre()
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"
st.values["switch.test_chaudiere"] = "off"
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
base = T(8, 0, day=21)
step(base)
salon = "climate.test_tete_piece_de_vie_1"
check(st.attrs[salon]["temperature"] == 30.0 and st.values["switch.test_chaudiere"] == "off",
      "démarrage : la vanne s'ouvre d'abord, relais encore ouvert")
st.attrs[salon]["hvac_action"] = "heating"
step(base + real_dt.timedelta(minutes=20))
check(st.values["switch.test_chaudiere"] == "on", "relais fermé une fois la vanne confirmée ouverte")
for capteur in temps:
    temps[capteur] = 20.5
arret = base + real_dt.timedelta(minutes=40)
r = step(arret)
check(st.values["switch.test_chaudiere"] == "off", "plus de demande : relais ouvert")
check(st.attrs[salon]["temperature"] == 30.0, "vanne encore ouverte à l'arrêt du relais")
step(arret + real_dt.timedelta(seconds=5))          # relance immédiate (changement d'état du relais)
check(st.attrs[salon]["temperature"] == 30.0, "relance immédiate : vanne toujours ouverte")
step(arret + real_dt.timedelta(minutes=1, seconds=30))
check(st.attrs[salon]["temperature"] == 30.0, "1 min 30 après l'arrêt : vanne toujours ouverte")
r = step(arret + real_dt.timedelta(minutes=2, seconds=5))
check(st.attrs[salon]["temperature"] == 5.0 and r["zones"]["piece_de_vie"]["vanne_ouverte"] is False,
      "2 min après l'arrêt du relais : vanne fermée")
check(g["VANNE_APRES_RELAIS_MIN"] == 2, "temporisation réglée à 2 min")


# 22. ZONE SATISFAITE PENDANT LA MARCHE : sa vanne se ferme si une autre assure le passage
print("\nZONE SATISFAITE PENDANT LA MARCHE")
for capteur in temps:
    temps[capteur] = 18.5
repartir_propre()
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"
cuisine = "climate.test_tete_cuisine_1"
base = T(14, 0, day=21)
step(base)
st.attrs[salon]["hvac_action"] = "heating"
step(base + real_dt.timedelta(minutes=20))
check(st.values["switch.test_chaudiere"] == "on", "chauffe lancée (pièce de vie, cuisine, chambre 1)")
temps["sensor.test_piece_de_vie_temperature"] = 20.5        # pièce de vie satisfaite
# pièce de vie satisfaite → la cuisine ne demande qu'à 1,5 °C sous son seuil (19,8 − 1,5 = 18,3).
temps["sensor.test_cuisine_temperature"] = 18.0
r = step(base + real_dt.timedelta(minutes=25))
check(st.attrs[salon]["temperature"] == 30.0, "aucune autre vanne confirmée ouverte : la pièce de vie reste ouverte")
st.attrs[cuisine]["hvac_action"] = "heating"                  # la tête cuisine confirme
r = step(base + real_dt.timedelta(minutes=30))
check(st.attrs[salon]["temperature"] == 5.0 and r["zones"]["piece_de_vie"]["vanne_ouverte"] is False,
      "cuisine confirmée ouverte : la vanne de la pièce de vie satisfaite se ferme")
check(st.attrs[cuisine]["temperature"] == 30.0 and st.values["switch.test_chaudiere"] == "on",
      "la cuisine continue de chauffer, relais en marche")
for capteur in temps:
    temps[capteur] = 20.5                                      # plus aucune demande
fin_marche = base + real_dt.timedelta(minutes=40)
step(fin_marche)
check(st.values["switch.test_chaudiere"] == "off" and st.attrs[cuisine]["temperature"] == 30.0,
      "dernière zone satisfaite : relais ouvert, sa vanne encore ouverte")
step(fin_marche + real_dt.timedelta(minutes=2, seconds=5))
check(st.attrs[cuisine]["temperature"] == 5.0, "puis fermée 2 min après")


# 22 bis. TÊTE ÉTEINTE : une zone dont aucune tête ne répond (pile) ne garde pas la chaudière en marche
print("\nTÊTE ÉTEINTE")
CH2 = "climate.test_tete_chambre_2_1"
calendrier_avant = st.attrs["pyscript.chauffage_calendar_state"]
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 21), T(23, 59, 21))]},
    "Z2": {"events": [ev("CONFORT", T(0, 0, 21), T(23, 59, 21))]}, "Z3": {"events": []}}}
for capteur in temps:
    temps[capteur] = 18.5
repartir_propre()
for t_ in tetes:
    st.values[t_] = "heat"
    st.attrs[t_]["hvac_action"] = "idle"
st.values[CH2] = "unavailable"
st.attrs[CH2] = {}
base = T(16, 0, day=21)
step(base)
st.attrs[salon]["hvac_action"] = "heating"
r = step(base + real_dt.timedelta(minutes=20))
check(st.values["switch.test_chaudiere"] == "on", "chauffe lancée par la pièce de vie (tête du salon confirmée)")
check(r["zones"]["chambre_2"]["vanne_ouverte"] is False, "chambre 2 sans tête joignable : vanne non comptée ouverte")
for capteur in temps:
    temps[capteur] = 20.5
temps["sensor.test_chambre_2_temperature"] = 18.5     # seule la chambre 2 demande encore
r = step(base + real_dt.timedelta(minutes=40))
print("   relais %s | %s" % (st.values["switch.test_chaudiere"], r.get("relais_raison", r.get("raison"))))
check(st.values["switch.test_chaudiere"] == "off",
      "seule la chambre 2 (tête éteinte) demande : relais arrêté, pas de chauffe des pièces satisfaites")
step(base + real_dt.timedelta(minutes=42, seconds=5))
check(st.attrs[salon]["temperature"] == 5.0, "vanne de la pièce de vie refermée 2 min après")
check(any("TETE_INJOIGNABLE" in str(e) for e in st.attrs[g["MEMOIRE"]].get("journal", [])), "demande ignorée journalisée")
st.values[CH2] = "heat"                                        # pile changée : la tête répond
st.attrs[CH2] = {"temperature": 5.0, "hvac_action": "idle"}
r = step(base + real_dt.timedelta(minutes=60))
check(r["zones"]["chambre_2"]["vanne_ouverte"] is True, "tête revenue : la chambre 2 rouvre sa vanne")
st.attrs["pyscript.chauffage_calendar_state"] = calendrier_avant


# 23. DOUCHE : la sonde de la salle de bain est mise de côté le temps de la douche
print("\nDOUCHE")
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
HUM_SDB = "sensor.test_salle_de_bain_humidite"
SDB = "sensor.test_salle_de_bain_temperature"
for capteur in temps:
    temps[capteur] = 20.0
temps[SDB] = 19.0
repartir_propre()
base = T(22, 0, day=22)
for i in range(13):                                      # une heure calme : humidité 55 %
    st.values[HUM_SDB] = "55"
    r = step(base + real_dt.timedelta(minutes=5 * i))
check(r["zones"]["salle_de_bain"]["douche"] is False and r["zones"]["salle_de_bain"]["source_temperature"] == "sonde",
      "humidité stable : mesure normale")
debut = base + real_dt.timedelta(minutes=65)
del calls[:]
st.values[HUM_SDB] = "70"
temps[SDB] = 19.4                                        # l'eau chaude réchauffe la pièce
r = step(debut)
z = r["zones"]["salle_de_bain"]
print("   douche : %s °C (%s), mesuré %s" % (z["temperature"], z["source_temperature"], temps[SDB]))
check(z["douche"] is True and z["temperature"] == 19.0 and z["source_temperature"] == "derniere_mesure_avant_douche",
      "+15 points d'humidité : douche, température d'avant la douche (19,0 et non 19,4)")
temps[SDB] = 19.5
st.values[HUM_SDB] = "66"
r = step(debut + real_dt.timedelta(minutes=50))
z = r["zones"]["salle_de_bain"]
print("   +50 min : %s °C (%s)" % (z["temperature"], z["source_temperature"]))
ecart_appris = st.attrs["pyscript.chauffage_regulateur_memoire"]["zones"]["salle_de_bain"]["ecart_aux_autres"]
check(z["douche"] is True and z["source_temperature"] == "estimation_douche"
      and abs(z["temperature"] - round(20.0 + ecart_appris, 2)) < 0.01 and z["temperature"] < 19.5,
      "après 45 min : estimation par les autres pièces (écart %s appris avant la douche), pas la mesure de 19,5" % ecart_appris)
check(z["fenetre"] == "non", "pas de détection de fenêtre pendant la douche")
st.values[HUM_SDB] = "57"
temps[SDB] = 19.3
r = step(debut + real_dt.timedelta(minutes=90))
z = r["zones"]["salle_de_bain"]
check(z["douche"] is False and z["source_temperature"] == "sonde" and z["temperature"] == 19.3,
      "humidité revenue à 2 points de son niveau d'avant : mesure reprise")
journal = st.attrs["pyscript.chauffage_regulateur_memoire"]["journal"]
check(any(j["evenement"] == "DOUCHE" for j in journal) and any(j["evenement"] == "DOUCHE_TERMINEE" for j in journal),
      "début et fin de douche journalisés")
# Humidité qui reste haute (linge qui sèche) : la mesure est reprise au bout de 4 h
debut2 = debut + real_dt.timedelta(hours=2)
for i in range(13):
    st.values[HUM_SDB] = "57"
    step(debut2 + real_dt.timedelta(minutes=5 * i))
st.values[HUM_SDB] = "75"
r = step(debut2 + real_dt.timedelta(minutes=65))
check(r["zones"]["salle_de_bain"]["douche"] is True, "nouvelle montée : douche")
r = step(debut2 + real_dt.timedelta(minutes=65 + 4 * 60 + 1))
check(r["zones"]["salle_de_bain"]["douche"] is False and r["zones"]["salle_de_bain"]["source_temperature"] == "sonde",
      "humidité toujours haute après 4 h : mesure reprise")
check(r["zones"]["piece_de_vie"]["douche"] is False, "les autres pièces ne sont pas concernées")


# 24. RELAIS FERMÉ À LA MAIN EN PILOTAGE RÉEL
print("\nRELAIS FERMÉ À LA MAIN (PILOTAGE RÉEL)")
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
st.values["input_boolean.chauffage_general"] = "on"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 23), T(23, 59, 24))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
for capteur in temps:
    temps[capteur] = 20.5                                 # aucune demande
repartir_propre()
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"
st.values["switch.test_chaudiere"] = "off"
base = T(10, 0, day=23)
step(base)
step(base + real_dt.timedelta(minutes=20))
check(st.attrs[salon]["temperature"] == 5.0 and st.values["switch.test_chaudiere"] == "off", "pilotage réel, aucune demande : tout fermé")
# a) sans demande de chauffe
st.values["switch.test_chaudiere"] = "on"
main = base + real_dt.timedelta(minutes=30)
r = step(main)
check(st.values["switch.test_chaudiere"] == "on" and st.attrs[salon]["temperature"] == 30.0,
      "relais fermé à la main : laissé fermé, têtes de la pièce de vie ouvertes")
check("à la main" in r["relais_raison"], "raison affichée")
st.attrs[salon]["hvac_action"] = "heating"
step(main + real_dt.timedelta(minutes=3))
check(st.values["switch.test_chaudiere"] == "on", "3 min : le régulateur n'y touche pas")
r = step(main + real_dt.timedelta(minutes=5, seconds=5))
print("   ", r["relais_raison"])
check(st.values["switch.test_chaudiere"] == "off", "5 min, pas de demande : relais rouvert sans attendre la durée minimale")
check(st.attrs[salon]["temperature"] == 30.0, "têtes encore ouvertes")
step(main + real_dt.timedelta(minutes=7, seconds=10))
check(st.attrs[salon]["temperature"] == 5.0, "têtes refermées 2 min après")
# b) avec demande de chauffe : le relais est gardé
st.attrs[salon]["hvac_action"] = "idle"
main = base + real_dt.timedelta(minutes=50)
temps["sensor.test_piece_de_vie_temperature"] = 19.0      # la pièce de vie demande de la chaleur
st.values["input_number.chauffage_fenetre_delta"] = "5"   # chute brusque du test : pas une fenêtre
st.values["switch.test_chaudiere"] = "on"
step(main)
st.attrs[salon]["hvac_action"] = "heating"
r = step(main + real_dt.timedelta(minutes=5, seconds=5))
print("   ", r["relais_raison"])
check(st.values["switch.test_chaudiere"] == "on" and r["relais_souhaite"] is True, "5 min, demande de chauffe : relais gardé fermé")
check(st.attrs[salon]["temperature"] == 30.0, "vanne de la pièce de vie ouverte, pilotage normal")
check(r["zones"]["piece_de_vie"]["tete_confirme_ouverture"] is True, "repris parce qu'une tête confirme son ouverture")
temps["sensor.test_piece_de_vie_temperature"] = 20.5
r = step(main + real_dt.timedelta(minutes=10))
check(st.values["switch.test_chaudiere"] == "on" and "minimale" in r["relais_raison"],
      "repris : durée minimale de marche comptée depuis la fermeture à la main")
r = step(main + real_dt.timedelta(minutes=16))
check(st.values["switch.test_chaudiere"] == "off", "demande satisfaite, 15 min écoulées : relais rouvert normalement")
step(main + real_dt.timedelta(minutes=18, seconds=10))
check(st.attrs[salon]["temperature"] == 5.0, "têtes refermées 2 min après")
# b2) demande de chauffe mais aucune tête ne confirme son ouverture : relais rouvert à la reprise
temps["sensor.test_piece_de_vie_temperature"] = 19.0
for t_ in tetes:
    st.attrs[t_]["hvac_action"] = "idle"
main_b2 = main + real_dt.timedelta(minutes=22)
st.values["switch.test_chaudiere"] = "on"
step(main_b2)
r = step(main_b2 + real_dt.timedelta(minutes=5, seconds=5))
print("   ", r["relais_raison"])
check(st.values["switch.test_chaudiere"] == "off" and "confirme" in r["relais_raison"],
      "demande mais aucune tête confirmée : jamais de relais gardé fermé")
step(main_b2 + real_dt.timedelta(minutes=7, seconds=10))
temps["sensor.test_piece_de_vie_temperature"] = 20.5
step(main_b2 + real_dt.timedelta(minutes=10))
# c) arrêt d'urgence pendant la prise en main : coupure immédiate
st.values["switch.test_chaudiere"] = "on"
step(main + real_dt.timedelta(minutes=40))
check(st.values["switch.test_chaudiere"] == "on" and st.attrs[salon]["temperature"] == 30.0, "nouvelle prise en main")
st.values["input_boolean.chauffage_general"] = "off"
step(main + real_dt.timedelta(minutes=41))
check(st.values["switch.test_chaudiere"] == "off", "chauffage général OFF : relais coupé tout de suite")
step(main + real_dt.timedelta(minutes=43, seconds=10))
check(st.attrs[salon]["temperature"] == 5.0, "têtes refermées 2 min après l'arrêt d'urgence")
# d) commande du régulateur : jamais prise pour une manœuvre manuelle
st.values["input_boolean.chauffage_general"] = "on"
temps["sensor.test_piece_de_vie_temperature"] = 19.0
base2 = main + real_dt.timedelta(minutes=60)
for i in range(3):
    step(base2 + real_dt.timedelta(minutes=5 * i))
check(st.values["switch.test_chaudiere"] == "off", "demande, aucune tête confirmée : le régulateur ne ferme pas le relais")
st.attrs[salon]["hvac_action"] = "heating"
for i in range(3, 6):
    step(base2 + real_dt.timedelta(minutes=5 * i))
check(st.values["switch.test_chaudiere"] == "on" and not st.attrs["pyscript.chauffage_regulateur_memoire"].get("relais_manuel"),
      "relais fermé par le régulateur : pas de prise en main")
st.values["input_number.chauffage_fenetre_delta"] = "0.8"


# 21. ABSENCE POSÉE SUR LA SEMAINE TYPE (Absent / Hors gel l'emportent)
print("\nABSENCE SUR LA SEMAINE TYPE")
g["service"] = ServiceDeco()
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.values["input_number.chauffage_hors_gel"] = "10.0"
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 20), T(23, 59, 22)),
                      ev("CONFORT", T(18, 0, 20), T(23, 0, 20)), ev("CONFORT", T(18, 0, 21), T(23, 0, 21)),
                      ev("ABSENT", T(0, 0, 20), T(12, 0, 21))]},
    "Z2": {"events": [ev("ECO", T(0, 0, 20), T(23, 59, 22)), ev("HORS_GEL", T(0, 0, 20), T(23, 59, 22))]},
    "Z3": {"events": [ev("CONFORT", T(0, 0, 20), T(23, 59, 22))]}}}
for capteur in temps:
    temps[capteur] = 14.2
repartir_propre()
r = step(T(19, 0, day=20))
pv = r["zones"]["piece_de_vie"]
print("   pièce de vie à 19:00 (Confort programmé, absent) : %s %s °C | relance %s" % (pv["mode_demande"], pv["cible_demandee"], pv["prochaine_relance"]))
check(pv["mode_demande"] == "ABSENT" and pv["cible_demandee"] == 14.0, "Absent posé sur le Confort du soir : consigne Absent")
check(pv["prochaine_relance"] is not None and pv["prochaine_relance"]["mode"] == "ECO"
      and pv["prochaine_relance"]["debut_evenement"].startswith("2054-12-21T12:00"), "fin d'absence anticipée (retour en Éco le 21 à 12:00) bien qu'aucun événement n'y commence")
check(r["zones"]["chambre_2"]["mode_demande"] == "HORS_GEL" and r["zones"]["chambre_2"]["cible_demandee"] == 10.0, "Hors gel posé sur l'Éco : consigne hors-gel")
check(r["zones"]["salle_de_bain"]["mode_demande"] == "CONFORT", "sans absence, la programmation normale s'applique")
r = step(T(19, 0, day=21))
check(r["zones"]["piece_de_vie"]["mode_demande"] == "CONFORT", "après l'absence, Confort l'emporte de nouveau sur Éco")


# 22. ALERTES SUR LE TÉLÉPHONE : une fois par contenu
print("\nALERTES SUR LE TÉLÉPHONE")
del calls[:]
envoyees = lambda: [c for c in calls if c[0] == "notify"]
st.attrs[g["ALERTES_ENVOYEES"]] = {}
g["notifier"]("essai", "Titre", "Message A")
g["notifier"]("essai", "Titre", "Message A")
check(len(envoyees()) == 1 and envoyees()[0][1] == "mobile_app_test", "même alerte répétée : un seul envoi sur mobile_app_test")
check(len([c for c in calls if c[1] == "create"]) == 2, "la notification HA, elle, est bien recréée")
g["notifier"]("essai", "Titre", "Message B")
check(len(envoyees()) == 2, "texte modifié : nouvel envoi")
g["effacer_notification"]("essai")
g["notifier"]("essai", "Titre", "Message B")
check(len(envoyees()) == 3, "alerte revenue après effacement : nouvel envoi")
g["notifier"]("chauffage_calendrier", "Chauffage - calendrier", "planning de secours", telephone=False)
check(len(envoyees()) == 3, "coupure iCloud (planning de secours) : rien sur le téléphone")
# Zone sans événement : un seul message pour les trois pièces de Z1, effacé au retour d'un événement
del calls[:]
st.attrs[g["ALERTES_ENVOYEES"]] = {}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": []}, "Z2": {"events": [ev("ECO", T(0, 0, 22), T(23, 59, 23))]},
    "Z3": {"events": [ev("ECO", T(0, 0, 22), T(23, 59, 23))]}}}
step(T(10, 0, day=22))
step(T(10, 5, day=22))
z1_envois = [c for c in envoyees() if "Z1" in c[2].get("message", "")]
print("   envois pour Z1 :", [c[2]["message"] for c in z1_envois])
check(len(z1_envois) == 1, "Z1 sans événement : un seul message pour ses trois pièces")
st.attrs["pyscript.chauffage_calendar_state"]["zones"]["Z1"]["events"] = [ev("ECO", T(0, 0, 22), T(23, 59, 23))]
step(T(10, 10, day=22))
check("chauffage_programmation_Z1" not in st.attrs[g["ALERTES_ENVOYEES"]], "événement revenu : alerte effacée (un prochain trou sera de nouveau signalé)")

# 23. ESSAIS DE CHAUFFE PENDANT L'ABSENCE
print("\nESSAIS PENDANT L'ABSENCE")
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ABSENT", T(0, 0, 23), T(0, 0, 26)), ev("CONFORT", T(18, 0, 24), T(23, 30, 24))]},
    "Z2": {"events": [ev("ABSENT", T(0, 0, 23), T(0, 0, 26))]},
    "Z3": {"events": [ev("CONFORT", T(19, 0, 24), T(23, 0, 24))]}}}
st.attrs[g["ESSAIS"]] = {"essais": [
    {"id": "Z1_a", "zone": "Z1", "mode": "CONFORT", "debut": T(7, 55, 24).isoformat(), "fin": T(9, 0, 24).isoformat()},
    {"id": "Z3_a", "zone": "Z3", "mode": "CONFORT", "debut": T(6, 0, 24).isoformat(), "fin": T(7, 0, 24).isoformat()},
    {"id": "Z3_b", "zone": "Z3", "mode": "ECO", "debut": T(19, 0, 24).isoformat(), "fin": T(21, 0, 24).isoformat()}]}
st.values[g["ESSAIS_INTERRUPTEUR"]] = "on"
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
for capteur in temps:
    temps[capteur] = 16.0
repartir_propre()
r = step(T(10, 0, day=23))
pv = r["zones"]["piece_de_vie"]
check(pv["mode_demande"] == "ABSENT" and pv["essai"] is False and pv["chauffe"] is False,
      "la veille à 10:00 : Absent de l'utilisateur, préchauffe pas encore commencée")
repartir_propre()
r = step(T(22, 0, day=23))
pv = r["zones"]["piece_de_vie"]
print("   22:00 : %s (%s °C), %s, relance %s" % (pv["mode_demande"], pv["cible_demandee"], pv["etat"], pv["prochaine_relance"]))
check(pv["mode_demande"] == "ABSENT" and pv["etat"] == "PRECHAUFFE" and pv["essai"] is True,
      "22:00 : préchauffe de l'essai en cours (comptée comme essai), Absent toujours affiché")
check(pv["prochaine_relance"] is not None and pv["prochaine_relance"]["mode"] == "CONFORT"
      and pv["prochaine_relance"]["essai"] is True and pv["prochaine_relance"]["debut_evenement"].startswith("2054-12-24T07:55"),
      "préchauffe calculée pour l'essai de 07:55 (comme un événement du calendrier)")
repartir_propre()
r = step(T(8, 0, day=24))
pv = r["zones"]["piece_de_vie"]
check(pv["mode_demande"] == "CONFORT" and pv["cible_demandee"] == 20.0 and pv["essai"] is True,
      "pendant l'essai : Confort de l'utilisateur (20 °C) à la place de l'Absent")
check(pv["mode_calendrier"] == "ABSENT", "le mode du calendrier de l'utilisateur reste publié à part")
check(r["zones"]["chambre_2"]["mode_demande"] == "ABSENT", "Z2 sans essai : Absent inchangé")
st.values[g["ESSAIS_INTERRUPTEUR"]] = "off"
repartir_propre()
r = step(T(8, 5, day=24))
check(r["zones"]["piece_de_vie"]["mode_demande"] == "ABSENT" and r["zones"]["piece_de_vie"]["essai"] is False,
      "interrupteur OFF : essai ignoré aussitôt")
st.values[g["ESSAIS_INTERRUPTEUR"]] = "on"
repartir_propre()
r = step(T(6, 30, day=24))
sdb = r["zones"]["salle_de_bain"]
check(sdb["mode_demande"] == "CONFORT" and sdb["essai"] is True and sdb["mode_calendrier"] == "AUCUN",
      "Z3 sans événement : l'essai s'applique")
repartir_propre()
r = step(T(19, 30, day=24))
sdb = r["zones"]["salle_de_bain"]
check(sdb["mode_demande"] == "CONFORT" and sdb["essai"] is False,
      "Confort programmé par l'utilisateur : il prime sur l'essai Éco (essai sans effet)")
# Plus aucun planning (calendrier illisible depuis plus de 24 h) : les essais sont ignorés
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": False, "zones": {}}
st.attrs[g["MEMOIRE"]]["calendrier_secours"] = {"zones": {}, "horodatage": T(0, 0, 20).isoformat()}
repartir_propre()
r = step(T(8, 10, day=24))
check(r["planning_source"] == "aucun" and r["zones"]["piece_de_vie"]["essai"] is False
      and r["zones"]["piece_de_vie"]["mode_demande"] == "AUCUN", "sans planning connu : essais ignorés, hors-gel")
# Marche du relais comptée pour le budget des essais
zones_essai = {"a": {"chauffe": True, "essai": True}, "b": {"chauffe": False, "essai": False}}
check(g["relais_pour_essais"](zones_essai, True, True, False) is True, "seul un essai chauffe : marche due à l'essai")
zones_mixte = {"a": {"chauffe": True, "essai": True}, "b": {"chauffe": True, "essai": False}}
check(g["relais_pour_essais"](zones_mixte, True, True, False) is False, "une zone chauffe pour l'utilisateur : pas comptée")
check(g["relais_pour_essais"](zones_essai, True, False, False) is False, "simulation : pas comptée")
check(g["relais_pour_essais"]({"a": {"chauffe": False}}, True, True, True) is True, "durée minimale de marche après un essai : comptée")
check(g["relais_pour_essais"]({"a": {"chauffe": False}}, True, True, False) is False, "relais sans essai : pas comptée")
memoire_test = {"derniere_execution": (T(10, 0, 24) - real_dt.timedelta(minutes=5)).isoformat(),
                "relais_pour_essais": True, "temps_relais_essais_min": 10.0}
check(g["compter_temps_essais"](memoire_test, T(10, 0, 24)) == 15.0, "5 min de marche pour l'essai ajoutées")
memoire_test["derniere_execution"] = (T(11, 0, 24) - real_dt.timedelta(minutes=60)).isoformat()
check(g["compter_temps_essais"](memoire_test, T(11, 0, 24)) == 25.0, "trou de 60 min : 10 min comptées au plus")

# 25. DÉRIVE JUSQU'AU PIC ET ATTENTE SOLAIRE
print("\nDÉRIVE JUSQU'AU PIC ET ATTENTE SOLAIRE")
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 25), T(23, 59, 26))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.values["sensor.test_exterieur_temperature"] = "5.0"
st.attrs[g["METEO"]] = {"temperature": 5.0}
for capteur in temps:
    temps[capteur] = 20.5
SEJOUR = "sensor.test_piece_de_vie_temperature"


def zone_pv(arret_il_y_a_min, derive_depuis_min, temperature, now):
    """Pièce de vie arrêtée il y a ... min ; mesure de dérive publiée en cours depuis ... (None = aucune)."""
    modele_pv = {"k": 0.025, "k_n": 300, "derive_apres_arret": 0.5, "derive_apres_arret_n": 60}
    if derive_depuis_min is not None:
        modele_pv["derive_en_cours_depuis"] = (now - real_dt.timedelta(minutes=derive_depuis_min)).isoformat()
    st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": modele_pv}}
    repartir_propre()
    st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = \
        (now - real_dt.timedelta(minutes=arret_il_y_a_min)).isoformat()
    temps[SEJOUR] = temperature
    return step(now)["zones"]["piece_de_vie"]


# Arrêt à cible - 0,48 (dérive apprise 0,5) il y a 2 h, pièce à 19,75 °C, pic pas encore atteint
z = zone_pv(120, 120, 19.75, T(10, 0, 25))
print("   2 h après l'arrêt, mesure en cours : chauffe=%s, fenêtre de dérive=%s, arrêt %s °C avant la cible"
      % (z["chauffe"], z["fenetre_derive"], z["arret_avant_cible"]))
check(z["fenetre_derive"] is True and z["chauffe"] is False,
      "dérive encore mesurée 2 h après l'arrêt : pas de relance au-dessus du point d'arrêt")
z = zone_pv(120, None, 19.75, T(10, 5, 25))
check(z["fenetre_derive"] is False and z["chauffe"] is False,
      "pic atteint (mesure terminée) : même seuil que pendant la dérive, pas de relance à 19,75 °C")
z = zone_pv(60, None, 19.75, T(10, 10, 25))
check(z["fenetre_derive"] is True and z["chauffe"] is False, "moins de 90 min après l'arrêt : fenêtre minimale conservée")
z = zone_pv(120, 120, 19.40, T(10, 15, 25))
check(z["chauffe"] is True, "pendant la mesure, sous le point d'arrêt - 0,1 : relance (confort)")
z = zone_pv(400, 400, 19.75, T(10, 20, 25))
check(z["fenetre_derive"] is False and z["chauffe"] is False,
      "publication figée au-delà de 6 h : ignorée (fenêtre fermée), seuil inchangé : pas de relance à 19,75 °C")
z = zone_pv(400, 400, 19.40, T(10, 25, 25))
check(z["fenetre_derive"] is False and z["chauffe"] is True, "publication figée, 19,40 °C sous le point d'arrêt - 0,1 : relance")

# Attente solaire : pièce de vie en chauffe à 20,27 °C pour 20,5 (ici 19,77 pour 20),
# arrêt anticipé 0,21 (dérive 0,55 mesurée une fois), soleil 0,08 °C/h au coucher, extérieur 15,5 °C.
st.values["sensor.test_exterieur_temperature"] = "15.5"
st.attrs[g["METEO"]] = {"temperature": 15.5}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.0218, "k_n": 632, "g_solaire": 0.397, "apports_internes": 0.05,
    "derive_apres_arret": 0.55, "derive_apres_arret_n": 1}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": [0.2, 0.15, 0.05] + [0.0] * 21}}
repartir_propre()
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["chauffe"] = True
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = T(18, 22, 25).isoformat()
temps[SEJOUR] = 19.77
z = step(T(18, 27, 25))["zones"]["piece_de_vie"]
print("   coucher du soleil, %s °C/h : %s | %s" % (z["apport_solaire_actuel"], z["etat"], z["raison"]))
check(z["arret_avant_cible"] > 0.2 and z["arret_avant_cible"] < 0.23, "arrêt anticipé reproduit (0,21)")
check(z["etat"] != "ATTENTE_SOLAIRE" and z["chauffe"] is True,
      "soleil plus faible que les pertes : pas d'« attente solaire », la chauffe continue jusqu'au point d'arrêt")
# Vrai soleil (1,2 °C/h) : l'attente reste possible et la montée attendue est affichée
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": [3.0] * 24}}
repartir_propre()
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["chauffe"] = True
z = step(T(12, 0, 26))["zones"]["piece_de_vie"]
print("   plein soleil : %s | %s" % (z["etat"], z["raison"]))
check(z["etat"] == "ATTENTE_SOLAIRE" and "(+0." in z["raison"], "le soleil fait monter la pièce : attente solaire, montée affichée")
# Soleil qui compense juste les pertes : la pièce « tient » mais ne monte pas → chauffe
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {"piece_de_vie": [0.25] * 24}}
repartir_propre()
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["chauffe"] = True
z = step(T(12, 5, 26))["zones"]["piece_de_vie"]
print("   soleil = pertes : %s | %s" % (z["etat"], z["raison"]))
check(z["chauffe"] is True, "le soleil ne fait que compenser les pertes : chauffe")
st.values["sensor.test_exterieur_temperature"] = "5.0"
st.attrs[g["METEO"]] = {"temperature": 5.0}

# 26. CONTRÔLE DU PILOTAGE DES TÊTES
#     ZHA recopie la consigne envoyée dès l'envoi : HA peut afficher 30 °C alors que la tête ne l'a jamais reçue
#     Seul hvac_action, rapporté par la tête, fait foi.
print("\nCONTRÔLE DU PILOTAGE DES TÊTES")
CH1 = "climate.test_tete_chambre_1_1"
SEJ = "climate.test_tete_piece_de_vie_2"
SALLE = "climate.test_tete_salle_de_bain_1"


class ServicePilotage(ServiceReel):
    """Têtes ZHA : HA affiche la consigne envoyée tout de suite ; la tête, si elle reçoit la commande,
    confirme (hvac_action). Une tête « sourde » ignore les commandes jusqu'à son n-ième envoi de consigne."""
    sourdes = {}          # tête -> numéro de l'envoi de consigne à partir duquel elle obéit (None : jamais)
    envois = {}
    def call(self, domain, name, **kw):
        ServiceReel.call(self, domain, name, **kw)
        e = kw.get("entity_id")
        if domain == "climate" and name == "set_temperature" and st.values.get(e) != "unavailable":
            self.envois[e] = self.envois.get(e, 0) + 1
            if e in self.sourdes and (self.sourdes[e] is None or self.envois[e] < self.sourdes[e]):
                return                                      # commande perdue : HA affiche quand même la valeur
            st.attrs[e]["hvac_action"] = "heating" if kw["temperature"] >= 30 else "idle"
            st.maj[e] = Clock.t + real_dt.timedelta(seconds=8)   # la tête confirme en quelques secondes


def envois_complets(tete, depuis):
    """Commandes reçues par une tête depuis l'indice `depuis` de calls : (décalage, mode, consigne)."""
    decalage = mode = consigne = 0
    for c in calls[depuis:]:
        if c[2].get("entity_id") == g["DECALAGES"][tete] and c[1] == "set_value":
            decalage += 1
        if c[2].get("entity_id") == tete and c[1] == "set_hvac_mode":
            mode += 1
        if c[2].get("entity_id") == tete and c[1] == "set_temperature":
            consigne += 1
    return decalage, mode, consigne


def journal_regulateur():
    return st.attrs[g["MEMOIRE"]].get("journal", [])


service_pilotage = ServicePilotage()
g["service"] = service_pilotage
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 27), T(23, 59, 28))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
for capteur in temps:
    temps[capteur] = 14.0
temps[SDB] = 21.0                                   # salle de bain : pas de demande (Z3 sans événement : hors-gel)
temps["sensor.test_chambre_2_temperature"] = 21.0
repartir_propre()
for t_ in tetes:
    st.values[t_] = "heat"
    st.attrs[t_] = {"temperature": 5.0, "hvac_action": "idle"}
    st.values[g["DECALAGES"][t_]] = "-6.0"
    st.maj.pop(t_, None)
st.values["switch.test_chaudiere"] = "off"
st.values["input_boolean.chauffage_general"] = "on"
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
for capteur in temps:
    temps[capteur] = 21.0
step(T(20, 30, 27))                                 # passage en réel, rien à chauffer
step(T(20, 50, 27))                                 # vannes des scénarios précédents refermées
for capteur in temps:
    temps[capteur] = 14.0
temps[SDB] = 21.0
temps["sensor.test_chambre_2_temperature"] = 21.0
repartir_propre()                                   # la baisse de 21 à 14 °C n'est pas une fenêtre ouverte

# a) Tête qui perd la commande d'ouverture, HA affiche 30 °C.
ServicePilotage.sourdes = {CH1: 2}                  # obéit au premier renvoi
ServicePilotage.envois = {}
t0 = T(21, 18, 27)
r = step(t0)
check(st.attrs[CH1]["temperature"] == 30.0 and st.attrs[CH1]["hvac_action"] == "idle",
      "tête qui perd la commande d'ouverture : HA affiche 30 °C, elle reste au repos")
check(r["zones"]["chambre_1"]["eau"] == "en_attente" and r["zones"]["piece_de_vie"]["eau"] == "en_attente",
      "eau « en attente » juste après la commande")
n = len(calls)
r = step(t0 + real_dt.timedelta(minutes=5))
check(st.values["switch.test_chaudiere"] == "on", "relais en marche pour les têtes confirmées (salon, séjour, cuisine)")
check(r["zones"]["chambre_1"]["eau"] == "non_confirmee", "chambre 1 : eau non confirmée (vanne commandée, tête au repos)")
check(r["zones"]["piece_de_vie"]["eau"] == "confirmee" and r["zones"]["piece_de_vie"]["eau_depuis"] == t0.isoformat(),
      "pièce de vie : eau confirmée depuis la commande (tête confirmée au premier contrôle)")
check(envois_complets(CH1, n) == (1, 1, 1),
      "commande complète renvoyée à la chambre 1 (décalage, mode, consigne) alors que HA affichait les bonnes valeurs")
check(envois_complets("climate.test_tete_piece_de_vie_1", n) == (0, 0, 0), "rien renvoyé aux têtes qui suivent")
check(any(e["evenement"] == "TETE_COMMANDE_RENVOYEE" and e["zone"] == "chambre_1" for e in journal_regulateur()),
      "renvoi journalisé")
check(st.attrs[CH1]["hvac_action"] == "heating", "la tête de la chambre 1 obéit au renvoi")
n = len(calls)
r = step(t0 + real_dt.timedelta(minutes=10))
check(r["zones"]["chambre_1"]["eau"] == "confirmee", "chambre 1 : eau confirmée après le renvoi")
check(r["zones"]["chambre_1"]["eau_depuis"] == (t0 + real_dt.timedelta(minutes=5, seconds=8)).isoformat(),
      "début de l'eau = confirmation de la tête (après le renvoi), pas la commande de 21:18")
check(any(e["evenement"] == "TETE_SUIT" and e["zone"] == "chambre_1" for e in journal_regulateur()),
      "retour à la normale journalisé")
check(not any(c[0] == "persistent_notification" and c[1] == "create" and "chambre_1" in str(c[2].get("notification_id"))
              for c in calls), "réglé par un renvoi : aucune notification")
check(r["zones"]["chambre_1"]["anomalie_tete"] is False, "pas d'anomalie publiée")
check(len([c for c in calls[n:] if c[0] not in ("persistent_notification", "notify")]) == 0,
      "têtes qui suivent : aucune commande répétée")

# b) Tête sourde dans une zone à deux têtes : le séjour ne répond jamais, le salon chauffe la pièce de vie.
#    Sans le contrôle par tête, la zone « confirmait » (salon) et le séjour n'était jamais vu.
for capteur in temps:
    temps[capteur] = 21.0                            # tout est satisfait : vannes fermées
r = step(t0 + real_dt.timedelta(minutes=40))
r = step(t0 + real_dt.timedelta(minutes=60))
check(st.values["switch.test_chaudiere"] == "off", "fin de chauffe")
for capteur in ["sensor.test_piece_de_vie_temperature"]:
    temps[capteur] = 14.0
ServicePilotage.sourdes = {SEJ: None}
ServicePilotage.envois = {}
t1 = T(23, 0, 27)
step(t1)
n = len(calls)
etapes = []
for minutes in [5, 10, 15, 20, 25, 30, 35, 40, 45, 50]:
    r = step(t1 + real_dt.timedelta(minutes=minutes))
    etapes.append(envois_complets(SEJ, n)[2])
print("   envois de consigne cumulés au séjour :", etapes)
check(etapes[:3] == [1, 2, 3], "tête sourde : un renvoi complet par passage, trois fois")
check(etapes[3:8] == [3, 3, 3, 3, 3] and etapes[8:] == [4, 4], "puis un renvoi toutes les 30 min (piles)")
notifs = [c for c in calls[n:] if c[0] == "persistent_notification" and c[1] == "create"
          and c[2].get("notification_id") == "chauffage_tete_piece_de_vie_2"]
check(len(notifs) == 1, "une seule notification pour la tête du séjour")
check(len(notifs) == 1 and "malgré 2 renvois" in notifs[0][2]["message"] and "touche de la tête" in notifs[0][2]["message"],
      "notification : renvois sans effet, et ce que l'utilisateur peut faire")
check(r["zones"]["piece_de_vie"]["anomalie_tete"] is True, "anomalie publiée pour la pièce de vie")
check(r["zones"]["piece_de_vie"]["eau"] == "confirmee", "la boucle du salon chauffe : eau confirmée pour la zone")
telephone = [c for c in calls[n:] if c[0] == "notify"]
check(len(telephone) == 1, "un seul envoi sur le téléphone")
ServicePilotage.sourdes = {}
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=80))           # renvoi suivant : la tête obéit
r = step(t1 + real_dt.timedelta(minutes=85))
check(st.attrs[SEJ]["hvac_action"] == "heating", "la tête du séjour finit par obéir")
check(any(c[1] == "dismiss" and c[2].get("notification_id") == "chauffage_tete_piece_de_vie_2" for c in calls[n:]),
      "notification effacée quand la tête suit")
check(r["zones"]["piece_de_vie"]["anomalie_tete"] is False, "anomalie levée")

# c) Sens fermeture : la tête de la cuisine chauffe alors qu'elle est commandée fermée et que HA affiche 5 °C
#    (réglages d'usine après un changement de pile).
temps["sensor.test_piece_de_vie_temperature"] = 21.0
temps["sensor.test_cuisine_temperature"] = 21.0
r = step(t1 + real_dt.timedelta(minutes=100))
r = step(t1 + real_dt.timedelta(minutes=120))
CUI = "climate.test_tete_cuisine_1"
check(st.attrs[CUI]["temperature"] == 5.0, "cuisine commandée fermée (HA : 5 °C)")
st.attrs[CUI]["hvac_action"] = "heating"
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=125))
check(r["zones"]["cuisine"]["eau"] == "non_fermee", "cuisine : tête ouverte alors que la vanne est commandée fermée")
check(envois_complets(CUI, n) == (1, 1, 1) and st.attrs[CUI]["hvac_action"] == "idle",
      "commande de fermeture complète renvoyée, la tête se referme")
r = step(t1 + real_dt.timedelta(minutes=130))
check(r["zones"]["cuisine"]["eau"] == "fermee", "cuisine : fermée")

# d) Tête revenue (indisponible → disponible) : commande complète, même si HA affiche les bonnes valeurs.
st.values[SALLE] = "unavailable"
r = step(t1 + real_dt.timedelta(minutes=135))
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=140))
check(envois_complets(SALLE, n) == (0, 0, 0), "tête indisponible : rien envoyé")
st.values[SALLE] = "heat"
st.attrs[SALLE] = {"temperature": 5.0, "hvac_action": "idle"}
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=145))
check(envois_complets(SALLE, n) == (1, 1, 1), "tête revenue : commande complète renvoyée")
check(any(e["evenement"] == "TETE_COMMANDE_RENVOYEE" and "revenue" in e["detail"] for e in journal_regulateur()),
      "retour journalisé")
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=150))
check(envois_complets(SALLE, n) == (0, 0, 0), "une seule fois")

# e) Bouton « pile changée » : deux envois complets (le second au passage suivant), puis plus rien.
def appui_bouton(bouton, quand):
    Clock.t = quand
    for k, v in temps.items():
        st.values[k] = None if v is None else str(v)
    g["regulateur_pile_tete"](var_name=bouton, value=quand.isoformat())
    return st.attrs["pyscript.chauffage_regulateur"]

n = len(calls)
appui_bouton("input_button.piles_tete_chambre_1_1", t1 + real_dt.timedelta(minutes=151))
check(envois_complets(CH1, n) == (1, 1, 1), "pile changée : commande complète envoyée tout de suite")
check(envois_complets(SALLE, n) == (0, 0, 0), "seulement à la tête concernée")
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=152))
check(envois_complets(CH1, n) == (0, 0, 0), "pas de second envoi avant le passage suivant")
r = step(t1 + real_dt.timedelta(minutes=156))
check(envois_complets(CH1, n) == (1, 1, 1), "second envoi complet au passage suivant")
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=161))
r = step(t1 + real_dt.timedelta(minutes=166))
check(envois_complets(CH1, n) == (0, 0, 0), "puis plus rien")
# Restauration de l'état du bouton au démarrage de HA (ancien appui) : ignorée.
n = len(calls)
Clock.t = t1 + real_dt.timedelta(minutes=167)
g["regulateur_pile_tete"](var_name="input_button.piles_tete_chambre_1_1",
                          value=(t1 - real_dt.timedelta(days=2)).isoformat())
check(envois_complets(CH1, n) == (0, 0, 0), "état du bouton restauré au démarrage de HA : ignoré")
# Bouton appuyé pendant que la tête redémarre (indisponible) : envoi à son retour.
st.values[CH1] = "unavailable"
n = len(calls)
appui_bouton("input_button.piles_tete_chambre_1_1", t1 + real_dt.timedelta(minutes=170))
check(envois_complets(CH1, n) == (0, 0, 0), "tête encore indisponible : rien envoyé")
st.values[CH1] = "heat"
st.attrs[CH1] = {"temperature": 5.0, "hvac_action": "idle"}
r = step(t1 + real_dt.timedelta(minutes=180))
check(envois_complets(CH1, n) == (1, 1, 1), "envoi complet dès que la tête répond")

# f) Simulation : pas d'état de l'eau publié (aucune commande, aucun contrôle).
st.values["input_boolean.chauffage_pilotage_reel"] = "off"
n = len(calls)
r = step(t1 + real_dt.timedelta(minutes=185))
check(r["zones"]["chambre_1"]["eau"] is None, "simulation : eau non publiée")
check(len([c for c in calls[n:] if c[0] in ("climate", "number")]) == 0, "simulation : aucune commande de tête")
g["service"] = ServiceDeco()

# 27. PRÉCHAUFFE : CALCUL QUI OSCILLE
# Cuisine à 23:57 : 19,76 °C, extérieur 7,7, k 0,02629, apports 0,0702, vitesse 0,275 (abaissée par les
# chauffes sans effet), retard 1,54 h, Confort 20,5 à 07:55. La pièce perd en évolution libre (≈ 0,32 °C/h) plus
# vite qu'elle ne monte en chauffe : l'itération à point fixe (4 passes) oscillait (10,6 → 4,2 → 7,4 → 4,7 h) et
# rendait une durée qui n'est pas la solution (6,93 h publiés, démarrage 00:54 au lieu de ≈ 01:55).
print("\n27. Préchauffe : calcul qui oscille (cuisine)")
n0 = T(23, 57, 3)
evs = [ev("ECO", T(18, 0, 3), n0 + real_dt.timedelta(hours=7.875)),
       ev("CONFORT", n0 + real_dt.timedelta(hours=7.875), n0 + real_dt.timedelta(hours=9))]
mod_c = {"zones": {"cuisine": {"k": 0.02629}}}
eco_avant27 = st.values.get("input_number.chauffage_eco")
print("   (Éco du banc à ce stade : %s, mis à 17,0 pour cette section)" % eco_avant27)
st.values["input_number.chauffage_eco"] = "17.0"
d27, plafond27, tdeb27 = g["duree_prechauffe"](19.76, 7.7, 0.02629, 20.5, 7.875, evs, n0, 0.275,
                                                mod_c, "cuisine", 0.0702, 1.54)
debut27 = max(0.0, 7.875 - d27)
t_dem = g["simuler_zone"](19.76, 7.7, 0.02629, debut27, mod_c, "cuisine", 0.0702)
besoin27 = (20.5 - t_dem) / 0.275 + 1.54
print("   durée %.2f h, T au démarrage %.2f, besoin réel à ce démarrage %.2f h" % (d27, tdeb27, besoin27))
check(not plafond27 and abs(d27 - 5.93) <= 0.1, "durée = solution du calcul (≈ 5,93 h), pas une valeur d'oscillation")
check(besoin27 <= d27 + 0.02, "démarrage assez tôt pour arriver à l'heure (besoin ≤ durée)")
check(abs(tdeb27 - t_dem) < 0.01, "température prévue au démarrage cohérente avec l'heure de démarrage")
# Cas qui converge en 4 passes (pertes faibles devant la vitesse) : résultat identique à l'ancien calcul.
def ancien_calcul(t0, k0, v0, r0, apports0):
    dd, prec = 0.0, 0.0
    for _i in range(4):
        _deb = max(0.0, 7.875 - dd)
        _t = g["simuler_zone"](t0, 7.7, k0, _deb, mod_c, "cuisine", apports0)
        # Consigne d'attente lue au plus tard 5 min avant l'événement.
        _c = g["cible_pour_mode"](g["mode_a"](evs, n0 + real_dt.timedelta(hours=max(0.0, min(_deb, 7.875 - 5 / 60.0)))))
        _t = max(_t, min(t0, _c - 0.2))
        prec, dd = dd, (20.5 - _t) / v0 + r0
    return dd, abs(dd - prec)
dd, conv = ancien_calcul(19.0, 0.008, 0.6, 1.0, 0.0)
d27b, p27b, t27b = g["duree_prechauffe"](19.0, 7.7, 0.008, 20.5, 7.875, evs, n0, 0.6, mod_c, "cuisine", 0.0, 1.0)
check(conv <= 0.05 and abs(d27b - dd) < 1e-9,
      "cas convergé en 4 passes : même résultat qu'avant (%.3f h / %.3f h, écart final %.3f h)" % (d27b, dd, conv))
# Cas lent (pertes ≈ moitié de la vitesse) : l'ancien calcul s'arrêtait avant d'avoir convergé ; solution exacte.
dd2, conv2 = ancien_calcul(19.0, 0.0185, 0.40, 1.0, 0.0)
d27d, p27d, t27d = g["duree_prechauffe"](19.0, 7.7, 0.0185, 20.5, 7.875, evs, n0, 0.40, mod_c, "cuisine", 0.0, 1.0)
_t = g["simuler_zone"](19.0, 7.7, 0.0185, 7.875 - d27d, mod_c, "cuisine", 0.0)
check(abs((20.5 - _t) / 0.40 + 1.0 - d27d) <= 0.02,
      "cas lent : durée = solution (%.2f h ; ancien calcul %.2f h, écart final %.2f h)" % (d27d, dd2, conv2))
# Démarrage déjà en retard (même en partant tout de suite) : durée ≥ temps restant, comme avant.
evs2 = [ev("ECO", T(18, 0, 3), n0 + real_dt.timedelta(hours=2)),
        ev("CONFORT", n0 + real_dt.timedelta(hours=2), n0 + real_dt.timedelta(hours=4))]
d27c, p27c, t27c = g["duree_prechauffe"](18.0, 7.7, 0.02629, 20.5, 2.0, evs2, n0, 0.275, mod_c, "cuisine", 0.0702, 1.54)
# La baisse jusqu'à l'événement n'est plus masquée par la consigne Confort : T prévue ≤ 18,0.
check(d27c >= 2.0 and t27c <= 18.0 + 0.01, "préchauffe en retard : départ immédiat (%.2f h ≥ 2 h)" % d27c)
st.values["input_number.chauffage_eco"] = eco_avant27


# 28. PETITES PIÈCES : tolérance de la cuisine (1,5 °C) et 1 h au plus pour les petites pièces seules
print("\n28. Cuisine : tolérance 1,5 °C ; cuisine / chambre 2 seules : 1 h de chaudière au plus")
CUI = "sensor.test_cuisine_temperature"
SEJT = "sensor.test_piece_de_vie_temperature"
CH2T = "sensor.test_chambre_2_temperature"
confort_avant28 = st.values.get("input_number.chauffage_confort")
st.values["input_number.chauffage_confort"] = "20.0"
service_pilotage.sourdes = {}
g["service"] = service_pilotage
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("CONFORT", T(0, 0, 29), T(23, 59, 31))]},
    "Z2": {"events": [ev("CONFORT", T(0, 0, 29), T(23, 59, 31))]}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
for capteur in temps:
    temps[capteur] = 21.0
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
st.attrs[g["MEMOIRE"]]["pause_chauffe_depuis"] = None
st.attrs[g["MEMOIRE"]]["defauts_chauffe"] = 0
st.attrs[g["MEMOIRE"]]["verrou_chauffe"] = False
for t_ in tetes:
    st.values[t_] = "heat"
    st.attrs[t_] = {"temperature": 5.0, "hvac_action": "idle"}
    st.values[g["DECALAGES"][t_]] = "-6.0"
    st.maj.pop(t_, None)
st.values["switch.test_chaudiere"] = "off"
st.values["input_boolean.chauffage_general"] = "on"
st.values["input_boolean.chauffage_pilotage_reel"] = "on"
b28 = T(1, 0, day=29)

# 28a. Tolérance : pièce de vie satisfaite (20,4 °C) → cuisine retenue jusqu'à 18,3 °C (19,8 − 1,5).
temps[SEJT] = 20.4
temps[CUI] = 19.0
r = step(b28)
zc = r["zones"]["cuisine"]
print("   cuisine 19,0 °C, pièce de vie 20,4 °C : %s | %s" % (zc["etat"], zc["raison"]))
check(zc["chauffe"] is False and zc["etat"] == "TOLERANCE_PIECE_OUVERTE" and zc["tolerance_piece_ouverte"] == 1.5,
      "pièce de vie satisfaite : cuisine à 19,0 °C sans chauffe (tolérance 1,5 °C)")
check(st.values["switch.test_chaudiere"] == "off", "aucune demande : relais arrêté")
temps[CUI] = 18.2
r = step(b28 + real_dt.timedelta(minutes=5))
check(r["zones"]["cuisine"]["chauffe"] is True, "cuisine à 18,2 °C, sous 18,3 : elle demande de la chaleur")
temps[CUI] = 19.0
temps[SEJT] = 19.6
r = step(b28 + real_dt.timedelta(minutes=10))
check(r["zones"]["piece_de_vie"]["chauffe"] is True and r["zones"]["cuisine"]["chauffe"] is True
      and r["zones"]["cuisine"]["tolerance_piece_ouverte"] == 0.0,
      "pièce de vie en demande : la cuisine chauffe normalement avec elle (pas de tolérance)")
check(r["zones"]["chambre_1"]["tolerance_piece_ouverte"] == 0.0 and r["zones"]["chambre_2"]["tolerance_piece_ouverte"] == 0.0,
      "la tolérance ne concerne que la cuisine")
_ref = {"piece_de_vie": {"temperature": 20.5, "fenetre": "ouverte", "chauffe": False}}
check(g["tolerance_piece_ouverte"]("cuisine", _ref) == 0.0
      and g["tolerance_piece_ouverte"]("cuisine", {"piece_de_vie": {"temperature": None, "fenetre": "non", "chauffe": False}}) == 0.0
      and g["tolerance_piece_ouverte"]("cuisine", {}) == 0.0
      and g["tolerance_piece_ouverte"]("cuisine", {"piece_de_vie": {"temperature": 20.5, "fenetre": "non", "chauffe": False}}) == 1.5
      and g["tolerance_piece_ouverte"]("chambre_1", {"piece_de_vie": {"temperature": 20.5, "fenetre": "non", "chauffe": False}}) == 0.0,
      "pas de tolérance si la pièce de vie a une fenêtre ouverte ou pas de mesure")

# 28b. Règle : chambre 2 seule, la pièce de vie doit démarrer sa préchauffe à 05:30 (Confort de 12:00,
#      6,5 h de préchauffe : modèle stable à 18,0 °C). Chaudière seulement à partir de 04:40 (50 min avant), en
#      continu jusqu'au démarrage de la pièce de vie : un seul démarrage, 50 min seule.
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 29), T(12, 0, 29)), ev("CONFORT", T(12, 0, 29), T(23, 59, 31))]},
    "Z2": {"events": [ev("CONFORT", T(0, 0, 29), T(23, 59, 31))]}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300, "apports_internes": 0.325}}}
for capteur in temps:
    temps[capteur] = 21.0
temps[SEJT] = 18.0
temps[CH2T] = 18.5
repartir_propre()
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
b = T(3, 0, day=29)
r = step(b)
pp = r["petites_pieces"]
zc2 = r["zones"]["chambre_2"]
print("   03:00 : %s | %s" % (r["relais_raison"], pp))
check(r["zones"]["piece_de_vie"]["prochaine_relance"]["demarrage_calcule"][11:16] == "05:30",
      "pièce de vie : préchauffe calculée à 05:30 (rendez-vous)")
check(zc2["chauffe"] is True and zc2["attente_autres_pieces"] is True and zc2["vanne_ouverte"] is True,
      "chambre 2 en demande, tête ouverte, en attente")
check(st.values["switch.test_chaudiere"] == "off" and "démarre à 05:30" in r["relais_raison"]
      and "à partir de 04:40" in r["relais_raison"], "pas de chaudière avant 04:40 (raison lisible)")
check(any(x.get("evenement") == "PETITES_PIECES_EN_ATTENTE" for x in st.attrs[g["MEMOIRE"]].get("journal", [])),
      "attente journalisée")
etats = []
t = b + real_dt.timedelta(minutes=5)
while t <= T(5, 50, day=29):
    r = step(t)
    etats.append((t.strftime("%H:%M"), st.values["switch.test_chaudiere"], r["petites_pieces"]["minutes"]))
    t += real_dt.timedelta(minutes=5)
marche = [e[0] for e in etats if e[1] == "on"]
print("   relais en marche de %s à %s ; compteur à 05:25 : %s min" % (marche[0] if marche else None,
      marche[-1] if marche else None, [e[2] for e in etats if e[0] == "05:25"]))
check(marche and marche[0] == "04:40", "chaudière lancée à 04:40, 50 min avant la pièce de vie")
check(all(e[1] == "on" for e in etats if e[0] >= "04:40"), "en marche sans interruption jusqu'à la pièce de vie (05:50)")
check(r["zones"]["piece_de_vie"]["chauffe"] is True and r["petites_pieces"]["minutes"] == 0.0,
      "05:30 : la pièce de vie chauffe, compteur des petites pièces remis à zéro")
check(max([e[2] for e in etats]) <= 50.5, "chambre 2 seule 50 min au plus (%s)" % max([e[2] for e in etats]))
check(any(x.get("evenement") == "PETITES_PIECES_AVANT_RENDEZ_VOUS" for x in st.attrs[g["MEMOIRE"]].get("journal", [])),
      "lancement avant rendez-vous journalisé")
check(not any(x.get("evenement") == "LIMITE_PETITES_PIECES" and x.get("heure", "") >= T(3, 0, 29).isoformat()
              for x in st.attrs[g["MEMOIRE"]].get("journal", [])), "jamais 60 min seule")

# 28c. Après la pièce de vie : chambre 2 de nouveau seule, aucune autre pièce ne doit démarrer → pas de prolongation.
temps[SEJT] = 20.5
t = T(6, 0, day=29)
r = step(t)
r = step(t + real_dt.timedelta(minutes=5))
print("   pièce de vie satisfaite : relais %s | %s" % (st.values["switch.test_chaudiere"], r["relais_raison"]))
check(st.values["switch.test_chaudiere"] == "off" and r["petites_pieces"]["limite"] is True
      and r["petites_pieces"]["rendez_vous_piece"] != "piece_de_vie",
      "chambre 2 seule après la pièce de vie : chaudière arrêtée (pas de prolongation seule ; chambre 1 à plus d'1 h)")
check(r["zones"]["chambre_2"]["chauffe"] is True and r["zones"]["chambre_2"]["vanne_ouverte"] is True,
      "tête de la chambre 2 laissée ouverte")
dc = st.attrs[g["MEMOIRE"]]["zones"]["chambre_2"].get("derniere_chauffe")
r = step(t + real_dt.timedelta(minutes=30))
check(st.attrs[g["MEMOIRE"]]["zones"]["chambre_2"].get("derniere_chauffe") == dc,
      "dernière chauffe de la chambre 2 figée pendant l'attente (pas de chauffe fictive)")

# 28d. Rendez-vous qui glisse pendant la marche seule : arrêt dès que l'heure ne suffit plus, reprise pour finir l'heure.
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 29), T(20, 0, 29)), ev("CONFORT", T(20, 0, 29), T(23, 59, 31))]},
    "Z2": {"events": [ev("CONFORT", T(0, 0, 29), T(23, 59, 31))]}, "Z3": {"events": []}}}
temps[SEJT] = 18.0                                         # préchauffe de la pièce de vie à 13:30
repartir_propre()
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
etats = []
t = T(12, 0, day=29)
while t <= T(13, 40, day=29):
    if t == T(13, 0, day=29):
        temps[SEJT] = 18.5                                 # elle se réchauffe : démarrage repoussé à 14:45
        repartir_propre()
    r = step(t)
    etats.append((t.strftime("%H:%M"), st.values["switch.test_chaudiere"], r["petites_pieces"]["minutes"],
                  r["petites_pieces"]["rendez_vous"]))
    t += real_dt.timedelta(minutes=5)
print("   " + " ".join(e[0] + ":" + e[1] for e in etats))
check([e[1] for e in etats if e[0] == "12:40"] == ["on"] and [e[1] for e in etats if e[0] == "12:55"] == ["on"],
      "lancée à 12:40 pour la pièce de vie de 13:30")
check([e[1] for e in etats if e[0] == "13:00"] == ["off"] or [e[1] for e in etats if e[0] == "13:05"] == ["off"],
      "rendez-vous repoussé à 14:45, au-delà de l'heure : arrêt")
t = T(13, 45, day=29)
etats2 = []
while t <= T(14, 50, day=29):
    r = step(t)
    etats2.append((t.strftime("%H:%M"), st.values["switch.test_chaudiere"], r["petites_pieces"]["minutes"]))
    t += real_dt.timedelta(minutes=5)
reprise = [e[0] for e in etats2 if e[1] == "on"]
total_seule = max([e[2] for e in etats2] + [0])
print("   reprise : %s ; minutes seule avant la pièce de vie : %s" % (reprise[:1], max([e[2] for e in etats2 if e[0] < "14:45"])))
check(reprise and reprise[0] >= "14:00" and all(e[1] == "on" for e in etats2 if e[0] >= reprise[0]),
      "reprise pour finir l'heure juste avant la pièce de vie, puis marche continue")
check(max([e[2] for e in etats2 if e[0] < "14:45"]) <= 60.5, "jamais plus de 60 min seule au total")

# 28e. Fonctions : cuisine + chambre 2 ensemble, plafond de 60 min, hors-gel, préchauffe nulle, remise à zéro.
check(len(g["PETITES_PIECES"]) == 2 and "cuisine" in g["PETITES_PIECES"] and "chambre_2" in g["PETITES_PIECES"],
      "petites pièces = cuisine et chambre 2")
def pdv_rdv(minutes, duree=2.0):
    return {"chauffe": False, "temperature": 19.0, "fenetre": "non",
            "prochaine_relance": {"demarrage_calcule": (T(5, 0, 30) + real_dt.timedelta(minutes=minutes)).isoformat(),
                                  "duree_prechauffe_h": duree}}
al3 = {"cuisine": True, "chambre_2": True, "piece_de_vie": True}
zones_test = {"cuisine": {"chauffe": True, "temperature": 18.0}, "chambre_2": {"chauffe": True, "temperature": 18.0},
              "piece_de_vie": pdv_rdv(30)}
mem_test = {"petites_pieces": {"minutes": 20.0, "passage": (T(5, 0, 30) - real_dt.timedelta(minutes=5)).isoformat(),
                               "seules": True, "limite": False}}
lim, rai = g["limiter_petites_pieces"](zones_test, al3, mem_test, T(5, 0, 30), True, [])
check(lim is False and "cuisine et chambre 2 seules" in rai and "avant pièce de vie" in rai,
      "cuisine + chambre 2 ensemble avant la pièce de vie : autorisées (%s)" % rai)
mem_test["petites_pieces"].update({"minutes": 58.0, "passage": (T(5, 0, 30) - real_dt.timedelta(minutes=5)).isoformat(),
                                   "seules": True, "epuise": False})
lim, rai = g["limiter_petites_pieces"](zones_test, al3, mem_test, T(5, 0, 30), True, [])
check(lim is True and "60 min de chaudière atteintes" in rai, "plafond de 60 min seules, même avec un rendez-vous (%s)" % rai)
mem_n = {"petites_pieces": {}}
lim, rai = g["limiter_petites_pieces"](dict(zones_test, piece_de_vie=pdv_rdv(30, 0.0)), al3, mem_n, T(5, 0, 30), False, [])
check(lim is True and "aucune autre pièce" in rai, "pièce de vie sans préchauffe à faire : pas de rendez-vous")
mem_n = {"petites_pieces": {}}
lim, rai = g["limiter_petites_pieces"](zones_test, {"cuisine": True, "chambre_2": True, "piece_de_vie": False}, mem_n,
                                       T(5, 0, 30), False, [])
check(lim is True, "tête de la pièce de vie injoignable : pas de rendez-vous")
zones_test["chambre_2"]["temperature"] = 10.5
mem_test["petites_pieces"]["passage"] = (T(5, 5, 30) - real_dt.timedelta(minutes=5)).isoformat()
lim2, rai2 = g["limiter_petites_pieces"](dict(zones_test, piece_de_vie={"chauffe": False, "temperature": 20.0}),
                                         al3, mem_test, T(5, 5, 30), True, [])
check(lim2 is False, "petite pièce sous 11 °C (plancher absolu + 1) : la limite ne s'applique pas")
mem_e = {"petites_pieces": {"minutes": 60.0, "passage": T(6, 0, 30).isoformat(), "seules": True, "epuise": True,
                            "limite": True}}
z_vides = {"cuisine": {"chauffe": False, "temperature": 20.5}, "chambre_2": {"chauffe": False, "temperature": 20.5}}
al = {"cuisine": True, "chambre_2": True, "piece_de_vie": True}
g["limiter_petites_pieces"](z_vides, al, mem_e, T(6, 5, 30), False, [])
g["limiter_petites_pieces"](z_vides, al, mem_e, T(8, 10, 30), False, [])
z_rdv = {"cuisine": {"chauffe": True, "temperature": 19.0}, "chambre_2": {"chauffe": False, "temperature": 20.5},
         "piece_de_vie": {"chauffe": False, "temperature": 19.0, "fenetre": "non",
                          "prochaine_relance": {"demarrage_calcule": T(8, 45, 30).isoformat(), "duree_prechauffe_h": 2.0}}}
l2, _r2 = g["limiter_petites_pieces"](z_rdv, al, mem_e, T(8, 15, 30), False, [])
check(l2 is False and mem_e["petites_pieces"]["minutes"] == 0.0,
      "après 2 h sans demande : nouvelle heure possible avant un rendez-vous")
st.values["input_number.chauffage_confort"] = confort_avant28

# 29. ARRÊT AVANT LA FIN DU CONFORT : heure calculée par le modèle pour chaque
#     chauffe = fin de la période - retard du plancher (dalle froide 2 h, dalle tiède 30 min dans ce banc).
print("\n29. Arrêt avant la fin du Confort : fin - retard du plancher calculé pour la chauffe")
st.values["input_number.chauffage_confort"] = "20.0"
st.values["input_number.chauffage_eco"] = "17.0"
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.025, "k_n": 300, "apports_internes": 0.3,
    "retard_dalle_froide_min": 120.0, "retard_dalle_froide_min_n": 500,
    "retard_dalle_tiede_min": 30.0, "retard_dalle_tiede_min_n": 500}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 30), T(17, 0, 30)), ev("CONFORT", T(17, 0, 30), T(22, 0, 30)),
                      ev("ECO", T(22, 0, 30), T(23, 59, 31))]},
    "Z2": {"events": [ev("ECO", T(0, 0, 30), T(23, 59, 31))]}, "Z3": {"events": []}}}
for capteur in temps:
    temps[capteur] = 21.0
temps[SEJT] = 19.0
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}

# 29a. 19:00, dalle froide : arrêt calculé 20:00 (22:00 - 2 h), chauffe normale avant.
r = step(T(19, 0, day=30))
pv = r["zones"]["piece_de_vie"]
fa = pv["fin_anticipee"]
print("   19:00 dalle froide : %s | %s" % (pv["etat"], fa))
check(pv["etat"] == "CHAUFFE" and pv["chauffe"] is True, "19:00, 19,0 °C pour 20,0 : chauffe")
check(fa is not None and fa["fin_periode"][11:16] == "22:00" and fa["arret_calcule"][11:16] == "20:00"
      and fa["active"] is False and fa["cible_suivante"] == 17.0, "fin du Confort 22:00, arrêt calculé 20:00 (dalle froide, 2 h)")
# 29b. 19:05 : la pièce chauffe, dalle tiède → retard 30 min, arrêt recalculé à 21:29.
r = step(T(19, 5, day=30))
fa = r["zones"]["piece_de_vie"]["fin_anticipee"]
check(fa["arret_calcule"][11:16] == "21:29" and fa["retard_h"] == 0.51,
      "dalle tiède : arrêt recalculé à 21:29 (retard 0,51 h) — valeur calculée pour chaque chauffe")
for minute in range(10, 150, 10):
    r = step(T(19, 0, day=30) + real_dt.timedelta(minutes=minute))
check(st.values["switch.test_chaudiere"] == "on", "chaudière en marche pendant le Confort")
temps[SEJT] = 19.5
r = step(T(21, 25, day=30))
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "21:25, avant l'arrêt calculé : chauffe")
# 29c. 21:30 : l'arrêt calculé est passé → la pièce poursuit la consigne suivante (Éco 17), la dalle finit le Confort.
r = step(T(21, 30, day=30))
pv = r["zones"]["piece_de_vie"]
print("   21:30 : %s | %s | relais %s" % (pv["etat"], pv["raison"], st.values["switch.test_chaudiere"]))
check(pv["etat"] == "FIN_ANTICIPEE" and pv["chauffe"] is False and pv["cible_optimisee"] == 17.0
      and pv["cible_demandee"] == 20.0, "21:30 : arrêt anticipé, cible 17 °C (Confort affiché 20 °C)")
check("fin à 22:00 anticipée" in pv["raison"] and "arrêt calculé 21:29" in pv["raison"], "raison lisible")
check(st.values["switch.test_chaudiere"] == "off", "chaudière arrêtée 30 min avant la fin du Confort")
check(any(x.get("evenement") == "FIN_ANTICIPEE" and x.get("zone") == "piece_de_vie"
          for x in st.attrs[g["MEMOIRE"]].get("journal", [])), "arrêt anticipé journalisé")
# 29d. Pièce sous la consigne suivante : elle chauffe pour elle.
repartir_propre()
temps[SEJT] = 16.5
r = step(T(21, 45, day=30))
pv = r["zones"]["piece_de_vie"]
check(pv["chauffe"] is True and pv["cible_optimisee"] == 17.0, "16,5 °C sous l'Éco qui suit : chauffe pour l'Éco")

# 29e. Baisse courte (Éco de 45 min entre deux Confort) : pas d'arrêt anticipé, la chaleur sert au Confort suivant.
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 31), T(17, 0, 31)), ev("CONFORT", T(17, 0, 31), T(22, 0, 31)),
                      ev("ECO", T(22, 0, 31), T(22, 45, 31)), ev("CONFORT", T(22, 45, 31), T(23, 30, 31)),
                      ev("ECO", T(23, 30, 31), T(23, 59, 31))]},
    "Z2": {"events": [ev("ECO", T(0, 0, 31), T(23, 59, 31))]}, "Z3": {"events": []}}}
repartir_propre()
temps[SEJT] = 19.5
r = step(T(21, 35, day=31))
pv = r["zones"]["piece_de_vie"]
print("   baisse courte : %s | %s" % (pv["etat"], pv["fin_anticipee"]))
check(pv["chauffe"] is True and pv["etat"] == "CHAUFFE" and pv["fin_anticipee"].get("ignoree"),
      "Éco de 45 min avant un autre Confort : la chauffe continue")

# 29f. Confort court du matin (07:55-09:00) : préchauffe coupée à 09:00 - retard.
def T1(h, m=0, day=1):
    return real_dt.datetime(2055, 1, day, h, m, tzinfo=real_dt.timezone(real_dt.timedelta(hours=1)))
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(23, 30, 31), T1(7, 55)), ev("CONFORT", T1(7, 55), T1(9, 0)),
                      ev("ECO", T1(9, 0), T1(23, 59, 2))]},
    "Z2": {"events": [ev("ECO", T(23, 30, 31), T1(23, 59, 2))]}, "Z3": {"events": []}}}
repartir_propre()
temps[SEJT] = 19.0
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = T(22, 0, day=31).isoformat()
r = step(T1(7, 5))
pv = r["zones"]["piece_de_vie"]
print("   07:05 dalle froide : %s | %s" % (pv["etat"], pv["raison"]))
check(pv["prochaine_relance"]["demarrage_calcule"][11:16] < "07:05" and pv["etat"] == "FIN_ANTICIPEE"
      and pv["chauffe"] is False, "préchauffe pas encore lancée à 07:05, dalle froide : trop tard pour le Confort (arrêt 07:00)")
check("arrêt calculé 07:00" in pv["raison"], "arrêt calculé 07:00 (09:00 - 2 h)")
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = T1(7, 5).isoformat()
r = step(T1(7, 10))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"] is True and pv["fin_anticipee"]["arret_calcule"][11:16] == "08:29",
      "préchauffe en cours (dalle tiède) : elle continue jusqu'à 08:29")
r = step(T1(8, 30))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "FIN_ANTICIPEE" and pv["chauffe"] is False and pv["mode_demande"] == "CONFORT",
      "08:30, en plein Confort : arrêt, la dalle finit jusqu'à 09:00")

# 29g. Fonction : fin de période avec des événements qui se chevauchent (Confort posé sur une semaine Éco).
evs = [ev("ECO", T1(0, 0, 3), T1(23, 0, 3)), ev("CONFORT", T1(17, 0, 3), T1(22, 0, 3))]
fin_, suivante_ = g["fin_de_periode"](evs, T1(18, 0, 3), 20.0)
check(fin_ == T1(22, 0, 3) and suivante_ == 17.0, "Confort sur une semaine Éco : fin à 22:00, Éco ensuite")
fin_, suivante_ = g["fin_de_periode"]([ev("CONFORT", T1(17, 0, 3), T1(22, 0, 3)), ev("CONFORT", T1(22, 0, 3), T1(23, 0, 3)),
                                       ev("ECO", T1(23, 0, 3), T1(23, 59, 3))],
                                      T1(18, 0, 3), 20.0)
check(fin_ == T1(23, 0, 3), "deux Confort qui se suivent : une seule fin, à 23:00")
fin_, suivante_ = g["fin_de_periode"]([ev("ECO", T1(0, 0, 3), T1(18, 0, 4))], T1(9, 0, 3), 17.0)
check(fin_ is None, "fin d'un événement au bord de l'horizon du calendrier (rien de connu après) : pas de baisse")
# 29h. Essai programmé : pas d'arrêt anticipé, sa durée fait partie de la mesure.
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ABSENT", T1(0, 0, 3), T1(23, 59, 4))]},
    "Z2": {"events": [ev("ABSENT", T1(0, 0, 3), T1(23, 59, 4))]}, "Z3": {"events": []}}}
st.attrs[g["ESSAIS"]] = {"essais": [{"id": "Z1_t", "zone": "Z1", "mode": "CONFORT",
                                     "debut": T1(10, 0, 3).isoformat(), "fin": T1(12, 0, 3).isoformat()}]}
essais_avant29 = st.values.get(g["ESSAIS_INTERRUPTEUR"])
st.values[g["ESSAIS_INTERRUPTEUR"]] = "on"
repartir_propre()
temps[SEJT] = 18.0
r = step(T1(11, 50, 3))
pv = r["zones"]["piece_de_vie"]
check(pv["essai"] is True and pv["chauffe"] is True and pv["fin_anticipee"] is None,
      "essai qui finit dans 10 min : il chauffe jusqu'au bout (%s)" % pv["etat"])
st.attrs[g["ESSAIS"]] = {"essais": []}
st.values[g["ESSAIS_INTERRUPTEUR"]] = essais_avant29

# 30. CORRECTIONS : un seul seuil de relance ; rendez-vous des petites pièces fiable.
print("\n30. Un seul seuil de relance (plus de démarrage aussitôt annulé) ; rendez-vous des petites pièces fiable")
srz = g["seuil_relance_zone"]
check(abs(srz(17.0, 0.26) - 16.64) < 1e-9 and abs(srz(17.0, 0.1) - 16.8) < 1e-9 and abs(srz(20.5, 0.22) - 20.18) < 1e-9,
      "seuil = min(cible - 0,2, cible - arrêt - 0,1) : 16,64 (arrêt 0,26), 16,8 (arrêt 0,1), 20,18 (Confort 20,5, arrêt 0,22)")
# 30a. Pièce de vie à 16,78 °C, Éco 17, dérive apprise 0,26, dernière chauffe il y a 2 jours.
st.values["input_number.chauffage_eco"] = "17.0"
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T1(0, 0, 12), T1(23, 59, 13))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.025, "k_n": 300, "derive_apres_arret": 0.26, "derive_apres_arret_n": 500}}}
for capteur in temps:
    temps[capteur] = 17.5
repartir_propre()
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = T1(2, 38, 10).isoformat()
temps[SEJT] = 16.78
z1 = step(T1(2, 38, 12))["zones"]["piece_de_vie"]
z2 = step(T1(2, 43, 12))["zones"]["piece_de_vie"]
print("   16,78 °C, Éco 17, arrêt %s : passage 1 %s (fenêtre %s), passage 2 %s (fenêtre %s)"
      % (z1["arret_avant_cible"], z1["etat"], z1["fenetre_derive"], z2["etat"], z2["fenetre_derive"]))
check(abs(z1["arret_avant_cible"] - 0.26) < 0.01, "arrêt anticipé 0,26 (dérive apprise)")
check(z1["chauffe"] is False and z2["chauffe"] is False,
      "16,78 °C (entre 16,64 et 16,8) hors fenêtre de dérive : aucun démarrage, donc rien à annuler")
temps[SEJT] = 16.63
z3 = step(T1(3, 38, 12))["zones"]["piece_de_vie"]
temps[SEJT] = 16.61                       # retard du plancher : la pièce baisse encore
z4 = step(T1(3, 43, 12))["zones"]["piece_de_vie"]
check(z3["chauffe"] is True and z4["chauffe"] is True and z4["fenetre_derive"] is True,
      "16,63 °C sous 16,64 : relance, poursuivie au passage suivant (fenêtre de dérive, même seuil)")
temps[SEJT] = 16.66
z5 = step(T1(4, 13, 12))["zones"]["piece_de_vie"]
check(z5["chauffe"] is False, "au-dessus de 16,64 : arrêt, la dérive de la dalle fait le reste (comportement inchangé)")
# Arrêt anticipé par défaut (0,1) : relance à cible - 0,2 comme avant.
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300}}}
repartir_propre()
st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["derniere_chauffe"] = T1(2, 38, 10).isoformat()
temps[SEJT] = 16.79
z6 = step(T1(6, 0, 12))["zones"]["piece_de_vie"]
check(z6["chauffe"] is True and abs(z6["arret_avant_cible"] - 0.1) < 1e-9, "arrêt 0,1 (défaut) : relance à 16,8 inchangée")

# 30b. Rendez-vous fiable : l'autre pièce doit être prévue, à son démarrage, 0,2 °C sous son seuil de relance.
def ch1_rdv(minutes, prevue, arret=0.22, cible=20.5, duree=1.06):
    relance = {"demarrage_calcule": (T1(17, 8, 14) + real_dt.timedelta(minutes=minutes)).isoformat(),
               "duree_prechauffe_h": duree, "cible": cible}
    if prevue is not None:
        relance["temperature_prevue_au_demarrage"] = prevue
    zone = {"chauffe": False, "temperature": 20.5, "fenetre": "non", "prochaine_relance": relance}
    if arret is not None:
        zone["arret_avant_cible"] = arret
    return zone
al_ch = {"chambre_2": True, "chambre_1": True, "cuisine": True}
ch2_seule = {"chauffe": True, "temperature": 19.7}
rdv_fn = g["rendez_vous_autres_pieces"]
# Chambre 1 prévue à 20,30 à son démarrage (17:54), seuil 20,18 : jamais en demande.
m_, p_ = rdv_fn({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 20.30)}, al_ch, T1(17, 8, 14))
check(m_ is None and p_ is None, "chambre 1 prévue à 20,30 (seuil 20,18) → pas de rendez-vous")
mem_r = {"petites_pieces": {}}
lim_r, rai_r = g["limiter_petites_pieces"]({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 20.30)}, al_ch, mem_r,
                                           T1(17, 8, 14), False, [])
check(lim_r is True and "aucune autre pièce" in rai_r,
      "chambre 2 seule : chaudière non lancée sur un rendez-vous incertain (%s)" % rai_r)
m_, p_ = rdv_fn({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 19.95)}, al_ch, T1(17, 8, 14))
check(p_ == "chambre_1" and abs(m_ - 46) < 0.01, "chambre 1 prévue à 19,95 (0,23 sous le seuil) : rendez-vous retenu")
m_, p_ = rdv_fn({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 20.0)}, al_ch, T1(17, 8, 14))
check(p_ is None, "chambre 1 prévue à 20,00 (0,18 sous le seuil, moins de 0,2) : pas de rendez-vous")
m_, p_ = rdv_fn({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 20.05, arret=None)}, al_ch, T1(17, 8, 14))
check(p_ == "chambre_1", "arrêt anticipé non publié : seuil par défaut 20,3, prévue 20,05 → rendez-vous retenu")
m_, p_ = rdv_fn({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, None)}, al_ch, T1(17, 8, 14))
check(p_ == "chambre_1", "température prévue absente : rendez-vous retenu comme avant (aucune donnée pour le juger)")
mem_r = {"petites_pieces": {}}
lim_r, rai_r = g["limiter_petites_pieces"]({"chambre_2": ch2_seule, "chambre_1": ch1_rdv(46, 19.5)}, al_ch, mem_r,
                                           T1(17, 8, 14), False, [])
check(lim_r is False and "chaudière lancée avant" in rai_r,
      "rendez-vous sûr (19,5 prévus) à 46 min : chaudière lancée pour la chambre 2 (%s)" % rai_r)
st.values["input_number.chauffage_eco"] = "17.0"

# 31. Tolérance d'arrivée 1 °C (préchauffe visée = consigne - 0,8) et pas de démarrage tardif.
print("\n31. Tolérance d'arrivée : préchauffe visée à consigne - 0,8 ; pas de chauffe qui arriverait après la fin")
g["TOLERANCE_ARRIVEE"] = 0.8
g["DEMARRAGE_TARDIF_MARGE_H"] = 0.5
confort_avant31 = st.values.get("input_number.chauffage_confort")
st.values["input_number.chauffage_confort"] = "20.0"
st.values["input_number.chauffage_eco"] = "17.0"
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.attrs[g["ESSAIS"]] = {"essais": []}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300, "apports_internes": 0.325}}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 29), T(12, 0, 29)), ev("CONFORT", T(12, 0, 29), T(23, 59, 31))]},
    "Z2": {"events": []}, "Z3": {"events": []}}}
for capteur in temps:
    temps[capteur] = 21.0
temps[SEJT] = 18.0
repartir_propre()
st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
    zone_m["prechauffe_evenement"] = None
r = step(T(3, 0, day=29))
rl = r["zones"]["piece_de_vie"]["prochaine_relance"]
print("   03:00 :", rl)
check(rl["cible"] == 20.0 and rl["cible_prechauffe"] == 19.2, "cible 20,0 ; cible de préchauffe 19,2")
check(rl["demarrage_calcule"][11:16] in ["07:29", "07:30", "07:31"], "démarrage calculé 07:30 (c'était 05:30 sans tolérance)")
g["PRECHAUFFE_MAINTENUE"] = False
r = step(T(7, 35, day=29))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "PRECHAUFFE" and pv["cible_optimisee"] == 19.2 and pv["chauffe"] is True, "07:35 : PRECHAUFFE, cible 19,2, chauffe (18,0 sous 19,0)")
check("visée 19.2" in pv["raison"], "raison : visée 19,2 °C")
temps[SEJT] = 19.05
r = step(T(7, 40, day=29))
check(r["zones"]["piece_de_vie"]["chauffe"] is False, "07:40, 19,05 °C : plus de chauffe (au-dessus de 19,0)")
r = step(T(12, 0, day=29))
pv = r["zones"]["piece_de_vie"]
check(pv["cible_optimisee"] == 20.0 and pv["chauffe"] is True and pv["etat"] == "CHAUFFE", "12:00 : période commencée, cible 20,0, chauffe")
rl = g["prochaine_relance"]([ev("ECO", T(0, 0, 29), T(12, 0, 29)), dict(ev("CONFORT", T(12, 0, 29), T(23, 0, 29)), essai=True)],
                            T(3, 0, day=29), 18.0, 5.0, 0.025, 17.0, 0.4, {}, None, 0.325, 1.5)
check(rl is not None and rl["cible_prechauffe"] == rl["cible"], "essai programmé : pas de tolérance")
# Démarrage tardif (montage de la section 29 : retard dalle froide 2 h, tiède 30 min)
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.025, "k_n": 300, "apports_internes": 0.3,
    "retard_dalle_froide_min": 120.0, "retard_dalle_froide_min_n": 500,
    "retard_dalle_tiede_min": 30.0, "retard_dalle_tiede_min_n": 500}}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 30), T(17, 0, 30)), ev("CONFORT", T(17, 0, 30), T(22, 0, 30)),
                      ev("ECO", T(22, 0, 30), T(23, 59, 31))]},
    "Z2": {"events": [ev("ECO", T(0, 0, 30), T(23, 59, 31))]}, "Z3": {"events": []}}}
temps[SEJT] = 19.0
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
r = step(T(19, 25, day=30))
pv = r["zones"]["piece_de_vie"]
fa = pv["fin_anticipee"]
print("   19:25 :", pv["etat"], fa)
check(pv["chauffe"] is True and fa["dernier_demarrage"][11:16] == "19:30" and fa["arret_calcule"][11:16] == "20:00",
      "19:25 : chauffe ; dernier démarrage 19:30, arrêt calculé 20:00")
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
r = step(T(19, 35, day=30))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "FIN_ANTICIPEE" and pv["chauffe"] is False and pv["fin_anticipee"]["active"] is True,
      "19:35 sans chauffe en cours : FIN_ANTICIPEE, pas de démarrage tardif")
g["DEMARRAGE_TARDIF_MARGE_H"] = 0.0
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
r = step(T(19, 40, day=30))
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "marge 0 (comportement d'avant) : le même passage chauffe")
g["DEMARRAGE_TARDIF_MARGE_H"] = 0.5
# Chauffe en cours depuis 19:25 : elle continue jusqu'à 21:29 puis s'arrête (comme 29b-29c)
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
t = T(19, 25, day=30)
while t < T(21, 25, day=30):
    r = step(t)
    t += real_dt.timedelta(minutes=5)
temps[SEJT] = 19.5
r = step(T(21, 25, day=30))
check(r["zones"]["piece_de_vie"]["chauffe"] is True, "chauffe commencée à 19:25 : toujours en chauffe à 21:25")
r = step(T(21, 30, day=30))
check(r["zones"]["piece_de_vie"]["etat"] == "FIN_ANTICIPEE" and r["zones"]["piece_de_vie"]["chauffe"] is False,
      "21:30 : arrêt calculé passé, FIN_ANTICIPEE")
# Rendez-vous : cible de préchauffe 19,7, arrêt 0,22 -> seuil 19,38 ; il faut 19,18 ou moins
def rdv31(prevue):
    return {"chauffe": False, "temperature": 20.0, "fenetre": "non", "arret_avant_cible": 0.22,
            "prochaine_relance": {"demarrage_calcule": (T(5, 0, 30) + real_dt.timedelta(minutes=30)).isoformat(),
                                  "duree_prechauffe_h": 1.0, "cible": 20.5, "cible_prechauffe": 19.7,
                                  "temperature_prevue_au_demarrage": prevue}}
al31 = {"chambre_2": True, "chambre_1": True}
m_, p_ = g["rendez_vous_autres_pieces"]({"chambre_2": {"chauffe": True, "temperature": 19.5}, "chambre_1": rdv31(19.6)}, al31, T(5, 0, 30))
check(p_ is None, "chambre 1 prévue 19,6 pour une cible de préchauffe 19,7 (seuil 19,38) : pas de rendez-vous")
m_, p_ = g["rendez_vous_autres_pieces"]({"chambre_2": {"chauffe": True, "temperature": 19.5}, "chambre_1": rdv31(19.1)}, al31, T(5, 0, 30))
check(p_ == "chambre_1", "chambre 1 prévue 19,1 : rendez-vous retenu")
st.values["input_number.chauffage_confort"] = confort_avant31

# 33. Préchauffe stable, pas de préchauffe pour un écart minuscule.
print("\n33. Préchauffe maintenue jusqu'au début de la période")
g["PRECHAUFFE_MAINTENUE"] = True
g["PRECHAUFFE_ECART_MIN"] = 0.2
st.values["input_number.chauffage_confort"] = "20.0"
ev_c = [ev("ECO", T(0, 0, 29), T(12, 0, 29)), ev("CONFORT", T(12, 0, 29), T(23, 59, 31))]
b1 = g["besoin_prechauffe"](19.1, None, 0.025, 19.2, 3.0, ev_c, T(9, 0, 29), 0.4, {}, None, 0.0, 1.5, 0.0)[0]
b2 = g["besoin_prechauffe"](19.1, None, 0.025, 19.5, 3.0, ev_c, T(9, 0, 29), 0.4, {}, None, 0.0, 1.5, 0.0)[0]
check(b1 == 0.0, "écart de 0,1 °C : besoin 0")
check(abs(b2 - 2.5) < 0.01, "écart de 0,4 °C : besoin 2,5 h (0,4 / 0,4 + 1,5)")
g["PRECHAUFFE_ECART_MIN"] = 0.0
b3 = g["besoin_prechauffe"](19.1, None, 0.025, 19.2, 3.0, ev_c, T(9, 0, 29), 0.4, {}, None, 0.0, 1.5, 0.0)[0]
check(abs(b3 - 1.75) < 0.01, "seuil 0 (comportement d'avant) : besoin 1,75 h")
g["PRECHAUFFE_ECART_MIN"] = 0.2
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300, "apports_internes": 0.325}}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {"Z1": {"events": ev_c}, "Z2": {"events": []}, "Z3": {"events": []}}}
temps[SEJT] = 18.0
repartir_propre()
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
    zone_m["prechauffe_evenement"] = None
r = step(T(7, 35, day=29))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"] is True and pv["prechauffe_engagee"] is True, "07:35, 18,0 °C : PRECHAUFFE engagée")
temps[SEJT] = 18.5
r = step(T(7, 40, day=29))
pv = r["zones"]["piece_de_vie"]
print("   07:40 :", pv["etat"], pv["prochaine_relance"]["demarrage_calcule"])
check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"] is True and pv["cible_optimisee"] == 19.2, "07:40, 18,5 °C : toujours PRECHAUFFE (engagée), cible 19,2")
temps[SEJT] = 19.05
r = step(T(7, 45, day=29))
pv = r["zones"]["piece_de_vie"]
check(pv["etat"] == "PRECHAUFFE_ATTEINTE" and pv["chauffe"] is False and pv["prechauffe_engagee"] is True, "07:45, 19,05 °C : PRECHAUFFE_ATTEINTE, toujours engagée")
temps[SEJT] = 18.95
r = step(T(7, 55, day=29))
check(r["zones"]["piece_de_vie"]["etat"] == "PRECHAUFFE" and r["zones"]["piece_de_vie"]["chauffe"] is True, "07:55, 18,95 °C : repart sous le seuil 19,0")
temps[SEJT] = 19.6
r = step(T(12, 0, 29))
pv = r["zones"]["piece_de_vie"]
check(pv["prechauffe_engagee"] is False and pv["cible_optimisee"] == 20.0, "12:00 : engagement terminé, cible 20,0")
g["PRECHAUFFE_MAINTENUE"] = False
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
    zone_m["prechauffe_evenement"] = None
repartir_propre()
temps[SEJT] = 18.0
r = step(T(7, 35, day=29))
temps[SEJT] = 18.5
r = step(T(7, 40, day=29))
check(r["zones"]["piece_de_vie"]["etat"] == "CIBLE_ATTEINTE" and r["zones"]["piece_de_vie"]["chauffe"] is False,
      "sans engagement (comportement d'avant) : retombe en CIBLE_ATTEINTE à 18,5 °C")
g["PRECHAUFFE_MAINTENUE"] = True
for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
    zone_m["derniere_chauffe"] = None
    zone_m["prechauffe_evenement"] = None
repartir_propre()
temps[SEJT] = 18.0
r = step(T(7, 35, day=29))
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": [ev("ECO", T(0, 0, 29), T(23, 59, 31))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
temps[SEJT] = 18.5
r = step(T(7, 40, day=29))
check(r["zones"]["piece_de_vie"]["prechauffe_engagee"] is False, "Confort supprimé du calendrier : l'engagement se défait")
st.values["input_number.chauffage_confort"] = confort_avant31

# 34. Plafond de préchauffe 30 h.
print("\n34. Plafond de préchauffe 30 h")
g["PRECHAUFFE_MAX_H"] = 30.0
ev_d = [ev("ABSENT", T(0, 0, 29), T(23, 59, 30)), ev("CONFORT", T(23, 59, 30), T(23, 59, 31))]
d1 = g["duree_prechauffe"](13.5, None, 0.025, 19.7, 40.0, ev_d, T(0, 0, 29), 0.3, {}, None, 0.0, 1.0)
d2 = g["duree_prechauffe"](13.5, None, 0.025, 19.7, 40.0, ev_d, T(0, 0, 29), 0.15, {}, None, 0.0, 1.0)
print("   durées :", d1, d2)
check(abs(d1[0] - 21.67) < 0.1 and d1[1] is False, "13,5 → 19,7 à 0,3 °C/h, retard 1 h : 21,7 h, non plafonnée")
check(d2[0] == 30.0 and d2[1] is True, "à 0,15 °C/h : plafonnée à 30 h")
g["PRECHAUFFE_MAX_H"] = 12.0
d3 = g["duree_prechauffe"](13.5, None, 0.025, 19.7, 40.0, ev_d, T(0, 0, 29), 0.3, {}, None, 0.0, 1.0)
check(d3[0] == 12.0 and d3[1] is True, "plafond 12 (comportement d'avant) : 12 h, plafonnée")
g["PRECHAUFFE_MAX_H"] = 30.0

# 35. L'heure de démarrage de la préchauffe vient du modèle air + dalle quand il est jugé plus précis.
print("\n35. Démarrage de la préchauffe donné par le modèle air + dalle")
g["PILOTAGE_DALLE"] = True
st.values["input_number.chauffage_confort"] = "20.0"
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {"k": 0.025, "k_n": 300, "apports_internes": 0.325}}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {"Z1": {"events": ev_c}, "Z2": {"events": []}, "Z3": {"events": []}}}
st.attrs[g["ESSAIS"]] = {"essais": []}


def depart35():
    for capteur in temps:
        temps[capteur] = 21.0
    temps[SEJT] = 18.0
    repartir_propre()
    for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
        zone_m["derniere_chauffe"] = None
        zone_m["prechauffe_evenement"] = None
        zone_m["pilote_prechauffe"] = None


def step35(t, pret=True, demarrage=None, evenement=None, age_min=0):
    reco = {}
    if demarrage is not None:
        reco = {"evenement": (evenement or T(12, 0, 29)).isoformat(), "demarrage": demarrage.isoformat()}
    st.attrs[g["MODELE_DALLE"]] = {"updated_at": (t - real_dt.timedelta(minutes=age_min)).isoformat(), "pieces": {"piece_de_vie": {
        "pret_a_prendre_la_main": pret, "recommandation": reco,
        "ecarts_moyens": {"arrivee_mediane_dalle": 25.0, "arrivee_mediane_ancien": 37.0}}}}
    return step(t)["zones"]["piece_de_vie"]


H07_30 = ["07:29", "07:30", "07:31"]
depart35()
pv = step35(T(3, 0, 29), True, T(8, 30, 29))
rl = pv["prochaine_relance"]
print("   03:00 :", rl["demarrage_calcule"], "(actuel", rl.get("demarrage_actuel"), ") pilote", pv["pilote_prechauffe"])
check(rl["demarrage_calcule"][11:16] == "08:30" and rl["demarrage_actuel"][11:16] in H07_30 and pv["pilote_prechauffe"] == "dalle",
      "recommandation 1 h plus tard : heure du modèle air + dalle (08:30), l'ancienne gardée (07:30)")
check(abs(rl["duree_prechauffe_h"] - 3.5) < 0.01, "durée de préchauffe publiée : 3,5 h")
check(step35(T(7, 35, 29), True, T(8, 30, 29))["chauffe"] is False, "07:35 : pas encore de préchauffe (le modèle actuel aurait démarré)")
pv = step35(T(8, 35, 29), True, T(8, 30, 29))
check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"] is True, "08:35 : PRECHAUFFE")
depart35()
rl = step35(T(3, 0, 29), True, T(10, 30, 29))["prochaine_relance"]
check(rl["demarrage_calcule"][11:16] == "09:30" and rl["demarrage_borne"] is True, "recommandation 3 h plus tard : bornée à + 2 h (09:30)")
depart35()
rl = step35(T(3, 0, 29), True, T(4, 30, 29))["prochaine_relance"]
check(rl["demarrage_calcule"][11:16] == "05:30" and rl["demarrage_borne"] is True, "recommandation 3 h plus tôt : bornée à − 2 h (05:30)")
depart35()
pv = step35(T(3, 0, 29), True, T(8, 30, 29), age_min=15)
check(pv["prochaine_relance"]["demarrage_calcule"][11:16] in H07_30 and pv["pilote_prechauffe"] == "actuel",
      "publication du modèle air + dalle vieille de 15 min : modèle actuel")
depart35()
pv = step35(T(3, 0, 29), False, T(8, 30, 29))
check(pv["prochaine_relance"]["demarrage_calcule"][11:16] in H07_30 and pv["pilote_prechauffe"] == "actuel",
      "modèle air + dalle pas jugé plus précis : modèle actuel")
depart35()
pv = step35(T(3, 0, 29), True, T(8, 30, 29), evenement=T(12, 0, 30))
check(pv["prochaine_relance"]["demarrage_calcule"][11:16] in H07_30, "recommandation pour une autre période : ignorée")
g["PILOTAGE_DALLE"] = False
depart35()
pv = step35(T(3, 0, 29), True, T(8, 30, 29))
check(pv["prochaine_relance"]["demarrage_calcule"][11:16] in H07_30 and pv["pilote_prechauffe"] == "actuel", "interrupteur à False : modèle actuel")
g["PILOTAGE_DALLE"] = True
depart35()
step35(T(3, 0, 29), False, T(8, 30, 29))
step35(T(3, 5, 29), True, T(8, 30, 29))
step35(T(3, 10, 29), True, T(8, 30, 29))
journal35 = [x["evenement"] for x in st.attrs[g["MEMOIRE"]].get("journal", []) if x.get("evenement") in ("PILOTE_DALLE", "PILOTE_ACTUEL")]
check(journal35 == ["PILOTE_DALLE"], "passage « actuel → dalle » : journalisé une seule fois (%s)" % journal35)
step35(T(3, 15, 29), False, T(8, 30, 29))
journal35 = [x["evenement"] for x in st.attrs[g["MEMOIRE"]].get("journal", []) if x.get("evenement") in ("PILOTE_DALLE", "PILOTE_ACTUEL")]
check(journal35 == ["PILOTE_DALLE", "PILOTE_ACTUEL"], "retour « dalle → actuel » journalisé aussi")
g["PILOTAGE_DALLE"] = False
st.values["input_number.chauffage_confort"] = confort_avant31

# 36. PILES ET VARIATIONS BRUSQUES : mesures mises de côté pour la régulation, la fenêtre reste sur la mesure brute.
print("\n36. Piles et variations brusques mises de côté")
g["SAUT_BRUSQUE_C"] = SAUT_REEL
g["PILOTAGE_DALLE"] = False
J20 = 20


def evt36(mode):
    return {"calendar_ok": True, "zones": {"Z1": {"events": [ev(mode, T(0, 0, J20), T(23, 59, J20))]},
                                          "Z2": {"events": []}, "Z3": {"events": []}}}


def depart36(mode="ECO", confort="20.0"):
    st.attrs["pyscript.chauffage_calendar_state"] = evt36(mode)
    st.values["input_number.chauffage_confort"] = confort
    st.attrs[g["MODELE_DALLE"]] = {}
    st.attrs[g["ESSAIS"]] = {"essais": []}
    st.attrs[g["MEMOIRE"]] = {}
    for capteur in temps:
        temps[capteur] = 17.0
    for bouton in list(st.values):
        if bouton.startswith("input_button."):
            del st.values[bouton]
    st.values[g["SONDE_EXTERIEURE"]] = "5.0"


def pas36(h, m, valeur):
    temps[SEJT] = valeur
    return step(T(h, m, J20))["zones"]["piece_de_vie"]


def evenements36(nom):
    return [x for x in journal_regulateur() if x.get("evenement") == nom]


# a) Saut ignoré : aller-retour en 20 min.
depart36()
pas36(10, 0, 17.0)
z = pas36(10, 5, 17.1)
check(z["mesure_ecartee"] is None and z["source_temperature"] == "sonde", "montée normale de 0,1 °C : mesure retenue")
z = pas36(10, 10, 17.8)
check(z["mesure_ecartee"] == "variation_brusque" and z["temperature"] == 17.1 and z["source_temperature"] == "derniere_valeur_validee",
      "saut de +0,7 °C en 5 min : mesure en attente, régulation sur la dernière valeur validée (17,1)")
check(z["mesure_brute"] == 17.8 and len(evenements36("VARIATION_BRUSQUE")) == 1, "mesure brute publiée, événement VARIATION_BRUSQUE journalisé")
z = pas36(10, 20, 17.8)
check(z["mesure_ecartee"] == "variation_brusque" and z["temperature"] == 17.1, "toujours en attente à 10 min")
z = pas36(10, 30, 17.1)
check(z["mesure_ecartee"] is None and z["temperature"] == 17.1 and z["source_temperature"] == "sonde"
      and len(evenements36("VARIATION_BRUSQUE_IGNOREE")) == 1, "retour à 17,1 en 20 min : écart ignoré et journalisé")
fiables = [x[1] for x in st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["fiables"]]
check(17.8 not in fiables, "la valeur ignorée n'est jamais devenue une mesure fiable")

# b) Saut confirmé : maintenu 30 min.
depart36()
pas36(10, 0, 17.0)
pas36(10, 5, 17.1)
pas36(10, 10, 17.8)
z = pas36(10, 35, 17.8)
check(z["mesure_ecartee"] == "variation_brusque" and z["temperature"] == 17.1, "17,8 maintenu 25 min : encore en attente")
z = pas36(10, 40, 17.8)
check(z["mesure_ecartee"] is None and z["temperature"] == 17.8 and z["source_temperature"] == "sonde"
      and len(evenements36("VARIATION_BRUSQUE_CONFIRMEE")) == 1, "17,8 maintenu 30 min : validé, redevient la référence")
z = pas36(10, 45, 17.9)
check(z["mesure_ecartee"] is None and z["temperature"] == 17.9, "la suite repart de la nouvelle référence")

# c) Montée normale de chauffe : relevés de 0,2 °C tous les 15 min, puis un relevé après 60 min de silence.
depart36()
valeur = 17.0
rien = True
for quart in range(0, 8):
    valeur = round(17.0 + 0.2 * quart, 2)
    z = pas36(10 + (quart * 15) // 60, (quart * 15) % 60, valeur)
    rien = rien and z["mesure_ecartee"] is None and z["temperature"] == valeur
check(rien, "montée de chauffe (0,2 °C par relevé de 15 min) : jamais touchée")
z = pas36(13, 0, 18.7)
check(z["mesure_ecartee"] is None and z["temperature"] == 18.7, "écart de 0,5 °C ou plus après plus de 30 min : mesure retenue")

# d) Fenêtre : la détection voit la mesure brute et coupe la chauffe pendant un saut brusque.
depart36("CONFORT", "22.0")
pas36(10, 0, 20.0)
z = pas36(10, 5, 20.0)
check(z["chauffe"] is True and z["etat"] == "CHAUFFE", "20 °C pour 22 °C : chauffe")
z = pas36(10, 10, 19.0)
check(z["mesure_ecartee"] == "variation_brusque" and z["temperature"] == 20.0, "chute de 1 °C en 5 min : mesure en attente, régulation sur 20 °C")
z = pas36(10, 15, 19.0)
check(z["fenetre"] == "ouverte" and z["etat"] == "FENETRE_OUVERTE" and z["chauffe"] is False,
      "la fenêtre est détectée sur la mesure brute et la chauffe coupée (%s)" % z["etat"])
check(z["mesure_ecartee"] == "variation_brusque" and z["temperature"] == 20.0, "pendant ce temps la régulation garde la valeur validée")

# e) Aucun défaut « chauffe sans effet » à cause d'une mesure mise de côté.
for raison, attendu in [("piles", 0), ("variation_brusque", 0), (None, 1)]:
    memoire36 = {"suivi_chauffe": {"piece_de_vie": {"depart": 17.0, "horodatage": T(6, 0, J20).isoformat()}}}
    zones36 = {"piece_de_vie": {"temperature": 17.0, "mesure_ecartee": raison, "retard_plancher_h": 0.0}}
    journal36 = []
    g["surveiller_progres"](zones36, {"piece_de_vie": {"ouverte": True, "depuis": T(6, 0, J20).isoformat()}}, memoire36, True,
                            T(10, 0, J20), journal36)
    check(int(memoire36.get("defauts_chauffe", 0)) == attendu,
          "4 h de chauffe sans gain, mesure %s : %s défaut" % (raison or "normale", attendu))

# f) Piles d'un thermomètre : T = 10:30, mise de côté de 10:20 à 11:00.
depart36()
for h, m, v in [(10, 0, 17.0), (10, 5, 17.1), (10, 10, 17.2), (10, 15, 17.3), (10, 20, 17.4), (10, 25, 17.5)]:
    pas36(h, m, v)
check(len(st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]["fiables"]) == 6, "6 mesures fiables avant l'appui")
st.values["input_button.piles_thermometre_piece_de_vie"] = T(10, 30, J20).isoformat()
z = pas36(10, 30, 12.0)
check(z["mesure_ecartee"] == "piles" and z["temperature"] == 17.3 and z["source_temperature"] == "derniere_mesure_avant_piles",
      "appui à 10:30 : température figée sur la dernière mesure fiable avant 10:20 (17,3) (%s %s)" % (z["temperature"], z["source_temperature"]))
mz = st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]
check([x[1] for x in mz["fiables"]] == [17.0, 17.1, 17.2, 17.3], "mesures de 10:20 à 10:30 retirées de la mémoire (rétroactif)")
check(all(x[0] < T(10, 20, J20).isoformat() for x in mz["historique"]), "et de l'historique de la détection de fenêtre")
ev_piles = evenements36("PILES")
check(len(ev_piles) == 1 and "Thermomètre séjour" in ev_piles[0]["detail"] and "17.3" in ev_piles[0]["detail"], "événement PILES journalisé avec l'appareil")
check(z["mesure_ecartee_depuis"] == T(10, 20, J20).isoformat(), "début de la période publié (T - 10 min)")
for m in (35, 40, 45, 50, 55):
    z = pas36(10, m, 14.0)
check(z["temperature"] == 17.3 and z["mesure_ecartee"] == "piles" and z["fenetre"] == "non", "chute de 3 °C pendant la période : ni régulation ni fenêtre")
check(len(evenements36("PILES")) == 1, "journalisé une seule fois")
z = pas36(11, 0, 14.0)
check(z["mesure_ecartee"] == "piles", "11:00 (T + 30 min) : encore mise de côté")
z = pas36(11, 5, 17.6)
check(z["mesure_ecartee"] is None and z["temperature"] == 17.6 and z["source_temperature"] == "sonde"
      and len(evenements36("PILES_TERMINEES")) == 1, "après T + 30 min : mesure reprise")

# g) Annulation par le bouton « annuler » de piles.py.
depart36()
for h, m, v in [(10, 0, 17.0), (10, 5, 17.1), (10, 10, 17.2), (10, 15, 17.3)]:
    pas36(h, m, v)
st.values["input_button.piles_thermometre_piece_de_vie"] = T(10, 20, J20).isoformat()
z = pas36(10, 20, 17.2)
check(z["mesure_ecartee"] == "piles", "appui : mise de côté")
st.values["input_button.piles_annuler"] = T(10, 25, J20).isoformat()
z = pas36(10, 25, 17.4)
check(z["mesure_ecartee"] is None and z["temperature"] == 17.4 and len(evenements36("PILES_ANNULEES")) == 1,
      "bouton « annuler » : mise de côté annulée, mesure reprise")
# Annuler ne vise que le dernier changement : D1 (séjour) à 10:30, D2 (chambre 1) à 10:35, annuler à 10:40.
st.values["input_button.piles_thermometre_piece_de_vie"] = T(10, 30, J20).isoformat()
st.values["input_button.piles_thermometre_" + "chambre_1"] = T(10, 35, J20).isoformat()
st.values["input_button.piles_annuler"] = T(10, 40, J20).isoformat()
temps[SEJT] = 17.4
r = step(T(10, 45, J20))
check(r["zones"]["chambre_1"]["mesure_ecartee"] is None and r["zones"]["piece_de_vie"]["mesure_ecartee"] == "piles",
      "annuler ne défait que le dernier changement (chambre 1), pas le séjour")

# h) Tête : l'appui sur le bouton d'une tête met de côté la pièce de vie (salon et séjour).
depart36()
for h, m, v in [(10, 0, 17.0), (10, 5, 17.1), (10, 10, 17.2)]:
    pas36(h, m, v)
st.values["input_button.piles_tete_piece_de_vie_1"] = T(10, 15, J20).isoformat()
z = pas36(10, 15, 15.0)
check(z["mesure_ecartee"] == "piles" and z["temperature"] == 17.0 and "Tête salon" in evenements36("PILES")[0]["detail"],
      "bouton de la tête du salon : pièce de vie mise de côté")

# i) Sonde extérieure : mise de côté (repli Météo-France), sans l'alerte « sonde muette ».
depart36()
r = step(T(10, 0, J20))
check(r["source_temperature_exterieure"] == "sonde_exterieure" and r["sonde_exterieure_ecartee"] is False, "sonde extérieure normale")
st.values[g["PILES_BOUTON_EXTERIEUR"]] = T(10, 10, J20).isoformat()
r = step(T(10, 10, J20))
check(r["source_temperature_exterieure"] == "meteo_france" and r["sonde_exterieure_ecartee"] is True, "piles de la sonde extérieure : Météo-France")
check(not evenements36("SONDE_EXTERIEURE_MUETTE"), "pas d'alerte « sonde extérieure muette »")
r = step(T(10, 45, J20))
check(r["source_temperature_exterieure"] == "sonde_exterieure" and r["sonde_exterieure_ecartee"] is False, "après T + 30 min : sonde reprise")
check(r["filtre_mesures"]["version"] == 1, "champ filtre_mesures.version publié")

# j) Salle de bain : la douche garde son mécanisme (pas de double traitement).
depart36()
st.values["sensor.test_salle_de_bain_humidite"] = "50"
temps["sensor.test_salle_de_bain_temperature"] = 16.0
step(T(10, 0, J20))
st.values["sensor.test_salle_de_bain_humidite"] = "70"
temps["sensor.test_salle_de_bain_temperature"] = 17.0
sdb = step(T(10, 5, J20))["zones"]["salle_de_bain"]
check(sdb["douche"] is True and sdb["mesure_ecartee"] is None and sdb["source_temperature"] == "derniere_mesure_avant_douche",
      "douche : mécanisme habituel, pas de variation brusque en plus")
st.values["sensor.test_salle_de_bain_humidite"] = "50"

# k) Rien d'autre qu'une mise de côté : les valeurs normales restent publiées sans mise de côté.
depart36()
r = step(T(10, 0, J20))
check(all(r["zones"][n]["mesure_ecartee"] is None for n in r["zones"]), "aucune zone mise de côté en régime normal")
for bouton in list(st.values):
    if bouton.startswith("input_button."):
        del st.values[bouton]
st.values["input_number.chauffage_confort"] = "20.0"
g["SAUT_BRUSQUE_C"] = 99.0

# 37. Sécurité « chauffe sans effet » : gain depuis le creux, compteur effacé, migration unique.
J12 = 12
def vanne37():
    return {"piece_de_vie": {"ouverte": True, "depuis": T(7, 55, J12).isoformat()}}
def evt37(journal, nom):
    return [e for e in journal if e.get("evenement") == nom]
# a) 19,30 à l'ouverture, creux 19,09, 19,36 à 11:00 (3 h 10 de chauffe) : gain 0,27 depuis le creux, pas de défaut.
memoire37 = {}
journal37 = []
for h, m, v in [(7, 55, 19.30), (8, 50, 19.09), (9, 50, 19.20), (11, 0, 19.36)]:
    zones37 = {"piece_de_vie": {"temperature": v, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
    bloque37, _ = g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(h, m, J12), journal37)
check(bloque37 is False and int(memoire37.get("defauts_chauffe", 0)) == 0, "19,30 -> 19,09 -> 19,36 : gain 0,27 depuis le creux, pas de défaut")
check(abs(memoire37["suivi_chauffe"]["piece_de_vie"]["minimum"] - 19.09) < 1e-9, "le minimum suivi est 19,09")
# b) Vraie panne : température plate ou qui baisse, défaut compté.
memoire37 = {}
journal37 = []
for h, m, v in [(7, 55, 19.30), (9, 0, 19.25), (11, 0, 19.20), (11, 5, 19.22)]:
    zones37 = {"piece_de_vie": {"temperature": v, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
    bloque37, _ = g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(h, m, J12), journal37)
check(bloque37 is True and memoire37.get("defauts_chauffe") == 1, "température plate (gain 0,02) : défaut compté")
# c) Effacement du compteur après une chauffe efficace (+0,3 °C depuis le creux).
memoire37 = {"defauts_chauffe": 2}
journal37 = []
zones37 = {"piece_de_vie": {"temperature": 19.0, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(7, 55, J12), journal37)
zones37 = {"piece_de_vie": {"temperature": 19.35, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(9, 0, J12), journal37)
check(memoire37["defauts_chauffe"] == 0 and len(evt37(journal37, "DEFAUTS_EFFACES")) == 1, "gain 0,35 : compteur de défauts remis à 0, DEFAUTS_EFFACES journalisé")
# d) Pas d'effacement sous 0,3 °C ni avec le verrou.
memoire37 = {"defauts_chauffe": 2}
journal37 = []
zones37 = {"piece_de_vie": {"temperature": 19.0, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(7, 55, J12), journal37)
zones37 = {"piece_de_vie": {"temperature": 19.25, "mesure_ecartee": None, "retard_plancher_h": 0.8}}
g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(9, 0, J12), journal37)
check(memoire37["defauts_chauffe"] == 2, "gain 0,25 : compteur conservé")
memoire37 = {"defauts_chauffe": 3, "verrou_chauffe": True, "securite_version": g["SECURITE_VERSION"]}
bloque37, _ = g["surveiller_progres"](zones37, vanne37(), memoire37, True, T(9, 0, J12), journal37)
check(bloque37 is True and memoire37["defauts_chauffe"] == 3, "verrou : rien n'est effacé par la chauffe")
# e) Migration unique.
memoire37 = {"defauts_chauffe": 3, "verrou_chauffe": True, "pause_chauffe_depuis": T(11, 0, 11).isoformat(), "general_prec": True}
journal37 = []
g["reinitialiser_defauts"](memoire37, True, journal37, T(0, 5, 13))
check(memoire37["verrou_chauffe"] is False and memoire37["defauts_chauffe"] == 0 and memoire37["pause_chauffe_depuis"] is None
      and memoire37["securite_version"] == 2 and len(evt37(journal37, "SECURITE_REARMEE")) == 1, "migration : verrou, défauts et pause effacés, version 2")
memoire37["defauts_chauffe"] = 1
journal37 = []
g["reinitialiser_defauts"](memoire37, True, journal37, T(0, 10, 13))
check(memoire37["defauts_chauffe"] == 1 and not journal37, "migration jouée une seule fois")
r = step(T(0, 15, 13))
check(r["securite_version"] == 2, "champ securite_version publié")

# 38. PRÉCHAUFFE (consigne d'attente), démarrage et tenue, baisse pendant le retard.
print("\n38. Préchauffe : consigne d'attente, démarrage, tenue, baisse pendant le retard")
conf_avant38, eco_avant38 = st.values.get("input_number.chauffage_confort"), st.values.get("input_number.chauffage_eco")
st.values["input_number.chauffage_confort"] = "20.5"
st.values["input_number.chauffage_eco"] = "17.0"
g["TOLERANCE_ARRIVEE"] = 0.8
g["PRECHAUFFE_ECART_MIN"] = 0.2
g["PRECHAUFFE_MAX_H"] = 30.0
n38 = T(1, 55, 11)
ev38 = [ev("ECO", T(0, 0, 10), T(7, 55, 11)), ev("CONFORT", T(7, 55, 11), T(9, 0, 11))]
# a) Pièce de vie 19,9 °C à 01:50, k 0,0163, extérieur 10 °C, visée 19,7, vitesse 0,23, retard 0,8 h.
g["PRECHAUFFE_BAISSE_RETARD"] = False
d38, p38, t38 = g["duree_prechauffe"](19.9, 10.0, 0.0163, 19.7, 6.0, ev38, n38, 0.23, {}, None, 0.0, 0.8)
print("   H seul : durée %.2f h, T au démarrage %.2f" % (d38, t38))
check(d38 > 0 and t38 < 19.7, "H : préchauffe calculée > 0 (avant correction : 0), T au démarrage %.2f < 19,7" % t38)
# Même appel avec l'ancienne lecture de la consigne (Confort à l'instant de l'événement) : 0, c'est le défaut corrigé.
lecture_avant = g["PRECHAUFFE_LECTURE_AVANT_MIN"]
g["PRECHAUFFE_LECTURE_AVANT_MIN"] = 0.0
d38_ancien = g["duree_prechauffe"](19.9, 10.0, 0.0163, 19.7, 6.0, ev38, n38, 0.23, {}, None, 0.0, 0.8)[0]
check(d38_ancien == 0.0, "témoin : lue à l'instant de l'événement (ancien), durée 0 (%.2f)" % d38_ancien)
g["PRECHAUFFE_LECTURE_AVANT_MIN"] = lecture_avant
# b) J : la baisse pendant le retard allonge la préchauffe.
g["PRECHAUFFE_BAISSE_RETARD"] = True
d38j, p38j, t38j = g["duree_prechauffe"](19.9, 10.0, 0.0163, 19.7, 6.0, ev38, n38, 0.23, {}, None, 0.0, 0.8)
print("   H + J : durée %.2f h (H seul %.2f h)" % (d38j, d38))
check(d38j > d38 and d38j - d38 < 1.0, "J : durée plus longue que sans la baisse pendant le retard (%.2f > %.2f)" % (d38j, d38))
besoin38, _t = g["besoin_prechauffe"](19.9, 10.0, 0.0163, 19.7, 6.0, ev38, n38, 0.23, {}, None, 0.0, 0.8, d38j)
check(abs(besoin38 - d38j) <= 0.06 or besoin38 <= d38j + 0.06, "J : la dichotomie converge (besoin %.2f h pour %.2f h)" % (besoin38, d38j))
for ext38, apports38, vit38 in [(0.0, 0.0, 0.15), (10.0, 0.3, 0.3), (None, 0.0, 0.23), (-5.0, 0.0, 0.1)]:
    dj = g["duree_prechauffe"](19.0, ext38, 0.0163, 19.7, 6.0, ev38, n38, vit38, {}, None, apports38, 0.8)
    check(0.0 <= dj[0] <= g["PRECHAUFFE_MAX_H"], "J : convergence (ext %s, apports %s, vitesse %s) : %.2f h" % (ext38, apports38, vit38, dj[0]))

# c) Démarrage et tenue en préchauffe (chaîne complète, 07:00 → 07:55).
g["PRECHAUFFE_MAINTENUE"] = True
g["DEMARRAGE_TARDIF_MARGE_H"] = 0.5
st.attrs["pyscript.chauffage_solaire_prevision"] = {"pas_minutes": 30, "zones": {}}
st.attrs[g["ESSAIS"]] = {"essais": []}
st.attrs["pyscript.chauffage_modele"] = {"zones": {"piece_de_vie": {
    "k": 0.0163, "k_n": 300, "apports_internes": 0.0, "retard_dalle_froide_min": 60.0, "retard_dalle_froide_min_n": 500,
    "retard_dalle_tiede_min": 60.0, "retard_dalle_tiede_min_n": 500, "chauffe_vitesse_moyenne": 0.23, "chauffe_n": 500,
    "derive_apres_arret": 0.39, "derive_apres_arret_n": 500}}}
st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
    "Z1": {"events": ev38}, "Z2": {"events": []}, "Z3": {"events": []}}}
def depart38():
    for capteur in temps:
        temps[capteur] = 21.0
    repartir_propre()
    st.attrs[g["MEMOIRE"]]["petites_pieces"] = {}
    for zone_m in st.attrs[g["MEMOIRE"]].get("zones", {}).values():
        zone_m["derniere_chauffe"] = None
        zone_m["prechauffe_evenement"] = None
        zone_m["prechauffe_chauffe_depuis"] = None
def pas38(h, m, valeur):
    temps[SEJT] = valeur
    return step(T(h, m, 11))["zones"]["piece_de_vie"]
for nouveau in (False, True):
    g["PRECHAUFFE_TENUE_RETARD"] = nouveau
    depart38()
    pv = pas38(7, 0, 19.45)
    print("   I=%s 07:00 19,45 :" % nouveau, pv["etat"], pv["chauffe"], pv["prochaine_relance"]["demarrage_calcule"][11:16], pv["arret_avant_cible"])
    if nouveau:
        check(pv["etat"] == "PRECHAUFFE" and pv["chauffe"] is True and pv["cible_optimisee"] == 19.7,
              "I : 19,45 pour une visée de 19,7 en PRECHAUFFE : démarrage (seuil 19,6)")
        check(pv["prechauffe_tenue_min"] is not None and pv["prechauffe_tenue_min"] > 55, "I : tenue minimale publiée (%s min)" % pv["prechauffe_tenue_min"])
        pv = pas38(7, 5, 19.5)
        check(pv["chauffe"] is True and pv["prechauffe_tenue_min"] is not None and pv["prechauffe_tenue_min"] < 56,
              "I : passage suivant à 19,5 (au-dessus de l'ancien seuil de relance) : pas d'arrêt avant le retard")
        pv = pas38(7, 30, 19.55)
        check(pv["chauffe"] is True, "I : 07:30, 19,55 < visée : toujours en chauffe (tenue)")
        pv = pas38(7, 40, 19.72)
        check(pv["chauffe"] is False and pv["prechauffe_tenue_min"] is None and pv["etat"] == "PRECHAUFFE_ATTEINTE",
              "I : T >= visée : arrêt malgré la tenue (%s)" % pv["etat"])
        pv = pas38(7, 45, 19.5)
        check(pv["chauffe"] is False, "I : visée atteinte puis 19,5 : pas de reprise (ancien seuil)")
        # Après le retard (1 h), la tenue ne retient plus.
        depart38()
        pas38(6, 30, 19.45)
        pas38(6, 35, 19.5)
        pv = pas38(7, 40, 19.5)
        check(pv["chauffe"] is False, "I : après le retard (1 h), 19,5 : arrêt par le seuil habituel")
        # Pas de tenue hors préchauffe : Éco, 16,7 -> chauffe, puis 17,0 -> arrêt, aucune clé de tenue.
        depart38()
        st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
            "Z1": {"events": [ev("ECO", T(0, 0, 10), T(23, 0, 12))]}, "Z2": {"events": []}, "Z3": {"events": []}}}
        pv = pas38(3, 0, 16.7)
        pv2 = pas38(3, 5, 16.95)
        mz = st.attrs[g["MEMOIRE"]]["zones"]["piece_de_vie"]
        check(pv["prechauffe_tenue_min"] is None and pv2["prechauffe_tenue_min"] is None and mz.get("prechauffe_chauffe_depuis") is None,
              "I : hors préchauffe, aucune tenue (comportement inchangé)")
        st.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {
            "Z1": {"events": ev38}, "Z2": {"events": []}, "Z3": {"events": []}}}
    else:
        check(pv["etat"] != "CHAUFFE" and pv["chauffe"] is False, "témoin : ancienne règle, 19,45 : pas de chauffe (seuil 19,4)")
g["PRECHAUFFE_TENUE_RETARD"] = True
st.values["input_number.chauffage_confort"], st.values["input_number.chauffage_eco"] = conf_avant38, eco_avant38
g["PRECHAUFFE_TENUE_RETARD"] = False
g["PRECHAUFFE_BAISSE_RETARD"] = False

# 39. Lecture des nouvelles grandeurs apprises (retard jusqu'à la remontée, vitesse du cycle).
print("\n39. Retard jusqu'à la remontée et vitesse du cycle lus par le régulateur")
z39 = {"retard_dalle_froide_min": 20.0, "retard_dalle_froide_min_n": 500, "retard_dalle_tiede_min": 17.0, "retard_dalle_tiede_min_n": 500,
       "retard_reponse_min": 20.0, "retard_reponse_min_n": 500, "chauffe_vitesse_moyenne": 0.23, "chauffe_n": 500}
mod39 = {"zones": {"pdv": dict(z39)}}
r_ancien = g["retard_reponse"](mod39, "pdv", True)
check(abs(r_ancien[0] - 0.33) < 0.05 and r_ancien[2] == "départ à froid", "sans nouvelle grandeur : ancien retard (%.2f h, %s)" % (r_ancien[0], r_ancien[2]))
mod39["zones"]["pdv"].update({"retard_remontee_froide_min": 90.0, "retard_remontee_froide_min_n": 2})
check(g["retard_reponse"](mod39, "pdv", True)[2] == "départ à froid", "2 observations seulement : ancien retard")
mod39["zones"]["pdv"].update({"retard_remontee_froide_min_n": 500})
r_froid = g["retard_reponse"](mod39, "pdv", True)
check(abs(r_froid[0] - 1.5) < 0.05 and "remontée" in r_froid[2] and "froid" in r_froid[2], "froide >= 3 observations : retard 1,5 h (%.2f h, %s)" % (r_froid[0], r_froid[2]))
r_tiede = g["retard_reponse"](mod39, "pdv", False)
check("remontée" not in r_tiede[2], "départ tiède, seule la clé froide existe : ancien retard tiède (%s)" % r_tiede[2])
mod39["zones"]["pdv"].update({"retard_remontee_min": 100.0, "retard_remontee_min_n": 500})
r_glob = g["retard_reponse"](mod39, "pdv", False)
check(abs(r_glob[0] - 1.67) < 0.05 and "tous départs" in r_glob[2], "départ tiède : retard global jusqu'à la remontée (%.2f h, %s)" % (r_glob[0], r_glob[2]))
v_ancien = g["vitesse_montee"](mod39, "pdv", 10.0)[0]
mod39["zones"]["pdv"].update({"vitesse_cycle": 0.15, "vitesse_cycle_n": 2})
check(g["vitesse_montee"](mod39, "pdv", 10.0)[0] == v_ancien, "vitesse du cycle à 2 observations : ancien calcul (%.2f)" % v_ancien)
mod39["zones"]["pdv"].update({"vitesse_cycle_n": 500})
v_cycle = g["vitesse_montee"](mod39, "pdv", 10.0)[0]
check(0.15 <= v_cycle < 0.17, "vitesse du cycle à 500 observations : 0,15 °C/h (%.3f), contre %.2f avant" % (v_cycle, v_ancien))


# 40. Branchement de la fiche : fiche invalide, sans sonde extérieure, sans décalage, deux zones de calendrier,
#     pièce ouverte sur une autre que la cuisine, notifications, empreinte.
print("\n40. Fiche de la maison")
import chauffage_fiche as _cf


def banc_fiche(modif=None, brute=None):
    """Nouvel espace de noms (état neuf) avec la fiche plancher modifiée ; renvoie (espace, état)."""
    brute = copy.deepcopy(FICHE_BRUTE if brute is None else brute)
    if modif is not None:
        modif(brute)
    etat = State()
    espace = charger_banc(brute, etat)
    espace["service"] = ServiceDeco()
    return espace, etat


def preparer_etat(etat, espace, temperature=17.0, zones_calendrier=("Z1", "Z2", "Z3")):
    etat.values.update({
        "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
        "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
        "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
        "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
        "input_boolean.chauffage_general": "on", "sensor.test_exterieur_temperature": "5.0"})
    zones_cal = {}
    for z in zones_calendrier:
        zones_cal[z] = {"events": [ev("CONFORT", T(0, 0, 10), T(23, 0, 10))] if z == "Z1" else [ev("ECO", T(0, 0, 10), T(23, 0, 10))]}
    etat.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": zones_cal}
    if espace["METEO"]:
        etat.attrs[espace["METEO"]] = {"temperature": 5.0}
    for nom in espace["ZONES"]:
        etat.values[espace["ZONES"][nom]["sonde"]] = str(temperature)
        for tete in espace["ZONES"][nom]["tetes"]:
            etat.values[tete] = "heat"
            etat.attrs[tete] = {"temperature": 20.0, "hvac_action": "idle"}
    for tete in espace["DECALAGES"]:
        etat.values[espace["DECALAGES"][tete]] = "0"


def passe(espace, etat, instant):
    Clock.t = instant
    del calls[:]
    espace["executer_regulateur"]()
    return etat.attrs.get("pyscript.chauffage_regulateur", {})


# a) fiche invalide : aucun appel de service sauf l'arrêt du relais
def invalide(brute):
    brute["emetteur"] = "vapeur"
esp, et = banc_fiche(invalide)
preparer_etat(et, esp)
et.values["switch.test_chaudiere"] = "on"
et.values["input_boolean.chauffage_pilotage_reel"] = "on"
r = passe(esp, et, T(8, 0))
check(len(esp["ERREURS_FICHE"]) > 0 and et.values["pyscript.chauffage_regulateur"] == "fiche_invalide",
      "fiche invalide : régulateur à l'état « fiche_invalide »")
check(calls == [("switch", "turn_off", {"entity_id": "switch.test_chaudiere"})],
      "fiche invalide, relais allumé : seul appel = arrêt du relais (%s)" % calls)
check(r.get("erreurs_fiche") and r.get("relais_coupe") is True and "zones" not in r, "erreurs publiées, aucune décision")
et.values["switch.test_chaudiere"] = "off"
r = passe(esp, et, T(8, 5))
check(calls == [], "fiche invalide, relais éteint : aucun appel de service")
r = passe(esp, et, T(8, 10))
esp["regulateur_pile_tete"](var_name="input_button.piles_tete_cuisine_1", value=T(8, 10).isoformat())
check(calls == [], "fiche invalide : le déclencheur des boutons de piles ne commande rien")
check(esp["ORDRE_DECISION"] == [] and esp["ZONES"] == {}, "fiche invalide : aucune zone")
# fiche absente
esp, et = banc_fiche(brute={})
esp2 = charger_banc(None, State())
check(len(esp2["ERREURS_FICHE"]) > 0, "fiche absente : erreur")

# b) sans sonde extérieure : Météo-France, pas de notification « sonde muette »
def sans_sonde(brute):
    brute["exterieur"] = {"sonde": None}
esp, et = banc_fiche(sans_sonde)
preparer_etat(et, esp)
et.values["sensor.test_exterieur_temperature"] = "30.0"      # ignorée : hors fiche
r = passe(esp, et, T(8, 0))
check(esp["SONDE_EXTERIEURE"] is None and r["source_temperature_exterieure"] == "meteo_france" and r["temperature_exterieure"] == 5.0,
      "sans sonde extérieure : Météo-France")
check(not any("sonde_ext" in str(c[2].get("notification_id")) for c in calls), "sans sonde extérieure : aucune alerte « sonde muette »")
r = passe(esp, et, T(8, 5))
check(r["source_temperature_exterieure"] == "meteo_france" and not any("sonde_ext" in str(c[2].get("notification_id")) for c in calls),
      "sans sonde extérieure : stable au passage suivant")

# c) décalage null : aucune commande de décalage ; avec décalage : commandé
def sans_decalage(brute):
    brute["tetes"]["decalage"] = None
esp, et = banc_fiche(sans_decalage)
preparer_etat(et, esp, temperature=15.0)
et.values["input_boolean.chauffage_pilotage_reel"] = "on"
et.values["switch.test_chaudiere"] = "off"
r = passe(esp, et, T(8, 0))
check(esp["DECALAGE_TETE"] is None and not any(c[0] == "number" for c in calls)
      and any(c[0] == "climate" and c[1] == "set_temperature" for c in calls),
      "decalage null : têtes commandées, aucun number.set_value")
esp, et = banc_fiche()
preparer_etat(et, esp, temperature=15.0)
et.values["input_boolean.chauffage_pilotage_reel"] = "on"
et.values["switch.test_chaudiere"] = "off"
r = passe(esp, et, T(8, 0))
check(any(c[0] == "number" and c[1] == "set_value" and c[2]["value"] == -6.0 for c in calls), "decalage -6 : commandé")

# d) deux zones de calendrier seulement
def deux_zones(brute):
    brute["calendrier"]["zones"] = ["Z1", "Z2"]
    brute["pieces"]["salle_de_bain"]["calendrier"] = "Z2"
esp, et = banc_fiche(deux_zones)
preparer_etat(et, esp, zones_calendrier=("Z1", "Z2"))
r = passe(esp, et, T(8, 0))
check(esp["ZONES_CALENDRIER"] == ["Z1", "Z2"] and esp["ZONES"]["salle_de_bain"]["calendrier"] == "Z2"
      and r["zones"]["salle_de_bain"]["cible_demandee"] == 17.0, "deux zones de calendrier : la salle de bain suit Z2")
et.attrs["pyscript.chauffage_essais"] = {"essais": [
    {"zone": "Z3", "mode": "CONFORT", "debut": T(7, 0).isoformat(), "fin": T(12, 0).isoformat(), "id": "x"},
    {"zone": "Z2", "mode": "CONFORT", "debut": T(7, 0).isoformat(), "fin": T(12, 0).isoformat(), "id": "y"}]}
et.values["input_boolean.chauffage_essais"] = "on"
check(list(esp["essais_actifs"](T(8, 0)).keys()) == ["Z2"], "essai sur une zone absente de la fiche ignoré")

# e) pièce ouverte sur une autre que la cuisine ; la cuisine n'a plus de tolérance
def ouverte_chambres(brute):
    brute["pieces"]["cuisine"]["ouverte_sur"] = None
    brute["pieces"]["chambre_1"]["ouverte_sur"] = "chambre_2"
    brute["pieces"]["chambre_1"]["tolerance_ouverte"] = 2.0
esp, et = banc_fiche(ouverte_chambres)
preparer_etat(et, esp, temperature=19.0)
r = passe(esp, et, T(8, 0))
check(esp["PIECES_OUVERTES"] == {"chambre_1": ["chambre_2", 2.0]}, "pièces ouvertes lues dans la fiche")
check(esp["ORDRE_DECISION"].index("chambre_2") < esp["ORDRE_DECISION"].index("chambre_1"), "la référence est décidée avant la pièce ouverte")
check(list(r["zones"].keys()) == list(esp["ZONES"].keys()), "zones publiées dans l'ordre de la fiche")
c1 = r["zones"]["chambre_1"]
check(c1["tolerance_piece_ouverte"] == 2.0 and c1["chauffe"] is False and c1["etat"] == "TOLERANCE_PIECE_OUVERTE",
      "chambre 1 ouverte sur chambre 2 satisfaite : tolérance 2,0 °C (%s)" % c1["etat"])
check(r["zones"]["cuisine"]["tolerance_piece_ouverte"] == 0.0 and r["zones"]["cuisine"]["chauffe"] is True,
      "la cuisine n'est plus ouverte sur rien : aucune tolérance")

# f) notifications : liste vide, deux services
def sans_notification(brute):
    brute["notifications"] = {"services": []}
esp, et = banc_fiche(sans_notification)
preparer_etat(et, esp)
et.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": False, "zones": {}}
r = passe(esp, et, T(8, 0))
check(any(c[0] == "persistent_notification" and c[1] == "create" for c in calls) and not any(c[0] == "notify" for c in calls),
      "liste de services vide : notification persistante seulement, aucun notify")
def deux_telephones(brute):
    brute["notifications"] = {"services": ["notify.mobile_app_a", "notify.mobile_app_b"]}
esp, et = banc_fiche(deux_telephones)
preparer_etat(et, esp)
et.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": False, "zones": {}}
r = passe(esp, et, T(8, 0))
_cal = [c[1] for c in calls if c[0] == "notify" and c[2]["title"] == "Chauffage - calendrier"]
check(_cal == ["mobile_app_a", "mobile_app_b"], "deux services : un envoi chacun, sans domaine")
r = passe(esp, et, T(8, 5))
check(not any(c[0] == "notify" and c[2]["title"] == "Chauffage - calendrier" for c in calls), "même alerte : pas de second envoi")

# g) empreinte publiée, constantes de l'émetteur, fiche radiateurs
esp, et = banc_fiche()
preparer_etat(et, esp)
r = passe(esp, et, T(8, 0))
fiche_ok, _err = _cf.charger(copy.deepcopy(FICHE_BRUTE))
check(r["empreinte_fiche"] == _cf.empreinte(fiche_ok) and esp["RETARD_REPONSE_DEFAUT_H"] == 1.5 and esp["PRECHAUFFE_MAX_H"] == 30.0,
      "empreinte de la fiche publiée ; constantes plancher")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as _f:
    brute_rad = yaml.safe_load(_f)
esp, et = banc_fiche(brute=brute_rad)
check(esp["ERREURS_FICHE"] == [] and esp["RETARD_REPONSE_DEFAUT_H"] == 0.25 and esp["PRECHAUFFE_MAX_H"] == 8.0
      and esp["SONDE_EXTERIEURE"] is None and esp["SERVICES_NOTIFICATION"] == [], "fiche radiateurs : constantes E, sans sonde ni téléphone")
preparer_etat(et, esp, temperature=17.0, zones_calendrier=("Z1",))
r = passe(esp, et, T(8, 0))
check(list(r["zones"].keys()) == ["sejour", "chambre", "bureau"] and r["source_temperature_exterieure"] == "meteo_france",
      "fiche radiateurs : trois zones régulées, Météo-France")

import json
print("taille attributs régulateur :", len(json.dumps(st.attrs["pyscript.chauffage_regulateur"])), "octets")
print("\nJournal (extrait) :")
for l in [l for l in logs if "[REGULATEUR]" in l and "SIMULATION" not in l][:12]:
    print("  ", l)
print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
