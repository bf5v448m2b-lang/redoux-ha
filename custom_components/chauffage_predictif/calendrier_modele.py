"""Semaine de travail proposée et titres d'événements (logique pure, sans Home Assistant).

La semaine habituelle se règle dans la grille de l'onglet Programme (`grille.py`) ; le calendrier de Home Assistant sert
aux exceptions et n'est jamais écrit par l'assistant. Ce module garde le modèle « semaine de travail » (point de départ
de la grille, en heures entières : une heure h = la plage qui commence à h h) et le titre lu par le moteur
(« CODE - Confort », voir `moteur/calendrier.py`, `parse_message`)."""

# Jours de la semaine dans l'ordre (clé de grille) et code correspondant dans une règle de répétition (RRULE).
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
CODES_RRULE = {"lundi": "MO", "mardi": "TU", "mercredi": "WE", "jeudi": "TH", "vendredi": "FR", "samedi": "SA",
               "dimanche": "SU"}

MODELE_SEMAINE_TRAVAIL = "semaine_travail"

# Les deux options du premier écran du calendrier.
CHOIX_EXISTANT = "existant"
CHOIX_CREER = "creer"

NOM_CALENDRIER_DEFAUT = "Chauffage"      # nom proposé pour le calendrier des exceptions

# Semaine de travail : lundi-vendredi 6-8 h et 17-22 h, samedi-dimanche 8-22 h. Plages [début, fin[ en heures.
PLAGES_TRAVAIL_SEMAINE = [(6, 8), (17, 22)]
PLAGES_TRAVAIL_WEEKEND = [(8, 22)]
JOURS_WEEKEND = ["samedi", "dimanche"]

MODE_CONFORT = "Confort"          # modes écrits dans le titre des événements du programme (« Éco » : voir MODE_TITRES du moteur)
MODE_ECO = "Éco"


def _heures(plages):
    res = []
    for debut, fin in plages:
        res.extend(range(debut, fin))
    return res


def semaines_type(modele):
    """{jour: [heures]} du modèle (« semaine_travail »). Modèle inconnu : semaine vide."""
    grille = {}
    for jour in JOURS:
        grille[jour] = []
        if modele == MODELE_SEMAINE_TRAVAIL:
            plages = PLAGES_TRAVAIL_WEEKEND if jour in JOURS_WEEKEND else PLAGES_TRAVAIL_SEMAINE
            grille[jour] = _heures(plages)
    return grille


def heures_valides(valeurs):
    """Liste triée, sans doublon, des heures entières 0..23 trouvées dans `valeurs` (texte ou entier) ; le reste est ignoré."""
    res = []
    for v in valeurs or []:
        try:
            h = int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= h <= 23 and h not in res:
            res.append(h)
    return sorted(res)


def titre_evenement(zone_nom_court, mode=MODE_CONFORT):
    """Titre lu par le moteur : `Z1 - Confort` ou `Z1 - Éco`."""
    return "%s - %s" % (zone_nom_court, mode)
