# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, pyscript_compile
import math
import chauffage_fiche
from datetime import datetime, timedelta


# ============================================================
# MODÈLE « AIR + DALLE »
#
# Le modèle apprend l'inertie de la dalle selon les conditions (météo, soleil, volets) et l'extrapole pour
# anticiper la chauffe (confort) et l'optimiser (gaz), sans retoucher le code.
#
# Par pièce, deux réservoirs :
#   dX/dt = (Q · u(t - θ) - X) / τ          X : chaleur que la dalle cède à l'air (°C/h)
#   dT/dt = X - k (T - Text) + apports + g · soleil
# u = eau chaude dans la pièce (relais en marche, vanne ouverte et tête qui le confirme), Q = apport de la dalle chargée,
# τ = temps de charge/décharge de la dalle, θ = délai d'arrivée de l'eau chaude. k, apports et g
# (soleil reçu selon la position réelle des volets) viennent d'apprentissage.py. La montée lente
# puis rapide, le retard et la dérive après l'arrêt ne sont plus des moyennes séparées : ils
# découlent de Q, τ, θ, et s'extrapolent à d'autres températures extérieures et à d'autres soleils.
#
# Apprentissage permanent : une grille de candidats (Q, τ, θ) est simulée en continu ; à chaque
# cycle de chauffe (de la mise en chauffe à 6 h après le dernier arrêt), chaque candidat est noté
# sur l'écart entre sa température simulée sans recalage et la température mesurée. Les notes se
# cumulent avec un oubli (demi-vie de 45 jours) : le modèle suit les saisons, tout l'hiver.
# Cycle perturbé (fenêtre, douche, cuisson, montée trop rapide pour la dalle) : écarté.
# Défaut de chauffe : le modèle n'apprend que s'il n'y a pas de défaut de chauffe. Mêmes conditions que le modèle
# actuel (apprentissage activé, pas de pause pour une panne ou un essai, 60 min de stabilisation ensuite), et aucun défaut vu par le régulateur pendant le cycle
# (chauffe sans effet, relais qui ne suit pas ou fermé à la main). Sinon le cycle est écarté, et l'évolution libre à
# 3 h n'est pas jugée. Défaut repéré après coup : service chauffage_modele_dalle_ecarter (cycles appris depuis une date).
#
# Phase 1 (en parallèle) : aucune commande. Le module publie ses prévisions et les compare à celles
# du modèle actuel (heure d'arrivée à la consigne, pic après l'arrêt, évolution libre à 3 h).
# Prise de main : après au moins JOURS_APPRENTISSAGE_MIN (7 par défaut, réglable) jours d'apprentissage depuis
# l'installation (jours où le module a tourné sans « apprentissage_bloque », absence ou non), et
# seulement s'il est plus précis (3 derniers cycles : arrivée ± 15 min, pic ± 0,1 °C, et écarts
# moyens inférieurs à ceux du modèle actuel). Le critère est calculé ici (`pret_a_prendre_la_main`).
# ============================================================

ETAT = "pyscript.chauffage_modele_dalle"
MEMOIRE = "pyscript.chauffage_modele_dalle_memoire"
REGULATEUR = "pyscript.chauffage_regulateur"
REGULATEUR_MEMOIRE = "pyscript.chauffage_regulateur_memoire"   # journal : têtes signalées (contrôle du pilotage)
MODELE = "pyscript.chauffage_modele"
SOLAIRE = "pyscript.chauffage_solaire_prevision"
PREVISIONS_METEO = "pyscript.chauffage_weather_forecast"

# Fiche de la maison (maison.yaml) : pièces, relais ; constantes qui dépendent de l'émetteur dans CONST.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
CONST = chauffage_fiche.constantes(FICHE)
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
RELAIS = FICHE["chaudiere"]["relais"]                         # None en commande « aucune »
COMMANDE = chauffage_fiche.commande_chaudiere(FICHE)         # « relais » (défaut) ou « aucune » (chaudière autonome)
MARCHE = FICHE["chaudiere"].get("marche")                    # « aucune » seulement : capteur de marche (facultatif)
PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
LEARNING_ENABLE = "input_boolean.chauffage_learning_enable"
LEARNING_GUARD = "pyscript.chauffage_learning_guard"
# Défauts de chauffe signalés dans le journal du régulateur : un cycle qui en contient un n'est pas appris.
# MINUTERIE_ECHUE (option « minuterie interne du relais ») n'y figure pas volontairement : le relais s'est ouvert seul
# à l'échéance et le régulateur l'a remis en marche, ce qui n'est pas un défaut de chauffe.
EVENEMENTS_DEFAUT = ["CHAUFFE_SANS_EFFET", "RELAIS_SANS_REPONSE", "RELAIS_FERME_HORS_PILOTAGE", "RELAIS_ARRET_SECURITE"]
# Derniers cycles appris gardés avec leur contribution, pour pouvoir les retirer si un défaut est repéré après coup.
CYCLES_APPRIS_GARDES = 4

ZONES = chauffage_fiche.zones_dalle(FICHE)    # {pièce: {sonde, humidite ou None}}

# Grille des candidats (Q, τ, θ), selon l'émetteur (plancher : 10 × 8 × 5 = 400 par pièce). Le délai de l'eau à la
# remontée de la pièce peut atteindre 1,3 à 2 h pour un plancher : la grille couvre alors θ jusqu'à 120 min, τ jusqu'à
# 6 h. Les candidats d'une ancienne grille, plus étroite, gardent leurs notes (migration par valeurs, voir migrer_piece).
GRILLE_Q = CONST["GRILLE_Q"]                  # °C/h
GRILLE_TAU = CONST["GRILLE_TAU"]              # h
GRILLE_THETA = CONST["GRILLE_THETA"]          # pas de 5 min
# Ancienne grille, gardée pour reconnaître et migrer la mémoire apprise.
ANCIENNE_GRILLE_TAU = [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.5]
ANCIENNE_GRILLE_THETA = [0, 6, 12]
PAS_MIN = 5.0
# Correctif M3 (D3) : la grille des plancher va jusqu'à θ = 24 pas (120 min) mais l'historique restait à 13 pas (65 min) :
# les candidats θ de 90 et 120 min ne voyaient jamais la commande de chauffe et ne pouvaient pas être retenus.
# L'historique couvre désormais le plus grand θ de la grille (+ 1 pas), avec 13 pas au minimum. Les mémoires déjà
# enregistrées (historique plus court) sont relues telles quelles et s'allongent d'un pas par passage.
HISTORIQUE_U = max(13, int(max(GRILLE_THETA)) + 1)   # pas gardés pour le délai θ
# Version de la migration des notes des candidats θ longs (clé « version_historique_u » de la mémoire de pièce).
VERSION_HISTORIQUE_U = 1
THETA_LONG_MIN = 13                   # θ (pas) des candidats qui ne voyaient pas la chauffe avec l'ancien historique
FENETRE_APRES_ARRET_MIN = CONST["FENETRE_APRES_ARRET_MIN"]   # cycle noté jusqu'à cette durée après le dernier arrêt
# Par temps froid, les relances se suivent à moins de 6 h : une nouvelle chauffe clôt le cycle dès que
# le pic de l'arrêt précédent est confirmé (ou 2 h après l'arrêt), et un cycle ne dépasse pas 24 h.
RELANCE_CLOT_APRES_MIN = CONST["RELANCE_CLOT_APRES_MIN"]
CYCLE_MAX_MIN = 1440.0
INITIALISATION_MIN = CONST["INITIALISATION_MIN"]   # état de la dalle inconnu au démarrage du module : pas de cycle avant ce délai
# ... sauf pour une pièce sans chauffe depuis 24 h avant le démarrage (plus de 5 fois le plus long temps de charge
# de la grille) : sa dalle n'a plus de chaleur stockée, l'état 0 est connu (cas d'un redémarrage juste avant la
# première remontée après une longue absence).
DALLE_VIDE_H = CONST["DALLE_VIDE_H"]
MESURES_MIN_CYCLE = 4
DEMI_VIE_JOURS = 45.0
SONDE_MUETTE_MIN = 120.0
# Perturbations (mêmes seuils qu'apprentissage.py)
HUMIDITE_RAPIDE = 8.0                 # points de %HR par heure
VITESSE_MAX_SANS_SOURCE = CONST["VITESSE_MAX_SANS_SOURCE"]   # °C/h : au-delà, ce n'est pas la dalle (four, plaques)
SAUT_MIN = 0.2                        # °C
# Comparaisons
ARRIVEE_SOUS_CIBLE = 0.2
# Arrivée comparée seulement pour une vraie montée (préchauffe) : sur une approche lente de quelques
# dixièmes, une erreur de 0,01 °C vaut 10 min et la comparaison n'aurait pas de sens.
# 0,5 -> 0,25. À 0,5, seules les montées de plus de 0,5 °C sous le seuil comptaient : en semaine les
# pièces partent de 19,0-19,5 et seuls les dimanches étaient comparés (2 arrivées sur 3 en un mois).
ARRIVEE_MONTEE_MIN = 0.25
PIC_BAISSE = 0.05
PIC_PLATEAU_MIN = 60.0
PREVISION_LIBRE_H = 3.0
PREVISION_LIBRE_PERIODE_MIN = 30.0
COMPARAISONS_MAX = 20
HORIZON_SIMULATION_H = CONST["HORIZON_SIMULATION_H"]   # comme PRECHAUFFE_MAX_H du régulateur
# Perturbations passagères : le cycle est tronqué au relevé qui la révèle au lieu d'être écarté en entier.
PERTURBATIONS_PASSAGERES = ["humidite_rapide", "montee_rapide"]
# Mesures mises de côté par le régulateur : changement de piles (T - 10 à
# T + 30 min) et variation brusque en attente (>= SAUT_BRUSQUE_C en moins de SAUT_DELAI_MAX_MIN, confirmée après
# 30 min). Mêmes valeurs que regulateur.py.
SAUT_BRUSQUE_C = CONST["SAUT_BRUSQUE_C"]
SAUT_DELAI_MAX_MIN = 30.0
PAS_CHAUFFE_MIN_TRONQUE = 6           # pas de 5 min de chauffe avant la troncature pour apprendre le cycle (30 min)
# Recommandation de démarrage : marge ajoutée à la durée de montée simulée (erreur médiane d'arrivée ≈ 25 min).
MARGE_ARRIVEE_MIN = CONST["MARGE_ARRIVEE_MIN"]
# Critère de prise de main
# Correctif M4 (D1) : le critère ne compte plus les jours d'absence mais les jours d'apprentissage (dates locales
# distinctes où le module a tourné sans apprentissage_bloque) ; la liste est bornée à JOURS_APPRENTISSAGE_GARDES.
JOURS_APPRENTISSAGE_MIN = CONST["JOURS_APPRENTISSAGE_MIN"]
JOURS_APPRENTISSAGE_GARDES = 60
CYCLES_CRITERE = 3
ARRIVEE_TOLERANCE_MIN = 15.0          # ancien critère, plus utilisé
PIC_TOLERANCE = 0.1                   # ancien critère, plus utilisé
# Critère de prise de main : médiane des erreurs d'arrivée sur les 10 derniers cycles comparés
ARRIVEES_CRITERE = 3
ARRIVEE_ERREUR_MAX_MIN = CONST["ARRIVEE_ERREUR_MAX_MIN"]

state.persist(ETAT, default_value="parallele", default_attributes={})
state.persist(MEMOIRE, default_value="ok", default_attributes={})


def construire_candidats():
    candidats = []
    for q in GRILLE_Q:
        for tau in GRILLE_TAU:
            for theta in GRILLE_THETA:
                candidats.append([q, tau, theta])
    return candidats


CANDIDATS = construire_candidats()


def anciens_candidats():
    resultat = []
    for q in GRILLE_Q:
        for tau in ANCIENNE_GRILLE_TAU:
            for theta in ANCIENNE_GRILLE_THETA:
                resultat.append([q, tau, theta])
    return resultat


ANCIENS_CANDIDATS = anciens_candidats()


def mediane_liste(valeurs):
    triees = sorted(valeurs)
    n = len(triees)
    if n == 0:
        return 0.0
    if n % 2 == 1:
        return triees[n // 2]
    return (triees[n // 2 - 1] + triees[n // 2]) / 2.0


def correspondance_grille():
    """Pour chaque candidat de la grille actuelle : (indice du même candidat dans l'ancienne grille ou None,
    indice du candidat le plus proche de l'ancienne grille, même Q, τ et θ ramenés aux bornes de l'ancienne).
    None si la grille actuelle n'a pas les mêmes valeurs de Q que l'ancienne (grille d'un autre émetteur : pas de migration)."""
    anciens = {}
    for i in range(len(ANCIENS_CANDIDATS)):
        anciens[(ANCIENS_CANDIDATS[i][0], ANCIENS_CANDIDATS[i][1], ANCIENS_CANDIDATS[i][2])] = i
    resultat = []
    for q, tau, theta in CANDIDATS:
        meme = anciens.get((q, tau, theta))
        proche = anciens.get((q, min(tau, ANCIENNE_GRILLE_TAU[-1]), min(theta, ANCIENNE_GRILLE_THETA[-1])))
        if proche is None:
            return None
        resultat.append((meme, proche))
    return resultat


def migrer_liste_notes(valeurs, correspondance):
    """Liste de notes (coûts) de l'ancienne grille -> grille actuelle : mêmes valeurs pour les candidats existants,
    médiane des existants pour les nouveaux (la note est une somme d'erreurs quadratiques cumulées : un 0 gagnerait
    d'office ; la médiane ne donne aucun avantage et laisse les cycles suivants départager)."""
    mediane = round(mediane_liste(valeurs), 6)
    resultat = []
    for meme, proche in correspondance:
        resultat.append(valeurs[meme] if meme is not None else mediane)
    return resultat


def migrer_liste_etats(valeurs, correspondance):
    """Liste d'états (X de la dalle, température simulée) -> grille actuelle : les nouveaux candidats reprennent
    l'état du candidat voisin de l'ancienne grille (même Q, τ et θ ramenés aux bornes)."""
    resultat = []
    for meme, proche in correspondance:
        resultat.append(valeurs[meme] if meme is not None else valeurs[proche])
    return resultat


def migrer_piece(m):
    """Mémoire d'une pièce apprise avec l'ancienne grille (210 candidats) -> grille actuelle.
    Rien n'est effacé : notes cumulées, cycles gardés, cycle en cours. Retourne True si la mémoire a été migrée."""
    if len(as_list(m.get("x"))) != len(ANCIENS_CANDIDATS) or len(as_list(m.get("cout_total"))) != len(ANCIENS_CANDIDATS):
        return False
    correspondance = correspondance_grille()
    if correspondance is None:
        return False
    m["x"] = migrer_liste_etats(as_list(m.get("x")), correspondance)
    m["cout_total"] = migrer_liste_notes(as_list(m.get("cout_total")), correspondance)
    cycle = m.get("cycle")
    if isinstance(cycle, dict):
        if len(as_list(cycle.get("t_sim"))) == len(ANCIENS_CANDIDATS):
            cycle["t_sim"] = migrer_liste_etats(as_list(cycle.get("t_sim")), correspondance)
        if len(as_list(cycle.get("cout"))) == len(ANCIENS_CANDIDATS):
            cycle["cout"] = migrer_liste_notes(as_list(cycle.get("cout")), correspondance)
    anciens = as_list(m.get("cycles_appris"))
    for entree in anciens:
        if isinstance(entree, dict) and len(as_list(entree.get("contribution"))) == len(ANCIENS_CANDIDATS):
            entree["contribution"] = migrer_liste_notes(as_list(entree.get("contribution")), correspondance)
    return True


def migrer_historique(m):
    """Correctif M3 (une seule fois par pièce) : les candidats θ >= 13 pas n'ont jamais vu la chauffe, leurs
    notes sont donc faussées ; elles sont remises à la médiane des autres candidats (même règle que migrer_piece), pour
    la note cumulée, le cycle en cours et les contributions des cycles gardés. Rien d'autre n'est modifié.
    Retourne True si la migration a eu lieu."""
    if m.get("version_historique_u") == VERSION_HISTORIQUE_U:
        return False
    n = len(CANDIDATS)
    longs = []
    for i in range(n):
        if CANDIDATS[i][2] >= THETA_LONG_MIN:
            longs.append(i)

    def remettre(valeurs):
        autres = []
        for i in range(n):
            if CANDIDATS[i][2] < THETA_LONG_MIN:
                autres.append(valeurs[i])
        mediane = round(mediane_liste(autres), 6)
        resultat = list(valeurs)
        for i in longs:
            resultat[i] = mediane
        return resultat

    if len(as_list(m.get("cout_total"))) != n:
        return False                    # mémoire pas encore à la grille actuelle : migrer_piece d'abord
    m["cout_total"] = remettre(as_list(m.get("cout_total")))
    cycle = m.get("cycle")
    if isinstance(cycle, dict) and len(as_list(cycle.get("cout"))) == n:
        cycle["cout"] = remettre(as_list(cycle.get("cout")))
    for entree in as_list(m.get("cycles_appris")):
        if isinstance(entree, dict) and len(as_list(entree.get("contribution"))) == n:
            entree["contribution"] = remettre(as_list(entree.get("contribution")))
    m["version_historique_u"] = VERSION_HISTORIQUE_U
    return True


# ============================================================
# OUTILS
# ============================================================

def safe_float(valeur):
    if valeur is None:
        return None
    try:
        resultat = float(valeur)
    except (TypeError, ValueError):
        return None
    if resultat != resultat:
        return None
    return resultat


def safe_state(entite):
    try:
        return state.get(entite)
    except Exception:
        return None


def safe_attr(entite):
    try:
        valeur = state.getattr(entite)
        if isinstance(valeur, dict):
            return valeur
        return {}
    except Exception:
        return {}


def as_dict(valeur):
    if isinstance(valeur, dict):
        return valeur
    return {}


def as_list(valeur):
    if isinstance(valeur, list):
        return valeur
    return []


def now_local():
    return datetime.now().astimezone()


def parse_time(valeur):
    if valeur is None:
        return None
    if isinstance(valeur, datetime):
        return valeur
    try:
        resultat = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
        if resultat.tzinfo is None:
            resultat = resultat.replace(tzinfo=now_local().tzinfo)
        return resultat
    except Exception:
        return None


def iso(valeur):
    if valeur is None:
        return None
    return valeur.isoformat(timespec="seconds")


def minutes_depuis(valeur, maintenant):
    moment = parse_time(valeur)
    if moment is None:
        return None
    return (maintenant - moment).total_seconds() / 60.0


def lecture_sonde(entite, maintenant):
    """Valeur et heure du dernier relevé ; None si muette, indisponible ou non déclarée (entite None)."""
    if entite is None:
        return None, None
    valeur = safe_state(entite)
    mesure = safe_float(valeur)
    if mesure is None:
        return None, None
    moment = getattr(valeur, "last_reported", None) or getattr(valeur, "last_updated", None)
    if moment is None:
        return mesure, None
    try:
        if (maintenant - moment).total_seconds() / 60.0 > SONDE_MUETTE_MIN:
            return None, None
    except Exception:
        return mesure, None
    return mesure, moment


# ============================================================
# CALCUL (fonctions natives : 210 candidats × 5 pièces toutes les 5 min)
# ============================================================

@pyscript_compile
def avancer_dalle(x, u_hist, candidats, pas_h):
    """Fait évoluer la chaleur cédée par la dalle (X) de chaque candidat sur un pas."""
    import math
    n_hist = len(u_hist)
    resultat = []
    for i in range(len(candidats)):
        q, tau, theta = candidats[i]
        indice = n_hist - 1 - int(theta)
        u = u_hist[indice] if 0 <= indice < n_hist else 0
        cible = q * u
        resultat.append(round(cible + (x[i] - cible) * math.exp(-pas_h / tau), 4))
    return resultat


@pyscript_compile
def avancer_air(t_sim, x, pas_h, k, exterieur, apports, soleil):
    """Température simulée (sans recalage) de chaque candidat sur un pas."""
    resultat = []
    for i in range(len(t_sim)):
        t = t_sim[i]
        resultat.append(round(t + pas_h * (x[i] - k * (t - exterieur) + apports + soleil), 4))
    return resultat


@pyscript_compile
def ajouter_ecarts(cout, t_sim, mesure):
    resultat = []
    for i in range(len(cout)):
        e = mesure - t_sim[i]
        resultat.append(round(cout[i] + e * e, 6))
    return resultat


@pyscript_compile
def simuler(t0, x0, u_futur, u_passe, q, tau, theta, k, apports, exterieurs, soleils, pas_h, cible=None):
    """Trajectoire d'un candidat. u_futur[i] : commande au pas i ; renvoie (températures, pas d'arrivée)."""
    import math
    t = t0
    x = x0
    u_hist = list(u_passe)
    temperatures = []
    arrivee = None
    for i in range(len(u_futur)):
        u_hist.append(u_futur[i])
        indice = len(u_hist) - 1 - int(theta)
        u = u_hist[indice] if 0 <= indice < len(u_hist) else 0
        x = q * u + (x - q * u) * math.exp(-pas_h / tau)
        ext = exterieurs[i] if i < len(exterieurs) else exterieurs[-1]
        sol = soleils[i] if i < len(soleils) else 0.0
        t = t + pas_h * (x - k * (t - ext) + apports + sol)
        temperatures.append(t)
        if cible is not None and arrivee is None and t >= cible:
            arrivee = i + 1
    return temperatures, arrivee


@pyscript_compile
def meilleur_candidat(cout_total, poids):
    """Indice du candidat le plus juste et rapport au second (netteté de l'apprentissage)."""
    if poids <= 0 or not cout_total:
        return None, None
    meilleur = 0
    for i in range(len(cout_total)):
        if cout_total[i] < cout_total[meilleur]:
            meilleur = i
    second = None
    for i in range(len(cout_total)):
        if i != meilleur and (second is None or cout_total[i] < second):
            second = cout_total[i]
    nettete = None
    if second is not None and cout_total[meilleur] > 0:
        nettete = second / cout_total[meilleur]
    return meilleur, nettete


# ============================================================
# CONTEXTE
# ============================================================

def coefficients(zone):
    z = as_dict(as_dict(safe_attr(MODELE).get("zones")).get(zone))
    k = safe_float(z.get("k"))
    apports = safe_float(z.get("apports_internes"))
    g = safe_float(z.get("g_solaire"))
    return k, apports if apports is not None else 0.0, g if g is not None else 0.0


@pyscript_compile
def echantillonner_soleil(serie, pas, g, etapes, pas_min):
    resultat = []
    for i in range(etapes):
        indice = int((i * pas_min) / pas)
        recu = None
        if indice < len(serie):
            try:
                recu = float(serie[indice])
            except (TypeError, ValueError):
                recu = None
        resultat.append(g * recu if recu is not None else 0.0)
    return resultat


@pyscript_compile
def interpoler(points, etapes, pas_min):
    resultat = []
    for i in range(etapes):
        h = (i + 0.5) * pas_min / 60.0
        valeur = points[-1][1]
        for j in range(len(points) - 1):
            h0, v0 = points[j]
            h1, v1 = points[j + 1]
            if h0 <= h <= h1 and h1 > h0:
                valeur = v0 + (v1 - v0) * (h - h0) / (h1 - h0)
                break
        resultat.append(valeur)
    return resultat


def soleil_serie(zone, g, etapes):
    """Apport solaire prévu (°C/h) à chaque pas de 5 min, volets dans leur position réelle."""
    prevision = safe_attr(SOLAIRE)
    serie = as_list(as_dict(prevision.get("zones")).get(zone))
    pas = safe_float(prevision.get("pas_minutes")) or 30.0
    return echantillonner_soleil(serie, pas, g, etapes, PAS_MIN)


def exterieur_serie(exterieur, maintenant, etapes):
    """Température extérieure à chaque pas : mesure actuelle, puis prévisions horaires interpolées."""
    points = [(0.0, exterieur)]
    for item in as_list(safe_attr(PREVISIONS_METEO).get("forecast")):
        if not isinstance(item, dict):
            continue
        valeur = safe_float(item.get("temperature"))
        moment = parse_time(item.get("datetime"))
        if valeur is None or moment is None:
            continue
        heures = (moment - maintenant).total_seconds() / 3600.0
        if 0.0 < heures <= HORIZON_SIMULATION_H + 1:
            points.append((heures, valeur))
    points.sort()
    return interpoler(points, etapes, PAS_MIN)


def zones_en_absence(regulateur):
    for piece, infos in as_dict(regulateur.get("zones")).items():
        if as_dict(infos).get("mode_calendrier") == "ABSENT":
            return True
    return False


# ============================================================
# TRAITEMENT D'UNE PIÈCE (à chaque pas de 5 min)
# ============================================================

def memoire_piece(memoire, zone):
    pieces = memoire.get("pieces")
    if not isinstance(pieces, dict):
        pieces = {}
        memoire["pieces"] = pieces
    m = pieces.get(zone)
    if isinstance(m, dict):
        migrer_piece(m)
        migrer_historique(m)
    if not isinstance(m, dict) or len(as_list(m.get("x"))) != len(CANDIDATS):
        m = {"x": [0.0] * len(CANDIDATS), "u": [], "cout_total": [0.0] * len(CANDIDATS), "poids": 0.0,
             "version_historique_u": VERSION_HISTORIQUE_U, "cycle": None, "comparaisons": [], "previsions_libres": [], "ecarts_libres": {}}
        pieces[zone] = m
    return m


def meilleur(m):
    indice, nettete = meilleur_candidat(as_list(m.get("cout_total")), safe_float(m.get("poids")) or 0.0)
    return indice, nettete


def predire(m, indice, t0, u_futur, k, apports, exterieurs, soleils, cible=None):
    q, tau, theta = CANDIDATS[indice]
    return simuler(t0, as_list(m.get("x"))[indice], u_futur, as_list(m.get("u")), q, tau, theta, k, apports,
                   exterieurs, soleils, PAS_MIN / 60.0, cible)


def recommander(zone, m, indice, zr, temperature, k, apports, g, exterieur, maintenant):
    """Démarrage au plus tard de la préchauffe pour la prochaine période annoncée par le régulateur : durée de
    chauffe continue, depuis l'état actuel, pour atteindre le seuil où le régulateur coupe, plus une marge."""
    relance = as_dict(zr.get("prochaine_relance"))
    debut = parse_time(relance.get("debut_evenement"))
    cible = safe_float(relance.get("cible_prechauffe"))
    if cible is None:
        cible = safe_float(relance.get("cible"))
    if debut is None or cible is None or debut <= maintenant:
        return None
    arret = safe_float(zr.get("arret_avant_cible")) or 0.0
    seuil = cible - max(ARRIVEE_SOUS_CIBLE, arret + 0.05)      # même seuil que demarrer_arrivee
    reco = {"evenement": iso(debut), "seuil": round(seuil, 2)}
    if temperature >= seuil:
        reco.update({"duree_montee_min": 0, "hors_horizon": False, "demarrage": iso(debut)})
        return reco
    etapes = int(HORIZON_SIMULATION_H * 60 / PAS_MIN)
    _, rang = predire(m, indice, temperature, [1] * etapes, k, apports,
                      exterieur_serie(exterieur, maintenant, etapes), soleil_serie(zone, g, etapes), seuil)
    duree = (rang if rang is not None else etapes) * PAS_MIN
    reco.update({"duree_montee_min": round(duree), "hors_horizon": rang is None,
                 "demarrage": iso(debut - timedelta(minutes=duree + MARGE_ARRIVEE_MIN))})
    return reco


def pic_si_arret(m, indice, temperature, k, apports, exterieurs, soleils):
    """Pic prévu si la chauffe s'arrête maintenant, et délai (min)."""
    etapes = int(FENETRE_APRES_ARRET_MIN / PAS_MIN)
    temperatures, _ = predire(m, indice, temperature, [0] * etapes, k, apports, exterieurs, soleils)
    pic, rang = temperature, 0
    for i in range(len(temperatures)):
        if temperatures[i] > pic:
            pic, rang = temperatures[i], i + 1
    return pic, rang * PAS_MIN


def traiter_piece(zone, m, contexte, maintenant, journal):
    regulateur = contexte["regulateur"]
    zr = as_dict(as_dict(regulateur.get("zones")).get(zone))
    pas_h = PAS_MIN / 60.0
    u = 1 if (contexte["relais"] and bool(zr.get("vanne_ouverte")) and eau_vers_piece(zr)) else 0
    if m.get("session") != contexte["demarrage"]:
        # Premier passage depuis le démarrage du module (avant de noter une chauffe de ce passage).
        m["session"] = contexte["demarrage"]
        m["vide_au_demarrage"] = dalle_vide(m.get("derniere_chauffe") or contexte["premier_demarrage"],
                                            contexte["demarrage"])
    historique = as_list(m.get("u")) + [u]
    m["u"] = historique[-HISTORIQUE_U:]
    m["x"] = avancer_dalle(as_list(m.get("x")), m["u"], CANDIDATS, pas_h)
    if u:
        m["derniere_chauffe"] = iso(maintenant)

    k, apports, g = coefficients(zone)
    exterieur = contexte["exterieur"]
    temperature, moment = lecture_sonde(ZONES[zone]["sonde"], maintenant)
    nouvelle = False
    ecartee = None
    if temperature is not None:
        cle = iso(moment) if moment is not None else None
        nouvelle = cle is not None and cle != m.get("dernier_releve")
        ecartee = mesure_ecartee(zr, regulateur.get("updated_at"), temperature, nouvelle, m, moment)
        if ecartee is not None:
            # Mesure mise de côté (piles, variation brusque) : traitée comme une sonde muette. « attendre » : relevé
            # non encore jugé par le régulateur, il reste « nouveau » et sera revu au prochain passage.
            if nouvelle and ecartee != "attendre":
                m["dernier_releve"] = cle
            temperature, nouvelle = None, False
        elif nouvelle:
            m["releve_precedent"] = {"t": temperature, "moment": cle}
            m["dernier_releve"] = cle
    if k is None or exterieur is None:
        return
    soleil = soleil_serie(zone, g, 1)[0]
    etapes = int(HORIZON_SIMULATION_H * 60 / PAS_MIN)

    # ------------------------------------------------ cycle de chauffe noté
    cycle = m.get("cycle")
    initialise = ((minutes_depuis(contexte["demarrage"], maintenant) or 0) >= INITIALISATION_MIN
                  or bool(m.get("vide_au_demarrage")))
    if cycle is not None and temperature is not None:
        relance = u and cycle.get("arret") is not None and (
            cycle.get("pic_confirme")
            or (minutes_depuis(cycle.get("arret"), maintenant) or 0) >= RELANCE_CLOT_APRES_MIN)
        trop_long = (minutes_depuis(cycle.get("debut"), maintenant) or 0) >= CYCLE_MAX_MIN
        if relance or trop_long:
            fermer_cycle(zone, m, cycle, maintenant, journal)
            cycle = None
            m["cycle"] = None
    if cycle is None and u and temperature is not None and initialise:
        cycle = ouvrir_cycle(zone, m, zr, temperature, k, apports, g, exterieur, maintenant)
        m["cycle"] = cycle
    if cycle is not None:
        cycle["t_sim"] = avancer_air(as_list(cycle.get("t_sim")), m["x"], pas_h, k, exterieur, apports, soleil)
        cycle["ext_somme"] = (safe_float(cycle.get("ext_somme")) or 0.0) + exterieur
        cycle["soleil_somme"] = (safe_float(cycle.get("soleil_somme")) or 0.0) + soleil
        cycle["pas"] = int(cycle.get("pas", 0)) + 1
        if u:
            if len(m["u"]) >= 2 and m["u"][-2] == 0:
                cycle["chauffe_depuis"] = iso(maintenant)
            cible = safe_float(zr.get("cible_optimisee"))
            ancienne = safe_float(cycle.get("cible"))
            if temperature is not None and cible is not None and (ancienne is None or cible > ancienne + 0.1):
                # Consigne relevée pendant le cycle (préchauffe qui commence) : nouvelle arrivée à comparer.
                demarrer_arrivee(zone, m, cycle, zr, temperature, k, apports, g, exterieur, maintenant)
            elif cible is not None:
                cycle["cible"] = cible
            cycle["derniere_chauffe"] = iso(maintenant)
            if cycle.get("arret") is not None:
                # Nouvelle chauffe : le pic de l'arrêt précédent est-il atteint ?
                if not cycle.get("pic_confirme"):
                    cycle["pic_reel"] = None
                cycle["arret"] = None
        perturbation = perturbe(zone, m, zr, temperature, nouvelle, maintenant, u, contexte, cycle)
        if zr.get("mesure_ecartee") == "piles":
            # Relevés des 10 min avant l'appui déjà intégrés au cycle : il est écarté en entier.
            perturbation = perturbation or "piles"
        # Défaut de chauffe ou apprentissage en pause : le cycle ne sera pas appris.
        blocage = contexte.get("apprentissage_bloque") or defaut_regulateur(cycle.get("debut"), contexte)
        if blocage:
            if not cycle.get("perturbe"):
                cycle["perturbe"] = blocage
        elif perturbation in PERTURBATIONS_PASSAGERES:
            # Cuisson, vapeur : le cycle est tronqué à ce relevé (appris jusque-là), pas écarté en entier.
            if not cycle.get("tronque"):
                cycle["tronque"] = perturbation
                cycle["tronque_le"] = iso(maintenant)
        elif perturbation and not cycle.get("perturbe"):
            cycle["perturbe"] = perturbation
        tronque = cycle.get("tronque") is not None
        if u and not tronque:
            cycle["pas_chauffe"] = int(cycle.get("pas_chauffe", 0)) + 1
        if nouvelle and temperature is not None and not tronque:
            cycle["cout"] = ajouter_ecarts(as_list(cycle.get("cout")), cycle["t_sim"], temperature)
            cycle["n"] = int(cycle.get("n", 0)) + 1
            suivre_comparaisons(cycle, temperature, maintenant, u)
        if not u and cycle.get("arret") is None and cycle.get("derniere_chauffe"):
            # Arrêt : prévisions du pic par les deux modèles
            noter_arret(zone, m, cycle, zr, temperature, k, apports, g, exterieur, maintenant)
        fin = minutes_depuis(cycle.get("derniere_chauffe"), maintenant)
        if not u and fin is not None and fin >= FENETRE_APRES_ARRET_MIN:
            fermer_cycle(zone, m, cycle, maintenant, journal)
            m["cycle"] = None

    # ------------------------------------------------ évolution libre à 3 h (les deux modèles)
    if contexte.get("apprentissage_bloque"):
        # Pendant une pause (panne, essai), l'état simulé de la dalle ne reflète pas la chaleur reçue : rien n'est jugé.
        m["previsions_libres"] = []
        return
    juger_previsions_libres(m, temperature, nouvelle, maintenant)
    derniere = minutes_depuis(m.get("derniere_prevision_libre"), maintenant)
    if not u and temperature is not None and nouvelle and (derniere is None or derniere >= PREVISION_LIBRE_PERIODE_MIN):
        indice, _ = meilleur(m)
        ancien = safe_float(zr.get("prediction_sans_chauffe_3h"))
        if indice is not None and ancien is not None:
            n = int(PREVISION_LIBRE_H * 60 / PAS_MIN)
            temperatures, _ = predire(m, indice, temperature, [0] * n, k, apports,
                                      exterieur_serie(exterieur, maintenant, n), soleil_serie(zone, g, n))
            m["previsions_libres"] = as_list(m.get("previsions_libres"))[-8:] + [{
                "echeance": iso(maintenant + timedelta(hours=PREVISION_LIBRE_H)),
                "dalle": round(temperatures[-1], 2), "ancien": ancien, "depart": temperature}]
            m["derniere_prevision_libre"] = iso(maintenant)


def dalle_vide(derniere_chauffe, demarrage):
    """Aucune chauffe de la pièce dans les DALLE_VIDE_H précédant le démarrage du module : sa dalle n'avait plus de
    chaleur stockée, l'état remis à 0 au démarrage est exact. Chauffe inconnue ou trop récente : non (6 h d'attente)."""
    debut = parse_time(demarrage)
    derniere = parse_time(derniere_chauffe)
    if debut is None or derniere is None:
        return False
    return (debut - derniere).total_seconds() >= DALLE_VIDE_H * 3600


def mesure_ecartee(zr, maj_regulateur, temperature, nouvelle, m, moment):
    """Mesure de la pièce mise de côté par le régulateur : « piles », « variation_brusque », « attendre » (relevé qui
    saute que le régulateur n'a pas encore jugé), ou None."""
    if zr.get("mesure_ecartee"):
        return zr.get("mesure_ecartee")
    retenue = safe_float(zr.get("temperature"))
    mis_a_jour = parse_time(maj_regulateur)
    if (nouvelle and temperature is not None and retenue is not None and moment is not None and mis_a_jour is not None
            and moment > mis_a_jour and zr.get("source_temperature") == "sonde"
            and abs(temperature - retenue) >= SAUT_BRUSQUE_C):
        precedent = as_dict(m.get("releve_avant"))
        ecoule = minutes_depuis(precedent.get("moment"), moment)
        if ecoule is not None and ecoule < SAUT_DELAI_MAX_MIN:
            return "attendre"
    return None


def eau_vers_piece(zr):
    """Contrôle du pilotage : la vanne commandée ne suffit pas, une tête doit confirmer son ouverture (ou la
    commande a moins de 3 min : les têtes confirment en 5 à 10 s). Régulateur sans état de l'eau : comme avant."""
    if "eau" not in zr:
        return True
    return zr.get("eau") in ["confirmee", "en_attente"]


def tete_signalee(zone, debut, contexte):
    """Le régulateur a signalé une tête de la pièce qui ne suivait pas sa commande depuis le début du cycle."""
    depart = parse_time(debut)
    if depart is None:
        return False
    for entree in as_list(contexte.get("journal_regulateur")):
        entree = as_dict(entree)
        if entree.get("zone") == zone and entree.get("evenement") == "TETE_NE_SUIT_PAS":
            moment = parse_time(entree.get("heure"))
            if moment is not None and moment >= depart:
                return True
    return False


def apprentissage_bloque(maintenant):
    """Mêmes conditions que le modèle actuel (apprentissage.py) : raison du blocage, ou None si l'apprentissage est
    permis."""
    if safe_state(LEARNING_ENABLE) != "on":
        return "apprentissage_desactive"
    if safe_state(PERTURBATION) == "on":
        return "apprentissage_en_pause"
    fin = parse_time(safe_attr(LEARNING_GUARD).get("cooldown_until"))
    if fin is not None and maintenant < fin:
        return "stabilisation_apres_pause"
    return None


def defaut_regulateur(debut, contexte):
    """Défaut de chauffe vu par le régulateur depuis le début du cycle : sécurité « chauffe sans effet » (pause ou
    verrou), relais qui ne suit pas sa commande, fermé à la main ou coupé par sécurité."""
    regulateur = as_dict(as_dict(contexte).get("regulateur"))
    if regulateur.get("verrou_chauffe"):
        return "defaut_chauffe"
    raison = str(regulateur.get("relais_raison") or "")
    for debut_raison in ["Pause de sécurité", "Chauffe sans effet", "Chauffe bloquée"]:
        if raison.startswith(debut_raison):
            return "defaut_chauffe"
    depart = parse_time(debut)
    if depart is None:
        return None
    for entree in as_list(as_dict(contexte).get("journal_regulateur")):
        entree = as_dict(entree)
        if entree.get("evenement") in EVENEMENTS_DEFAUT:
            moment = parse_time(entree.get("heure"))
            if moment is not None and moment >= depart:
                return "defaut_chauffe"
    return None


def perturbe(zone, m, zr, temperature, nouvelle, maintenant, u, contexte=None, cycle=None):
    if zr.get("fenetre") in ["suspecte", "ouverte"]:
        return "fenetre_ouverte"
    if zr.get("douche"):
        return "douche"
    # Tête qui ne suit pas sa commande, chaudière en marche : l'eau reçue par la pièce est inconnue (zone comptée
    # chauffée tête fermée). Cycle écarté, comme pour une fenêtre ouverte.
    contexte = as_dict(contexte)
    if contexte.get("relais") and (zr.get("eau") in ["non_confirmee", "non_fermee"] or zr.get("anomalie_tete")):
        return "tete_ne_suit_pas"
    if cycle is not None and tete_signalee(zone, as_dict(cycle).get("debut"), contexte):
        return "tete_ne_suit_pas"
    # Pente de l'humidité entre deux RELEVÉS du capteur (un toutes les 15 min), pas entre deux passages de 5 min :
    # une marche du capteur divisée par 5 min au lieu de 15 donnait 3 à 6 fois trop de « humidité rapide ».
    humidite, moment_h = lecture_sonde(ZONES[zone]["humidite"], maintenant)
    precedente = as_dict(m.get("humidite"))
    if humidite is not None and moment_h is not None and iso(moment_h) != precedente.get("moment"):
        ecoule = minutes_depuis(precedente.get("moment"), moment_h)
        ancienne = safe_float(precedente.get("valeur"))
        m["humidite"] = {"valeur": humidite, "moment": iso(moment_h)}
        if ancienne is not None and ecoule is not None and 2.0 <= ecoule <= 90.0:
            if (humidite - ancienne) / (ecoule / 60.0) > HUMIDITE_RAPIDE:
                return "humidite_rapide"
    if nouvelle and temperature is not None:
        precedent = as_dict(m.get("releve_avant"))
        ecoule = minutes_depuis(precedent.get("moment"), maintenant)
        ancienne = safe_float(precedent.get("t"))
        m["releve_avant"] = {"t": temperature, "moment": iso(maintenant)}
        if ancienne is not None and ecoule is not None and ecoule > 0:
            hausse = temperature - ancienne
            if hausse >= SAUT_MIN and hausse / (ecoule / 60.0) > VITESSE_MAX_SANS_SOURCE:
                return "montee_rapide"
    return None


def ouvrir_cycle(zone, m, zr, temperature, k, apports, g, exterieur, maintenant):
    cible = safe_float(zr.get("cible_optimisee"))
    cycle = {"debut": iso(maintenant), "t_debut": temperature, "cible": cible,
             "t_sim": [temperature] * len(CANDIDATS), "cout": [0.0] * len(CANDIDATS), "n": 0,
             "perturbe": None, "derniere_chauffe": iso(maintenant), "arret": None, "pas": 0,
             "ext_somme": 0.0, "soleil_somme": 0.0}
    cycle["chauffe_depuis"] = iso(maintenant)
    demarrer_arrivee(zone, m, cycle, zr, temperature, k, apports, g, exterieur, maintenant)
    return cycle


def demarrer_arrivee(zone, m, cycle, zr, temperature, k, apports, g, exterieur, maintenant):
    """Heure d'arrivée prévue par les deux modèles, pour une vraie montée (début de cycle ou consigne relevée).

    Seuil : « cible - 0,2 », ou plus bas si le régulateur coupe avant (arrêt anticipé) : un niveau que la
    chauffe atteint vraiment. Ancien modèle : retard restant + écart / vitesse (calcul du régulateur actuel).
    """
    cible = safe_float(zr.get("cible_optimisee"))
    cycle["cible"] = cible
    if cible is None:
        return
    if as_dict(cycle.get("arrivee")).get("reelle_min") is not None:
        return      # arrivée déjà mesurée (la cible monte deux fois, préchauffe puis période)
    arret = safe_float(zr.get("arret_avant_cible")) or 0.0
    seuil = cible - max(ARRIVEE_SOUS_CIBLE, arret + 0.05)
    if temperature >= seuil - ARRIVEE_MONTEE_MIN:
        return
    arrivee = {"debut": iso(maintenant), "seuil": round(seuil, 2), "t_debut": temperature, "reelle_min": None}
    vitesse = safe_float(zr.get("vitesse_montee"))
    retard = safe_float(zr.get("retard_plancher_h"))
    if vitesse is not None and vitesse > 0 and retard is not None:
        en_chauffe_h = (minutes_depuis(cycle.get("chauffe_depuis"), maintenant) or 0.0) / 60.0
        arrivee["ancien_min"] = round(60.0 * (max(0.0, retard - en_chauffe_h) + (seuil - temperature) / vitesse))
    indice, _ = meilleur(m)
    if indice is not None:
        etapes = int(HORIZON_SIMULATION_H * 60 / PAS_MIN)
        _, rang = predire(m, indice, temperature, [1] * etapes, k, apports,
                          exterieur_serie(exterieur, maintenant, etapes), soleil_serie(zone, g, etapes), seuil)
        if rang is not None:
            arrivee["dalle_min"] = round(rang * PAS_MIN)
    cycle["arrivee"] = arrivee


def noter_arret(zone, m, cycle, zr, temperature, k, apports, g, exterieur, maintenant):
    cycle["arret"] = iso(maintenant)
    reference = temperature
    if reference is None:
        reference = safe_float(as_dict(m.get("releve_precedent")).get("t"))
    cycle["t_arret"] = reference
    cycle["pic_reel"] = reference
    cycle["heure_pic"] = iso(maintenant)
    cycle["pic_confirme"] = False
    cycle["duree_chauffe_min"] = round(minutes_depuis(cycle.get("debut"), maintenant) or 0)
    arret = safe_float(zr.get("arret_avant_cible"))
    if reference is not None and arret is not None:
        cycle["pic_ancien"] = round(reference + arret, 2)
    indice, _ = meilleur(m)
    if indice is not None and reference is not None:
        etapes = int(FENETRE_APRES_ARRET_MIN / PAS_MIN)
        pic, delai = pic_si_arret(m, indice, reference, k, apports,
                                  exterieur_serie(exterieur, maintenant, etapes), soleil_serie(zone, g, etapes))
        cycle["pic_dalle"] = round(pic, 2)
        cycle["delai_pic_dalle_min"] = round(delai)


def suivre_comparaisons(cycle, temperature, maintenant, u):
    arrivee = as_dict(cycle.get("arrivee"))
    seuil = safe_float(arrivee.get("seuil"))
    if seuil is not None and arrivee.get("reelle_min") is None and temperature >= seuil:
        if cycle.get("arret") is None:
            # Heure réelle interpolée entre les deux relevés qui encadrent le seuil (relevés au quart d'heure).
            moment = maintenant
            precedent = as_list(cycle.get("dernier_releve"))
            if len(precedent) == 2 and safe_float(precedent[0]) is not None and precedent[0] < seuil < temperature:
                avant = parse_time(precedent[1])
                if avant is not None:
                    part = (seuil - precedent[0]) / (temperature - precedent[0])
                    moment = avant + (maintenant - avant) * part
            arrivee["reelle_min"] = round(minutes_depuis(arrivee.get("debut"), moment) or 0)
        else:
            # Atteinte après l'arrêt (dérive) : une montée « chauffe continue » ne s'y compare pas.
            arrivee["seuil"] = None
        cycle["arrivee"] = arrivee
    cycle["dernier_releve"] = [temperature, iso(maintenant)]
    if cycle.get("arret") is not None and not cycle.get("pic_confirme") and not u:
        pic = safe_float(cycle.get("pic_reel"))
        if pic is None or temperature > pic:
            cycle["pic_reel"] = temperature
            cycle["heure_pic"] = iso(maintenant)
        elif (temperature <= pic - PIC_BAISSE
              or (minutes_depuis(cycle.get("heure_pic"), maintenant) or 0) >= PIC_PLATEAU_MIN):
            cycle["pic_confirme"] = True


def fermer_cycle(zone, m, cycle, maintenant, journal):
    n = int(cycle.get("n", 0))
    resume = {"debut": cycle.get("debut"), "fin": iso(maintenant), "n": n,
              "duree_chauffe_min": cycle.get("duree_chauffe_min"),
              "exterieur_moyen": round(cycle["ext_somme"] / cycle["pas"], 1) if cycle.get("pas") else None,
              "soleil_moyen": round(cycle["soleil_somme"] / cycle["pas"], 3) if cycle.get("pas") else None}
    tronque = cycle.get("tronque")
    if tronque:
        resume["tronque"] = tronque
    trop_tot = bool(tronque) and int(cycle.get("pas_chauffe", 0)) < PAS_CHAUFFE_MIN_TRONQUE
    if cycle.get("perturbe") or n < MESURES_MIN_CYCLE or trop_tot:
        resume["ecarte"] = cycle.get("perturbe") or ("tronque_trop_tot" if trop_tot else "trop_peu_de_mesures")
        journal.append(iso(maintenant) + " " + zone + " : cycle écarté (" + resume["ecarte"] + ")")
    else:
        # Comparaison faite AVANT d'apprendre ce cycle : prévision hors échantillon.
        arrivee = as_dict(cycle.get("arrivee"))
        if arrivee.get("reelle_min") is not None:
            if arrivee.get("dalle_min") is not None:
                resume["arrivee_ecart_dalle"] = arrivee["reelle_min"] - arrivee["dalle_min"]
            if arrivee.get("ancien_min") is not None:
                resume["arrivee_ecart_ancien"] = arrivee["reelle_min"] - arrivee["ancien_min"]
            resume["arrivee_reelle_min"] = arrivee["reelle_min"]
            resume["montee"] = round(arrivee["seuil"] - arrivee["t_debut"], 2) if arrivee.get("seuil") is not None else None
        if cycle.get("pic_confirme") and cycle.get("pic_reel") is not None:
            resume["pic_reel"] = cycle["pic_reel"]
            resume["t_arret"] = cycle.get("t_arret")
            if cycle.get("pic_dalle") is not None:
                resume["pic_ecart_dalle"] = round(cycle["pic_reel"] - cycle["pic_dalle"], 2)
            if cycle.get("pic_ancien") is not None:
                resume["pic_ecart_ancien"] = round(cycle["pic_reel"] - cycle["pic_ancien"], 2)
        # Apprentissage : erreur quadratique moyenne du cycle, cumulée avec oubli.
        derniere = parse_time(m.get("derniere_maj"))
        jours = (maintenant - derniere).total_seconds() / 86400.0 if derniere is not None else 0.0
        oubli = 0.5 ** (max(0.0, jours) / DEMI_VIE_JOURS)
        total = as_list(m.get("cout_total"))
        cout = as_list(cycle.get("cout"))
        nouveau = []
        contribution = []
        for i in range(len(total)):
            contribution.append(round(cout[i] / n, 6))
            nouveau.append(round(total[i] * oubli + cout[i] / n, 6))
        m["cout_total"] = nouveau
        m["cycles_appris"] = as_list(m.get("cycles_appris"))[-(CYCLES_APPRIS_GARDES - 1):] + [
            {"debut": cycle.get("debut"), "fin": iso(maintenant), "contribution": contribution}]
        m["poids"] = (safe_float(m.get("poids")) or 0.0) * oubli + 1.0
        m["derniere_maj"] = iso(maintenant)
        indice, _ = meilleur(m)
        resume["appris"] = CANDIDATS[indice] if indice is not None else None
        resume["ecart_type_cycle"] = round(math.sqrt(cout[indice] / n), 3) if indice is not None else None
        journal.append(iso(maintenant) + " " + zone + " : cycle appris (" + str(n) + " relevés)")
    m["comparaisons"] = as_list(m.get("comparaisons"))[-(COMPARAISONS_MAX - 1):] + [resume]


def juger_previsions_libres(m, temperature, nouvelle, maintenant):
    restantes = []
    for prevision in as_list(m.get("previsions_libres")):
        echeance = parse_time(as_dict(prevision).get("echeance"))
        if echeance is None:
            continue
        retard = (maintenant - echeance).total_seconds() / 60.0
        if retard < 0:
            restantes.append(prevision)
            continue
        if retard > 30:
            continue
        if not nouvelle or temperature is None:
            restantes.append(prevision)
            continue
        # Pas de chauffe depuis l'émission (sinon la prévision « sans chauffe » ne se juge pas).
        chauffe = minutes_depuis(m.get("derniere_chauffe"), maintenant)
        if chauffe is not None and chauffe < PREVISION_LIBRE_H * 60 + 5:
            continue
        ecarts = as_dict(m.get("ecarts_libres"))
        n = int(ecarts.get("n", 0)) + 1
        for nom in ["dalle", "ancien"]:
            ecart = abs(temperature - safe_float(prevision[nom]))
            ecarts[nom] = round(((safe_float(ecarts.get(nom)) or 0.0) * (n - 1) + ecart) / n, 3)
        ecarts["n"] = n
        m["ecarts_libres"] = ecarts
    m["previsions_libres"] = restantes


# ============================================================
# CRITÈRE DE PRISE DE MAIN ET PUBLICATION
# ============================================================

def mediane(valeurs):
    v = sorted(valeurs)
    n = len(v)
    if n == 0:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def critere(m, jours_apprentissage):
    """Plus précis que le modèle actuel pour l'heure d'arrivée ? Critère : erreur médiane d'arrivée (l'ancien critère, ± 15 min et ± 0,1 °C sur le pic, était hors d'atteinte). Le pic ne compte pas : ce modèle ne pilote que le démarrage.
    Retourne (prêt, raisons, moyennes, nombre d'arrivées comparées)."""
    valides = []
    for c in as_list(m.get("comparaisons")):
        c = as_dict(c)
        if c.get("ecarte"):
            continue
        if c.get("arrivee_ecart_dalle") is None and c.get("pic_ecart_dalle") is None:
            continue
        valides.append(c)
    arrivees = []
    for c in valides[-10:]:
        d, a = safe_float(c.get("arrivee_ecart_dalle")), safe_float(c.get("arrivee_ecart_ancien"))
        if d is not None and a is not None:
            arrivees.append((abs(d), abs(a)))
    med_d = mediane([x[0] for x in arrivees])
    med_a = mediane([x[1] for x in arrivees])
    raisons = []
    if jours_apprentissage < JOURS_APPRENTISSAGE_MIN:
        raisons.append("apprentissage : " + str(jours_apprentissage) + " jour(s) sur " + str(JOURS_APPRENTISSAGE_MIN))
    if len(arrivees) < ARRIVEES_CRITERE:
        raisons.append(str(len(arrivees)) + " arrivée(s) comparée(s) sur " + str(ARRIVEES_CRITERE))
    else:
        if med_d > ARRIVEE_ERREUR_MAX_MIN:
            raisons.append("arrivée : " + str(round(med_d)) + " min d'erreur médiane (" + str(int(ARRIVEE_ERREUR_MAX_MIN)) + " au plus)")
        if med_d > med_a:
            raisons.append("arrivée moins précise que le modèle actuel (" + str(round(med_d)) + " / " + str(round(med_a)) + " min)")
    moyennes = {}
    for nom in ["arrivee_ecart", "pic_ecart"]:
        for modele in ["dalle", "ancien"]:
            somme, nombre = 0.0, 0
            for c in valides[-10:]:
                d = safe_float(c.get(nom + "_dalle"))
                a = safe_float(c.get(nom + "_ancien"))
                if d is None or a is None:
                    continue
                somme += abs(d if modele == "dalle" else a)
                nombre += 1
            moyennes[nom + "_" + modele] = round(somme / nombre, 2) if nombre else None
    moyennes["arrivee_mediane_dalle"] = round(med_d, 1) if med_d is not None else None
    moyennes["arrivee_mediane_ancien"] = round(med_a, 1) if med_a is not None else None
    return len(raisons) == 0, raisons, moyennes, len(arrivees)


def jours_apprentissage_migres(demarrage, maintenant):
    """Migration (clé « jours_apprentissage » absente) : dates locales de la mise en route du module jusqu'à la veille
    (les jours d'avant la correction n'ont pas été relevés un à un). Liste bornée aux JOURS_APPRENTISSAGE_GARDES derniers."""
    debut = parse_time(demarrage)
    if debut is None:
        return []
    jour = debut.astimezone(maintenant.tzinfo).date()
    aujourdhui = maintenant.date()
    jours = []
    while jour < aujourdhui:
        jours.append(jour.isoformat())
        jour = jour + timedelta(days=1)
    return jours[-JOURS_APPRENTISSAGE_GARDES:]


def publier(memoire, maintenant):
    jours_absence = len(as_list(memoire.get("jours_absence")))
    jours = len(as_list(memoire.get("jours_apprentissage")))
    regulateur = safe_attr(REGULATEUR)
    exterieur = safe_float(regulateur.get("temperature_exterieure"))
    pieces = {}
    for zone in ZONES:
        m = memoire_piece(memoire, zone)
        zr = as_dict(as_dict(regulateur.get("zones")).get(zone))
        indice, nettete = meilleur(m)
        k, apports, g = coefficients(zone)
        infos = {"cycles_appris": round(safe_float(m.get("poids")) or 0.0, 2),
                 "en_cycle": m.get("cycle") is not None,
                 "historique_commande_pas": HISTORIQUE_U,       # correctif M3 : prouve la nouvelle version
                 "version_historique_u": m.get("version_historique_u")}
        if indice is not None:
            q, tau, theta = CANDIDATS[indice]
            x = as_list(m.get("x"))[indice]
            infos.update({"puissance_dalle_c_h": q, "temps_charge_dalle_h": tau, "delai_eau_min": int(theta * PAS_MIN),
                          "nettete": round(nettete, 2) if nettete is not None else None,
                          "chaleur_dalle_actuelle_c_h": round(x, 3)})
            temperature = safe_float(zr.get("temperature"))
            if temperature is not None and k is not None and exterieur is not None:
                etapes = int(FENETRE_APRES_ARRET_MIN / PAS_MIN)
                exterieurs = exterieur_serie(exterieur, maintenant, etapes)
                soleils = soleil_serie(zone, g, etapes)
                pic, delai = pic_si_arret(m, indice, temperature, k, apports, exterieurs, soleils)
                infos["pic_si_arret_maintenant"] = round(pic, 2)
                infos["delai_pic_min"] = round(delai)
                infos["recommandation"] = recommander(zone, m, indice, zr, temperature, k, apports, g, exterieur, maintenant)
        ok, raisons, moyennes, n = critere(m, jours)
        infos["cycles_compares"] = n
        infos["ecarts_moyens"] = moyennes
        infos["ecarts_libres_3h"] = m.get("ecarts_libres")
        infos["pret_a_prendre_la_main"] = ok
        infos["raisons"] = raisons
        infos["dernieres_comparaisons"] = as_list(m.get("comparaisons"))[-3:]
        pieces[zone] = infos
    state.set(ETAT, "parallele", new_attributes={
        "version": 1,
        "updated_at": iso(maintenant),
        "phase": "parallele (aucune commande) ; recommandation de démarrage de la préchauffe lue par le régulateur",
        "jours_absence_appris": jours_absence,
        "jours_apprentissage": jours,
        "demarrage_module": memoire.get("demarrage"),
        "duree_passage_ms": memoire.get("duree_passage_ms"),
        "apprentissage": ("en pause : " + str(memoire.get("apprentissage_bloque"))) if memoire.get("apprentissage_bloque")
                         else "actif (aucun défaut de chauffe)",
        "dernier_tri": memoire.get("dernier_tri"),
        "pieces": pieces,
        "empreinte_fiche": EMPREINTE_FICHE,
        "note": ("Modèle air + dalle. Prise de main : >= " + str(JOURS_APPRENTISSAGE_MIN) + " jours d'apprentissage et, sur 3 arrivées comparées, erreur médiane <= "
                 + str(int(ARRIVEE_ERREUR_MAX_MIN)) + " min et inférieure à celle du modèle actuel."),
    })


# ============================================================
# CYCLE
# ============================================================

def chaudiere_demandee(regulateur):
    """Chaleur envoyée aux têtes : état du relais (commande « relais ») ; en commande « aucune », demande de chaleur
    publiée par le régulateur (relais_souhaite) et, si la fiche déclare le capteur de marche, marche constatée."""
    if COMMANDE != "aucune":
        return safe_state(RELAIS) == "on"
    if not bool(regulateur.get("relais_souhaite")):
        return False
    if MARCHE is not None:
        return safe_state(MARCHE) == "on"
    return True


def executer(maintenant=None):
    chrono = datetime.now()
    if maintenant is None:
        maintenant = now_local()
    memoire = safe_attr(MEMOIRE)
    if not memoire.get("demarrage"):
        memoire["demarrage"] = iso(maintenant)
    regulateur = safe_attr(REGULATEUR)
    reel = regulateur.get("mode") == "REEL"
    contexte = {
        "regulateur": regulateur,
        "journal_regulateur": as_list(safe_attr(REGULATEUR_MEMOIRE).get("journal")),
        "relais": reel and chaudiere_demandee(regulateur),
        "exterieur": safe_float(regulateur.get("temperature_exterieure")),
        "demarrage": memoire.get("demarrage_session") or memoire.get("demarrage"),
        "premier_demarrage": memoire.get("demarrage"),
        "apprentissage_bloque": apprentissage_bloque(maintenant),
    }
    if zones_en_absence(regulateur):
        jours = as_list(memoire.get("jours_absence"))
        jour = maintenant.date().isoformat()
        if jour not in jours:
            memoire["jours_absence"] = jours + [jour]
    # Jours d'apprentissage (D1) : dates locales où le module a tourné sans apprentissage_bloque.
    if memoire.get("jours_apprentissage") is None:
        memoire["jours_apprentissage"] = jours_apprentissage_migres(memoire.get("demarrage"), maintenant)
    if not contexte["apprentissage_bloque"]:
        jours = as_list(memoire.get("jours_apprentissage"))
        jour = maintenant.date().isoformat()
        if jour not in jours:
            memoire["jours_apprentissage"] = (jours + [jour])[-JOURS_APPRENTISSAGE_GARDES:]
    journal = as_list(memoire.get("journal"))
    nouveau_journal = []
    for zone in ZONES:
        m = memoire_piece(memoire, zone)
        traiter_piece(zone, m, contexte, maintenant, nouveau_journal)
    for ligne in nouveau_journal:
        log.info("[DALLE] %s", ligne)
    memoire["journal"] = (journal + nouveau_journal)[-30:]
    memoire["apprentissage_bloque"] = contexte["apprentissage_bloque"]
    memoire["maj"] = iso(maintenant)
    # Durée du passage (surveillance de la charge de la machine), publiée avec l'état.
    memoire["duree_passage_ms"] = round((datetime.now() - chrono).total_seconds() * 1000)
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    publier(memoire, maintenant)


@time_trigger("startup")
def modele_dalle_demarrage():
    if ERREURS_FICHE:
        return
    # Après un arrêt de HA (mémoire de plus de 15 min), l'état de la dalle de chaque candidat est inconnu :
    # il repart de zéro, 6 h d'initialisation avant de noter un cycle (sauf pièce sans chauffe depuis 24 h :
    # dalle vide, voir dalle_vide). Un simple rechargement le garde.
    memoire = safe_attr(MEMOIRE)
    ecart = minutes_depuis(memoire.get("maj"), now_local())
    if ecart is not None and ecart <= 15:
        return
    memoire["demarrage_session"] = iso(now_local())
    pieces = as_dict(memoire.get("pieces"))
    for zone in pieces:
        m = as_dict(pieces[zone])
        migrer_piece(m)         # notes de l'ancienne grille conservées avant de réinitialiser l'état de la dalle
        migrer_historique(m)    # correctif M3 : notes des θ longs remises à la médiane
        m["cycle"] = None
        m["x"] = [0.0] * len(CANDIDATS)
        m["u"] = []
    state.set(MEMOIRE, "ok", new_attributes=memoire)


@time_trigger("period(now, 5min)")
def modele_dalle_periodique():
    if ERREURS_FICHE:
        return
    executer()


def ecarter_cycles(memoire, depuis, raison, maintenant):
    """Retire de l'apprentissage les cycles appris depuis `depuis` (défaut de chauffe repéré après coup). Contribution
    d'un cycle au moment de la dernière mise à jour = sa contribution x 0,5^(âge / demi-vie). Si ces cycles font tout
    l'apprentissage de la pièce, il repart de zéro ; sinon ils sont retirés un à un (contributions gardées), ou la
    pièce est laissée telle quelle si l'un d'eux n'a plus sa contribution. Rien n'est effacé de l'historique : les
    comparaisons sont marquées « écartées ». Renvoie le bilan par pièce."""
    bilan = {}
    for zone in ZONES:
        m = memoire_piece(memoire, zone)
        derniere = parse_time(m.get("derniere_maj"))
        fins = []
        for c in as_list(m.get("comparaisons")):
            c = as_dict(c)
            fin = parse_time(c.get("fin"))
            if not c.get("ecarte") and c.get("appris") is not None and fin is not None and fin >= depuis:
                if c.get("fin") not in fins:
                    fins.append(c.get("fin"))
        contributions = {}
        for entree in as_list(m.get("cycles_appris")):
            entree = as_dict(entree)
            fin = parse_time(entree.get("fin"))
            if fin is not None:
                contributions[entree.get("fin")] = as_list(entree.get("contribution"))
                if fin >= depuis and entree.get("fin") not in fins:
                    fins.append(entree.get("fin"))
        if not fins or derniere is None:
            bilan[zone] = "rien à écarter"
            continue
        facteurs = {}
        for fin in fins:
            age = max(0.0, (derniere - parse_time(fin)).total_seconds() / 86400.0)
            facteurs[fin] = 0.5 ** (age / DEMI_VIE_JOURS)
        poids = safe_float(m.get("poids")) or 0.0
        retire = sum(list(facteurs.values()))
        if poids - retire <= 0.05:
            m["cout_total"] = [0.0] * len(CANDIDATS)
            m["poids"] = 0.0
            m["derniere_maj"] = None
            issue = "apprentissage remis à zéro (" + str(len(fins)) + " cycle(s), tous pendant le défaut)"
        else:
            manque = False
            for fin in fins:
                if len(contributions.get(fin, [])) != len(CANDIDATS):
                    manque = True
            if manque:
                bilan[zone] = "impossible : contribution d'un cycle inconnue, rien de changé"
                continue
            total = as_list(m.get("cout_total"))
            nouveau = []
            for i in range(len(total)):
                valeur = total[i]
                for fin in fins:
                    valeur -= contributions[fin][i] * facteurs[fin]
                nouveau.append(round(max(0.0, valeur), 6))
            m["cout_total"] = nouveau
            m["poids"] = max(0.0, poids - retire)
            issue = str(len(fins)) + " cycle(s) retiré(s), " + str(round(m["poids"], 2)) + " gardé(s)"
        for c in as_list(m.get("comparaisons")):
            if isinstance(c, dict) and c.get("fin") in fins and not c.get("ecarte") and c.get("appris") is not None:
                c["ecarte"] = raison
                c["ecarte_le"] = iso(maintenant)
        gardes = []
        for entree in as_list(m.get("cycles_appris")):
            if as_dict(entree).get("fin") not in fins:
                gardes.append(entree)
        m["cycles_appris"] = gardes
        # Écarts d'évolution libre mesurés avec un apprentissage faussé : repartent de zéro.
        m["ecarts_libres"] = {}
        m["previsions_libres"] = []
        if m.get("cycle") is not None and not as_dict(m.get("cycle")).get("perturbe"):
            m["cycle"]["perturbe"] = raison
        bilan[zone] = issue
    memoire["dernier_tri"] = {"le": iso(maintenant), "depuis": iso(depuis), "raison": raison, "bilan": bilan}
    return bilan


@service
def chauffage_modele_dalle_ecarter(depuis=None, raison="defaut_chauffe"):
    """Écarte de l'apprentissage les cycles appris depuis `depuis` (date ISO), par exemple une panne repérée après coup
    (chaudière en panne depuis une date connue). À n'utiliser que sur demande explicite."""
    if ERREURS_FICHE:
        return
    debut = parse_time(depuis)
    if debut is None:
        log.warning("[DALLE] tri : date de début illisible (%s), rien de changé", depuis)
        return
    maintenant = now_local()
    memoire = safe_attr(MEMOIRE)
    bilan = ecarter_cycles(memoire, debut, str(raison), maintenant)
    for zone, issue in bilan.items():
        log.info("[DALLE] tri depuis %s : %s : %s", depuis, zone, issue)
    memoire["maj"] = iso(maintenant)
    state.set(MEMOIRE, "ok", new_attributes=memoire)
    publier(memoire, maintenant)


@service
def chauffage_modele_dalle_etat():
    """Publie l'état du modèle air + dalle sans attendre le passage suivant."""
    if ERREURS_FICHE:
        return
    publier(safe_attr(MEMOIRE), now_local())
