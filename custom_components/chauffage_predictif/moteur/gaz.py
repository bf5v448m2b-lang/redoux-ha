# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
import chauffage_fiche
from datetime import datetime, timedelta


# ============================================================
# CONSOMMATION DE GAZ : kWh GRDF <-> HEURES DE MARCHE <-> EUROS
#
# Lecture seule : ne commande rien.
# - cumule les heures de marche du relais chaudière par journée gazière GRDF (de 06:00 à 06:00) ;
# - lit les kWh par jour du compteur Gazpar (intégration Gazpar, 2 à 3 jours de retard) ;
# - base « eau chaude » = moyenne des jours sans chauffe ;
# - coût d'une heure de chauffe = (kWh du jour - base) / heures de marche, sur les jours de chauffe.
# Prix du kWh (abonnement non compté) : lu dans la fiche.
#
# Module facultatif : sans `options.gaz` dans la fiche, il publie l'état « desactive » et n'écoute rien.
# ============================================================

GAZ = "pyscript.chauffage_gaz"
MEMOIRE = "pyscript.chauffage_gaz_memoire"

# Fiche de la maison (maison.yaml) : relais et option gaz (capteur Gazpar, prix, début de la journée gazière).
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
RELAIS = FICHE["chaudiere"]["relais"]                         # None en commande « aucune »
COMMANDE = chauffage_fiche.commande_chaudiere(FICHE)         # « relais » (défaut) ou « aucune » (chaudière autonome)
MARCHE = FICHE["chaudiere"].get("marche")                    # « aucune » seulement : capteur de marche (facultatif)
REGULATEUR = "pyscript.chauffage_regulateur"
# D'où viennent les heures de marche : « relais » (état du relais), « marche » (capteur de marche
# déclaré, commande « aucune »), « demande_tetes » (commande « aucune » sans capteur : la demande de chaleur publiée
# par le régulateur remplace la marche réelle, inconnue ; le coût horaire n'est alors qu'une estimation).
if COMMANDE == "relais":
    SOURCE_HEURES = "relais"
elif MARCHE is not None:
    SOURCE_HEURES = "marche"
else:
    SOURCE_HEURES = "demande_tetes"
OPTION_GAZ = FICHE["options"]["gaz"]                       # None : module désactivé
GAZ_ACTIF = OPTION_GAZ is not None and not ERREURS_FICHE
GAZPAR = OPTION_GAZ["gazpar"] if GAZ_ACTIF else None
PRIX_KWH = OPTION_GAZ["prix_kwh"] if GAZ_ACTIF else None   # €/kWh, hors abonnement
# Journée gazière GRDF : de 06:00 à 06:00 le lendemain par défaut. Coupées à minuit, les heures de
# marche d'une chauffe lancée en soirée seraient mal réparties entre deux jours (kWh par heure de chaudière faussés).
DEBUT_JOURNEE_GAZIERE_H = OPTION_GAZ["debut_journee_h"] if GAZ_ACTIF else chauffage_fiche.GAZ_DEBUT_JOURNEE_DEFAUT_H
# Sans module actif, les déclencheurs se limitent à l'interrupteur général (liste jamais vide) et les fonctions sortent aussitôt.
DECLENCHEUR_INACTIF = "input_boolean.chauffage_general"
HISTORIQUE_JOURS = 400
FENETRE_JOURS = 30          # jours pris en compte pour la base et le coût horaire
JOUR_SANS_CHAUFFE_H = 0.1   # en dessous : jour « eau chaude seule »
JOUR_DE_CHAUFFE_H = 0.5     # au-dessus : jour retenu pour le coût horaire
BASE_JOURS_MIN = 3
# Base « eau chaude » : derniers jours sans chauffe où du gaz a été consommé,
# cherchés plus loin que la fenêtre du coût horaire (en saison de chauffe, il n'y en a presque plus). Un jour à 0 kWh
# est une absence (aucune eau chaude tirée) : écarté. Un jour suivi sans aucune marche du relais compte pour 0 h
# (il n'avait pas d'entrée : la base n'était jamais calculée).
BASE_RECHERCHE_JOURS = 120
BASE_JOURS_MAX = 10
JOURS_PUBLIES = 21

state.persist(GAZ, default_value="ok", default_attributes={})
state.persist(MEMOIRE, default_value="ok", default_attributes={})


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
        valeur = state.getattr(entity_id)
        if isinstance(valeur, dict):
            return valeur
        return {}
    except Exception:
        return {}


def as_dict(valeur):
    if isinstance(valeur, dict):
        return valeur
    return {}


def now_local():
    return datetime.now().astimezone()


def parse_time(valeur):
    if valeur is None:
        return None
    try:
        resultat = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
        if resultat.tzinfo is None:
            resultat = resultat.replace(tzinfo=now_local().tzinfo)
        return resultat
    except Exception:
        return None


def jour_grdf(texte):
    """'09/10/2054' -> '2054-10-09'."""
    try:
        j, m, a = str(texte).strip().split("/")
        return "%04d-%02d-%02d" % (int(a), int(m), int(j))
    except Exception:
        return None


def jour_gazier(instant):
    """Journée gazière GRDF (06:00 → 06:00) qui contient cet instant, au format AAAA-MM-JJ."""
    return (instant - timedelta(hours=DEBUT_JOURNEE_GAZIERE_H)).date().isoformat()


def ajouter_marche(heures, debut, fin):
    """Ajoute l'intervalle [debut, fin] aux heures de marche, coupé à 06:00 (journée gazière GRDF)."""
    t = debut
    while t < fin:
        decale = t - timedelta(hours=DEBUT_JOURNEE_GAZIERE_H)
        prochaine = ((decale + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                     + timedelta(hours=DEBUT_JOURNEE_GAZIERE_H))
        bout = min(fin, prochaine)
        cle = jour_gazier(t)
        heures[cle] = round((safe_float(heures.get(cle)) or 0.0) + (bout - t).total_seconds() / 3600.0, 4)
        t = bout


def chaudiere_allumee():
    """Chaudière en marche selon la source des heures (relais, capteur de marche, ou demande de chaleur)."""
    if SOURCE_HEURES == "relais":
        return safe_state(RELAIS) == "on"
    if SOURCE_HEURES == "marche":
        return safe_state(MARCHE) == "on"
    return safe_attr(REGULATEUR).get("relais_souhaite") is True


def suivre_relais(memoire, maintenant, allume, transition=False):
    """Tient le cumul des heures de marche à jour selon l'état du relais."""
    heures = as_dict(memoire.get("heures"))
    debut = parse_time(memoire.get("allume_depuis"))
    if debut is not None:
        # Arrêt vu en direct : fin maintenant. Arrêt manqué (HA arrêté) : fin au dernier instant
        # où le relais a été vu allumé.
        fin = maintenant
        if not allume and not transition:
            fin = parse_time(memoire.get("vu_allume")) or debut
        if fin > debut:
            ajouter_marche(heures, debut, fin)
        memoire["allume_depuis"] = None
    if allume:
        memoire["allume_depuis"] = maintenant.isoformat(timespec="seconds")
        memoire["vu_allume"] = maintenant.isoformat(timespec="seconds")
    limite = (maintenant - timedelta(days=HISTORIQUE_JOURS)).date().isoformat()
    gardees = {}
    for cle, valeur in heures.items():
        if cle >= limite:
            gardees[cle] = valeur
    memoire["heures"] = gardees


def relever_grdf(memoire):
    """Garde en mémoire les kWh par jour publiés par Gazpar (le capteur n'en montre que quelques-uns)."""
    releves = as_dict(memoire.get("grdf"))
    for item in safe_attr(GAZPAR).get("daily") or []:
        if not isinstance(item, dict):
            continue
        cle = jour_grdf(item.get("time_period"))
        kwh = safe_float(item.get("energy_kwh"))
        if cle is None or kwh is None:
            continue
        releves[cle] = {"kwh": round(kwh, 2), "t_ext": safe_float(item.get("temperature_degC")),
                        "type": item.get("type")}
    if releves:
        limite = sorted(releves.keys())[-1]
        limite = (parse_time(limite + "T00:00:00") - timedelta(days=HISTORIQUE_JOURS)).date().isoformat()
        gardes = {}
        for cle, valeur in releves.items():
            if cle >= limite:
                gardes[cle] = valeur
        releves = gardes
    memoire["grdf"] = releves


def heures_du_jour(heures, suivi_depuis, jour):
    """Heures de marche d'une journée gazière : 0 pour un jour suivi sans aucune marche (aucune entrée n'est créée
    tant que le relais ne s'arrête pas), None pour un jour antérieur au suivi (inconnu)."""
    h = safe_float(heures.get(jour))
    if h is not None:
        return h
    if suivi_depuis is not None and jour >= suivi_depuis:
        return 0.0
    return None


def base_eau_chaude(heures, releves, suivi_depuis, jours_connus):
    """Derniers jours sans chauffe avec du gaz consommé : (liste de (jour, kWh), nombre de jours à 0 kWh écartés)."""
    retenus = []
    sans_gaz = 0
    for j in jours_connus[-BASE_RECHERCHE_JOURS:]:
        h = heures_du_jour(heures, suivi_depuis, j)
        if h is None or h >= JOUR_SANS_CHAUFFE_H:
            continue
        kwh = safe_float(as_dict(releves.get(j)).get("kwh"))
        if kwh is None:
            continue
        if kwh <= 0.0:
            sans_gaz += 1
            continue
        retenus.append([j, kwh])
    return retenus[-BASE_JOURS_MAX:], sans_gaz


def calculer(memoire, maintenant):
    heures = as_dict(memoire.get("heures"))
    releves = as_dict(memoire.get("grdf"))
    jours_connus = sorted(releves.keys())
    fenetre = jours_connus[-FENETRE_JOURS:]
    suivi_depuis = None
    if heures:
        suivi_depuis = sorted(heures.keys())[0]

    retenus, jours_sans_gaz = base_eau_chaude(heures, releves, suivi_depuis, jours_connus)
    base = None
    if len(retenus) >= BASE_JOURS_MIN:
        total_base = 0.0
        for paire in retenus:
            total_base += paire[1]
        base = total_base / len(retenus)

    lignes = []
    total_kwh_chauffe = 0.0
    total_h = 0.0
    for j in sorted(set(jours_connus) | set(heures.keys())):
        h = heures_du_jour(heures, suivi_depuis, j)
        r = as_dict(releves.get(j))
        kwh = safe_float(r.get("kwh"))
        ligne = {"jour": j, "heures_marche": round(h, 2) if h is not None else None,
                 "kwh": kwh, "euros": round(kwh * PRIX_KWH, 2) if kwh is not None else None,
                 "t_ext_grdf": r.get("t_ext")}
        if kwh is not None and h is not None and base is not None and h >= JOUR_DE_CHAUFFE_H:
            chauffe = max(0.0, kwh - base)
            ligne["kwh_chauffage"] = round(chauffe, 2)
            ligne["kwh_par_heure"] = round(chauffe / h, 2)
            if j in fenetre:
                total_kwh_chauffe += chauffe
                total_h += h
        lignes.append(ligne)

    kwh_h = round(total_kwh_chauffe / total_h, 2) if total_h >= 1.0 else None
    # « Aujourd'hui » = journée gazière en cours (de 06:00 à 06:00), comme les relevés GRDF.
    aujourd_hui = jour_gazier(maintenant)
    mois = aujourd_hui[:7]
    kwh_mois = 0.0
    for j in jours_connus:
        if j.startswith(mois):
            kwh_mois += releves[j]["kwh"]
    return {
        "prix_kwh": round(PRIX_KWH, 4),
        "abonnement_compte": False,
        "base_eau_chaude_kwh_jour": round(base, 2) if base is not None else None,
        "base_eau_chaude_euros_jour": round(base * PRIX_KWH, 2) if base is not None else None,
        "base_jours": len(retenus),
        "base_du": retenus[0][0] if retenus else None,
        "base_au": retenus[-1][0] if retenus else None,
        "jours_sans_gaz_ecartes": jours_sans_gaz,
        "kwh_par_heure_marche": kwh_h,
        "euros_par_heure_marche": round(kwh_h * PRIX_KWH, 3) if kwh_h is not None else None,
        "heures_retenues": round(total_h, 2),
        "dernier_jour_grdf": jours_connus[-1] if jours_connus else None,
        "heures_marche_aujourdhui": round(safe_float(heures.get(aujourd_hui)) or 0.0, 2),
        "kwh_mois_grdf": round(kwh_mois, 2),
        "euros_mois_grdf": round(kwh_mois * PRIX_KWH, 2),
        "jours": lignes[-JOURS_PUBLIES:],
    }


def publier_desactive():
    """Option gaz absente de la fiche : état « desactive », aucune lecture."""
    state.set(GAZ, "desactive", new_attributes={
        "version": 2, "raison": "options.gaz absente de la fiche", "empreinte_fiche": EMPREINTE_FICHE,
        "updated_at": now_local().isoformat(timespec="seconds")})


def cycle(allume=None, transition=False):
    maintenant = now_local()
    memoire = safe_attr(MEMOIRE)
    if allume is None:
        allume = chaudiere_allumee()
    suivre_relais(memoire, maintenant, allume, transition)
    relever_grdf(memoire)
    resultat = calculer(memoire, maintenant)
    memoire["maj"] = maintenant.isoformat(timespec="seconds")
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    valeur = resultat["euros_par_heure_marche"]
    resultat["updated_at"] = maintenant.isoformat(timespec="seconds")
    resultat["version"] = 2
    resultat["empreinte_fiche"] = EMPREINTE_FICHE
    resultat["source_heures"] = SOURCE_HEURES
    resultat["cout_horaire_estimation"] = SOURCE_HEURES == "demande_tetes"
    resultat["note"] = ("Lecture seule. GRDF publie un total par journée gazière (06:00 → 06:00), 2 à 3 jours plus tard ; "
                        "base eau chaude = moyenne des " + str(BASE_JOURS_MAX) + " derniers jours sans chauffe où du gaz a "
                        "été consommé (jours à 0 kWh = absence, écartés). Coût horaire = (kWh - base) / heures de relais, "
                        "jours de chauffe des " + str(FENETRE_JOURS) + " derniers jours GRDF. Abonnement non compté.")
    state.set(GAZ, valeur if valeur is not None else "en_attente", new_attributes=resultat)


# Publication dès le chargement du script quand le module est désactivé (un rechargement ne rejoue pas « startup »).
if not ERREURS_FICHE and not GAZ_ACTIF:
    publier_desactive()


@time_trigger("startup")
def gaz_demarrage():
    if ERREURS_FICHE:
        return
    if not GAZ_ACTIF:
        publier_desactive()
        return
    cycle()


# Déclencheur : le relais, le capteur de marche, ou (sans capteur) l'attribut « demande de chaleur » du régulateur.
if SOURCE_HEURES == "relais":
    DECLENCHEUR_MARCHE = RELAIS
elif SOURCE_HEURES == "marche":
    DECLENCHEUR_MARCHE = MARCHE
else:
    DECLENCHEUR_MARCHE = REGULATEUR + ".relais_souhaite"


@state_trigger([DECLENCHEUR_MARCHE if GAZ_ACTIF else DECLENCHEUR_INACTIF])
def gaz_relais(value=None):
    if not GAZ_ACTIF:
        return
    if value in ("on", "off"):
        cycle(value == "on", True)
    elif SOURCE_HEURES == "demande_tetes" and value in (True, False, "True", "False"):
        # La demande de chaleur est un booléen : chaque changement est une transition.
        cycle(value in (True, "True"), True)


@state_trigger([GAZPAR if GAZ_ACTIF else DECLENCHEUR_INACTIF])
def gaz_gazpar():
    if not GAZ_ACTIF:
        return
    cycle()


@time_trigger("period(now, 10min)")
def gaz_periodique():
    if not GAZ_ACTIF:
        return
    cycle()


@service
def chauffage_gaz_importer_heures(heures=None):
    """Reprise unique de l'historique : {'2054-10-11': 7.43, ...} remplace ces jours-là."""
    if not GAZ_ACTIF:
        return
    memoire = safe_attr(MEMOIRE)
    cumul = as_dict(memoire.get("heures"))
    for jour, valeur in as_dict(heures).items():
        h = safe_float(valeur)
        if h is not None and h >= 0:
            cumul[str(jour)] = round(h, 4)
    memoire["heures"] = cumul
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    log.info("[GAZ] heures de marche importées : %d jours", len(as_dict(heures)))
    cycle()
