# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
from datetime import datetime, timedelta

import chauffage_fiche

# ============================================================
# ESSAIS DE CHAUFFE PENDANT L'ABSENCE
# Essais représentatifs, au fil des jours, pour régler la préchauffe (retour d'absence, matin et soir de semaine).
#
# Un essai ajoute à une zone du calendrier (celles de la fiche de la maison) un événement CONFORT ou ECO, aux
# consignes réglées dans HA (aucune température inventée). Le régulateur le traite comme
# un événement du calendrier, préchauffe comprise. Aucune commande ici.
#
# Règles, vérifiées à la programmation et de nouveau par le régulateur à chaque passage :
# - seulement là où le calendrier de l'utilisateur laisse la zone en Absent, Hors-gel ou
#   sans événement : jamais pendant un Confort ou un Éco qu'il a programmé ;
# - interrupteur input_boolean.chauffage_essais : OFF = tous les essais ignorés aussitôt ;
# - budget input_number.chauffage_essais_budget_h : une fois la marche du relais due aux
#   essais (comptée par le régulateur) arrivée au budget, plus aucun essai accepté ;
# - DUREE_MAX_H par essai, ESSAIS_PAR_JOUR par zone et par jour, sans chevauchement,
#   dans l'horizon du calendrier déjà lu (le régulateur doit voir l'essai pour préchauffer).
# ============================================================

ESSAIS = "pyscript.chauffage_essais"
INTERRUPTEUR = "input_boolean.chauffage_essais"
BUDGET = "input_number.chauffage_essais_budget_h"
CALENDAR_STATE = "pyscript.chauffage_calendar_state"
REGULATEUR = "pyscript.chauffage_regulateur"

# Fiche invalide : plus aucun essai n'est accepté ni publié (`if ERREURS_FICHE: return`).
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
ZONES_CALENDRIER = chauffage_fiche.zones_calendrier(FICHE)
MODES_ESSAI = ["CONFORT", "ECO"]
MODES_BAS = ["ABSENT", "HORS_GEL"]
DUREE_MAX_H = 6.0
ESSAIS_PAR_JOUR = 2
MARGE_HORIZON_H = 1.0          # l'essai doit finir 1 h avant la limite du calendrier lu
HISTORIQUE_MAX = 60

state.persist(ESSAIS, default_value="aucun", default_attributes={"essais": [], "historique": []})


def safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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


def as_dict(value):
    if isinstance(value, dict):
        return value
    return {}


def now_local():
    return datetime.now().astimezone()


def parse_time(value):
    if value is None:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=now_local().tzinfo)
        return result
    except Exception:
        return None


def iso(value):
    if value is None:
        return None
    return value.isoformat(timespec="seconds")


def lire():
    attributs = dict(safe_attr(ESSAIS))
    for cle in ["essais", "historique"]:
        if not isinstance(attributs.get(cle), list):
            attributs[cle] = []
    return attributs


def budget_restant_min():
    """Minutes de marche encore permises aux essais, ou None si le budget est illisible."""
    budget_h = safe_float(safe_state(BUDGET))
    consomme = safe_float(safe_attr(REGULATEUR).get("temps_relais_essais_min"))
    if budget_h is None or consomme is None:
        return None
    return budget_h * 60.0 - consomme


def autorise_par_calendrier(evenements, instant):
    """Le calendrier de l'utilisateur laisse-t-il la zone en Absent, Hors-gel ou sans événement ?"""
    actifs = []
    for evenement in evenements:
        if not isinstance(evenement, dict) or evenement.get("essai"):
            continue
        debut = parse_time(evenement.get("start"))
        fin = parse_time(evenement.get("end"))
        if debut is None or fin is None:
            continue
        if debut <= instant and instant < fin:
            actifs.append(evenement.get("mode"))
    if not actifs:
        return True
    for mode in actifs:
        if mode in MODES_BAS:
            # Règle : Absent ou Hors-gel l'emporte sur Confort/Éco.
            return True
    return False


def publier(attributs, instant):
    if safe_state(INTERRUPTEUR) != "on":
        etat = "suspendus"
    elif attributs["essais"]:
        etat = "programmes"
    else:
        etat = "aucun"
    restant = budget_restant_min()
    attributs["budget_restant_h"] = round(restant / 60.0, 1) if restant is not None else None
    attributs["maj"] = iso(instant)
    attributs["empreinte_fiche"] = EMPREINTE_FICHE
    attributs["friendly_name"] = "Essais de chauffe"
    state.set(ESSAIS, etat, new_attributes=attributs)


def ranger(attributs, instant):
    """Les essais terminés passent dans l'historique."""
    restants = []
    for essai in attributs["essais"]:
        fin = parse_time(essai.get("fin"))
        if fin is not None and fin <= instant:
            termine = dict(essai)
            termine["statut"] = "termine"
            attributs["historique"].append(termine)
        else:
            restants.append(essai)
    attributs["essais"] = restants
    while len(attributs["historique"]) > HISTORIQUE_MAX:
        attributs["historique"].pop(0)


def refuser(attributs, instant, raison, demande):
    attributs["dernier_resultat"] = {"accepte": False, "raison": raison, "demande": demande, "heure": iso(instant)}
    log.warning("[ESSAIS] refusé : %s (%s)", raison, demande)
    publier(attributs, instant)


def verifier_demande(zone, mode, debut, fin, attributs, instant):
    """Raison du refus, ou None si l'essai est acceptable."""
    if safe_state(INTERRUPTEUR) != "on":
        return "interrupteur des essais sur OFF"
    if zone not in ZONES_CALENDRIER:
        return "zone inconnue (" + ", ".join(ZONES_CALENDRIER) + ")"
    if mode not in MODES_ESSAI:
        return "mode refusé (CONFORT ou ECO)"
    if debut is None or fin is None:
        return "début ou fin illisible (format ISO avec fuseau)"
    if debut <= instant:
        return "début déjà passé"
    if fin <= debut:
        return "fin avant le début"
    if (fin - debut).total_seconds() > DUREE_MAX_H * 3600:
        return "plus de " + str(DUREE_MAX_H) + " h"
    restant = budget_restant_min()
    if restant is None:
        return "budget illisible (aide " + BUDGET + " ou compteur du régulateur absent)"
    if restant <= 0:
        return "budget des essais épuisé"
    calendrier = safe_attr(CALENDAR_STATE)
    if calendrier.get("calendar_ok") is not True:
        return "calendrier illisible : impossible de vérifier qu'aucun Confort/Éco n'est prévu"
    lecture = parse_time(calendrier.get("derniere_lecture_ok"))
    horizon = safe_float(calendrier.get("horizon_hours"))
    if lecture is None or horizon is None:
        return "horizon du calendrier inconnu"
    if fin > lecture + timedelta(hours=horizon - MARGE_HORIZON_H):
        return "au-delà de l'horizon du calendrier déjà lu (" + str(int(horizon)) + " h)"
    evenements = as_dict(as_dict(calendrier.get("zones")).get(zone)).get("events")
    if not isinstance(evenements, list):
        evenements = []
    # Le mode de l'utilisateur ne change qu'aux bornes de ses événements : on vérifie le
    # début de l'essai et chaque borne qui tombe pendant l'essai.
    instants = [debut]
    for evenement in evenements:
        if not isinstance(evenement, dict):
            continue
        for cle in ["start", "end"]:
            borne = parse_time(evenement.get(cle))
            if borne is not None and debut < borne and borne < fin:
                instants.append(borne)
    for moment in instants:
        if not autorise_par_calendrier(evenements, moment):
            return "Confort ou Éco de l'utilisateur prévu à " + moment.strftime("%d/%m %H:%M")
    jour = debut.date().isoformat()
    meme_jour = 0
    for essai in attributs["essais"] + attributs["historique"]:
        if essai.get("zone") != zone or essai.get("statut") == "annule":
            continue
        autre_debut = parse_time(essai.get("debut"))
        autre_fin = parse_time(essai.get("fin"))
        if autre_debut is None or autre_fin is None:
            continue
        if autre_debut.date().isoformat() == jour:
            meme_jour += 1
        if autre_debut < fin and debut < autre_fin:
            return "chevauche un autre essai de " + zone
    if meme_jour >= ESSAIS_PAR_JOUR:
        return "déjà " + str(ESSAIS_PAR_JOUR) + " essais pour " + zone + " ce jour-là"
    return None


@service
def chauffage_essai_programmer(zone=None, mode=None, debut=None, fin=None, motif=None):
    """Programme un essai de chauffe pendant l'absence : zone du calendrier, mode CONFORT/ECO, debut et fin ISO.

    Refusé si l'interrupteur est sur OFF, si le budget est épuisé, ou si le calendrier de l'utilisateur
    prévoit un Confort ou un Éco pendant l'essai. Résultat dans l'attribut dernier_resultat.
    """
    if ERREURS_FICHE:
        return
    instant = now_local()
    attributs = lire()
    ranger(attributs, instant)
    zone = str(zone).strip().upper() if zone is not None else None
    mode = str(mode).strip().upper() if mode is not None else None
    demande = {"zone": zone, "mode": mode, "debut": debut, "fin": fin, "motif": motif}
    t_debut = parse_time(debut)
    t_fin = parse_time(fin)
    raison = verifier_demande(zone, mode, t_debut, t_fin, attributs, instant)
    if raison is not None:
        refuser(attributs, instant, raison, demande)
        return
    essai = {
        "id": zone + "_" + t_debut.strftime("%Y%m%d_%H%M"),
        "zone": zone,
        "mode": mode,
        "debut": iso(t_debut),
        "fin": iso(t_fin),
        "motif": str(motif) if motif is not None else "",
        "programme_le": iso(instant),
        "statut": "programme",
    }
    attributs["essais"].append(essai)
    attributs["essais"] = sorted(attributs["essais"], key=lambda e: str(e.get("debut")))
    attributs["dernier_resultat"] = {"accepte": True, "raison": "", "demande": demande, "heure": iso(instant), "id": essai["id"]}
    log.info("[ESSAIS] programmé : %s %s du %s au %s (%s)", zone, mode, essai["debut"], essai["fin"], essai["motif"])
    publier(attributs, instant)


@service
def chauffage_essai_annuler(zone=None, identifiant=None):
    """Annule les essais à venir ou en cours : tous, ceux d'une zone, ou un seul (identifiant)."""
    if ERREURS_FICHE:
        return
    instant = now_local()
    attributs = lire()
    ranger(attributs, instant)
    zone = str(zone).strip().upper() if zone is not None else None
    gardes = []
    annules = 0
    for essai in attributs["essais"]:
        vise = (identifiant is None or essai.get("id") == identifiant) and (zone is None or essai.get("zone") == zone)
        if vise:
            annule = dict(essai)
            annule["statut"] = "annule"
            annule["annule_le"] = iso(instant)
            attributs["historique"].append(annule)
            annules += 1
        else:
            gardes.append(essai)
    attributs["essais"] = gardes
    attributs["dernier_resultat"] = {"accepte": True, "raison": str(annules) + " essai(s) annulé(s)", "heure": iso(instant)}
    log.info("[ESSAIS] %s essai(s) annulé(s)", annules)
    publier(attributs, instant)


@time_trigger("startup", "period(now, 5min)")
def essais_entretien():
    if ERREURS_FICHE:
        return
    instant = now_local()
    attributs = lire()
    ranger(attributs, instant)
    publier(attributs, instant)


@state_trigger(INTERRUPTEUR, BUDGET)
def essais_reglages():
    if ERREURS_FICHE:
        return
    essais_entretien()
