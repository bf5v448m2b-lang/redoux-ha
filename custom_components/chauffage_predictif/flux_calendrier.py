"""Écrans du calendrier des exceptions : créer un calendrier vide pour les exceptions, ou en choisir un existant.

`FluxCalendrierMixin` s'ajoute à un flux (assistant ou options) qui fournit :
- `self._montrer(step_id, champs, erreurs=None, placeholders=None)` (`FormulaireMixin`, `flux_outils.py`) ;
- `await self._apres_calendrier()` : écran suivant, appelé quand le calendrier est choisi ou créé.
Le mixin lit `self._calendrier_entite` (entité calendrier déjà choisie, facultatif) et y laisse l'entité utilisée
(choisie, créée ou reprise).
La semaine habituelle se règle dans la grille de l'onglet Programme : ce calendrier sert aux exceptions (vacances,
jour férié, invités). L'intégration n'y écrit JAMAIS : un calendrier créé ici est vide, un calendrier existant est
seulement lu."""
import logging

from . import calendrier_modele as cm
from . import flux_pur, langues, programme
from .const import DOMAIN, NOM_CALENDRIER_PROGRAMME
from .schemas_flux import construire_schema

_LOGGER = logging.getLogger(__name__)

LIBELLES_CHOIX = [(cm.CHOIX_CREER, "Créer un calendrier « Chauffage » pour vos exceptions (recommandé)"),
                  (cm.CHOIX_EXISTANT, "Utiliser un calendrier que j'ai déjà (il est seulement lu)")]


def champs_choix(defaut):
    return [flux_pur.champ("mode", "choix", True, valeur=defaut, options=LIBELLES_CHOIX)]


def champs_existant(valeur=None):
    return [flux_pur.champ("calendrier", "entite", True, valeur=valeur, domaines=["calendar"])]


def champs_creation(valeur=cm.NOM_CALENDRIER_DEFAUT):
    return [flux_pur.champ("nom", "texte", True, valeur=valeur)]


def entite_calendrier(hass, entity_id):
    """Entité calendrier de HA (objet) ou None si elle n'existe pas."""
    return programme._objet_calendrier(hass, entity_id)


class FluxCalendrierMixin:
    """Écrans `calendrier_choix`, `calendrier_existant`, `calendrier_creation` (voir l'en-tête du module)."""

    _calendrier_entite = None
    _cal_etat = None

    def _cal(self):
        if self._cal_etat is None:
            self._cal_etat = {"cree": False}
        return self._cal_etat

    def _montrer_cal(self, etape, champs, cle_erreur=None, placeholders=None):
        """Formulaire avec une erreur générale facultative (clé de traduction de `error`)."""
        pl = {"schema": ""}
        pl.update(placeholders or {})
        return self.async_show_form(step_id=etape, data_schema=construire_schema(champs),
                                    errors={"base": cle_erreur} if cle_erreur else None, description_placeholders=pl)

    # ------------------------------------------------------------ 1. choix du calendrier
    async def async_step_calendrier_choix(self, user_input=None):
        self._cal_etat = None
        defaut = cm.CHOIX_EXISTANT if self._calendrier_entite else cm.CHOIX_CREER
        if user_input is None:
            return self._montrer_cal("calendrier_choix", champs_choix(defaut))
        if user_input.get("mode") == cm.CHOIX_EXISTANT:
            return await self.async_step_calendrier_existant()
        return await self.async_step_calendrier_creation()

    async def async_step_calendrier_existant(self, user_input=None):
        if user_input is None:
            return self._montrer_cal("calendrier_existant", champs_existant(self._calendrier_entite or getattr(self, "_initial", {}).get("calendrier")))
        entity_id = user_input.get("calendrier")
        if self.hass.states.get(entity_id) is None and entite_calendrier(self.hass, entity_id) is None:
            return self._montrer_cal("calendrier_existant", champs_existant(entity_id), "calendrier_introuvable")
        self._calendrier_entite = entity_id              # jamais écrit : seulement lu
        self._cal()["cree"] = False
        return await self._apres_calendrier()

    async def async_step_calendrier_creation(self, user_input=None):
        if user_input is None:
            return self._montrer_cal("calendrier_creation", champs_creation(langues.de(self.hass, DOMAIN)(cm.NOM_CALENDRIER_DEFAUT)))
        nom = (user_input.get("nom") or "").strip()
        if not nom:
            return self._montrer_cal("calendrier_creation", champs_creation(nom), "nom_vide")
        if nom in (NOM_CALENDRIER_PROGRAMME, langues.de(self.hass, DOMAIN)(NOM_CALENDRIER_PROGRAMME)):
            return self._montrer_cal("calendrier_creation", champs_creation(nom), "nom_reserve")
        # Réinstallation : un « Calendrier local » de ce nom existe déjà. Il n'est jamais écrit : on le reprend.
        entity_id = programme.calendrier_local_du_nom(self.hass, nom) or await programme.async_creer_calendrier_local(
            self.hass, nom)
        if entity_id is None:
            return self._montrer_cal("calendrier_creation", champs_creation(nom), "creation_impossible")
        self._calendrier_entite = entity_id
        self._cal()["cree"] = True
        return await self._apres_calendrier()
