"""Banc d'essai de la garde d'apprentissage : perturbation manuelle, temporisation d'une heure, fiche."""
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "garde_apprentissage.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)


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


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    """Variable globale « pyscript » des modules : seule la configuration est utilisée."""

    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute):
    """Exécute garde_apprentissage.py avec la fiche donnée ; renvoie (état simulé, espace de noms du module)."""
    etat = State()
    espace = {"state": etat, "time_trigger": deco, "state_trigger": deco,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("garde_apprentissage", espace)
    return etat, espace


ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


st, g = charger_module(FICHE_BRUTE)
GARDE = g["GUARD"]
PERTURBATION = g["PERTURBATION"]

st.values[PERTURBATION] = "off"
g["learning_guard_startup"]()
check(st.values[GARDE] == "ready" and st.attrs[GARDE]["reason"] == "apprentissage_autorise", "aucune perturbation : apprentissage autorisé")
check(st.attrs[GARDE]["empreinte_fiche"] == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "l'état publie l'empreinte de la fiche")

st.values[PERTURBATION] = "on"
g["learning_guard_changed"]()
check(st.values[GARDE] == "perturbed" and st.attrs[GARDE]["manual_active"] is True, "perturbation manuelle : apprentissage suspendu")
check(st.attrs[GARDE]["empreinte_fiche"] == g["EMPREINTE_FICHE"], "empreinte publiée aussi en perturbation")

st.values[PERTURBATION] = "off"
g["learning_guard_changed"]()
check(st.values[GARDE] == "cooldown" and st.attrs[GARDE]["cooldown_until"] is not None, "fin de perturbation : temporisation d'une heure")
g["learning_guard_periodic"]()
check(st.values[GARDE] == "cooldown", "temporisation encore en cours au passage suivant")

st.attrs[GARDE]["cooldown_until"] = "2000-01-01T00:00:00+00:00"
st.attrs[GARDE]["manual_active"] = False
g["learning_guard_periodic"]()
check(st.values[GARDE] == "ready", "temporisation écoulée : apprentissage de nouveau autorisé")

# Fiche invalide : la garde ne publie rien
st_i, g_i = charger_module(None)
g_i["learning_guard_startup"]()
g_i["learning_guard_changed"]()
g_i["learning_guard_periodic"]()
check(bool(g_i["ERREURS_FICHE"]) and st_i.values[g_i["GUARD"]] == "ready" and "reason" not in st_i.attrs[g_i["GUARD"]],
      "fiche invalide : aucune mise à jour de la garde")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
