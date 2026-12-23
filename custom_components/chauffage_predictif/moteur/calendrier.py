# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
##############################################################
# DECISION ENGINE V5
#
# Lecture du calendrier de chauffage
# Gestion des contraintes de chauffage
#
# IMPORTANT :
# - AUCUNE COMMANDE DE CHAUFFAGE
# - AUCUNE COMMANDE DE THERMOSTAT
# - AUCUNE COMMANDE DE CHAUDIERE
#
# Le calendrier définit uniquement les objectifs.
# Le futur moteur prédictif décidera ensuite comment les atteindre.
##############################################################

from datetime import datetime, timedelta

import chauffage_fiche


##############################################################
# CONFIGURATION
##############################################################

# La fiche de la maison (maison.yaml) donne l'entité du calendrier et les zones lues.
# Fiche invalide : ERREURS_FICHE n'est pas vide, aucune lecture n'est faite (voir `if ERREURS_FICHE: return`).
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)

CALENDAR = FICHE["calendrier"]["entite"]

# Déclencheur sur le calendrier : si la fiche est invalide, l'entité est inconnue et on écoute la fiche
# (le déclencheur ne doit jamais être vide ; la fonction s'arrête aussitôt).
CALENDAR_DECLENCHEUR = CALENDAR if CALENDAR else "pyscript.chauffage_fiche"

ENGINE = "pyscript.chauffage_calendar_state"

VALID_ZONES = chauffage_fiche.zones_calendrier(FICHE)

VALID_MODES = [
    "CONFORT",
    "ECO",
    "ABSENT",
    "HORS_GEL",
]

# Chevauchement d'événements :
# - au quotidien, Confort l'emporte sur Éco ;
# - un événement Absent ou Hors gel l'emporte sur Confort et Éco (une absence se pose
#   par-dessus la semaine type) ; s'ils sont actifs ensemble, la consigne la plus
#   basse des deux est retenue.
PRIORITY = {
    "CONFORT": 3,
    "ECO": 2,
    "OFF": 0,
}

MODES_BAS = [
    "ABSENT",
    "HORS_GEL",
]

# Titres acceptés après la zone (majuscules, accents retirés, « - », « _ » et
# espaces ignorés) : « Z1 - Hors gel », « Z1 - Hors-gel », « Z2 - Éco »...
MODE_TITRES = {
    "CONFORT": "CONFORT",
    "ECO": "ECO",
    "ABSENT": "ABSENT",
    "HORSGEL": "HORS_GEL",
}

CALENDAR_HORIZON_HOURS = 48


##############################################################
# ETAT PERSISTANT
##############################################################

state.persist(
    ENGINE,
    default_value="idle",
    default_attributes={}
)


##############################################################
# OUTILS GENERIQUES
##############################################################

def safe_state(entity_id):

    try:
        return state.get(entity_id)

    except Exception:
        return None


def safe_attr(entity_id):

    try:

        value = state.getattr(entity_id)

        if isinstance(value, dict):
            return value

        return {}

    except Exception:
        return {}


##############################################################
# GESTION DU TEMPS
##############################################################

def local_now():

    return datetime.now().astimezone()


def local_timezone():

    return local_now().tzinfo


def parse_time(value):

    if value is None:
        return None

    try:

        txt = str(value).strip()

        if not txt:
            return None

        dt = datetime.fromisoformat(txt)

        # Si Home Assistant fournit une date sans fuseau,
        # on utilise le fuseau local.
        if dt.tzinfo is None:

            dt = dt.replace(
                tzinfo=local_timezone()
            )

        # Si la date possède déjà un fuseau,
        # on la convertit dans le fuseau local.
        else:

            dt = dt.astimezone(
                local_timezone()
            )

        return dt

    except Exception as err:

        log.warning(
            "CALENDRIER | Impossible de convertir la date %s : %s",
            value,
            err
        )

        return None


##############################################################
# TEMPERATURE ASSOCIEE AU MODE
##############################################################

def mode_temperature(mode):

    entity = None

    if mode == "CONFORT":

        entity = "input_number.chauffage_confort"

    elif mode == "ECO":

        entity = "input_number.chauffage_eco"

    elif mode == "ABSENT":

        entity = "input_number.chauffage_absent"

    elif mode == "HORS_GEL":

        entity = "input_number.chauffage_hors_gel"

    else:

        return None

    try:

        value = safe_state(entity)

        if value in (
            None,
            "unknown",
            "unavailable",
        ):

            return None

        return float(value)

    except Exception:

        return None


##############################################################
# PARSING DES EVENEMENTS
##############################################################

def parse_message(message):

    if message is None:
        return None

    try:

        txt = str(message).upper().strip()

        # Normalisation des tirets
        txt = txt.replace("–", "-")
        txt = txt.replace("—", "-")
        txt = txt.replace("−", "-")

        # Séparation sur le premier tiret seulement : « Z1 - Hors-gel » en contient deux.
        parts = txt.split("-", 1)

        if len(parts) != 2:
            return None

        zone = parts[0].strip()

        cle = parts[1]

        for accent, lettre in [("É", "E"), ("È", "E"), ("Ê", "E")]:
            cle = cle.replace(accent, lettre)

        for separateur in ["-", "_", " "]:
            cle = cle.replace(separateur, "")

        mode = MODE_TITRES.get(cle)

        if zone not in VALID_ZONES:
            return None

        if mode not in VALID_MODES:
            return None

        return zone, mode

    except Exception:

        return None


def mode_retenu(events):

    # Événement retenu parmi ceux qui se chevauchent (voir PRIORITY et MODES_BAS).
    retenu = None

    for event in events:

        if event["mode"] not in MODES_BAS:
            continue

        if retenu is None:
            retenu = event
            continue

        valeur = mode_temperature(event["mode"])
        valeur_retenue = mode_temperature(retenu["mode"])

        if valeur is not None and (valeur_retenue is None or valeur < valeur_retenue):
            retenu = event

        elif valeur == valeur_retenue and event["mode"] == "HORS_GEL":
            retenu = event

    if retenu is not None:
        return retenu

    for event in events:

        if retenu is None or PRIORITY.get(event["mode"], 0) > PRIORITY.get(retenu["mode"], 0):
            retenu = event

    return retenu


##############################################################
# ETAT VIDE D'UNE ZONE
##############################################################

def empty_zone():

    return {

        "current": "OFF",

        "current_temperature": None,

        "current_start": None,

        "current_end": None,

        "current_remaining_min": None,

        "next": "OFF",

        "next_start": None,

        "next_end": None,

        "next_temperature": None,

        "next_in_min": None,

        "events": [],

        "event_count": 0,

        "calendar_ok": True,
    }


##############################################################
# LECTURE DU CALENDRIER
##############################################################

def get_calendar_events():

    now = local_now()

    end_time = (
        now
        + timedelta(
            hours=CALENDAR_HORIZON_HOURS
        )
    )

    log.info(
        "CALENDRIER | Lecture de %s sur %s -> %s",
        CALENDAR,
        now.isoformat(),
        end_time.isoformat()
    )

    try:

        response = service.call(

            "calendar",
            "get_events",

            entity_id=CALENDAR,

            start_date_time=now.isoformat(
                timespec="seconds"
            ),

            end_date_time=end_time.isoformat(
                timespec="seconds"
            ),

            blocking=True,

            return_response=True,
        )

    except Exception as err:

        log.error(
            "CALENDRIER | Erreur get_events : %s",
            err
        )

        return None

    if not isinstance(
        response,
        dict
    ):

        log.error(
            "CALENDRIER | Réponse invalide : %s",
            response
        )

        return None

    calendar_data = response.get(
        CALENDAR,
        {}
    )

    if not isinstance(
        calendar_data,
        dict
    ):

        log.error(
            "CALENDRIER | Données invalides : %s",
            calendar_data
        )

        return None

    events = calendar_data.get(
        "events",
        []
    )

    if not isinstance(
        events,
        list
    ):

        log.error(
            "CALENDRIER | events n'est pas une liste"
        )

        return None

    log.info(
        "CALENDRIER | %d événements trouvés",
        len(events)
    )

    return events


##############################################################
# CONSTRUCTION DU PLANNING
##############################################################

def build_schedule(events, deja_ignores=None):

    now = local_now()

    if not isinstance(deja_ignores, list):
        deja_ignores = []

    ignores = []

    zones = {}

    for zone in VALID_ZONES:

        zones[zone] = empty_zone()

    parsed_events = []

    ##########################################################
    # PARSING DES EVENEMENTS
    ##########################################################

    for raw_event in events:

        if not isinstance(
            raw_event,
            dict
        ):

            continue

        summary = raw_event.get(
            "summary"
        )

        if summary is None:

            summary = raw_event.get(
                "message"
            )

        parsed = parse_message(
            summary
        )

        if parsed is None:

            # Le calendrier peut contenir des événements personnels : on les
            # ignore, mais on ne le signale qu'une fois par titre.
            texte = str(summary)

            if texte not in ignores:
                ignores.append(texte)

            if texte not in deja_ignores:

                log.info(
                    "CALENDRIER | Evénement ignoré (hors chauffage) : %s",
                    texte
                )

            continue

        zone, mode = parsed

        start = parse_time(
            raw_event.get("start")
        )

        end = parse_time(
            raw_event.get("end")
        )

        if start is None or end is None:

            log.warning(
                "CALENDRIER | Dates invalides : %s",
                summary
            )

            continue

        if end <= start:

            log.warning(
                "CALENDRIER | Durée invalide : %s",
                summary
            )

            continue

        parsed_events.append({

            "zone": zone,

            "mode": mode,

            "start": start,

            "end": end,

            "summary": str(summary),

        })

    ##########################################################
    # TRI
    ##########################################################

    parsed_events.sort(
        key=lambda event: event["start"]
    )

    ##########################################################
    # AFFECTATION AUX ZONES
    ##########################################################

    for event in parsed_events:

        zone = event["zone"]

        zones[zone]["events"].append({

            "mode": event["mode"],

            "start": event["start"].isoformat(),

            "end": event["end"].isoformat(),

            "temperature": mode_temperature(
                event["mode"]
            ),

            "summary": event["summary"],

        })

        zones[zone]["event_count"] += 1

    ##########################################################
    # DETERMINATION ETAT ACTUEL / PROCHAIN
    ##########################################################

    for zone in VALID_ZONES:

        zone_events = []

        for event in parsed_events:

            if event["zone"] == zone:

                zone_events.append(event)

        ######################################################
        # EVENEMENTS ACTUELS
        ######################################################

        current_events = []

        for event in zone_events:

            if (
                event["start"] <= now
                and now < event["end"]
            ):

                current_events.append(event)

        ######################################################
        # PRIORITE EN CAS DE CHEVAUCHEMENT
        ######################################################

        if len(current_events) > 0:

            current_event = mode_retenu(current_events)

            zones[zone]["current"] = (
                current_event["mode"]
            )

            zones[zone]["current_temperature"] = (
                mode_temperature(
                    current_event["mode"]
                )
            )

            zones[zone]["current_start"] = (
                current_event["start"].isoformat()
            )

            zones[zone]["current_end"] = (
                current_event["end"].isoformat()
            )

            remaining_seconds = (
                current_event["end"]
                - now
            ).total_seconds()

            zones[zone]["current_remaining_min"] = max(
                0,
                int(
                    remaining_seconds / 60
                )
            )

        ######################################################
        # EVENEMENTS FUTURS
        ######################################################

        future_events = []

        for event in zone_events:

            if event["start"] > now:

                future_events.append(event)

        ######################################################
        # PROCHAIN EVENEMENT
        ######################################################

        if len(future_events) > 0:

            next_event = future_events[0]

            for event in future_events:

                if event["start"] < next_event["start"]:

                    next_event = event

            zones[zone]["next"] = (
                next_event["mode"]
            )

            zones[zone]["next_start"] = (
                next_event["start"].isoformat()
            )

            zones[zone]["next_end"] = (
                next_event["end"].isoformat()
            )

            zones[zone]["next_temperature"] = (
                mode_temperature(
                    next_event["mode"]
                )
            )

            next_seconds = (
                next_event["start"]
                - now
            ).total_seconds()

            zones[zone]["next_in_min"] = max(
                0,
                int(
                    next_seconds / 60
                )
            )

    ##########################################################
    # JOURNAL
    ##########################################################

    for zone in VALID_ZONES:

        z = zones[zone]

        log.info(

            "%s | actuel=%s | prochain=%s | "
            "reste=%s min | dans=%s min | événements=%s",

            zone,

            z["current"],

            z["next"],

            z["current_remaining_min"],

            z["next_in_min"],

            z["event_count"],
        )

    return zones, ignores


##############################################################
# NOTIFICATIONS
##############################################################

def notify_missing_zone(
    zone,
    previous_event_count,
    current_event_count,
    initialized
):

    ##########################################################
    # PREMIERE INITIALISATION
    ##########################################################

    if not initialized:

        if current_event_count == 0:

            service.call(

                "persistent_notification",
                "create",

                title="Chauffage - calendrier",

                message=(
                    "Aucun événement de chauffage "
                    "n'est programmé pour "
                    f"{zone} dans les prochaines "
                    "48 heures."
                ),
            )

        return

    ##########################################################
    # TRANSITION :
    # EVENEMENTS -> PLUS D'EVENEMENT
    ##########################################################

    if (
        previous_event_count > 0
        and current_event_count == 0
    ):

        service.call(

            "persistent_notification",
            "create",

            title="Chauffage - calendrier",

            message=(
                "Aucun événement de chauffage "
                "n'est désormais programmé pour "
                f"{zone} dans les prochaines "
                "48 heures."
            ),
        )


##############################################################
# MISE A JOUR DE L'ETAT CENTRAL
##############################################################

def update_calendar_state():

    if ERREURS_FICHE:
        return

    events = get_calendar_events()

    ##########################################################
    # ERREUR DE LECTURE
    ##########################################################

    if events is None:

        log.error(
            "CALENDRIER | Impossible de lire le calendrier"
        )

        # On conserve le dernier planning lu : le régulateur pourra
        # continuer dessus au lieu de basculer en hors-gel.
        precedent = safe_attr(ENGINE)

        state.set(

            ENGINE,

            "error",

            new_attributes={

                "initialized": True,

                "calendar_ok": False,

                "calendar": CALENDAR,

                "empreinte_fiche": EMPREINTE_FICHE,

                "updated_at": (
                    local_now().isoformat()
                ),

                "derniere_lecture_ok": precedent.get(
                    "derniere_lecture_ok"
                ),

                "horizon_hours": (
                    CALENDAR_HORIZON_HOURS
                ),

                "total_events": precedent.get(
                    "total_events",
                    0
                ),

                "zones": precedent.get(
                    "zones",
                    {}
                ),

                "evenements_ignores": precedent.get(
                    "evenements_ignores",
                    []
                ),

                "error": (
                    "Impossible de lire le calendrier"
                ),

            },
        )

        return

    ##########################################################
    # CONSTRUCTION
    ##########################################################

    precedent_ignores = safe_attr(ENGINE).get(
        "evenements_ignores",
        []
    )

    zones, ignores = build_schedule(
        events,
        precedent_ignores
    )

    ##########################################################
    # ETAT PRECEDENT
    ##########################################################

    previous_attributes = safe_attr(
        ENGINE
    )

    initialized = bool(
        previous_attributes.get(
            "initialized",
            False
        )
    )

    previous_zones = previous_attributes.get(
        "zones",
        {}
    )

    if not isinstance(
        previous_zones,
        dict
    ):

        previous_zones = {}

    ##########################################################
    # NOTIFICATIONS
    ##########################################################

    for zone in VALID_ZONES:

        current_event_count = (
            zones[zone]["event_count"]
        )

        previous_zone = previous_zones.get(
            zone,
            {}
        )

        if not isinstance(
            previous_zone,
            dict
        ):

            previous_zone = {}

        previous_event_count = previous_zone.get(
            "event_count",
            0
        )

        notify_missing_zone(

            zone,

            previous_event_count,

            current_event_count,

            initialized,
        )

    ##########################################################
    # CALCUL DU NOMBRE TOTAL D'EVENEMENTS
    #
    # PAS DE GENERATOR EXPRESSION :
    # compatible avec Pyscript
    ##########################################################

    total_events = 0

    for zone in VALID_ZONES:

        total_events += zones[zone]["event_count"]

    ##########################################################
    # ETAT CENTRAL
    ##########################################################

    state.set(

        ENGINE,

        "ok",

        new_attributes={

            "initialized": True,

            "calendar_ok": True,

            "calendar": CALENDAR,

            "empreinte_fiche": EMPREINTE_FICHE,

            "derniere_lecture_ok": (
                local_now().isoformat()
            ),

            "updated_at": (
                local_now().isoformat()
            ),

            "horizon_hours": (
                CALENDAR_HORIZON_HOURS
            ),

            "total_events": total_events,

            "evenements_ignores": ignores,

            "zones": zones,

        },
    )

    log.info(

        "CALENDRIER | Etat central mis à jour | "
        "total événements=%s",

        total_events
    )


##############################################################
# DEMARRAGE
##############################################################

@time_trigger(
    "startup"
)
def calendar_startup():

    if ERREURS_FICHE:
        return

    log.info(
        "CALENDRIER | Démarrage du Decision Engine V5"
    )

    update_calendar_state()


##############################################################
# VERIFICATION PERIODIQUE
##############################################################

@time_trigger(
    "period(now, 5min)"
)
def calendar_safety():

    if ERREURS_FICHE:
        return

    log.info(
        "CALENDRIER | Vérification périodique"
    )

    update_calendar_state()


##############################################################
# REACTION AUX MODIFICATIONS DU CALENDRIER
##############################################################

@state_trigger(
    CALENDAR_DECLENCHEUR
)
def calendar_changed():

    if ERREURS_FICHE:
        return

    log.info(
        "CALENDRIER | Modification détectée"
    )

    update_calendar_state()


##############################################################
# SERVICE MANUEL
##############################################################

@service
def chauffage_calendar_test():

    if ERREURS_FICHE:
        return

    log.info(
        "CALENDRIER | Test manuel demandé"
    )

    update_calendar_state()