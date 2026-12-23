# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
import chauffage_fiche
from datetime import datetime, timedelta


# ============================================================
# GARDE-FOU DE CONSOMMATION
#
# Objectif : ne pas consommer de gaz pour rien. Ce module ne commande RIEN : il observe le relais et
# les décisions du régulateur, et prévient sur le téléphone en cas de gaspillage.
# Il tourne dans HA 24 h/24, même si le suivi par Claude est arrêté.
#
# Les seuils ne servent qu'à alerter, jamais à piloter.
# ============================================================

REGULATEUR = "pyscript.chauffage_regulateur"
REGULATEUR_MEMOIRE = "pyscript.chauffage_regulateur_memoire"   # journal : ouvertures/fermetures des vannes
# Fiche de la maison (maison.yaml) : relais, pièces, services de notification ; constantes selon l'émetteur dans CONST.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
CONST = chauffage_fiche.constantes(FICHE)
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
RELAIS = FICHE["chaudiere"]["relais"]                         # None en commande « aucune »
COMMANDE = chauffage_fiche.commande_chaudiere(FICHE)         # « relais » (défaut) ou « aucune » (chaudière autonome)
MARCHE = FICHE["chaudiere"].get("marche")                    # « aucune » seulement : capteur de marche (facultatif)
# Entité dont l'état « on » signifie « la chaudière tourne » : le relais, ou le capteur de marche en commande « aucune ».
# Sans l'un ni l'autre (aucune, sans capteur), les contrôles de marche (continue, démarrages, oscillation) n'ont pas
# d'objet : ils sont désactivés et « sans_objet » est publié. Les contrôles par zone restent actifs.
SOURCE_MARCHE = RELAIS if COMMANDE == "relais" else MARCHE
SANS_OBJET = SOURCE_MARCHE is None
SERVICES_NOTIFICATION = chauffage_fiche.services_notification(FICHE)   # sans le domaine « notify » ; liste vide possible
MEMOIRE = "pyscript.chauffage_garde_fou"
# Battement de cœur publié par le suivi Claude (module Claude Terminal) à chaque contrôle.
SUIVI_CLAUDE = "pyscript.chauffage_suivi_claude"

MARCHE_CONTINUE_ALERTE_H = CONST["MARCHE_CONTINUE_ALERTE_H"]
MARCHE_JOUR_ALERTE_H = CONST["MARCHE_JOUR_ALERTE_H"]
CHAUFFE_A_LA_CIBLE_MIN = 15.0
DEPASSEMENT_ALERTE = 1.0
CHAUFFE_RECENTE_H = 3.0          # un dépassement ou une avance ne compte que si la zone a chauffé
PRECHAUFFE_AVANCE_ALERTE_MIN = 60.0
SUIVI_SILENCE_ALERTE_H = 25.0    # un contrôle par jour + marge
INTEGRATION_MAX_MIN = 60.0       # écart maximal compté entre deux passages (rechargement, redémarrage court)
HISTORIQUE_JOURS = 20
# Oscillation : un chauffage à forte inertie ne démarre que quelques fois par jour (les seuils dépendent de
# l'émetteur). Durée minimale de marche/arrêt 15 min : 4 démarrages par heure au plus.
OSCILLATION_FENETRE_H = 2.0
OSCILLATION_DEMARRAGES = CONST["OSCILLATION_DEMARRAGES"]   # démarrages du relais dans la fenêtre
OSCILLATION_COMMUTATIONS = 6     # ouvertures + fermetures d'une même vanne dans la fenêtre
DEMARRAGES_JOUR_ALERTE = CONST["DEMARRAGES_JOUR_ALERTE"]

state.persist(MEMOIRE, default_value="ok", default_attributes={})


def safe_float(valeur):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


def safe_state(entite):
    try:
        return state.get(entite)
    except Exception:
        return None


def safe_attr(entite):
    try:
        valeur = state.getattr(entite)
        return valeur if isinstance(valeur, dict) else {}
    except Exception:
        return {}


def chaudiere_en_marche():
    """Chaudière en marche d'après le relais ou le capteur de marche ; faux si aucune des deux sources n'existe."""
    if SOURCE_MARCHE is None:
        return False
    return safe_state(SOURCE_MARCHE) == "on"


def maintenant():
    return datetime.now().astimezone()


def parse_time(valeur):
    if valeur is None:
        return None
    try:
        resultat = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
        if resultat.tzinfo is None:
            resultat = resultat.replace(tzinfo=maintenant().tzinfo)
        return resultat
    except Exception:
        return None


def iso(valeur):
    return valeur.isoformat(timespec="seconds") if valeur is not None else None


def minutes_depuis(valeur, instant):
    moment = parse_time(valeur)
    if moment is None:
        return None
    return (instant - moment).total_seconds() / 60.0


def duree_texte(minutes):
    minutes = int(round(minutes or 0))
    return str(minutes // 60) + " h " + str(minutes % 60).zfill(2)


def memoire_lue():
    memoire = dict(safe_attr(MEMOIRE))
    for cle in ["zones", "alertes"]:
        if not isinstance(memoire.get(cle), dict):
            memoire[cle] = {}
    if not isinstance(memoire.get("historique"), list):
        memoire["historique"] = []
    return memoire


def libelle_piece(cle):
    """Nom d'usage de la pièce (fiche) pour les notifications ; la clé si la pièce n'est pas dans la fiche."""
    piece = FICHE["pieces"].get(cle)
    if isinstance(piece, dict) and piece.get("nom"):
        return str(piece["nom"])
    return str(cle)


def notifier(titre, message):
    """Envoie la notification à chaque service de la fiche (aucun envoi si la liste est vide)."""
    for nom_service in SERVICES_NOTIFICATION:
        try:
            service.call("notify", nom_service, title=titre, message=message)
        except Exception as erreur:
            log.warning("[GARDE-FOU] envoi impossible : %s", erreur)


def enregistrer(memoire, instant):
    memoire["empreinte_fiche"] = EMPREINTE_FICHE
    memoire["commande_chaudiere"] = COMMANDE
    memoire["sans_objet"] = SANS_OBJET
    memoire["source_marche"] = "relais" if COMMANDE == "relais" else ("marche" if MARCHE is not None else "sans_objet")
    memoire["maj"] = iso(instant)
    state.set(MEMOIRE, "ok", new_attributes=memoire)


def alerter(memoire, cle, titre, message, instant):
    """Une seule fois par clé (la clé porte le jour ou l'événement concerné)."""
    if cle in memoire["alertes"]:
        return False
    memoire["alertes"][cle] = iso(instant)
    # Purge des clés de plus de 3 jours.
    anciennes = []
    for autre, quand in memoire["alertes"].items():
        ecoule = minutes_depuis(quand, instant)
        if ecoule is not None and ecoule > 3 * 24 * 60:
            anciennes.append(autre)
    for autre in anciennes:
        del memoire["alertes"][autre]
    try:
        service.call("persistent_notification", "create", notification_id="garde_fou_" + cle[:40], title=titre, message=message)
    except Exception:
        pass
    notifier(titre, message)
    log.warning("[GARDE-FOU] %s : %s", titre, message)
    return True


def changer_de_jour(memoire, instant):
    jour = instant.date().isoformat()
    if memoire.get("jour") is None:
        memoire["jour"] = jour
        memoire["marche_min_jour"] = 0.0
        memoire["demarrages_jour"] = 0
        memoire["marche_continue_max_min"] = 0.0
    elif memoire.get("jour") != jour:
        memoire["historique"].append({"jour": memoire["jour"], "marche_min": round(safe_float(memoire.get("marche_min_jour")) or 0.0, 1),
                                      "demarrages": int(memoire.get("demarrages_jour", 0)),
                                      "marche_continue_max_min": round(safe_float(memoire.get("marche_continue_max_min")) or 0.0, 1)})
        while len(memoire["historique"]) > HISTORIQUE_JOURS:
            memoire["historique"].pop(0)
        memoire["jour"] = jour
        memoire["marche_min_jour"] = 0.0
        memoire["demarrages_jour"] = 0
        memoire["marche_continue_max_min"] = 0.0


def integrer_marche(memoire, instant):
    """Ajoute au jour le temps de marche écoulé depuis le dernier passage."""
    precedent = minutes_depuis(memoire.get("derniere_integration"), instant)
    if memoire.get("relais_on") and precedent is not None and precedent > 0:
        memoire["marche_min_jour"] = round((safe_float(memoire.get("marche_min_jour")) or 0.0) + min(precedent, INTEGRATION_MAX_MIN), 2)
    memoire["derniere_integration"] = iso(instant)
    if memoire.get("relais_on") and memoire.get("marche_depuis"):
        continue_min = minutes_depuis(memoire.get("marche_depuis"), instant) or 0.0
        if continue_min > (safe_float(memoire.get("marche_continue_max_min")) or 0.0):
            memoire["marche_continue_max_min"] = round(continue_min, 1)


def verifier(memoire, instant):
    regulateur = safe_attr(REGULATEUR)
    reel = regulateur.get("mode") == "REEL"
    relais_on = chaudiere_en_marche()
    # Contrôles par zone : chaudière en marche ; en commande « aucune » sans capteur de marche, la demande de chaleur
    # publiée par le régulateur en tient lieu (les zones restent contrôlées).
    chaude = relais_on
    if SANS_OBJET:
        chaude = bool(regulateur.get("relais_souhaite"))

    # 1. Marche continue et marche du jour
    if reel and relais_on and memoire.get("marche_depuis"):
        continue_min = minutes_depuis(memoire.get("marche_depuis"), instant) or 0.0
        if continue_min >= MARCHE_CONTINUE_ALERTE_H * 60:
            alerter(memoire, "continu_" + str(memoire.get("marche_depuis")), "Chaudière : marche continue",
                    "La chaudière tourne sans arrêt depuis " + duree_texte(continue_min) + ". Vérifie les zones en chauffe et les consignes.",
                    instant)
    if (safe_float(memoire.get("marche_min_jour")) or 0.0) >= MARCHE_JOUR_ALERTE_H * 60:
        alerter(memoire, "jour_" + str(memoire.get("jour")), "Chaudière : consommation du jour",
                "Déjà " + duree_texte(memoire.get("marche_min_jour")) + " de marche aujourd'hui.", instant)

    # 2. Par zone
    for nom, zone in (regulateur.get("zones") or {}).items():
        suivi = memoire["zones"].get(nom)
        libelle = libelle_piece(nom)
        if not isinstance(suivi, dict):
            suivi = {}
        temperature = safe_float(zone.get("temperature"))
        cible = safe_float(zone.get("cible_optimisee"))
        demandee = safe_float(zone.get("cible_demandee"))
        en_chauffe = reel and chaude and bool(zone.get("chauffe")) and bool(zone.get("vanne_ouverte"))
        if en_chauffe:
            suivi["derniere_chauffe"] = iso(instant)
        chauffe_recente = minutes_depuis(suivi.get("derniere_chauffe"), instant)
        chauffe_recente = chauffe_recente is not None and chauffe_recente <= CHAUFFE_RECENTE_H * 60
        jour = instant.date().isoformat()

        # Chauffe d'une zone déjà à sa cible (erreur de logique)
        if en_chauffe and temperature is not None and cible is not None and temperature >= cible:
            if suivi.get("a_la_cible_depuis") is None:
                suivi["a_la_cible_depuis"] = iso(instant)
            duree = minutes_depuis(suivi.get("a_la_cible_depuis"), instant) or 0.0
            if duree >= CHAUFFE_A_LA_CIBLE_MIN:
                mode = zone.get("mode_demande")
                alerter(memoire, "cible_" + nom + "_" + jour, "Chauffe inutile : " + libelle,
                        libelle + " chauffe depuis " + str(int(duree)) + " min alors qu'elle est à " + str(temperature)
                        + " °C pour une cible de " + str(cible) + " °C" + (" (mode " + str(mode) + ")" if mode in ["ABSENT", "HORS_GEL"] else "") + ".",
                        instant)
        else:
            suivi["a_la_cible_depuis"] = None

        # Dépassement après une chauffe (le soleil seul n'est pas du gaz). Référence : la cible en
        # vigueur pendant la chauffe, même si la consigne a baissé depuis (fin d'un Confort :
        # sinon fausse alerte « 20,3 °C pour une cible de 10 °C »).
        reference = None
        for valeur in [demandee, cible]:
            if valeur is not None and (reference is None or valeur > reference):
                reference = valeur
        if en_chauffe and reference is not None:
            suivi["cible_pendant_chauffe"] = reference
        cible_chauffe = safe_float(suivi.get("cible_pendant_chauffe"))
        if cible_chauffe is not None and (reference is None or cible_chauffe > reference):
            reference = cible_chauffe
        if chauffe_recente and temperature is not None and reference is not None and temperature > reference + DEPASSEMENT_ALERTE:
            alerter(memoire, "depassement_" + nom + "_" + jour, "Dépassement : " + libelle,
                    libelle + " est à " + str(temperature) + " °C pour une cible de " + str(reference)
                    + " °C après une chauffe : la coupure arrive trop tard.", instant)

        # Préchauffe atteinte trop tôt par la chaudière
        relance = zone.get("prochaine_relance") or {}
        debut = parse_time(relance.get("debut_evenement"))
        if zone.get("etat") == "PRECHAUFFE_ATTEINTE" and chauffe_recente and debut is not None:
            avance = (debut - instant).total_seconds() / 60.0
            if avance > PRECHAUFFE_AVANCE_ALERTE_MIN:
                alerter(memoire, "avance_" + nom + "_" + str(relance.get("debut_evenement")), "Préchauffe trop tôt : " + libelle,
                        libelle + " a atteint " + str(relance.get("cible")) + " °C " + str(int(avance)) + " min avant le "
                        + str(relance.get("mode")) + " de " + debut.strftime("%H:%M") + " : gaz dépensé trop tôt.", instant)
        memoire["zones"][nom] = suivi

    # 3. Oscillation : relais ou vanne commandés trop souvent (gaz, piles des têtes)
    fenetre_min = OSCILLATION_FENETRE_H * 60
    recents = []
    for moment in memoire.get("demarrages_recents") or []:
        ecoule = minutes_depuis(moment, instant)
        if ecoule is not None and ecoule <= fenetre_min:
            recents.append(moment)
    memoire["demarrages_recents"] = recents
    if len(recents) >= OSCILLATION_DEMARRAGES:
        alerter(memoire, "oscillation_relais_" + str(recents[0]), "Chaudière : marche/arrêt répétés",
                str(len(recents)) + " démarrages du relais en " + duree_texte(fenetre_min)
                + " (repère : " + str(OSCILLATION_DEMARRAGES) + " ou plus) : la régulation oscille.", instant)
    if int(memoire.get("demarrages_jour", 0)) > DEMARRAGES_JOUR_ALERTE:
        alerter(memoire, "demarrages_" + str(memoire.get("jour")), "Chaudière : démarrages nombreux",
                str(int(memoire.get("demarrages_jour", 0))) + " démarrages du relais aujourd'hui.", instant)
    commutations = {}
    for entree in safe_attr(REGULATEUR_MEMOIRE).get("journal") or []:
        if not isinstance(entree, dict) or entree.get("evenement") not in ["VANNE_OUVERTURE", "VANNE_FERMETURE"]:
            continue
        ecoule = minutes_depuis(entree.get("heure"), instant)
        if ecoule is not None and 0 <= ecoule <= fenetre_min:
            zone = str(entree.get("zone"))
            commutations[zone] = commutations.get(zone, 0) + 1
    for zone, nombre in commutations.items():
        if nombre >= OSCILLATION_COMMUTATIONS:
            alerter(memoire, "commutations_" + zone + "_" + instant.date().isoformat(), "Têtes : ouvertures répétées",
                    libelle_piece(zone) + " : vanne ouverte ou fermée " + str(nombre) + " fois en " + duree_texte(fenetre_min)
                    + " (piles des têtes, régulation qui oscille).", instant)

    # 5. Sécurité « chauffe sans effet » du régulateur : un verrou peut bloquer le chauffage
    # sans que rien ne le signale. Une alerte par verrou (clé = heure du dernier défaut), une par pause.
    defaut_depuis = regulateur.get("pause_chauffe_depuis")
    if regulateur.get("verrou_chauffe"):
        depuis = parse_time(defaut_depuis)
        quand = depuis.astimezone().strftime("%d/%m à %H:%M") if depuis is not None else "une date inconnue"
        alerter(memoire, "verrou_" + str(defaut_depuis), "Chauffage bloqué par la sécurité",
                "Chauffe bloquée par la sécurité depuis " + quand + " (" + str(int(regulateur.get("defauts_chauffe") or 0))
                + " échecs) : chauffage général OFF puis ON pour réarmer.", instant)
    else:
        ecoule = minutes_depuis(defaut_depuis, instant)
        if ecoule is not None and 0 <= ecoule < 60.0:
            alerter(memoire, "pause_securite_" + str(defaut_depuis), "Chauffage en pause de sécurité",
                    "Pause de sécurité en cours : une chauffe sans effet a été constatée, le chauffage reprend dans "
                    + str(int(60.0 - ecoule)) + " min.", instant)

    # 4. Suivi Claude arrêté (sauf fin normale du suivi, état « termine » publié par la boucle)
    battement = safe_attr(SUIVI_CLAUDE).get("derniere_execution")
    silence = minutes_depuis(battement, instant)
    if silence is not None and silence >= SUIVI_SILENCE_ALERTE_H * 60 and safe_state(SUIVI_CLAUDE) != "termine":
        alerter(memoire, "suivi_" + str(battement), "Suivi Claude arrêté",
                "Aucun contrôle de Claude depuis " + duree_texte(silence) + ". Relance le suivi (suivi/demarrer.sh, depuis un terminal de la machine qui héberge Home Assistant).",
                instant)


def passage(instant):
    memoire = memoire_lue()
    changer_de_jour(memoire, instant)
    integrer_marche(memoire, instant)
    verifier(memoire, instant)
    enregistrer(memoire, instant)


@time_trigger("startup")
def garde_fou_demarrage():
    if ERREURS_FICHE:
        return
    instant = maintenant()
    memoire = memoire_lue()
    relais_on = chaudiere_en_marche()
    if relais_on and not memoire.get("marche_depuis"):
        # Heure réelle de mise en marche du relais (et non celle du chargement du module).
        depuis = None
        try:
            depuis = getattr(state.get(SOURCE_MARCHE), "last_changed", None)
        except Exception:
            depuis = None
        memoire["marche_depuis"] = iso(depuis) if depuis is not None else iso(instant)
    if not relais_on:
        memoire["marche_depuis"] = None
    memoire["relais_on"] = relais_on
    memoire["derniere_integration"] = iso(instant)
    enregistrer(memoire, instant)


@state_trigger([SOURCE_MARCHE or "input_boolean.chauffage_general"])
def garde_fou_relais(value=None, old_value=None, **kwargs):
    if ERREURS_FICHE or SANS_OBJET:
        return
    instant = maintenant()
    memoire = memoire_lue()
    changer_de_jour(memoire, instant)
    integrer_marche(memoire, instant)
    if value == "on" and old_value != "on":
        memoire["demarrages_jour"] = int(memoire.get("demarrages_jour", 0)) + 1
        memoire["marche_depuis"] = iso(instant)
        recents = memoire.get("demarrages_recents")
        if not isinstance(recents, list):
            recents = []
        recents.append(iso(instant))
        memoire["demarrages_recents"] = recents[-20:]
    if value != "on":
        memoire["marche_depuis"] = None
    memoire["relais_on"] = value == "on"
    enregistrer(memoire, instant)


@time_trigger("period(now, 5min)")
def garde_fou_periodique():
    if ERREURS_FICHE:
        return
    passage(maintenant())


@time_trigger("cron(0 20 * * *)")
def garde_fou_resume():
    """Résumé du jour sur le téléphone, seulement si le suivi Claude ne l'envoie pas."""
    if ERREURS_FICHE:
        return
    instant = maintenant()
    memoire = memoire_lue()
    changer_de_jour(memoire, instant)
    integrer_marche(memoire, instant)
    silence = minutes_depuis(safe_attr(SUIVI_CLAUDE).get("derniere_execution"), instant)
    if silence is not None and silence < SUIVI_SILENCE_ALERTE_H * 60:
        enregistrer(memoire, instant)
        return
    message = ("Chaudière aujourd'hui : " + duree_texte(memoire.get("marche_min_jour")) + " de marche, "
               + str(int(memoire.get("demarrages_jour", 0))) + " démarrage(s), plus longue marche "
               + duree_texte(memoire.get("marche_continue_max_min")) + ".")
    if memoire["historique"]:
        hier = memoire["historique"][-1]
        message += " Hier : " + duree_texte(hier.get("marche_min")) + "."
    notifier("Chauffage - résumé du jour", message)
    enregistrer(memoire, instant)
