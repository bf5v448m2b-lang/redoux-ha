"""Fiche de la maison (maison.yaml) : validation, valeurs par défaut et dérivations.

Module PUR, compatible pyscript : aucun accès à `state`, `service` ni `log`, aucune entrée-sortie, aucune expression
génératrice. HA lit le YAML ; ce module reçoit le dictionnaire brut (`pyscript.config.get("chauffage")`).

Principe : `charger(brut)` ne lève jamais d'exception et renvoie `(fiche, erreurs)`.
- fiche valide : `fiche` est la fiche complétée (défauts) et normalisée ; `erreurs` est vide ;
- fiche invalide : `erreurs` liste des phrases en français et `fiche` est une fiche VIDE (aucune pièce), de sorte que
  les fonctions de dérivation ci-dessous restent appelables sans exception au chargement des scripts.
Les scripts testent `if ERREURS_FICHE: return` avant d'agir.

Les dérivations renvoient les formes exactes des constantes que les scripts utilisaient avant la fiche.
"""
import math

VERSION_FICHE = 1
EMETTEURS = ["plancher", "radiateurs"]
CONFIRMATIONS = ["hvac_action", "aucune"]
# Modes de chauffe (spécification des modes) : rôle des têtes et commande de la chaudière.
ROLES_TETES = ["vanne", "consigne"]
COMMANDES_CHAUDIERE = ["relais", "aucune"]
PIECES_MAX = 12

# Surface vitrée totale (m²) en dessous de laquelle g_transmis « auto » vaut faux : le soleil reçu par une toute petite
# fenêtre ne suffit pas à expliquer l'apport mesuré, qui vient du reste de la maison (mesuré sur des pièces de 0,4 à
# 0,7 m² de vitrage : coefficient g absurde, > 3).
SURFACE_VITREE_G_MIN = 1.0
TRANSMISSION_VOLET_FERME_DEFAUT = 0.15   # un volet fermé retransmet 10 à 20 % de l'apport (observé)
TOLERANCE_OUVERTE_DEFAUT = 1.5           # °C de tolérance d'une pièce ouverte sur une autre
CONSIGNE_OUVERTURE_DEFAUT = 30.0
CONSIGNE_FERMETURE_DEFAUT = 5.0
GAZ_DEBUT_JOURNEE_DEFAUT_H = 6

# Constantes qui dépendent de l'émetteur (table du § 2.4 de la spécification).
# plancher : valeurs du code d'origine. radiateurs : points de départ, jamais mesurés (le modèle apprend ensuite ;
# le diagnostic du 1er mois les juge ; surcharge possible par `reglages`).
CONSTANTES_PLANCHER = {
    "RETARD_REPONSE_DEFAUT_H": 1.5,
    "VITESSE_MONTEE_DEFAUT": 0.4,
    "DALLE_FROIDE_MIN": 360.0,
    "RESTITUTION_DALLE_MIN": 360.0,
    "DERIVE_FENETRE_MIN": 90.0,
    "DERIVE_FENETRE_MAX_MIN": 360.0,
    "DERIVE_PLATEAU_MIN": 90.0,
    "DERIVE_VITESSE_MAX": 1.5,
    "VITESSE_MAX": 3.0,
    "CHAUFFE_SANS_PROGRES_H": 3.0,
    "MARGE_PROGRES_APRES_RETARD_H": 2.0,
    "SAUT_BRUSQUE_C": 0.5,
    "PRECHAUFFE_MAX_H": 30.0,
    "DALLE_BORNE_H": 2.0,
    "GRILLE_Q": [0.3, 0.45, 0.6, 0.8, 1.0, 1.25, 1.5, 1.8, 2.2, 2.7],
    "GRILLE_TAU": [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.5, 6.0],
    "GRILLE_THETA": [0, 6, 12, 18, 24],
    "FENETRE_APRES_ARRET_MIN": 360.0,
    "RELANCE_CLOT_APRES_MIN": 120.0,
    "INITIALISATION_MIN": 360.0,
    "DALLE_VIDE_H": 24.0,
    "VITESSE_MAX_SANS_SOURCE": 1.5,
    "HORIZON_SIMULATION_H": 30.0,
    "MARGE_ARRIVEE_MIN": 20.0,
    "ARRIVEE_ERREUR_MAX_MIN": 45.0,
    "MARCHE_CONTINUE_ALERTE_H": 6.0,
    "OSCILLATION_DEMARRAGES": 5,
    "DEMARRAGES_JOUR_ALERTE": 20,
    "TOLERANCE_ARRIVEE": 0.3,      # 0,3 °C par défaut (correctif M5), réglable
    "MARCHE_JOUR_ALERTE_H": 12.0,
    "JOURS_APPRENTISSAGE_MIN": 7,
}
CONSTANTES_RADIATEURS = {
    "RETARD_REPONSE_DEFAUT_H": 0.25,
    "VITESSE_MONTEE_DEFAUT": 1.5,
    "DALLE_FROIDE_MIN": 0.0,      # un seul régime « départ à froid » appris : distinction froid/tiède désactivée
    "RESTITUTION_DALLE_MIN": 90.0,
    "DERIVE_FENETRE_MIN": 30.0,
    "DERIVE_FENETRE_MAX_MIN": 120.0,
    "DERIVE_PLATEAU_MIN": 30.0,
    "DERIVE_VITESSE_MAX": 4.0,
    "VITESSE_MAX": 6.0,
    "CHAUFFE_SANS_PROGRES_H": 1.5,
    "MARGE_PROGRES_APRES_RETARD_H": 0.5,
    "SAUT_BRUSQUE_C": 1.0,
    "PRECHAUFFE_MAX_H": 8.0,
    "DALLE_BORNE_H": 1.0,
    "GRILLE_Q": [0.5, 0.8, 1.2, 1.6, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5],
    "GRILLE_TAU": [0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0],
    "GRILLE_THETA": [0, 1, 2, 3, 4, 6],
    "FENETRE_APRES_ARRET_MIN": 120.0,
    "RELANCE_CLOT_APRES_MIN": 45.0,
    "INITIALISATION_MIN": 120.0,
    "DALLE_VIDE_H": 4.0,
    "VITESSE_MAX_SANS_SOURCE": 4.0,
    "HORIZON_SIMULATION_H": 8.0,
    "MARGE_ARRIVEE_MIN": 10.0,
    "ARRIVEE_ERREUR_MAX_MIN": 20.0,
    "MARCHE_CONTINUE_ALERTE_H": 4.0,
    "OSCILLATION_DEMARRAGES": 8,
    "DEMARRAGES_JOUR_ALERTE": 40,
    "TOLERANCE_ARRIVEE": 0.3,      # 0,3 °C par défaut (correctif M5), réglable
    "MARCHE_JOUR_ALERTE_H": 12.0,
    "JOURS_APPRENTISSAGE_MIN": 7,
}
# Constantes réglables ajoutées après le lot 1 (correctifs M2/M5) : TOLERANCE_ARRIVEE (°C sous la consigne visés à
# l'arrivée de la préchauffe), MARCHE_JOUR_ALERTE_H (marche cumulée par jour avant alerte du garde-fou),
# JOURS_APPRENTISSAGE_MIN (jours d'apprentissage du modèle air + émetteur avant prise de main).
# Bornes (min, max) acceptées par `reglages` : une valeur hors bornes est refusée à la validation de la fiche.
BORNES_REGLAGES = {
    "TOLERANCE_ARRIVEE": (0.0, 1.5),
    "MARCHE_JOUR_ALERTE_H": (6.0, 24.0),
    "JOURS_APPRENTISSAGE_MIN": (1, 60),
}
# Liste fermée des constantes surchargeables par `reglages` ; les trois grilles prennent une liste.
GRILLES = ["GRILLE_Q", "GRILLE_TAU", "GRILLE_THETA"]

CLES_RACINE = ["version_fiche", "emetteur", "chaudiere", "tetes", "calendrier", "meteo", "exterieur", "notifications",
               "options", "pieces", "reglages"]
CLES_CHAUDIERE = ["commande", "relais", "marche", "piece_securite", "minuterie_interne"]
CLES_MINUTERIE = ["actif", "minutes", "ieee"]
CLES_TETES = ["role", "consigne_ouverture", "consigne_fermeture", "decalage", "confirmation"]
CLES_CALENDRIER = ["entite", "zones"]
CLES_METEO = ["previsions", "nebulosite", "nuages", "uv"]
CLES_EXTERIEUR = ["sonde", "batterie", "rssi", "lqi"]
CLES_NOTIFICATIONS = ["services"]
CLES_OPTIONS = ["humidite", "volets", "essais", "piles", "piece_reference_humidite", "gaz"]
CLES_GAZ = ["gazpar", "prix_kwh", "debut_journee_h"]
CLES_PIECE = ["nom", "calendrier", "sonde", "sonde_nom", "humidite", "tetes", "fenetres", "douche", "occupation_nuit",
              "g_transmis", "chaudiere_seule_limitee", "ouverte_sur", "tolerance_ouverte",
              "sonde_batterie", "sonde_rssi", "sonde_lqi", "role_tetes"]
# batterie, rssi, lqi, defaut : capteurs facultatifs, lus seulement par le suivi des piles (options.piles).
CLES_TETE = ["entite", "nom", "decalage_entite", "batterie", "rssi", "lqi", "defaut",
             "sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"]
CLES_FENETRE = ["surface", "orientation", "volet", "transmission_volet_ferme"]

VRAI = ["true", "on", "oui", "yes", "vrai", "1"]
FAUX = ["false", "off", "non", "no", "faux", "0"]
CARS_OBJET = "abcdefghijklmnopqrstuvwxyz0123456789_"
CARS_ZONE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + CARS_OBJET
LETTRES = "abcdefghijklmnopqrstuvwxyz"


# ============================================================
# OUTILS DE VALIDATION
# ============================================================

def _est_nombre(v):
    if isinstance(v, bool):
        return False
    if not isinstance(v, (int, float)):
        return False
    return math.isfinite(v)


def _vide():
    """Fiche vide, valide structurellement : renvoyée quand la fiche est invalide."""
    return {
        "version_fiche": VERSION_FICHE, "emetteur": "plancher",
        "chaudiere": {"commande": "relais", "relais": None, "marche": None, "piece_securite": None,
                      "minuterie_interne": {"actif": False, "minutes": 10, "ieee": None}},
        "tetes": {"role": "vanne", "consigne_ouverture": CONSIGNE_OUVERTURE_DEFAUT, "consigne_fermeture": CONSIGNE_FERMETURE_DEFAUT,
                  "decalage": None, "confirmation": "hvac_action"},
        "calendrier": {"entite": None, "zones": []},
        "meteo": {"previsions": None, "nebulosite": None, "nuages": None, "uv": None},
        "exterieur": {"sonde": None, "batterie": None, "rssi": None, "lqi": None},
        "notifications": {"services": []},
        "options": {"humidite": False, "volets": False, "essais": True, "piles": False,
                    "piece_reference_humidite": None, "gaz": None},
        "pieces": {},
        "reglages": {},
    }


def _fiche_sure(f):
    """Renvoie la fiche si elle a la forme attendue, sinon une fiche vide (aucune exception en aval)."""
    if isinstance(f, dict) and isinstance(f.get("pieces"), dict) and isinstance(f.get("options"), dict) \
            and isinstance(f.get("chaudiere"), dict) and isinstance(f.get("tetes"), dict) \
            and isinstance(f.get("calendrier"), dict) and isinstance(f.get("notifications"), dict) \
            and isinstance(f.get("meteo"), dict) and isinstance(f.get("exterieur"), dict) \
            and isinstance(f.get("reglages"), dict):
        return f
    return _vide()


def _cle_valide(cle):
    """Clé de pièce : ^[a-z][a-z0-9_]{0,30}$."""
    if not isinstance(cle, str) or len(cle) < 1 or len(cle) > 31:
        return False
    if cle[0] not in LETTRES:
        return False
    for c in cle:
        if c not in CARS_OBJET:
            return False
    return True


def _entite_valide(v, domaines):
    """Identifiant d'entité `domaine.objet` avec un domaine de la liste."""
    if not isinstance(v, str):
        return False
    morceaux = v.split(".")
    if len(morceaux) != 2 or morceaux[0] not in domaines or len(morceaux[1]) < 1:
        return False
    for c in morceaux[1]:
        if c not in CARS_OBJET:
            return False
    return True


def _zone_valide(v):
    if not isinstance(v, str) or len(v) < 1 or len(v) > 20:
        return False
    for c in v:
        if c not in CARS_ZONE:
            return False
    return True


def _dict(brut, cle, chemin, erreurs, autorisees):
    """Sous-dictionnaire facultatif (absent ou None -> {}) ; signale les clés inconnues."""
    v = brut.get(cle) if isinstance(brut, dict) else None
    if v is None:
        return {}
    if not isinstance(v, dict):
        erreurs.append("« %s » doit être un bloc (clé : valeur)." % chemin)
        return {}
    for k in v:
        if k not in autorisees:
            erreurs.append("Clé inconnue « %s » dans « %s » (faute de frappe ? clés admises : %s)."
                           % (k, chemin, ", ".join(autorisees)))
    return v


def _bool(v, defaut, chemin, erreurs):
    if v is None:
        return defaut
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        texte = v.strip().lower()
        if texte in VRAI:
            return True
        if texte in FAUX:
            return False
    if isinstance(v, int) and v in [0, 1]:
        return v == 1
    erreurs.append("« %s » doit valoir vrai ou faux (reçu : %s)." % (chemin, _court(v)))
    return defaut


def _court(v):
    texte = str(v)
    return texte if len(texte) <= 40 else texte[:40] + "…"


def _nombre(v, defaut, chemin, erreurs, minimum=None, maximum=None, strict=False):
    """Nombre facultatif (None -> défaut)."""
    if v is None:
        return defaut
    if not _est_nombre(v):
        erreurs.append("« %s » doit être un nombre (reçu : %s)." % (chemin, _court(v)))
        return defaut
    if minimum is not None and (v < minimum or (strict and v == minimum)):
        erreurs.append("« %s » doit être %s %s (reçu : %s)." % (chemin, "supérieur à" if strict else "au moins", minimum, v))
        return defaut
    if maximum is not None and v > maximum:
        erreurs.append("« %s » doit être au plus %s (reçu : %s)." % (chemin, maximum, v))
        return defaut
    return v


def _entite(v, domaines, chemin, erreurs, obligatoire=False):
    """Entité facultative ou obligatoire du bon domaine ; renvoie None si absente ou invalide."""
    if v is None:
        if obligatoire:
            erreurs.append("« %s » est obligatoire." % chemin)
        return None
    if not _entite_valide(v, domaines):
        erreurs.append("« %s » doit être un identifiant de la forme %s.objet (reçu : %s)."
                       % (chemin, " ou ".join(domaines), _court(v)))
        return None
    return v


# ============================================================
# CHARGEMENT
# ============================================================

def charger(brut):
    """Valide et complète la fiche. Renvoie (fiche, erreurs) ; ne lève jamais d'exception."""
    try:
        erreurs = []
        fiche = _charger(brut, erreurs)
        if erreurs:
            return _vide(), erreurs
        return fiche, []
    except Exception as e:
        return _vide(), ["Fiche illisible : %s." % _court(e)]


def _charger(brut, erreurs):
    if brut is None:
        erreurs.append("Fiche absente : la clé « chauffage » est introuvable dans la configuration de pyscript "
                       "(voir la documentation d'installation).")
        return _vide()
    if not isinstance(brut, dict):
        erreurs.append("La fiche doit être un bloc (clé : valeur), pas %s." % type(brut).__name__)
        return _vide()
    for k in brut:
        if k not in CLES_RACINE:
            erreurs.append("Clé inconnue « %s » à la racine de la fiche (clés admises : %s)." % (k, ", ".join(CLES_RACINE)))

    fiche = _vide()
    version = brut.get("version_fiche")
    if version != VERSION_FICHE or isinstance(version, bool):
        erreurs.append("« version_fiche » doit valoir %d (reçu : %s)." % (VERSION_FICHE, _court(version)))
    emetteur = brut.get("emetteur")
    if emetteur not in EMETTEURS:
        erreurs.append("« emetteur » doit valoir « plancher » ou « radiateurs » (reçu : %s)." % _court(emetteur))
        emetteur = "plancher"
    fiche["emetteur"] = emetteur

    # Calendrier
    cal = _dict(brut, "calendrier", "calendrier", erreurs, CLES_CALENDRIER)
    fiche["calendrier"]["entite"] = _entite(cal.get("entite"), ["calendar"], "calendrier.entite", erreurs, True)
    zones = cal.get("zones")
    liste_zones = []
    if not isinstance(zones, list) or len(zones) == 0:
        erreurs.append("« calendrier.zones » doit être une liste non vide de noms de zones (ex. [Z1, Z2]).")
    else:
        for z in zones:
            if not _zone_valide(z):
                erreurs.append("Nom de zone de calendrier invalide : %s (lettres, chiffres et _ seulement)." % _court(z))
            elif z in liste_zones:
                erreurs.append("Zone de calendrier en double : %s." % z)
            else:
                liste_zones.append(z)
    fiche["calendrier"]["zones"] = liste_zones

    # Chaudière
    chau = _dict(brut, "chaudiere", "chaudiere", erreurs, CLES_CHAUDIERE)
    commande = chau.get("commande")
    if commande is None:
        commande = "relais"
    if commande not in COMMANDES_CHAUDIERE:
        erreurs.append("« chaudiere.commande » doit valoir « relais » ou « aucune » (reçu : %s)." % _court(commande))
        commande = "relais"
    fiche["chaudiere"]["commande"] = commande
    if commande == "relais":
        fiche["chaudiere"]["relais"] = _entite(chau.get("relais"), ["switch"], "chaudiere.relais", erreurs, True)
        if chau.get("marche") is not None:
            erreurs.append("« chaudiere.marche » est inutile avec un relais (la marche est celle du relais) : à retirer.")
    else:
        if chau.get("relais") is not None:
            erreurs.append("« chaudiere.relais » est interdit quand « chaudiere.commande » vaut « aucune » (le chauffage ne commande pas la chaudière).")
        fiche["chaudiere"]["marche"] = _entite(chau.get("marche"), ["binary_sensor"], "chaudiere.marche", erreurs)
    mini = _dict(chau, "minuterie_interne", "chaudiere.minuterie_interne", erreurs, CLES_MINUTERIE)
    actif = _bool(mini.get("actif"), False, "chaudiere.minuterie_interne.actif", erreurs)
    # Durée envoyée au relais en dixièmes de seconde sur 16 bits : 65535 / 600 = 109 minutes au plus.
    # Minimum 6 minutes : l'ordre est renvoyé toutes les 5 minutes, une durée plus courte couperait le relais entre deux renvois.
    minutes = _nombre(mini.get("minutes"), 10, "chaudiere.minuterie_interne.minutes", erreurs, 6, 109)
    ieee = mini.get("ieee")
    if ieee is not None and (not isinstance(ieee, str) or ieee.strip() == ""):
        erreurs.append("« chaudiere.minuterie_interne.ieee » doit être un texte non vide.")
        ieee = None
    if actif and ieee is None:
        erreurs.append("« chaudiere.minuterie_interne.ieee » est obligatoire quand la minuterie interne est active.")
    if actif and commande == "aucune":
        erreurs.append("« chaudiere.minuterie_interne.actif » est impossible quand « chaudiere.commande » vaut « aucune » (pas de relais).")
    fiche["chaudiere"]["minuterie_interne"] = {"actif": actif, "minutes": minutes, "ieee": ieee}

    # Têtes (réglages communs)
    tet = _dict(brut, "tetes", "tetes", erreurs, CLES_TETES)
    ouv = _nombre(tet.get("consigne_ouverture"), CONSIGNE_OUVERTURE_DEFAUT, "tetes.consigne_ouverture", erreurs)
    fer = _nombre(tet.get("consigne_fermeture"), CONSIGNE_FERMETURE_DEFAUT, "tetes.consigne_fermeture", erreurs)
    if ouv <= fer:
        erreurs.append("« tetes.consigne_ouverture » doit être supérieure à « tetes.consigne_fermeture ».")
    confirmation = tet.get("confirmation")
    if confirmation is None:
        confirmation = "hvac_action"
    if confirmation not in CONFIRMATIONS:
        erreurs.append("« tetes.confirmation » doit valoir « hvac_action » ou « aucune » (reçu : %s)." % _court(confirmation))
        confirmation = "hvac_action"
    role = tet.get("role")
    if role is None:
        role = "vanne"
    if role not in ROLES_TETES:
        erreurs.append("« tetes.role » doit valoir « vanne » ou « consigne » (reçu : %s)." % _court(role))
        role = "vanne"
    fiche["tetes"] = {"role": role, "consigne_ouverture": ouv, "consigne_fermeture": fer,
                      "decalage": _nombre(tet.get("decalage"), None, "tetes.decalage", erreurs),
                      "confirmation": confirmation}

    # Météo, extérieur, notifications
    met = _dict(brut, "meteo", "meteo", erreurs, CLES_METEO)
    fiche["meteo"] = {
        "previsions": _entite(met.get("previsions"), ["weather"], "meteo.previsions", erreurs, True),
        "nebulosite": _entite(met.get("nebulosite"), ["weather"], "meteo.nebulosite", erreurs),
        "nuages": _entite(met.get("nuages"), ["sensor"], "meteo.nuages", erreurs),
        "uv": _entite(met.get("uv"), ["sensor"], "meteo.uv", erreurs),
    }
    ext = _dict(brut, "exterieur", "exterieur", erreurs, CLES_EXTERIEUR)
    fiche["exterieur"] = {"sonde": _entite(ext.get("sonde"), ["sensor"], "exterieur.sonde", erreurs),
                          "batterie": _entite(ext.get("batterie"), ["sensor"], "exterieur.batterie", erreurs),
                          "rssi": _entite(ext.get("rssi"), ["sensor"], "exterieur.rssi", erreurs),
                          "lqi": _entite(ext.get("lqi"), ["sensor"], "exterieur.lqi", erreurs)}
    notif = _dict(brut, "notifications", "notifications", erreurs, CLES_NOTIFICATIONS)
    services = notif.get("services")
    liste_services = []
    if services is not None:
        if not isinstance(services, list):
            erreurs.append("« notifications.services » doit être une liste (ex. [notify.mobile_app_telephone]).")
        else:
            for s in services:
                if _entite(s, ["notify"], "notifications.services", erreurs) is not None:
                    liste_services.append(s)
    fiche["notifications"] = {"services": liste_services}

    # Options (sauf celles qui désignent une pièce, traitées après les pièces)
    opt = _dict(brut, "options", "options", erreurs, CLES_OPTIONS)
    options = {
        "humidite": _bool(opt.get("humidite"), False, "options.humidite", erreurs),
        "volets": _bool(opt.get("volets"), False, "options.volets", erreurs),
        "essais": _bool(opt.get("essais"), True, "options.essais", erreurs),
        "piles": _bool(opt.get("piles"), False, "options.piles", erreurs),
        "piece_reference_humidite": None,
        "gaz": None,
    }
    gaz = opt.get("gaz")
    if gaz is not None:
        g = _dict(opt, "gaz", "options.gaz", erreurs, CLES_GAZ)
        if isinstance(gaz, dict):
            options["gaz"] = {
                "gazpar": _entite(g.get("gazpar"), ["sensor"], "options.gaz.gazpar", erreurs, True),
                "prix_kwh": _nombre(g.get("prix_kwh"), None, "options.gaz.prix_kwh", erreurs, 0, None, True),
                "debut_journee_h": _nombre(g.get("debut_journee_h"), GAZ_DEBUT_JOURNEE_DEFAUT_H,
                                           "options.gaz.debut_journee_h", erreurs, 0, 23),
            }
            if options["gaz"]["prix_kwh"] is None:
                erreurs.append("« options.gaz.prix_kwh » est obligatoire (prix du kWh, nombre positif).")
    fiche["options"] = options

    # Pièces
    pieces_brut = brut.get("pieces")
    pieces = {}
    if not isinstance(pieces_brut, dict) or len(pieces_brut) == 0:
        erreurs.append("« pieces » doit contenir au moins une pièce.")
        pieces_brut = {}
    elif len(pieces_brut) > PIECES_MAX:
        erreurs.append("« pieces » contient %d pièces ; le maximum est %d." % (len(pieces_brut), PIECES_MAX))
    tetes_vues = {}
    for cle in pieces_brut:
        if not _cle_valide(cle):
            erreurs.append("Clé de pièce invalide : %s (minuscules, chiffres et _ ; commence par une lettre ; 31 caractères "
                           "au plus)." % _court(cle))
            continue
        pieces[cle] = _piece(cle, pieces_brut[cle], liste_zones, options, tetes_vues, erreurs, role)
        if confirmation == "aucune" and (pieces[cle]["role_tetes"] or role) == "consigne":
            erreurs.append("« tetes.confirmation » ne peut pas valoir « aucune » pour la pièce %s : une tête de rôle « consigne » "
                           "exige que son état « hvac_action » soit rapporté." % cle)
    # Références entre pièces (après lecture de toutes les pièces)
    for cle in pieces:
        ref = pieces[cle]["ouverte_sur"]
        if ref is not None and (ref not in pieces or ref == cle):
            erreurs.append("« pieces.%s.ouverte_sur » doit désigner une AUTRE pièce existante (reçu : %s)." % (cle, _court(ref)))
            pieces[cle]["ouverte_sur"] = None
    fiche["pieces"] = pieces
    premiere = None
    for cle in pieces:
        premiere = cle
        break
    securite = chau.get("piece_securite")
    if securite is None:
        securite = premiere
    elif securite not in pieces:
        erreurs.append("« chaudiere.piece_securite » doit désigner une pièce existante (reçu : %s)." % _court(securite))
    fiche["chaudiere"]["piece_securite"] = securite
    reference = opt.get("piece_reference_humidite")
    if reference is None:
        # Défaut : la première pièce qui a un capteur d'humidité (sinon la première pièce).
        reference = premiere
        if options["humidite"]:
            for cle in pieces:
                if pieces[cle]["humidite"] is not None:
                    reference = cle
                    break
    elif reference not in pieces:
        erreurs.append("« options.piece_reference_humidite » doit désigner une pièce existante (reçu : %s)." % _court(reference))
    elif options["humidite"] and pieces[reference]["humidite"] is None:
        erreurs.append("« options.piece_reference_humidite » : la pièce %s n'a pas de capteur d'humidité." % reference)
    options["piece_reference_humidite"] = reference

    # Réglages avancés
    reg = brut.get("reglages")
    reglages = {}
    if reg is not None:
        if not isinstance(reg, dict):
            erreurs.append("« reglages » doit être un bloc (nom de constante : valeur).")
        else:
            for nom in reg:
                valeur = reg[nom]
                if nom not in CONSTANTES_PLANCHER:
                    erreurs.append("« reglages.%s » : constante inconnue (liste fermée, nom exact)." % _court(nom))
                elif nom in GRILLES:
                    ok = isinstance(valeur, list) and len(valeur) > 0
                    if ok:
                        for x in valeur:
                            if not _est_nombre(x):
                                ok = False
                    if not ok:
                        erreurs.append("« reglages.%s » doit être une liste non vide de nombres." % nom)
                    else:
                        reglages[nom] = list(valeur)
                elif not _est_nombre(valeur):
                    erreurs.append("« reglages.%s » doit être un nombre (reçu : %s)." % (nom, _court(valeur)))
                elif nom in BORNES_REGLAGES and not (BORNES_REGLAGES[nom][0] <= valeur <= BORNES_REGLAGES[nom][1]):
                    erreurs.append("« reglages.%s » doit être compris entre %s et %s (reçu : %s)."
                                   % (nom, BORNES_REGLAGES[nom][0], BORNES_REGLAGES[nom][1], _court(valeur)))
                else:
                    reglages[nom] = valeur
    fiche["reglages"] = reglages
    return fiche


def _sonde_deportee(t, cht, role, erreurs):
    """Sonde déportée d'une tête (rôle consigne) : renvoie (sonde, choix, option externe, option interne)."""
    sonde = _entite(t.get("sonde_deportee"), ["number"], cht + ".sonde_deportee", erreurs)
    if sonde is not None and role != "consigne":
        erreurs.append("« %s.sonde_deportee » n'a de sens que pour une tête de rôle « consigne »." % cht)
    choix = _entite(t.get("sonde_deportee_choix"), ["switch", "select"], cht + ".sonde_deportee_choix", erreurs)
    externe = t.get("choix_externe")
    interne = t.get("choix_interne")
    for cle_texte, valeur in [["choix_externe", externe], ["choix_interne", interne]]:
        if valeur is not None and (not isinstance(valeur, str) or valeur.strip() == ""):
            erreurs.append("« %s.%s » doit être un texte non vide." % (cht, cle_texte))
    if choix is not None:
        if sonde is None:
            erreurs.append("« %s.sonde_deportee_choix » exige « %s.sonde_deportee »." % (cht, cht))
        if choix.split(".")[0] == "select":
            if not isinstance(externe, str) or externe.strip() == "" or not isinstance(interne, str) or interne.strip() == "":
                erreurs.append("« %s » : avec un choix de type « select », « choix_externe » et « choix_interne » (options exactes) sont obligatoires." % cht)
            elif externe == interne:
                erreurs.append("« %s » : « choix_externe » et « choix_interne » doivent être différents." % cht)
        elif externe is not None or interne is not None:
            erreurs.append("« %s » : « choix_externe » et « choix_interne » ne s'emploient qu'avec un choix de type « select »." % cht)
    elif externe is not None or interne is not None:
        erreurs.append("« %s » : « choix_externe » et « choix_interne » exigent « sonde_deportee_choix » de type « select »." % cht)
    return sonde, choix, externe, interne


def _piece(cle, p, zones, options, tetes_vues, erreurs, role_defaut="vanne"):
    ch = "pieces." + cle
    res = {"nom": cle.replace("_", " "), "calendrier": None, "sonde": None, "sonde_nom": None, "humidite": None,
           "sonde_batterie": None, "sonde_rssi": None, "sonde_lqi": None,
           "role_tetes": None, "tetes": [], "fenetres": [], "douche": False, "occupation_nuit": False, "g_transmis": "auto",
           "chaudiere_seule_limitee": False, "ouverte_sur": None, "tolerance_ouverte": TOLERANCE_OUVERTE_DEFAUT}
    if not isinstance(p, dict):
        erreurs.append("« %s » doit être un bloc (clé : valeur)." % ch)
        return res
    for k in p:
        if k not in CLES_PIECE:
            erreurs.append("Clé inconnue « %s » dans « %s » (clés admises : %s)." % (k, ch, ", ".join(CLES_PIECE)))
    nom = p.get("nom")
    if nom is None:
        nom = res["nom"]
    elif not isinstance(nom, str) or nom.strip() == "":
        erreurs.append("« %s.nom » doit être un texte non vide." % ch)
        nom = res["nom"]
    res["nom"] = nom
    cal = p.get("calendrier")
    if cal not in zones:
        erreurs.append("« %s.calendrier » doit être l'une des zones de « calendrier.zones » (reçu : %s)." % (ch, _court(cal)))
    res["calendrier"] = cal
    res["sonde"] = _entite(p.get("sonde"), ["sensor"], ch + ".sonde", erreurs, True)
    sonde_nom = p.get("sonde_nom")
    if sonde_nom is None:
        sonde_nom = "Thermomètre " + nom
    elif not isinstance(sonde_nom, str) or sonde_nom.strip() == "":
        erreurs.append("« %s.sonde_nom » doit être un texte non vide." % ch)
        sonde_nom = "Thermomètre " + nom
    res["sonde_nom"] = sonde_nom
    res["humidite"] = _entite(p.get("humidite"), ["sensor"], ch + ".humidite", erreurs)
    res["sonde_batterie"] = _entite(p.get("sonde_batterie"), ["sensor"], ch + ".sonde_batterie", erreurs)
    res["sonde_rssi"] = _entite(p.get("sonde_rssi"), ["sensor"], ch + ".sonde_rssi", erreurs)
    res["sonde_lqi"] = _entite(p.get("sonde_lqi"), ["sensor"], ch + ".sonde_lqi", erreurs)

    role_piece = p.get("role_tetes")
    if role_piece is not None and role_piece not in ROLES_TETES:
        erreurs.append("« %s.role_tetes » doit valoir « vanne » ou « consigne » (reçu : %s)." % (ch, _court(role_piece)))
        role_piece = None
    res["role_tetes"] = role_piece
    role_effectif = role_piece or role_defaut

    tetes = p.get("tetes")
    if not isinstance(tetes, list) or len(tetes) == 0:
        erreurs.append("« %s.tetes » doit contenir au moins une tête." % ch)
        tetes = []
    for i in range(len(tetes)):
        t = tetes[i]
        cht = "%s.tetes[%d]" % (ch, i + 1)
        if not isinstance(t, dict):
            erreurs.append("« %s » doit être un bloc (entite, nom…)." % cht)
            continue
        for k in t:
            if k not in CLES_TETE:
                erreurs.append("Clé inconnue « %s » dans « %s » (clés admises : %s)." % (k, cht, ", ".join(CLES_TETE)))
        entite = _entite(t.get("entite"), ["climate"], cht + ".entite", erreurs, True)
        if entite is not None:
            if entite in tetes_vues:
                erreurs.append("La tête %s est déclarée dans deux pièces (%s et %s) : une tête n'appartient qu'à une pièce."
                               % (entite, tetes_vues[entite], cle))
            tetes_vues[entite] = cle
        nom_tete = t.get("nom")
        if nom_tete is None:
            nom_tete = nom
        elif not isinstance(nom_tete, str) or nom_tete.strip() == "":
            erreurs.append("« %s.nom » doit être un texte non vide." % cht)
            nom_tete = nom
        sonde_dep, choix_dep, externe, interne = _sonde_deportee(t, cht, role_effectif, erreurs)
        res["tetes"].append({"entite": entite, "nom": nom_tete,
                             "sonde_deportee": sonde_dep, "sonde_deportee_choix": choix_dep,
                             "choix_externe": externe, "choix_interne": interne,
                             "decalage_entite": _entite(t.get("decalage_entite"), ["number"], cht + ".decalage_entite", erreurs),
                             "batterie": _entite(t.get("batterie"), ["sensor"], cht + ".batterie", erreurs),
                             "rssi": _entite(t.get("rssi"), ["sensor"], cht + ".rssi", erreurs),
                             "lqi": _entite(t.get("lqi"), ["sensor"], cht + ".lqi", erreurs),
                             "defaut": _entite(t.get("defaut"), ["binary_sensor"], cht + ".defaut", erreurs)})

    fenetres = p.get("fenetres")
    if fenetres is not None and not isinstance(fenetres, list):
        erreurs.append("« %s.fenetres » doit être une liste." % ch)
        fenetres = []
    for i in range(len(fenetres or [])):
        w = fenetres[i]
        chw = "%s.fenetres[%d]" % (ch, i + 1)
        if not isinstance(w, dict):
            erreurs.append("« %s » doit être un bloc (surface, orientation, volet)." % chw)
            continue
        for k in w:
            if k not in CLES_FENETRE:
                erreurs.append("Clé inconnue « %s » dans « %s » (clés admises : %s)." % (k, chw, ", ".join(CLES_FENETRE)))
        surface = w.get("surface")
        if not _est_nombre(surface) or surface <= 0:
            erreurs.append("« %s.surface » doit être un nombre supérieur à 0 (m²)." % chw)
        orientation = w.get("orientation")
        if not _est_nombre(orientation) or orientation < 0 or orientation > 360:
            erreurs.append("« %s.orientation » doit être un nombre entre 0 et 360 (0 nord, 90 est, 180 sud, 270 ouest)." % chw)
        res["fenetres"].append({
            "surface": surface, "orientation": orientation,
            "volet": _entite(w.get("volet"), ["cover"], chw + ".volet", erreurs),
            "transmission_volet_ferme": _nombre(w.get("transmission_volet_ferme"), TRANSMISSION_VOLET_FERME_DEFAUT,
                                                chw + ".transmission_volet_ferme", erreurs, 0, 1),
        })

    res["douche"] = _bool(p.get("douche"), False, ch + ".douche", erreurs)
    res["occupation_nuit"] = _bool(p.get("occupation_nuit"), False, ch + ".occupation_nuit", erreurs)
    for option in ["douche", "occupation_nuit"]:
        if res[option] and (not options["humidite"] or res["humidite"] is None):
            erreurs.append("« %s.%s » exige « options.humidite: true » et un capteur « %s.humidite »." % (ch, option, ch))
    g = p.get("g_transmis")
    if g is None:
        g = "auto"
    elif isinstance(g, str) and g.strip().lower() == "auto":
        g = "auto"
    else:
        g = _bool(g, "auto", ch + ".g_transmis", erreurs)
    res["g_transmis"] = g
    res["chaudiere_seule_limitee"] = _bool(p.get("chaudiere_seule_limitee"), False, ch + ".chaudiere_seule_limitee", erreurs)
    ouverte = p.get("ouverte_sur")
    if ouverte is not None and not isinstance(ouverte, str):
        erreurs.append("« %s.ouverte_sur » doit être la clé d'une autre pièce." % ch)
        ouverte = None
    res["ouverte_sur"] = ouverte
    res["tolerance_ouverte"] = _nombre(p.get("tolerance_ouverte"), TOLERANCE_OUVERTE_DEFAUT, ch + ".tolerance_ouverte",
                                       erreurs, 0)
    return res


# ============================================================
# DÉRIVATIONS (formes des anciennes constantes)
# ============================================================

def _numero_tetes(f):
    """Liste de (piece, numéro 1..n, tête) dans l'ordre de la fiche."""
    res = []
    for cle in f["pieces"]:
        tetes = f["pieces"][cle]["tetes"]
        for i in range(len(tetes)):
            res.append([cle, i + 1, tetes[i]])
    return res


def zones_regulateur(f):
    """Forme de `regulateur.ZONES`."""
    f = _fiche_sure(f)
    res = {}
    for cle in f["pieces"]:
        p = f["pieces"][cle]
        entites = []
        for t in p["tetes"]:
            entites.append(t["entite"])
        zone = {"libelle": p["nom"], "sonde_libelle": p["sonde_nom"], "calendrier": p["calendrier"],
                "sonde": p["sonde"], "tetes": entites, "modele": cle}
        if p["douche"]:
            zone["humidite_douche"] = p["humidite"]
        res[cle] = zone
    return res


def tetes_regulateur(f):
    """Forme de `regulateur.TETES` : {entité: {libelle, pile, bouton}}, clé de pile `tete_<piece>_<n>`."""
    f = _fiche_sure(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        cle = "tete_%s_%d" % (piece, n)
        res[t["entite"]] = {"libelle": t["nom"], "pile": cle, "bouton": "input_button.piles_" + cle}
    return res


def commande_chaudiere(f):
    """Commande de la chaudière : « relais » (défaut) ou « aucune » (chaudière autonome)."""
    f = _fiche_sure(f)
    return f["chaudiere"].get("commande") or "relais"


def roles_zones(f):
    """{pièce: « vanne » | « consigne »} : rôle propre à la pièce, sinon rôle commun des têtes."""
    f = _fiche_sure(f)
    commun = f["tetes"].get("role") or "vanne"
    res = {}
    for cle in f["pieces"]:
        res[cle] = f["pieces"][cle].get("role_tetes") or commun
    return res


def sondes_deportees(f):
    """{tête: {piece, valeur, choix, externe, interne}} pour les têtes qui déclarent une sonde déportée."""
    f = _fiche_sure(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        if t.get("sonde_deportee") is not None:
            res[t["entite"]] = {"piece": piece, "valeur": t["sonde_deportee"], "choix": t.get("sonde_deportee_choix"),
                                "externe": t.get("choix_externe"), "interne": t.get("choix_interne")}
    return res


def decalages(f):
    """Forme de `regulateur.DECALAGES` : {tête: entité du décalage local} (têtes de rôle vanne qui en déclarent un ;
    le décalage n'est jamais écrit sur une tête de rôle consigne)."""
    f = _fiche_sure(f)
    roles = roles_zones(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        if roles[piece] == "consigne":
            continue
        if t["decalage_entite"] is not None:
            res[t["entite"]] = t["decalage_entite"]
    return res


def boutons_thermometres(f):
    """Forme de `regulateur.PILES_BOUTONS_THERMOMETRES` : {bouton: pièce}."""
    f = _fiche_sure(f)
    res = {}
    for cle in f["pieces"]:
        res["input_button.piles_thermometre_" + cle] = cle
    return res


def thermometres_interieurs(f):
    """Forme de `regulateur.PILES_THERMOMETRES_INTERIEURS` : clés de piles des thermomètres de pièce."""
    f = _fiche_sure(f)
    res = []
    for cle in f["pieces"]:
        res.append("thermometre_" + cle)
    return res


def _g_transmis(p):
    """g_transmis résolu : False si faux ou si « auto » et surface vitrée totale < SURFACE_VITREE_G_MIN."""
    if p["g_transmis"] is False:
        return False
    if p["g_transmis"] is True:
        return True
    total = 0.0
    for w in p["fenetres"]:
        total += w["surface"]
    return total >= SURFACE_VITREE_G_MIN


def zones_apprentissage(f):
    """Forme de `apprentissage.ZONES` ; vitrage = [surface, azimut, volet ou None] (None si options.volets est faux)."""
    f = _fiche_sure(f)
    volets = f["options"]["volets"]
    res = {}
    for cle in f["pieces"]:
        p = f["pieces"][cle]
        vitrages = []
        for w in p["fenetres"]:
            vitrages.append([w["surface"], w["orientation"], w["volet"] if volets else None])
        zone = {"sonde": p["sonde"], "humidite": p["humidite"] if f["options"]["humidite"] else None,
                "vitrages": vitrages}
        if not _g_transmis(p):
            zone["g_transmis"] = False
        if p["occupation_nuit"]:
            zone["occupation_nuit"] = True
        res[cle] = zone
    return res


def transmissions_volet(f):
    """{pièce: [transmission d'un volet fermé de chaque vitrage]} (même ordre que `zones_apprentissage`)."""
    f = _fiche_sure(f)
    res = {}
    for cle in f["pieces"]:
        liste = []
        for w in f["pieces"][cle]["fenetres"]:
            liste.append(w["transmission_volet_ferme"])
        res[cle] = liste
    return res


def zones_dalle(f):
    """Forme de `modele_dalle.ZONES`."""
    f = _fiche_sure(f)
    res = {}
    for cle in f["pieces"]:
        p = f["pieces"][cle]
        res[cle] = {"sonde": p["sonde"], "humidite": p["humidite"] if f["options"]["humidite"] else None}
    return res


def zones_collecte(f):
    """Forme de `collecte.ZONES` : une entrée par tête, clé `<piece>_<n>`."""
    f = _fiche_sure(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        res["%s_%d" % (piece, n)] = {"sonde": f["pieces"][piece]["sonde"], "thermostat": t["entite"]}
    return res


def zone_thermique(f):
    """Forme de `collecte.THERMAL_ZONE` : {zone de collecte: pièce}."""
    f = _fiche_sure(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        res["%s_%d" % (piece, n)] = piece
    return res


def zones_calendrier(f):
    """Liste des zones du calendrier (`calendrier.VALID_ZONES`, `essais.ZONES_CALENDRIER`)."""
    f = _fiche_sure(f)
    return list(f["calendrier"].get("zones") or [])


def petites_pieces(f):
    """Forme de `regulateur.PETITES_PIECES`."""
    f = _fiche_sure(f)
    res = []
    for cle in f["pieces"]:
        if f["pieces"][cle]["chaudiere_seule_limitee"]:
            res.append(cle)
    return res


def pieces_ouvertes(f):
    """{pièce: [pièce de référence, tolérance °C]} pour les pièces ouvertes sur une autre."""
    f = _fiche_sure(f)
    res = {}
    for cle in f["pieces"]:
        p = f["pieces"][cle]
        if p["ouverte_sur"] is not None:
            res[cle] = [p["ouverte_sur"], p["tolerance_ouverte"]]
    return res


def appareils_piles(f):
    """Appareils suivis par `piles.py` : {clé: {libelle, famille, groupe, principale, entites}}.

    `batterie`, `rssi`, `lqi`, `defaut` : entités facultatives de la fiche (None si non déclarées) ; sans signal,
    le suivi des piles n'applique aucun effet de signal."""
    f = _fiche_sure(f)
    res = {}
    for piece, n, t in _numero_tetes(f):
        entites = [t["entite"]]
        if t["decalage_entite"] is not None:
            entites.append(t["decalage_entite"])
        res["tete_%s_%d" % (piece, n)] = {"libelle": "Tête " + t["nom"], "famille": "tete", "groupe": "tetes",
                                          "principale": t["entite"], "entites": entites,
                                          "batterie": t["batterie"], "rssi": t["rssi"], "lqi": t["lqi"],
                                          "defaut": t["defaut"]}
    for cle in f["pieces"]:
        p = f["pieces"][cle]
        entites = [p["sonde"]]
        if p["humidite"] is not None:
            entites.append(p["humidite"])
        res["thermometre_" + cle] = {"libelle": p["sonde_nom"], "famille": "thermometre", "groupe": "thermometres",
                                     "principale": p["sonde"], "entites": entites,
                                     "batterie": p["sonde_batterie"], "rssi": p["sonde_rssi"],
                                     "lqi": p["sonde_lqi"], "defaut": None}
    sonde = f["exterieur"].get("sonde")
    if sonde is not None:
        res["thermometre_exterieur"] = {"libelle": "Thermomètre extérieur", "famille": "exterieur",
                                        "groupe": "thermometres", "principale": sonde, "entites": [sonde],
                                        "batterie": f["exterieur"].get("batterie"),
                                        "rssi": f["exterieur"].get("rssi"), "lqi": f["exterieur"].get("lqi"),
                                        "defaut": None}
    return res


def services_notification(f):
    """Noms des services de notification SANS le domaine (« mobile_app_telephone » pour notify.mobile_app_telephone)."""
    f = _fiche_sure(f)
    res = []
    for s in f["notifications"].get("services") or []:
        res.append(s.split(".")[1])
    return res


def constantes(f):
    """Constantes dépendant de l'émetteur, après surcharge par `reglages`."""
    f = _fiche_sure(f)
    base = CONSTANTES_RADIATEURS if f.get("emetteur") == "radiateurs" else CONSTANTES_PLANCHER
    res = {}
    for nom in base:
        valeur = base[nom]
        res[nom] = list(valeur) if isinstance(valeur, list) else valeur
    reglages = f.get("reglages") or {}
    for nom in reglages:
        if nom in res:
            valeur = reglages[nom]
            res[nom] = list(valeur) if isinstance(valeur, list) else valeur
    return res


# ============================================================
# EMPREINTE
# ============================================================

def _representation(v):
    """Représentation déterministe (clés triées ; 30 et 30.0 identiques) d'une valeur JSON."""
    if isinstance(v, dict):
        morceaux = []
        for k in sorted(v.keys(), key=str):
            morceaux.append(_representation(k) + ":" + _representation(v[k]))
        return "{" + ",".join(morceaux) + "}"
    if isinstance(v, list):
        morceaux = []
        for x in v:
            morceaux.append(_representation(x))
        return "[" + ",".join(morceaux) + "]"
    if isinstance(v, bool):
        return "T" if v else "F"
    if isinstance(v, float) and v == math.floor(v) and abs(v) < 1e15:
        return str(int(v))
    return repr(v)


def _sans_defauts_des_modes(f):
    """Copie de la fiche sans les clés des modes de chauffe quand elles valent leur défaut : l'empreinte d'une fiche
    qui n'emploie pas les modes reste celle d'avant leur ajout (une mise à jour du code ne change pas l'empreinte)."""
    chaudiere = {}
    for k in f["chaudiere"]:
        v = f["chaudiere"][k]
        if (k == "commande" and v == "relais") or (k == "marche" and v is None):
            continue
        chaudiere[k] = v
    tetes = {}
    for k in f["tetes"]:
        if k == "role" and f["tetes"][k] == "vanne":
            continue
        tetes[k] = f["tetes"][k]
    pieces = {}
    for cle in f["pieces"]:
        p = {}
        for k in f["pieces"][cle]:
            if k == "role_tetes" and f["pieces"][cle][k] is None:
                continue
            if k == "tetes":
                liste = []
                for t in f["pieces"][cle][k]:
                    tete = {}
                    for kt in t:
                        if kt in ["sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"] and t[kt] is None:
                            continue
                        tete[kt] = t[kt]
                    liste.append(tete)
                p[k] = liste
            else:
                p[k] = f["pieces"][cle][k]
        pieces[cle] = p
    res = {}
    for k in f:
        res[k] = f[k]
    res["chaudiere"] = chaudiere
    res["tetes"] = tetes
    res["pieces"] = pieces
    return res


def empreinte(f):
    """Entier calculé à la main (somme pondérée des caractères de la représentation triée) : sans `hashlib`."""
    texte = _representation(_sans_defauts_des_modes(_fiche_sure(f)))
    total = 0
    for i in range(len(texte)):
        total = (total * 31 + ord(texte[i]) * (i % 97 + 1)) % 2147483647
    return total
