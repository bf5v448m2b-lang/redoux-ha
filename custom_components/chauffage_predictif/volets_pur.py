"""Pilotage des volets roulants : décisions PURES (aucune importation de Home Assistant, aucune entrée-sortie).

Principe : fermer le volet d'une fenêtre que le soleil frappe quand l'apport solaire n'est pas souhaité, le rouvrir dès
que le soleil a quitté la façade ; ouvrir le matin, fermer le soir. Le module ne fait que décider : la colle
(`volets_ha.py`) lit les états, appelle `cycle` et envoie les commandes demandées.

Règles :
- commandes tout ou rien seulement (une position intermédiaire peut être arrachée par le vent) ;
- la fermeture suit l'apport réel (nébulosité comprise), la réouverture suit la géométrie : un nuage qui passe ne fait
  pas rouvrir un volet ;
- période « auto » : `protection_solaire` prévoit chaque pièce sur deux jours et dit, volet par volet, s'il faut fermer
  (`ent["protection"]`). La période affichée en est la conséquence : chaude si une protection est au plan, froide sinon.
  Sans prévisions exploitables, l'ancienne détection de période prend le relais ;
- période imposée ou détectée en secours, pour toute la maison : en période froide, le soleil entre toujours ; en période
  chaude, fermeture avant l'arrivée du soleil, réouverture quand il est passé ;
- un volet dont l'intégration « Protection thermique » s'occupe (`ent["soleil_autre"]`) n'est ni fermé ni rouvert pour le
  soleil ici, et n'est pas ouvert tant qu'elle le garde fermé. Ses ordres ne sont jamais pris pour un geste ;
- une action manuelle sur un volet interdit toute reprise pendant `RESPECT_MANUEL_H` ;
- véto du matin : pendant la montée générale des volets, celui qui ferait surchauffer est refermé une fois ; si la
  personne le rouvre, on lui rend la main ;
- au moins `ATTENTE_ENTRE_MOUVEMENTS_MIN` entre deux mouvements d'un même volet, `MOUVEMENTS_MAX_JOUR` par jour ;
- ouverture du matin jamais avant l'heure réglée (pièces de vie, chambres) ; fermeture du soir au coucher du soleil
  décalé, une seule fois par jour, après quoi plus aucune ouverture automatique ce jour-là ;
- absence au calendrier : seuls les volets cochés « ouverts aussi pendant une absence » vivent normalement, les autres
  sont maintenus fermés (ce n'est pas une protection solaire : ils ne sont pas comptés comme telle) ;
- chaque fonction s'active ou se désactive (`FONCTIONS`) ; deux chaînes facultatives reprennent des automatisations
  courantes : ouverture des volets le matin (une personne ouvre un volet, d'autres s'ouvrent) et fermeture des volets le
  soir (tous les volets surveillés sont fermés, le dernier se ferme).

Configuration `cfg` (dictionnaire) :
  latitude, longitude ; heure_vie, heure_chambres ("HH:MM") ; soir_avant_min ; plafond_chaud (ancien nom : plafond_ete ;
  l'ancien plafond d'hiver est ignoré) ; periode ("auto", "chaude", "froide" ; ancien nom : saison, avec "ete" et "hiver") ;
  presence_choisie (bool) ; fonctions {clé: bool} ;
  chaine_matin [{declencheurs, cibles, debut, fin, jours}] ; chaine_soir {surveilles, dernier, debut, fin,
  verif_debut, verif_fin, verif_pas_min} ;
  volets : {entité: {piece, nom_piece, libelle, vitrages: [[surface m², azimut °, transmission volet fermé]], chambre,
                     pilote, ouvert_absence}}  (tous les volets déclarés ; seuls les `pilote` sont commandés).
Entrées d'un passage `ent` :
  maintenant (datetime avec fuseau), reel (bool), etats {entité: (état, position)}, pieces {clé: {temperature, k,
  g_solaire, apports_internes}}, exterieur, previsions [(heures, °C)], previsions_jour [{datetime, temperature,
  templow}] (prévisions journalières de la météo, jusqu'à 14 jours), serie_nuages [[heures, %]],
  nuages (% observé ou None), presence (bool), absence [noms de zones en Absent], secours {échéance de la collecte :
  valeur} (prévisions à 6 échéances, si la météo heure par heure manque), protection (résultat de
  `protection_solaire.calculer`, ou None), soleil_autre {pilotes, fermes} (volets dont un autre système gère le soleil),
  ordres_autres {entité: {h, etat}} (ses derniers ordres), changements {entité: moment du dernier changement d'état}.
`memoire` : dictionnaire sérialisable, conservé d'un passage à l'autre par la colle (Store).
"""
import math
from datetime import datetime, timedelta

# --- Géométrie du soleil et exposition d'une fenêtre ------------------------------------------------------------
ECART_AZIMUT_MAX = 85.0        # au-delà de cet écart d'azimut, le soleil ne frappe plus le vitrage
ELEVATION_MIN = 8.0            # soleil plus bas : apport négligeable
ANTICIPATION_MIN = 30.0        # on ferme avant que le soleil n'arrive
SEUIL_FERMETURE_KW = 0.05      # apport solaire (kW) à partir duquel une fermeture se justifie
ELEVATION_NUIT = 0.0           # soleil sous l'horizon : aucune réouverture automatique

# --- Prévision thermique d'une pièce ----------------------------------------------------------------------------
HORIZON_PREVISION_H = 12.0     # horizon du maximum prévu avec soleil (période chaude)
PAS_PREVISION_MIN = 30.0
HORIZON_PREVISIONS_H = 72.0     # prévisions horaires conservées (le maximum prévu n'en utilise que HORIZON_PREVISION_H)
NUIT_MINIMUM_CHARGE = 20.0     # minimum nocturne au-delà duquel la nuit ne purge plus la chaleur
DURCISSEMENT_NUIT_CHAUDE = 1.0  # °C retirés au plafond de période chaude dans ce cas
HORIZON_MINIMUM_NOCTURNE_H = 12.0
TRANSMISSION_DEFAUT = 0.15     # part de l'apport qui traverse un volet fermé (repli)

# --- Réglages par défaut (modifiables dans les options) ---------------------------------------------------------
PLAFOND_CHAUD_DEFAUT = 20.0    # plafond de période chaude : à 20 °C la protection joue presque toujours
ECART_MIN_PROTECTION_C = 2.0   # la température d'activation reste au moins 2 °C au-dessus de la consigne Confort
PAS_PLAFOND_C = 0.5            # pas de l'entité de réglage (la valeur remontée est arrondie vers le haut à ce pas)
HEURE_VIE_DEFAUT = "07:30"
HEURE_CHAMBRES_DEFAUT = "09:00"
SOIR_AVANT_DEFAUT_MIN = 30     # minutes avant le coucher du soleil

# --- Choix de la période chaude ou froide ------------------------------------------------------------------------------
# Ni l'été ni l'hiver ne sont des dates du calendrier : ce sont des périodes de temps chaud et froid, que l'on anticipe sur
# une à deux semaines. Valeurs de l'option « Période » (l'ancienne option « Saison » et ses valeurs « ete » et « hiver »
# sont encore lues).
PERIODES = ("auto", "chaude", "froide")
CHAUDE, FROIDE = "chaude", "froide"
ANCIENNES_SAISONS = {"ete": CHAUDE, "hiver": FROIDE}
PREVISIONS_JOURS_MAX = 14            # jours de prévisions journalières lus (autant que la source en donne, jusqu'à 14)
SEUIL_JOUR_CHAUD_C = 25.0            # maximum d'un jour à partir duquel la journée charge la maison en chaleur
SEUIL_NUIT_CHAUDE_C = 16.0           # minimum de la nuit suivante à partir duquel la maison ne redescend plus la nuit
JOURS_CHAUDS_MIN = 2                 # nombre de jours chauds (consécutifs ou non) qui font passer en période chaude
SEUIL_CANICULE_C = 30.0              # un seul jour à ce maximum suffit
MESURES_JOURS = 3                    # jours récents regardés pour les mesures extérieures (aujourd'hui compris)
MESURES_JOURS_CHAUDS_MIN = 2         # jours, parmi eux, où l'extérieur a dépassé SEUIL_JOUR_CHAUD_C
SORTIE_SANS_CRITERE_H = 48           # retour en période froide : aucun critère vrai depuis cette durée (hystérésis) ...
SORTIE_HORIZON_JOURS = 5             # ... et aucun jour à SEUIL_JOUR_CHAUD_C ou plus prévu dans ces jours
JOURS_SEMAINE = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

# --- Interdits et rythmes ---------------------------------------------------------------------------------------
RESPECT_MANUEL_H = 2.0
RECONNAISSANCE_COMMANDE_MIN = 3.0   # un changement d'état dans ce délai après notre commande est de notre fait
FENETRE_OUVERTURE_MATIN_MIN = 15.0  # une ouverture dans ce délai fait partie de la montée générale du matin
ATTENTE_ENTRE_MOUVEMENTS_MIN = 20.0
MOUVEMENTS_MAX_JOUR = 12
JOURNAL_TAILLE = 40
DEBUT_JOURNEE_H = 5            # la « journée » pour savoir si quelqu'un est passé commence à cette heure
SANS_BESOIN_MIN = 60.0              # soleil en face : on rouvre si le plan ne demande plus la fermeture depuis ce délai ...
SOLEIL_RESTANT_MIN_H = 1.0          # ... et s'il reste au moins autant de soleil à laisser entrer
COMMANDE_EN_COURS_S = 90       # durée pendant laquelle « commande de volets en cours » reste vrai
BALAYAGE_COUCHER_PAS_MIN = 5

ETATS_OUVRABLES = ("open", "closed")
GARDE_PAR_AUTRE = "gardé fermé contre le soleil par « Protection thermique »"

# --- Fonctions activables (clé, nom d'usage, une phrase d'aide) ----------------------------------------------------
FONCTIONS = (
    ("matin", "Ouverture du matin",
     "Ouvre les volets le matin, après le lever du soleil et jamais avant l'heure choisie pour les pièces de vie et pour les chambres."),
    ("soir", "Fermeture du soir",
     "Ferme les volets une fois par soir, avant le coucher du soleil, si personne n'est passé de la journée ou si une zone est en Absent."),
    ("solaire", "Protection solaire",
     "Ferme le volet d'une fenêtre avant l'arrivée du soleil si la pièce risque d'avoir trop chaud, et le rouvre quand il est passé. Par temps froid, le soleil entre toujours."),
    ("humain", "Respect du geste humain",
     "Laisse un volet tranquille pendant 2 h après un geste de votre main. Éteinte, l'intégration pourra annuler un mouvement que vous avez fait à la main."),
    ("absence", "Mode absence",
     "Quand une zone est en Absent, seuls les volets cochés « Ouverts aussi pendant une absence » vivent normalement, les autres restent fermés."),
    ("presence", "Capteur de présence",
     "Si le capteur de présence a détecté quelqu'un dans la journée, les volets ne se ferment pas le soir."),
    ("chaine_matin", "Ouvrir tous les volets",
     "Le matin, quand vous ouvrez un volet à la main, les autres s'ouvrent aussi. Les chambres ne bougent pas, sauf si vous les avez choisies. À régler dans Configurer, Volets roulants."),
    ("chaine_soir", "Fermer le dernier volet",
     "Le soir, quand tous les autres volets sont fermés, le dernier se ferme. À régler dans Configurer, Volets roulants."),
)
# Noms des interrupteurs dans l'onglet Volets : 26 caractères au plus (téléphone tenu droit, aucune coupure).
NOMS_COURTS = {"matin": "Ouverture du matin", "soir": "Fermeture du soir", "solaire": "Protection solaire",
               "humain": "Respect du geste humain", "absence": "Mode absence", "presence": "Capteur de présence",
               "chaine_matin": "Ouvrir tous les volets", "chaine_soir": "Fermer le dernier volet"}
CLES_FONCTIONS = tuple([f[0] for f in FONCTIONS])
FONCTIONS_ETEINTES_PAR_DEFAUT = ("chaine_matin", "chaine_soir")    # éteintes tant que leurs règles ne sont pas réglées
JOURS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CHAINES_MATIN_MAX = 4
CHAINE_MATIN_DEBUT_DEFAUT, CHAINE_MATIN_FIN_DEFAUT = "07:00", "10:00"
CHAINE_SOIR_DEBUT_DEFAUT, CHAINE_SOIR_FIN_DEFAUT = "19:00", "05:00"
VERIF_SOIR_DEBUT_DEFAUT, VERIF_SOIR_FIN_DEFAUT, VERIF_SOIR_PAS_DEFAUT_MIN = "21:00", "01:00", 30
RETARD_CRENEAU_MAX_MIN = 10          # un créneau de vérification du soir n'est évalué que dans les 10 min qui suivent son heure
ANCIENNETE_MAX_GESTES_MIN = 15.0     # au-delà, les états vus avant sont périmés : aucun geste n'est déduit du retard
SECOURS_ECHEANCES_H = (1, 2, 3, 6, 12, 24)    # prévisions de secours de la collecte (météo heure par heure absente)


# ============================================================
# OUTILS
# ============================================================

def safe_float(valeur):
    if valeur is None or isinstance(valeur, bool):
        return None
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


def as_dict(valeur):
    return valeur if isinstance(valeur, dict) else {}


def parse_time(valeur, defaut_tz=None):
    """Date-heure lue d'un texte ISO (le « Z » final est accepté) ; None si illisible."""
    if valeur is None:
        return None
    if isinstance(valeur, datetime):
        resultat = valeur
    else:
        try:
            resultat = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
        except ValueError:
            return None
    if resultat.tzinfo is None and defaut_tz is not None:
        resultat = resultat.replace(tzinfo=defaut_tz)
    return resultat


def iso(valeur):
    return None if valeur is None else valeur.isoformat(timespec="seconds")


def minutes_depuis(valeur, maintenant):
    moment = parse_time(valeur, maintenant.tzinfo)
    if moment is None:
        return None
    return (maintenant - moment).total_seconds() / 60.0


def nombre(valeur, decimales=1):
    """Nombre au format français (virgule)."""
    return ("%.*f" % (decimales, valeur)).replace(".", ",")


def heure_texte(moment):
    """« 16 h » ou « 16 h 30 »."""
    if moment.minute == 0:
        return "%d h" % moment.hour
    return "%d h %02d" % (moment.hour, moment.minute)


def heure_longue(moment):
    """« 8 h 05 » : toujours les minutes, pour comparer deux heures d'un coup d'œil."""
    return "%d h %02d" % (moment.hour, moment.minute)


def fonctions_effectives(valeurs):
    """{clé: bool} de toutes les fonctions : la valeur réglée, sinon la valeur par défaut (toutes actives sauf les deux
    chaînes)."""
    valeurs = valeurs if isinstance(valeurs, dict) else {}
    resultat = {}
    for cle in CLES_FONCTIONS:
        defaut = cle not in FONCTIONS_ETEINTES_PAR_DEFAUT
        voulu = valeurs.get(cle)
        resultat[cle] = defaut if voulu is None else bool(voulu)
    return resultat


def heure_hhmm(texte, defaut):
    """(heure, minute) d'un texte « HH:MM » ou « HH:MM:SS » ; la valeur par défaut si illisible."""
    for essai in (texte, defaut):
        try:
            morceaux = str(essai).split(":")
            heure, minute = int(morceaux[0]), int(morceaux[1])
            if 0 <= heure <= 23 and 0 <= minute <= 59:
                return heure, minute
        except (ValueError, IndexError):
            continue
    return 7, 30


def journaliser(memoire, maintenant, texte):
    """Ajoute une ligne en langage courant au journal (les 40 dernières décisions sont gardées)."""
    journal = memoire.setdefault("journal", [])
    journal.append({"h": iso(maintenant), "t": maintenant.strftime("%H:%M") + " " + texte})
    while len(journal) > JOURNAL_TAILLE:
        journal.pop(0)


# ============================================================
# SOLEIL ET MÉTÉO
# ============================================================

def position_soleil(moment, latitude_deg, longitude_deg):
    """Hauteur et azimut du soleil, en degrés (algorithme NOAA simplifié), pour la position de la maison."""
    decalage_td = moment.utcoffset()
    decalage = decalage_td.total_seconds() / 3600.0 if decalage_td is not None else 0.0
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


def ecart_azimut(azimut_soleil, azimut_vitrage):
    ecart = abs(azimut_soleil - azimut_vitrage) % 360
    if ecart > 180:
        ecart = 360 - ecart
    return ecart


def exposition_geometrique(vitrages, moment, latitude, longitude):
    """Le soleil frappe-t-il l'un des vitrages du volet, nuages ignorés ?"""
    hauteur, azimut = position_soleil(moment, latitude, longitude)
    if hauteur < ELEVATION_MIN:
        return False
    for vitrage in vitrages:
        if ecart_azimut(azimut, vitrage[1]) <= ECART_AZIMUT_MAX:
            return True
    return False


def exposition(vitrages, moment, nuages, latitude, longitude, parts=None):
    """Apport solaire potentiel des vitrages, en kW. `parts` : part laissée découverte de chaque vitrage (1 = volet
    ouvert) ; par défaut tout est découvert."""
    hauteur, azimut = position_soleil(moment, latitude, longitude)
    return exposition_a(vitrages, hauteur, azimut, nuages, parts)


def exposition_a(vitrages, hauteur, azimut, nuages, parts=None):
    """Même apport pour un soleil déjà placé (hauteur et azimut en degrés). Formule du moteur, qui a servi à apprendre
    `g_solaire`."""
    if hauteur < ELEVATION_MIN:
        return 0.0
    masse = 1.0 / max(0.05, math.sin(math.radians(hauteur)))
    directe = 1.1 * 0.7 ** (masse ** 0.678)
    clarte = 1.0
    if nuages is not None:
        clarte = max(0.1, 1.0 - 0.75 * nuages / 100.0)
    total = 0.0
    for rang, vitrage in enumerate(vitrages):
        ecart = ecart_azimut(azimut, vitrage[1])
        if ecart > ECART_AZIMUT_MAX:
            continue
        incidence = math.cos(math.radians(hauteur)) * math.cos(math.radians(ecart))
        if incidence <= 0:
            continue
        part = 1.0 if parts is None else parts[rang]
        total += vitrage[0] * directe * incidence * clarte * part
    return round(total, 4)


def previsions_horaires(forecast, maintenant, horizon_h=HORIZON_PREVISIONS_H, secours=None):
    """Températures extérieures prévues, en [(heures depuis maintenant, °C)], depuis la liste horaire de la météo.

    Sans aucun point horaire, les six échéances de la collecte (`secours` : {« meteo_prevision_<h>h_temperature » :
    valeur}) prennent le relais : 1, 2, 3, 6, 12 et 24 h."""
    resultat = []
    if isinstance(forecast, list):
        for item in forecast:
            if not isinstance(item, dict):
                continue
            valeur = safe_float(item.get("temperature"))
            moment = parse_time(item.get("datetime"), maintenant.tzinfo)
            if valeur is None or moment is None:
                continue
            heures = (moment - maintenant).total_seconds() / 3600.0
            if 0.0 < heures <= horizon_h:
                resultat.append((heures, valeur))
    resultat.sort()
    if resultat or not isinstance(secours, dict):
        return resultat
    for horizon in SECOURS_ECHEANCES_H:
        valeur = safe_float(secours.get("meteo_prevision_%dh_temperature" % horizon))
        if valeur is not None:
            resultat.append((float(horizon), valeur))
    return resultat


def nebulosite_horaire(forecast, maintenant):
    """Nébulosité prévue heure par heure : [[heures depuis maintenant, %]] sur 24 h."""
    resultat = []
    if not isinstance(forecast, list):
        return resultat
    for item in forecast:
        if not isinstance(item, dict):
            continue
        valeur = safe_float(item.get("cloud_coverage"))
        moment = parse_time(item.get("datetime"), maintenant.tzinfo)
        if valeur is None or moment is None:
            continue
        heures = (moment - maintenant).total_seconds() / 3600.0
        if -1.0 <= heures <= 24.0:
            resultat.append([heures, valeur])
    return resultat


def nuages_a(serie, heures, observes):
    """Nébulosité prévue pour l'échéance ; à défaut l'observée pour l'heure qui vient ; sinon None."""
    meilleur = None
    ecart_min = None
    for point in serie:
        ecart = abs(point[0] - heures)
        if ecart_min is None or ecart < ecart_min:
            ecart_min = ecart
            meilleur = point[1]
    if meilleur is not None and ecart_min <= 1.5:
        return meilleur
    if heures <= 1.0:
        return observes
    return None


def serie_exterieure(previsions, exterieur_actuel, pas, etapes):
    """Température extérieure au milieu de chaque pas, interpolée en un seul parcours."""
    points = []
    if exterieur_actuel is not None:
        points.append((0.0, exterieur_actuel))
    for point in previsions:
        points.append(point)
    resultat = []
    indice = 0
    for etape in range(etapes):
        heures = pas * (etape + 0.5)
        if not points:
            resultat.append(None)
            continue
        while indice + 1 < len(points) and points[indice + 1][0] < heures:
            indice += 1
        h0, t0 = points[indice]
        if indice + 1 < len(points) and heures > h0:
            h1, t1 = points[indice + 1]
            resultat.append(t0 + (heures - h0) / (h1 - h0) * (t1 - t0) if h1 > h0 else t1)
        else:
            resultat.append(t0)
    return resultat


def minimum_nocturne(previsions):
    minimum = None
    for h, t in previsions:
        if h <= HORIZON_MINIMUM_NOCTURNE_H and (minimum is None or t < minimum):
            minimum = t
    return minimum


# ============================================================
# PÉRIODE CHAUDE OU FROIDE ET PLAFOND
# ============================================================

def periode_choisie(cfg):
    """Choix de l'option « Période » : « auto », « chaude » ou « froide ». L'ancienne option « saison » (« ete », « hiver »)
    est encore lue ; toute autre valeur donne « auto »."""
    valeur = cfg.get("periode")
    if valeur in PERIODES:
        return valeur
    ancienne = cfg.get("saison")
    return ANCIENNES_SAISONS.get(ancienne, "auto")


def plafond_minimum(confort):
    """Plus petite température d'activation permise (°C) : consigne Confort + ECART_MIN_PROTECTION_C ; None si la consigne
    Confort est inconnue."""
    valeur = safe_float(confort)
    return None if valeur is None else valeur + ECART_MIN_PROTECTION_C


def plafond_minimum_arrondi(confort):
    """Même minimum, arrondi vers le haut au pas de l'entité (valeur à écrire ou à proposer) ; None si Confort est inconnu."""
    minimum = plafond_minimum(confort)
    if minimum is None:
        return None
    return math.ceil(minimum / PAS_PLAFOND_C - 1e-9) * PAS_PLAFOND_C


def texte_degres(valeur):
    """Température en texte court pour un message (« 22,5 », « 21 »)."""
    return ("%g" % round(float(valeur), 2)).replace(".", ",")


def plafond_regle(cfg):
    """Température d'activation enregistrée (le réglage, ou son ancien nom « plafond_ete »), ou None s'il n'y en a pas."""
    for cle in ("plafond_chaud", "plafond_ete"):
        valeur = safe_float(cfg.get(cle))
        if valeur is not None:
            return valeur
    return None


def plafond_chaud(cfg, confort=None):
    """Température d'activation de la protection solaire (°C, température intérieure) : max(valeur réglée, Confort + 2 °C).
    Sans valeur réglée : max(PLAFOND_CHAUD_DEFAUT, Confort + 2 °C). `confort` : consigne Confort, sinon `cfg["confort"]` ;
    inconnue, la valeur réglée (ou la valeur par défaut) est rendue telle quelle. L'ancien plafond d'hiver n'existe plus :
    en période froide, aucun volet n'est fermé pour le soleil."""
    if confort is None:
        confort = cfg.get("confort")
    minimum = plafond_minimum(confort)
    valeur = plafond_regle(cfg)
    if valeur is None:
        valeur = PLAFOND_CHAUD_DEFAUT
    return valeur if minimum is None else max(valeur, minimum)


def plafond_confort(periode, previsions, cfg):
    """(plafond en °C, durci). Période chaude : plafond de période chaude, retiré d'un degré si la nuit prévue reste
    chaude. Période froide : pas de plafond (None)."""
    if periode != CHAUDE:
        return None, False
    plafond = plafond_chaud(cfg)
    minimum = minimum_nocturne(previsions)
    durci = False
    if minimum is not None and minimum > NUIT_MINIMUM_CHARGE:
        plafond -= DURCISSEMENT_NUIT_CHAUDE
        durci = True
    return plafond, durci


def jours_prevus(liste, maintenant):
    """Prévisions journalières [{jour (date locale), maxi, mini}] à partir d'aujourd'hui, du plus proche au plus lointain
    (14 jours au plus), depuis la liste de la météo (`datetime`, `temperature` = maximum, `templow` = minimum)."""
    resultat = {}
    if not isinstance(liste, list):
        return []
    aujourdhui = maintenant.date()
    for item in liste:
        if not isinstance(item, dict):
            continue
        moment = parse_time(item.get("datetime"), maintenant.tzinfo)
        maxi = safe_float(item.get("temperature"))
        if moment is None or maxi is None:
            continue
        if moment.tzinfo is not None and maintenant.tzinfo is not None:
            moment = moment.astimezone(maintenant.tzinfo)
        jour = moment.date()
        if jour < aujourdhui:
            continue
        resultat[jour] = {"jour": jour, "maxi": maxi, "mini": safe_float(item.get("templow"))}
    jours = [resultat[j] for j in sorted(resultat)]
    return jours[:PREVISIONS_JOURS_MAX]


def nuit_suivante(jours, rang):
    """Minimum de la nuit qui suit le jour `rang`. Selon les sources météo, le minimum d'un jour est celui de son petit matin
    ou celui de la nuit qui le suit : on retient le plus chaud des deux (celui du jour et celui du lendemain s'il existe),
    car c'est la nuit la plus douce qui empêche la maison de se vider de sa chaleur. None si aucun minimum n'est donné."""
    jour = jours[rang]
    candidats = [jour["mini"]]
    if rang + 1 < len(jours) and (jours[rang + 1]["jour"] - jour["jour"]).days == 1:
        candidats.append(jours[rang + 1]["mini"])
    candidats = [c for c in candidats if c is not None]
    return max(candidats) if candidats else None


def nom_du_jour(jour, maintenant):
    if jour == maintenant.date():
        return "aujourd'hui"
    if jour == maintenant.date() + timedelta(days=1):
        return "demain"
    return JOURS_SEMAINE[jour.weekday()]


def critere_previsions(jours, maintenant):
    """(vrai, raison) : au moins JOURS_CHAUDS_MIN jours à SEUIL_JOUR_CHAUD_C ou plus dont la nuit suivante reste à
    SEUIL_NUIT_CHAUDE_C ou plus (la maison ne peut pas se vider de sa chaleur), ou au moins un jour à SEUIL_CANICULE_C."""
    chauds = []
    for rang, jour in enumerate(jours):
        nuit = nuit_suivante(jours, rang)
        if jour["maxi"] >= SEUIL_JOUR_CHAUD_C and nuit is not None and nuit >= SEUIL_NUIT_CHAUDE_C:
            chauds.append((jour, nuit))
    if len(chauds) >= JOURS_CHAUDS_MIN:
        nuit_min = min([n for _j, n in chauds])
        return True, "%d jours à plus de %d °C prévus à partir de %s, nuits à %s °C au plus bas" % (
            len(chauds), int(SEUIL_JOUR_CHAUD_C), nom_du_jour(chauds[0][0]["jour"], maintenant), nombre(nuit_min, 0))
    for jour in jours:
        if jour["maxi"] >= SEUIL_CANICULE_C:
            return True, "un jour à %s °C prévu %s" % (nombre(jour["maxi"], 0), nom_du_jour(jour["jour"], maintenant))
    return False, None


def noter_maximum_exterieur(memoire, maintenant, exterieur):
    """Garde, par jour, le maximum de la température extérieure mesurée (les derniers jours seulement)."""
    valeurs = as_dict(memoire.setdefault("maxi_exterieur", {}))
    memoire["maxi_exterieur"] = valeurs
    if exterieur is not None:
        jour = maintenant.date().isoformat()
        if valeurs.get(jour) is None or exterieur > valeurs[jour]:
            valeurs[jour] = exterieur
    for jour in sorted(valeurs)[:-(MESURES_JOURS + 1)]:
        valeurs.pop(jour, None)
    return valeurs


def critere_mesures(memoire, maintenant, ent, plafond):
    """(vrai, raison) : l'extérieur mesuré a dépassé SEUIL_JOUR_CHAUD_C au moins MESURES_JOURS_CHAUDS_MIN des MESURES_JOURS
    derniers jours (aujourd'hui compris) ET la pièce la plus chaude est au-dessus du plafond de période chaude."""
    valeurs = noter_maximum_exterieur(memoire, maintenant, ent.get("exterieur"))
    jours = [(maintenant.date() - timedelta(days=d)).isoformat() for d in range(MESURES_JOURS)]
    chauds = [j for j in jours if valeurs.get(j) is not None and valeurs[j] > SEUIL_JOUR_CHAUD_C]
    if len(chauds) < MESURES_JOURS_CHAUDS_MIN:
        return False, None
    temperatures = [safe_float(as_dict(i).get("temperature")) for i in as_dict(ent.get("pieces")).values()]
    temperatures = [t for t in temperatures if t is not None]
    if not temperatures or max(temperatures) <= plafond:
        return False, None
    return True, "plus de %d °C mesurés %d des %d derniers jours, pièce la plus chaude à %s °C pour un plafond de %s °C" % (
        int(SEUIL_JOUR_CHAUD_C), len(chauds), MESURES_JOURS, nombre(max(temperatures)), nombre(plafond))


def determiner_periode(cfg, ent, memoire, maintenant):
    """Période de la maison : (« chaude » ou « froide », raison en langage courant). Met `memoire["periode"]` à jour.

    Réglage « chaude » ou « froide » : imposé. « auto » : voir `critere_previsions` et `critere_mesures` ; le retour en
    période froide n'a lieu que si aucun critère n'est vrai depuis SORTIE_SANS_CRITERE_H heures ET qu'aucun jour à
    SEUIL_JOUR_CHAUD_C ou plus n'est prévu dans les SORTIE_HORIZON_JOURS prochains jours (pas de va-et-vient). Sans
    prévisions journalières, les mesures seules décident ; sans rien, c'est la période froide."""
    etat = memoire.setdefault("periode", {})
    valeur = etat.get("valeur") if etat.get("valeur") in (CHAUDE, FROIDE) else FROIDE
    choix = periode_choisie(cfg)
    jours = jours_prevus(ent.get("previsions_jour"), maintenant)
    plafond = plafond_chaud(cfg)
    vrai_prev, raison_prev = critere_previsions(jours, maintenant)
    vrai_mes, raison_mes = critere_mesures(memoire, maintenant, ent, plafond)
    if choix != "auto":
        if choix != valeur:
            etat["depuis"] = iso(maintenant)
        etat["valeur"] = choix
        if choix == CHAUDE:
            etat["dernier_critere"] = iso(maintenant)
        return choix, "période réglée sur %s" % ("chaude" if choix == CHAUDE else "froide")
    if vrai_prev or vrai_mes:
        raison = raison_prev or raison_mes
        etat["dernier_critere"] = iso(maintenant)
        if valeur == FROIDE:
            valeur = CHAUDE
            etat["depuis"] = iso(maintenant)
            journaliser(memoire, maintenant, "Période chaude : " + raison)
        etat["valeur"] = valeur
        return CHAUDE, raison
    if valeur == CHAUDE:
        dernier = parse_time(etat.get("dernier_critere"), maintenant.tzinfo)
        if dernier is None:
            dernier = maintenant
            etat["dernier_critere"] = iso(maintenant)
        ecoule_h = (maintenant - dernier).total_seconds() / 3600.0
        proches = [j for j in jours if (j["jour"] - maintenant.date()).days < SORTIE_HORIZON_JOURS
                   and j["maxi"] >= SEUIL_JOUR_CHAUD_C]
        if ecoule_h >= SORTIE_SANS_CRITERE_H and not proches:
            etat["valeur"] = FROIDE
            etat["depuis"] = iso(maintenant)
            journaliser(memoire, maintenant, "Période froide : plus de forte chaleur annoncée ni mesurée")
            return FROIDE, "plus de forte chaleur annoncée ni mesurée depuis %d h" % SORTIE_SANS_CRITERE_H
        if proches:
            return CHAUDE, "période chaude maintenue : un jour à plus de %d °C est encore prévu %s" % (
                int(SEUIL_JOUR_CHAUD_C), nom_du_jour(proches[0]["jour"], maintenant))
        return CHAUDE, "période chaude maintenue : la chaleur est partie depuis %d h, retour au froid après %d h" % (
            int(ecoule_h), SORTIE_SANS_CRITERE_H)
    etat["valeur"] = FROIDE
    if not jours:
        return FROIDE, "aucune forte chaleur mesurée (prévisions de plusieurs jours indisponibles)"
    return FROIDE, "aucune forte chaleur annoncée dans les %d prochains jours" % len(jours)


def periode_du_plan(protection, ent, cfg, memoire, maintenant):
    """(« chaude » ou « froide », raison) d'après les protections prévues : la période est ici une conséquence, elle ne décide
    de rien. L'ancienne détection continue en silence, pour être prête si les prévisions viennent à manquer."""
    memoire.setdefault("periode", {})
    memoire.setdefault("maxi_exterieur", {})
    determiner_periode(cfg, ent, dict(memoire, journal=[]), maintenant)
    pieces = list(as_dict(protection.get("pieces")).values())

    def limite(p):
        return "%s °C%s" % (texte_degres(p["limite"]), " (%s)" % p["precision"] if p.get("precision") else "")
    protegees = sorted([p for p in pieces if p["protege"]], key=lambda p: p["limite"] - p["sans"])
    if protegees:
        p = protegees[0]
        valeur = CHAUDE
        raison = "%s atteindrait %s °C au soleil, pour une limite de %s" % (p["nom"], nombre(p["sans"]), limite(p))
        if len(protegees) > 1:
            raison += " (à protéger aussi : %s)" % ", ".join([q["nom"] for q in protegees[1:]])
    else:
        valeur = FROIDE
        pilotes = [e for e, v in cfg["volets"].items() if v.get("pilote")]
        delegues = volets_delegues(ent)[0]
        chaud = max(pieces, key=lambda p: p["sans"] - p["limite"]) if pieces else None
        if pilotes and not [e for e in pilotes if e not in delegues]:
            raison = "l'intégration « Protection thermique » s'occupe du soleil"
        elif chaud is None:
            raison = "aucune fenêtre à protéger"
        elif chaud["raison"] == "froid":
            raison = "temps froid, chaque rayon de soleil est utile"
        elif chaud["sans"] <= chaud["limite"]:
            raison = "aucune pièce ne dépassera sa limite ; au plus chaud, %s : %s °C pour %s" % (
                chaud["nom"], nombre(chaud["sans"]), limite(chaud))
        else:
            raison = "%s atteindra %s °C, mais fermer les volets n'y changerait presque rien" % (chaud["nom"], nombre(chaud["sans"]))
    etat = as_dict(memoire.get("periode_plan"))
    if etat.get("valeur") != valeur:
        memoire["periode_plan"] = {"valeur": valeur, "depuis": iso(maintenant)}
    return valeur, raison


# ============================================================
# AUTRE SYSTÈME QUI GÈRE LE SOLEIL
# ============================================================

def volets_delegues(ent):
    """(volets dont un autre système gère le soleil, volets qu'il garde fermés en ce moment)."""
    autre = as_dict(ent.get("soleil_autre"))
    return set(autre.get("pilotes") or []), set(autre.get("fermes") or [])


def ordre_d_un_autre(ent, entite, etat, maintenant):
    """Vrai si cet état suit de moins de 3 min un ordre de l'autre système vers ce même état : ce n'est pas un geste."""
    ordre = as_dict(as_dict(ent.get("ordres_autres")).get(entite))
    if ordre.get("etat") != etat:
        return False
    moment = parse_time(as_dict(ent.get("changements")).get(entite), maintenant.tzinfo) or maintenant
    # L'heure du changement compte, pas celle où on le voit : un geste fait après un ordre resté sans effet reste un geste.
    attentes = [minutes_depuis(ordre.get("h"), moment)]
    return any([a is not None and 0 <= a <= RECONNAISSANCE_COMMANDE_MIN for a in attentes])


# ============================================================
# PRÉVISION THERMIQUE D'UNE PIÈCE
# ============================================================

def vitrages_de_piece(cfg, piece, ent):
    """Vitrages de la pièce et part découverte de chacun pour la prévision « soleil » : un volet piloté est supposé
    ouvert (c'est ce que l'on évalue) ; un volet non piloté reste dans sa position actuelle (ouvert : 1, fermé : sa
    transmission). Renvoie (vitrages, parts)."""
    vitrages = []
    parts = []
    for entite, v in cfg["volets"].items():
        if v["piece"] != piece:
            continue
        etat = (ent["etats"].get(entite) or (None, None))[0]
        for vitrage in v["vitrages"]:
            vitrages.append(vitrage)
            if not v.get("pilote") and etat == "closed":
                transmission = safe_float(vitrage[2]) if len(vitrage) > 2 else None
                parts.append(TRANSMISSION_DEFAUT if transmission is None else transmission)
            else:
                parts.append(1.0)
    return vitrages, parts


def maximum_prevu(piece, vitrages, parts, maintenant, previsions, exterieur, nuages, horizon_h, serie_nuages,
                  latitude, longitude):
    """(température maximale prévue, heure du maximum) sur l'horizon si les volets pilotés restent ouverts.

    Le gain solaire de la pièce est celui que le moteur a appris (°C/h par kW reçu). Sans modèle : (None, None)."""
    temperature = safe_float(piece.get("temperature"))
    k = safe_float(piece.get("k"))
    g = safe_float(piece.get("g_solaire"))
    apports = safe_float(piece.get("apports_internes")) or 0.0
    if temperature is None or k is None:
        return None, None
    pas = PAS_PREVISION_MIN / 60.0
    valeur = temperature
    maximum = temperature
    heure_max = maintenant
    etapes = int(horizon_h / pas)
    exterieurs = serie_exterieure(previsions, exterieur, pas, etapes)
    for etape in range(etapes):
        heures = pas * (etape + 0.5)
        moment = maintenant + timedelta(hours=heures)
        dehors = exterieurs[etape]
        solaire = 0.0
        nuages_prevus = nuages_a(serie_nuages or [], heures, nuages)
        if g is not None and nuages_prevus is not None and vitrages:
            solaire = g * exposition(vitrages, moment, nuages_prevus, latitude, longitude, parts)
        valeur += pas * (-k * (valeur - (dehors if dehors is not None else valeur)) + apports + solaire)
        if valeur > maximum:
            maximum = valeur
            heure_max = moment
    return round(maximum, 2), heure_max


# ============================================================
# ÉTAT DES VOLETS
# ============================================================

def etat_volet(ent, entite):
    """(état, position) : état 'open', 'closed', 'mouvement' (en course) ou None (indisponible)."""
    etat, position = ent["etats"].get(entite) or (None, None)
    if etat in (None, "unknown", "unavailable"):
        return None, position
    if etat in ("opening", "closing"):
        return "mouvement", position
    return str(etat), position


def etat_reference(entite, mv, ent):
    """État servant de base à la décision. En pilotage réel : l'état physique. Sans commande réelle : celui qu'auraient
    produit nos ordres, pour que le journal montre une journée cohérente sans prendre nos ordres pour une action
    manuelle."""
    etat, position = etat_volet(ent, entite)
    if ent["reel"] or etat == "mouvement" or etat is None:
        return etat, position
    simule = mv.get("etat_simule")
    if simule in ETATS_OUVRABLES:
        return simule, position
    return etat, position


def est_ouvert(etat, position):
    return etat == "open" or (position is not None and position > 10)


def premiere_ouverture_faite(cfg, ent, memoire, maintenant):
    """Une ouverture a-t-elle déjà eu lieu aujourd'hui ? (marque le début de la montée générale du matin)."""
    jour = maintenant.date().isoformat()
    if memoire.get("jour_ouverture") == jour:
        return True
    for entite in cfg["volets"]:
        etat, position = etat_volet(ent, entite)
        if est_ouvert(etat, position):
            memoire["jour_ouverture"] = jour
            memoire["ouverture_matin"] = iso(maintenant)
            return True
    return False


def montee_du_matin(memoire, maintenant):
    """Sommes-nous dans la montée générale des volets du matin ?"""
    if memoire.get("jour_ouverture") != maintenant.date().isoformat():
        return True
    ecoule = minutes_depuis(memoire.get("ouverture_matin"), maintenant)
    return ecoule is not None and ecoule <= FENETRE_OUVERTURE_MATIN_MIN


def heure_min_ouverture(volet, cfg, maintenant):
    """Heure au plus tôt de l'ouverture automatique de ce volet, aujourd'hui."""
    if volet["chambre"]:
        heure, minute = heure_hhmm(cfg.get("heure_chambres"), HEURE_CHAMBRES_DEFAUT)
    else:
        heure, minute = heure_hhmm(cfg.get("heure_vie"), HEURE_VIE_DEFAUT)
    return maintenant.replace(hour=heure, minute=minute, second=0, microsecond=0)


# ============================================================
# DÉCISION PAR VOLET
# ============================================================

def raison_gains(temperature, plafond, maximum, heure_max, periode):
    """(gains souhaités, raison en langage courant). En période froide le soleil entre toujours, quelles que soient la
    consigne et la température de la pièce. En période chaude, jamais d'apport recherché ; None si la température de la
    pièce est inconnue."""
    if periode != CHAUDE:
        return True, "période froide : le soleil entre toujours"
    if temperature is None:
        return None, "température de la pièce inconnue"
    if temperature >= plafond:
        return False, "déjà %s °C pour un plafond de %s °C" % (nombre(temperature), nombre(plafond))
    if maximum is not None and maximum > plafond:
        quand = (" à " + heure_texte(heure_max)) if heure_max is not None else ""
        return False, "%s °C prévus%s, au-dessus du plafond de %s °C" % (nombre(maximum), quand, nombre(plafond))
    return False, "période chaude : pas d'apport solaire recherché"


def decider_volet(entite, cfg, ent, ctx, mv, maintenant):
    """Décision pour un volet piloté : dictionnaire publié (`souhait` = 'open', 'closed' ou l'état actuel)."""
    v = cfg["volets"][entite]
    piece = v["piece"]
    vitrages = v["vitrages"]
    lat, lon = cfg["latitude"], cfg["longitude"]
    etat, position = etat_reference(entite, mv, ent)
    base = {"libelle": v["libelle"], "piece": piece, "etat": etat, "position": position,
            "ouvertures_externes_du_jour": int(mv.get("ouvertures_externes", 0)),
            "veto_disponible": not bool(mv.get("veto_utilise", False))}
    if etat == "mouvement":
        base.update({"expose": None, "souhait": None, "motif": "volet en mouvement, décision reportée"})
        return base
    if etat is None:
        base.update({"expose": None, "souhait": None, "motif": "volet indisponible, ignoré"})
        return base

    solaire = exposition(vitrages, maintenant, ent.get("nuages"), lat, lon)
    bientot = exposition(vitrages, maintenant + timedelta(minutes=ANTICIPATION_MIN), ent.get("nuages"), lat, lon)
    expose = (exposition_geometrique(vitrages, maintenant, lat, lon)
              or exposition_geometrique(vitrages, maintenant + timedelta(minutes=ANTICIPATION_MIN), lat, lon))
    apport_significatif = max(solaire, bientot) > SEUIL_FERMETURE_KW

    infos = as_dict(ent["pieces"].get(piece))
    temperature = safe_float(infos.get("temperature"))
    maximum, heure_max = ctx["maximums"].get(piece, (None, None))
    plafond = ctx["plafond"]
    gains_voulus, raison = raison_gains(temperature, plafond, maximum, heure_max, ctx["periode"])

    fct = ctx.get("fonctions") or {}
    solaire_actif = fct.get("solaire", True)
    delegues, gardes = volets_delegues(ent)
    delegue = entite in delegues
    garde_ferme = entite in gardes
    prevu = as_dict(ctx.get("protections")).get(entite)
    if delegue:
        solaire_actif, gains_voulus, prevu = False, True, None
        raison = "le soleil est géré par « Protection thermique »"
    elif prevu is not None:
        expose, gains_voulus, raison = prevu["en_face"], not prevu["fermer"], prevu["raison"]
    if prevu is None and ctx.get("protections_actives"):
        a_fermer = False                 # pas de plan pour ce volet : la limite d'une autre pièce ne le ferme pas
    else:
        a_fermer = prevu["fermer"] if prevu is not None else gains_voulus is False and expose and apport_significatif
    souhait = etat
    motif = "aucun changement"
    ferme_par_nous = bool(mv.get("ferme_par_nous"))
    if gains_voulus is None:
        motif = "température de la pièce inconnue : aucune action"
    elif delegue:
        motif = raison
    elif not solaire_actif:
        # Protection solaire éteinte : plus aucune fermeture pour le soleil ; un volet que nous avions fermé est rouvert.
        if ferme_par_nous:
            souhait, motif = "open", "protection solaire désactivée : volet rouvert"
    elif a_fermer:
        souhait, motif = "closed", "soleil sur la vitre, " + raison
        if etat == "open" and mv.get("veto_actif"):
            motif = "ouverture du matin refermée : soleil sur la vitre, " + raison
    elif not expose and ferme_par_nous:
        # Réouverture seulement quand le soleil a quitté la façade : un nuage de passage ne fait pas bouger le volet.
        souhait, motif = "open", "le soleil a quitté la vitre"
    elif prevu is not None and expose and ferme_par_nous:
        libre = minutes_depuis(mv.get("sans_besoin_depuis"), maintenant)
        if libre is not None and libre >= SANS_BESOIN_MIN and prevu["reste_h"] >= SOLEIL_RESTANT_MIN_H:
            souhait, motif = "open", "le soleil peut entrer : " + raison
        else:
            motif = "soleil encore en face : on reste fermé pour l'instant"
    elif expose and gains_voulus and ferme_par_nous:
        souhait, motif = "open", "apport solaire souhaité : " + raison
    elif expose and not apport_significatif and ferme_par_nous:
        motif = "ciel couvert mais soleil toujours en face : on reste fermé"

    ouverture_min = heure_min_ouverture(v, cfg, maintenant)
    deja_ouvert = mv.get("ouvert_le") == maintenant.date().isoformat()
    protection = solaire_actif and a_fermer
    # Ne pas ouvrir un volet qu'il faudrait refermer dans les deux heures : au lever du soleil, une façade pas encore
    # « exposée » (soleil trop bas) le sera peu après.
    bientot_expose = False
    for decalage in (30, 60, 90, 120):
        if exposition_geometrique(vitrages, maintenant + timedelta(minutes=decalage), lat, lon):
            bientot_expose = True
    if prevu is not None:
        protection_prochaine = solaire_actif and prevu["bientot"]
    else:
        protection_prochaine = solaire_actif and gains_voulus is False and bientot_expose
    if (gains_voulus is not None and etat == "closed" and souhait == "closed"
            and not deja_ouvert and protection_prochaine and not ferme_par_nous):
        motif = "reste fermé : le soleil arrivera sur cette façade dans les 2 h"
    if (gains_voulus is not None and etat == "closed" and souhait == "closed"
            and not deja_ouvert and not protection and not protection_prochaine and not ferme_par_nous):
        if not fct.get("matin", True):
            motif = "ouverture du matin désactivée"
        elif delegue:
            souhait, motif = "open", "ouverture du matin"
        elif gains_voulus and expose:
            souhait, motif = "open", "ouverture du matin : le soleil est le bienvenu"
        else:
            souhait, motif = "open", "ouverture du matin : lumière sans risque de surchauffe"

    absence = ctx.get("absence") or []
    maintien_absence = bool(absence) and not v.get("ouvert_absence")
    if maintien_absence:
        souhait, motif = "closed", "absence (%s en Absent) : volet maintenu fermé" % ", ".join(absence)

    # Interdits, du plus important au moins important : le premier trouvé gagne.
    blocage = None
    manuel = minutes_depuis(mv.get("manuel_depuis"), maintenant)
    if fct.get("humain", True) and manuel is not None and manuel < RESPECT_MANUEL_H * 60:
        blocage = "action manuelle il y a %d min (on n'y touche pas pendant %d h)" % (int(manuel), int(RESPECT_MANUEL_H))
    if blocage is None and ctx["hauteur_soleil"] < ELEVATION_NUIT and souhait == "open":
        blocage = "nuit : pas de réouverture automatique"
    if blocage is None and garde_ferme and souhait == "open":
        blocage = GARDE_PAR_AUTRE
    if blocage is None and ctx.get("soir_ferme") and souhait == "open" and etat == "closed":
        blocage = "fermeture du soir faite : pas de réouverture avant demain"
    if blocage is None and souhait == "open" and etat == "closed" and maintenant < ouverture_min:
        blocage = "ouverture automatique pas avant %s" % ouverture_min.strftime("%H:%M")
    veto = souhait == "closed" and etat == "open" and bool(mv.get("veto_actif"))
    attente = minutes_depuis(mv.get("derniere_commande"), maintenant)
    if (blocage is None and attente is not None and attente < ATTENTE_ENTRE_MOUVEMENTS_MIN
            and souhait != etat and not veto):
        blocage = "délai entre mouvements (encore %d min)" % int(ATTENTE_ENTRE_MOUVEMENTS_MIN - attente)
    if blocage is None and int(mv.get("mouvements_jour", 0)) >= MOUVEMENTS_MAX_JOUR:
        blocage = "nombre de mouvements du jour atteint"
    if blocage is not None and souhait != etat:
        motif = blocage
        souhait = etat

    # Pourquoi ce volet est (ou sera) fermé : « soleil » est la seule vraie protection solaire ; l'absence, la nuit et le
    # soir sont des fermetures voulues pour d'autres raisons et ne comptent pas comme protection.
    ferme_pour = None
    if souhait == "closed":
        if maintien_absence:
            ferme_pour = "absence"
        elif protection or protection_prochaine or garde_ferme:
            ferme_pour = "soleil"
        else:
            ferme_pour = "nuit_soir"
    base.update({
        "periode": ctx["periode"],
        "ferme_pour": ferme_pour,
        "etat_physique": etat_volet(ent, entite)[0],
        "expose": expose,
        "apport_significatif": apport_significatif,
        "apport_kw": solaire,
        "temperature_piece": temperature,
        "maximum_prevu": maximum,
        "heure_maximum": iso(heure_max),
        "gains_souhaites": gains_voulus,
        "raison_gains": raison,
        "souhait": souhait,
        "motif": motif,
        "ferme_par_nous": ferme_par_nous,
        "maintien_absence": maintien_absence,
        "ouverture_au_plus_tot": ouverture_min.strftime("%H:%M"),
    })
    return base


# ============================================================
# COMMANDES ET ACTIONS MANUELLES
# ============================================================

def commander(entite, souhait, mv, v, ent, memoire, maintenant, motif, commandes):
    """Note l'ordre (volet à ouvrir ou fermer). Sans pilotage réel, seul le journal « aurait… » est écrit.
    Renvoie True si un ordre est compté."""
    if souhait is None or souhait == etat_reference(entite, mv, ent)[0]:
        return False
    ferme = souhait == "closed"
    if ent["reel"]:
        commandes.append((entite, "close_cover" if ferme else "open_cover"))
        journaliser(memoire, maintenant, ("Fermeture de %s : %s" if ferme else "Ouverture de %s : %s") % (v["libelle"], motif))
        mv["etat_commande"] = souhait
        # Notre ordre devient l'état de référence : une ouverture ultérieure sera bien vue comme une action extérieure.
        mv["etat_observe"] = souhait
        memoire["derniere_commande_volets"] = iso(maintenant)
        # Mémoire de nos ordres, pour tous les volets : un changement d'état qui les suit n'est jamais un geste de la personne.
        memoire.setdefault("ordres", {})[entite] = {"h": iso(maintenant), "etat": souhait}
    else:
        journaliser(memoire, maintenant, ("Aurait fermé %s : %s" if ferme else "Aurait ouvert %s : %s") % (v["libelle"], motif))
        mv["etat_simule"] = souhait
    mv["ferme_par_nous"] = ferme
    mv["derniere_commande"] = iso(maintenant)
    mv["mouvements_jour"] = int(mv.get("mouvements_jour", 0)) + 1
    mv["veto_actif"] = False
    return True


def analyser_changement(entite, v, mv, memoire, ent, maintenant):
    """Suit les mouvements que nous n'avons pas commandés (action manuelle).

    Première ouverture externe alors que le soleil n'est pas souhaité, pendant la montée du matin : véto (on referme
    une fois). Ouverture répétée : voulue, on rend la main. Fermeture externe : on respecte aussi."""
    etat, _position = etat_volet(ent, entite)
    if etat is None or etat == "mouvement":
        return
    precedent = mv.get("etat_observe")
    mv["etat_observe"] = etat
    if precedent is None or precedent == etat:
        return
    attente = minutes_depuis(mv.get("derniere_commande"), maintenant)
    de_nous = attente is not None and attente <= RECONNAISSANCE_COMMANDE_MIN and mv.get("etat_commande") == etat
    if de_nous:
        return
    if ordre_d_un_autre(ent, entite, etat, maintenant):
        mv.update({"etat_commande": None, "ferme_par_nous": False, "veto_actif": False})
        return
    memoire["derniere_action_manuelle"] = iso(maintenant)
    heures = int(RESPECT_MANUEL_H)
    if etat == "open":
        compte = int(mv.get("ouvertures_externes", 0)) + 1
        mv["ouvertures_externes"] = compte
        mv["etat_commande"] = None
        mv["ferme_par_nous"] = False
        if compte == 1 and montee_du_matin(memoire, maintenant) and not mv.get("veto_utilise"):
            mv["veto_actif"] = True
            mv["veto_utilise"] = True
            journaliser(memoire, maintenant, "%s ouvert pour la montée du matin : refermé une fois si le soleil "
                        "réchauffe trop la pièce" % v["libelle"])
        else:
            mv["veto_actif"] = False
            mv["manuel_depuis"] = iso(maintenant)
            journaliser(memoire, maintenant, "%s ouvert à la main : on n'y touche plus pendant %d h" % (v["libelle"], heures))
        return
    mv["manuel_depuis"] = iso(maintenant)
    mv["etat_commande"] = None
    mv["ferme_par_nous"] = False
    journaliser(memoire, maintenant, "%s fermé à la main : on n'y touche plus pendant %d h" % (v["libelle"], heures))


# ============================================================
# SOIR
# ============================================================

def coucher_soleil(maintenant, latitude, longitude):
    """Heure du coucher du soleil aujourd'hui (le soleil passe sous l'horizon), balayage de l'après-midi."""
    moment = maintenant.replace(hour=15, minute=0, second=0, microsecond=0)
    fin = maintenant.replace(hour=23, minute=55, second=0, microsecond=0)
    while moment < fin:
        if position_soleil(moment, latitude, longitude)[0] < 0:
            return moment
        moment += timedelta(minutes=BALAYAGE_COUCHER_PAS_MIN)
    return fin


def lever_soleil(maintenant, latitude, longitude):
    """Heure du lever du soleil aujourd'hui (le soleil passe au-dessus de l'horizon), balayage de la matinée ; None si le
    soleil ne se lève pas avant midi."""
    moment = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    fin = maintenant.replace(hour=12, minute=0, second=0, microsecond=0)
    while moment < fin:
        if position_soleil(moment, latitude, longitude)[0] >= ELEVATION_NUIT:
            return moment
        moment += timedelta(minutes=BALAYAGE_COUCHER_PAS_MIN)
    return None


def lever_du_jour(memoire, maintenant, cfg):
    """Lever du soleil du jour (None s'il n'y en a pas), calculé une fois par jour."""
    jour = maintenant.date().isoformat()
    cache = as_dict(memoire.get("lever"))
    if cache.get("jour") == jour:
        return parse_time(cache.get("h"), maintenant.tzinfo)
    valeur = lever_soleil(maintenant, cfg["latitude"], cfg["longitude"])
    memoire["lever"] = {"jour": jour, "h": iso(valeur)}
    return valeur


def coucher_du_jour(memoire, maintenant, cfg):
    """Coucher du soleil du jour, calculé une fois par jour."""
    jour = maintenant.date().isoformat()
    cache = as_dict(memoire.get("coucher"))
    if cache.get("jour") == jour:
        valeur = parse_time(cache.get("h"), maintenant.tzinfo)
        if valeur is not None:
            return valeur
    valeur = coucher_soleil(maintenant, cfg["latitude"], cfg["longitude"])
    memoire["coucher"] = {"jour": jour, "h": iso(valeur)}
    return valeur


def personne_aujourdhui(memoire, maintenant, avec_presence=True):
    """(personne n'est passée, indices) : aucune action manuelle sur un volet ni présence détectée depuis le matin
    (la présence n'est regardée que si la fonction « prise en compte de la présence » est active)."""
    debut = maintenant.replace(hour=DEBUT_JOURNEE_H, minute=0, second=0, microsecond=0)
    indices = []
    action = parse_time(memoire.get("derniere_action_manuelle"), maintenant.tzinfo)
    if action is not None and action >= debut:
        indices.append("volet bougé à la main à %s" % action.strftime("%H:%M"))
    presence = parse_time(memoire.get("derniere_presence"), maintenant.tzinfo) if avec_presence else None
    if presence is not None and presence >= debut:
        indices.append("présence détectée à %s" % presence.strftime("%H:%M"))
    return len(indices) == 0, indices


def decalage_soir(cfg):
    """Minutes avant le coucher du soleil où les volets se ferment (négatif : après le coucher)."""
    avant = safe_float(cfg.get("soir_avant_min"))
    return SOIR_AVANT_DEFAUT_MIN if avant is None else avant


def fermeture_du_soir(cfg, ent, memoire, maintenant, commandes, fct=None, absence=None):
    """Une fois par soir : ferme les volets pilotés encore ouverts si personne n'est venu (ou si une absence est au
    calendrier). `fct` : fonctions actives ; `absence` : zones en Absent à prendre en compte."""
    fct = fct or fonctions_effectives(cfg.get("fonctions"))
    if not fct["soir"]:
        memoire["fermeture_soir_prevue"] = None
        return
    if absence is None:
        absence = (ent.get("absence") or []) if fct["absence"] else []
    jour = maintenant.date().isoformat()
    heure_fermeture = coucher_du_jour(memoire, maintenant, cfg) - timedelta(minutes=decalage_soir(cfg))
    memoire["fermeture_soir_prevue"] = heure_fermeture.strftime("%H:%M")
    if maintenant < heure_fermeture or memoire.get("fermeture_soir_jour") == jour:
        return
    memoire["fermeture_soir_jour"] = jour
    personne, indices = personne_aujourdhui(memoire, maintenant, fct["presence"])
    if absence:
        personne, indices = True, ["absence au calendrier (%s)" % ", ".join(absence)] + indices
    if not personne:
        journaliser(memoire, maintenant, "Fermeture du soir annulée : quelqu'un est là (%s)" % ", ".join(indices))
        return
    volets_memoire = memoire.setdefault("volets", {})
    fermes = []
    for entite, v in cfg["volets"].items():
        if not v.get("pilote"):
            continue
        mv = volets_memoire.setdefault(entite, {})
        if etat_reference(entite, mv, ent)[0] != "open":
            continue
        mv["derniere_commande"] = None      # pas de délai entre mouvements pour la fermeture du soir
        memoire["fermeture_soir_faite"] = jour
        if commander(entite, "closed", mv, v, ent, memoire, maintenant,
                     "fermeture du soir, personne de la journée" if not absence else "fermeture du soir, absence au calendrier",
                     commandes):
            # Fermeture de nuit et non protection solaire : le lendemain, la réouverture suit les règles du matin.
            mv["ferme_par_nous"] = False
            fermes.append(v["libelle"])
    if not fermes:
        journaliser(memoire, maintenant, "Fermeture du soir : rien à fermer")


# ============================================================
# PASSAGE COMPLET
# ============================================================

def remise_a_zero_du_jour(memoire, maintenant, cfg=None):
    jour = maintenant.date().isoformat()
    if memoire.get("jour_compteurs") == jour:
        return
    memoire["jour_compteurs"] = jour
    volets = as_dict((cfg or {}).get("volets"))
    for entite, mv in as_dict(memoire.get("volets")).items():
        if isinstance(mv, dict):
            mv["mouvements_jour"] = 0
            mv["ouvertures_externes"] = 0
            mv["veto_utilise"] = False
            mv["veto_actif"] = False
            if volets and not as_dict(volets.get(entite)).get("pilote"):
                mv["etat_simule"] = None        # un volet non piloté n'a pas d'état simulé d'un jour à l'autre


def pieces_concernees(cfg):
    """Pièces qui ont au moins un volet déclaré (pilotées ou non), dans l'ordre des volets."""
    pieces = []
    for v in cfg["volets"].values():
        if v["piece"] not in pieces:
            pieces.append(v["piece"])
    return pieces


def pieces_pilotees(cfg):
    pieces = []
    for v in cfg["volets"].values():
        if v.get("pilote") and v["piece"] not in pieces:
            pieces.append(v["piece"])
    return pieces


def noms_des_pieces(cfg):
    noms = {}
    for v in cfg["volets"].values():
        noms.setdefault(v["piece"], v.get("nom_piece") or v["piece"])
    return noms


# ============================================================
# GESTES DE LA PERSONNE ET CHAÎNES
# ============================================================

def detecter_gestes(cfg, ent, memoire, maintenant):
    """[(entité, 'open' | 'closed')] : changements d'état d'un volet déclaré qui ne suivent pas un de nos ordres, vus
    depuis le passage précédent. Aucun geste n'est déduit si le passage précédent est trop ancien (états périmés).
    Un volet non piloté bougé à la main compte comme « quelqu'un est passé » pour la fermeture du soir."""
    vus = memoire.setdefault("vus", {})
    ordres = as_dict(memoire.get("ordres"))
    precedent_passage = minutes_depuis(memoire.get("maj"), maintenant)
    recent = precedent_passage is not None and 0 <= precedent_passage <= ANCIENNETE_MAX_GESTES_MIN
    gestes = []
    volets_memoire = memoire.setdefault("volets", {})
    for entite, v in cfg["volets"].items():
        pilote = bool(v.get("pilote"))
        mv = as_dict(volets_memoire.get(entite))
        if not pilote and ent["reel"]:
            mv["etat_simule"] = None
        etat, _position = etat_volet(ent, entite)
        if etat not in ETATS_OUVRABLES:
            volets_memoire[entite] = mv
            continue
        avant = vus.get(entite)
        vus[entite] = etat
        ordre = as_dict(ordres.get(entite))
        attente = minutes_depuis(ordre.get("h"), maintenant)
        de_nous = (ent["reel"] and attente is not None and attente <= RECONNAISSANCE_COMMANDE_MIN
                   and ordre.get("etat") == etat)
        change = recent and avant in ETATS_OUVRABLES and avant != etat
        if change and ordre_d_un_autre(ent, entite, etat, maintenant):
            if not pilote and not ent["reel"]:
                mv["etat_simule"] = etat
        elif change and not de_nous:
            gestes.append((entite, etat))
            memoire.setdefault("gestes", {})[entite] = iso(maintenant)
            if not pilote:
                memoire["derniere_action_manuelle"] = iso(maintenant)
                mv["ferme_par_nous"] = False
                if not ent["reel"]:
                    mv["etat_simule"] = etat
        volets_memoire[entite] = mv
    return gestes


def minutes_du_jour(texte, defaut):
    heure, minute = heure_hhmm(texte, defaut)
    return heure * 60 + minute


def dans_plage(maintenant, debut, fin):
    """Vrai si l'heure est dans [début, fin[ ; une plage à cheval sur minuit (19:00 → 05:00) est permise."""
    minute = maintenant.hour * 60 + maintenant.minute
    if debut == fin:
        return True
    if debut < fin:
        return debut <= minute < fin
    return minute >= debut or minute < fin


def creneau_verification(regle, memoire, maintenant):
    """Clé du créneau de vérification périodique du soir qui vient de commencer, ou None. Un créneau n'est rendu qu'une fois,
    et seulement dans les `RETARD_CRENEAU_MAX_MIN` minutes qui suivent son heure. Créneaux : début, début + pas, … jusqu'à la
    fin comprise (la plage peut passer minuit)."""
    pas = safe_float(regle.get("verif_pas_min"))
    if pas is None or pas < 1:
        return None
    pas = int(pas)
    debut = minutes_du_jour(regle.get("verif_debut"), VERIF_SOIR_DEBUT_DEFAUT)
    fin = minutes_du_jour(regle.get("verif_fin"), VERIF_SOIR_FIN_DEFAUT)
    if fin < debut:
        fin += 1440
    minute = maintenant.hour * 60 + maintenant.minute
    decalage_jour = 0
    if minute < debut:
        minute += 1440
        decalage_jour = 1440
    creneau = debut + ((minute - debut) // pas) * pas
    if creneau > fin or minute - creneau >= RETARD_CRENEAU_MAX_MIN:
        return None
    minuit = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    cle = iso(minuit + timedelta(minutes=creneau - decalage_jour))
    suivi = memoire.setdefault("chaines", {})
    if suivi.get("verification_soir") == cle:
        return None
    suivi["verification_soir"] = cle
    return cle


def chainer(entite, souhait, motif, cfg, ent, memoire, maintenant, commandes, deja, fct, bavard=True):
    """Ordre donné par une chaîne à un volet. Mêmes règles que les autres décisions : jamais en pilotage réel éteint (le
    journal dit alors « aurait… »), pas un volet touché à la main il y a moins de 2 h (si cette fonction est active), 20 min
    entre deux mouvements, 12 mouvements par jour. Renvoie True si l'ordre est compté."""
    v = cfg["volets"][entite]
    volets_memoire = memoire.setdefault("volets", {})
    mv = as_dict(volets_memoire.get(entite))
    volets_memoire[entite] = mv
    etat = etat_reference(entite, mv, ent)[0]
    if entite in deja or etat is None or etat == "mouvement" or etat == souhait:
        return False
    refus = None
    if fct["humain"]:
        recents = [minutes_depuis(mv.get("manuel_depuis"), maintenant),
                   minutes_depuis(as_dict(memoire.get("gestes")).get(entite), maintenant)]
        recents = [m for m in recents if m is not None and 0 <= m < RESPECT_MANUEL_H * 60]
        if recents:
            refus = "geste de la main il y a %d min (on n'y touche pas pendant %d h)" % (int(min(recents)), int(RESPECT_MANUEL_H))
    if refus is None and souhait == "open" and entite in volets_delegues(ent)[1]:
        refus = GARDE_PAR_AUTRE
    attente = minutes_depuis(mv.get("derniere_commande"), maintenant)
    if refus is None and attente is not None and 0 <= attente < ATTENTE_ENTRE_MOUVEMENTS_MIN:
        refus = "délai entre mouvements (encore %d min)" % int(ATTENTE_ENTRE_MOUVEMENTS_MIN - attente)
    if refus is None and int(mv.get("mouvements_jour", 0)) >= MOUVEMENTS_MAX_JOUR:
        refus = "nombre de mouvements du jour atteint"
    if refus is not None:
        if bavard:
            journaliser(memoire, maintenant, "Chaîne : %s laissé tel quel, %s" % (v["libelle"], refus))
        return False
    if not commander(entite, souhait, mv, v, ent, memoire, maintenant, motif, commandes):
        return False
    deja.add(entite)
    if souhait == "closed":
        mv["ferme_par_nous"] = False                  # fermeture de nuit et non protection solaire
    elif (v.get("pilote") and montee_du_matin(memoire, maintenant) and not mv.get("veto_utilise")):
        # Comme une ouverture à la main pendant la montée du matin : refermée une fois si le soleil chauffe trop.
        mv["veto_actif"] = True
        mv["veto_utilise"] = True
    return True


def evaluer_chaines(cfg, ent, memoire, maintenant, gestes, commandes, fct):
    """Ouverture des volets le matin et fermeture des volets le soir (reprise générique des automatisations de la maison)."""
    if not (fct["chaine_matin"] or fct["chaine_soir"]):
        return
    volets = cfg["volets"]
    deja = set([e for e, _s in commandes])
    volets_memoire = memoire.setdefault("volets", {})
    if fct["chaine_matin"]:
        for regle in list(cfg.get("chaine_matin") or [])[:CHAINES_MATIN_MAX]:
            regle = as_dict(regle)
            declencheurs = [e for e in regle.get("declencheurs") or [] if e in volets]
            cibles = [e for e in regle.get("cibles") or [] if e in volets]
            jours = regle.get("jours") or []
            if not declencheurs or not cibles or (jours and JOURS[maintenant.weekday()] not in jours):
                continue
            debut = minutes_du_jour(regle.get("debut"), CHAINE_MATIN_DEBUT_DEFAUT)
            fin = minutes_du_jour(regle.get("fin"), CHAINE_MATIN_FIN_DEFAUT)
            if not dans_plage(maintenant, debut, fin):
                continue
            for entite, etat in gestes:
                if etat != "open" or entite not in declencheurs:
                    continue
                for cible in cibles:
                    if cible != entite:
                        chainer(cible, "open", "chaîne du matin, %s ouvert à la main" % volets[entite]["libelle"],
                                cfg, ent, memoire, maintenant, commandes, deja, fct)
    regle = as_dict(cfg.get("chaine_soir"))
    surveilles = [e for e in regle.get("surveilles") or [] if e in volets]
    dernier = regle.get("dernier")
    if not fct["chaine_soir"] or not surveilles or dernier not in volets:
        return
    cause = None
    periodique = False
    debut = minutes_du_jour(regle.get("debut"), CHAINE_SOIR_DEBUT_DEFAUT)
    fin = minutes_du_jour(regle.get("fin"), CHAINE_SOIR_FIN_DEFAUT)
    if dans_plage(maintenant, debut, fin):
        for entite, etat in gestes:
            if etat == "closed" and entite in surveilles:
                cause = "%s fermé à la main" % volets[entite]["libelle"]
    if cause is None and not commande_en_cours(memoire, maintenant) and creneau_verification(regle, memoire, maintenant):
        cause = "vérification de %s" % heure_longue(maintenant)
        periodique = True
    if cause is None:
        return
    for entite in surveilles:
        if etat_reference(entite, as_dict(volets_memoire.get(entite)), ent)[0] != "closed":
            return
    if etat_reference(dernier, as_dict(volets_memoire.get(dernier)), ent)[0] != "open":
        return
    chainer(dernier, "closed", "chaîne du soir, " + cause, cfg, ent, memoire, maintenant, commandes, deja, fct,
            bavard=not periodique)


# ============================================================
# HORAIRES DU JOUR
# ============================================================

def horaires_du_jour(cfg, memoire, maintenant, fct):
    """Heures d'ouverture et de fermeture prévues aujourd'hui, en phrases (heures locales) : {lever_soleil,
    coucher_soleil, ouverture: [phrases], fermeture: phrase}."""
    lever = lever_du_jour(memoire, maintenant, cfg)
    coucher = coucher_du_jour(memoire, maintenant, cfg)
    resultat = {"lever_soleil": lever.strftime("%H:%M") if lever is not None else None,
                "coucher_soleil": coucher.strftime("%H:%M"), "ouverture": [], "fermeture": None}
    groupes = (("Pièces de vie", False, cfg.get("heure_vie"), HEURE_VIE_DEFAUT),
               ("Chambres", True, cfg.get("heure_chambres"), HEURE_CHAMBRES_DEFAUT))
    for nom, chambre, reglage, defaut in groupes:
        if not [v for v in cfg["volets"].values() if v.get("pilote") and bool(v.get("chambre")) == chambre]:
            continue
        if not fct["matin"]:
            resultat["ouverture"].append("%s : ouverture automatique désactivée." % nom)
            continue
        heure, minute = heure_hhmm(reglage, defaut)
        minimale = maintenant.replace(hour=heure, minute=minute, second=0, microsecond=0)
        if lever is None:
            resultat["ouverture"].append("%s : au plus tôt %s, le soleil ne se lève pas ce matin." % (nom, heure_longue(minimale)))
            continue
        voulue = max(minimale, lever)
        resultat["ouverture"].append("%s : à partir de %s (au plus tôt %s, lever du soleil %s)."
                                     % (nom, heure_longue(voulue), heure_longue(minimale), heure_longue(lever)))
    if not fct["soir"]:
        resultat["fermeture"] = "Fermeture du soir désactivée."
        return resultat
    avant = decalage_soir(cfg)
    fermeture = coucher - timedelta(minutes=avant)
    minutes = int(abs(avant))
    if avant > 0:
        detail = "coucher du soleil %s moins %d min" % (heure_longue(coucher), minutes)
    elif avant < 0:
        detail = "coucher du soleil %s plus %d min" % (heure_longue(coucher), minutes)
    else:
        detail = "coucher du soleil"
    resultat["fermeture"] = "%s : %s." % (heure_longue(fermeture), detail)
    return resultat


# ============================================================
# PASSAGE COMPLET
# ============================================================

def cycle(cfg, ent, memoire):
    """Un passage : décide, met `memoire` à jour et renvoie `(commandes, publication)`.

    `commandes` : [(entité, 'open_cover' | 'close_cover')] à envoyer (vide hors pilotage réel). `publication` :
    dictionnaire à publier (régimes, décisions, soir…)."""
    maintenant = ent["maintenant"]
    lat, lon = cfg["latitude"], cfg["longitude"]
    fct = fonctions_effectives(cfg.get("fonctions"))
    volets_memoire = memoire.setdefault("volets", {})
    remise_a_zero_du_jour(memoire, maintenant, cfg)
    noter_temperatures(ent, memoire, maintenant)
    noter_pieces(ent, memoire)
    commandes = []
    gestes = detecter_gestes(cfg, ent, memoire, maintenant)

    previsions = ent.get("previsions") or []
    exterieur = ent.get("exterieur")
    serie_nuages = ent.get("serie_nuages") or []
    pieces = pieces_concernees(cfg)
    protection = ent.get("protection") if periode_choisie(cfg) == "auto" else None
    maximums = {}
    if protection:
        periode, raison_periode = periode_du_plan(protection, ent, cfg, memoire, maintenant)
        depuis = memoire["periode_plan"]["depuis"]
        limites = [p["limite"] for p in protection["pieces"].values() if p["protege"]]
        plafond, durci = (min(limites) if limites else None), False
        for piece, p in protection["pieces"].items():
            maximums[piece] = (p["sans"], p["heure"])
    else:
        periode, raison_periode = determiner_periode(cfg, ent, memoire, maintenant)
        depuis = as_dict(memoire.get("periode")).get("depuis")
        plafond, durci = plafond_confort(periode, previsions, cfg)
    if not protection and periode == CHAUDE:
        for piece in pieces:
            infos = as_dict(ent["pieces"].get(piece))
            vitrages, parts = vitrages_de_piece(cfg, piece, ent)
            maximums[piece] = maximum_prevu(infos, vitrages, parts, maintenant, previsions, exterieur, ent.get("nuages"),
                                            HORIZON_PREVISION_H, serie_nuages, lat, lon)
    hauteur, azimut = position_soleil(maintenant, lat, lon)

    absence = (ent.get("absence") or []) if fct["absence"] else []
    if absence and not memoire.get("absence_depuis"):
        memoire["absence_depuis"] = iso(maintenant)
        journaliser(memoire, maintenant, "Absence au calendrier (%s) : seuls les volets cochés restent ouverts, "
                    "les autres sont maintenus fermés" % ", ".join(absence))
    elif not absence and memoire.get("absence_depuis"):
        memoire["absence_depuis"] = None
        journaliser(memoire, maintenant, "Fin de l'absence : pilotage habituel")

    ctx = {"periode": periode, "maximums": maximums, "plafond": plafond,
           "protections": protection["volets"] if protection else {}, "protections_actives": bool(protection), "hauteur_soleil": hauteur, "fonctions": fct, "absence": absence,
           "soir_ferme": memoire.get("fermeture_soir_faite") == maintenant.date().isoformat()}
    premiere_ouverture_faite(cfg, ent, memoire, maintenant)

    decisions = {}
    for entite, v in cfg["volets"].items():
        if not v.get("pilote"):
            continue
        mv = as_dict(volets_memoire.get(entite))
        physique = etat_volet(ent, entite)[0]
        if etat_volet(ent, entite)[0] is None:
            journal_indisponible(memoire, mv, v, maintenant)
        if ent["reel"]:
            analyser_changement(entite, v, mv, memoire, ent, maintenant)
            mv["etat_simule"] = None
        else:
            # Sans commande réelle : un geste réel de la personne (volet fermé le soir, ouvert le matin) devient le
            # nouvel état virtuel ; nos ordres simulés ne sont jamais pris pour une action manuelle.
            precedent = mv.get("etat_observe")
            if physique in ETATS_OUVRABLES and precedent in ETATS_OUVRABLES and physique != precedent:
                mv["etat_simule"] = physique
                mv["ferme_par_nous"] = False
                if not ordre_d_un_autre(ent, entite, physique, maintenant):
                    memoire["derniere_action_manuelle"] = iso(maintenant)
            if physique in ETATS_OUVRABLES:
                mv["etat_observe"] = physique
        prevu = ctx["protections"].get(entite)
        if prevu is None or prevu["fermer"]:
            mv["sans_besoin_depuis"] = None
        elif not mv.get("sans_besoin_depuis"):
            mv["sans_besoin_depuis"] = iso(maintenant)
        if entite in volets_delegues(ent)[0]:
            mv["ferme_par_nous"] = False        # un autre système gère le soleil : ce volet suit les règles du matin et du soir
        decision = decider_volet(entite, cfg, ent, ctx, mv, maintenant)
        if decision["souhait"] is not None and decision["souhait"] != decision["etat"]:
            commander(entite, decision["souhait"], mv, v, ent, memoire, maintenant, decision["motif"], commandes)
        if decision.get("maintien_absence"):
            # Fermé pour l'absence, pas contre le soleil : au retour, la réouverture suit les règles du matin.
            mv["ferme_par_nous"] = False
        # Volet ouvert aujourd'hui (par nous ou par la personne) : l'ouverture du matin est faite.
        if etat_reference(entite, mv, ent)[0] == "open":
            mv["ouvert_le"] = maintenant.date().isoformat()
        decisions[entite] = decision
        volets_memoire[entite] = mv

    if fct["presence"] and ent.get("presence"):
        memoire["derniere_presence"] = iso(maintenant)
    fermeture_du_soir(cfg, ent, memoire, maintenant, commandes, fct, absence)
    evaluer_chaines(cfg, ent, memoire, maintenant, gestes, commandes, fct)
    personne, indices = personne_aujourdhui(memoire, maintenant, fct["presence"])
    horaires = horaires_du_jour(cfg, memoire, maintenant, fct)
    memoire["volets"] = volets_memoire
    memoire["maj"] = iso(maintenant)

    publication = {
        "periode": periode,
        "periode_raison": raison_periode,
        "periode_choisie": periode_choisie(cfg),
        "periode_depuis": depuis,
        "fonctions": fct,
        "plafond_confort": plafond,
        "plafond_durci_nuit_chaude": durci,
        "minimum_nocturne_prevu": minimum_nocturne(previsions),
        "soleil_hauteur": round(hauteur, 1),
        "soleil_azimut": round(azimut, 1),
        # Seules les fermetures pour le soleil sont des protections ; l'absence, la nuit et le soir sont à part.
        "protections_actives": [v["libelle"] for e, v in cfg["volets"].items()
                                if e in decisions and decisions[e].get("ferme_pour") == "soleil"],
        "nombre_protections": len([e for e in decisions if decisions[e].get("ferme_pour") == "soleil"]),
        "maintenus_fermes": [v["libelle"] for e, v in cfg["volets"].items()
                             if e in decisions and decisions[e].get("ferme_pour") in ("absence", "nuit_soir")],
        "personne_aujourdhui": personne,
        "indices_de_presence": indices,
        "fermeture_soir_prevue": memoire.get("fermeture_soir_prevue"),
        "lever_soleil": horaires["lever_soleil"],
        "coucher_soleil": horaires["coucher_soleil"],
        "ouverture_prevue": horaires["ouverture"],
        "fermeture_prevue": horaires["fermeture"],
        "absence_calendrier": absence,
        "volets": decisions,
    }
    return commandes, publication


def noter_temperatures(ent, memoire, maintenant):
    """Garde la dernière température connue de chaque pièce : elle sert quand son thermomètre ne répond plus."""
    connues = as_dict(memoire.get("temperatures"))
    for piece, infos in as_dict(ent.get("pieces")).items():
        valeur = safe_float(as_dict(infos).get("temperature"))
        if valeur is not None:
            connues[piece] = {"h": iso(maintenant), "t": valeur}
    memoire["temperatures"] = connues


def noter_pieces(ent, memoire):
    """Garde les pertes de chaleur de chaque pièce vues par temps froid : elles servent au plan le reste de l'année."""
    for piece, p in as_dict(as_dict(ent.get("protection")).get("pieces")).items():
        if as_dict(p).get("k_froid") is not None:
            memoire.setdefault("k_froid", {})[piece] = p["k_froid"]


def journal_indisponible(memoire, mv, v, maintenant):
    """Un volet indisponible est ignoré ; la ligne n'est écrite qu'une fois par jour pour ne pas remplir le journal."""
    jour = maintenant.date().isoformat()
    if mv.get("indisponible_note") != jour:
        mv["indisponible_note"] = jour
        journaliser(memoire, maintenant, "%s indisponible : ignoré" % v["libelle"])


def commande_en_cours(memoire, maintenant):
    """Vrai pendant COMMANDE_EN_COURS_S après le dernier ordre envoyé à un volet."""
    depuis = minutes_depuis(memoire.get("derniere_commande_volets"), maintenant)
    return depuis is not None and 0 <= depuis * 60.0 < COMMANDE_EN_COURS_S


# ============================================================
# VOLETS DÉCLARÉS DANS LES PIÈCES
# ============================================================

def vitrages_sans_volet(pieces):
    """{pièce: [(surface m², orientation °)]} des fenêtres sans volet déclaré : leur soleil réchauffe aussi la pièce."""
    res = {}
    for cle, _nom, donnees in pieces:
        for fenetre in as_dict(donnees).get("fenetres") or []:
            fenetre = as_dict(fenetre)
            surface = safe_float(fenetre.get("surface"))
            orientation = safe_float(fenetre.get("orientation"))
            if not fenetre.get("volet") and surface is not None and orientation is not None:
                res.setdefault(cle, []).append((surface, orientation))
    return res


def volets_declares(pieces):
    """Volets déclarés dans les fenêtres : {entité: {piece, nom_piece, vitrages}}.

    `pieces` : [(clé, nom, données de la pièce)] ; une fenêtre porte surface (m²), orientation (°, 0 nord, 90 est),
    volet (entité, facultatif) et transmission_volet_ferme (facultatif). Un volet qui couvre plusieurs fenêtres les
    regroupe dans `vitrages`."""
    res = {}
    for cle, nom, donnees in pieces:
        for fenetre in as_dict(donnees).get("fenetres") or []:
            fenetre = as_dict(fenetre)
            entite = fenetre.get("volet")
            surface = safe_float(fenetre.get("surface"))
            orientation = safe_float(fenetre.get("orientation"))
            if not entite or surface is None or orientation is None:
                continue
            transmission = safe_float(fenetre.get("transmission_volet_ferme"))
            if transmission is None:
                transmission = TRANSMISSION_DEFAUT
            fiche = res.setdefault(entite, {"piece": cle, "nom_piece": nom, "vitrages": []})
            fiche["vitrages"].append([surface, orientation, transmission])
    return res
