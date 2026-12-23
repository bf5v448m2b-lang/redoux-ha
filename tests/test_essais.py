"""Banc d'essai du module essais.py (essais de chauffe pendant l'absence)."""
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

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom_components", "chauffage_predictif", "moteur", "essais.py")
TZ = real_dt.timezone(real_dt.timedelta(hours=2))


class Clock:
    t = real_dt.datetime(2054, 10, 16, 20, 0, tzinfo=TZ)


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


class Log:
    def info(self, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


st = State()
code = open(SRC, encoding="utf-8").read().replace("from datetime import datetime, timedelta", "")


class Pyscript:
    """Remplace `pyscript.config` (dictionnaire de la configuration YAML de HA)."""
    def __init__(self, config):
        self.config = config


def charger_banc(fiche_brute, etat=None):
    """Exécute essais.py avec la fiche donnée (comme pyscript : `pyscript.config["chauffage"]`)."""
    espace = {"state": etat if etat is not None else st, "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "service": deco, "datetime": FakeDatetime, "timedelta": real_dt.timedelta,
              "pyscript": Pyscript({"chauffage": fiche_brute})}
    espace = moteur_importable.charger_module("essais", espace)
    return espace


g = charger_banc(copy.deepcopy(FICHE_BRUTE))

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def T(h, m=0, jour=16):
    return real_dt.datetime(2054, 10, jour, h, m, tzinfo=TZ)


def ev(mode, debut, fin):
    return {"mode": mode, "start": debut.isoformat(), "end": fin.isoformat(), "summary": mode}


def calendrier(z1=None, z2=None, z3=None, ok_=True):
    st.attrs["pyscript.chauffage_calendar_state"] = {
        "calendar_ok": ok_, "derniere_lecture_ok": Clock.t.isoformat(), "horizon_hours": 48,
        "zones": {"Z1": {"events": z1 or []}, "Z2": {"events": z2 or []}, "Z3": {"events": z3 or []}}}


def programmer(zone, mode, debut, fin, motif="banc"):
    g["chauffage_essai_programmer"](zone=zone, mode=mode, debut=debut.isoformat(), fin=fin.isoformat(), motif=motif)
    return st.attrs[g["ESSAIS"]]["dernier_resultat"]


essais = lambda: st.attrs[g["ESSAIS"]]["essais"]

# Absence du vendredi 18:00 au vendredi suivant 18:00 ; Z1 a un Confort recouvert par l'Absent le lundi matin.
absence = ev("ABSENT", T(18, 0), T(18, 0, jour=30))
calendrier(z1=[absence, ev("CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))], z2=[absence],
           z3=[ev("CONFORT", T(19, 0, jour=17), T(23, 0, jour=17))])
st.values[g["BUDGET"]] = "60"
st.attrs[g["REGULATEUR"]] = {"temps_relais_essais_min": 0.0}

print("REFUS")
st.values[g["INTERRUPTEUR"]] = "off"
r = programmer("Z1", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))
check(not r["accepte"] and "OFF" in r["raison"], "interrupteur OFF : refus")
st.values[g["INTERRUPTEUR"]] = "on"
check(not programmer("Z4", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))["accepte"], "zone inconnue : refus")
check(not programmer("Z1", "BOOST", T(7, 55, jour=17), T(9, 0, jour=17))["accepte"], "mode inventé : refus")
check(not programmer("Z1", "CONFORT", T(19, 0), T(20, 0))["accepte"], "début déjà passé : refus")
check(not programmer("Z1", "CONFORT", T(7, 0, jour=17), T(14, 0, jour=17))["accepte"], "7 h : refus (6 h au plus)")
r = programmer("Z1", "CONFORT", T(18, 0, jour=18), T(21, 0, jour=18))
check(not r["accepte"] and "horizon" in r["raison"], "au-delà des 48 h de calendrier lu : refus")
r = programmer("Z3", "CONFORT", T(18, 0, jour=17), T(20, 0, jour=17))
check(not r["accepte"] and "Confort" in r["raison"], "Z3 : Confort programmé à 19:00 pendant l'essai : refus")
st.values[g["BUDGET"]] = None
r = programmer("Z1", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))
check(not r["accepte"] and "budget" in r["raison"], "budget illisible : refus (aucune supposition)")
st.values[g["BUDGET"]] = "60"
st.attrs[g["REGULATEUR"]] = {"temps_relais_essais_min": 3600.0}
r = programmer("Z1", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))
check(not r["accepte"] and "épuisé" in r["raison"], "budget de 60 h consommé : refus")
st.attrs[g["REGULATEUR"]] = {"temps_relais_essais_min": 600.0}
calendrier(z1=[absence], ok_=False)
r = programmer("Z1", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))
check(not r["accepte"] and "illisible" in r["raison"], "calendrier illisible : refus")
check(essais() == [], "aucun essai enregistré après les refus")

print("ACCEPTATION")
calendrier(z1=[absence, ev("CONFORT", T(7, 55, jour=17), T(9, 0, jour=17))], z2=[absence],
           z3=[ev("CONFORT", T(19, 0, jour=17), T(23, 0, jour=17))])
r = programmer("Z1", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17), "matin type")
check(r["accepte"], "Z1 samedi 07:55 : Confort recouvert par l'Absent → accepté")
check(st.values[g["ESSAIS"]] == "programmes" and len(essais()) == 1, "essai publié")
check(st.attrs[g["ESSAIS"]]["budget_restant_h"] == 50.0, "budget restant publié (60 h - 10 h)")
r = programmer("Z3", "CONFORT", T(6, 0, jour=17), T(8, 0, jour=17))
check(r["accepte"], "Z3 sans événement le matin : accepté")
r = programmer("Z1", "ECO", T(8, 30, jour=17), T(10, 0, jour=17))
check(not r["accepte"] and "chevauche" in r["raison"], "chevauchement avec l'essai de 07:55 : refus")
r = programmer("Z1", "CONFORT", T(18, 0, jour=17), T(23, 30, jour=17), "soir type")
check(r["accepte"], "2e essai de Z1 le même jour : accepté")
r = programmer("Z1", "ECO", T(14, 0, jour=17), T(15, 0, jour=17))
check(not r["accepte"] and "déjà 2" in r["raison"], "3e essai de Z1 le même jour : refus")
check([e["debut"][11:16] for e in essais()] == ["06:00", "07:55", "18:00"], "essais triés par heure de début")

print("ANNULATION ET RANGEMENT")
g["chauffage_essai_annuler"](zone="Z3")
check([e["zone"] for e in essais()] == ["Z1", "Z1"], "annulation de Z3 seule")
check(st.attrs[g["ESSAIS"]]["historique"][-1]["statut"] == "annule", "essai annulé gardé dans l'historique")
Clock.t = T(9, 30, jour=17)
g["essais_entretien"]()
check([e["debut"][11:16] for e in essais()] == ["18:00"], "essai du matin terminé : rangé dans l'historique")
check(st.attrs[g["ESSAIS"]]["historique"][-1]["statut"] == "termine", "statut « termine »")
st.values[g["INTERRUPTEUR"]] = "off"
g["essais_reglages"]()
check(st.values[g["ESSAIS"]] == "suspendus", "interrupteur OFF : essais signalés suspendus")
st.values[g["INTERRUPTEUR"]] = "on"
g["chauffage_essai_annuler"]()
check(essais() == [] and st.values[g["ESSAIS"]] == "aucun", "annulation générale")

print("FICHE")
check(st.attrs[g["ESSAIS"]]["empreinte_fiche"] == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "empreinte de la fiche publiée")
check(g["ZONES_CALENDRIER"] == ["Z1", "Z2", "Z3"], "zones de la fiche plancher")
brute = copy.deepcopy(FICHE_BRUTE)
brute["calendrier"]["zones"] = ["Z1", "Z2"]
brute["pieces"]["salle_de_bain"]["calendrier"] = "Z2"
etat2 = State()
g2 = charger_banc(brute, etat2)
check(g2["ZONES_CALENDRIER"] == ["Z1", "Z2"], "deux zones de calendrier dans la fiche")
etat2.values[g2["INTERRUPTEUR"]] = "on"
etat2.values[g2["BUDGET"]] = "60"
etat2.attrs[g2["REGULATEUR"]] = {"temps_relais_essais_min": 0.0}
etat2.attrs["pyscript.chauffage_calendar_state"] = dict(st.attrs["pyscript.chauffage_calendar_state"])
r2 = g2["verifier_demande"]("Z3", "CONFORT", T(7, 55, jour=17), T(9, 0, jour=17), {"essais": [], "historique": []}, Clock.t)
check(r2 is not None and "zone inconnue" in r2 and "Z1, Z2" in r2, "Z3 absente de la fiche : refus (%s)" % r2)
brute = copy.deepcopy(FICHE_BRUTE)
brute["emetteur"] = "vapeur"
etat3 = State()
g3 = charger_banc(brute, etat3)
etat3.values[g3["INTERRUPTEUR"]] = "on"
g3["chauffage_essai_programmer"](zone="Z1", mode="CONFORT", debut=T(7, 55, jour=17).isoformat(), fin=T(9, 0, jour=17).isoformat())
g3["essais_entretien"]()
g3["chauffage_essai_annuler"]()
check(len(g3["ERREURS_FICHE"]) > 0 and etat3.attrs[g3["ESSAIS"]] == {"essais": [], "historique": []} and etat3.values[g3["ESSAIS"]] == "aucun",
      "fiche invalide : aucun essai accepté ni publié")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
