"""Banc d'essai du lecteur de calendrier : parsing, priorités, événements ignorés."""
import datetime as real_dt
import os
import copy
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as _f:
    FICHE_BRUTE = yaml.safe_load(_f)

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom_components", "chauffage_predictif", "moteur", "calendrier.py")
TZ = real_dt.timezone(real_dt.timedelta(hours=2))


class Clock:
    t = real_dt.datetime(2054, 9, 26, 18, 0, tzinfo=TZ)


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


evenements = []
appels = []
journaux = []


class Service:
    def call(self, domaine, action, **kw):
        if domaine == "calendar":
            return {"calendar.test_chauffage": {"events": evenements}}
        appels.append((domaine, action, kw))

    def __call__(self, f):
        return f


class Log:
    def info(self, fmt, *a):
        journaux.append(("info", fmt % a if a else fmt))

    def warning(self, fmt, *a):
        journaux.append(("warning", fmt % a if a else fmt))

    def error(self, fmt, *a):
        journaux.append(("error", fmt % a if a else fmt))


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


st = State()


class Pyscript:
    """Remplace `pyscript.config` (dictionnaire de la configuration YAML de HA)."""
    def __init__(self, config):
        self.config = config


def charger_banc(fiche_brute, etat=None):
    """Exécute calendrier.py avec la fiche donnée (comme pyscript : `pyscript.config["chauffage"]`)."""
    espace = {"state": etat if etat is not None else st, "service": Service(), "log": Log(), "time_trigger": deco,
              "state_trigger": deco, "datetime": FakeDatetime, "timedelta": real_dt.timedelta,
              "pyscript": Pyscript({"chauffage": fiche_brute})}
    espace = moteur_importable.charger_module("calendrier", espace)
    return espace


g = charger_banc(copy.deepcopy(FICHE_BRUTE))

st.values.update({"input_number.chauffage_confort": "20", "input_number.chauffage_eco": "17",
                  "input_number.chauffage_absent": "14"})


def ev(titre, debut, fin):
    return {"summary": titre, "start": debut.isoformat(), "end": fin.isoformat()}


def T(jour, heure):
    return real_dt.datetime(2054, 9, jour, heure, tzinfo=TZ)


ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


evenements[:] = [
    ev("Z1 - Confort", T(26, 17), T(26, 23)),
    ev("z1 – ECO", T(26, 23), T(27, 7)),          # casse et tiret long
    ev("Z1 - ABSENT", T(26, 17), T(26, 23)),      # absence posée sur le Confort
    ev("Brunch - Anniv Maman", T(27, 11), T(27, 14)),
    ev("Z3 - Eco", T(26, 0), T(27, 0)),
]
g["update_calendar_state"]()
etat = st.attrs["pyscript.chauffage_calendar_state"]
z1 = etat["zones"]["Z1"]
print("Z1 :", z1["current"], z1["current_temperature"], "| prochain", z1["next"], z1["next_start"])
check(etat["calendar_ok"] is True, "lecture du calendrier")
check(z1["current"] == "ABSENT" and z1["current_temperature"] == 14.0, "ABSENT l'emporte sur CONFORT en cas de chevauchement")
check(z1["next"] == "ECO", "tiret long et minuscules acceptés pour l'événement suivant")
check(etat["zones"]["Z3"]["current"] == "ECO", "Z3 en ECO")
check(etat["zones"]["Z2"]["current"] == "OFF" and etat["zones"]["Z2"]["event_count"] == 0, "Z2 sans programmation")
check(etat["evenements_ignores"] == ["Brunch - Anniv Maman"], "événement personnel ignoré et mémorisé")
ignores = [t for n, t in journaux if "ignoré" in t]
check(len(ignores) == 1 and "Brunch" in ignores[0], "signalé une seule fois au premier passage")
check(any(a[1] == "create" and "Z2" in a[2].get("message", "") for a in appels), "notification pour la zone sans programmation")

# Deuxième passage : plus d'avertissement pour le même événement
del journaux[:]
Clock.t = T(26, 18) + real_dt.timedelta(minutes=5)
g["update_calendar_state"]()
check(not [t for n, t in journaux if "ignoré" in t], "pas de répétition au passage suivant")
check(st.attrs["pyscript.chauffage_calendar_state"]["evenements_ignores"] == ["Brunch - Anniv Maman"], "liste des ignorés conservée")

# Nouveau titre non reconnu : signalé une fois
del journaux[:]
evenements.append(ev("Vacances", T(28, 8), T(28, 20)))
g["update_calendar_state"]()
nouveaux = [t for n, t in journaux if "ignoré" in t]
check(len(nouveaux) == 1 and "Vacances" in nouveaux[0], "nouveau titre inconnu signalé une fois")

# Échec de lecture : le planning précédent est conservé
del journaux[:]


class ServiceKo(Service):
    def call(self, domaine, action, **kw):
        if domaine == "calendar":
            raise RuntimeError("iCloud injoignable")
        appels.append((domaine, action, kw))


g["service"] = ServiceKo()
g["update_calendar_state"]()
etat = st.attrs["pyscript.chauffage_calendar_state"]
check(etat["calendar_ok"] is False, "échec signalé")
check(etat["zones"]["Z1"]["current"] == "ABSENT", "planning précédent conservé malgré l'échec")
check(etat.get("evenements_ignores") == ["Brunch - Anniv Maman", "Vacances"], "liste des ignorés conservée malgré l'échec")

# Règle de chevauchement et titres « Hors gel »
print("\nCHEVAUCHEMENTS ET HORS GEL")
g["service"] = Service()
st.values["input_number.chauffage_hors_gel"] = "10"
Clock.t = T(26, 18)
evenements[:] = [
    ev("Z1 - Confort", T(26, 17), T(26, 23)), ev("Z1 - Eco", T(26, 0), T(27, 0)),          # quotidien
    ev("Z2 - Éco", T(26, 0), T(27, 0)), ev("Z2 - Hors-gel", T(26, 12), T(27, 12)),          # accent, tiret
    ev("Z3 - Confort", T(26, 17), T(26, 23)), ev("Z3 - Absent", T(26, 0), T(28, 0)),
    ev("Z3 - hors gel", T(26, 16), T(26, 20)),                                               # absent + hors gel
]
g["update_calendar_state"]()
zones = st.attrs["pyscript.chauffage_calendar_state"]["zones"]
for z in ["Z1", "Z2", "Z3"]:
    print("   %s : %s (%s °C)" % (z, zones[z]["current"], zones[z]["current_temperature"]))
check(zones["Z1"]["current"] == "CONFORT", "au quotidien, CONFORT l'emporte toujours sur ECO")
check(zones["Z2"]["current"] == "HORS_GEL" and zones["Z2"]["current_temperature"] == 10.0, "« Hors-gel » reconnu et prioritaire sur « Éco » (accent accepté)")
check(zones["Z3"]["current"] == "HORS_GEL", "ABSENT (14 °C) et HORS GEL (10 °C) ensemble : la plus basse est retenue")
st.values["input_number.chauffage_absent"] = "10"
g["update_calendar_state"]()
check(st.attrs["pyscript.chauffage_calendar_state"]["zones"]["Z3"]["current"] == "HORS_GEL", "égalité ABSENT / HORS GEL : HORS GEL retenu")
st.values["input_number.chauffage_absent"] = "14"
check(st.attrs["pyscript.chauffage_calendar_state"]["evenements_ignores"] == [], "aucun des nouveaux titres n'est ignoré")

# Fiche : zones lues, fiche invalide, empreinte
print("\nFICHE")
check(st.attrs["pyscript.chauffage_calendar_state"]["empreinte_fiche"] == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0,
      "empreinte de la fiche publiée")
brute = copy.deepcopy(FICHE_BRUTE)
brute["calendrier"]["zones"] = ["Z1", "Z2"]
brute["pieces"]["salle_de_bain"]["calendrier"] = "Z2"
etat2 = State()
g2 = charger_banc(brute, etat2)
g2["service"] = Service()
evenements[:] = [ev("Z1 - Confort", T(26, 17), T(26, 23)), ev("Z3 - Confort", T(26, 17), T(26, 23))]
del appels[:]
g2["update_calendar_state"]()
zones2 = etat2.attrs["pyscript.chauffage_calendar_state"]["zones"]
check(list(zones2.keys()) == ["Z1", "Z2"] and etat2.attrs["pyscript.chauffage_calendar_state"]["evenements_ignores"] == ["Z3 - Confort"],
      "deux zones dans la fiche : Z3 n'existe pas, son événement est ignoré")
check(not any("Z3" in a[2].get("message", "") for a in appels), "aucune notification pour une zone absente de la fiche")
etat3 = State()
brute = copy.deepcopy(FICHE_BRUTE)
brute["emetteur"] = "vapeur"
g3 = charger_banc(brute, etat3)
g3["service"] = Service()
del appels[:]
g3["update_calendar_state"]()
g3["calendar_changed"]()
check(len(g3["ERREURS_FICHE"]) > 0 and etat3.values.get("pyscript.chauffage_calendar_state") == "idle"
      and etat3.attrs["pyscript.chauffage_calendar_state"] == {} and appels == [],
      "fiche invalide : aucune lecture ni publication (état « idle » conservé), aucun appel")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
