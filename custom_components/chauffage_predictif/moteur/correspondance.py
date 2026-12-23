"""Correspondance des noms du moteur : à qui appartient chaque nom lu ou écrit par les modules.

Module PUR (aucune importation de Home Assistant). Trois cibles :
- INTERNE : états internes du moteur (`pyscript.chauffage_*`), gardés dans le bus en mémoire, jamais écrits dans HA ;
- PROPRE : réglages de l'utilisateur (`input_boolean/number/button.chauffage_*`, `input_button.piles_*`), devenus
  des entités de l'intégration (interrupteurs, nombres, boutons) ; le runtime ne lit jamais l'état HA réel de ces noms ;
- HA : tout le reste (thermomètres, têtes, relais, calendrier, météo, `zone.home`…), lu et commandé dans HA.
Un nom `pyscript.*` ou `input_*.chauffage_*` qui n'est pas listé ici est une erreur (faute de frappe ou oubli).
"""
import re

INTERNE = "interne"
PROPRE = "propre"
HA = "ha"

PREFIXE_INTERNE = "pyscript.chauffage_"

# États internes (inventaire recompté sur les sources par tests/test_runtime.py : 20 noms).
INTERNES = [
    "pyscript.chauffage_" + suffixe for suffixe in [
        "alertes_envoyees", "calendar_state", "essais", "fiche", "garde_fou", "gaz", "gaz_memoire",
        "learning_guard", "learning_snapshot", "modele", "modele_dalle", "modele_dalle_memoire", "modele_memoire",
        "piles", "piles_memoire", "regulateur", "regulateur_memoire", "solaire_prevision", "weather_forecast",
        "suivi_claude",
    ]
]

# Réglages de l'utilisateur : nom du moteur -> (plateforme de l'entité de l'intégration, suffixe de l'entité).
PROPRES = {
    "input_boolean.chauffage_general": ("switch", "general"),
    "input_boolean.chauffage_pilotage_reel": ("switch", "pilotage_reel"),
    "input_boolean.chauffage_learning_enable": ("switch", "apprentissage"),
    "input_boolean.chauffage_apprentissage_perturbe": ("switch", "mesures_perturbees"),
    "input_boolean.chauffage_essais": ("switch", "essais"),
    "input_number.chauffage_confort": ("number", "confort"),
    "input_number.chauffage_eco": ("number", "eco"),
    "input_number.chauffage_absent": ("number", "absent"),
    "input_number.chauffage_hors_gel": ("number", "hors_gel"),
    "input_number.chauffage_cycle_min": ("number", "cycle_min"),
    "input_number.chauffage_fenetre_delta": ("number", "fenetre_delta"),
    "input_number.chauffage_fenetre_duree": ("number", "fenetre_duree"),
    "input_number.chauffage_attente_solaire": ("number", "attente_solaire"),
    "input_number.chauffage_essais_budget_h": ("number", "essais_budget_h"),
    "input_button.piles_annuler": ("button", "piles_annuler"),
}

# Boutons « pile changée » : `input_button.piles_<clé de la tête, du thermomètre ou de la sonde>`.
PREFIXE_BOUTON_PILE = "input_button.piles_"

_NOM_ENTITE = re.compile(r"^[a-z_]+\.[A-Za-z0-9_]+$")


class NomInconnu(ValueError):
    """Nom `pyscript.*` ou `input_*.chauffage_*` absent de la correspondance."""


def racine(nom):
    """`domaine.entite` d'un nom éventuellement suivi d'un attribut (`domaine.entite.attribut`)."""
    parties = nom.split(".")
    if len(parties) < 2:
        raise NomInconnu("nom invalide : " + repr(nom))
    return parties[0] + "." + parties[1]


def cible(nom):
    """Renvoie (INTERNE|PROPRE|HA, détail) ; lève NomInconnu pour un nom réservé non listé.

    Détail : INTERNE -> le nom ; PROPRE -> (plateforme, suffixe) ; HA -> le nom."""
    nom = racine(nom)
    if nom in INTERNES:
        return INTERNE, nom
    if nom in PROPRES:
        return PROPRE, PROPRES[nom]
    if nom.startswith(PREFIXE_BOUTON_PILE) and len(nom) > len(PREFIXE_BOUTON_PILE):
        return PROPRE, ("button", nom[len("input_button."):])
    if nom.startswith("pyscript.") or (nom.startswith("input_") and ".chauffage_" in nom):
        raise NomInconnu("nom du moteur absent de la correspondance : " + nom)
    return HA, nom


def est_propre(nom):
    return cible(nom)[0] == PROPRE


def est_interne(nom):
    return cible(nom)[0] == INTERNE
