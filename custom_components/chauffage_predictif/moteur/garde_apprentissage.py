# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, pyscript, time_trigger, state_trigger
import chauffage_fiche
from datetime import datetime, timedelta


# Temporisation d'une heure après la fin d'une perturbation manuelle.

PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
GUARD = "pyscript.chauffage_learning_guard"
COOLDOWN_MINUTES = 60

# Fiche de la maison : ce module n'en lit rien, mais publie son empreinte (preuve de la version chargée) et ne tourne pas
# si la fiche est invalide.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)

state.persist(GUARD, default_value="ready", default_attributes={"manual_active": False, "cooldown_until": None})


def safe_state(entity_id):
    try:
        return state.get(entity_id)
    except Exception:
        return None


def safe_attributes(entity_id):
    try:
        value = state.getattr(entity_id)
        if isinstance(value, dict):
            return value
        return {}
    except Exception:
        return {}


def parse_time(value):
    if value is None:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def update_guard():
    if ERREURS_FICHE:
        return
    now_time = datetime.now().astimezone()
    manual_active = safe_state(PERTURBATION) == "on"
    previous = safe_attributes(GUARD)
    previous_manual = bool(previous.get("manual_active", False))
    previous_cooldown = parse_time(previous.get("cooldown_until"))

    if manual_active:
        state.set(GUARD, "perturbed", new_attributes={"manual_active": True, "cooldown_until": None, "updated_at": now_time.isoformat(), "empreinte_fiche": EMPREINTE_FICHE, "reason": "perturbation_manuelle"})
        return

    if previous_manual:
        cooldown_until = now_time + timedelta(minutes=COOLDOWN_MINUTES)
        state.set(GUARD, "cooldown", new_attributes={"manual_active": False, "cooldown_until": cooldown_until.isoformat(), "updated_at": now_time.isoformat(), "empreinte_fiche": EMPREINTE_FICHE, "reason": "stabilisation_apres_perturbation"})
        return

    if previous_cooldown is not None and now_time < previous_cooldown:
        state.set(GUARD, "cooldown", new_attributes={"manual_active": False, "cooldown_until": previous_cooldown.isoformat(), "updated_at": now_time.isoformat(), "empreinte_fiche": EMPREINTE_FICHE, "reason": "stabilisation_apres_perturbation"})
        return

    state.set(GUARD, "ready", new_attributes={"manual_active": False, "cooldown_until": None, "updated_at": now_time.isoformat(), "empreinte_fiche": EMPREINTE_FICHE, "reason": "apprentissage_autorise"})


@time_trigger("startup")
def learning_guard_startup():
    update_guard()


@state_trigger(PERTURBATION)
def learning_guard_changed():
    update_guard()


@time_trigger("period(now, 5min)")
def learning_guard_periodic():
    update_guard()
