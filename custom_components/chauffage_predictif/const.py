"""Constantes de l'intégration « Redoux » (module pur : aucune importation de Home Assistant)."""

DOMAIN = "chauffage_predictif"
TITRE = "Redoux"
ANCIEN_TITRE = "Chauffage prédictif"     # nom affiché jusqu'à la version 0.3.0 ; le domaine technique ne change pas

# Préfixe de tous les identifiants d'entités de l'intégration (spécification, § 1) : `<plateforme>.chauffage_predictif_<suffixe>`.
PREFIXE_ENTITE = "chauffage_predictif_"

# Plateformes de l'intégration (le lot 4 y ajoute sensor, binary_sensor, number, switch, button).
PLATEFORMES = ["sensor", "binary_sensor", "number", "switch", "button", "select", "text", "time", "climate", "calendar"]

# Modes de marche (clé `mode` des options de l'entrée ; observation par défaut à la création).
MODE_OBSERVATION = "observation"
MODE_ACTIF = "actif"
CLE_MODE = "mode"

# Mémoire (Store) : clés de stockage, version du format, délai de sauvegarde différée.
CLE_MEMOIRE = DOMAIN + ".memoire"
CLE_MEMOIRE_VEILLE = DOMAIN + ".memoire_veille"
PREFIXE_MEMOIRE_ARCHIVE = DOMAIN + ".memoire_archive_"
VERSION_MEMOIRE = 1
DELAI_SAUVEGARDE_S = 300

# Appels de service autorisés en observation : lectures seulement (le reste est retenu et journalisé).
LECTURES_PERMISES = (("calendar", "get_events"), ("weather", "get_forecasts"))

# Tailles des anneaux de journal.
TAILLE_JOURNAL_COMMANDES = 500
TAILLE_JOURNAL_ERREURS = 100

# Délai d'attente d'un appel de service de HA depuis le fil du moteur (secondes) et seuil d'alerte d'un calcul.
DELAI_APPEL_S = 60
SEUIL_CALCUL_LONG_S = 240
# Attente maximale de la fin du calcul en cours au déchargement (un appel de service peut durer DELAI_APPEL_S).
ATTENTE_DECHARGEMENT_S = DELAI_APPEL_S + 5

# Services de l'intégration -> fonction `@service` du moteur qui les réalise.
SERVICES_MOTEUR = {
    "essai_programmer": "chauffage_essai_programmer",
    "essai_annuler": "chauffage_essai_annuler",
    "apprentissage_reinitialiser": "chauffage_apprentissage_reinitialiser",
    "apprentissage_amorcer_solaire": "chauffage_apprentissage_amorcer_solaire",
    "modele_dalle_ecarter": "chauffage_modele_dalle_ecarter",
    "gaz_importer_heures": "chauffage_gaz_importer_heures",
    "piles_importer": "chauffage_piles_importer",
    "recalculer": "chauffage_regulateur_test",
}
# Services réalisés par la colle (sans fonction du moteur).
SERVICES_COLLE = ("lire_etat", "signaler_suivi", "programme_enregistrer", "programme_lire", "fonctions_lire", "fonction_regler")
ETATS_SUIVI = ("en_cours", "ok", "erreur", "termine")

# Consignes de départ saisies à l'assistant : clé de `options["consignes"]` -> nom du réglage du moteur.
CONSIGNES_INITIALES = {
    "confort": "input_number.chauffage_confort",
    "eco": "input_number.chauffage_eco",
    "absent": "input_number.chauffage_absent",
    "hors_gel": "input_number.chauffage_hors_gel",
}

# Bouton de l'intégration sans équivalent dans le moteur : relance du calcul (service `recalculer`).
BOUTON_RECALCULER = "recalculer"

# Programme de la semaine (grilles de 30 minutes par zone) : stockage, calendrier dédié, rechargement évité.
CLE_GRILLES = DOMAIN + ".grilles"
VERSION_GRILLES = 1
NOM_CALENDRIER_PROGRAMME = "Programme chauffage"      # nom du calendrier local créé et géré par l'intégration seule
DOMAINE_CALENDRIER_LOCAL = "local_calendar"
# Clé de `hass.data` : posée avant une mise à jour d'options qui ne demande pas de rechargement (voir `__init__._recharger`).
CLE_SANS_RECHARGEMENT = DOMAIN + "_sans_rechargement"

# Clés de `hass.data` du rechargement de l'entrée : celle des rechargements programmés (`__init__._recharger`) et celle d'un
# changement de fonction demandé depuis le panneau (posée par `fonctions_ha`, levée au début du chargement suivant).
CLE_RECHARGEMENT = DOMAIN + "_rechargement"
CLE_CHANGEMENT_FONCTION = DOMAIN + "_changement_fonction"
DUREE_CHANGEMENT_FONCTION_S = 60

# `hass.data` : nombre d'essais de radiateurs électriques en cours (seul moment où un relais est commandé hors pilotage réel).
CLE_ESSAI_RADIATEURS = DOMAIN + "_essai_radiateurs"
# `hass.data` : relais de radiateurs que Redoux vient d'éteindre en quittant le pilotage réel, et qui n'ont pas encore répondu.
CLE_RADIATEURS_EN_SORTIE = DOMAIN + "_radiateurs_en_sortie"
