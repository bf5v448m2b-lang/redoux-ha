# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
import math
from datetime import datetime, timedelta

import chauffage_fiche

# Fiche de la maison (maison.yaml) : pièces, têtes, relais, calendrier, météo, notifications, émetteur.
# Fiche invalide (ERREURS_FICHE non vide) : le régulateur ne décide plus rien et coupe le relais s'il est allumé
# (voir `arret_fiche_invalide`).
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
CONST = chauffage_fiche.constantes(FICHE)


# ============================================================
# REGULATEUR DE CHAUFFE V1
#
# SIMULATION (par défaut) : calcule et journalise ce qu'il ferait,
# sans AUCUN appel de service switch ou climate.
#
# REEL : uniquement si input_boolean.chauffage_pilotage_reel ET
# input_boolean.chauffage_general sont ON. Commande alors :
# - les têtes thermostatiques (consigne haute = ouverture,
#   consigne basse = fermeture, retour d'état par hvac_action) ;
# - le relais chaudière, jamais sans une tête confirmée ouverte.
# Couper l'un des deux interrupteurs arrête immédiatement le relais.
#
# Il suit le calendrier, anticipe les relances (retard du plancher,
# soleil prévu), attend le soleil quand il suffit, et protège
# l'installation (têtes, relais, sondes, chauffe sans effet).
# ============================================================

CALENDAR_STATE = "pyscript.chauffage_calendar_state"
MODELE = "pyscript.chauffage_modele"
SOLAIRE = "pyscript.chauffage_solaire_prevision"
REGULATEUR = "pyscript.chauffage_regulateur"
MEMOIRE = "pyscript.chauffage_regulateur_memoire"

GENERAL_ENABLE = "input_boolean.chauffage_general"
PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"
HORS_GEL = "input_number.chauffage_hors_gel"
CYCLE_MIN = "input_number.chauffage_cycle_min"
FENETRE_DELTA = "input_number.chauffage_fenetre_delta"
FENETRE_DUREE = "input_number.chauffage_fenetre_duree"

# Sonde d'air extérieure. Météo-France sert de secours
# si elle ne transmet plus depuis plus de SONDE_EXTERIEURE_AGE_MAX_MIN minutes.
# Sans sonde dans la fiche (None), Météo-France est la seule source de la température extérieure.
SONDE_EXTERIEURE = FICHE["exterieur"].get("sonde")
SONDE_EXTERIEURE_FIABLE = True
SONDE_EXTERIEURE_AGE_MAX_MIN = 120
# Suivi des piles (piles.py) : signal radio moyen de chaque appareil, cité quand la sonde se tait.
# Repères des bandes de piles.py (RSSI, dBm) : bon >= -65 > correct >= -75 > faible >= -85 > très faible.
PILES = "pyscript.chauffage_piles"
PILES_SONDE_EXTERIEURE = "thermometre_exterieur"
PILES_THERMOMETRES_INTERIEURS = chauffage_fiche.thermometres_interieurs(FICHE)
SIGNAL_BON = -65.0
SIGNAL_FAIBLE = -75.0
SIGNAL_FRAGILE = -85.0
# Si la sonde s'écarte trop de Météo-France, c'est qu'elle est en plein soleil,
# collée à un mur chaud ou en fin de pile : on repasse sur Météo-France.
# Écart typique : +1,3 °C la nuit (acceptable), jusqu'à +7,7 °C l'après-midi
# quand le soleil atteint la sonde. Au-delà de 3 °C d'écart, Météo-France est plus
# juste ; on ne prévient qu'au-delà de 8 °C (panne ou sonde déplacée).
SONDE_EXTERIEURE_ECART_MAX = 3.0
SONDE_EXTERIEURE_ECART_ALERTE = 8.0

# Panne de sonde intérieure (pile à changer, perte Zigbee) :
# 1) on tient sur la dernière mesure connue,
# 2) puis on estime la zone d'après les autres pièces (jusqu'à 24 h,
#    le temps de trouver et de remplacer une pile),
# 3) si plus aucune sonde ne répond, on arrête toute chauffe.
SONDE_MAINTIEN_MIN = 45.0
# Une sonde à pile qui meurt garde sa dernière valeur dans HA pendant des heures
# avant d'être déclarée indisponible : au-delà de ce silence, elle est traitée
# comme muette (les sondes normales transmettent toutes les 15 à 70 min).
SONDE_MUETTE_MIN = 120.0
SONDE_ESTIMATION_MAX_H = 24.0
ECART_ZONES_ALPHA = 0.1

# Chauffe sans effet : vanne bloquée, chaudière en défaut, sonde figée.
# Au bout de CHAUFFE_SANS_PROGRES_H sans montée, on arrête et on alerte.
CHAUFFE_SANS_PROGRES_H = CONST["CHAUFFE_SANS_PROGRES_H"]
# Une dalle froide peut mettre plusieurs heures à réagir : la limite n'est jamais inférieure au retard + cette marge.
MARGE_PROGRES_APRES_RETARD_H = CONST["MARGE_PROGRES_APRES_RETARD_H"]
PROGRES_MINIMAL = 0.1
# Le gain se compte depuis le point le plus bas atteint depuis l'ouverture de la vanne (la pièce
# continue de baisser pendant le retard de la dalle : un gain compté depuis le départ serait jugé à tort sans effet).
# Une zone suivie qui gagne au moins PROGRES_EFFACE_DEFAUTS °C remet le compteur de défauts à zéro (des fausses alertes
# espacées ne doivent pas verrouiller le chauffage).
PROGRES_EFFACE_DEFAUTS = 0.3
# Version de la règle de sécurité : à chaque changement de règle, les défauts comptés par l'ancienne règle sont effacés
# une fois. Publiée : prouve que cette version tourne.
SECURITE_VERSION = 2
PAUSE_DEFAUT_H = 1.0
DEFAUTS_AVANT_VERROU = 3
METEO = FICHE["meteo"]["previsions"]

# Zones thermiques : une par pièce de la fiche (ordre de la fiche).
# « libelle » et « sonde_libelle » : noms d'usage dans les notifications.
ZONES = chauffage_fiche.zones_regulateur(FICHE)

# Douches : l'eau chaude réchauffe la salle de bain, ce n'est pas l'état thermique de la pièce.
# Une douche typique : humidité +10 à +22 points, température +0,1 à +0,5 °C, humidité revenue
# en 40 à 150 min (parfois 4 h). Pendant la douche et jusqu'au retour de l'humidité,
# la sonde est traitée comme perturbée : même repli qu'une sonde muette (dernière
# mesure d'avant la douche 45 min, puis estimation par les autres pièces). Détection
# des fenêtres suspendue, apprentissage écarté (il lit l'indicateur publié).
DOUCHE_HAUSSE = 8.0           # points d'humidité au-dessus du minimum de l'heure écoulée
DOUCHE_RETOUR = 3.0           # fin : humidité revenue à 3 points de son niveau d'avant
DOUCHE_MAX_H = 4.0            # au-delà, la mesure est reprise quoi qu'il arrive
DOUCHE_HISTORIQUE_MIN = 60.0

# Changement de piles : à l'appui sur le bouton « piles » d'un thermomètre de
# pièce ou d'une tête, les températures de la pièce sont mises de côté de T - PILES_AVANT_MIN à T + PILES_APRES_MIN.
# Pendant ce temps la régulation garde la dernière mesure fiable antérieure à T - PILES_AVANT_MIN (source
# « derniere_mesure_avant_piles »), la détection de fenêtre, la sécurité « chauffe sans effet » et l'apprentissage ne
# voient pas ces mesures (les relevés de T - 10 min à T, déjà utilisés, sont retirés de la mémoire du régulateur).
# La sonde extérieure est mise de côté aussi (repli sur Météo-France). Le bouton « annuler » (piles.py) annule la mise
# de côté si le changement visé est le dernier appui.
PILES_AVANT_MIN = 10
PILES_APRES_MIN = 30
PILES_BOUTON_ANNULER = "input_button.piles_annuler"
PILES_BOUTON_EXTERIEUR = "input_button.piles_" + PILES_SONDE_EXTERIEURE
PILES_BOUTONS_THERMOMETRES = chauffage_fiche.boutons_thermometres(FICHE)
# Variations brusques : les thermomètres Zigbee à pile publient tous les 15 à 70 min, à chaque
# variation de 0,2 °C ; le plancher monte de 0,3 à 0,5 °C/h : 0,5 °C en moins de 30 min n'est pas une montée de chauffe.
# Une mesure qui s'écarte d'au moins SAUT_BRUSQUE_C de la dernière valeur validée, moins de SAUT_DELAI_MAX_MIN après le
# relevé précédent, est « en attente » : validée si elle se maintient SAUT_CONFIRMATION_MIN, ignorée si elle revient
# avant. Pendant l'attente la régulation garde la valeur validée ; la détection de fenêtre voit toujours la mesure
# brute (la fenêtre coupe la chauffe, sans que la mesure compte pour la régulation).
SAUT_BRUSQUE_C = CONST["SAUT_BRUSQUE_C"]
SAUT_CONFIRMATION_MIN = 30
SAUT_DELAI_MAX_MIN = 30
FIABLES_MEMOIRE_MIN = 180            # mesures fiables gardées pour retrouver « la dernière avant T - 10 min »
FILTRE_MESURES_VERSION = 1           # publié : prouve que cette version tourne

# Chevauchement d'événements (même règle que calendrier.py) : Confort l'emporte sur Éco au quotidien ; un Absent ou un Hors
# gel l'emporte sur Confort et Éco ; s'ils sont actifs ensemble, la plus basse gagne.
PRIORITE = {"CONFORT": 3, "ECO": 2}
MODES_BAS = ["ABSENT", "HORS_GEL"]

# Essais de chauffe programmés pendant l'absence : un essai
# n'agit que si le calendrier de l'utilisateur laisse la zone en Absent, Hors-gel ou sans
# événement, et seulement si l'interrupteur est sur ON et le calendrier lisible.
ESSAIS = "pyscript.chauffage_essais"
ESSAIS_INTERRUPTEUR = "input_boolean.chauffage_essais"

PLANCHER_ABSOLU = 10.0
TOLERANCE = 0.3
DEMARRAGE_SOUS_CIBLE = 0.2
ARRET_SOUS_CIBLE = 0.1
# Après un arrêt anticipé, la dalle restitue encore sa chaleur : pas de relance au-dessus du point
# d'arrêt. Fenêtre alignée sur la mesure de la dérive d'apprentissage.py, suivie jusqu'au pic réel
# : au moins 90 min, tant que la mesure est publiée en cours, et
# jamais plus de 6 h (publication figée, apprentissage arrêté).
DERIVE_FENETRE_MIN = CONST["DERIVE_FENETRE_MIN"]
DERIVE_FENETRE_MAX_MIN = CONST["DERIVE_FENETRE_MAX_MIN"]
DERIVE_HYSTERESIS = 0.1
# Tolérance d'arrivée (confort « large » : le gaz d'abord).
# La préchauffe vise la consigne de la période moins cette tolérance (20,5 - 0,8 = 19,7 : 0,2 °C de marge pour tenir
# 19,5 au début ; valeur par défaut et bornes : chauffage_fiche.py, réglable). La consigne entière n'est poursuivie qu'une fois la période commencée. 0 : ancien calcul, conservé pour les tests.
TOLERANCE_ARRIVEE = CONST["TOLERANCE_ARRIVEE"]
# Pas de démarrage tardif : une chauffe qui commencerait à moins de « retard du plancher + cette marge » de la fin de
# la période n'est pas lancée (sa chaleur arriverait après). Une chauffe en cours continue jusqu'à fin - retard.
# 0 : ancien calcul, conservé pour les tests.
DEMARRAGE_TARDIF_MARGE_H = 0.5
# Préchauffe stable. Une préchauffe commencée pour une période reste engagée jusqu'au début de
# cette période, même si l'heure de démarrage recalculée repasse dans le futur (sinon une tête s'ouvrirait et se
# fermerait à répétition). False : décision à chaque passage, ancien calcul conservé pour les tests.
PRECHAUFFE_MAINTENUE = True
# Pas de préchauffe pour un écart inférieur au seuil de demande (le retard du plancher s'ajouterait en entier à une
# durée presque nulle). 0 : ancien calcul, conservé pour les tests.
PRECHAUFFE_ECART_MIN = 0.2
# La consigne d'attente de la préchauffe est lue au plus tard 5 min avant l'événement.
PRECHAUFFE_LECTURE_AVANT_MIN = 5.0
# L'écart à rattraper tient compte de la baisse qui continue pendant le retard du plancher.
# False : ancien calcul, conservé pour les tests.
PRECHAUFFE_BAISSE_RETARD = True
# En préchauffe, la vanne s'ouvre sous (visée - PRECHAUFFE_SOUS_VISEE) au lieu de
# (visée - arrêt anticipé - 0,1) : le calcul a déjà décidé qu'il fallait chauffer, la vanne ne doit pas rester fermée.
# Une chauffe démarrée en préchauffe n'est pas coupée avant
# la durée du retard du plancher (sinon une pièce partie à 19,4 s'arrêtait au passage suivant, 19,4 >= 19,31, avant que
# la dalle ait reçu de la chaleur), sauf si la visée est atteinte. False : ancien calcul, conservé pour les tests.
PRECHAUFFE_SOUS_VISEE = 0.1
PRECHAUFFE_TENUE_RETARD = True
# Ponctualité par le modèle air + dalle. Dans une pièce où il est jugé plus précis (critère de
# modele_dalle.py), l'heure de démarrage de la préchauffe est la sienne, bornée à ± DALLE_BORNE_H de celle du modèle
# actuel. Recommandation de plus de DALLE_AGE_MAX_MIN, ou pour une autre période : ignorée. L'arrêt, la fin anticipée
# et les sécurités ne changent pas. False = modèle actuel partout.
MODELE_DALLE = "pyscript.chauffage_modele_dalle"
PILOTAGE_DALLE = True
DALLE_AGE_MAX_MIN = 10.0
DALLE_BORNE_H = CONST["DALLE_BORNE_H"]

# Petites pièces :
# Une chaudière lancée pour une seule petite pièce (option `chaudiere_seule_limitee`) chauffe presque toujours sans effet : ces pièces
# ne pilotent jamais la chauffe plus d'1 h seules, et seulement dans l'heure qui précède le démarrage calculé d'une
# autre pièce (à h+1 une zone va demander une chauffe ; à h, elles peuvent lancer, pas avant).
# Quand seules des petites pièces demandent de la chaleur, la chaudière ne tourne que si une autre pièce
# doit démarrer (démarrage de préchauffe calculé par le modèle) avant la fin de leur heure : lancement au plus tôt
# 60 - 10 = 50 min avant (marge si l'heure calculée glisse), 60 min de marche seules au plus, et pas de
# prolongation seules après l'arrêt des autres pièces. Sinon leurs têtes restent ouvertes et elles chauffent dès
# qu'une autre pièce demande la chaudière. Compteur remis à zéro quand une autre pièce demande, ou après 2 h sans
# demande des petites pièces. Ne s'applique pas près du plancher absolu (hors-gel).
PETITES_PIECES = chauffage_fiche.petites_pieces(FICHE)
PETITES_PIECES_MARCHE_MAX_MIN = 60.0
PETITES_PIECES_MARGE_RENDEZ_VOUS_MIN = 10.0
PETITES_PIECES_MARGE_RENDEZ_VOUS_C = 0.2   # l'autre pièce doit être prévue à son démarrage 0,2 °C sous son seuil
PETITES_PIECES_OUBLI_MIN = 120.0
PETITES_PIECES_MARGE_HORS_GEL = 1.0
PETITES_PIECES_ECART_PASSAGE_MAX_MIN = 30.0
# Tolérance « pièces ouvertes » :
# tant que la pièce de référence (celle sur laquelle une pièce est ouverte, option `ouverte_sur` de la fiche) n'a pas
# besoin de chauffer, la pièce ouverte ne demande la chaudière qu'à `tolerance_ouverte` (1,5 °C par défaut) sous son
# seuil habituel (pas de surconsommation pour cette pièce). Quand la pièce de référence chauffe, l'autre chauffe
# normalement avec elle. {pièce: [référence, tolérance °C]}
PIECES_OUVERTES = chauffage_fiche.pieces_ouvertes(FICHE)
# Ordre de décision des pièces : une pièce de référence est décidée avant les pièces ouvertes sur elle (sa décision
# sert à la tolérance de l'autre). Hors cela, ordre de la fiche.
ORDRE_DECISION = []
for _nom in ZONES:
    if _nom not in PIECES_OUVERTES:
        ORDRE_DECISION.append(_nom)
for _nom in ZONES:
    if _nom in PIECES_OUVERTES:
        ORDRE_DECISION.append(_nom)
# Arrêt avant la fin d'une période (valeur calculée par le modèle pour chaque chauffe, pas une valeur fixe) : la
# chaleur d'une chauffe lancée maintenant n'arrive dans la pièce qu'après le retard du plancher calculé pour cette
# chauffe (appris pièce par pièce, dalle froide ou tiède), comme pour la préchauffe. Si la consigne poursuivie baisse
# avant (fin du Confort), cette chaleur arriverait trop tard : la pièce poursuit déjà la consigne suivante et la chaleur
# déjà stockée dans la dalle finit la période. Arrêt calculé = fin de la période - retard. Pas d'arrêt avant une baisse
# courte : si, à l'arrivée de cette chaleur, la pièce serait déjà en préchauffe pour la période suivante.
ECART_CONSIGNE_BAISSE = 0.05

# Coefficient de pertes k (1/h) : dT/dt = -k (T_int - T_ext).
# Mesuré par apprentissage.py ; valeur par défaut prudente (constante de temps d'environ 40 h).
K_DEFAUT = 0.025
K_MIN = 0.005
K_MAX = 0.25

# Vitesse de montée du plancher : remplacée dès que la chauffe réelle
# a fourni assez d'observations.
VITESSE_MONTEE_DEFAUT = CONST["VITESSE_MONTEE_DEFAUT"]
VITESSE_MONTEE_MIN = 0.1
# Anticipation solaire (3e priorité du cahier des charges, après l'énergie
# et le confort) : on ne chauffe pas ce que le soleil va apporter.
PAS_SIMULATION_MIN = 15.0
ATTENTE_SOLAIRE_MIN = 30.0
# Réglable dans HA (30 min par défaut). Une fois le retard
# du plancher MESURÉ, l'attente porte sur ce délai au-delà du retard : une chauffe lancée
# maintenant n'agit qu'après ce retard, donc attendre le soleil pendant ce temps ne coûte
# aucun confort. Tant que le retard n'est pas mesuré, seule l'attente réglée compte.
ATTENTE_SOLAIRE = "input_number.chauffage_attente_solaire"
# Garde-fou de confort si la prévision solaire se trompe (nuages imprévus) :
# en dessous de cible - cet écart, on chauffe quoi qu'annonce la prévision.
ATTENTE_SOLAIRE_ECART_MAX = 0.5
# Le soleil doit faire réellement monter la pièce : sans chauffe,
# la pièce prévue au bout de l'horizon d'attente doit avoir gagné au moins ce nombre de degrés, et le
# soleil doit en apporter au moins autant : un apport plus faible que les pertes (soleil bas au coucher) ne chauffe pas
# réellement la pièce, qui doit seulement « tenir » 30 min dans la tolérance.
ATTENTE_SOLAIRE_MONTEE_MIN = 0.1
# Les grandeurs d'inertie de chauffe sont utilisées DÈS la première mesure,
# mélangées à la valeur par défaut au prorata du nombre d'observations :
# valeur = (n x appris + POIDS_DEFAUT_INERTIE x défaut) / (n + POIDS_DEFAUT_INERTIE).
POIDS_DEFAUT_INERTIE = 10.0
# Le retard et la dérive ne se mesurent qu'une fois par cycle de chauffe :
# leur poids par défaut est plus faible pour converger en quelques cycles.
POIDS_DEFAUT_CYCLES = 3.0
# Nombre minimal d'observations des nouvelles grandeurs apprises (retard jusqu'à la remontée,
# vitesse du cycle) avant qu'elles remplacent les anciennes dans le calcul de la préchauffe.
APPRENTISSAGE_CYCLES_MIN = 3
# Au-delà de ce temps sans chauffe, la dalle est considérée froide :
# son retard de réaction est plus long, et appris à part.
DALLE_FROIDE_MIN = CONST["DALLE_FROIDE_MIN"]
RETARD_REPONSE_DEFAUT_H = CONST["RETARD_REPONSE_DEFAUT_H"]
# 30 h : au retour d'une absence, la maison part de 13 °C et il faut environ 20 h. Le calendrier, lu sur 48 h,
# voit le retour assez tôt.
PRECHAUFFE_MAX_H = CONST["PRECHAUFFE_MAX_H"]
# Calcul de la durée de préchauffe : au-delà de 3 min d'écart entre les deux dernières passes,
# l'itération n'a pas convergé et la solution est cherchée par dichotomie (précision ≈ 36 s).
PRECHAUFFE_CONVERGENCE_H = 0.05
PRECHAUFFE_DICHOTOMIE_ETAPES = 14

DELAI_VANNE_MIN = 3
# Arrêt : le relais s'ouvre d'abord, la
# dernière vanne ne se ferme que 2 min plus tard. Le circulateur ne pousse jamais
# contre des vannes fermées, même s'il tourne encore un instant après l'arrêt.
VANNE_APRES_RELAIS_MIN = 2
# Risque connu : têtes montées sur la nourrice, elles peuvent se refermer seules
# quand l'eau chaude arrive. Relais en marche sans aucune tête qui confirme son
# ouverture : circulateur contre vannes fermées. On coupe au bout de ce délai.
TETES_FERMEES_MAX_MIN = 5
# Relais qui ne prend pas l'état commandé (indisponible, hors portée Zigbee).
RELAIS_SANS_REPONSE_MIN = 10
# Relais fermé sans commande du régulateur :
# essai manuel, entrée filaire du module, reprise après coupure. Les têtes de la pièce
# de vie sont ouvertes aussitôt (le circulateur ne pousse pas contre des vannes
# fermées), le relais est laissé à la main RELAIS_MANUEL_MIN, puis le régulateur le
# reprend : en pilotage réel, il le garde fermé s'il y a une demande de chauffe, sinon
# il l'ouvre ; hors pilotage réel, il l'ouvre toujours. Les têtes ouvertes pour
# l'occasion se referment VANNE_APRES_RELAIS_MIN après l'ouverture du relais.
# Remplace la tolérance de 60 min sans ouverture des têtes.
RELAIS_MANUEL_MIN = 5
# Sortie du pilotage réel : durée maximale de renvoi de l'arrêt du relais, s'il n'est pas constaté.
RELAIS_SORTIE_MAX_MIN = 15
# Pièce dont les têtes s'ouvrent pour la sécurité du relais (fiche : chaudiere.piece_securite, défaut 1re pièce).
ZONE_SECURITE_RELAIS = FICHE["chaudiere"]["piece_securite"]
# Texte des notifications et du journal pour cette pièce (nom d'usage tiré de la fiche).
TEXTE_SECURITE = "la pièce de sécurité"
if ZONE_SECURITE_RELAIS in ZONES:
    TEXTE_SECURITE = "la pièce de sécurité (" + ZONES[ZONE_SECURITE_RELAIS]["libelle"] + ")"
# Une commande du régulateur est suivie d'un changement d'état quelques secondes plus
# tard : pendant ce délai, l'état du relais n'est pas une manœuvre manuelle.
COMMANDE_RECENTE_S = 120
DERNIERE_COMMANDE_RELAIS = {"etat": None, "moment": None}

RELAIS = FICHE["chaudiere"]["relais"]
# Déclencheurs d'état : jamais vides, même avec une fiche invalide (la fonction s'arrête alors aussitôt).
RELAIS_DECLENCHEUR = RELAIS if RELAIS else "input_boolean.chauffage_general"
CONSIGNE_OUVERTURE = float(FICHE["tetes"]["consigne_ouverture"])
CONSIGNE_FERMETURE = float(FICHE["tetes"]["consigne_fermeture"])
# Confirmation de l'ouverture des têtes (fiche : tetes.confirmation).
# « hvac_action » (défaut) : la tête rapporte « heating » quand sa vanne est ouverte ; c'est la seule preuve acceptée.
# « aucune » : tête qui ne rapporte pas (ou mal) hvac_action. Elle est réputée ouverte TETE_CONFIRMATION_MIN après une
# commande acceptée (consigne relue par HA = consigne envoyée). La sécurité est réduite : le régulateur ne peut plus
# constater qu'une tête reste fermée, ni qu'elle s'est refermée d'elle-même (alerte unique, voir
# `signaler_confirmation_aucune`).
CONFIRMATION_TETES = FICHE["tetes"]["confirmation"]
# Suivi des têtes (mémoire du régulateur) et heure du passage en cours, posés au début de chaque passage : les fonctions
# qui jugent une tête ouverte sans confirmation n'ont pas la mémoire en paramètre.
CONTEXTE_TETES = {"suivi": {}, "now": None}
# Minuterie interne du relais (fiche : chaudiere.minuterie_interne ; ZHA et relais compatible seulement ; désactivée
# par défaut ; jamais essayée en service). Le régulateur renvoie la commande « On With Timed Off » (cluster 6, commande
# 66) à chaque passage où il veut le relais fermé : si Home Assistant ou pyscript s'arrête, le relais s'ouvre seul au
# bout de `minutes`. Faits mesurés sur un relais à jour : il s'ouvre seul à l'échéance ; un renvoi relance le compte à
# rebours ; un simple « on » ne l'annule pas ; avec on_off_control = 1 la commande est refusée relais ouvert (sans
# danger). Durée de la commande : dixièmes de seconde (minutes x 600), 65535 au plus (la fiche limite à 109 min).
MINUTERIE_INTERNE = FICHE["chaudiere"]["minuterie_interne"]
MINUTERIE_ACTIVE = bool(MINUTERIE_INTERNE["actif"]) and MINUTERIE_INTERNE["ieee"] is not None and not ERREURS_FICHE
MINUTERIE_MINUTES = MINUTERIE_INTERNE["minutes"]
MINUTERIE_DIXIEMES_S = int(round(float(MINUTERIE_MINUTES) * 600))
# Tolérance sur l'heure d'échéance (latence du déclencheur d'état) avant de conclure « minuterie échue » ; arbitraire.
MINUTERIE_TOLERANCE_S = 30
# Décalage local des têtes (fiche : tetes.decalage). Utile quand elles sont montées sur la nourrice, où il fait
# chaud : un décalage négatif évite qu'elles se referment d'elles-mêmes. None : aucune commande de décalage.
DECALAGE_TETE = float(FICHE["tetes"]["decalage"]) if FICHE["tetes"]["decalage"] is not None else None
DECALAGES = chauffage_fiche.decalages(FICHE)
# Contrôle du pilotage des têtes. ZHA affiche la consigne envoyée dès
# l'envoi, sans attendre la tête : une tête commandée à 30 °C peut rester fermée avec « 30 °C » affiché, et un
# régulateur qui ne renvoie une commande que si HA affiche une autre valeur ne la renverrait jamais. Après un
# changement de pile, des têtes peuvent aussi revenir avec leurs réglages d'usine sans que HA le montre. Seul l'état rapporté par la tête
# (hvac_action) fait foi : une tête qui ne suit pas sa commande reçoit la commande complète (décalage, mode,
# consigne), même si HA affiche déjà les bonnes valeurs ; de même à son retour (indisponible → disponible) et
# après l'appui sur son bouton de changement de pile. Les têtes confirment en 5 à 10 s.
TETE_CONFIRMATION_MIN = 3
TETE_RENVOI_MIN = 5                   # un renvoi par passage pour les premiers…
TETE_RENVOIS_RAPPROCHES = 3
TETE_RENVOI_ESPACE_MIN = 30           # … puis un toutes les 30 min tant que la tête ne suit pas (piles)
TETE_RENVOIS_AVANT_ALERTE = 2         # notification si la tête ne suit toujours pas après 2 renvois
TETE_RENVOI_PILE_MAX_MIN = 60         # renvoi demandé par le bouton de pile : attendu au plus 1 h (tête qui revient)
TETES = chauffage_fiche.tetes_regulateur(FICHE)

# Modes de chauffe : rôle des têtes (fiche : tetes.role, surcharge pieces.<p>.role_tetes) et commande de la chaudière
# (fiche : chaudiere.commande). Valeurs par défaut (« vanne », « relais ») : comportement historique, inchangé.
# Rôle « consigne » : la tête règle elle-même ; le projet lui envoie la consigne calculée par `decider_zone`
# (`consigne_tete`) et garde la main sur l'arrêt par la « retenue » (consigne abaissée sous la température de la pièce).
ROLES_ZONES = chauffage_fiche.roles_zones(FICHE)
SONDES_DEPORTEES = chauffage_fiche.sondes_deportees(FICHE)
COMMANDE_CHAUDIERE = chauffage_fiche.commande_chaudiere(FICHE)
# Commande « aucune » : chaudière autonome, aucun appel sur un relais ; « relais_souhaite » devient la demande de chaleur.
AUCUNE = COMMANDE_CHAUDIERE == "aucune"
# Capteur « chaudière en marche » (binary_sensor, on = marche), facultatif, commande « aucune » seulement.
MARCHE = FICHE["chaudiere"].get("marche")
# Retenue (choix de conception) : à la cible atteinte, la tête reçoit une consigne sous la
# température de la pièce pour se fermer. Marge d'entrée, marge sous laquelle la tête risque de rouvrir, espace minimal
# entre deux modifications. Valeurs de départ de la spécification (non mesurées) : à confirmer à l'essai.
RETENUE_MARGE_C = 0.5
RETENUE_MARGE_MIN_C = 0.2
RETENUE_ESPACE_MIN = 15
# Pas de consigne par défaut d'une tête qui ne publie pas `target_temp_step` (têtes courantes : 0,5 °C).
PAS_CONSIGNE_DEFAUT = 0.5
# Compensation de l'écart tête/pièce apprise (apprentissage.py, `ecart_tetes.<tête>.applique`) : plafond de sécurité
# à l'application, égal à celui de l'apprentissage (ECART_MAX_C = 3,0).
COMPENSATION_MAX_C = 3.0
# Sonde déportée (envoyer_sonde_deportee) : écart minimal d'un envoi, renouvellement, délai avant le secours « interne ».
SONDE_DEPORTEE_ECART_C = 0.1
SONDE_DEPORTEE_RENOUVELLEMENT_MIN = 15
SONDE_DEPORTEE_SECOURS_MIN = 30
# États où la compensation est ajoutée à la consigne envoyée (jamais à la retenue).
ETATS_COMPENSES = ["CHAUFFE", "PRECHAUFFE", "SONDE_INDISPONIBLE"]
# États où le projet ne veut pas chauffer et retient la tête (décision 1).
ETATS_RETENUE = ["CIBLE_ATTEINTE", "ATTENTE_SOLAIRE", "FIN_ANTICIPEE", "TOLERANCE_PIECE_OUVERTE", "PRECHAUFFE_ATTEINTE"]
FENETRE_ECART_EXT_MIN = 3.0
# Les thermomètres à pile transmettent environ toutes les 15 min (jusqu'à 70 min) : une fenêtre
# d'observation plus courte que 30 min ne verrait jamais deux relevés.
FENETRE_OBSERVATION_MIN_REELLE = 30.0
FENETRE_MAINTIEN_MIN = 30
FENETRE_CONFIRMATION_MIN = 4
FENETRE_STABLE_DELTA = 0.1
MEMOIRE_TEMPERATURES_MIN = 45
JOURNAL_TAILLE = 40
JOURS_COMPTEUR = 14
# Une panne de calendrier ne doit jamais couper le chauffage : on continue
# sur le dernier planning connu (il porte jusqu'à 48 h d'événements).
PLANNING_SECOURS_MAX_H = 24
ECART_MAX_EXECUTION_MIN = 10.0

state.persist(REGULATEUR, default_value="simulation", default_attributes={})
state.persist(MEMOIRE, default_value="ok", default_attributes={})

# Alertes aussi envoyées sur les téléphones de la fiche (notifications.services, peut être vide), une
# seule fois par contenu : la notification « aucun événement », recréée à chaque cycle,
# ne part qu'une fois ; elle repart si son texte change ou si l'alerte revient après
# avoir été effacée. Mémoire persistante : un rechargement ne renvoie rien.
SERVICES_NOTIFICATION = chauffage_fiche.services_notification(FICHE)
ALERTES_ENVOYEES = "pyscript.chauffage_alertes_envoyees"
state.persist(ALERTES_ENVOYEES, default_value="ok", default_attributes={})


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


def helper_float(entity_id, default):
    value = safe_float(safe_state(entity_id))
    if value is None:
        return default
    return value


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


def minutes_depuis(value, now):
    moment = parse_time(value)
    if moment is None:
        return None
    return (now - moment).total_seconds() / 60.0


# ============================================================
# CONSIGNES
# ============================================================

def temperature_mode(mode):
    entity = None
    if mode == "CONFORT":
        entity = "input_number.chauffage_confort"
    elif mode == "ECO":
        entity = "input_number.chauffage_eco"
    elif mode == "ABSENT":
        entity = "input_number.chauffage_absent"
    elif mode == "HORS_GEL":
        entity = HORS_GEL
    if entity is None:
        return None
    return safe_float(safe_state(entity))


def cible_pour_mode(mode):
    valeur = None
    if mode is not None:
        valeur = temperature_mode(mode)
    if valeur is None:
        valeur = helper_float(HORS_GEL, PLANCHER_ABSOLU)
    return max(PLANCHER_ABSOLU, valeur)


def mode_retenu(modes):
    """Mode retenu parmi ceux actifs en même temps (voir PRIORITE et MODES_BAS)."""
    bas = None
    for mode in modes:
        if mode in MODES_BAS:
            if bas is None or cible_pour_mode(mode) < cible_pour_mode(bas):
                bas = mode
            elif cible_pour_mode(mode) == cible_pour_mode(bas) and mode == "HORS_GEL":
                bas = mode
    if bas is not None:
        return bas
    meilleur = None
    for mode in modes:
        if meilleur is None or PRIORITE.get(mode, 0) > PRIORITE.get(meilleur, 0):
            meilleur = mode
    return meilleur


def mode_et_essai(events, instant):
    """(mode retenu, True si ce mode vient d'un essai). Un essai ne remplace qu'un Absent,
    un Hors-gel ou une absence d'événement : un Confort ou un Éco de l'utilisateur prime."""
    actifs = []
    essai = None
    for event in events:
        if not isinstance(event, dict):
            continue
        debut = parse_time(event.get("start"))
        fin = parse_time(event.get("end"))
        if debut is None or fin is None:
            continue
        if debut <= instant and instant < fin:
            if event.get("essai"):
                essai = event.get("mode")
            else:
                actifs.append(event.get("mode"))
    mode = mode_retenu(actifs)
    if essai is not None and (mode is None or mode in MODES_BAS):
        return essai, True
    return mode, False


def mode_a(events, instant):
    return mode_et_essai(events, instant)[0]


ZONES_CALENDRIER = chauffage_fiche.zones_calendrier(FICHE)


def essais_actifs(now):
    """Événements d'essai par zone du calendrier ({"<zone>": [...]}), vide si l'interrupteur est OFF."""
    resultat = {}
    if safe_state(ESSAIS_INTERRUPTEUR) != "on":
        return resultat
    for essai in safe_attr(ESSAIS).get("essais") or []:
        if not isinstance(essai, dict):
            continue
        debut = parse_time(essai.get("debut"))
        fin = parse_time(essai.get("fin"))
        mode = essai.get("mode")
        zone = essai.get("zone")
        if debut is None or fin is None or fin <= now or mode not in ["CONFORT", "ECO"] or zone not in ZONES_CALENDRIER:
            continue
        if zone not in resultat:
            resultat[zone] = []
        resultat[zone].append({"mode": mode, "start": iso(debut), "end": iso(fin), "essai": True,
                               "summary": "ESSAI " + str(essai.get("id"))})
    return resultat


# ============================================================
# MODELE THERMIQUE
# ============================================================

def coefficient_pertes(modele, nom):
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    k = safe_float(zone.get("k"))
    if k is not None and K_MIN <= k <= K_MAX:
        return k, "mesure"
    return K_DEFAUT, "defaut"


def melange(appris, observations, defaut, poids_defaut=POIDS_DEFAUT_INERTIE):
    """Mélange progressif appris/défaut : exploitable dès la première mesure."""
    if appris is None or observations is None or observations <= 0:
        return defaut, "defaut"
    poids = min(observations, 500.0)
    valeur = (poids * appris + poids_defaut * defaut) / (poids + poids_defaut)
    part = poids / (poids + poids_defaut)
    return valeur, "mesure" if part >= 0.8 else "mixte"


def vitesse_montee(modele, nom, ecart):
    """Vitesse de montée attendue (°C/h) pour l'écart intérieur/extérieur donné."""
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    # Vitesse mesurée par cycle, du creux à l'arrêt (apprentissage.py), dès qu'elle a au moins
    # APPRENTISSAGE_CYCLES_MIN observations ; sinon l'ancien calcul (vitesse de la chauffe, régression sur l'écart).
    cycles = safe_float(zone.get("vitesse_cycle_n"))
    mesuree = safe_float(zone.get("vitesse_cycle"))
    if cycles is not None and cycles >= APPRENTISSAGE_CYCLES_MIN and mesuree is not None and mesuree >= VITESSE_MONTEE_MIN:
        valeur, source = melange(mesuree, cycles, VITESSE_MONTEE_DEFAUT)
        return max(VITESSE_MONTEE_MIN, valeur), source
    observations = safe_float(zone.get("chauffe_n"))
    moyenne = safe_float(zone.get("chauffe_vitesse_moyenne"))
    base = safe_float(zone.get("chauffe_vitesse_a_ecart_nul"))
    pente = safe_float(zone.get("chauffe_pente_ecart"))
    appris = None
    if base is not None and pente is not None:
        # Dépendance à l'écart intérieur/extérieur connue : on l'utilise.
        appris = base + pente * ecart
    elif moyenne is not None:
        appris = moyenne
    if appris is not None and appris < VITESSE_MONTEE_MIN:
        appris = None
    valeur, source = melange(appris, observations, VITESSE_MONTEE_DEFAUT)
    return max(VITESSE_MONTEE_MIN, valeur), source


def retard_reponse(modele, nom, dalle_froide):
    """Retard du plancher, en heures, selon que la dalle part froide ou tiède.

    Mesuré entre l'enclenchement du relais et la montée réelle de la pièce :
    c'est cette donnée qui permet d'être à la consigne à l'heure demandée.
    """
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    # Retard jusqu'à la remontée de la pièce (délai jusqu'au creux), froide/tiède puis global,
    # dès APPRENTISSAGE_CYCLES_MIN observations ; sinon l'ancien retard (première hausse à plus de 0,05 °C/h).
    cles_remontee = [("retard_remontee_froide_min" if dalle_froide else "retard_remontee_tiede_min",
                      "départ à froid, jusqu'à la remontée" if dalle_froide else "départ à chaud, jusqu'à la remontée"),
                     ("retard_remontee_min", "tous départs confondus, jusqu'à la remontée")]
    for cle_remontee, libelle in cles_remontee:
        appris_remontee = safe_float(zone.get(cle_remontee))
        observations_remontee = safe_float(zone.get(cle_remontee + "_n"))
        if appris_remontee is not None and observations_remontee is not None and observations_remontee >= APPRENTISSAGE_CYCLES_MIN:
            valeur, source = melange(appris_remontee / 60.0, observations_remontee, RETARD_REPONSE_DEFAUT_H,
                                     POIDS_DEFAUT_CYCLES)
            return max(0.25, valeur), source, libelle
    cle = "retard_dalle_froide_min" if dalle_froide else "retard_dalle_tiede_min"
    appris = safe_float(zone.get(cle))
    observations = safe_float(zone.get(cle + "_n"))
    detail = "départ à froid" if dalle_froide else "départ à chaud"
    if appris is None:
        # Pas encore d'observation dans cet état : on prend le retard global.
        appris = safe_float(zone.get("retard_reponse_min"))
        observations = safe_float(zone.get("retard_reponse_min_n"))
        detail = "tous départs confondus"
    valeur, source = melange(appris / 60.0 if appris is not None else None,
                             observations, RETARD_REPONSE_DEFAUT_H, POIDS_DEFAUT_CYCLES)
    return max(0.25, valeur), source, detail


def seuil_relance_zone(cible, arret):
    """Seuil sous lequel une zone qui ne chauffe pas demande de la chaleur : min(cible - 0,2, cible - arrêt anticipé - 0,1).

    Le même dans et hors de la fenêtre de dérive. Avant : cible - 0,2 hors fenêtre.
    Comme la mémoire « chauffe » est effacée à chaque passage ), le passage qui suit un
    démarrage est toujours dans la fenêtre de dérive : une pièce entre cible - arrêt - 0,1 et cible - 0,2 démarrait,
    puis s'arrêtait au passage suivant, le relais tenu 15-20 min par le cycle minimal pour rien. Le niveau réellement tenu ne change pas : la vraie relance se faisait déjà
    sous cible - arrêt - 0,1."""
    return min(cible - DEMARRAGE_SOUS_CIBLE, cible - arret - DERIVE_HYSTERESIS)


def derive_mesure_en_cours(modele, nom, now):
    """Mesure de la dérive après arrêt en cours dans apprentissage.py (pic pas encore atteint)."""
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    depuis = minutes_depuis(zone.get("derive_en_cours_depuis"), now)
    return depuis is not None and 0 <= depuis < DERIVE_FENETRE_MAX_MIN


def arret_anticipe(modele, nom):
    """Degrés avant la cible où il faut couper, d'après la dérive de la dalle."""
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    appris = safe_float(zone.get("derive_apres_arret"))
    observations = safe_float(zone.get("derive_apres_arret_n"))
    valeur, source = melange(appris, observations, ARRET_SOUS_CIBLE, POIDS_DEFAUT_CYCLES)
    return max(ARRET_SOUS_CIBLE, min(1.5, valeur)), source


def apport_solaire(modele, nom, heures):
    """Apport solaire attendu dans la zone, en °C/h, à l'échéance donnée."""
    zone = as_dict(as_dict(modele.get("zones")).get(nom))
    g = safe_float(zone.get("g_solaire"))
    if g is None:
        return 0.0
    prevision = safe_attr(SOLAIRE)
    serie = as_dict(prevision.get("zones")).get(nom)
    if not isinstance(serie, list) or not serie:
        return 0.0
    pas = safe_float(prevision.get("pas_minutes"))
    if pas is None or pas <= 0:
        return 0.0
    index = int(round(heures * 60.0 / pas))
    if index < 0 or index >= len(serie):
        return 0.0
    recu = safe_float(serie[index])
    if recu is None:
        return 0.0
    return g * recu


def soleil_sur_horizon(modele, nom, heures):
    """Apport solaire maximal attendu (°C/h) d'ici l'échéance donnée."""
    maximum = 0.0
    etapes = int(heures / 0.5) + 1
    for etape in range(etapes):
        valeur = apport_solaire(modele, nom, min(heures, 0.5 * etape))
        if valeur > maximum:
            maximum = valeur
    return maximum


def simuler_zone(temperature, exterieur, k, heures, modele=None, nom=None, apports=0.0, chauffe=0.0):
    """Température prévue, pas à pas, pertes + apports internes + soleil (+ chauffe)."""
    if heures <= 0:
        return temperature
    pas = PAS_SIMULATION_MIN / 60.0
    etapes = max(1, int(round(heures / pas)))
    pas = heures / etapes
    valeur = temperature
    for etape in range(etapes):
        milieu = pas * (etape + 0.5)
        soleil = apport_solaire(modele, nom, milieu) if modele is not None and nom is not None else 0.0
        dehors = exterieur if exterieur is not None else valeur
        valeur += pas * (-k * (valeur - dehors) + apports + soleil + chauffe)
    return valeur


def temperature_libre(temperature, exterieur, k, heures):
    if exterieur is None or heures <= 0:
        return temperature
    return exterieur + (temperature - exterieur) * math.exp(-k * heures)


def besoin_prechauffe(temperature, exterieur, k, cible, heures_avant, events, now, vitesse,
                      modele, nom, apports, retard, duree):
    """Durée de chauffe nécessaire si l'on démarre `duree` heures avant l'événement, et température prévue
    au démarrage. Besoin 0 si la zone est déjà à la cible à ce moment-là."""
    debut = max(0.0, heures_avant - duree)
    # Évolution libre jusqu'au démarrage : pertes, apports internes et soleil. Pendant l'attente, la zone
    # ne descend pas sous la consigne alors en vigueur (elle y est maintenue).
    temperature_debut = simuler_zone(temperature, exterieur, k, debut, modele, nom, apports)
    # La consigne d'attente est celle en vigueur AVANT l'événement (au plus tard
    # PRECHAUFFE_LECTURE_AVANT_MIN min avant). Lue à l'instant même de l'événement quand duree = 0, c'était la
    # consigne Confort : le plancher min(T, 20,5 - 0,2) valait T et masquait le refroidissement de la nuit.
    lecture = max(0.0, min(debut, heures_avant - PRECHAUFFE_LECTURE_AVANT_MIN / 60.0))
    consigne_debut = cible_pour_mode(mode_a(events, now + timedelta(hours=lecture)))
    temperature_debut = max(temperature_debut, min(temperature, consigne_debut - DEMARRAGE_SOUS_CIBLE))
    # Pendant le retard du plancher, la pièce continue de perdre (creux mesuré de 0,1 à 0,3 °C) :
    # l'écart à rattraper part du point le plus bas de l'évolution libre pendant le retard, sans plancher de consigne.
    temperature_reaction = simuler_zone(temperature_debut, exterieur, k, retard, modele, nom, apports)
    ecart = cible - (min(temperature_debut, temperature_reaction) if PRECHAUFFE_BAISSE_RETARD else temperature_debut)
    if ecart <= 0 or ecart < PRECHAUFFE_ECART_MIN:
        return 0.0, temperature_debut
    # Pendant la chauffe, le soleil prévu réduit d'autant le travail.
    soleil_moyen = 0.0
    estimation = max(0.25, ecart / max(VITESSE_MONTEE_MIN, vitesse))
    mesures = 0
    for fraction in [0.25, 0.5, 0.75]:
        soleil_moyen += apport_solaire(modele, nom, max(0.0, heures_avant - estimation * fraction))
        mesures += 1
    if mesures:
        soleil_moyen = soleil_moyen / mesures
    return ecart / max(VITESSE_MONTEE_MIN, vitesse + soleil_moyen) + retard, temperature_debut


def duree_prechauffe(temperature, exterieur, k, cible, heures_avant, events, now, vitesse,
                     modele=None, nom=None, apports=0.0, retard=RETARD_REPONSE_DEFAUT_H):
    # La température au démarrage dépend de l'heure de démarrage : quelques itérations suffisent à
    # converger quand la zone perd lentement face à sa vitesse de montée. Sinon (pertes
    # ≈ 0,25 °C/h pour une montée de 0,275 °C/h), l'itération oscille et 4 passes rendraient une durée qui
    # dépendrait de leur parité (démarrage environ 1 h trop tôt) : on cherche alors
    # la solution par dichotomie (même calcul, durée telle que besoin = durée).
    duree = 0.0
    precedente = 0.0
    temperature_debut = temperature
    for iteration in range(4):
        besoin, temperature_debut = besoin_prechauffe(temperature, exterieur, k, cible, heures_avant, events,
                                                      now, vitesse, modele, nom, apports, retard, duree)
        if besoin <= 0:
            if iteration == 0:
                return 0.0, False, temperature_debut
            # À la durée de l'essai précédent, la pièce aurait peu perdu (écart sous le seuil de
            # demande) : zéro n'est pas la solution, il en existe une plus courte, que la dichotomie cherche.
            precedente = duree + 10.0 * PRECHAUFFE_CONVERGENCE_H
            break
        if besoin >= PRECHAUFFE_MAX_H and iteration == 0:
            # Même sans aucune baisse avant le démarrage, la préchauffe dépasse le plafond.
            return PRECHAUFFE_MAX_H, True, temperature_debut
        precedente = duree
        duree = besoin
        if duree >= PRECHAUFFE_MAX_H:
            break
    if duree >= PRECHAUFFE_MAX_H or abs(duree - precedente) > PRECHAUFFE_CONVERGENCE_H:
        bas = 0.0
        haut = max(0.0, heures_avant)
        besoin_haut, temperature_haut = besoin_prechauffe(temperature, exterieur, k, cible, heures_avant, events,
                                                          now, vitesse, modele, nom, apports, retard, haut)
        if besoin_haut >= haut:
            # Même en démarrant tout de suite, on arrive en retard : démarrage immédiat.
            duree, temperature_debut = besoin_haut, temperature_haut
        else:
            for etape in range(PRECHAUFFE_DICHOTOMIE_ETAPES):
                if haut - bas <= PRECHAUFFE_CONVERGENCE_H / 5.0:
                    break
                milieu = (bas + haut) / 2.0
                besoin, temperature_milieu = besoin_prechauffe(temperature, exterieur, k, cible, heures_avant,
                                                               events, now, vitesse, modele, nom, apports, retard,
                                                               milieu)
                if besoin > milieu:
                    bas = milieu
                else:
                    haut, besoin_haut, temperature_haut = milieu, besoin, temperature_milieu
            # Côté « assez tôt » : démarrer `haut` heures avant suffit pour arriver à l'heure.
            duree, temperature_debut = haut, temperature_haut
            if besoin_haut <= 0:
                return 0.0, False, temperature_debut
    if duree >= PRECHAUFFE_MAX_H:
        return PRECHAUFFE_MAX_H, True, temperature_debut
    return duree, False, temperature_debut


def prochaine_relance(events, now, temperature, exterieur, k, cible_actuelle, vitesse,
                      modele=None, nom=None, apports=0.0, retard=RETARD_REPONSE_DEFAUT_H):
    # Instants où la consigne peut changer : débuts ET fins d'événements. La fin d'une
    # absence posée sur la semaine type ne correspond au début d'aucun événement (la
    # série Éco en cours reprend simplement) : sans les fins, le retour n'était pas anticipé.
    debuts = []
    for event in events:
        if not isinstance(event, dict):
            continue
        for cle in ["start", "end"]:
            instant = parse_time(event.get(cle))
            if instant is not None and instant > now and instant not in debuts:
                debuts.append(instant)
    debuts.sort()
    for debut in debuts:
        mode, essai = mode_et_essai(events, debut + timedelta(seconds=1))
        cible = cible_pour_mode(mode)
        if cible <= cible_actuelle + 0.05:
            continue
        heures_avant = (debut - now).total_seconds() / 3600.0
        tolerance = 0.0 if essai else TOLERANCE_ARRIVEE
        cible_prechauffe = max(cible - tolerance, cible_actuelle)
        duree, limite, temperature_debut = duree_prechauffe(temperature, exterieur, k, cible_prechauffe, heures_avant,
                                                            events, now, vitesse, modele, nom, apports, retard)
        return {
            "mode": mode,
            "cible": cible,
            "cible_prechauffe": round(cible_prechauffe, 2),
            "debut_evenement": iso(debut),
            "demarrage_calcule": iso(debut - timedelta(hours=duree)),
            "duree_prechauffe_h": round(duree, 2),
            "duree_plafonnee": limite,
            "temperature_prevue_au_demarrage": round(temperature_debut, 2),
            "essai": essai,
        }
    return None


def fin_de_periode(events, depart, cible):
    """Premier changement de consigne après `depart` qui passe sous `cible` (fin de la période poursuivie) :
    (instant, consigne qui suit), ou (None, None) si le calendrier n'en annonce aucun."""
    instants = []
    for event in events:
        if not isinstance(event, dict):
            continue
        for cle in ["start", "end"]:
            instant = parse_time(event.get(cle))
            if instant is not None and instant > depart and instant not in instants:
                instants.append(instant)
    instants.sort()
    for instant in instants:
        mode = mode_a(events, instant + timedelta(seconds=1))
        if mode is None:
            # Aucun événement connu ensuite (horizon de 48 h du calendrier, planning de secours) : baisse inconnue.
            continue
        suivante = cible_pour_mode(mode)
        if suivante < cible - ECART_CONSIGNE_BAISSE:
            return instant, suivante
    return None, None


def fin_anticipee(events, now, cible, depart, retard, temperature, exterieur, k, vitesse, apports, en_chauffe=True):
    """Arrêt avant la fin de la période poursuivie : la chaleur d'une chauffe lancée maintenant n'arrive
    qu'après `retard` heures (retard du plancher calculé pour cette chauffe). None si aucune baisse n'est annoncée ;
    sinon l'heure d'arrêt calculée et, une fois cette heure passée (« active »), la consigne à poursuivre."""
    fin, suivante = fin_de_periode(events, depart, cible)
    if fin is None:
        return None
    arret = fin - timedelta(hours=retard)
    dernier_demarrage = arret - timedelta(hours=DEMARRAGE_TARDIF_MARGE_H)
    limite = arret if en_chauffe else dernier_demarrage
    resultat = {"fin_periode": iso(fin), "cible_periode": cible, "cible_suivante": suivante,
                "retard_h": round(retard, 2), "arret_calcule": iso(arret), "dernier_demarrage": iso(dernier_demarrage),
                "active": False}
    if now < limite:
        return resultat
    # Chaleur arrivée après la fin : utile seulement pour la consigne qui suit, ou pour la préchauffe de la période
    # d'après si elle aurait déjà commencé à l'arrivée de cette chaleur (baisse courte). Sans soleil (prévision
    # alignée sur l'heure actuelle, pas sur la fin) : préchauffe estimée plus tôt, du côté du confort.
    arrivee = now + timedelta(hours=retard)
    retenue = suivante
    suite = prochaine_relance(events, fin, temperature, exterieur, k, suivante, vitesse, {}, None, apports, retard)
    if suite is not None:
        demarrage = parse_time(suite.get("demarrage_calcule"))
        if demarrage is not None and demarrage <= arrivee and suite["cible"] > retenue:
            retenue = suite["cible"]
            resultat["prechauffe_suivante"] = suite.get("debut_evenement")
    if retenue >= cible - ECART_CONSIGNE_BAISSE:
        resultat["ignoree"] = "la consigne remonte aussitôt après : la chaleur reste utile"
        return resultat
    resultat["active"] = True
    resultat["cible_retenue"] = retenue
    return resultat


# ============================================================
# FENETRE OUVERTE (détection thermique)
# ============================================================

def maximum_recent(historique, now, minutes):
    limite = now - timedelta(minutes=minutes)
    maximum = None
    for item in historique:
        if not isinstance(item, list) or len(item) != 2:
            continue
        moment = parse_time(item[0])
        valeur = safe_float(item[1])
        if moment is None or valeur is None or moment < limite:
            continue
        if maximum is None or valeur > maximum:
            maximum = valeur
    return maximum


def mettre_a_jour_historique(historique, now, temperature):
    limite = now - timedelta(minutes=MEMOIRE_TEMPERATURES_MIN)
    resultat = []
    for item in historique:
        if not isinstance(item, list) or len(item) != 2:
            continue
        moment = parse_time(item[0])
        if moment is not None and moment >= limite:
            resultat.append(item)
    if temperature is not None:
        resultat.append([iso(now), round(temperature, 2)])
    return resultat


def evaluer_fenetre(memoire_zone, historique, now, temperature, exterieur, delta, duree):
    etat = memoire_zone.get("fenetre", "non")
    depuis = memoire_zone.get("fenetre_depuis")
    if temperature is None:
        return etat, depuis, None
    maximum = maximum_recent(historique, now, duree + 5)
    chute = None
    if maximum is not None:
        chute = round(maximum - temperature, 2)
    condition = (
        chute is not None
        and chute >= delta
        and exterieur is not None
        and temperature - exterieur >= FENETRE_ECART_EXT_MIN
    )
    if etat == "non":
        if condition:
            return "suspecte", iso(now), chute
        return "non", None, chute
    if etat == "suspecte":
        ecoule = minutes_depuis(depuis, now)
        if not condition:
            return "non", None, chute
        if ecoule is not None and ecoule >= FENETRE_CONFIRMATION_MIN:
            return "ouverte", iso(now), chute
        return "suspecte", depuis, chute
    # etat == "ouverte"
    ecoule = minutes_depuis(depuis, now)
    maximum_court = maximum_recent(historique, now, 15)
    stable = maximum_court is None or maximum_court - temperature < FENETRE_STABLE_DELTA
    if ecoule is not None and ecoule >= FENETRE_MAINTIEN_MIN and stable:
        return "non", None, chute
    return "ouverte", depuis, chute


# ============================================================
# JOURNAL ET NOTIFICATIONS
# ============================================================

def journaliser(journal, now, zone, evenement, detail):
    journal.append({"heure": iso(now), "zone": zone, "evenement": evenement, "detail": detail})
    log.info("[REGULATEUR] %s | %s | %s", zone, evenement, detail)
    while len(journal) > JOURNAL_TAILLE:
        journal.pop(0)


def notifier(identifiant, titre, message, telephone=True):
    try:
        service.call("persistent_notification", "create", notification_id=identifiant, title=titre, message=message)
    except Exception as error:
        log.warning("[REGULATEUR] notification impossible : %s", error)
    if not telephone or not SERVICES_NOTIFICATION:
        return
    envoyees = dict(safe_attr(ALERTES_ENVOYEES))
    if envoyees.get(identifiant) == message:
        return
    for destinataire in SERVICES_NOTIFICATION:
        try:
            service.call("notify", destinataire, title=titre, message=message)
        except Exception as error:
            log.warning("[REGULATEUR] envoi sur le téléphone impossible : %s", error)
    envoyees[identifiant] = message
    state.set(ALERTES_ENVOYEES, "ok", new_attributes=envoyees)


def effacer_notification(identifiant):
    try:
        service.call("persistent_notification", "dismiss", notification_id=identifiant)
    except Exception:
        pass
    envoyees = dict(safe_attr(ALERTES_ENVOYEES))
    if identifiant in envoyees:
        del envoyees[identifiant]
        state.set(ALERTES_ENVOYEES, "ok", new_attributes=envoyees)


# ============================================================
# DECISION PAR ZONE
# ============================================================

def tolerance_piece_ouverte(nom, zones):
    """Une pièce ouverte sur une autre (option `ouverte_sur`) ne demande la chaudière qu'à `tolerance_ouverte` sous
    son seuil tant que la pièce de référence n'a pas besoin de chauffer (sonde valide, pas de fenêtre ouverte, pas de
    demande). 0 sinon, ou si la pièce de référence n'est pas encore décidée (la référence passe avant dans l'ordre)."""
    if nom not in PIECES_OUVERTES:
        return 0.0
    reference, tolerance = PIECES_OUVERTES[nom]
    piece = as_dict(zones).get(reference)
    if not isinstance(piece, dict):
        return 0.0
    if piece.get("temperature") is None or piece.get("fenetre") == "ouverte":
        return 0.0
    if piece.get("chauffe"):
        return 0.0
    return tolerance


def decider_zone(nom, config, calendar_zones, modele, memoire_zone, now, exterieur, delta, duree, journal, autres, douche=False,
                 essais=None, tolerance=0.0, dalle=None, filtre=None):
    calendrier = config["calendrier"]
    events_calendrier = as_dict(calendar_zones.get(calendrier)).get("events")
    if not isinstance(events_calendrier, list):
        events_calendrier = []
    # Essais ajoutés aux événements de l'utilisateur ; mode_et_essai garantit
    # qu'ils ne remplacent jamais un Confort ou un Éco qu'il a programmé.
    events = events_calendrier + as_dict(essais).get(calendrier, [])
    mode_calendrier = mode_a(events_calendrier, now)

    filtre = as_dict(filtre)
    temperature, source_temperature = temperature_zone(nom, config, memoire_zone, now, autres, journal, douche, filtre)
    historique = memoire_zone.get("historique")
    if not isinstance(historique, list):
        historique = []

    mode, essai_en_cours = mode_et_essai(events, now)
    cible_demandee = cible_pour_mode(mode)
    k, k_source = coefficient_pertes(modele, config["modele"])

    if source_temperature == "sonde":
        fenetre, fenetre_depuis, chute = evaluer_fenetre(memoire_zone, historique, now, temperature, exterieur, delta, duree)
        historique = mettre_a_jour_historique(historique, now, temperature)
    elif source_temperature == "derniere_valeur_validee" and safe_float(filtre.get("brute")) is not None:
        # Variation brusque en attente : la détection de fenêtre garde la mesure brute.
        fenetre, fenetre_depuis, chute = evaluer_fenetre(memoire_zone, historique, now, safe_float(filtre.get("brute")),
                                                        exterieur, delta, duree)
        historique = mettre_a_jour_historique(historique, now, safe_float(filtre.get("brute")))
    else:
        fenetre, fenetre_depuis, chute = memoire_zone.get("fenetre", "non"), memoire_zone.get("fenetre_depuis"), None

    chauffe_prec = bool(memoire_zone.get("chauffe", False))
    vitesse, vitesse_source = VITESSE_MONTEE_DEFAUT, "defaut"
    retard, retard_source, retard_detail = RETARD_REPONSE_DEFAUT_H, "defaut", "aucune mesure"
    dalle_froide = True
    arret, arret_source = ARRET_SOUS_CIBLE, "defaut"
    fenetre_derive = False
    solaire_actuel = 0.0
    attente_solaire = False
    relance = None
    anticipation = None
    tenue_min = None
    zone_essai = essai_en_cours
    cible_optimisee = cible_demandee
    chauffe = False
    retenue_tolerance = False
    pilote = "actuel"
    tolerance = safe_float(tolerance) or 0.0

    if temperature is None:
        etat = "SONDE_INDISPONIBLE"
        raison = config["sonde_libelle"] + " indisponible et aucune estimation possible : aucune chauffe."
    elif fenetre == "ouverte":
        etat = "FENETRE_OUVERTE"
        raison = "Chute de " + str(chute) + " °C : fenêtre probablement ouverte, chauffe suspendue."
    else:
        ecart_actuel = temperature - exterieur if exterieur is not None else 10.0
        vitesse, vitesse_source = vitesse_montee(modele, config["modele"], ecart_actuel)
        inactif = minutes_depuis(memoire_zone.get("derniere_chauffe"), now)
        dalle_froide = inactif is None or inactif > DALLE_FROIDE_MIN
        retard, retard_source, retard_detail = retard_reponse(modele, config["modele"], dalle_froide)
        arret, arret_source = arret_anticipe(modele, config["modele"])
        modele_nom = config["modele"]
        apports = safe_float(as_dict(as_dict(modele.get("zones")).get(modele_nom)).get("apports_internes"))
        if apports is None:
            apports = 0.0
        relance = prochaine_relance(events, now, temperature, exterieur, k, cible_demandee, vitesse,
                                    modele, modele_nom, apports, retard)
        etat_base = "SUIVI_CALENDRIER" if mode is not None else "HORS_GEL"
        # Heure de démarrage de la préchauffe donnée par le modèle air + dalle quand il est jugé plus précis.
        if dalle is not None:
            infos_dalle = as_dict(dalle)
            pilote = "dalle" if infos_dalle.get("pret_a_prendre_la_main") else "actuel"
            precedent_pilote = memoire_zone.get("pilote_prechauffe")
            if precedent_pilote is not None and precedent_pilote != pilote:
                moyennes = as_dict(infos_dalle.get("ecarts_moyens"))
                if pilote == "dalle":
                    journaliser(journal, now, nom, "PILOTE_DALLE", "démarrage de la préchauffe calculé par le modèle air + dalle")
                    notifier("chauffage_pilote_" + nom, "Chauffage - préchauffe",
                             config["libelle"][0].upper() + config["libelle"][1:] + " : l'heure de démarrage de la préchauffe est "
                             "maintenant calculée par le modèle air + dalle (erreur médiane "
                             + str(moyennes.get("arrivee_mediane_dalle")) + " min, contre "
                             + str(moyennes.get("arrivee_mediane_ancien")) + " min pour le modèle actuel).")
                else:
                    journaliser(journal, now, nom, "PILOTE_ACTUEL", "retour au modèle actuel pour le démarrage de la préchauffe")
                    notifier("chauffage_pilote_" + nom, "Chauffage - préchauffe",
                             config["libelle"][0].upper() + config["libelle"][1:] + " : retour au modèle actuel pour l'heure de "
                             "démarrage de la préchauffe (le modèle air + dalle n'est plus jugé plus précis).")
            memoire_zone["pilote_prechauffe"] = pilote
            reco = as_dict(infos_dalle.get("recommandation"))
            propose = parse_time(reco.get("demarrage"))
            if (pilote == "dalle" and relance is not None and not relance.get("essai") and propose is not None
                    and parse_time(reco.get("evenement")) == parse_time(relance["debut_evenement"])):
                debut_evenement = parse_time(relance["debut_evenement"])
                actuel = parse_time(relance["demarrage_calcule"])
                borne = timedelta(hours=DALLE_BORNE_H)
                retenu = min(max(propose, actuel - borne), actuel + borne, debut_evenement)
                relance["demarrage_actuel"] = relance["demarrage_calcule"]
                relance["demarrage_dalle"] = reco.get("demarrage")
                relance["demarrage_borne"] = retenu != propose
                relance["demarrage_calcule"] = iso(retenu)
                relance["duree_prechauffe_h"] = round((debut_evenement - retenu).total_seconds() / 3600.0, 2)
        engagee = (PRECHAUFFE_MAINTENUE and relance is not None
                   and memoire_zone.get("prechauffe_evenement") == relance["debut_evenement"])
        if relance is not None and (parse_time(relance["demarrage_calcule"]) <= now or engagee):
            cible_optimisee = relance["cible_prechauffe"]
            etat_base = "PRECHAUFFE"
            memoire_zone["prechauffe_evenement"] = relance["debut_evenement"]
        else:
            memoire_zone["prechauffe_evenement"] = None
        # Cible venue d'un essai (en cours ou en préchauffe) : marche comptée sur le budget des essais.
        zone_essai = essai_en_cours or (etat_base == "PRECHAUFFE" and bool(relance.get("essai")))
        # Fin de la période poursuivie (le Confort en cours, ou celui que prépare la préchauffe) : à moins d'un retard
        # du plancher de la fin, la chaleur lancée maintenant arriverait après, la pièce poursuit la consigne suivante.
        # Pas pour un essai programmé : sa durée fait partie de la mesure.
        depart_periode = parse_time(relance["debut_evenement"]) if etat_base == "PRECHAUFFE" else now
        if not zone_essai:
            anticipation = fin_anticipee(events, now, cible_optimisee, depart_periode, retard, temperature, exterieur,
                                         k, vitesse, apports,
                                         en_chauffe=(inactif is not None and inactif <= ECART_MAX_EXECUTION_MIN))
        if anticipation is not None and anticipation["active"]:
            cible_optimisee = anticipation["cible_retenue"]
            etat_base = "FIN_ANTICIPEE"
        if chauffe_prec:
            # On coupe d'autant plus tôt que la dalle continue de chauffer après.
            chauffe = temperature < cible_optimisee - arret - tolerance
            retenue_tolerance = (not chauffe) and temperature < cible_optimisee - arret
        else:
            arrete_depuis = minutes_depuis(memoire_zone.get("derniere_chauffe"), now)
            fenetre_derive = arrete_depuis is not None and (
                arrete_depuis < DERIVE_FENETRE_MIN
                or (arrete_depuis < DERIVE_FENETRE_MAX_MIN and derive_mesure_en_cours(modele, modele_nom, now)))
            # Même seuil dans et hors de la fenêtre de dérive : voir seuil_relance_zone.
            # `fenetre_derive` reste publié pour le suivi.
            seuil_relance = seuil_relance_zone(cible_optimisee, arret)
            if PRECHAUFFE_TENUE_RETARD and etat_base == "PRECHAUFFE" and not fenetre_derive:
                # En préchauffe (pas FIN_ANTICIPEE), démarrage dès visée - PRECHAUFFE_SOUS_VISEE.
                seuil_relance = cible_optimisee - PRECHAUFFE_SOUS_VISEE
            # Tolérance « pièces ouvertes » : seuil abaissé tant que la pièce de référence est satisfaite.
            chauffe = temperature <= seuil_relance - tolerance
            retenue_tolerance = (not chauffe) and temperature <= seuil_relance

        # Anticipation solaire : si le soleil seul amène la zone à la consigne avant
        # qu'une chauffe lancée maintenant ait pu agir (retard du plancher + attente
        # réglée), on ne dépense rien. Le soleil peut être attendu même s'il n'est
        # pas encore là. Garde-fou : jamais plus de ATTENTE_SOLAIRE_ECART_MAX sous la cible.
        solaire_actuel = apport_solaire(modele, modele_nom, 0.0)
        attente_solaire = False
        attente_min = max(0.0, min(180.0, helper_float(ATTENTE_SOLAIRE, ATTENTE_SOLAIRE_MIN)))
        # Le retard ne compte que s'il a été mesuré : la valeur par défaut n'est qu'une
        # estimation (le plancher n'a encore jamais chauffé) et ne doit pas servir à
        # retarder une chauffe.
        horizon_attente = attente_min / 60.0 + (retard if retard_source != "defaut" else 0.0)
        soleil_attendu = soleil_sur_horizon(modele, modele_nom, horizon_attente)
        montee_solaire = 0.0
        if chauffe and soleil_attendu > 0 and temperature >= cible_optimisee - ATTENTE_SOLAIRE_ECART_MAX:
            sans_chauffe = simuler_zone(temperature, exterieur, k, horizon_attente,
                                        modele, modele_nom, apports)
            sans_soleil = simuler_zone(temperature, exterieur, k, horizon_attente, None, None, apports)
            montee_solaire = sans_chauffe - temperature
            if (sans_chauffe >= cible_optimisee - TOLERANCE
                    and montee_solaire >= ATTENTE_SOLAIRE_MONTEE_MIN
                    and sans_chauffe - sans_soleil >= ATTENTE_SOLAIRE_MONTEE_MIN):
                chauffe = False
                attente_solaire = True

        # Durée minimale d'une chauffe démarrée en préchauffe (retard appris), tant que la visée n'est pas atteinte.
        tenue_min = None
        if PRECHAUFFE_TENUE_RETARD:
            depuis_tenue = minutes_depuis(memoire_zone.get("prechauffe_chauffe_depuis"), now)
            if etat_base == "PRECHAUFFE" and not attente_solaire:
                if (not chauffe and depuis_tenue is not None and 0 <= depuis_tenue < retard * 60.0
                        and temperature < cible_optimisee):
                    chauffe = True
                    retenue_tolerance = False
                if chauffe:
                    if depuis_tenue is None or depuis_tenue < 0:
                        memoire_zone["prechauffe_chauffe_depuis"] = iso(now)
                        depuis_tenue = 0.0
                    tenue_min = max(0.0, retard * 60.0 - depuis_tenue)
                else:
                    memoire_zone["prechauffe_chauffe_depuis"] = None
            else:
                memoire_zone["prechauffe_chauffe_depuis"] = None

        if attente_solaire:
            etat = "ATTENTE_SOLAIRE"
        elif chauffe:
            etat = "CHAUFFE" if etat_base != "PRECHAUFFE" else "PRECHAUFFE"
        elif retenue_tolerance:
            # Sans la tolérance, la pièce chaufferait : elle attend (état distinct de PRECHAUFFE_ATTEINTE, que le
            # garde-fou lit comme une préchauffe arrivée trop tôt).
            etat = "TOLERANCE_PIECE_OUVERTE"
        elif etat_base == "PRECHAUFFE":
            etat = "PRECHAUFFE_ATTEINTE"
        elif etat_base == "FIN_ANTICIPEE":
            # Avant la fin de la période : la chaleur de la dalle la termine (état distinct de CIBLE_ATTEINTE, la pièce
            # peut être sous la consigne encore affichée par le calendrier).
            etat = "FIN_ANTICIPEE"
        else:
            etat = "CIBLE_ATTEINTE" if etat_base == "SUIVI_CALENDRIER" else "HORS_GEL"
        raison = (
            "T=" + str(round(temperature, 2)) + " °C, cible " + str(cible_optimisee) + " °C"
            + (" (essai)" if zone_essai else "")
            + (" (préchauffe pour " + str(relance["mode"]) + " à " + str(relance["debut_evenement"])
               + (", visée " + str(relance["cible_prechauffe"]) + " °C" if relance["cible_prechauffe"] != relance["cible"] else "")
               + ")" if etat_base == "PRECHAUFFE" else "")
            + (" (fin à " + heure_lisible(anticipation["fin_periode"], now) + " anticipée : une chauffe lancée maintenant"
               " n'agirait qu'après, retard du plancher " + str(anticipation["retard_h"]) + " h, arrêt calculé "
               + heure_lisible(anticipation["arret_calcule"], now) + ")" if etat_base == "FIN_ANTICIPEE" else "")
            + (" | soleil +" + str(round(solaire_actuel, 2)) + " °C/h" if solaire_actuel > 0.01 else "")
            + (" | pièce de référence satisfaite : seuil abaissé de " + str(tolerance) + " °C" if tolerance > 0 else "")
            + (" : le soleil suffit d'ici " + str(round(horizon_attente, 1)) + " h (+" + str(round(montee_solaire, 2)) + " °C), pas de chauffe." if attente_solaire else (" : chauffe." if chauffe else " : pas de chauffe."))
        )

    # Transitions notables
    etat_prec = memoire_zone.get("etat")
    if etat != etat_prec:
        journaliser(journal, now, nom, etat, raison)
    if fenetre == "ouverte" and memoire_zone.get("fenetre") != "ouverte":
        notifier("chauffage_fenetre_" + nom, "Chauffage - fenêtre", "Fenêtre probablement ouverte : " + config["libelle"] + " (chute de " + str(chute) + " °C).")
    if fenetre != "ouverte" and memoire_zone.get("fenetre") == "ouverte":
        effacer_notification("chauffage_fenetre_" + nom)
    if etat == "SONDE_INDISPONIBLE" and etat_prec != "SONDE_INDISPONIBLE":
        notifier("chauffage_sonde_" + nom, "Chauffage - sonde", config["sonde_libelle"] + " indisponible : pas de chauffe en "
                 + config["libelle"] + " tant qu'il ne répond pas.")
    if etat != "SONDE_INDISPONIBLE" and etat_prec == "SONDE_INDISPONIBLE":
        effacer_notification("chauffage_sonde_" + nom)
    # Notification sur le calendrier de l'utilisateur seul (un essai ne la fait ni disparaître ni revenir).
    if mode_calendrier is None and memoire_zone.get("mode_demande", "absent_memoire") is not None:
        # Texte commun aux pièces de la zone : un seul message, même si trois pièces le créent.
        notifier("chauffage_programmation_" + calendrier, "Chauffage - programmation",
                 "Aucun événement en cours pour " + calendrier + " : zone en hors-gel.")
    if mode_calendrier is not None and "mode_demande" in memoire_zone and memoire_zone.get("mode_demande") is None:
        effacer_notification("chauffage_programmation_" + calendrier)

    memoire_zone["historique"] = historique
    memoire_zone["fenetre"] = fenetre
    memoire_zone["fenetre_depuis"] = fenetre_depuis
    memoire_zone["chauffe"] = chauffe
    if chauffe:
        memoire_zone["derniere_chauffe"] = iso(now)
    memoire_zone["etat"] = etat
    memoire_zone["mode_demande"] = mode_calendrier

    prediction_3h = None
    if temperature is not None:
        prediction_3h = round(simuler_zone(temperature, exterieur, k, 3.0, modele, config["modele"],
                                           safe_float(as_dict(as_dict(modele.get("zones")).get(config["modele"])).get("apports_internes")) or 0.0), 2)

    return {
        "zone_calendrier": calendrier,
        "temperature": temperature,
        "source_temperature": source_temperature,
        "douche": douche,
        "mesure_ecartee": filtre.get("raison"),
        "mesure_ecartee_depuis": filtre.get("depuis"),
        "mesure_validee": filtre.get("validee"),
        "mesure_brute": filtre.get("brute"),
        "mode_demande": mode if mode is not None else "AUCUN",
        "mode_calendrier": mode_calendrier if mode_calendrier is not None else "AUCUN",
        "essai": zone_essai,
        "cible_demandee": cible_demandee,
        "cible_optimisee": cible_optimisee,
        "etat": etat,
        "chauffe": chauffe,
        "raison": raison,
        "fenetre": fenetre,
        "chute_recente": chute,
        "k_pertes": round(k, 4),
        "k_source": k_source,
        "vitesse_montee": round(vitesse, 3) if temperature is not None and fenetre != "ouverte" else None,
        "vitesse_source": vitesse_source if temperature is not None and fenetre != "ouverte" else None,
        "retard_plancher_h": round(retard, 2),
        "retard_source": retard_source,
        "retard_mesure_sur": retard_detail,
        "dalle_froide": dalle_froide,
        "arret_avant_cible": round(arret, 2),
        "arret_source": arret_source,
        "fenetre_derive": fenetre_derive,
        "prediction_sans_chauffe_3h": prediction_3h,
        "apport_solaire_actuel": round(solaire_actuel, 3) if temperature is not None and fenetre != "ouverte" else None,
        "attente_solaire": attente_solaire,
        "tolerance_piece_ouverte": round(tolerance, 2),
        "prochaine_relance": relance,
        "fin_anticipee": anticipation,
        "prechauffe_engagee": memoire_zone.get("prechauffe_evenement") is not None,
        "pilote_prechauffe": pilote,
        "prechauffe_tenue_min": round(tenue_min, 1) if tenue_min is not None else None,
    }


# ============================================================
# CONSIGNE DES TETES (rôle « consigne »)
# ============================================================

def arrondi_pas(valeur, pas, vers_le_bas=False, vers_le_haut=False):
    """Valeur arrondie au multiple de `pas` le plus proche, inférieur (vers_le_bas) ou supérieur (vers_le_haut) ;
    deux décimales pour éviter les résidus."""
    quotient = valeur / pas
    if vers_le_bas:
        entier = math.floor(quotient + 1e-9)
    elif vers_le_haut:
        entier = math.ceil(quotient - 1e-9)
    else:
        entier = math.floor(quotient + 0.5)
    return round(entier * pas, 2)


def zone_role_consigne(nom):
    return ROLES_ZONES.get(nom, "vanne") == "consigne"


def sonde_deportee_active(tete, memoire, now):
    """La tête reçoit la température de la pièce (sonde déportée déclarée, envoi de moins de 2 renouvellements, pas de
    secours « interne ») : elle régule alors sur la pièce et l'écart tête/pièce n'a plus lieu d'être compensé."""
    if tete not in SONDES_DEPORTEES:
        return False
    suivi = as_dict(as_dict(memoire.get("sondes_deportees")).get(tete))
    if suivi.get("secours"):
        return False
    age = minutes_depuis(suivi.get("envoyee"), now)
    return age is not None and age < 2 * SONDE_DEPORTEE_RENOUVELLEMENT_MIN


def compensation_tete(modele, nom, tete):
    """Compensation de l'écart tête/pièce publiée par l'apprentissage (`zones.<pièce>.ecart_tetes.<tête>.applique`) ;
    0 si absente ou négative (jamais une consigne abaissée)."""
    zone = as_dict(as_dict(modele.get("zones")).get(ZONES[nom]["modele"]))
    info = as_dict(as_dict(zone.get("ecart_tetes")).get(tete))
    valeur = safe_float(info.get("applique"))
    if valeur is None or valeur <= 0:
        return 0.0
    return min(COMPENSATION_MAX_C, valeur)


def tete_chauffe(tete):
    return safe_attr(tete).get("hvac_action") == "heating"


def zone_demande_tetes(nom):
    """Une tête de la zone rapporte « heating »."""
    for tete in ZONES[nom]["tetes"]:
        if tete_chauffe(tete):
            return True
    return False


def consigne_tete(nom, zone, vanne, tete, modele, memoire, now, journal):
    """Consigne à envoyer à une tête de rôle « consigne », d'après la décision de `decider_zone` (non modifiée).
    Retourne (consigne, retenue active, compensation appliquée).
    - chauffe décidée (CHAUFFE, PRECHAUFFE) : cible optimisée + compensation, arrondie au pas supérieur ;
    - cible atteinte, attente solaire, fin anticipée, pièce ouverte, préchauffe atteinte : retenue (voir plus bas) ;
    - hors-gel : cible optimisée ; fenêtre ouverte : consigne hors-gel ; sonde indisponible : consigne du calendrier
      + compensation (la tête règle sur sa propre mesure) ;
    - vanne encore commandée ouverte sans chauffe (passage d'eau après l'arrêt) : cible optimisée, sans compensation
      (la tête peut se fermer seule, sans conséquence)."""
    etat = zone["etat"]
    attributs = safe_attr(tete)
    pas = safe_float(attributs.get("target_temp_step"))
    if pas is None or pas <= 0:
        pas = PAS_CONSIGNE_DEFAUT
    mini = safe_float(attributs.get("min_temp"))
    maxi = safe_float(attributs.get("max_temp"))
    hors_gel = helper_float(HORS_GEL, PLANCHER_ABSOLU)
    plancher_retenue = hors_gel
    if mini is not None and mini > plancher_retenue:
        plancher_retenue = mini
    cible = safe_float(zone.get("cible_optimisee"))
    if cible is None:
        cible = hors_gel
    temperature = safe_float(zone.get("temperature"))
    retenues = as_dict(memoire.get("retenues"))
    suivi = as_dict(retenues.get(tete))
    compensation = 0.0
    retenue = None
    en_retenue = False
    if etat in ETATS_COMPENSES:
        if not sonde_deportee_active(tete, memoire, now):
            compensation = compensation_tete(modele, nom, tete)
    if etat == "FENETRE_OUVERTE":
        brut = hors_gel
    elif etat == "SONDE_INDISPONIBLE":
        brut = safe_float(zone.get("cible_demandee"))
        if brut is None:
            brut = cible
        brut += compensation
    elif zone["chauffe"]:
        brut = cible + compensation
    elif etat == "HORS_GEL" or vanne["ouverte"] or temperature is None or etat not in ETATS_RETENUE:
        brut = cible
    else:
        # Retenue : calculée à l'entrée, jamais relevée ensuite (anti-pompage).
        en_retenue = True
        nouvelle = max(plancher_retenue, min(cible, arrondi_pas(temperature - RETENUE_MARGE_C, pas, True)))
        retenue = safe_float(suivi.get("retenue"))
        if retenue is None:
            retenue = nouvelle
            suivi["retenue_modifiee"] = iso(now)
            suivi["inefficace"] = False
        else:
            ecoule = minutes_depuis(suivi.get("retenue_modifiee"), now)
            libre = ecoule is None or ecoule >= RETENUE_ESPACE_MIN
            motif = None
            if cible < retenue - 1e-9:
                # (b) la période suivante est plus basse : tout de suite.
                if nouvelle < retenue - 1e-9:
                    motif = "la consigne de la période a baissé à " + str(cible) + " °C"
            elif temperature - retenue < RETENUE_MARGE_MIN_C and libre:
                # (a) la tête va rouvrir alors que le projet ne veut pas chauffer.
                if nouvelle < retenue - 1e-9:
                    motif = "pièce à " + str(round(temperature, 2)) + " °C, trop près de la retenue"
            elif tete_chauffe(tete) and libre:
                # (c) la tête chauffe malgré la retenue : un pas plus bas, jusqu'au plancher.
                if retenue - pas >= plancher_retenue - 1e-9:
                    nouvelle = round(retenue - pas, 2)
                    motif = "la tête chauffe encore malgré la retenue"
                elif not suivi.get("inefficace"):
                    suivi["inefficace"] = True
                    journaliser(journal, now, nom, "RETENUE_INEFFICACE", libelle_tete(tete) + " : la tête chauffe encore avec la retenue au plancher ("
                                + str(retenue) + " °C)")
            if motif is not None:
                journaliser(journal, now, nom, "RETENUE_ABAISSEE", libelle_tete(tete) + " : retenue " + str(retenue) + " -> "
                            + str(nouvelle) + " °C (" + motif + ")")
                retenue = nouvelle
                suivi["retenue_modifiee"] = iso(now)
        brut = retenue
    if not en_retenue:
        # Tête qui doit chauffer (chauffe, préchauffe, visée) : pas supérieur, pour ne jamais viser sous la cible
        # (19,2 -> 19,5 avec un pas de 0,5) ; autres cas : pas le plus proche. La retenue reste au pas inférieur.
        brut = arrondi_pas(brut, pas, False, bool(zone["chauffe"]))
        suivi["inefficace"] = False
    if maxi is not None:
        brut = min(maxi, brut)
    if mini is not None:
        brut = max(mini, brut)
    suivi["retenue"] = retenue
    retenues[tete] = suivi
    memoire["retenues"] = retenues
    return brut, en_retenue, compensation


# ------------------------------------------------------------
# Sonde déportée : température du thermomètre de la pièce envoyée à la tête (rôle « consigne », fiche : sonde_deportee)
# ------------------------------------------------------------

def mesure_piece_valide(zone):
    """Température de la pièce réellement mesurée par son thermomètre, non écartée (piles, variation brusque, douche) :
    ni estimation, ni dernière valeur conservée."""
    return (zone.get("source_temperature") == "sonde" and not zone.get("mesure_ecartee")
            and safe_float(zone.get("temperature")) is not None)


def commander_choix_sonde(info, externe):
    """Remet (ou retire) la sonde externe de la tête : interrupteur ou liste de choix, s'il y en a un. Un seul essai.
    Retourne True si une commande est partie."""
    choix = info.get("choix")
    if choix is None:
        return False
    etat = safe_state(choix)
    if etat in [None, "unavailable"]:
        return False
    if choix.startswith("switch."):
        voulu = "on" if externe else "off"
        if etat == voulu:
            return False
        return appeler("switch", "turn_on" if externe else "turn_off", entity_id=choix)
    option = info.get("externe") if externe else info.get("interne")
    if option is None or etat == option:
        return False
    return appeler("select", "select_option", entity_id=choix, option=option)


def envoyer_sonde_deportee(tete, info, zone, memoire, now, journal=None):
    """À chaque passage réel : la température mesurée de la pièce est envoyée à la tête (arrondie à 0,1, bornée par
    l'entité), si elle diffère d'au moins SONDE_DEPORTEE_ECART_C de la dernière envoyée ou si le dernier envoi date de
    SONDE_DEPORTEE_RENOUVELLEMENT_MIN. Rien n'est envoyé si la mesure est écartée ou absente. Le choix « sonde externe »
    est remis à chaque passage ; sans mesure valide depuis SONDE_DEPORTEE_SECOURS_MIN, la tête repasse sur sa sonde interne
    (secours), puis revient sur l'externe au retour de la mesure. Retourne True si une valeur est partie."""
    suivis = as_dict(memoire.get("sondes_deportees"))
    suivi = as_dict(suivis.get(tete))
    valide = mesure_piece_valide(zone)
    if valide or suivi.get("mesure_valide") is None:
        suivi["mesure_valide"] = iso(now)
    absence = minutes_depuis(suivi.get("mesure_valide"), now)
    secours = bool(suivi.get("secours"))
    nom = info["piece"]
    if valide and secours:
        secours = False
        if journal is not None:
            journaliser(journal, now, nom, "SONDE_DEPORTEE_RETOUR",
                        libelle_tete(tete) + " : mesure de la pièce revenue, sonde externe rétablie")
    elif not valide and not secours and absence is not None and absence >= SONDE_DEPORTEE_SECOURS_MIN:
        secours = True
        if journal is not None:
            journaliser(journal, now, nom, "SONDE_DEPORTEE_SECOURS",
                        libelle_tete(tete) + " : pas de mesure de la pièce depuis " + str(int(absence)) + " min, tête remise sur sa sonde interne")
    suivi["secours"] = secours
    envoye = False
    if tete_joignable(tete):
        commander_choix_sonde(info, not secours)
        if valide and not secours:
            valeur = round(safe_float(zone.get("temperature")), 1)
            attributs = safe_attr(info["valeur"])
            mini = safe_float(attributs.get("min"))
            maxi = safe_float(attributs.get("max"))
            if mini is not None and valeur < mini:
                valeur = mini
            if maxi is not None and valeur > maxi:
                valeur = maxi
            derniere = safe_float(suivi.get("valeur"))
            age = minutes_depuis(suivi.get("envoyee"), now)
            if (derniere is None or age is None or abs(valeur - derniere) >= SONDE_DEPORTEE_ECART_C - 1e-9
                    or age >= SONDE_DEPORTEE_RENOUVELLEMENT_MIN - 1e-9):
                if appeler("number", "set_value", entity_id=info["valeur"], value=valeur):
                    suivi["valeur"] = valeur
                    suivi["envoyee"] = iso(now)
                    suivi["erreurs_de_suite"] = 0
                    envoye = True
                else:
                    suivi["erreurs_de_suite"] = int(suivi.get("erreurs_de_suite") or 0) + 1
    suivis[tete] = suivi
    memoire["sondes_deportees"] = suivis
    return envoye


# ============================================================
# RELAIS ET VANNES
# ============================================================

def tete_joignable(tete):
    return safe_state(tete) not in [None, "unavailable", "unknown"]


def consigne_relue_egale(tete, valeur):
    """Consigne relue par HA = consigne envoyée, à 0,05 °C près, tête joignable."""
    relue = safe_float(safe_attr(tete).get("temperature"))
    return tete_joignable(tete) and relue is not None and abs(relue - valeur) <= 0.05


def consigne_acceptee(tete, ouverte):
    """Consigne relue par HA = consigne envoyée (ouverture ou fermeture), tête joignable."""
    consigne = CONSIGNE_OUVERTURE if ouverte else CONSIGNE_FERMETURE
    return tete_joignable(tete) and safe_float(safe_attr(tete).get("temperature")) == consigne


def tete_reputee_ouverte(tete):
    """Confirmation « aucune » : commandée ouverte depuis TETE_CONFIRMATION_MIN au moins (suivi du dernier passage) et
    consigne d'ouverture relue."""
    info = as_dict(as_dict(CONTEXTE_TETES.get("suivi")).get(tete))
    now = CONTEXTE_TETES.get("now")
    if now is None or info.get("attendu") != "ouverte":
        return False
    ecoule = minutes_depuis(info.get("depuis"), now)
    return ecoule is not None and ecoule >= TETE_CONFIRMATION_MIN and consigne_acceptee(tete, True)


def tete_confirme_ouverture(tete):
    if CONFIRMATION_TETES == "aucune":
        return tete_reputee_ouverte(tete)
    return safe_attr(tete).get("hvac_action") == "heating"


def zone_confirme_ouverture(nom):
    for tete in ZONES[nom]["tetes"]:
        if tete_confirme_ouverture(tete):
            return True
    return False


def zone_tete_joignable(nom):
    # Au moins une tête de la zone répond. Une tête éteinte (pile) reste là où elle était,
    # fermée hors chauffe : sa zone ne peut pas recevoir d'eau.
    for tete in ZONES[nom]["tetes"]:
        if tete_joignable(tete):
            return True
    return False


def surveiller_progres(zones, vannes, memoire, relais_actif, now, journal):
    """Vérifie que la chauffe fait bien monter la température. Retourne (bloque, raison)."""
    suivi = as_dict(memoire.get("suivi_chauffe"))
    defauts = int(memoire.get("defauts_chauffe", 0))
    verrou = bool(memoire.get("verrou_chauffe", False))

    # Commande « aucune » : rien à couper, donc ni verrou ni pause (une marque d'une ancienne commande est ignorée).
    if verrou and not AUCUNE:
        return True, "Chauffe bloquée après " + str(defauts) + " échecs : bascule chauffage général OFF puis ON pour réarmer."

    pause = minutes_depuis(memoire.get("pause_chauffe_depuis"), now)
    if pause is not None and pause < PAUSE_DEFAUT_H * 60 and not AUCUNE:
        return True, "Pause de sécurité après une chauffe sans effet (" + str(int(PAUSE_DEFAUT_H * 60 - pause)) + " min restantes)."

    if not relais_actif:
        memoire["suivi_chauffe"] = {}
        return False, None

    # Référence prise au démarrage de la chauffe, par zone ouverte.
    for nom, vanne in vannes.items():
        temperature = zones[nom].get("temperature")
        if zones[nom].get("mesure_ecartee"):
            # Mesure mise de côté (piles, variation brusque) : ni référence de départ, ni gain compté.
            continue
        if vanne["ouverte"] and temperature is not None:
            if nom not in suivi:
                suivi[nom] = {"depart": temperature, "minimum": temperature, "horodatage": iso(now)}
            else:
                # Point le plus bas depuis l'ouverture, départ compris.
                minimum_vu = safe_float(suivi[nom].get("minimum"))
                if minimum_vu is None:
                    minimum_vu = safe_float(suivi[nom].get("depart"))
                if minimum_vu is None or temperature < minimum_vu:
                    suivi[nom]["minimum"] = temperature
        elif nom in suivi:
            del suivi[nom]
    memoire["suivi_chauffe"] = suivi

    progres = None
    duree_max = None
    retard_max = 0.0
    for nom, reference in suivi.items():
        depuis = minutes_depuis(reference.get("horodatage"), now)
        temperature = zones[nom].get("temperature")
        depart = safe_float(reference.get("depart"))
        retard = safe_float(zones[nom].get("retard_plancher_h"))
        if retard is not None and retard > retard_max:
            retard_max = retard
        if depuis is None or temperature is None or depart is None or zones[nom].get("mesure_ecartee"):
            continue
        if duree_max is None or depuis > duree_max:
            duree_max = depuis
        minimum = safe_float(reference.get("minimum"))
        if minimum is None or minimum > depart:
            minimum = depart
        gain = temperature - min(minimum, temperature)
        if progres is None or gain > progres:
            progres = gain

    # Chauffe efficace : le compteur de défauts repart de zéro.
    if progres is not None and progres >= PROGRES_EFFACE_DEFAUTS and defauts > 0:
        memoire["defauts_chauffe"] = 0
        defauts = 0
        journaliser(journal, now, "chaudiere", "DEFAUTS_EFFACES", "chauffe efficace : +" + str(round(progres, 2)) + " °C")

    limite_h = max(CHAUFFE_SANS_PROGRES_H, retard_max + MARGE_PROGRES_APRES_RETARD_H)
    if duree_max is not None and duree_max >= limite_h * 60 and progres is not None and progres < PROGRES_MINIMAL and AUCUNE:
        # Chaudière autonome : journal et notification seulement (le projet ne peut rien couper). L'apprentissage lit
        # l'événement CHAUFFE_SANS_EFFET pour écarter le cycle ; `chauffe_sans_effet_derniere` est publié.
        memoire["suivi_chauffe"] = {}
        memoire["chauffe_sans_effet_derniere"] = iso(now)
        detail = str(round(duree_max / 60.0, 1)) + " h de chauffe pour " + str(round(progres, 2)) + " °C de gain"
        journaliser(journal, now, "chaudiere", "CHAUFFE_SANS_EFFET", detail)
        notifier("chauffage_defaut", "Chauffage - chauffe sans effet",
                 detail + ". La chaudière n'est pas commandée par le chauffage : vérifie qu'elle tourne, ainsi que les têtes et les sondes.")
        return False, None
    if duree_max is not None and duree_max >= limite_h * 60 and progres is not None and progres < PROGRES_MINIMAL:
        defauts += 1
        memoire["defauts_chauffe"] = defauts
        memoire["pause_chauffe_depuis"] = iso(now)
        memoire["suivi_chauffe"] = {}
        detail = str(round(duree_max / 60.0, 1)) + " h de chauffe pour " + str(round(progres, 2)) + " °C de gain"
        journaliser(journal, now, "chaudiere", "CHAUFFE_SANS_EFFET", detail)
        if defauts >= DEFAUTS_AVANT_VERROU:
            memoire["verrou_chauffe"] = True
            notifier("chauffage_defaut", "Chauffage - défaut",
                     "Troisième chauffe sans effet (" + detail + "). Chauffe bloquée. Vérifie la chaudière, les vannes et les sondes, puis bascule le chauffage général OFF puis ON.")
        else:
            notifier("chauffage_defaut", "Chauffage - chauffe sans effet",
                     detail + ". Chauffe suspendue " + str(int(PAUSE_DEFAUT_H * 60)) + " min. Vérifie la chaudière et les vannes.")
        return True, "Chauffe sans effet : " + detail + "."
    return False, None


def reinitialiser_defauts(memoire, general, journal, now):
    """Une bascule du chauffage général réarme la sécurité. Une fois par version de la règle (SECURITE_VERSION), les
    défauts comptés par l'ancienne règle sont effacés."""
    if memoire.get("securite_version") != SECURITE_VERSION:
        memoire["verrou_chauffe"] = False
        memoire["defauts_chauffe"] = 0
        memoire["pause_chauffe_depuis"] = None
        journaliser(journal, now, "chaudiere", "SECURITE_REARMEE",
                    "nouvelle règle de sécurité : défauts comptés par l'ancienne règle effacés")
        effacer_notification("chauffage_defaut")
        memoire["securite_version"] = SECURITE_VERSION
    precedent = memoire.get("general_prec")
    if precedent is not None and precedent != general and general:
        if memoire.get("verrou_chauffe") or int(memoire.get("defauts_chauffe", 0)) > 0:
            journaliser(journal, now, "chaudiere", "SECURITE_REARMEE", "chauffage général rebasculé sur ON")
            effacer_notification("chauffage_defaut")
        memoire["verrou_chauffe"] = False
        memoire["defauts_chauffe"] = 0
        memoire["pause_chauffe_depuis"] = None
    memoire["general_prec"] = general


def rendez_vous_autres_pieces(zones, alimentable, now):
    """Démarrage de préchauffe calculé par le modèle le plus proche, parmi les pièces autres que les petites pièces
    qui peuvent recevoir l'eau chaude : (minutes, nom), ou (None, None) si aucune ne doit démarrer."""
    proche, piece = None, None
    for nom, zone in zones.items():
        if nom in PETITES_PIECES or not alimentable.get(nom, False):
            continue
        if zone.get("temperature") is None or zone.get("fenetre") == "ouverte" or zone.get("chauffe"):
            continue
        relance = as_dict(zone.get("prochaine_relance"))
        demarrage = parse_time(relance.get("demarrage_calcule"))
        duree = safe_float(relance.get("duree_prechauffe_h"))
        # Pièce déjà assez chaude pour la période suivante (aucune préchauffe) : elle ne demandera rien.
        if demarrage is None or duree is None or duree <= 0:
            continue
        minutes = (demarrage - now).total_seconds() / 60.0
        # Démarrage passé sans demande (préchauffe déjà arrivée, attente du soleil) : pas de rendez-vous.
        if minutes <= 0:
            continue
        # Rendez-vous fiable : la préchauffe est calculée dès que la pièce est prévue
        # sous la cible, mais elle ne demande la chaudière que sous son seuil de relance. Retenue seulement si sa
        # température prévue au démarrage est sous ce seuil d'au moins 0,2 °C (sinon une pièce prévue juste sous sa cible,
        # jamais en demande, ferait tourner la chaudière pour la petite pièce seule).
        cible = safe_float(relance.get("cible_prechauffe", relance.get("cible")))
        prevue = safe_float(relance.get("temperature_prevue_au_demarrage"))
        if cible is not None and prevue is not None:
            arret = safe_float(zone.get("arret_avant_cible"))
            seuil = seuil_relance_zone(cible, arret if arret is not None else ARRET_SOUS_CIBLE)
            if prevue > seuil - PETITES_PIECES_MARGE_RENDEZ_VOUS_C:
                continue
        if proche is None or minutes < proche:
            proche, piece = minutes, nom
    return proche, piece


def limiter_petites_pieces(zones, alimentable, memoire, now, relais_prec, journal):
    """Règle : quand seules les petites pièces (option `chaudiere_seule_limitee` de la fiche) demandent de la chaleur,
    la chaudière ne tourne que dans l'heure qui précède le démarrage calculé d'une autre pièce, et au plus
    PETITES_PIECES_MARCHE_MAX_MIN. Compte le temps de marche voulu du relais dans cette situation, d'un passage à
    l'autre. Retourne (chaudiere_retenue, raison)."""
    suivi = as_dict(memoire.get("petites_pieces"))
    minutes = safe_float(suivi.get("minutes")) or 0.0
    precedent = parse_time(suivi.get("passage"))
    if precedent is not None and bool(suivi.get("seules")) and relais_prec:
        ecoule = (now - precedent).total_seconds() / 60.0
        # Un long silence (HA arrêté) ne compte pas : le relais n'était peut-être plus en marche.
        if 0.0 < ecoule <= PETITES_PIECES_ECART_PASSAGE_MAX_MIN:
            minutes += ecoule
    demandeuses = []
    autres = []
    for nom, zone in zones.items():
        if zone["chauffe"] and alimentable[nom]:
            demandeuses.append(nom)
            if nom not in PETITES_PIECES:
                autres.append(nom)
    seules = len(demandeuses) > 0 and len(autres) == 0
    pres_hors_gel = False
    for nom in demandeuses:
        temperature = safe_float(zones[nom].get("temperature"))
        if temperature is not None and temperature < PLANCHER_ABSOLU + PETITES_PIECES_MARGE_HORS_GEL:
            pres_hors_gel = True
    sans_demande_depuis = suivi.get("sans_demande_depuis")
    if autres:
        # Une autre pièce demande la chaudière : les petites pièces chauffent avec elle, compteur remis à zéro.
        minutes = 0.0
        sans_demande_depuis = None
    elif not demandeuses:
        if sans_demande_depuis is None:
            sans_demande_depuis = iso(now)
        calme = minutes_depuis(sans_demande_depuis, now)
        if calme is not None and calme >= PETITES_PIECES_OUBLI_MIN:
            minutes = 0.0
    else:
        sans_demande_depuis = None
    # Temps épuisé pour cet épisode : il le reste jusqu'à la remise à zéro (pas de nouvelle heure si la petite pièce
    # passe un instant au-dessus de son seuil).
    epuise = minutes >= PETITES_PIECES_MARCHE_MAX_MIN
    reste = max(0.0, PETITES_PIECES_MARCHE_MAX_MIN - minutes)
    rendez_vous, piece = rendez_vous_autres_pieces(zones, alimentable, now)
    # Lancement : l'autre pièce démarre avant la fin de l'heure, avec une marge si son heure calculée glisse.
    # En marche : on continue tant qu'elle démarre avant la fin de l'heure (sinon arrêt, pas de prolongation seules).
    marge = 0.0 if relais_prec else PETITES_PIECES_MARGE_RENDEZ_VOUS_MIN
    autorise = rendez_vous is not None and rendez_vous <= reste - marge
    limite = seules and (not pres_hors_gel) and (not autorise)
    avant_rendez_vous = seules and (not pres_hors_gel) and autorise
    libelles = []
    for nom in demandeuses:
        libelles.append(ZONES[nom]["libelle"])
    sujet = " et ".join(libelles) + " seule" + ("s" if len(libelles) > 1 else "") + " à demander"
    rendez_vous_instant = now + timedelta(minutes=rendez_vous) if rendez_vous is not None else None
    raison = None
    if limite:
        if epuise:
            raison = (sujet + " : " + str(int(PETITES_PIECES_MARCHE_MAX_MIN)) + " min de chaudière atteintes, attente "
                      "d'une autre pièce.")
        elif rendez_vous is not None:
            lancement = rendez_vous_instant - timedelta(minutes=reste - PETITES_PIECES_MARGE_RENDEZ_VOUS_MIN)
            raison = (sujet + " : " + ZONES[piece]["libelle"] + " démarre à " + heure_lisible(iso(rendez_vous_instant), now)
                      + ", chaudière lancée à partir de " + heure_lisible(iso(lancement), now) + ".")
        else:
            raison = sujet + " : aucune autre pièce ne démarre dans l'heure, attente."
    elif avant_rendez_vous:
        raison = (sujet + " : chaudière lancée avant " + ZONES[piece]["libelle"] + " (démarrage calculé "
                  + heure_lisible(iso(rendez_vous_instant), now) + ").")
    if limite and not bool(suivi.get("limite")) and not epuise:
        journaliser(journal, now, "chaudiere", "PETITES_PIECES_EN_ATTENTE", raison)
    if avant_rendez_vous and not bool(suivi.get("avant_rendez_vous")):
        journaliser(journal, now, "chaudiere", "PETITES_PIECES_AVANT_RENDEZ_VOUS", raison)
    epuise_prec = bool(suivi.get("epuise"))
    if epuise and not epuise_prec:
        journaliser(journal, now, "chaudiere", "LIMITE_PETITES_PIECES",
                    raison if raison is not None else str(int(PETITES_PIECES_MARCHE_MAX_MIN)) + " min atteintes")
    if epuise_prec and not epuise:
        journaliser(journal, now, "chaudiere", "LIMITE_PETITES_PIECES_LEVEE",
                    "une autre pièce demande la chaudière" if autres else
                    "plus de demande des petites pièces depuis " + str(int(PETITES_PIECES_OUBLI_MIN)) + " min")
    memoire["petites_pieces"] = {"minutes": round(minutes, 1), "passage": iso(now), "seules": seules,
                                 "epuise": epuise, "limite": limite, "avant_rendez_vous": avant_rendez_vous,
                                 "rendez_vous": iso(rendez_vous_instant), "rendez_vous_piece": piece,
                                 "sans_demande_depuis": sans_demande_depuis}
    return limite, raison


def decider_relais(zones, memoire, now, journal, reel, blocage, reprise_manuelle=False):
    relais_memoire = as_dict(memoire.get("relais"))
    vannes_memoire = as_dict(memoire.get("vannes"))
    relais_prec = bool(relais_memoire.get("souhaite", False))
    duree_etat = minutes_depuis(relais_memoire.get("depuis"), now)
    if duree_etat is None:
        duree_etat = 1000000.0
    cycle_min = helper_float(CYCLE_MIN, 15.0)

    # En réel, une zone dont aucune tête ne répond ne compte pas : sinon le relais tournerait
    # pour elle sans fin en chauffant les autres zones déjà satisfaites.
    alimentable = {}
    injoignables = []
    for nom, zone in zones.items():
        alimentable[nom] = (not reel) or zone_tete_joignable(nom)
        if zone["chauffe"] and not alimentable[nom]:
            injoignables.append(nom)
    precedentes = memoire.get("zones_tete_injoignable")
    if not isinstance(precedentes, list):
        precedentes = []
    for nom in injoignables:
        if nom not in precedentes:
            journaliser(journal, now, nom, "TETE_INJOIGNABLE", "demande de chauffe ignorée : aucune tête ne répond")
            notifier("chauffage_tete_injoignable_" + nom, "Chauffage - tête thermostatique",
                     "Tête " + ZONES[nom]["libelle"] + " : ne répond plus (pile ?). La pièce ne peut pas chauffer ; "
                     "la chaudière ne tourne pas pour elle.")
    for nom in precedentes:
        if nom not in injoignables:
            effacer_notification("chauffage_tete_injoignable_" + nom)
    memoire["zones_tete_injoignable"] = injoignables

    demande = False
    for nom, zone in zones.items():
        if zone["chauffe"] and alimentable[nom]:
            demande = True
    # Petites pièces seules → chaudière seulement dans l'heure qui précède
    # le démarrage calculé d'une autre pièce, 60 min au plus. Leurs vannes restent ouvertes (pas de mouvement de
    # tête) : elles chauffent dès qu'une autre pièce demande la chaudière.
    # Commande « aucune » : pas de relais à retenir, la règle n'est pas appliquée.
    limite_petites, raison_petites = False, None
    if not AUCUNE:
        limite_petites, raison_petites = limiter_petites_pieces(zones, alimentable, memoire, now, relais_prec, journal)
    if limite_petites:
        demande = False

    # Relais arrêté depuis moins de VANNE_APRES_RELAIS_MIN : les vannes encore
    # ouvertes le restent (un déclenchement différé relance le cycle à l'échéance).
    apres_arret = (not relais_prec) and duree_etat < VANNE_APRES_RELAIS_MIN
    # Passage d'eau assuré par une vanne demandée et confirmée ouverte (en
    # simulation : ouverte depuis DELAI_VANNE_MIN).
    passage_assure = False
    for nom, zone in zones.items():
        precedent = as_dict(vannes_memoire.get(nom))
        if zone["chauffe"] and bool(precedent.get("ouverte", False)):
            if reel:
                if zone_confirme_ouverture(nom):
                    passage_assure = True
            else:
                ecoule = minutes_depuis(precedent.get("depuis"), now)
                if ecoule is not None and ecoule >= DELAI_VANNE_MIN:
                    passage_assure = True
    vannes = {}
    for nom, zone in zones.items():
        precedent = as_dict(vannes_memoire.get(nom))
        ouverte_prec = bool(precedent.get("ouverte", False))
        if zone["chauffe"] and alimentable[nom]:
            ouverte = True
        elif ouverte_prec and relais_prec:
            # Zone satisfaite pendant la marche :
            # fermée dès qu'une autre vanne assure le passage de l'eau ; sinon elle
            # reste ouverte jusqu'à l'arrêt du relais (circulateur protégé).
            ouverte = not passage_assure
        else:
            # Relais arrêté : les dernières vannes se ferment VANNE_APRES_RELAIS_MIN après.
            ouverte = ouverte_prec and apres_arret
        depuis = precedent.get("depuis")
        if ouverte != ouverte_prec or depuis is None:
            depuis = iso(now)
            if ouverte != ouverte_prec:
                journaliser(journal, now, nom, "VANNE_" + ("OUVERTURE" if ouverte else "FERMETURE"), "commande réelle" if reel else "simulation")
        vannes[nom] = {"ouverte": ouverte, "depuis": depuis}

    vanne_prete = False
    vanne_ouverte = False
    for nom, vanne in vannes.items():
        if vanne["ouverte"]:
            vanne_ouverte = True
            ecoule = minutes_depuis(vanne["depuis"], now)
            if zones[nom]["chauffe"] and ecoule is not None and ecoule >= DELAI_VANNE_MIN:
                # En réel, la tête doit confirmer son ouverture (hvac_action).
                if not reel or zone_confirme_ouverture(nom):
                    vanne_prete = True

    if relais_prec:
        if demande:
            relais, raison = True, ("Relais fermé à la main, gardé : demande de chauffe." if reprise_manuelle
                                    else "Demande de chauffe.")
        elif reprise_manuelle:
            # Relais fermé à la main sans besoin : rouvert sans attendre la durée minimale.
            relais, raison = False, "Relais fermé à la main sans demande de chauffe : rouvert."
        elif duree_etat < cycle_min:
            relais, raison = True, "Durée minimale de marche non atteinte."
        else:
            relais, raison = False, "Plus aucune demande."
    else:
        if not demande:
            relais, raison = False, "Aucune demande."
        elif duree_etat < cycle_min:
            relais, raison = False, "Durée minimale d'arrêt non atteinte."
        elif not vanne_prete:
            relais, raison = False, "Attente ouverture confirmée des vannes (" + str(DELAI_VANNE_MIN) + " min)."
        else:
            relais, raison = True, "Demande de chauffe, vannes ouvertes."

    if relais and not vanne_ouverte:
        relais, raison = False, "Sécurité : aucune vanne ouverte."
    if limite_petites and not relais:
        raison = raison_petites
    elif relais and raison_petites and not limite_petites and raison in ["Demande de chauffe.", "Demande de chauffe, vannes ouvertes."]:
        # Petites pièces seules, avant le démarrage d'une autre pièce.
        raison = raison[:-1] + " : " + raison_petites[0].lower() + raison_petites[1:]

    # Règle de sécurité : jamais de relais fermé par le régulateur sans
    # au moins une tête qui confirme son ouverture. Au démarrage, vanne_prete l'exige déjà ;
    # à la reprise d'un relais fermé à la main, on le vérifie ici.
    if reel and relais and reprise_manuelle:
        confirmee = False
        for nom, vanne in vannes.items():
            if vanne["ouverte"] and zone_confirme_ouverture(nom):
                confirmee = True
        if not confirmee:
            relais, raison = False, "Relais fermé à la main : aucune tête ne confirme son ouverture, rouvert."

    # Têtes refermées d'elles-mêmes pendant la marche (eau chaude au collecteur) :
    # le circulateur pousserait contre des vannes fermées. On coupe ; la relance
    # n'aura lieu qu'une fois une tête de nouveau confirmée ouverte.
    if reel and relais and relais_prec and duree_etat >= DELAI_VANNE_MIN and not AUCUNE:
        confirmee = False
        for nom, vanne in vannes.items():
            if vanne["ouverte"] and zone_confirme_ouverture(nom):
                confirmee = True
        if confirmee:
            memoire["tetes_fermees_depuis"] = None
        else:
            if memoire.get("tetes_fermees_depuis") is None:
                memoire["tetes_fermees_depuis"] = iso(now)
            fermees = minutes_depuis(memoire.get("tetes_fermees_depuis"), now)
            toutes_consigne = True
            for nom, vanne in vannes.items():
                if vanne["ouverte"] and not zone_role_consigne(nom):
                    toutes_consigne = False
            if fermees is not None and fermees >= TETES_FERMEES_MAX_MIN and toutes_consigne:
                # Rôle « consigne » : les têtes jugent leur consigne atteinte et se ferment d'elles-mêmes. Ce n'est pas
                # une anomalie (ni notification, ni coupure comptée) : il n'y a simplement plus de demande de chaleur.
                relais = False
                raison = "Plus aucune tête ne demande de chaleur."
                memoire["tetes_fermees_depuis"] = None
            elif fermees is not None and fermees >= TETES_FERMEES_MAX_MIN:
                relais = False
                raison = "Sécurité : aucune tête ne confirme son ouverture depuis " + str(int(fermees)) + " min."
                memoire["tetes_fermees_depuis"] = None
                memoire["coupures_tetes_fermees"] = int(memoire.get("coupures_tetes_fermees", 0)) + 1
                notifier("chauffage_tetes_fermees", "Chauffage - têtes refermées",
                         "Chaudière coupée : les têtes se sont refermées pendant la chauffe ("
                         + str(memoire["coupures_tetes_fermees"]) + " fois). Cause probable : eau trop chaude "
                         "au collecteur. Abaisse la température de départ de la chaudière (35 °C maximum "
                         "pour un plancher). La chauffe reprendra dès qu'une tête se rouvrira.")
    else:
        memoire["tetes_fermees_depuis"] = None

    if blocage is not None:
        relais, raison = False, blocage

    depuis = relais_memoire.get("depuis")
    if relais != relais_prec or depuis is None:
        depuis = iso(now)
        if relais != relais_prec:
            journaliser(journal, now, "chaudiere", "RELAIS_" + ("MARCHE" if relais else "ARRET"), raison)

    memoire["relais"] = {"souhaite": relais, "depuis": depuis}
    memoire["vannes"] = vannes
    return {"souhaite": relais, "depuis": depuis, "raison": raison}, vannes


def compter_temps_essais(memoire, now):
    """Marche du relais due aux seuls essais, cumulée : sert au budget des essais.
    À appeler avant compter_temps_relais (même horodatage de passage précédent)."""
    total = safe_float(memoire.get("temps_relais_essais_min")) or 0.0
    ecoule = minutes_depuis(memoire.get("derniere_execution"), now)
    if memoire.get("relais_pour_essais") and ecoule is not None and ecoule > 0:
        total += min(ecoule, ECART_MAX_EXECUTION_MIN)
    memoire["temps_relais_essais_min"] = round(total, 1)
    return total


def relais_pour_essais(zones, relais_souhaite, reel, precedent):
    """Relais en marche pour les seuls essais : aucune zone ne chauffe pour l'utilisateur, et un
    essai chauffe (ou le relais finit sa durée minimale après un essai)."""
    if not reel or not relais_souhaite:
        return False
    essai = False
    for zone in zones.values():
        if zone.get("chauffe"):
            if not zone.get("essai"):
                return False
            essai = True
    return essai or bool(precedent)


def compter_temps_relais(memoire, now):
    compteur = as_dict(memoire.get("temps_relais_min"))
    derniere = minutes_depuis(memoire.get("derniere_execution"), now)
    relais_prec = bool(as_dict(memoire.get("relais")).get("souhaite", False))
    # Commande « aucune » : heures de demande de chaleur, limitées à la marche du brûleur si le capteur est déclaré.
    if relais_prec and AUCUNE and MARCHE is not None and safe_state(MARCHE) != "on":
        relais_prec = False
    if relais_prec and derniere is not None and derniere > 0:
        jour = now.date().isoformat()
        compteur[jour] = round(safe_float(compteur.get(jour, 0.0)) + min(derniere, ECART_MAX_EXECUTION_MIN), 1)
    jours = sorted(compteur.keys())
    while len(jours) > JOURS_COMPTEUR:
        del compteur[jours.pop(0)]
    memoire["temps_relais_min"] = compteur
    memoire["derniere_execution"] = iso(now)
    return compteur


# ============================================================
# COMMANDES REELLES
# ============================================================

def appeler(domaine, action, **donnees):
    try:
        service.call(domaine, action, **donnees)
        return True
    except Exception as error:
        log.error("[REGULATEUR] %s.%s impossible (%s) : %s", domaine, action, donnees.get("entity_id"), error)
        return False


def commander_tete(tete, ouverte, complete=False):
    """Envoie ce qui diffère de ce qu'affiche HA ; complete=True : toute la commande (décalage, mode, consigne),
    quoi qu'affiche HA, qui peut montrer une valeur que la tête n'a pas reçue ou a perdue (contrôle du pilotage)."""
    envoyees = []
    decalage = DECALAGES.get(tete)
    # Fiche : tetes.decalage vide (None) = aucune commande de décalage.
    valeur_decalage = safe_float(safe_state(decalage)) if decalage is not None and DECALAGE_TETE is not None else None
    if valeur_decalage is not None and (complete or valeur_decalage != DECALAGE_TETE):
        if appeler("number", "set_value", entity_id=decalage, value=DECALAGE_TETE):
            envoyees.append("décalage " + str(DECALAGE_TETE))
    if complete or safe_state(tete) != "heat":
        if appeler("climate", "set_hvac_mode", entity_id=tete, hvac_mode="heat"):
            envoyees.append("mode heat")
    consigne = CONSIGNE_OUVERTURE if ouverte else CONSIGNE_FERMETURE
    if complete or safe_float(safe_attr(tete).get("temperature")) != consigne:
        if appeler("climate", "set_temperature", entity_id=tete, temperature=consigne):
            envoyees.append("consigne " + str(consigne))
    return envoyees


def commander_tete_consigne(tete, consigne, complete=False):
    """Tête de rôle « consigne » : mode chauffage et consigne calculée (jamais de décalage local). Envoie ce qui diffère
    de ce qu'affiche HA ; complete=True : toute la commande, quoi qu'affiche HA."""
    envoyees = []
    if complete or safe_state(tete) != "heat":
        if appeler("climate", "set_hvac_mode", entity_id=tete, hvac_mode="heat"):
            envoyees.append("mode heat")
    relue = safe_float(safe_attr(tete).get("temperature"))
    if complete or relue is None or abs(relue - consigne) > 0.05:
        if appeler("climate", "set_temperature", entity_id=tete, temperature=consigne):
            envoyees.append("consigne " + str(consigne))
    return envoyees


def envoyer_eco_aux_tetes(journal, now):
    """Commande « aucune », sortie du pilotage réel : chaque tête reçoit la consigne Éco de l'utilisateur, une fois."""
    eco = temperature_mode("ECO")
    if eco is None:
        return
    for nom in ZONES:
        for tete in ZONES[nom]["tetes"]:
            appeler("climate", "set_temperature", entity_id=tete, temperature=eco)
    journaliser(journal, now, "regulateur", "TETES_ECO", "sortie du pilotage réel : consigne Éco " + str(eco) + " °C envoyée aux têtes")


def renouveler_minuterie(memoire):
    """Renvoie la commande « On With Timed Off » (relance le compte à rebours du relais). Sans effet si l'option est
    désactivée. L'échec est journalisé par `appeler` ; le prochain passage réessaie. Retourne True si la commande est partie."""
    if not MINUTERIE_ACTIVE:
        return False
    envoyee = appeler("zha", "issue_zigbee_cluster_command", ieee=MINUTERIE_INTERNE["ieee"], endpoint_id=1, cluster_id=6,
                      cluster_type="in", command=66, command_type="server",
                      params={"on_off_control": 1, "on_time": MINUTERIE_DIXIEMES_S, "off_wait_time": 0})
    suivi = as_dict(memoire.get("minuterie_interne"))
    if envoyee:
        suivi["renouvelee"] = iso(now_local())
        suivi["erreurs_de_suite"] = 0
    else:
        suivi["erreurs_de_suite"] = int(suivi.get("erreurs_de_suite") or 0) + 1
    memoire["minuterie_interne"] = suivi
    return envoyee


def minuterie_echue(memoire, souhaite_avant, reel, now):
    """Le relais s'est ouvert seul alors que la marche était voulue : le compte à rebours est arrivé à son terme (un
    renvoi n'a pas eu lieu depuis au moins `minutes`). Vrai seulement dans ce cas : un relais ouvert plus tôt l'a été
    par autre chose."""
    if not MINUTERIE_ACTIVE or not reel or not souhaite_avant or safe_state(RELAIS) != "off" or commande_recente(now):
        return False
    depuis = minutes_depuis(as_dict(memoire.get("minuterie_interne")).get("renouvelee"), now)
    return depuis is not None and depuis * 60.0 >= MINUTERIE_MINUTES * 60.0 - MINUTERIE_TOLERANCE_S


def commander_relais(souhaite, memoire=None):
    attendu = "on" if souhaite else "off"
    if memoire is None:
        memoire = {}
    if safe_state(RELAIS) == attendu:
        if souhaite and MINUTERIE_ACTIVE:
            # Relais déjà fermé et voulu fermé : le renvoi relance le compte à rebours (cadence du régulateur).
            renouveler_minuterie(memoire)
        return False
    DERNIERE_COMMANDE_RELAIS["etat"] = attendu
    DERNIERE_COMMANDE_RELAIS["moment"] = now_local()
    envoye = appeler("switch", "turn_on" if souhaite else "turn_off", entity_id=RELAIS)
    if envoye and souhaite and MINUTERIE_ACTIVE:
        # Mise en marche : minuterie armée aussitôt après le « on ».
        renouveler_minuterie(memoire)
    return envoye


def commande_recente(now):
    moment = DERNIERE_COMMANDE_RELAIS.get("moment")
    if moment is None:
        return False
    try:
        return (now - moment).total_seconds() < COMMANDE_RECENTE_S
    except Exception:
        return False


def suivre_relais_manuel(memoire, souhaite_avant, now, journal):
    """Relais fermé sans commande du régulateur. Retourne :
    None (rien), "fenetre" (relais laissé à la main, têtes de la pièce de sécurité ouvertes),
    "reprise" (fin de la fenêtre, relais toujours fermé), "apres" (relais rouvert, têtes
    encore ouvertes VANNE_APRES_RELAIS_MIN), "fin" (têtes à refermer, prise en main terminée).
    """
    etat = safe_state(RELAIS)
    manuel = memoire.get("relais_manuel")
    if not isinstance(manuel, dict):
        if etat == "on" and not souhaite_avant and not commande_recente(now):
            manuel = {"debut": iso(now), "coupe": None}
            memoire["relais_manuel"] = manuel
            journaliser(journal, now, "chaudiere", "RELAIS_FERME_HORS_PILOTAGE",
                        "têtes de " + TEXTE_SECURITE + " ouvertes ; reprise par le régulateur dans " + str(RELAIS_MANUEL_MIN) + " min")
            notifier("chauffage_relais_hors_pilotage", "Chauffage - relais fermé à la main",
                     "Le relais chaudière a été fermé sans commande du régulateur. Têtes de " + TEXTE_SECURITE + " ouvertes ; "
                     "le régulateur le reprend dans " + str(RELAIS_MANUEL_MIN) + " min.")
        else:
            return None
    if manuel.get("coupe") is None:
        if etat != "on":
            manuel["coupe"] = iso(now)
        else:
            ecoule = minutes_depuis(manuel.get("debut"), now)
            if ecoule is not None and ecoule < RELAIS_MANUEL_MIN:
                return "fenetre"
            return "reprise"
    coupe = minutes_depuis(manuel.get("coupe"), now)
    if coupe is not None and coupe < VANNE_APRES_RELAIS_MIN:
        return "apres"
    memoire["relais_manuel"] = None
    effacer_notification("chauffage_relais_hors_pilotage")
    journaliser(journal, now, "chaudiere", "RELAIS_MANUEL_TERMINE", "relais ouvert, têtes de " + TEXTE_SECURITE + " rendues au pilotage")
    return "fin"


def suivre_relais_simulation(memoire, quitte_reel, souhaite_avant, now, journal):
    """Pilotage réel éteint : le relais appartient à un autre chauffage, aucune commande ne part (ni relais, ni têtes).
    Un relais allumé alors que le calcul ne demande rien est seulement signalé. Seule exception : à la sortie du
    pilotage, l'arrêt du relais, renvoyé tant qu'il n'est pas constaté (RELAIS_SORTIE_MAX_MIN au plus), pour ne pas
    laisser la chaudière forcée si la commande s'est perdue."""
    if memoire.get("relais_manuel") is not None:
        memoire["relais_manuel"] = None
        effacer_notification("chauffage_relais_hors_pilotage")
    if quitte_reel:
        memoire["relais_sortie"] = iso(now)
    etat = safe_state(RELAIS)
    if memoire.get("relais_sortie") is not None:
        ecoule = minutes_depuis(memoire.get("relais_sortie"), now)
        if etat != "off" and ecoule is not None and ecoule <= RELAIS_SORTIE_MAX_MIN:
            if commander_relais(False):
                journaliser(journal, now, "chaudiere", "RELAIS_ARRET_SECURITE", "sortie du pilotage réel")
            return
        memoire["relais_sortie"] = None
    if etat == "on" and not souhaite_avant:
        if not memoire.get("relais_autre_signale"):
            memoire["relais_autre_signale"] = True
            journaliser(journal, now, "chaudiere", "RELAIS_FERME_HORS_PILOTAGE", "pilotage réel éteint : aucune commande")
            notifier("chauffage_relais_hors_pilotage", "Chauffage - relais allumé par un autre chauffage",
                     "Le relais de la chaudière est allumé, mais pas par Redoux. Le pilotage réel est éteint : "
                     "Redoux n'envoie aucune commande.")
    elif etat != "on":
        oublier_relais_autre(memoire)


def oublier_relais_autre(memoire):
    if memoire.get("relais_autre_signale"):
        memoire["relais_autre_signale"] = False
        effacer_notification("chauffage_relais_hors_pilotage")


def message_relais(attendu, etat, ecart, now):
    """Texte de la notification « relais sans réponse », avec ce que HA peut constater : le relais communique-t-il,
    les thermomètres (Zigbee aussi) répondent-ils."""
    mots = {"on": "en marche", "off": "à l'arrêt"}
    texte = "Le relais de la chaudière devait être " + mots.get(attendu, str(attendu)) + " depuis " + str(int(ecart)) + " min"
    if etat in ["on", "off"]:
        return (texte + ", mais il répond et reste " + mots.get(etat, str(etat)) + ". Il a peut-être été actionné à la main, "
                "ou la commande s'est perdue. Le chauffage le surveille et efface ce message dès qu'il suit la commande.")
    texte += ", mais il ne communique plus avec Home Assistant."
    repondent = 0
    for nom in ZONES:
        if sonde_recente(ZONES[nom]["sonde"], 60, now) is not None:
            repondent += 1
    if repondent == 0:
        texte += " Aucun thermomètre ne répond non plus depuis 1 h : la panne vient de la clé Zigbee ou de Home Assistant, pas du relais."
    else:
        texte += " Les thermomètres répondent (" + str(repondent) + " sur " + str(len(ZONES)) + ") : vérifier que le relais est alimenté (chaudière sous tension)."
    return texte


def surveiller_relais(memoire, souhaite, reel, manuel, now, journal):
    """Le relais suit-il la commande du régulateur ? (sauf pendant une prise en main manuelle)"""
    etat = safe_state(RELAIS)
    if "relais_hors_pilotage_depuis" in memoire:
        del memoire["relais_hors_pilotage_depuis"]
    if reel and manuel is None:
        attendu = "on" if souhaite else "off"
        if etat != attendu:
            if memoire.get("relais_ecart_depuis") is None:
                memoire["relais_ecart_depuis"] = iso(now)
            ecart = minutes_depuis(memoire.get("relais_ecart_depuis"), now)
            if ecart is not None and ecart >= RELAIS_SANS_REPONSE_MIN and not memoire.get("relais_ecart_signale"):
                memoire["relais_ecart_signale"] = True
                detail = "commandé " + attendu + " mais rapporte " + str(etat) + " depuis " + str(int(ecart)) + " min"
                journaliser(journal, now, "chaudiere", "RELAIS_SANS_REPONSE", detail)
                notifier("chauffage_relais", "Chauffage - relais chaudière", message_relais(attendu, etat, ecart, now))
        else:
            if memoire.get("relais_ecart_signale"):
                journaliser(journal, now, "chaudiere", "RELAIS_REPOND", "état conforme : " + attendu)
                effacer_notification("chauffage_relais")
            memoire["relais_ecart_depuis"] = None
            memoire["relais_ecart_signale"] = False
        return
    # Hors pilotage réel, ou relais à la main : la prise en main (suivre_relais_manuel) s'en charge.
    memoire["relais_ecart_depuis"] = None
    memoire["relais_ecart_signale"] = False


def heure_lisible(valeur, now):
    moment = parse_time(valeur)
    if moment is None:
        return "?"
    try:
        if moment.date() == now.date():
            return moment.strftime("%H:%M")
        return moment.strftime("le %d/%m à %H:%M")
    except Exception:
        return "?"


def libelle_tete(tete):
    return "Tête " + str(as_dict(TETES.get(tete)).get("libelle", tete))


def notification_tete(tete):
    # Une notification par tête (pièce à plusieurs têtes) ; mêmes identifiants qu'avant pour les zones à une tête.
    cle = str(as_dict(TETES.get(tete)).get("pile", tete))
    if cle.startswith("tete_"):
        cle = cle[5:]
    return "chauffage_tete_" + cle


def texte_pile_tete(tete):
    """État de la pile selon le suivi des piles (piles.py), seulement s'il explique la panne."""
    cle = as_dict(TETES.get(tete)).get("pile")
    appareil = as_dict(as_dict(safe_attr(PILES).get("appareils")).get(cle))
    if appareil.get("depasse") or appareil.get("statut") == "critique":
        return " Sa pile est au-delà de sa durée mesurée : à changer au plus vite."
    return ""


def piloter_tete(tete, nom, vanne, suivi, now, journal, pile_changee=False, consigne=None):
    """Contrôle du pilotage d'une tête, en réel : commande, puis vérification de ce que la tête rapporte
    (hvac_action). Une tête qui ne suit pas reçoit la commande complète (un renvoi par passage, puis toutes les
    TETE_RENVOI_ESPACE_MIN) ; l'utilisateur est prévenu après TETE_RENVOIS_AVANT_ALERTE renvois sans effet. Commande
    complète aussi au retour d'une tête indisponible et après l'appui sur son bouton de pile.
    Rôle « consigne » (`consigne` donnée) : la commande est le mode chauffage et la consigne calculée ; la tête « suit »
    quand la consigne relue est la consigne envoyée (même mécanique que la confirmation « aucune »).
    Retourne True si la tête est signalée (ne suit pas malgré les renvois)."""
    ouverte = vanne["ouverte"]
    role_consigne = consigne is not None
    if role_consigne:
        attendu = "consigne " + str(consigne)
    else:
        attendu = "ouverte" if ouverte else "fermee"
    info = as_dict(suivi.get(tete))
    if info.get("attendu") != attendu:
        # Nouvelle commande : nouvel épisode ; la tête a TETE_CONFIRMATION_MIN pour la confirmer.
        if info.get("signale"):
            effacer_notification(notification_tete(tete))
        depuis_episode = iso(now) if role_consigne else vanne["depuis"]
        info = {"attendu": attendu, "depuis": depuis_episode, "ecart_depuis": None, "renvois": 0,
                "dernier_renvoi": None, "signale": False, "joignable": info.get("joignable"),
                "renvoi_pile": info.get("renvoi_pile"), "renvois_pile": info.get("renvois_pile", 0)}
    if pile_changee:
        info["renvoi_pile"] = iso(now)
        info["renvois_pile"] = 0
    joignable = tete_joignable(tete)
    revenue = joignable and info.get("joignable") is False
    info["joignable"] = joignable
    attente_pile = minutes_depuis(info.get("renvoi_pile"), now)
    if attente_pile is not None and attente_pile > TETE_RENVOI_PILE_MAX_MIN:
        info["renvoi_pile"] = None
        attente_pile = None
    if not joignable:
        # Tête éteinte : rien ne lui parvient. Sa zone ne demande plus la chaudière (zone_tete_joignable) ;
        # la commande complète lui sera renvoyée à son retour.
        info["ecart_depuis"] = None
        info["renvois"] = 0
        info["dernier_renvoi"] = None
        suivi[tete] = info
        return False

    complete = False
    motifs = []
    if revenue:
        complete = True
        motifs.append("tête revenue")
    if attente_pile is not None:
        # Pile changée : la tête a pu revenir à ses réglages d'usine sans que HA le montre. Deux envois
        # complets, à un passage d'intervalle (la tête peut finir de redémarrer).
        dernier_pile = minutes_depuis(info.get("dernier_renvoi_pile"), now)
        if int(info.get("renvois_pile") or 0) == 0 or dernier_pile is None or dernier_pile >= TETE_RENVOI_MIN - 1:
            complete = True
            motifs.append("pile changée")
            info["renvois_pile"] = int(info.get("renvois_pile") or 0) + 1
            info["dernier_renvoi_pile"] = iso(now)
            if info["renvois_pile"] >= 2:
                info["renvoi_pile"] = None

    if role_consigne:
        suit = consigne_relue_egale(tete, consigne)
    elif CONFIRMATION_TETES == "aucune":
        # Aucune confirmation par la tête : « suit » = consigne relue égale à la consigne envoyée.
        suit = consigne_acceptee(tete, ouverte)
    else:
        suit = tete_confirme_ouverture(tete) == ouverte
    ecoule = minutes_depuis(info.get("depuis"), now)
    if suit:
        renvois = int(info.get("renvois") or 0)
        if info.get("ecart_depuis") is not None and (renvois > 0 or info.get("signale")):
            journaliser(journal, now, nom, "TETE_SUIT", libelle_tete(tete) + " : suit de nouveau sa commande après "
                        + str(renvois) + " renvoi(s)")
        if info.get("signale"):
            effacer_notification(notification_tete(tete))
        info["ecart_depuis"] = None
        info["renvois"] = 0
        info["dernier_renvoi"] = None
        info["signale"] = False
    elif ecoule is not None and ecoule >= TETE_CONFIRMATION_MIN:
        if info.get("ecart_depuis") is None:
            info["ecart_depuis"] = iso(now)
        renvois = int(info.get("renvois") or 0)
        dernier = minutes_depuis(info.get("dernier_renvoi"), now)
        if role_consigne:
            detail = (libelle_tete(tete) + " : consigne " + str(consigne) + " °C envoyée depuis "
                      + heure_lisible(info.get("depuis"), now) + ", consigne relue " + str(safe_attr(tete).get("temperature")))
        elif CONFIRMATION_TETES == "aucune":
            detail = (libelle_tete(tete) + " : commandée " + ("ouverte" if ouverte else "fermée") + " depuis "
                      + heure_lisible(info.get("depuis"), now) + ", consigne relue " + str(safe_attr(tete).get("temperature")))
        else:
            detail = (libelle_tete(tete) + " : commandée " + ("ouverte" if ouverte else "fermée") + " depuis "
                      + heure_lisible(info.get("depuis"), now) + ", rapporte " + ("repos" if ouverte else "chauffe"))
        if (renvois >= TETE_RENVOIS_AVANT_ALERTE and not info.get("signale")
                and dernier is not None and dernier >= TETE_RENVOI_MIN - 1):
            info["signale"] = True
            journaliser(journal, now, nom, "TETE_NE_SUIT_PAS", detail + " malgré " + str(renvois) + " renvois")
            piece = ZONES[nom]["libelle"]
            if role_consigne:
                message = (libelle_tete(tete) + " : la consigne de " + str(consigne) + " °C n'est pas prise en compte depuis "
                           + heure_lisible(info.get("depuis"), now) + " malgré " + str(renvois) + " renvois (consigne relue : "
                           + str(safe_attr(tete).get("temperature")) + "). Le chauffage réessaie toutes les "
                           + str(TETE_RENVOI_ESPACE_MIN) + " min. Si cela dure : appuyer sur une touche de la tête.")
            elif CONFIRMATION_TETES == "aucune":
                message = (libelle_tete(tete) + " : la consigne " + ("d'ouverture" if ouverte else "de fermeture")
                           + " n'est pas prise en compte depuis " + heure_lisible(info.get("depuis"), now)
                           + " malgré " + str(renvois) + " renvois (consigne relue : "
                           + str(safe_attr(tete).get("temperature")) + "). Le chauffage réessaie toutes les "
                           + str(TETE_RENVOI_ESPACE_MIN) + " min. Si cela dure : appuyer sur une touche de la tête.")
            elif ouverte:
                message = (libelle_tete(tete) + " : commandée ouverte depuis " + heure_lisible(info.get("depuis"), now)
                           + ", elle reste fermée malgré " + str(renvois) + " renvois de la commande : la " + piece
                           + " ne reçoit pas d'eau chaude. Le chauffage réessaie toutes les "
                           + str(TETE_RENVOI_ESPACE_MIN) + " min. Si elle reste fermée : appuyer sur une touche de la"
                           " tête.")
            else:
                message = (libelle_tete(tete) + " : commandée fermée depuis " + heure_lisible(info.get("depuis"), now)
                           + ", elle reste ouverte malgré " + str(renvois) + " renvois de la commande : la " + piece
                           + " peut recevoir de l'eau chaude sans en avoir besoin. Le chauffage réessaie toutes les "
                           + str(TETE_RENVOI_ESPACE_MIN) + " min.")
            notifier(notification_tete(tete), "Chauffage - tête thermostatique", message + texte_pile_tete(tete))
        attente = TETE_RENVOI_MIN if renvois < TETE_RENVOIS_RAPPROCHES else TETE_RENVOI_ESPACE_MIN
        if dernier is None or dernier >= attente - 1:
            complete = True
            motifs.append("renvoi " + str(renvois + 1) + " : ne suit pas")
            info["renvois"] = renvois + 1
            info["dernier_renvoi"] = iso(now)
            if renvois == 0:
                journaliser(journal, now, nom, "TETE_COMMANDE_RENVOYEE", detail + " : commande complète renvoyée")

    if role_consigne:
        envoyees = commander_tete_consigne(tete, consigne, complete)
    else:
        envoyees = commander_tete(tete, ouverte, complete)
    if envoyees:
        log.info("[REGULATEUR] REEL | %s | %s%s", tete, ", ".join(envoyees),
                 (" (" + ", ".join(motifs) + ")") if motifs else "")
    if "tête revenue" in motifs or "pile changée" in motifs:
        cause = "tête revenue" if "tête revenue" in motifs else "pile changée"
        journaliser(journal, now, nom, "TETE_COMMANDE_RENVOYEE", libelle_tete(tete) + " : " + cause
                    + ", commande complète renvoyée")
    suivi[tete] = info
    return bool(info.get("signale"))


def etat_eau(nom, vanne, memoire_zone, now, precedente_execution):
    """Eau chaude vers la zone d'après ce que rapportent ses têtes, et non d'après la commande (contrôle du pilotage) : vanne commandée ouverte → « confirmee » (une tête chauffe), « en_attente » (commande de moins de
    TETE_CONFIRMATION_MIN), « non_confirmee » (rôle consigne : « satisfaite », la tête s'est coupée d'elle-même) ; commandée fermée → « fermee » ou « non_fermee » (une tête chauffe
    encore). Mémorise le début de l'eau confirmée (eau_depuis), pour l'apprentissage."""
    confirme = zone_confirme_ouverture(nom)
    ecoule = minutes_depuis(vanne["depuis"], now)
    recente = ecoule is not None and ecoule < TETE_CONFIRMATION_MIN
    if not vanne["ouverte"]:
        memoire_zone["eau_depuis"] = None
        return "non_fermee" if (confirme and not recente) else "fermee"
    if not confirme:
        memoire_zone["eau_depuis"] = None
        if recente:
            return "en_attente"
        # Rôle « consigne » : une tête qui juge sa consigne atteinte se coupe d'elle-même ; ce n'est pas une tête douteuse.
        return "satisfaite" if zone_role_consigne(nom) else "non_confirmee"
    if AUCUNE and MARCHE is not None and safe_state(MARCHE) != "on":
        # Chaudière autonome dont la marche est connue : sans brûleur en marche, l'eau n'est pas chaude.
        memoire_zone["eau_depuis"] = None
        return "en_attente"
    if memoire_zone.get("eau_depuis") is None:
        debut = vanne["depuis"]
        precedente = parse_time(precedente_execution)
        ouverture = parse_time(vanne["depuis"])
        if "eau_depuis" in memoire_zone and precedente is not None and ouverture is not None and precedente > ouverture:
            # Confirmation tardive (la tête n'avait pas confirmé au passage précédent) : au plus tôt ce passage-là ;
            # l'heure du dernier message de la tête (sa confirmation) la précise.
            moment = None
            for tete in ZONES[nom]["tetes"]:
                if tete_confirme_ouverture(tete):
                    try:
                        maj = getattr(state.get(tete), "last_updated", None)
                    except Exception:
                        maj = None
                    try:
                        if maj is not None and precedente < maj <= now and (moment is None or maj < moment):
                            moment = maj
                    except Exception:
                        pass
            debut = iso(moment if moment is not None else precedente)
        # Sinon : premier contrôle depuis la commande (les têtes confirment en 5 à 10 s), ou première exécution.
        memoire_zone["eau_depuis"] = debut
    return "confirmee"


# ============================================================
# CYCLE PRINCIPAL
# ============================================================

def sonde_recente(entity_id, age_max_min, now):
    try:
        valeur = state.get(entity_id)
        maj = getattr(valeur, "last_updated", None)
    except Exception:
        return None
    if safe_float(valeur) is None or maj is None:
        return None
    try:
        if (now - maj).total_seconds() / 60.0 > age_max_min:
            return None
    except Exception:
        return None
    return safe_float(valeur)


def message_sonde_muette():
    """Texte de la notification « sonde extérieure muette » : le signal radio et la pile, lus dans le suivi des
    piles (piles.py), avec des repères pour les juger. Les capteurs de signal de ZHA sont indisponibles quand
    la sonde se tait : on donne donc le signal moyen mesuré depuis la pose."""
    texte = "La sonde extérieure ne répond plus : le chauffage utilise la météo."
    appareils = as_dict(safe_attr(PILES).get("appareils"))
    ext = as_dict(appareils.get(PILES_SONDE_EXTERIEURE))
    rssi = safe_float(ext.get("rssi"))
    if rssi is None:
        return texte + " Détails sur la page Piles du tableau de bord."
    bas = None
    haut = None
    for cle in PILES_THERMOMETRES_INTERIEURS:
        r = safe_float(as_dict(appareils.get(cle)).get("rssi"))
        if r is None:
            continue
        if bas is None or r < bas:
            bas = r
        if haut is None or r > haut:
            haut = r
    texte += " Signal radio moyen : " + str(int(round(rssi))) + " dBm (" + str(ext.get("signal") or "?") + ")"
    if bas is not None:
        texte += ", contre " + str(int(round(bas))) + " à " + str(int(round(haut))) + " dBm pour les thermomètres intérieurs"
    texte += ". Repères : bon au-dessus de " + str(int(SIGNAL_BON)) + " dBm, faible en dessous de " + str(int(SIGNAL_FAIBLE)) + \
        ", liaison fragile en dessous de " + str(int(SIGNAL_FRAGILE)) + "."
    if rssi < SIGNAL_FAIBLE:
        texte += " Signal faible : l'éloigner du métal ou la rapprocher de la clé Zigbee."
    else:
        texte += " Signal suffisant : la pile est la cause la plus probable."
    if ext.get("pose_affichage"):
        texte += " Pile posée le " + str(ext.get("pose_affichage"))
        usure = safe_float(ext.get("usure_pct"))
        if usure is not None:
            texte += ", usure estimée " + str(int(round(usure))) + " %"
        texte += "."
    return texte


def temperature_exterieure(now, journal=None, memoire=None, ecartee=False):
    meteo = safe_float(safe_attr(METEO).get("temperature"))
    sonde = None
    if SONDE_EXTERIEURE is not None and SONDE_EXTERIEURE_FIABLE and not ecartee:
        sonde = sonde_recente(SONDE_EXTERIEURE, SONDE_EXTERIEURE_AGE_MAX_MIN, now)
    # Changement de piles de la sonde extérieure : mise de côté, Météo-France prend le relais, sans l'alerte « muette ».
    if memoire is not None and not ecartee and SONDE_EXTERIEURE is not None:
        # Une sonde extérieure muette dégrade le modèle sans rien casser :
        # on prévient une seule fois, et on efface dès son retour.
        absente = sonde is None
        if absente != bool(memoire.get("sonde_exterieure_absente", False)):
            memoire["sonde_exterieure_absente"] = absente
            if absente:
                if journal is not None:
                    journaliser(journal, now, "exterieur", "SONDE_EXTERIEURE_MUETTE", "repli sur Météo-France")
                notifier("chauffage_sonde_ext_muette", "Chauffage - sonde extérieure", message_sonde_muette())
            else:
                effacer_notification("chauffage_sonde_ext_muette")

    if sonde is not None:
        ecart = abs(sonde - meteo) if meteo is not None else 0.0
        aberrante = ecart > SONDE_EXTERIEURE_ECART_MAX
        alerte = ecart > SONDE_EXTERIEURE_ECART_ALERTE
        if memoire is not None and alerte != bool(memoire.get("sonde_exterieure_aberrante", False)):
            memoire["sonde_exterieure_aberrante"] = alerte
            if alerte:
                detail = "sonde " + str(sonde) + " °C contre " + str(meteo) + " °C prévus : la météo est utilisée"
                if journal is not None:
                    journaliser(journal, now, "exterieur", "SONDE_EXTERIEURE_ABERRANTE", detail)
                notifier("chauffage_sonde_exterieure", "Chauffage - sonde extérieure",
                         "Écart anormal avec la météo (" + detail + "). Vérifiez son emplacement et sa pile.")
            else:
                effacer_notification("chauffage_sonde_exterieure")
        if not aberrante:
            return sonde, "sonde_exterieure"
    if meteo is not None:
        return meteo, "meteo_france"
    return None, "indisponible"


def lecture_sonde(entite, now):
    """Valeur de la sonde et heure du dernier relevé, None si muette ou indisponible."""
    try:
        valeur = state.get(entite)
    except Exception:
        return None, None
    mesure = safe_float(valeur)
    if mesure is None:
        return None, None
    moment = getattr(valeur, "last_reported", None) or getattr(valeur, "last_updated", None)
    if moment is None:
        return mesure, now
    try:
        if (now - moment).total_seconds() / 60.0 > SONDE_MUETTE_MIN:
            return None, moment
    except Exception:
        return mesure, now
    return mesure, moment


def periodes_piles(now):
    """Changements de piles en cours : ({zone: {"appareil", "appui"}}, sonde extérieure mise de côté ?).

    Instant T = valeur du bouton (heure du dernier appui). Période : T - PILES_AVANT_MIN à T + PILES_APRES_MIN.
    Un appui sur « annuler » après T annule le changement s'il est le dernier de tous les boutons (c'est ce que
    piles.py annule)."""
    boutons = {}
    for bouton, zone in PILES_BOUTONS_THERMOMETRES.items():
        boutons[bouton] = {"zone": zone, "appareil": ZONES[zone]["sonde_libelle"]}
    for tete, config in TETES.items():
        zone_tete = None
        for nom, zone in ZONES.items():
            if tete in zone["tetes"]:
                zone_tete = nom
        boutons[config["bouton"]] = {"zone": zone_tete, "appareil": "Tête " + config["libelle"]}
    boutons[PILES_BOUTON_EXTERIEUR] = {"zone": None, "appareil": "Thermomètre extérieur"}
    appuis = {}
    dernier = None
    for bouton in boutons:
        appui = parse_time(safe_state(bouton))
        if appui is None:
            continue
        try:
            appui = appui.astimezone(now.tzinfo)
        except Exception:
            pass
        appuis[bouton] = appui
        if dernier is None or appui > dernier:
            dernier = appui
    annule = parse_time(safe_state(PILES_BOUTON_ANNULER))
    zones = {}
    exterieur = False
    for bouton, appui in appuis.items():
        if now < appui - timedelta(minutes=PILES_AVANT_MIN) or now > appui + timedelta(minutes=PILES_APRES_MIN):
            continue
        if annule is not None and annule > appui and appui == dernier:
            continue
        zone = boutons[bouton]["zone"]
        if zone is None:
            if bouton == PILES_BOUTON_EXTERIEUR:
                exterieur = True
            continue
        precedent = zones.get(zone)
        if precedent is None or appui > precedent["appui"]:
            zones[zone] = {"appareil": boutons[bouton]["appareil"], "appui": appui}
    return zones, exterieur


def memoires_zones_sures(memoire_zones, nom):
    if not isinstance(memoire_zones.get(nom), dict):
        memoire_zones[nom] = {}
    return memoire_zones[nom]


def retirer_mesures_depuis(memoire_zone, debut):
    """Retire de la mémoire du régulateur les relevés pris depuis `debut` (mesures fiables et historique de la
    détection de fenêtre) : rétroactif pour les PILES_AVANT_MIN minutes avant l'appui."""
    for cle in ["fiables", "historique"]:
        gardes = []
        for item in memoire_zone.get(cle) or []:
            if not isinstance(item, list) or len(item) != 2:
                continue
            moment = parse_time(item[0])
            if moment is not None and moment < debut:
                gardes.append(item)
        memoire_zone[cle] = gardes
    depuis = parse_time(memoire_zone.get("fenetre_depuis"))
    if memoire_zone.get("fenetre") in ["suspecte", "ouverte"] and depuis is not None and depuis >= debut:
        # Fenêtre soupçonnée à cause des relevés retirés : elle ne compte plus.
        memoire_zone["fenetre"] = "non"
        memoire_zone["fenetre_depuis"] = None
    derniere = None
    for item in memoire_zone.get("fiables") or []:
        derniere = item
    if derniere is not None:
        memoire_zone["derniere_temperature"] = safe_float(derniere[1])
        memoire_zone["derniere_temperature_horodatage"] = derniere[0]
    else:
        memoire_zone["derniere_temperature"] = None
        memoire_zone["derniere_temperature_horodatage"] = None
    return derniere


def noter_fiable(memoire_zone, moment, valeur, now):
    """Mesure retenue pour la régulation : gardée FIABLES_MEMOIRE_MIN minutes (un seul relevé par instant)."""
    limite = now - timedelta(minutes=FIABLES_MEMOIRE_MIN)
    gardes = []
    for item in memoire_zone.get("fiables") or []:
        if not isinstance(item, list) or len(item) != 2:
            continue
        horodatage = parse_time(item[0])
        if horodatage is not None and horodatage >= limite and item[0] != iso(moment):
            gardes.append(item)
    gardes.append([iso(moment), round(valeur, 2)])
    memoire_zone["fiables"] = gardes


def filtrer_mesure(nom, config, memoire_zone, now, journal, piles, douche):
    """Mesure de la pièce utilisable par la régulation, ou raison de la mettre de côté.

    Retourne {"raison": None | "piles" | "variation_brusque", "brute", "validee", "depuis"}.
    La douche (salle de bain) garde son mécanisme : aucune autre mise de côté pendant qu'elle dure."""
    mesure, moment = lecture_sonde(config["sonde"], now)
    resultat = {"raison": None, "brute": mesure, "validee": safe_float(memoire_zone.get("mesure_validee")), "depuis": None}
    appui_memorise = parse_time(memoire_zone.get("piles_appui"))

    if piles is not None:
        appui = piles["appui"]
        debut = appui - timedelta(minutes=PILES_AVANT_MIN)
        if appui_memorise is None or appui_memorise != appui:
            memoire_zone["piles_appui"] = iso(appui)
            derniere = retirer_mesures_depuis(memoire_zone, debut)
            memoire_zone["saut"] = None
            memoire_zone["brute_precedente"] = None
            memoire_zone["mesure_validee"] = safe_float(derniere[1]) if derniere is not None else None
            journaliser(journal, now, nom, "PILES", piles["appareil"] + " : températures de " + heure_lisible(iso(debut), now)
                        + " à " + heure_lisible(iso(appui + timedelta(minutes=PILES_APRES_MIN)), now)
                        + " mises de côté, dernière mesure fiable avant : "
                        + (str(derniere[1]) + " °C" if derniere is not None else "aucune"))
        resultat["raison"] = "piles"
        resultat["depuis"] = iso(debut)
        resultat["validee"] = safe_float(memoire_zone.get("mesure_validee"))
        return resultat
    if appui_memorise is not None:
        memoire_zone["piles_appui"] = None
        memoire_zone["brute_precedente"] = None
        fin = now >= appui_memorise + timedelta(minutes=PILES_APRES_MIN)
        journaliser(journal, now, nom, "PILES_TERMINEES" if fin else "PILES_ANNULEES",
                    "mesures de la pièce reprises" if fin else "changement annulé : mesures de la pièce reprises")

    if douche:
        # Salle de bain : la douche est traitée par son mécanisme ; l'attente d'un saut éventuel est abandonnée.
        memoire_zone["saut"] = None
        memoire_zone["brute_precedente"] = None
        return resultat
    if mesure is None:
        return resultat

    precedente = as_dict(memoire_zone.get("brute_precedente"))
    marque = iso(moment) if moment is not None else iso(now)
    nouveau = precedente.get("moment") != marque
    delai = minutes_depuis(precedente.get("moment"), moment if moment is not None else now) if nouveau else None
    memoire_zone["brute_precedente"] = {"valeur": mesure, "moment": marque}
    validee = safe_float(memoire_zone.get("mesure_validee"))
    saut = memoire_zone.get("saut")
    if isinstance(saut, dict):
        reference = safe_float(saut.get("reference"))
        ecart = mesure - reference if reference is not None else 0.0
        sens = safe_float(saut.get("sens")) or 1.0
        maintenu = (ecart >= SAUT_BRUSQUE_C) if sens > 0 else (ecart <= -SAUT_BRUSQUE_C)
        if maintenu:
            ecoule = minutes_depuis(saut.get("depuis"), now)
            if ecoule is not None and ecoule >= SAUT_CONFIRMATION_MIN:
                journaliser(journal, now, nom, "VARIATION_BRUSQUE_CONFIRMEE",
                            str(reference) + " -> " + str(mesure) + " °C maintenu " + str(int(round(ecoule))) + " min : mesure validée")
                memoire_zone["saut"] = None
                validee = None
            else:
                resultat["raison"] = "variation_brusque"
                resultat["depuis"] = saut.get("depuis")
                resultat["validee"] = validee
                return resultat
        else:
            journaliser(journal, now, nom, "VARIATION_BRUSQUE_IGNOREE",
                        str(reference) + " -> " + str(saut.get("premiere")) + " °C revenu à " + str(mesure) + " °C en moins de "
                        + str(SAUT_CONFIRMATION_MIN) + " min : écart ignoré")
            memoire_zone["saut"] = None
    if validee is not None and delai is not None and delai < SAUT_DELAI_MAX_MIN and abs(mesure - validee) >= SAUT_BRUSQUE_C:
        memoire_zone["saut"] = {"reference": validee, "premiere": mesure, "sens": 1 if mesure > validee else -1,
                                "depuis": marque}
        journaliser(journal, now, nom, "VARIATION_BRUSQUE",
                    str(validee) + " -> " + str(mesure) + " °C en " + str(int(round(delai))) + " min : mesure en attente "
                    + str(SAUT_CONFIRMATION_MIN) + " min, régulation sur " + str(validee) + " °C")
        resultat["raison"] = "variation_brusque"
        resultat["depuis"] = marque
        resultat["validee"] = validee
        return resultat
    memoire_zone["mesure_validee"] = mesure
    noter_fiable(memoire_zone, moment if moment is not None else now, mesure, now)
    resultat["validee"] = mesure
    return resultat


def suivre_douche(nom, config, memoire_zone, now, journal):
    """Douche en cours dans la zone ? Détectée par la montée rapide de l'humidité."""
    entite = config.get("humidite_douche")
    if entite is None:
        return False
    humidite = safe_float(safe_state(entite))
    historique = []
    for item in memoire_zone.get("humidites") or []:
        if isinstance(item, list) and len(item) == 2:
            age = minutes_depuis(item[0], now)
            if age is not None and age <= DOUCHE_HISTORIQUE_MIN:
                historique.append(item)
    minimum = None
    for item in historique:
        valeur = safe_float(item[1])
        if valeur is not None and (minimum is None or valeur < minimum):
            minimum = valeur
    if humidite is not None:
        historique.append([iso(now), humidite])
    memoire_zone["humidites"] = historique

    debut = memoire_zone.get("douche_depuis")
    if debut is None:
        if humidite is not None and minimum is not None and humidite - minimum >= DOUCHE_HAUSSE:
            memoire_zone["douche_depuis"] = iso(now)
            memoire_zone["douche_humidite_avant"] = minimum
            journaliser(journal, now, nom, "DOUCHE", "humidité " + str(minimum) + " -> " + str(humidite)
                        + " % : mesure de température mise de côté jusqu'au retour de l'humidité")
            return True
        return False
    duree = minutes_depuis(debut, now)
    avant = safe_float(memoire_zone.get("douche_humidite_avant"))
    revenue = humidite is not None and avant is not None and humidite <= avant + DOUCHE_RETOUR
    if revenue or duree is None or duree >= DOUCHE_MAX_H * 60:
        memoire_zone["douche_depuis"] = None
        journaliser(journal, now, nom, "DOUCHE_TERMINEE",
                    ("humidité revenue à " + str(humidite) + " %" if revenue else "durée maximale atteinte")
                    + " : mesure reprise")
        return False
    return True


def temperature_zone(nom, config, memoire_zone, now, autres, journal, douche=False, filtre=None):
    """Température de la zone, avec repli si la sonde ne répond plus ou est perturbée (douche, changement de piles,
    variation brusque en attente : voir filtrer_mesure)."""
    mesure, moment = lecture_sonde(config["sonde"], now)
    raison = as_dict(filtre).get("raison")
    if raison == "variation_brusque" and not douche:
        # La régulation garde la dernière valeur validée (la détection de fenêtre voit la mesure brute, decider_zone).
        validee = safe_float(as_dict(filtre).get("validee"))
        if validee is not None:
            return validee, "derniere_valeur_validee"
    if douche or raison == "piles":
        mesure = None
    if mesure is not None:
        memoire_zone["derniere_temperature"] = mesure
        memoire_zone["derniere_temperature_horodatage"] = iso(moment)
        if autres is not None:
            precedent = safe_float(memoire_zone.get("ecart_aux_autres"))
            ecart = mesure - autres
            memoire_zone["ecart_aux_autres"] = round(ecart if precedent is None else (1 - ECART_ZONES_ALPHA) * precedent + ECART_ZONES_ALPHA * ecart, 3)
        return mesure, "sonde"

    age = minutes_depuis(memoire_zone.get("derniere_temperature_horodatage"), now)
    derniere = safe_float(memoire_zone.get("derniere_temperature"))
    if derniere is not None and age is not None and age <= SONDE_MAINTIEN_MIN:
        # Coupure courte : changement de pile, passage hors de portée, douche.
        if raison == "piles":
            return derniere, "derniere_mesure_avant_piles"
        return derniere, "derniere_mesure_avant_douche" if douche else "derniere_mesure"
    if autres is not None and age is not None and age <= SONDE_ESTIMATION_MAX_H * 60:
        decalage = safe_float(memoire_zone.get("ecart_aux_autres"))
        if raison == "piles":
            return round(autres + (decalage or 0.0), 2), "estimation_piles"
        return round(autres + (decalage or 0.0), 2), "estimation_douche" if douche else "estimation_autres_zones"
    return None, "aucune"


def relais_fiche_invalide():
    """Entité du relais quand la fiche est invalide : la fiche complétée est vide, on lit donc la valeur brute de
    `chaudiere.relais` (une chaîne `switch.xxx`) ; None si elle est absente ou n'a pas la bonne forme."""
    brut = pyscript.config.get("chauffage")
    if not isinstance(brut, dict) or not isinstance(brut.get("chaudiere"), dict):
        return None
    if brut["chaudiere"].get("commande") == "aucune":
        return None
    relais = brut["chaudiere"].get("relais")
    if isinstance(relais, str) and relais.startswith("switch.") and len(relais) > 7:
        return relais
    return None


def arret_fiche_invalide():
    """Fiche invalide : plus aucune décision ni commande de tête ; seul le relais est coupé s'il est allumé (sécurité),
    et l'état publié indique l'erreur (la cause détaillée est dans pyscript.chauffage_fiche)."""
    relais = relais_fiche_invalide()
    coupe = False
    if relais is not None and safe_state(relais) == "on":
        coupe = appeler("switch", "turn_off", entity_id=relais)
    state.set(REGULATEUR, "fiche_invalide", new_attributes={
        "version": 1,
        "empreinte_fiche": EMPREINTE_FICHE,
        "mode": "FICHE_INVALIDE",
        "updated_at": iso(now_local()),
        "erreurs_fiche": list(ERREURS_FICHE),
        "relais_coupe": coupe,
        "note": "Fiche de la maison invalide : aucune décision, seul le relais est coupé s'il est allumé.",
    })
    log.error("[REGULATEUR] fiche invalide : %s", " | ".join(ERREURS_FICHE))


def signaler_confirmation_aucune(memoire, journal, now):
    """Confirmation « aucune » : alerte unique (une fois par installation, mémorisée) sur la sécurité réduite ; l'alerte
    est effacée si la fiche revient à « hvac_action »."""
    if CONFIRMATION_TETES == "aucune":
        if not memoire.get("confirmation_aucune_signalee"):
            memoire["confirmation_aucune_signalee"] = True
            journaliser(journal, now, "regulateur", "CONFIRMATION_TETES_AUCUNE", "têtes sans confirmation d'ouverture : sécurité réduite")
            notifier("chauffage_confirmation_tetes", "Chauffage - sécurité réduite",
                     "Les têtes ne confirment pas leur ouverture (fiche : confirmation « aucune »). Une tête est réputée "
                     "ouverte " + str(TETE_CONFIRMATION_MIN) + " min après une commande acceptée : le chauffage ne peut plus "
                     "constater qu'une tête reste fermée ou s'est refermée d'elle-même. Surveille la montée en température "
                     "des pièces.")
    elif memoire.get("confirmation_aucune_signalee"):
        memoire["confirmation_aucune_signalee"] = False
        effacer_notification("chauffage_confirmation_tetes")


def executer_regulateur(piles_changees=None):
    if ERREURS_FICHE:
        arret_fiche_invalide()
        return
    now = now_local()
    memoire = safe_attr(MEMOIRE)
    precedente_execution = memoire.get("derniere_execution")
    memoire_zones = as_dict(memoire.get("zones"))
    journal = memoire.get("journal")
    if not isinstance(journal, list):
        journal = []
    # Suivi des têtes du passage précédent : sert à juger une tête « réputée ouverte » (confirmation « aucune »).
    CONTEXTE_TETES["suivi"] = as_dict(memoire.get("tetes"))
    CONTEXTE_TETES["now"] = now
    signaler_confirmation_aucune(memoire, journal, now)

    calendar = safe_attr(CALENDAR_STATE)
    calendar_zones = as_dict(calendar.get("zones"))
    calendrier_ok = calendar.get("calendar_ok") is True and len(calendar_zones) > 0
    if calendrier_ok:
        memoire["calendrier_secours"] = {"zones": calendar_zones, "horodatage": iso(now)}
        planning_source = "calendrier"
        if memoire.get("planning_degrade", False):
            journaliser(journal, now, "calendrier", "CALENDRIER_RETABLI", "planning à nouveau lu normalement")
            effacer_notification("chauffage_calendrier")
        memoire["planning_degrade"] = False
    else:
        secours = as_dict(memoire.get("calendrier_secours"))
        age = minutes_depuis(secours.get("horodatage"), now)
        zones_secours = as_dict(secours.get("zones"))
        if zones_secours and age is not None and age <= PLANNING_SECOURS_MAX_H * 60:
            calendar_zones = zones_secours
            planning_source = "dernier_planning_connu"
            if not memoire.get("planning_degrade", False):
                journaliser(journal, now, "calendrier", "CALENDRIER_INDISPONIBLE", "poursuite sur le dernier planning connu")
                # Coupures iCloud fréquentes et sans effet (planning de secours 24 h) :
                # pas d'envoi sur le téléphone.
                notifier("chauffage_calendrier", "Chauffage - calendrier",
                         "Le calendrier n'est plus lisible. Le chauffage continue sur le dernier planning connu (moins de "
                         + str(PLANNING_SECOURS_MAX_H) + " h). Vérifiez que le calendrier du chauffage s'affiche dans Home Assistant.", telephone=False)
            memoire["planning_degrade"] = True
        else:
            calendar_zones = {}
            planning_source = "aucun"
            if not memoire.get("planning_degrade", False):
                journaliser(journal, now, "calendrier", "CALENDRIER_PERDU", "aucun planning de secours exploitable : hors-gel")
            notifier("chauffage_calendrier", "Chauffage - calendrier",
                     "Aucun planning exploitable : les zones passent en hors-gel. Vérifiez que le calendrier du chauffage s'affiche dans Home Assistant.")
            memoire["planning_degrade"] = True
    modele = safe_attr(MODELE)
    # Modèle air + dalle : lu seulement s'il a publié depuis moins de DALLE_AGE_MAX_MIN.
    dalle_pieces = {}
    if PILOTAGE_DALLE:
        dalle_etat = safe_attr(MODELE_DALLE)
        age_dalle = minutes_depuis(dalle_etat.get("updated_at"), now)
        if age_dalle is not None and 0 <= age_dalle <= DALLE_AGE_MAX_MIN:
            dalle_pieces = as_dict(dalle_etat.get("pieces"))
    # Changements de piles en cours (thermomètres, têtes, sonde extérieure) : températures mises de côté.
    piles_zones, piles_exterieur = periodes_piles(now)
    exterieur, source_exterieure = temperature_exterieure(now, journal, memoire, piles_exterieur)

    # Douches en cours : la sonde de la pièce est mise de côté.
    douches = {}
    for nom, config in ZONES.items():
        if not isinstance(memoire_zones.get(nom), dict):
            memoire_zones[nom] = {}
        douches[nom] = suivre_douche(nom, config, memoire_zones[nom], now, journal)

    # Mesures retenues pour la régulation (piles, variations brusques) : une seule décision par zone et par passage.
    filtres = {}
    for nom, config in ZONES.items():
        filtres[nom] = filtrer_mesure(nom, config, memoires_zones_sures(memoire_zones, nom), now, journal,
                                      piles_zones.get(nom), douches[nom])

    # Sondes qui répondent : base d'estimation pour une zone en panne.
    mesures = {}
    for nom, config in ZONES.items():
        valeur, moment = lecture_sonde(config["sonde"], now)
        if valeur is not None and not douches[nom] and filtres[nom]["raison"] is None:
            mesures[nom] = valeur
    valides = list(mesures.values())
    delta = helper_float(FENETRE_DELTA, 0.8)
    duree = max(helper_float(FENETRE_DUREE, 10.0), FENETRE_OBSERVATION_MIN_REELLE)

    temps_essais = compter_temps_essais(memoire, now)
    compteur = compter_temps_relais(memoire, now)
    # Essais seulement sur un planning de l'utilisateur connu (lu, ou dernier planning de moins
    # de 24 h) : sans planning, impossible de garantir qu'ils ne remplacent ni Confort ni Éco.
    essais = essais_actifs(now) if planning_source != "aucun" else {}

    zones = {}
    derniere_chauffe_avant = {}
    for nom in ORDRE_DECISION:
        config = ZONES[nom]
        memoire_zone = as_dict(memoire_zones.get(nom))
        derniere_chauffe_avant[nom] = memoire_zone.get("derniere_chauffe")
        autres = None
        voisines = []
        for voisine, valeur in mesures.items():
            if voisine != nom:
                voisines.append(valeur)
        if voisines:
            autres = round(sum(voisines) / len(voisines), 2)
        # La pièce de référence est décidée avant la pièce ouverte sur elle (ordre ORDRE_DECISION).
        tolerance = tolerance_piece_ouverte(nom, zones)
        zones[nom] = decider_zone(nom, config, calendar_zones, modele, memoire_zone, now, exterieur, delta, duree, journal, autres,
                                  douches[nom], essais, tolerance, dalle_pieces.get(config["modele"]), filtres[nom])
        memoire_zones[nom] = memoire_zone
    # Les zones sont publiées dans l'ordre de la fiche (et non dans l'ordre de décision).
    zones_ordonnees = {}
    for nom in ZONES:
        zones_ordonnees[nom] = zones[nom]
    zones = zones_ordonnees

    reel_demande = safe_state(PILOTAGE_REEL) == "on"
    general = safe_state(GENERAL_ENABLE) == "on"
    reel = reel_demande and general
    if reel:
        mode, etat_entite = "REEL", "reel"
    elif reel_demande:
        mode, etat_entite = "REEL_SUSPENDU_CHAUFFAGE_GENERAL_OFF", "suspendu"
    else:
        mode, etat_entite = "SIMULATION_AUCUNE_COMMANDE", "simulation"

    souhaite_avant = bool(as_dict(memoire.get("relais")).get("souhaite", False))
    if (not AUCUNE) and minuterie_echue(memoire, souhaite_avant, reel, now):
        # Le relais s'est ouvert seul à l'échéance de sa minuterie interne alors que la marche était voulue (passages
        # manqués : pyscript ou HA arrêté plus longtemps que la minuterie). Ce n'est pas un défaut de chauffe
        # (MINUTERIE_ECHUE n'est dans aucune liste de défauts) : le relais est remis en marche normalement ci-dessous.
        suivi_minuterie = as_dict(memoire.get("minuterie_interne"))
        suivi_minuterie["echues"] = int(suivi_minuterie.get("echues") or 0) + 1
        memoire["minuterie_interne"] = suivi_minuterie
        journaliser(journal, now, "chaudiere", "MINUTERIE_ECHUE",
                    "le relais s'est ouvert seul (minuterie de " + str(MINUTERIE_MINUTES) + " min échue) : remise en marche")
    changement_mode = bool(memoire.get("reel_prec", False)) != reel
    if changement_mode:
        journaliser(journal, now, "regulateur", "MODE_" + mode, "pilotage_reel=" + str(reel_demande) + ", chauffage_general=" + str(general))
        # Changement de mode : on repart d'un état relais connu.
        memoire["relais"] = {"souhaite": False, "depuis": iso(now)}

    # Relais fermé sans commande du régulateur : têtes de la pièce de sécurité ouvertes,
    # relais laissé à la main RELAIS_MANUEL_MIN, puis repris.
    # Commande « aucune » : pas de relais, donc ni prise en main manuelle ni reprise.
    # Pilotage réel éteint : pas de prise en main non plus (voir suivre_relais_simulation).
    if AUCUNE or not reel_demande:
        manuel = None
    else:
        oublier_relais_autre(memoire)
        memoire["relais_sortie"] = None
        manuel = suivre_relais_manuel(memoire, souhaite_avant, now, journal)
    if changement_mode and not reel and manuel in ["fenetre", "reprise"]:
        # Arrêt d'urgence (chauffage général OFF) ou sortie du pilotage : pas d'attente.
        manuel = "reprise"
    reprise_manuelle = False
    if manuel == "reprise":
        debut = as_dict(memoire.get("relais_manuel")).get("debut")
        if reel:
            # Le relais est repris comme si le régulateur l'avait fermé au début de la prise en main.
            memoire["relais"] = {"souhaite": True, "depuis": debut}
            vannes_memoire = as_dict(memoire.get("vannes"))
            vannes_memoire[ZONE_SECURITE_RELAIS] = {"ouverte": True, "depuis": debut}
            memoire["vannes"] = vannes_memoire
            memoire["relais_manuel"] = None
            effacer_notification("chauffage_relais_hors_pilotage")
            journaliser(journal, now, "chaudiere", "RELAIS_REPRIS", "fermé à la main : repris par le régulateur")
            reprise_manuelle = True
            manuel = None
        else:
            commander_relais(False)
            memoire["relais_manuel"]["coupe"] = iso(now)
            journaliser(journal, now, "chaudiere", "RELAIS_ARRET_SECURITE",
                        "fermé hors pilotage réel : rouvert, têtes de " + TEXTE_SECURITE + " refermées dans " + str(VANNE_APRES_RELAIS_MIN) + " min")
            manuel = "apres"

    reinitialiser_defauts(memoire, general, journal, now)
    bloque, blocage = surveiller_progres(zones, as_dict(memoire.get("vannes")), memoire,
                                         bool(as_dict(memoire.get("relais")).get("souhaite", False)), now, journal)
    relais, vannes = decider_relais(zones, memoire, now, journal, reel, blocage, reprise_manuelle)
    # Petites pièces retenues : elles demandent sans recevoir d'eau chaude. Leur dernière chauffe
    # reste celle d'avant (dalle froide ou tiède, fenêtre de dérive), comme si elles n'avaient pas chauffé.
    limite_petites = bool(as_dict(memoire.get("petites_pieces")).get("limite"))
    for nom in zones:
        retenue = limite_petites and nom in PETITES_PIECES and bool(zones[nom]["chauffe"])
        zones[nom]["attente_autres_pieces"] = retenue
        if retenue:
            memoire_zones[nom]["derniere_chauffe"] = derniere_chauffe_avant.get(nom)
    if manuel in ["fenetre", "apres"]:
        securite = vannes.get(ZONE_SECURITE_RELAIS)
        if securite is not None and not securite["ouverte"]:
            vannes[ZONE_SECURITE_RELAIS] = {"ouverte": True, "depuis": iso(now)}
        memoire["vannes"] = vannes
        if manuel == "fenetre":
            reste = RELAIS_MANUEL_MIN - (minutes_depuis(as_dict(memoire.get("relais_manuel")).get("debut"), now) or 0.0)
            raison = ("Relais fermé à la main : têtes de " + TEXTE_SECURITE + " ouvertes, repris par le régulateur dans "
                      + str(max(0, int(round(reste)))) + " min.")
        else:
            raison = "Relais rouvert : têtes de " + TEXTE_SECURITE + " refermées dans " + str(VANNE_APRES_RELAIS_MIN) + " min."
        relais = {"souhaite": relais["souhaite"], "depuis": relais["depuis"], "raison": raison}
    for nom, vanne in vannes.items():
        zones[nom]["vanne_ouverte"] = vanne["ouverte"]
        zones[nom]["tetes"] = ZONES[nom]["tetes"]
        zones[nom]["tete_confirme_ouverture"] = zone_confirme_ouverture(nom)
        # Eau chaude d'après les têtes (avant les commandes de ce passage) : sert à l'apprentissage.
        if reel:
            zones[nom]["eau"] = etat_eau(nom, vanne, memoire_zones[nom], now, precedente_execution)
            zones[nom]["eau_depuis"] = memoire_zones[nom].get("eau_depuis")
        else:
            zones[nom]["eau"] = None
            zones[nom]["eau_depuis"] = None

    # Rôle des têtes : pour une zone de rôle « consigne », consigne à envoyer à chaque tête (consigne_tete), retenue active
    # et compensation appliquée ; pour une zone « vanne », ces champs restent vides.
    consignes = {}
    satisfaites = as_dict(memoire.get("satisfaites"))
    if reel:
        # Sonde déportée : avant le calcul des consignes (la compensation dépend de son état).
        for tete, info_sonde in SONDES_DEPORTEES.items():
            if zone_role_consigne(info_sonde["piece"]):
                envoyer_sonde_deportee(tete, info_sonde, zones[info_sonde["piece"]], memoire, now, journal)
    for nom, vanne in vannes.items():
        zones[nom]["role_tetes"] = ROLES_ZONES.get(nom, "vanne")
        zones[nom]["ecart_tete_piece"] = None
        zones[nom]["demande_tetes"] = zone_demande_tetes(nom)
        zones[nom]["consigne_tete"] = None
        zones[nom]["retenue_active"] = False
        zones[nom]["compensation_tetes"] = {}
        if not zone_role_consigne(nom):
            continue
        valeurs = {}
        compensations = {}
        retenue_active = False
        for tete in ZONES[nom]["tetes"]:
            if nom == ZONE_SECURITE_RELAIS and manuel in ["fenetre", "apres"]:
                # Relais fermé à la main : passage d'eau, la tête de la pièce de sécurité reçoit la consigne d'ouverture.
                valeurs[tete] = CONSIGNE_OUVERTURE
                compensations[tete] = 0.0
                retenues = as_dict(memoire.get("retenues"))
                if isinstance(retenues.get(tete), dict):
                    retenues[tete]["retenue"] = None
                continue
            valeur, en_retenue, compensation = consigne_tete(nom, zones[nom], vanne, tete, modele, memoire, now, journal)
            valeurs[tete] = valeur
            compensations[tete] = compensation
            if en_retenue:
                retenue_active = True
        # Écart tête/pièce (diagnostic seulement) : température affichée par la tête moins mesure de la pièce.
        ecarts = {}
        for tete in ZONES[nom]["tetes"]:
            courante = safe_float(safe_attr(tete).get("current_temperature"))
            if courante is None or not mesure_piece_valide(zones[nom]):
                ecarts[tete] = None
            else:
                ecarts[tete] = round(courante - safe_float(zones[nom].get("temperature")), 2)
        zones[nom]["ecart_tete_piece"] = ecarts
        zones[nom]["consigne_tete"] = valeurs
        zones[nom]["retenue_active"] = retenue_active
        zones[nom]["compensation_tetes"] = compensations
        consignes.update(valeurs)
        # Tête satisfaite (elle se coupe d'elle-même pendant la demande) : une ligne de journal par épisode, avec la
        # température de la pièce et la consigne, pour juger la compensation de l'écart tête/pièce.
        if zones[nom].get("eau") == "satisfaite":
            if not satisfaites.get(nom):
                satisfaites[nom] = True
                journaliser(journal, now, nom, "TETE_SATISFAITE", "aucune tête ne chauffe : pièce à "
                            + str(zones[nom].get("temperature")) + " °C, consigne envoyée " + str(valeurs))
        else:
            satisfaites[nom] = False
    memoire["satisfaites"] = satisfaites

    if reel:
        # Contrôle du pilotage : chaque tête est vérifiée, et non plus la zone (pièce à plusieurs têtes).
        suivi_tetes = as_dict(memoire.get("tetes"))
        demandes = piles_changees if isinstance(piles_changees, list) else []
        for nom, vanne in vannes.items():
            signalee = False
            for tete in ZONES[nom]["tetes"]:
                if piloter_tete(tete, nom, vanne, suivi_tetes, now, journal, tete in demandes, consignes.get(tete)):
                    signalee = True
            if memoire_zones[nom].get("anomalie_tete") and "tetes" not in memoire:
                # Notification par zone de la version précédente.
                effacer_notification("chauffage_tete_" + nom)
            memoire_zones[nom]["anomalie_tete"] = signalee
            zones[nom]["anomalie_tete"] = signalee
        memoire["tetes"] = suivi_tetes
        # Pendant la prise en main, le relais reste à la main.
        if (not AUCUNE) and manuel != "fenetre" and commander_relais(relais["souhaite"], memoire):
            log.info("[REGULATEUR] REEL | relais %s", "ON" if relais["souhaite"] else "OFF")
    else:
        # Pilotage suspendu (chauffage général éteint), seule la sécurité commande : têtes de la pièce de sécurité
        # ouvertes pendant la prise en main, refermées ensuite.
        if manuel in ["fenetre", "apres", "fin"]:
            for tete in ZONES[ZONE_SECURITE_RELAIS]["tetes"]:
                if zone_role_consigne(ZONE_SECURITE_RELAIS) and manuel == "fin" and tete in consignes:
                    # Rôle « consigne » : la tête retrouve sa consigne calculée, pas la consigne de fermeture.
                    envoyees = commander_tete_consigne(tete, consignes[tete])
                else:
                    envoyees = commander_tete(tete, manuel != "fin")
                if envoyees:
                    log.info("[REGULATEUR] SECURITE | %s | %s", tete, ", ".join(envoyees))
        if AUCUNE:
            # Chaudière autonome : à la sortie du pilotage réel (ou chauffage général coupé), chaque tête reçoit une fois
            # la consigne Éco ; le décalage n'est pas touché.
            if bool(memoire.get("reel_prec", False)):
                envoyer_eco_aux_tetes(journal, now)
        elif not reel_demande:
            suivre_relais_simulation(memoire, bool(memoire.get("reel_prec", False)), souhaite_avant, now, journal)
        elif manuel is None:
            # Pilotage suspendu : la chaudière ne doit pas rester forcée.
            if commander_relais(False):
                journaliser(journal, now, "chaudiere", "RELAIS_ARRET_SECURITE", "sortie du pilotage réel")
    if not AUCUNE:
        surveiller_relais(memoire, relais["souhaite"], reel, manuel, now, journal)
    memoire["relais_pour_essais"] = relais_pour_essais(zones, relais["souhaite"], reel, memoire.get("relais_pour_essais"))
    memoire["reel_prec"] = reel

    memoire["zones"] = memoire_zones
    memoire["journal"] = journal
    # Nettoyage des clés d'apprentissage écrites ici par erreur.
    for cle in ["predictions", "derniere_prediction"]:
        if cle in memoire:
            del memoire[cle]
    for memoire_zone in memoire_zones.values():
        for cle in ["pertes", "solaire", "chauffe", "derniere_mesure", "dernier_classement", "fin_chauffe"]:
            if isinstance(memoire_zone, dict) and cle in memoire_zone:
                del memoire_zone[cle]
    # Un attribut de premier niveau qui change force HA à publier la nouvelle mémoire.
    memoire["maj"] = iso(now)
    state.set(MEMOIRE, "ok", new_attributes=memoire)

    state.set(REGULATEUR, etat_entite, new_attributes={
        "version": 1,
        "empreinte_fiche": EMPREINTE_FICHE,
        "mode": mode,
        "updated_at": iso(now),
        "pilotage_reel_demande": reel_demande,
        "chauffage_general": safe_state(GENERAL_ENABLE),
        "relais_etat_reel": None if AUCUNE else safe_state(RELAIS),
        "commande_chaudiere": COMMANDE_CHAUDIERE,
        "chaudiere_marche": safe_state(MARCHE) if MARCHE is not None else None,
        "chauffe_sans_effet_derniere": memoire.get("chauffe_sans_effet_derniere"),
        "calendrier_ok": calendrier_ok,
        "planning_source": planning_source,
        "temperature_exterieure": exterieur,
        "sondes_valides": len(valides),
        "source_temperature_exterieure": source_exterieure,
        "sonde_exterieure_ecartee": piles_exterieur,
        "filtre_mesures": {"version": FILTRE_MESURES_VERSION, "piles_avant_min": PILES_AVANT_MIN, "piles_apres_min": PILES_APRES_MIN,
                           "saut_c": SAUT_BRUSQUE_C, "confirmation_min": SAUT_CONFIRMATION_MIN},
        "relais_souhaite": relais["souhaite"],
        "relais_depuis": relais["depuis"],
        "relais_raison": relais["raison"],
        "defauts_chauffe": int(memoire.get("defauts_chauffe", 0)),
        "verrou_chauffe": bool(memoire.get("verrou_chauffe", False)),
        "pause_chauffe_depuis": memoire.get("pause_chauffe_depuis"),
        "securite_version": memoire.get("securite_version"),
        "petites_pieces": as_dict(memoire.get("petites_pieces")),
        "temps_relais_aujourdhui_min": compteur.get(now.date().isoformat(), 0.0),
        "temps_relais_essais_min": round(temps_essais, 1),
        "relais_pour_essais": bool(memoire.get("relais_pour_essais")),
        "zones": zones,
        "coupures_tetes_fermees": int(memoire.get("coupures_tetes_fermees", 0)),
        "confirmation_tetes": CONFIRMATION_TETES,
        "minuterie_interne": {"active": MINUTERIE_ACTIVE, "minutes": MINUTERIE_MINUTES if MINUTERIE_ACTIVE else None,
                              "renouvelee": as_dict(memoire.get("minuterie_interne")).get("renouvelee"),
                              "echues": int(as_dict(memoire.get("minuterie_interne")).get("echues") or 0),
                              "erreurs_de_suite": int(as_dict(memoire.get("minuterie_interne")).get("erreurs_de_suite") or 0)},
        "note": "Commandes envoyées." if reel else "Aucune commande, sauf coupure de sécurité d'un relais resté allumé.",
    })

    en_chauffe = []
    for nom, zone in zones.items():
        if zone["chauffe"]:
            en_chauffe.append(nom)
    log.info("[REGULATEUR] " + mode + " | relais=%s | chauffe=%s | ext=%s °C (%s)", "ON" if relais["souhaite"] else "OFF", ",".join(en_chauffe) if en_chauffe else "aucune", exterieur, source_exterieure)


@time_trigger("startup")
def regulateur_startup():
    executer_regulateur()


@time_trigger("period(now, 5min)")
def regulateur_periodique():
    executer_regulateur()


@state_trigger(CALENDAR_STATE, "input_number.chauffage_confort", "input_number.chauffage_eco", "input_number.chauffage_absent", HORS_GEL, PILOTAGE_REEL, GENERAL_ENABLE, RELAIS_DECLENCHEUR,
               ESSAIS, ESSAIS_INTERRUPTEUR)
def regulateur_consignes():
    executer_regulateur()


# Fermeture des vannes à l'échéance exacte (relais arrêté depuis 2 min, plus une
# marge de 5 s), sans attendre le cycle de 5 min.
@state_trigger(RELAIS_DECLENCHEUR + " == 'off'", state_hold=VANNE_APRES_RELAIS_MIN * 60 + 5)
def regulateur_apres_arret_relais():
    executer_regulateur()


# Boutons « pile changée » (têtes, thermomètres, sonde extérieure), construits depuis la fiche ; jamais vide.
BOUTONS_PILES = []
for _tete in TETES:
    BOUTONS_PILES.append(TETES[_tete]["bouton"])
for _bouton in PILES_BOUTONS_THERMOMETRES:
    BOUTONS_PILES.append(_bouton)
BOUTONS_PILES.append(PILES_BOUTON_EXTERIEUR)
BOUTONS_PILES.append(PILES_BOUTON_ANNULER)


# Bouton « pile changée » d'une tête (page Piles) : commande complète renvoyée à la tête (après un changement
# de pile, des têtes peuvent revenir à leurs réglages d'usine alors que HA affiche les bons).
@state_trigger(BOUTONS_PILES)
def regulateur_pile_tete(var_name=None, value=None, **kwargs):
    if ERREURS_FICHE:
        arret_fiche_invalide()
        return
    # Seul un appui récent compte (pas la restauration de l'état au démarrage de HA), comme dans piles.py.
    appui = parse_time(value)
    if appui is None or abs((now_local() - appui).total_seconds()) > 300:
        return
    changees = []
    for tete, config in TETES.items():
        if config["bouton"] == var_name:
            changees.append(tete)
    executer_regulateur(changees)


# Relais fermé à la main : reprise par le régulateur à l'échéance exacte des 5 min.
@state_trigger(RELAIS_DECLENCHEUR + " == 'on'", state_hold=RELAIS_MANUEL_MIN * 60 + 5)
def regulateur_reprise_relais():
    executer_regulateur()


@service
def chauffage_regulateur_test():
    executer_regulateur()
