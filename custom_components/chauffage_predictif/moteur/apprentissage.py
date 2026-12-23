# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
import math
import chauffage_fiche
from datetime import datetime, timedelta


# ============================================================
# APPRENTISSAGE THERMIQUE V4
#
# Modèle par zone :
#   dT/dt = -k (T_int - T_ext) + g * I_solaire + apports_internes (+ chauffe)
#
# Une moyenne glissante sur 5 min surestimerait les pertes d'un facteur 3 à 5 : les thermomètres Zigbee à pile
# ne transmettent que toutes les ~15 min, donc les intervalles « sans nouvelle mesure »
# fausseraient les vitesses.
#
# Ici, chaque nouvelle mesure de sonde déclenche un échantillon, et les
# coefficients sont estimés par moindres carrés pondérés avec oubli
# progressif (demi-vie DEMI_VIE_JOURS).
#
# Aucune commande : ce module observe et prédit uniquement.
# ============================================================

MODELE = "pyscript.chauffage_modele"
SOLAIRE = "pyscript.chauffage_solaire_prevision"
MEMOIRE = "pyscript.chauffage_modele_memoire"
SNAPSHOT = "pyscript.chauffage_learning_snapshot"
REGULATEUR = "pyscript.chauffage_regulateur"
REGULATEUR_MEMOIRE = "pyscript.chauffage_regulateur_memoire"   # heure d'ouverture des vannes

LEARNING_ENABLE = "input_boolean.chauffage_learning_enable"
PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
LEARNING_GUARD = "pyscript.chauffage_learning_guard"

# Fiche de la maison (maison.yaml) : pièces, sondes, vitrages, météo. Constantes qui dépendent de l'émetteur dans CONST.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
CONST = chauffage_fiche.constantes(FICHE)
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)

SONDE_EXTERIEURE = FICHE["exterieur"]["sonde"]          # None : Météo-France seule
SONDE_EXTERIEURE_AGE_MAX_MIN = 120
SONDE_EXTERIEURE_ECART_MAX = 3.0   # même règle que le régulateur
METEO = FICHE["meteo"]["previsions"]
NUAGES = FICHE["meteo"]["nuages"]                       # None : nébulosité des prévisions seulement
SUN = "sun.sun"

# Modes de chauffe (fiche) : commande de la chaudière, rôle des têtes par pièce, sondes déportées.
COMMANDE = chauffage_fiche.commande_chaudiere(FICHE)         # « relais » (défaut) ou « aucune » (chaudière autonome)
ROLES = chauffage_fiche.roles_zones(FICHE)                   # {pièce: « vanne » | « consigne »}
SONDES_DEPORTEES = chauffage_fiche.sondes_deportees(FICHE)   # {tête: {piece, valeur, choix, externe, interne}}
# Rôle « consigne » : une tête proportionnelle s'entrouvre près de sa consigne ; sa vitesse de montée
# n'est apprise que si la cible est au moins à cet écart au-dessus de la pièce, au début du segment mesuré.
ECART_VITESSE_CONSIGNE_C = 0.5
# Écart tête/pièce : une tête « consigne » qui régule sur sa propre mesure (près du radiateur) s'arrête
# avant que la pièce atteigne la cible. On apprend l'écart « mesure de la tête - mesure de la pièce » et on l'ajoute à
# la consigne envoyée (le régulateur lit l'écart appliqué publié sous zones.<pièce>.ecart_tetes.<tête>).
ECART_STABLE_MIN = 30.0             # tête en chauffe depuis au moins cette durée avant le premier échantillon
ECART_PRES_CONSIGNE_C = 1.0         # |lecture de la tête - consigne envoyée à la tête| maximal : la tête est près de son
                                    # point de bascule, là où l'écart compte (plage indépendante de l'écart lui-même ;
                                    # une plage autour de la cible de la pièce rendrait un écart > 1 °C inapprenable)
ECART_ECHANTILLONS_MIN = 3          # échantillons minimaux d'un cycle de chauffe, sinon cycle ignoré
ECART_CYCLES_MAX = 10               # médianes de cycle gardées (l'écart appris en est la médiane)
ECART_CYCLES_MIN = 3                # cycles minimaux avant d'appliquer quoi que ce soit
ECART_MAX_C = 3.0                   # écart appliqué plafonné (jamais de consigne abaissée : plancher à 0)
ECART_VARIATION_JOUR_C = 0.5        # variation maximale de l'écart appliqué par jour
ECART_ESPACE_MIN = 4.0              # un seul échantillon par tête et par passage (le cycle est appelé à chaque relevé)
ECART_PAS_DEFAUT_C = 0.5            # pas de consigne si la tête n'en publie pas (target_temp_step)
SONDE_DEPORTEE_RENOUVELLEMENT_MIN = 15.0   # même valeur que le régulateur : un envoi au moins toutes les 15 min

# Position de la maison : lue dans la zone « home » de HA à l'exécution (latitude et longitude), jamais en dur.
ZONE_MAISON = "zone.home"
CACHE_POSITION = {}

# Vitrages : [surface m2, azimut degres, volet ou None] ; None si les volets ne sont pas lus (options.volets: false).
ZONES = chauffage_fiche.zones_apprentissage(FICHE)
# Part de l'apport solaire retransmise par un volet fermé, par vitrage (même ordre que ZONES[...]["vitrages"]).
TRANSMISSIONS_VOLET = chauffage_fiche.transmissions_volet(FICHE)

# Petites fenêtres : g n'est jamais transmis au régulateur. Dans une pièce à petit vitrage, le réchauffement de
# l'après-midi suit le soleil reçu par les grandes baies de la maison (toit, murs), arrivé avec retard, et non celui
# de sa propre fenêtre : rapporté à moins d'1 m² de vitrage, il donnerait un g absurde (> 3). La pente reste publiée
# (g_analyse) pour suivi.

# Occupation nocturne d'une chambre (option de pièce). À deux, l'humidité absolue d'une chambre gagne
# 0,9 à 1,9 g/m³ de plus que la pièce de référence entre 23 h et 5 h (autres nuits : -0,2 à +0,4) et elle se refroidit
# d'environ 0,11 °C/h de moins, soit les deux tiers de ses pertes nocturnes ; seule, une personne ne se distingue pas
# du bruit (≈ 0,03 °C/h). Chaque nuit est donc classée le matin, sur la nuit entière : nuit à forte
# vapeur = occupée, ses mesures n'entrent pas dans les pertes (k ne serait plus mesuré)
# et servent à mesurer l'apport des occupants, publié pour suivi, non utilisé en régulation.
# Le régulateur, lui, lit la température réelle : la chaleur des dormeurs y est déjà.
REFERENCE_HUMIDITE = FICHE["options"]["piece_reference_humidite"]   # pièce de référence de l'humidité (None si aucune)
NUIT_DEBUT_H = 22
NUIT_FIN_H = 8
NUIT_OCCUPEE_GAIN = 0.6       # g/m³ gagnés sur la pièce de référence entre 23 h et 5 h
N_MIN_NUITS = 3
# Aération (fenêtre ouverte, surtout le matin) : -0,4 à -1,8 g/m³ en 1 h dans une chambre,
# température jusqu'à -2 °C/h. Mesures écartées pendant l'aération et l'heure qui suit
# (murs et dalle réchauffent l'air : ce n'est pas la loi de pertes).
AERATION_BAISSE_1H = 0.3      # g/m³ perdus en 1 h, en propre et par rapport à la référence
AERATION_EXCLUSION_MIN = 60.0

# Un volet fermé ne coupe pas tout : il chauffe et retransmet une part de l'apport (10 à 20 % observé). Valeur par
# défaut ; chaque vitrage peut déclarer la sienne (fenetres[].transmission_volet_ferme dans la fiche).
VOLET_FERME_RESIDUEL = 0.15

# Mesures mises de côté par le régulateur : changement de piles (T - 10 à
# T + 30 min) et variation brusque (>= SAUT_BRUSQUE_C en moins de SAUT_DELAI_MAX_MIN, en attente de confirmation).
# Mêmes valeurs que regulateur.py. Le régulateur publie la décision (zones[...].mesure_ecartee) ; un relevé qui vient
# d'arriver et que le régulateur n'a pas encore jugé (il tourne toutes les 5 min) est écarté d'office s'il saute.
SAUT_BRUSQUE_C = CONST["SAUT_BRUSQUE_C"]
SAUT_DELAI_MAX_MIN = 30.0
INTERVALLE_MIN = 8.0          # minutes
INTERVALLE_MAX = 90.0
VITESSE_MAX = CONST["VITESSE_MAX"]   # °C/h, au-delà la mesure est aberrante
ECART_MIN = 3.0               # °C entre intérieur et extérieur
SOLAIRE_NEGLIGEABLE = 0.05    # kW reçus par les vitrages
# La dalle restitue sa chaleur bien au-delà de la dérive visible : pendant ce délai
# après une chauffe, une baisse lente n'est pas une mesure des pertes (k serait
# sous-estimé et les apports internes gonflés). Même seuil que le départ à froid.
RESTITUTION_DALLE_MIN = CONST["RESTITUTION_DALLE_MIN"]
# Dérive après arrêt : mesurée jusqu'au pic réel,
# et non sur 90 min fixes (une pièce peut monter encore 2 h après l'arrêt).
# Pic atteint quand la pièce est redescendue de DERIVE_BAISSE_PIC sous son maximum, ou n'a
# plus fait de nouveau maximum depuis DERIVE_PLATEAU_MIN. Sans pic au bout de 6 h, la hausse
# n'est plus celle de la dalle : mesure écartée. Soleil, douche, cuisson, aération ou fenêtre
# pendant la mesure : écartée aussi (aucun apport estimé n'est retranché).
DERIVE_BAISSE_PIC = 0.05      # °C
# 60 -> 90 min. La hausse après l'arrêt apprise (0,27-0,41 °C) restait sous la mesurée (0,40-0,55 °C,
# pic à + 2,5-3,5 h) : la mesure était close après 60 min sans nouveau maximum, avant le vrai pic.
DERIVE_PLATEAU_MIN = CONST["DERIVE_PLATEAU_MIN"]
# Soleil pendant la dérive : une zone sans gain solaire appris (petites fenêtres) n'est plus
# perturbée par le soleil ; une zone avec gain appris cumule l'apport estimé (g x ensoleillement x durée, en °C) et le
# retranche au pic ; au-delà de ce cumul, le soleil masque trop la dalle : mesure écartée (« soleil »).
DERIVE_SOLEIL_MAX = 0.3       # °C
DERIVE_MESURE_MAX_MIN = RESTITUTION_DALLE_MIN
# Une dalle ne fait pas monter la pièce vite : 0,78 °C/h au plus, la première demi-heure après
# l'arrêt. Au-delà du double, c'est une autre source (four, plaques : une cuisine peut gagner 1,7 °C en 20 min,
# avec une humidité de +5 points/h seulement) : mesure écartée.
# Jugé sur une hausse d'au moins DERIVE_SAUT_MIN, entre deux relevés ou depuis l'arrêt.
DERIVE_VITESSE_MAX = CONST["DERIVE_VITESSE_MAX"]   # °C/h
DERIVE_SAUT_MIN = 0.2         # °C
# Prévisions horaires (avec nébulosité met.no fusionnée par collecte.py).
PREVISIONS_METEO = "pyscript.chauffage_weather_forecast"
# Sans prévision pour une heure, la couverture observée n'est reprise que pour
# l'heure qui vient ; au-delà, aucune nébulosité n'est supposée.
NUAGES_OBSERVES_VALIDES_H = 1.0
# Inertie de chauffe : seuil de réaction, et lissage des grandeurs apprises
# dès la première mesure (moyenne exponentielle, pas de seuil minimal).
VITESSE_REACTION = 0.05       # °C/h au-delà duquel on considère que ça monte
# Retard de la dalle jusqu'à la remontée. L'ancienne « réaction » (premier relevé à plus de
# 0,05 °C/h, bruit de sonde) donnait 17-24 min de retard « départ à chaud » contre 1,3-2 h réellement mesurées avant que
# la pièce remonte. Nouvelle définition : on suit le minimum de la chauffe ; la remontée est confirmée quand la pièce
# dépasse ce minimum de REACTION_HAUSSE_C ; le retard est le délai entre le début de la chauffe et ce minimum.
# Les anciennes grandeurs continuent d'être calculées (clés retard_*), les nouvelles ont leurs propres clés.
REACTION_HAUSSE_C = 0.1       # °C au-dessus du minimum pour confirmer la remontée
RETARD_REMONTEE_MAX_MIN = 300.0
# Vitesse mesurée entre le creux et l'arrêt de la chauffe : au moins ce délai entre le minimum et l'arrêt.
VITESSE_CYCLE_DUREE_MIN = 30.0
# Cuisson, douche, séchage : la vapeur apporte de la chaleur qui n'a rien à voir
# avec le soleil ou les pertes. Une montée rapide d'humidité disqualifie la mesure.
HUMIDITE_RAPIDE = 8.0         # points de %HR par heure
# Un départ à froid (dalle froide) met plus longtemps à réagir qu'un départ à chaud (dalle encore tiède) :
# les deux retards sont appris séparément.
DALLE_FROIDE_MIN = CONST["DALLE_FROIDE_MIN"]   # minutes sans chauffe = départ à froid (0 : un seul régime appris)
INERTIE_ALPHA = 0.25          # apprentissage rapide au début
DEMI_VIE_JOURS = 30.0
N_MIN_PERTES = 60             # échantillons avant d'exposer k
# Statistique t de la pente solaire (pente / écart-type) : au-dessous, la pente
# ne se distingue pas du bruit et n'est pas transmise au régulateur.
G_SIGNIFICATIVITE_MIN = 3.0
K_MIN, K_MAX = 0.005, 0.25
HORIZONS_H = [1.0, 3.0]
PREDICTION_PERIODE_MIN = 30.0
PAS_SIMULATION_MIN = 10.0
# Prévision d'ensoleillement publiée pour le régulateur (anticipation de chauffe).
SOLAIRE_PAS_MIN = 30.0
SOLAIRE_HORIZON_H = 24.0
ERREUR_ALPHA = 0.15
ERREUR_CIBLE = 0.5            # °C d'erreur à 1 h = confiance nulle

state.persist(MODELE, default_value="apprentissage", default_attributes={"version": 4, "zones": {}})
state.persist(SOLAIRE, default_value="unknown", default_attributes={})
state.persist(MEMOIRE, default_value="ok", default_attributes={})


# ============================================================
# OUTILS
# ============================================================

def safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_state(entity_id):
    if entity_id is None:
        return None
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
        resultat = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if resultat.tzinfo is None:
            resultat = resultat.replace(tzinfo=now_local().tzinfo)
        return resultat
    except Exception:
        return None


def iso(value):
    if value is None:
        return None
    return value.isoformat(timespec="seconds")


def minutes_depuis(valeur, maintenant):
    moment = parse_time(valeur)
    if moment is None:
        return None
    return (maintenant - moment).total_seconds() / 60.0


# ============================================================
# CONTEXTE
# ============================================================

def temperature_exterieure(maintenant):
    """Même règle que le régulateur : sonde fraîche et cohérente, sinon Météo-France."""
    meteo = safe_float(safe_attr(METEO).get("temperature"))
    if SONDE_EXTERIEURE is None:
        # Pas de sonde extérieure dans la fiche : Météo-France seule.
        return meteo, "meteo_france"
    if safe_attr(REGULATEUR).get("sonde_exterieure_ecartee"):
        # Changement de piles de la sonde extérieure : mise de côté par le régulateur.
        return meteo, "meteo_france"
    try:
        valeur = state.get(SONDE_EXTERIEURE)
        maj = getattr(valeur, "last_updated", None)
    except Exception:
        valeur, maj = None, None
    temperature = safe_float(valeur)
    if temperature is not None and maj is not None:
        try:
            recente = (maintenant - maj).total_seconds() / 60.0 <= SONDE_EXTERIEURE_AGE_MAX_MIN
        except Exception:
            recente = False
        coherente = meteo is None or abs(temperature - meteo) <= SONDE_EXTERIEURE_ECART_MAX
        if recente and coherente:
            return temperature, "sonde_exterieure"
    return meteo, "meteo_france"


def position_maison():
    """[latitude, longitude] de la maison, lues dans la zone « home » de HA ; None si absentes.

    Lue une fois puis gardée (la position ne change pas) ; tant qu'elle manque, elle est relue à chaque appel."""
    if "valeur" in CACHE_POSITION:
        return CACHE_POSITION["valeur"]
    attributs = safe_attr(ZONE_MAISON)
    latitude = safe_float(attributs.get("latitude"))
    longitude = safe_float(attributs.get("longitude"))
    if latitude is None or longitude is None:
        return None
    CACHE_POSITION["valeur"] = [latitude, longitude]
    return CACHE_POSITION["valeur"]


def position_soleil(moment):
    """Hauteur et azimut du soleil, en degrés (algorithme NOAA simplifié). None si la position de la maison est inconnue."""
    position = position_maison()
    if position is None:
        return None
    latitude_deg, longitude_deg = position[0], position[1]
    utc = moment.astimezone().utcoffset()
    decalage = utc.total_seconds() / 3600.0 if utc is not None else 0.0
    jour = moment.timetuple().tm_yday
    heure = moment.hour + moment.minute / 60.0 + moment.second / 3600.0 - decalage
    gamma = 2 * math.pi / 365 * (jour - 1 + (heure - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    declinaison = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
                   - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
                   - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    vraie = heure * 60 + eqtime + 4 * longitude_deg
    angle = math.radians(vraie / 4 - 180)
    latitude = math.radians(latitude_deg)
    cos_zenith = (math.sin(latitude) * math.sin(declinaison)
                  + math.cos(latitude) * math.cos(declinaison) * math.cos(angle))
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    zenith = math.acos(cos_zenith)
    hauteur = 90 - math.degrees(zenith)
    denominateur = math.sin(zenith) * math.cos(latitude)
    if abs(denominateur) < 1e-6:
        azimut = 180.0
    else:
        cos_azimut = (math.sin(declinaison) - math.sin(latitude) * cos_zenith) / denominateur
        cos_azimut = max(-1.0, min(1.0, cos_azimut))
        azimut = math.degrees(math.acos(cos_azimut))
        if math.sin(angle) > 0:
            azimut = 360 - azimut
    return hauteur, azimut


def ouverture_volet(entite, residuel=None):
    """Part du vitrage laissée découverte : 1 ouvert, `residuel` (VOLET_FERME_RESIDUEL par défaut) fermé. None si inconnu.

    Sans volet déclaré (entite None) : vitrage toujours découvert, jamais « indisponible »."""
    if entite is None:
        return 1.0
    if residuel is None:
        residuel = VOLET_FERME_RESIDUEL
    etat = safe_state(entite)
    if etat in [None, "unknown", "unavailable"]:
        return None
    position = safe_float(safe_attr(entite).get("current_position"))
    if position is not None:
        part = position / 100.0
    elif str(etat) == "open":
        part = 1.0
    elif str(etat) == "closed":
        part = 0.0
    else:
        return None
    return residuel + (1.0 - residuel) * max(0.0, min(1.0, part))


def ensoleillement(zone, moment, nuages):
    """Puissance solaire reçue par les vitrages de la zone, en kW (ciel réel approché).

    L'état des volets déclarés est pris en compte : un volet fermé ne laisse passer que sa part résiduelle de
    l'apport. Retourne None si un volet déclaré est indisponible, pour ne pas apprendre sur une donnée incertaine.
    En prévision, c'est la position réelle des volets au moment du calcul qui compte (aucune supposition).
    Position de la maison inconnue : 0 (aucun apport solaire supposé).
    """
    position = position_soleil(moment)
    if position is None:
        return 0.0
    hauteur, azimut = position
    if hauteur <= 2:
        return 0.0
    masse = 1.0 / max(0.05, math.sin(math.radians(hauteur)))
    directe = 1.1 * 0.7 ** (masse ** 0.678)
    clarte = 1.0
    if nuages is not None:
        clarte = max(0.1, 1.0 - 0.75 * nuages / 100.0)
    total = 0.0
    residuels = TRANSMISSIONS_VOLET.get(zone, [])
    for rang in range(len(ZONES[zone]["vitrages"])):
        vitrage = ZONES[zone]["vitrages"][rang]
        residuel = residuels[rang] if rang < len(residuels) else None
        ecart = abs(azimut - vitrage[1]) % 360
        if ecart > 180:
            ecart = 360 - ecart
        incidence = math.cos(math.radians(hauteur)) * math.cos(math.radians(ecart))
        if incidence <= 0:
            continue
        ouverture = ouverture_volet(vitrage[2] if len(vitrage) > 2 else None, residuel)
        if ouverture is None:
            return None
        total += vitrage[0] * directe * incidence * clarte * ouverture
    return round(total, 4)


def humidite_absolue(temperature, humidite_relative):
    """Vapeur d'eau contenue dans l'air, en g/m³ (formule de Magnus)."""
    if temperature is None or humidite_relative is None:
        return None
    pression = 6.112 * math.exp(17.67 * temperature / (temperature + 243.5))
    return pression * humidite_relative * 2.1674 / (273.15 + temperature)


def nuit_de(moment):
    """Date (AAAA-MM-JJ) de la nuit à laquelle appartient l'instant, ou None le jour."""
    if moment.hour >= NUIT_DEBUT_H:
        return moment.date().isoformat()
    if moment.hour < NUIT_FIN_H:
        return (moment - timedelta(days=1)).date().isoformat()
    return None


def moyenne_entre(points, debut, fin):
    total = 0.0
    nombre = 0
    for point in points:
        moment = parse_time(point[0])
        if moment is not None and point[1] is not None and debut <= moment <= fin:
            total += point[1]
            nombre += 1
    if nombre == 0:
        return None
    return total / nombre


def suivre_humidite(zone, m, z, temperature, humidite, maintenant):
    """Humidité absolue de la pièce et écart à la référence : nuit en cours et aération."""
    reference = as_dict(ZONES.get(REFERENCE_HUMIDITE))
    ah_zone = humidite_absolue(temperature, humidite)
    ah_reference = humidite_absolue(safe_float(safe_state(reference.get("sonde"))),
                                    safe_float(safe_state(reference.get("humidite"))))
    relatif = None
    if ah_zone is not None and ah_reference is not None:
        relatif = round(ah_zone - ah_reference, 3)
    recente = m.get("humidite_recente")
    if not isinstance(recente, list):
        recente = []
    if ah_zone is not None:
        recente.append([iso(maintenant), round(ah_zone, 3), relatif])
    garde = []
    for point in recente:
        age = minutes_depuis(point[0], maintenant)
        if age is not None and age <= 90:
            garde.append(point)
    m["humidite_recente"] = garde

    # Aération : chute d'humidité sur l'heure écoulée, en propre et par rapport à la référence.
    ancien = None
    for point in garde:
        age = minutes_depuis(point[0], maintenant)
        if age is not None and 45 <= age <= 75:
            ancien = point
            break
    if ancien is not None and ah_zone is not None and relatif is not None and ancien[2] is not None:
        if ancien[1] - ah_zone >= AERATION_BAISSE_1H and ancien[2] - relatif >= AERATION_BAISSE_1H:
            if minutes_depuis(m.get("aeration_jusqua"), maintenant) is None or minutes_depuis(m.get("aeration_jusqua"), maintenant) >= 0:
                z["aerations_detectees"] = int(z.get("aerations_detectees", 0)) + 1
            m["aeration_jusqua"] = iso(maintenant + timedelta(minutes=AERATION_EXCLUSION_MIN))

    # Nuit : l'écart d'humidité est relevé pour classer la nuit le matin.
    nuit = nuit_de(maintenant)
    en_cours = as_dict(m.get("nuit_en_cours"))
    if en_cours.get("date") is not None and en_cours.get("date") != nuit:
        cloturer_nuit(zone, m, z, maintenant)
        en_cours = {}
    if nuit is not None:
        if en_cours.get("date") != nuit:
            veille = maintenant if maintenant.hour >= NUIT_DEBUT_H else maintenant - timedelta(days=1)
            debut = veille.replace(hour=NUIT_DEBUT_H, minute=0, second=0, microsecond=0)
            en_cours = {"date": nuit, "debut": iso(debut), "humidite": [], "mesures": []}
        if relatif is not None:
            en_cours["humidite"].append([iso(maintenant), relatif])
        m["nuit_en_cours"] = en_cours


def aeration_en_cours(m, maintenant):
    reste = minutes_depuis(m.get("aeration_jusqua"), maintenant)
    return reste is not None and reste < 0


def cloturer_nuit(zone, m, z, maintenant):
    """Classe la nuit écoulée (occupée ou non) et répartit ses mesures de pertes."""
    nuit = as_dict(m.get("nuit_en_cours"))
    m["nuit_en_cours"] = {}
    debut_nuit = parse_time(nuit.get("debut"))
    if debut_nuit is None:
        return
    # Fenêtres de 23 h ± 30 min et de 4 h à 6 h, comptées depuis le début de la nuit.
    soir = debut_nuit + timedelta(minutes=30)
    matin = debut_nuit + timedelta(hours=6)
    humidite = nuit.get("humidite") if isinstance(nuit.get("humidite"), list) else []
    mesures = nuit.get("mesures") if isinstance(nuit.get("mesures"), list) else []
    au_coucher = moyenne_entre(humidite, soir, soir + timedelta(hours=1))
    au_matin = moyenne_entre(humidite, matin, matin + timedelta(hours=2))
    resume = {"date": nuit.get("date"), "mesures": len(mesures)}
    if au_coucher is None or au_matin is None:
        # Humidité inconnue : on ne sait pas si la pièce était occupée, mesures écartées.
        resume["classement"] = "indeterminee"
        z["derniere_nuit"] = resume
        return
    gain = au_matin - au_coucher
    occupee = gain >= NUIT_OCCUPEE_GAIN
    resume["gain_humidite"] = round(gain, 2)
    resume["classement"] = "occupee" if occupee else "libre"
    z["derniere_nuit"] = resume
    if not mesures:
        return
    k, apports, g = coefficients(z)
    residus = 0.0
    for item in mesures:
        if not occupee:
            ajouter(m["pertes"], item[1], item[2], maintenant)
        if k is not None:
            residus += item[2] + k * item[1] - apports
    if k is None:
        return
    cle = "nuits_occupees" if occupee else "nuits_libres"
    if not isinstance(m.get(cle), dict):
        m[cle] = sommes_vides()
    ajouter(m[cle], 1.0, residus / len(mesures), maintenant)


def zone_en_chauffe(zone):
    regulateur = safe_attr(REGULATEUR)
    if regulateur.get("mode") != "REEL":
        return False
    z = as_dict(as_dict(regulateur.get("zones")).get(zone))
    if not (bool(z.get("vanne_ouverte")) and bool(regulateur.get("relais_souhaite"))):
        return False
    # Contrôle du pilotage : la vanne commandée ne suffit pas, une tête de la zone doit confirmer son
    # ouverture (sinon une zone dont la tête reste fermée serait comptée en chauffe sans eau).
    if "eau" in z:
        return z.get("eau") == "confirmee"
    return True


def zone_tete_douteuse(zone):
    """Tête de la zone qui ne suit pas sa commande, chaudière en marche : l'eau reçue par la pièce est inconnue
    (vanne commandée mais tête fermée, ou commandée fermée mais tête ouverte, ou tête signalée par le régulateur)."""
    regulateur = safe_attr(REGULATEUR)
    if regulateur.get("mode") != "REEL" or not regulateur.get("relais_souhaite"):
        return False
    z = as_dict(as_dict(regulateur.get("zones")).get(zone))
    return z.get("eau") in ["non_confirmee", "non_fermee"] or bool(z.get("anomalie_tete"))


def tete_signalee_depuis(zone, debut):
    """Heure de la dernière tête signalée par le régulateur (TETE_NE_SUIT_PAS) pour cette zone après `debut`."""
    depart = parse_time(debut)
    if depart is None:
        return None
    trouvee = None
    journal = safe_attr(REGULATEUR_MEMOIRE).get("journal")
    if not isinstance(journal, list):
        return None
    for entree in journal:
        entree = as_dict(entree)
        if entree.get("zone") != zone or entree.get("evenement") != "TETE_NE_SUIT_PAS":
            continue
        moment = parse_time(entree.get("heure"))
        if moment is not None and moment >= depart and (trouvee is None or moment > trouvee):
            trouvee = moment
    return trouvee


def zone_fenetre_ouverte(zone):
    regulateur = safe_attr(REGULATEUR)
    z = as_dict(as_dict(regulateur.get("zones")).get(zone))
    return z.get("fenetre") in ["suspecte", "ouverte"]


def mesure_ecartee(zone, temperature, minutes):
    """Raison pour laquelle le régulateur met de côté la mesure de la zone (« piles », « variation_brusque »), ou None.

    `minutes` : délai depuis le relevé précédent connu d'ici (None : seule la décision publiée compte)."""
    zr = as_dict(as_dict(safe_attr(REGULATEUR).get("zones")).get(zone))
    if zr.get("mesure_ecartee"):
        return zr.get("mesure_ecartee")
    retenue = safe_float(zr.get("temperature"))
    if (minutes is not None and minutes < SAUT_DELAI_MAX_MIN and temperature is not None and retenue is not None
            and zr.get("source_temperature") == "sonde" and abs(temperature - retenue) >= SAUT_BRUSQUE_C):
        # Relevé arrivé avant le passage du régulateur : saut non encore jugé, écarté d'office.
        return "variation_brusque"
    return None


def zone_douche(zone):
    """Douche en cours (détectée par le régulateur) : l'eau chaude chauffe la pièce."""
    regulateur = safe_attr(REGULATEUR)
    z = as_dict(as_dict(regulateur.get("zones")).get(zone))
    return bool(z.get("douche"))


def defaut_chauffe_depuis(debut):
    """Heure du dernier défaut « chauffe sans effet » du journal du régulateur après `debut`, ou None.

    Sert seulement en commande « aucune » : sans relais à couper, la chaudière continue et le cycle en cours doit
    être écarté de l'apprentissage (avec un relais, la pause arrête la demande et le cycle se termine seul)."""
    depart = parse_time(debut)
    journal = safe_attr(REGULATEUR_MEMOIRE).get("journal")
    if depart is None or not isinstance(journal, list):
        return None
    trouvee = None
    for entree in journal:
        entree = as_dict(entree)
        if entree.get("evenement") != "CHAUFFE_SANS_EFFET":
            continue
        moment = parse_time(entree.get("heure"))
        if moment is not None and moment >= depart and (trouvee is None or moment > trouvee):
            trouvee = moment
    return trouvee


def apprentissage_autorise(maintenant):
    if safe_state(LEARNING_ENABLE) != "on":
        return False, "apprentissage_desactive"
    if safe_state(PERTURBATION) == "on":
        return False, "perturbation_manuelle"
    garde = safe_attr(LEARNING_GUARD)
    fin = parse_time(garde.get("cooldown_until"))
    if fin is not None and maintenant < fin:
        return False, "stabilisation"
    return True, "ok"


# ============================================================
# REGRESSION PONDEREE AVEC OUBLI
# ============================================================

def sommes_vides():
    return {"n": 0.0, "sx": 0.0, "sy": 0.0, "sxx": 0.0, "sxy": 0.0, "syy": 0.0, "maj": None}


def vieillir(sommes, maintenant):
    precedent = parse_time(sommes.get("maj"))
    if precedent is None:
        return sommes
    jours = (maintenant - precedent).total_seconds() / 86400.0
    if jours <= 0:
        return sommes
    facteur = 0.5 ** (jours / DEMI_VIE_JOURS)
    for cle in ["n", "sx", "sy", "sxx", "sxy", "syy"]:
        sommes[cle] = sommes.get(cle, 0.0) * facteur
    return sommes


def ajouter(sommes, x, y, maintenant):
    vieillir(sommes, maintenant)
    sommes["n"] = sommes.get("n", 0.0) + 1.0
    sommes["sx"] = sommes.get("sx", 0.0) + x
    sommes["sy"] = sommes.get("sy", 0.0) + y
    sommes["sxx"] = sommes.get("sxx", 0.0) + x * x
    sommes["sxy"] = sommes.get("sxy", 0.0) + x * y
    sommes["syy"] = sommes.get("syy", 0.0) + y * y
    sommes["maj"] = iso(maintenant)
    return sommes


def lisser(zone_modele, cle, valeur):
    """Moyenne exponentielle publiée dès la première observation."""
    precedent = safe_float(zone_modele.get(cle))
    if precedent is None:
        zone_modele[cle] = round(valeur, 2)
    else:
        zone_modele[cle] = round((1 - INERTIE_ALPHA) * precedent + INERTIE_ALPHA * valeur, 2)
    compte = zone_modele.get(cle + "_n", 0)
    if not isinstance(compte, int):
        compte = 0
    zone_modele[cle + "_n"] = compte + 1
    return zone_modele[cle]


def resoudre(sommes):
    """Retourne pente, ordonnée, r², n effectif."""
    n = sommes.get("n", 0.0)
    if n < 5:
        return None
    sx, sy = sommes["sx"], sommes["sy"]
    variance_x = sommes["sxx"] - sx * sx / n
    if variance_x <= 1e-9:
        return None
    covariance = sommes["sxy"] - sx * sy / n
    pente = covariance / variance_x
    ordonnee = (sy - pente * sx) / n
    variance_y = sommes["syy"] - sy * sy / n
    r2 = 0.0
    if variance_y > 1e-9:
        r2 = max(0.0, min(1.0, covariance * covariance / (variance_x * variance_y)))
    return pente, ordonnee, r2, n


# ============================================================
# TRAITEMENT D'UNE NOUVELLE MESURE
# ============================================================

def modele_zone(modele, zone):
    zones = modele.get("zones")
    if not isinstance(zones, dict):
        zones = {}
        modele["zones"] = zones
    z = zones.get(zone)
    if not isinstance(z, dict):
        z = {}
        zones[zone] = z
    return z


def memoire_zone(memoire, zone):
    zones = memoire.get("zones")
    if not isinstance(zones, dict):
        zones = {}
        memoire["zones"] = zones
    z = zones.get(zone)
    if not isinstance(z, dict):
        z = {"pertes": sommes_vides(), "solaire": sommes_vides(), "chauffe": sommes_vides()}
        zones[zone] = z
    for cle in ["pertes", "solaire", "chauffe"]:
        if not isinstance(z.get(cle), dict):
            z[cle] = sommes_vides()
    return z


def coefficients(z):
    """k, apports internes et g déjà appris pour cette zone."""
    k = safe_float(z.get("k"))
    apports = safe_float(z.get("apports_internes"))
    g = safe_float(z.get("g_solaire"))
    return k, apports if apports is not None else 0.0, g


def commencer_derive(m, z):
    """Arrêt de la chauffe : la mesure de la dérive commence (publiée pour le régulateur)."""
    m["derive_max"] = 0.0
    m["derive_pic"] = m.get("fin_chauffe")
    m["derive_soleil"] = 0.0
    m["derive_soleil_pic"] = 0.0
    # Chauffe pendant laquelle une tête n'a pas suivi sa commande (relevés écartés, température d'arrêt d'avant
    # l'anomalie) : la dérive qui suit n'est pas enregistrée.
    m["derive_perturbee"] = "tete_ne_suit_pas" if m.get("chauffe_douteuse") else None
    m["chauffe_douteuse"] = False
    z["derive_en_cours_depuis"] = m.get("fin_chauffe")


def perturber_cycle(m):
    """Perturbation pendant une chauffe (fenêtre, douche, vapeur, aération) : le minimum et la vitesse du cycle en cours
 ne sont pas enregistrés. La mesure étant sautée, ces relevés ne passent pas par le suivi du minimum."""
    if m.get("chauffe_en_cours"):
        m["cycle_perturbe"] = True


def cycle_chauffe_perturbe(m):
    return bool(m.get("reaction_perturbee") or m.get("remontee_perturbee") or m.get("cycle_perturbe")
                or m.get("chauffe_douteuse"))


def suivre_minimum_chauffe(m, z, temperature, ensoleille, maintenant):
    """suit le minimum de la pièce depuis le début de la chauffe et confirme la remontée quand la
    pièce dépasse ce minimum de REACTION_HAUSSE_C. Le retard (début de la chauffe -> minimum) est alors enregistré
    sous de nouvelles clés (retard_remontee_*), sans toucher à l'ancien retard."""
    if ensoleille:
        m["chauffe_soleil"] = True
    if m.get("remontee_vue"):
        return
    minimum = safe_float(m.get("min_chauffe"))
    if minimum is None:
        return          # chauffe commencée avant cette version : pas de suivi du minimum
    if ensoleille or m.get("reaction_perturbee"):
        m["remontee_perturbee"] = True
    if temperature <= minimum:
        m["min_chauffe"] = temperature
        m["min_chauffe_a"] = iso(maintenant)
        return
    if temperature < minimum + REACTION_HAUSSE_C - 0.0001:
        return
    m["remontee_vue"] = True
    instant_minimum = parse_time(m.get("min_chauffe_a"))
    retard = minutes_depuis(m.get("debut_chauffe"), instant_minimum) if instant_minimum is not None else None
    if retard is None or retard < 0 or cycle_chauffe_perturbe(m):
        return
    retard = min(retard, RETARD_REMONTEE_MAX_MIN)
    lisser(z, "retard_remontee_min", retard)
    if m.get("depart_froid"):
        lisser(z, "retard_remontee_froide_min", retard)
    else:
        lisser(z, "retard_remontee_tiede_min", retard)


def conclure_cycle_chauffe(m, z):
    """Arrêt de la chauffe : vitesse du cycle = (température à l'arrêt - minimum) / durée entre le
    minimum et l'arrêt. Enregistrée seulement si la remontée est confirmée, si au moins VITESSE_CYCLE_DUREE_MIN min
    séparent le minimum de l'arrêt, sans soleil pendant la chauffe, ni tête douteuse, ni perturbation."""
    try:
        if not m.get("remontee_vue") or m.get("chauffe_soleil") or cycle_chauffe_perturbe(m):
            return
        minimum = safe_float(m.get("min_chauffe"))
        instant_minimum = parse_time(m.get("min_chauffe_a"))
        fin = parse_time(m.get("fin_chauffe"))
        t_fin = safe_float(m.get("temperature_fin_chauffe"))
        if minimum is None or instant_minimum is None or fin is None or t_fin is None:
            return
        minutes = (fin - instant_minimum).total_seconds() / 60.0
        if minutes < VITESSE_CYCLE_DUREE_MIN or t_fin <= minimum:
            return
        lisser(z, "vitesse_cycle", (t_fin - minimum) / (minutes / 60.0))
    finally:
        m["remontee_vue"] = False
        m["min_chauffe"] = None
        m["chauffe_soleil"] = False


def perturber_derive(m, raison):
    """Apport étranger à la dalle pendant la mesure de la dérive : elle sera écartée."""
    if m.get("derive_max") is not None and not m.get("derive_perturbee"):
        m["derive_perturbee"] = raison


def conclure_derive(m, z, issue, maintenant):
    """Fin de la mesure : enregistrée seulement si le pic est atteint sans perturbation."""
    derive = safe_float(m.get("derive_max"))
    arret = m.get("fin_chauffe")
    delai = minutes_depuis(arret, parse_time(m.get("derive_pic")) or maintenant)
    duree = minutes_depuis(m.get("debut_chauffe"), parse_time(arret) or maintenant)
    ecartee = m.get("derive_perturbee") or (None if issue == "pic" else issue)
    # Apport solaire estimé cumulé jusqu'au pic, retranché de la hausse retenue ; trop de soleil : écartée.
    soleil_pic = safe_float(m.get("derive_soleil_pic")) or 0.0
    if soleil_pic > DERIVE_SOLEIL_MAX:
        ecartee = ecartee or "soleil"
    derive_utile = derive - soleil_pic if derive is not None else None
    if derive_utile is None or derive_utile < 0:
        ecartee = ecartee or "derive_inconnue"
    if ecartee is None:
        lisser(z, "derive_apres_arret", min(round(derive_utile, 3), 3.0))
        if delai is not None:
            lisser(z, "derive_delai_pic_min", max(0.0, delai))
    # Dernière mesure publiée telle quelle pour le contrôle prévu / réalisé (cycles.md).
    z["derive_derniere"] = {
        "arret": arret,
        "temperature_arret": m.get("temperature_arret"),
        "derive": derive,
        "derive_soleil": round(soleil_pic, 3),
        "pic": m.get("derive_pic"),
        "delai_pic_min": round(delai) if delai is not None else None,
        "duree_chauffe_min": round(duree) if duree is not None else None,
        "fin_mesure": iso(maintenant),
        "enregistree": ecartee is None,
        "ecartee": ecartee,
    }
    m["derive_max"] = None
    m["derive_pic"] = None
    m["derive_perturbee"] = None
    m["derive_soleil"] = None
    m["derive_soleil_pic"] = None
    z["derive_en_cours_depuis"] = None


def controler_montee_derive(m, temperature, valeur_precedente, minutes, maintenant):
    """Montée trop rapide pour la dalle pendant la mesure de la dérive : mesure écartée."""
    if m.get("derive_max") is None:
        return
    if valeur_precedente is not None and minutes is not None and minutes > 0:
        hausse = temperature - valeur_precedente
        if hausse >= DERIVE_SAUT_MIN and hausse / (minutes / 60.0) > DERIVE_VITESSE_MAX:
            perturber_derive(m, "montee_rapide")
    depart = safe_float(m.get("temperature_arret"))
    ecoule = minutes_depuis(m.get("fin_chauffe"), maintenant)
    if depart is None or ecoule is None:
        return
    # Depuis l'arrêt, jusqu'à ce relevé et jusqu'au précédent (relevé rapproché non exploité).
    points = [(temperature, ecoule)]
    if valeur_precedente is not None and minutes is not None:
        points.append((valeur_precedente, ecoule - minutes))
    for valeur, duree in points:
        hausse = valeur - depart
        if duree > 0 and hausse >= DERIVE_SAUT_MIN and hausse / (duree / 60.0) > DERIVE_VITESSE_MAX:
            perturber_derive(m, "montee_rapide")


def suivre_derive(m, z, temperature, maintenant, relance=False):
    """Suit la dérive après arrêt jusqu'au pic. Renvoie True tant que la mesure continue."""
    if m.get("derive_max") is None:
        return False
    depart = safe_float(m.get("temperature_arret"))
    ecoule = minutes_depuis(m.get("fin_chauffe"), maintenant)
    if depart is None or ecoule is None:
        conclure_derive(m, z, "arret_inconnu", maintenant)
        return False
    maximum = safe_float(m.get("derive_max"))
    if maximum is None:
        maximum = 0.0
    derive = temperature - depart
    if derive > maximum + 0.001:
        maximum = derive
        m["derive_max"] = round(derive, 3)
        m["derive_pic"] = iso(maintenant)
        # Apport solaire estimé cumulé jusqu'à ce pic.
        m["derive_soleil_pic"] = m.get("derive_soleil") or 0.0
    # Mesure commencée sans heure de pic mémorisée : on part de l'arrêt.
    sans_nouveau_maximum = minutes_depuis(m.get("derive_pic") or m.get("fin_chauffe"), maintenant)
    if (derive <= maximum - DERIVE_BAISSE_PIC + 0.001
            or (sans_nouveau_maximum is not None and sans_nouveau_maximum >= DERIVE_PLATEAU_MIN)):
        conclure_derive(m, z, "pic", maintenant)
        return False
    if relance:
        # Nouvelle chauffe avant le pic : la dérive de la précédente n'est pas mesurable.
        conclure_derive(m, z, "relance_avant_pic", maintenant)
        return False
    if ecoule >= DERIVE_MESURE_MAX_MIN:
        conclure_derive(m, z, "pic_non_atteint", maintenant)
        return False
    if not z.get("derive_en_cours_depuis"):
        # Mesure commencée avant la publication (version précédente) : le régulateur doit la voir.
        z["derive_en_cours_depuis"] = m.get("fin_chauffe")
    return True


def traiter_mesure(zone, temperature, maintenant, memoire, modele, journal):
    m = memoire_zone(memoire, zone)
    precedent = as_dict(m.get("derniere_mesure"))
    valeur_precedente = safe_float(precedent.get("temperature"))
    minutes = minutes_depuis(precedent.get("horodatage"), maintenant)
    ecartee = mesure_ecartee(zone, temperature, minutes)
    if ecartee is not None:
        # Mesure mise de côté par le régulateur : ni pertes, ni soleil, ni chauffe, ni dérive. Pour les piles, les
        # points des PILES_AVANT_MIN minutes avant l'appui sont déjà entrés dans les sommes : le cycle de chauffe et la
        # mesure de dérive en cours sont écartés, et la série repart d'une première mesure.
        if ecartee == "piles":
            perturber_derive(m, "piles")
            if m.get("chauffe_en_cours"):
                m["reaction_perturbee"] = True
                perturber_cycle(m)
            m["derniere_mesure"] = {}
        return ecartee
    m["derniere_mesure"] = {"temperature": temperature, "horodatage": iso(maintenant)}

    # Vapeur d'eau (cuisson, douche, linge) : relevé systématique, pour que la
    # série reste continue même quand la mesure de température est écartée.
    humidite = safe_float(safe_state(ZONES[zone].get("humidite")))
    precedente = as_dict(m.get("derniere_humidite"))
    humidite_precedente = safe_float(precedente.get("valeur"))
    minutes_humidite = minutes_depuis(precedente.get("horodatage"), maintenant)
    vapeur_rapide = False
    if humidite is not None:
        m["derniere_humidite"] = {"valeur": humidite, "horodatage": iso(maintenant)}
        if (humidite_precedente is not None and minutes_humidite is not None
                and 2.0 <= minutes_humidite <= 90.0):
            if (humidite - humidite_precedente) / (minutes_humidite / 60.0) > HUMIDITE_RAPIDE:
                vapeur_rapide = True
    nuit_suivie = bool(ZONES[zone].get("occupation_nuit"))
    if nuit_suivie:
        suivre_humidite(zone, m, modele_zone(modele, zone), temperature, humidite, maintenant)

    # Arrêt de la chauffe : la mesure de la dérive commence dès le relevé qui suit, même trop
    # rapproché pour être exploité (pendant une cuisson, la sonde envoie un relevé toutes les 2 min).
    if m.get("chauffe_en_cours") and not zone_en_chauffe(zone):
        m["chauffe_en_cours"] = False
        m["temperature_arret"] = m.get("temperature_fin_chauffe", valeur_precedente)
        conclure_cycle_chauffe(m, modele_zone(modele, zone))
        commencer_derive(m, modele_zone(modele, zone))
    controler_montee_derive(m, temperature, valeur_precedente, minutes, maintenant)

    if valeur_precedente is None or minutes is None:
        return "premiere_mesure"
    if minutes < INTERVALLE_MIN or minutes > INTERVALLE_MAX:
        return "intervalle_hors_plage"

    vitesse = (temperature - valeur_precedente) / (minutes / 60.0)
    if abs(vitesse) > VITESSE_MAX:
        return "vitesse_aberrante"

    autorise, raison = apprentissage_autorise(maintenant)
    if not autorise:
        return raison

    if position_maison() is None:
        # Sans position de la maison, l'apport solaire est inconnu (compté 0) : séparer pertes et soleil est impossible.
        return "position_inconnue"

    if vapeur_rapide:
        perturber_derive(m, "humidite_rapide")
        perturber_cycle(m)
        return "humidite_rapide"
    if nuit_suivie and aeration_en_cours(m, maintenant):
        perturber_derive(m, "aeration")
        perturber_cycle(m)
        return "aeration"
    if zone_douche(zone):
        # Pendant la douche et jusqu'au retour de l'humidité : ni pertes, ni soleil, ni chauffe.
        m["derniere_douche"] = iso(maintenant)
        perturber_derive(m, "douche")
        perturber_cycle(m)
        return "douche"
    if zone_fenetre_ouverte(zone):
        perturber_derive(m, "fenetre_ouverte")
        perturber_cycle(m)
        return "fenetre_ouverte"
    if zone_tete_douteuse(zone):
        # Contrôle du pilotage : tête qui ne suit pas sa commande, chaudière en marche : ni chauffe, ni pertes.
        perturber_derive(m, "tete_ne_suit_pas")
        if m.get("chauffe_en_cours"):
            m["chauffe_douteuse"] = True
        return "tete_ne_suit_pas"

    milieu = maintenant - timedelta(minutes=minutes / 2.0)
    exterieur, _ = temperature_exterieure(maintenant)
    if exterieur is None:
        return "exterieur_indisponible"
    ecart = (temperature + valeur_precedente) / 2.0 - exterieur

    en_chauffe = zone_en_chauffe(zone)
    fin_chauffe = minutes_depuis(m.get("fin_chauffe"), maintenant)
    z = modele_zone(modele, zone)

    if en_chauffe:
        if not m.get("chauffe_en_cours"):
            # Dérive de la chauffe précédente encore suivie : ce relevé (le plancher n'a pas
            # encore réagi) peut confirmer le pic ; sinon la mesure est écartée.
            suivre_derive(m, z, temperature, maintenant, relance=True)
            # Début de chauffe : l'instant de référence est l'enclenchement du
            # relais s'il est connu, sinon le début de l'intervalle mesuré.
            inactif = minutes_depuis(m.get("fin_chauffe"), maintenant)
            m["depart_froid"] = inactif is None or inactif > DALLE_FROIDE_MIN
            m["chauffe_en_cours"] = True
            depart = parse_time(safe_attr(REGULATEUR).get("relais_depuis"))
            # Relais déjà en marche pour une autre zone : l'eau chaude n'arrive dans cette zone
            # qu'à l'ouverture de sa vanne. Compter depuis le relais gonflerait le retard
            # (préchauffes lancées trop tôt).
            vanne = as_dict(as_dict(safe_attr(REGULATEUR_MEMOIRE).get("vannes")).get(zone))
            ouverture = parse_time(vanne.get("depuis")) if vanne.get("ouverte") else None
            if depart is not None and ouverture is not None and depart < ouverture <= maintenant:
                depart = ouverture
            # Tête qui a confirmé son ouverture plus tard que la commande : l'eau n'arrive qu'à la confirmation.
            zone_regulateur = as_dict(as_dict(safe_attr(REGULATEUR).get("zones")).get(zone))
            eau = parse_time(zone_regulateur.get("eau_depuis"))
            if depart is not None and eau is not None and depart < eau <= maintenant:
                depart = eau
            if depart is None or (maintenant - depart).total_seconds() > 6 * 3600:
                depart = maintenant - timedelta(minutes=minutes)
            m["debut_chauffe"] = iso(depart)
            m["temperature_debut_chauffe"] = valeur_precedente
            m["reaction_vue"] = False
            m["reaction_perturbee"] = False
            m["chauffe_douteuse"] = False
            # Suivi du minimum de la chauffe (départ = température au début de la chauffe).
            m["min_chauffe"] = valeur_precedente
            m["min_chauffe_a"] = m["debut_chauffe"]
            m["remontee_vue"] = False
            m["remontee_perturbee"] = False
            m["cycle_perturbe"] = False
            m["chauffe_soleil"] = False
        signalee = tete_signalee_depuis(zone, m.get("debut_chauffe"))
        if signalee is not None and m.get("tete_signalee_vue") != iso(signalee):
            # Tête signalée par le régulateur pendant cette chauffe (zone comptée en chauffe sans eau,
            # « réaction » vue tête fermée) : la réaction de la dalle est guettée de nouveau, son retard non enregistré.
            m["tete_signalee_vue"] = iso(signalee)
            m["reaction_vue"] = False
            m["reaction_perturbee"] = True
        if COMMANDE == "aucune":
            # Chaudière autonome : « chauffe sans effet » ne coupe rien, la demande continue. Le cycle est perturbé.
            defaut = defaut_chauffe_depuis(m.get("debut_chauffe"))
            if defaut is not None and m.get("defaut_vu") != iso(defaut):
                m["defaut_vu"] = iso(defaut)
                m["reaction_vue"] = False
                m["reaction_perturbee"] = True
                m["chauffe_douteuse"] = True
                perturber_cycle(m)
        m["fin_chauffe"] = iso(maintenant)
        m["temperature_fin_chauffe"] = temperature
        # Soleil pendant la chauffe : la montée ne serait plus due à la seule chaudière.
        # Plutôt que de retrancher un apport solaire estimé (donnée imprécise), la
        # mesure est écartée. Volet indisponible : apport inconnu, mesure écartée aussi.
        soleil_chauffe = ensoleillement(zone, milieu, safe_float(safe_state(NUAGES)))
        ensoleille = soleil_chauffe is None or soleil_chauffe > SOLAIRE_NEGLIGEABLE
        suivre_minimum_chauffe(m, z, temperature, ensoleille, maintenant)
        if not m.get("reaction_vue"):
            if ensoleille:
                m["reaction_perturbee"] = True
            if vitesse <= VITESSE_REACTION:
                # Pendant le retard, la pièce ne monte pas encore : ce retard est
                # compté à part. L'inclure dans la vitesse ferait démarrer les
                # préchauffes trop tôt (gaz dépensé pour rien).
                return "chauffe_avant_reaction"
            # Retard du plancher : délai entre le début de chauffe et la montée.
            # Non enregistré si le soleil a pu provoquer ou masquer la montée.
            m["reaction_vue"] = True
            retard = minutes_depuis(m.get("debut_chauffe"), maintenant)
            if retard is not None and retard >= 0 and not m.get("reaction_perturbee"):
                retard = min(retard, 300.0)
                lisser(z, "retard_reponse_min", retard)
                if m.get("depart_froid"):
                    lisser(z, "retard_dalle_froide_min", retard)
                else:
                    lisser(z, "retard_dalle_tiede_min", retard)
        if ensoleille:
            return "chauffe_avec_soleil"
        if ROLES.get(zone) == "consigne":
            # Tête qui règle elle-même : près de sa consigne elle s'entrouvre et la montée ne représente plus la
            # vitesse de la chauffe. Cible inconnue : rien n'est supposé, la mesure est mise de côté.
            cible = safe_float(as_dict(as_dict(safe_attr(REGULATEUR).get("zones")).get(zone)).get("cible_optimisee"))
            if cible is None or cible - valeur_precedente < ECART_VITESSE_CONSIGNE_C:
                return "chauffe_tete_regule"
        ajouter(m["chauffe"], ecart, vitesse, maintenant)
        z["chauffe_n"] = round(m["chauffe"]["n"], 1)
        return "chauffe"

    if m.get("chauffe_en_cours"):
        # Fin de chauffe : on mesure la dérive que la dalle va encore produire, jusqu'au pic.
        m["chauffe_en_cours"] = False
        m["temperature_arret"] = m.get("temperature_fin_chauffe", valeur_precedente)
        conclure_cycle_chauffe(m, z)
        commencer_derive(m, z)

    if m.get("derive_max") is not None:
        # Soleil pendant la mesure. Zone sans gain solaire appris (petites fenêtres) : le soleil ne
        # perturbe plus la mesure. Zone avec gain appris : l'apport estimé (g x ensoleillement x durée du relevé, en °C)
        # est cumulé, retranché au pic, et la mesure est écartée au-delà de DERIVE_SOLEIL_MAX ; apport inconnu (volet
        # indisponible) : écartée comme avant.
        gain_solaire = safe_float(z.get("g_solaire"))
        if gain_solaire is not None:
            soleil_derive = ensoleillement(zone, milieu, safe_float(safe_state(NUAGES)))
            if soleil_derive is None:
                perturber_derive(m, "soleil")
            elif soleil_derive > SOLAIRE_NEGLIGEABLE:
                m["derive_soleil"] = round((safe_float(m.get("derive_soleil")) or 0.0)
                                           + gain_solaire * soleil_derive * (minutes / 60.0), 4)
        if suivre_derive(m, z, temperature, maintenant):
            return "inertie_apres_chauffe"

    if fin_chauffe is not None and fin_chauffe < RESTITUTION_DALLE_MIN:
        return "restitution_dalle"

    soleil = ensoleillement(zone, milieu, safe_float(safe_state(NUAGES)))
    if soleil is None:
        return "volet_indisponible"
    z = modele_zone(modele, zone)
    k, apports, g = coefficients(z)

    if soleil <= SOLAIRE_NEGLIGEABLE:
        if abs(ecart) < ECART_MIN:
            return "ecart_trop_faible"
        nuit = nuit_de(milieu) if nuit_suivie else None
        if nuit is not None:
            # Mesure de nuit : classée le matin, une fois la nuit jugée occupée ou non.
            en_cours = as_dict(m.get("nuit_en_cours"))
            if en_cours.get("date") != nuit:
                return "nuit_deja_classee"
            en_cours["mesures"].append([iso(milieu), round(ecart, 3), round(vitesse, 4)])
            m["nuit_en_cours"] = en_cours
            return "pertes_nuit_en_attente"
        ajouter(m["pertes"], ecart, vitesse, maintenant)
        return "pertes"

    if k is None:
        return "solaire_en_attente_de_k"
    residu = vitesse + k * ecart - apports
    ajouter(m["solaire"], soleil, residu, maintenant)
    return "solaire"


def recalculer(zone, memoire, modele, maintenant):
    m = memoire_zone(memoire, zone)
    z = modele_zone(modele, zone)

    pertes = resoudre(m["pertes"])
    if pertes is not None and pertes[3] >= N_MIN_PERTES:
        k = -pertes[0]
        if K_MIN <= k <= K_MAX:
            z["k"] = round(k, 5)
            z["constante_temps_h"] = round(1.0 / k, 1)
            z["apports_internes"] = round(pertes[1], 4)
            z["k_r2"] = round(pertes[2], 3)
            z["k_n"] = round(pertes[3], 1)
            z["k_source"] = "mesure"
        else:
            z["k_rejete"] = round(k, 5)

    # Gain solaire : l'analyse est publiée pour toutes les pièces, même aux petites
    # fenêtres (chambres, salle de bain) où le signal est faible. Le régulateur ne
    # lit que g_solaire, publié quand l'estimation est statistiquement significative :
    # sur quelques mesures, une petite fenêtre donne des pentes absurdes (3 à 4,7).
    z["g_analyse_n"] = round(safe_float(m["solaire"].get("n")) or 0.0, 1)
    solaire = resoudre(m["solaire"])
    if solaire is not None:
        significativite = math.sqrt(solaire[2] * max(0.0, solaire[3] - 2.0) / max(1e-9, 1.0 - solaire[2]))
        z["g_analyse"] = round(solaire[0], 4)
        z["g_analyse_r2"] = round(solaire[2], 3)
        z["g_analyse_t"] = round(significativite, 1)
        if (ZONES[zone].get("g_transmis", True) and solaire[3] >= 30 and solaire[0] > 0
                and significativite >= G_SIGNIFICATIVITE_MIN):
            z["g_solaire"] = round(solaire[0], 4)
            z["g_r2"] = round(solaire[2], 3)
            z["g_n"] = round(solaire[3], 1)
    if not ZONES[zone].get("g_transmis", True):
        for cle in ["g_solaire", "g_r2", "g_n", "g_source"]:
            if cle in z:
                del z[cle]

    if ZONES[zone].get("occupation_nuit"):
        # Apport des occupants : écart moyen à la loi de pertes, nuits occupées moins
        # nuits libres (l'imprécision de la loi s'annule dans la différence).
        occupees = as_dict(m.get("nuits_occupees"))
        libres = as_dict(m.get("nuits_libres"))
        n_occupees = safe_float(occupees.get("n")) or 0.0
        n_libres = safe_float(libres.get("n")) or 0.0
        z["nuits_occupees_n"] = round(n_occupees, 1)
        z["nuits_libres_n"] = round(n_libres, 1)
        if n_occupees >= N_MIN_NUITS and n_libres >= N_MIN_NUITS:
            z["apport_occupants"] = round(occupees["sy"] / n_occupees - libres["sy"] / n_libres, 3)

    sommes_chauffe = m["chauffe"]
    nombre = safe_float(sommes_chauffe.get("n")) or 0.0
    if nombre >= 3:
        # Vitesse moyenne de montée : robuste dès les premières mesures.
        z["chauffe_n"] = round(nombre, 1)
        z["chauffe_vitesse_moyenne"] = round(sommes_chauffe["sy"] / nombre, 3)
        variance_ecart = sommes_chauffe["sxx"] - sommes_chauffe["sx"] ** 2 / nombre
        chauffe = resoudre(sommes_chauffe)
        # La dépendance à l'écart intérieur/extérieur n'a de sens que si cet
        # écart a réellement varié, et avec assez d'observations.
        if chauffe is not None and nombre >= 40 and variance_ecart / nombre > 1.0:
            z["chauffe_pente_ecart"] = round(chauffe[0], 4)
            z["chauffe_vitesse_a_ecart_nul"] = round(chauffe[1], 3)
            z["chauffe_r2"] = round(chauffe[2], 3)
    z["maj"] = iso(maintenant)


# ============================================================
# PREDICTION ET CONFIANCE
# ============================================================

def prevision_exterieure(horizon_h):
    snapshot = safe_attr(SNAPSHOT)
    for horizon in [1, 2, 3, 6, 12, 24]:
        if horizon >= horizon_h:
            valeur = safe_float(snapshot.get("meteo_prevision_" + str(horizon) + "h_temperature"))
            if valeur is not None:
                return valeur
    return None


def prevision_nuages(horizon_h):
    snapshot = safe_attr(SNAPSHOT)
    for horizon in [1, 2, 3, 6, 12, 24]:
        if horizon >= horizon_h:
            valeur = safe_float(snapshot.get("meteo_prevision_" + str(horizon) + "h_nuages"))
            if valeur is not None:
                return valeur
    return safe_float(safe_state(NUAGES))


def nebulosite_horaire(maintenant):
    """Nébulosité prévue heure par heure : [(heures depuis maintenant, %)].

    Une prévision solaire qui appliquerait la couverture nuageuse du moment à
    toute la journée à venir (Météo-France ne la fournit pas heure par heure)
    ferait prévoir, après une nuit couverte, un lendemain sans soleil.
    """
    resultat = []
    prevision = safe_attr(PREVISIONS_METEO).get("forecast")
    if not isinstance(prevision, list):
        return resultat
    for item in prevision:
        if not isinstance(item, dict):
            continue
        valeur = safe_float(item.get("cloud_coverage"))
        moment = parse_time(item.get("datetime"))
        if valeur is None or moment is None:
            continue
        heures = (moment - maintenant).total_seconds() / 3600.0
        if -1.0 <= heures <= 48.0:
            resultat.append([heures, valeur])
    return resultat


def nuages_a(serie, heures):
    """Nébulosité prévue pour l'échéance, ou None si aucune donnée.

    Heure prévue la plus proche (à 1 h 30 près). À défaut, la couverture observée
    n'est reprise que pour l'heure qui vient ; au-delà, rien n'est supposé.
    """
    meilleur = None
    ecart_min = None
    for point in serie:
        ecart = abs(point[0] - heures)
        if ecart_min is None or ecart < ecart_min:
            ecart_min = ecart
            meilleur = point[1]
    if meilleur is not None and ecart_min <= 1.5:
        return meilleur
    if heures <= NUAGES_OBSERVES_VALIDES_H:
        return safe_float(safe_state(NUAGES))
    return None


def simuler(zone, temperature, maintenant, horizon_h, modele):
    """Température prévue sans chauffe, pas à pas."""
    z = modele_zone(modele, zone)
    k, apports, g = coefficients(z)
    if k is None:
        return None
    exterieur_actuel, _ = temperature_exterieure(maintenant)
    exterieur_futur = prevision_exterieure(horizon_h)
    if exterieur_actuel is None:
        return None
    if exterieur_futur is None:
        exterieur_futur = exterieur_actuel
    serie_nuages = nebulosite_horaire(maintenant) if g is not None else []
    pas = PAS_SIMULATION_MIN / 60.0
    etapes = int(horizon_h / pas)
    valeur = temperature
    for etape in range(etapes):
        avancement = (etape + 0.5) / max(1, etapes)
        exterieur = exterieur_actuel + (exterieur_futur - exterieur_actuel) * avancement
        moment = maintenant + timedelta(hours=pas * (etape + 0.5))
        apport_solaire = 0.0
        if g is not None:
            # Volets dans leur position réelle ; sans nébulosité prévue, aucun apport.
            nuages = nuages_a(serie_nuages, pas * (etape + 0.5))
            recu = ensoleillement(zone, moment, nuages) if nuages is not None else None
            if recu is not None:
                apport_solaire = g * recu
        valeur += pas * (-k * (valeur - exterieur) + apports + apport_solaire)
    return round(valeur, 2)


def publier_prevision_solaire(maintenant):
    """Publie l'ensoleillement attendu par zone, pour que le régulateur anticipe.

    Volets dans leur position réelle au moment du calcul. Un volet indisponible,
    ou une heure sans nébulosité prévue, donne 0 : le régulateur ne parie alors
    sur aucun apport solaire (il chauffe comme s'il n'y avait pas de soleil).
    """
    pas = SOLAIRE_PAS_MIN / 60.0
    etapes = int(SOLAIRE_HORIZON_H / pas)
    # Nébulosité calculée une fois par pas, commune à toutes les zones.
    serie_nuages = nebulosite_horaire(maintenant)
    nuages_par_pas = []
    sans_nebulosite = 0
    for etape in range(etapes):
        valeur = nuages_a(serie_nuages, pas * etape)
        if valeur is None:
            sans_nebulosite += 1
        nuages_par_pas.append(valeur)
    zones = {}
    for zone in ZONES:
        serie = []
        for etape in range(etapes):
            recu = None
            if nuages_par_pas[etape] is not None:
                recu = ensoleillement(zone, maintenant + timedelta(hours=pas * etape), nuages_par_pas[etape])
            serie.append(0.0 if recu is None else recu)
        zones[zone] = serie
    state.set(SOLAIRE, iso(maintenant), new_attributes={
        "version": 2,
        "updated_at": iso(maintenant),
        "pas_minutes": SOLAIRE_PAS_MIN,
        "horizon_heures": SOLAIRE_HORIZON_H,
        "pas_sans_nebulosite": sans_nebulosite,
        "zones": zones,
        "position_inconnue": position_maison() is None,
        "empreinte_fiche": EMPREINTE_FICHE,
        "note": "kW reçus par les vitrages, volets dans leur position réelle. Sans nébulosité prévue ou sans position de la maison : 0.",
    })


def signature_volets(zone):
    """Position des volets de la zone : une prévision n'est jugée que si elle n'a pas bougé."""
    morceaux = []
    for vitrage in ZONES[zone]["vitrages"]:
        if len(vitrage) > 2 and vitrage[2] is not None:
            ouverture = ouverture_volet(vitrage[2])
            morceaux.append("?" if ouverture is None else str(round(ouverture, 2)))
    return "|".join(morceaux)


def enregistrer_predictions(memoire, modele, maintenant):
    attentes = memoire.get("predictions")
    if not isinstance(attentes, list):
        attentes = []
    for zone, config in ZONES.items():
        temperature = safe_float(safe_state(config["sonde"]))
        if temperature is None:
            continue
        # La prévision suppose « sans chauffe » : inutile de la juger si la zone
        # chauffe ou si la dalle restitue encore une chauffe récente.
        fin = minutes_depuis(memoire_zone(memoire, zone).get("fin_chauffe"), maintenant)
        if zone_en_chauffe(zone) or (fin is not None and fin < RESTITUTION_DALLE_MIN):
            continue
        for horizon in HORIZONS_H:
            valeur = simuler(zone, temperature, maintenant, horizon, modele)
            if valeur is None:
                continue
            attentes.append({"zone": zone, "horizon": horizon, "echeance": iso(maintenant + timedelta(hours=horizon)),
                             "prevu": valeur, "depart": temperature, "volets": signature_volets(zone)})
    memoire["predictions"] = attentes[-120:]


def evaluer_predictions(memoire, modele, maintenant):
    attentes = memoire.get("predictions")
    if not isinstance(attentes, list):
        return
    restantes = []
    for attente in attentes:
        echeance = parse_time(attente.get("echeance"))
        if echeance is None:
            continue
        if maintenant < echeance:
            restantes.append(attente)
            continue
        if (maintenant - echeance).total_seconds() > 1800:
            continue
        zone = attente.get("zone")
        if zone not in ZONES:
            continue
        reelle = safe_float(safe_state(ZONES[zone]["sonde"]))
        if reelle is None or mesure_ecartee(zone, reelle, None) is not None:
            continue
        # Un volet de la zone a bougé pendant l'horizon (souvent par le pilotage
        # automatique) : la prévision supposait l'inverse, on ne la juge pas.
        if attente.get("volets") is not None and attente.get("volets") != signature_volets(zone):
            z = modele_zone(modele, zone)
            z["evaluations_ecartees_volets"] = int(z.get("evaluations_ecartees_volets", 0)) + 1
            continue
        # La zone a chauffé pendant l'horizon : la prévision « sans chauffe » ne
        # s'appliquait plus.
        fin = parse_time(memoire_zone(memoire, zone).get("fin_chauffe"))
        emise = echeance - timedelta(hours=safe_float(attente.get("horizon")) or 0.0)
        if fin is not None and fin >= emise:
            z = modele_zone(modele, zone)
            z["evaluations_ecartees_chauffe"] = int(z.get("evaluations_ecartees_chauffe", 0)) + 1
            continue
        # Douche pendant l'horizon : l'eau chaude a réchauffé la pièce, prévision non jugée.
        douche = parse_time(memoire_zone(memoire, zone).get("derniere_douche"))
        if douche is not None and douche >= emise:
            z = modele_zone(modele, zone)
            z["evaluations_ecartees_douche"] = int(z.get("evaluations_ecartees_douche", 0)) + 1
            continue
        erreur = abs(reelle - safe_float(attente.get("prevu")))
        z = modele_zone(modele, zone)
        cle = "erreur_%sh" % int(attente.get("horizon"))
        precedente = safe_float(z.get(cle))
        z[cle] = round(erreur if precedente is None else (1 - ERREUR_ALPHA) * precedente + ERREUR_ALPHA * erreur, 3)
        z[cle + "_n"] = int(z.get(cle + "_n", 0)) + 1
    memoire["predictions"] = restantes


def confiance(z):
    """Confiance fondée sur l'erreur de prédiction réelle et la quantité de données."""
    erreur = safe_float(z.get("erreur_1h"))
    n = safe_float(z.get("k_n"))
    if z.get("k") is None or n is None:
        return 0.0
    donnees = min(1.0, n / 200.0)
    if erreur is None:
        return round(30.0 * donnees, 1)
    qualite = max(0.0, 1.0 - erreur / ERREUR_CIBLE)
    return round(100.0 * donnees * qualite, 1)


# ============================================================
# ECART TETE / PIECE (tetes en role « consigne »)
# ============================================================

def mediane(valeurs):
    """Médiane d'une liste non vide de nombres (moyenne des deux valeurs centrales si le nombre est pair)."""
    tri = sorted(valeurs)
    n = len(tri)
    if n % 2 == 1:
        return tri[n // 2]
    return (tri[n // 2 - 1] + tri[n // 2]) / 2.0


def tete_joignable_pour_ecart(tete):
    """Tête joignable avec une température mesurée numérique (sinon aucun échantillon)."""
    etat = safe_state(tete)
    if etat is None or str(etat) in ["unavailable", "unknown", "none", "None", ""]:
        return None
    return safe_float(safe_attr(tete).get("current_temperature"))


def sonde_deportee_active(tete, maintenant):
    """Vrai si la tête reçoit la température de la pièce (elle ne régule alors plus sur sa propre mesure) : sonde
    déclarée, choix « externe » (ou pas d'entité de choix) et dernier envoi de moins de 2 renouvellements.
    Un choix illisible (indisponible) compte comme actif : dans le doute, rien n'est appris ni appliqué."""
    info = SONDES_DEPORTEES.get(tete)
    if info is None:
        return False
    suivi = as_dict(as_dict(safe_attr(REGULATEUR_MEMOIRE).get("sondes_deportees")).get(tete))
    if suivi.get("secours"):
        return False       # secours « interne » décidé par le régulateur : la tête règle sur sa propre mesure
    ecoule = minutes_depuis(suivi.get("envoyee"), maintenant)
    if ecoule is None or ecoule >= 2.0 * SONDE_DEPORTEE_RENOUVELLEMENT_MIN:
        return False
    choix = info.get("choix")
    if choix is None:
        return True
    valeur = safe_state(choix)
    if valeur is None or str(valeur) in ["unavailable", "unknown"]:
        return True
    if str(choix).startswith("switch."):
        return str(valeur) == "on"
    return str(valeur) == info.get("externe")


def pas_consigne(tete):
    pas = safe_float(safe_attr(tete).get("target_temp_step"))
    if pas is None or pas <= 0:
        return ECART_PAS_DEFAUT_C
    return pas


def arrondir_au_pas(valeur, pas):
    return round(round(valeur / pas) * pas, 3)


def tetes_de_zone(zone):
    tetes = []
    for t in FICHE["pieces"].get(zone, {}).get("tetes", []):
        tetes.append(t["entite"])
    return tetes


def echantillon_ecart_valide(zone, tete, zr, maintenant):
    """Écart (tête - pièce) de ce passage, ou None si une condition de rejet s'applique."""
    if not bool(zr.get("chauffe")):
        return None
    if safe_attr(tete).get("hvac_action") != "heating":
        return None
    if sonde_deportee_active(tete, maintenant):
        return None
    mesure_tete = tete_joignable_pour_ecart(tete)
    if mesure_tete is None:
        return None
    temperature = safe_float(zr.get("temperature"))
    consigne = safe_float(as_dict(zr.get("consigne_tete")).get(tete))   # consigne envoyée à cette tête (régulateur)
    if temperature is None or consigne is None or abs(mesure_tete - consigne) > ECART_PRES_CONSIGNE_C:
        return None
    if mesure_ecartee(zone, None, None) is not None or zone_fenetre_ouverte(zone) or zone_douche(zone):
        return None
    return mesure_tete - temperature


def conclure_cycle_ecart(suivi):
    """Fin d'un cycle de chauffe : sa médiane entre dans la liste, sauf s'il compte trop peu d'échantillons."""
    echantillons = suivi.get("echantillons")
    if isinstance(echantillons, list) and len(echantillons) >= ECART_ECHANTILLONS_MIN:
        cycles = suivi.get("cycles")
        if not isinstance(cycles, list):
            cycles = []
        cycles.append(round(mediane(echantillons), 3))
        suivi["cycles"] = cycles[-ECART_CYCLES_MAX:]
    suivi["echantillons"] = []


def actualiser_ecart_applique(suivi, pas, maintenant):
    """Écart appris (médiane des derniers cycles) puis écart appliqué : borné à [0 ; ECART_MAX_C], arrondi au pas de la
    tête, variation limitée à ECART_VARIATION_JOUR_C par 24 h (première valeur posée sans limite)."""
    cycles = suivi.get("cycles") if isinstance(suivi.get("cycles"), list) else []
    if len(cycles) < ECART_CYCLES_MIN:
        suivi["appris"] = None
        return
    appris = mediane(cycles)
    suivi["appris"] = round(appris, 3)
    visee = min(ECART_MAX_C, max(0.0, appris))
    precedent = safe_float(suivi.get("applique"))
    quand = minutes_depuis(suivi.get("applique_le"), maintenant)
    if precedent is None:
        nouveau = arrondir_au_pas(visee, pas)
    elif quand is not None and quand < 24.0 * 60.0:
        return
    else:
        nouveau = arrondir_au_pas(precedent + max(-ECART_VARIATION_JOUR_C, min(ECART_VARIATION_JOUR_C, visee - precedent)), pas)
        if nouveau == precedent:
            return
    nouveau = min(ECART_MAX_C, max(0.0, nouveau))
    suivi["applique"] = nouveau
    suivi["applique_le"] = iso(maintenant)


def suivre_ecarts_tetes(memoire, modele, maintenant):
    """Un passage de l'apprentissage de l'écart tête/pièce pour toutes les zones en rôle « consigne », puis publication
    de zones.<pièce>.ecart_tetes.<tête> dans le modèle (les données apprises vivent dans la mémoire, jamais effacées)."""
    regulateur = safe_attr(REGULATEUR)
    reel = regulateur.get("mode") == "REEL"
    autorise, _ = apprentissage_autorise(maintenant)
    for zone in ZONES:
        if ROLES.get(zone) != "consigne":
            continue
        m = memoire_zone(memoire, zone)
        suivis = m.get("ecart_tetes")
        if not isinstance(suivis, dict):
            suivis = {}
            m["ecart_tetes"] = suivis
        zr = as_dict(as_dict(regulateur.get("zones")).get(zone))
        publie = {}
        for tete in tetes_de_zone(zone):
            suivi = suivis.get(tete)
            if not isinstance(suivi, dict):
                suivi = {"echantillons": [], "cycles": [], "chauffe_depuis": None, "dernier": None}
                suivis[tete] = suivi
            heating = (reel and bool(zr.get("chauffe")) and safe_attr(tete).get("hvac_action") == "heating")
            if not heating:
                # Fin du cycle (zone qui ne demande plus, ou tête qui s'arrête) : sa médiane est retenue.
                if suivi.get("chauffe_depuis") is not None or suivi.get("echantillons"):
                    conclure_cycle_ecart(suivi)
                suivi["chauffe_depuis"] = None
            else:
                if suivi.get("chauffe_depuis") is None:
                    suivi["chauffe_depuis"] = iso(maintenant)
                depuis = minutes_depuis(suivi.get("chauffe_depuis"), maintenant)
                espace = minutes_depuis(suivi.get("dernier"), maintenant)
                if (autorise and depuis is not None and depuis >= ECART_STABLE_MIN
                        and (espace is None or espace >= ECART_ESPACE_MIN)):
                    ecart = echantillon_ecart_valide(zone, tete, zr, maintenant)
                    if ecart is not None:
                        suivi["echantillons"].append(round(ecart, 3))
                        suivi["dernier"] = iso(maintenant)
            actualiser_ecart_applique(suivi, pas_consigne(tete), maintenant)
            active = sonde_deportee_active(tete, maintenant)
            cycles = suivi.get("cycles") if isinstance(suivi.get("cycles"), list) else []
            if active:
                source, applique = "sonde_deportee", 0.0
            elif len(cycles) >= ECART_CYCLES_MIN and safe_float(suivi.get("applique")) is not None:
                source, applique = "apprise", safe_float(suivi.get("applique"))
            else:
                source, applique = "defaut", 0.0
            suivi["maj"] = iso(maintenant)
            publie[tete] = {"appris": suivi.get("appris"), "applique": applique, "cycles": len(cycles),
                            "source": source, "maj": suivi["maj"]}
        z = modele_zone(modele, zone)
        z["ecart_tetes"] = publie


# ============================================================
# CYCLE
# ============================================================

def cycle(zone_declenchee, temperature, maintenant):
    memoire = safe_attr(MEMOIRE)
    modele = safe_attr(MODELE)
    journal = []

    if zone_declenchee is not None and temperature is not None:
        resultat = traiter_mesure(zone_declenchee, temperature, maintenant, memoire, modele, journal)
        m = memoire_zone(memoire, zone_declenchee)
        m["dernier_classement"] = resultat
        recalculer(zone_declenchee, memoire, modele, maintenant)

    for zone in ZONES:
        if zone_douche(zone):
            memoire_zone(memoire, zone)["derniere_douche"] = iso(maintenant)

    suivre_ecarts_tetes(memoire, modele, maintenant)

    evaluer_predictions(memoire, modele, maintenant)
    publier_prevision_solaire(maintenant)
    derniere = minutes_depuis(memoire.get("derniere_prediction"), maintenant)
    if derniere is None or derniere >= PREDICTION_PERIODE_MIN:
        enregistrer_predictions(memoire, modele, maintenant)
        memoire["derniere_prediction"] = iso(maintenant)

    resume = {}
    for zone in ZONES:
        z = modele_zone(modele, zone)
        z["confiance"] = confiance(z)
        z["dernier_classement"] = as_dict(as_dict(memoire.get("zones")).get(zone)).get("dernier_classement")
        resume[zone] = z
    modele["version"] = 4
    modele["updated_at"] = iso(maintenant)
    modele["position_inconnue"] = position_maison() is None
    modele["empreinte_fiche"] = EMPREINTE_FICHE
    modele["zones"] = resume
    modele["note"] = "Coefficients mesurés par régression pondérée (demi-vie %s jours)." % int(DEMI_VIE_JOURS)

    memoire["maj"] = iso(maintenant)
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    state.set(MODELE, "apprentissage", new_attributes=modele)


def journaliser_zone(zone, modele):
    z = as_dict(as_dict(modele.get("zones")).get(zone))
    log.info("[APPRENTISSAGE] %s | k=%s (r2=%s, n=%s) | solaire=%s | erreur 1h=%s °C | confiance=%s %% | %s",
             zone, z.get("k"), z.get("k_r2"), z.get("k_n"), z.get("g_solaire"),
             z.get("erreur_1h"), z.get("confiance"), z.get("dernier_classement"))


# Sondes de toutes les pièces ; l'interrupteur général garde la liste non vide (fiche invalide).
DECLENCHEURS_SONDES = ["input_boolean.chauffage_general"]
for nom_zone in ZONES:
    DECLENCHEURS_SONDES.append(ZONES[nom_zone]["sonde"])


@state_trigger(DECLENCHEURS_SONDES)
def nouvelle_mesure(var_name=None, value=None, **kwargs):
    if ERREURS_FICHE:
        return
    zone = None
    for nom, config in ZONES.items():
        if config["sonde"] == var_name:
            zone = nom
    temperature = safe_float(value)
    if zone is None or temperature is None:
        return
    cycle(zone, temperature, now_local())


@time_trigger("period(now, 15min)")
def apprentissage_periodique():
    if ERREURS_FICHE:
        return
    cycle(None, None, now_local())


@time_trigger("period(now, 1hour)")
def apprentissage_journal():
    if ERREURS_FICHE:
        return
    modele = safe_attr(MODELE)
    for zone in ZONES:
        journaliser_zone(zone, modele)


CLES_INERTIE = ["chauffe_n", "chauffe_vitesse_moyenne", "chauffe_pente_ecart", "chauffe_vitesse_a_ecart_nul",
                 "chauffe_r2", "retard_remontee_min", "retard_remontee_min_n", "retard_remontee_froide_min",
                 "retard_remontee_froide_min_n", "retard_remontee_tiede_min", "retard_remontee_tiede_min_n",
                 "vitesse_cycle", "vitesse_cycle_n", "retard_reponse_min", "retard_reponse_min_n", "retard_dalle_froide_min",
                 "retard_dalle_froide_min_n", "retard_dalle_tiede_min", "retard_dalle_tiede_min_n",
                 "derive_apres_arret", "derive_apres_arret_n", "derive_delai_pic_min", "derive_delai_pic_min_n",
                 "derive_derniere", "derive_en_cours_depuis"]


@service
def chauffage_apprentissage_reinitialiser(zone=None, quoi="tout"):
    """Efface les échantillons appris (toutes les zones, ou une seule).

    À utiliser après un changement qui rend l'historique faux : sonde
    extérieure déplacée, sonde de pièce changée de place, travaux.
    quoi = "tout", "pertes", "solaire" ou "chauffe". « chauffe » n'efface que
    l'inertie de chauffe (vitesse, retards, dérive) : à utiliser après la mise en
    service progressive du chauffage, dont l'eau tiède ne représente pas l'usage normal.
    """
    if ERREURS_FICHE:
        return
    memoire = safe_attr(MEMOIRE)
    modele = safe_attr(MODELE)
    zones = [zone] if zone in ZONES else list(ZONES.keys())
    for nom in zones:
        m = memoire_zone(memoire, nom)
        modele_zones = modele.get("zones")
        if quoi == "chauffe":
            m["chauffe"] = sommes_vides()
            for cle in ["chauffe_en_cours", "reaction_vue", "reaction_perturbee", "derive_max", "derive_pic",
                        "derive_perturbee", "tete_signalee_vue", "chauffe_douteuse", "min_chauffe", "min_chauffe_a",
                        "remontee_vue", "remontee_perturbee", "cycle_perturbe", "chauffe_soleil", "derive_soleil",
                        "derive_soleil_pic"]:
                if cle in m:
                    del m[cle]
            if isinstance(modele_zones, dict):
                z = as_dict(modele_zones.get(nom))
                for cle in CLES_INERTIE:
                    if cle in z:
                        del z[cle]
        if quoi in ["tout", "pertes"]:
            m["pertes"] = sommes_vides()
            # L'apport des occupants est mesuré par rapport à la loi de pertes.
            for cle in ["nuits_occupees", "nuits_libres", "nuit_en_cours"]:
                if cle in m:
                    del m[cle]
            if isinstance(modele_zones, dict):
                z = as_dict(modele_zones.get(nom))
                for cle in ["apport_occupants", "nuits_occupees_n", "nuits_libres_n", "derniere_nuit"]:
                    if cle in z:
                        del z[cle]
        if quoi in ["tout", "solaire"]:
            m["solaire"] = sommes_vides()
            if isinstance(modele_zones, dict):
                z = as_dict(modele_zones.get(nom))
                for cle in ["g_solaire", "g_r2", "g_n"]:
                    if cle in z:
                        del z[cle]
        if quoi == "tout":
            m["derniere_mesure"] = {}
            if isinstance(modele_zones, dict):
                # L'écart tête/pièce appris (mémoire et publication) n'est jamais effacé par une remise à zéro.
                ecarts = as_dict(modele_zones.get(nom)).get("ecart_tetes")
                modele_zones[nom] = {"ecart_tetes": ecarts} if ecarts else {}
    if quoi != "chauffe":
        memoire["predictions"] = []
    memoire["maj"] = iso(now_local())
    modele["updated_at"] = iso(now_local())
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    state.set(MODELE, "apprentissage", new_attributes=modele)
    log.warning("[APPRENTISSAGE] Remise à zéro (%s) : %s", quoi, ", ".join(zones))


@service
def chauffage_apprentissage_amorcer_solaire(zone=None, gain=None, poids=20):
    """Réinjecte un gain solaire connu comme point de départ de l'apprentissage.

    Utile après une remise à zéro : on repart de l'ancienne valeur, avec un
    poids volontairement faible (poids échantillons synthétiques) pour que les
    mesures réelles la corrigent rapidement.
    """
    if ERREURS_FICHE:
        return
    valeur = safe_float(gain)
    if zone not in ZONES or valeur is None:
        log.error("[APPRENTISSAGE] Amorçage impossible : zone=%s gain=%s", zone, gain)
        return
    maintenant = now_local()
    memoire = safe_attr(MEMOIRE)
    modele = safe_attr(MODELE)
    m = memoire_zone(memoire, zone)
    sommes = sommes_vides()
    sommes["maj"] = iso(maintenant)
    # Points synthétiques alignés sur la pente voulue, répartis sur deux
    # niveaux d'ensoleillement pour que la régression soit définie.
    nombre = max(4, int(poids))
    moitie = nombre // 2
    for x, repetitions in [(0.2, moitie), (1.0, nombre - moitie)]:
        y = valeur * x
        for tirage in range(repetitions):
            sommes["n"] += 1.0
            sommes["sx"] += x
            sommes["sy"] += y
            sommes["sxx"] += x * x
            sommes["sxy"] += x * y
            sommes["syy"] += y * y
    m["solaire"] = sommes
    # On publie tout de suite la valeur amorcée : elle sera remplacée dès que
    # les mesures réelles dépasseront le seuil d'exploitation.
    z = modele_zone(modele, zone)
    z["g_solaire"] = round(valeur, 4)
    z["g_n"] = float(nombre)
    z["g_source"] = "amorce"
    recalculer(zone, memoire, modele, maintenant)
    memoire["maj"] = iso(maintenant)
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    state.set(MODELE, "apprentissage", new_attributes=modele)
    log.warning("[APPRENTISSAGE] Gain solaire amorcé pour %s : %s (poids %s)", zone, valeur, nombre)


@service
def chauffage_apprentissage_etat():
    if ERREURS_FICHE:
        return
    modele = safe_attr(MODELE)
    for zone in ZONES:
        journaliser_zone(zone, modele)
