"""Banc commun des tests « de bout en bout » : le monde simulé du rejeu de référence (`tests/rejouer_declencheurs.py`)
branché sur Home Assistant.

Le monde (thermique, calendrier, météo, têtes, relais) est celui du rejeu ; il est recopié dans les états de HA à chaque
passage de 5 min, et les services de commande de HA sont des simulations qui répondent comme ce monde. Seules l'horloge
(celle du rejeu, figée à chaque pas de 5 s, qui pilote aussi les modules du moteur comme dans `Rejeu`) et les noms de
réglages (entités propres de l'intégration) sont adaptés."""
import copy
import datetime as dt
from unittest.mock import patch

from homeassistant.core import SupportsResponse
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_fire_time_changed

import rejouer_declencheurs as R

from custom_components.chauffage_predictif.const import CLE_MEMOIRE, PREFIXE_ENTITE
from custom_components.chauffage_predictif.moteur_ha import MoteurHA

from .conftest import creer_entree

REGLAGES = {                     # mêmes réglages de départ que `Rejeu.initialiser` (pilotage réel réglable)
    "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
    "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
    "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
    "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
    "input_boolean.chauffage_general": "on", "input_boolean.chauffage_learning_enable": "on",
    "input_boolean.chauffage_apprentissage_perturbe": "off", "input_boolean.chauffage_essais": "off",
}
SERVICES_COMMANDE = [("climate", "set_temperature"), ("climate", "set_hvac_mode"), ("switch", "turn_on"),
                     ("switch", "turn_off"), ("number", "set_value"), ("persistent_notification", "create"),
                     ("persistent_notification", "dismiss"), ("notify", "mobile_app_test")]


def normaliser_appel(appel):
    """[domaine, service, données] sans préfixe d'identifiant de notification (l'intégration en ajoute un)."""
    donnees = copy.deepcopy(dict(appel[2]))
    ident = donnees.get("notification_id")
    if isinstance(ident, str) and ident.startswith(PREFIXE_ENTITE):
        donnees["notification_id"] = ident[len(PREFIXE_ENTITE):]
    return [appel[0], appel[1], R.normaliser(donnees)]


def pousser_monde(hass, monde):
    """Recopie les entités du monde simulé dans les états de HA (aucun événement si rien n'a changé)."""
    noms = set(monde.valeurs) | set(monde.attrs)
    for nom in sorted(noms):
        valeur = monde.valeurs.get(nom)
        hass.states.async_set(nom, "unknown" if valeur is None else str(valeur), dict(monde.attrs.get(nom, {})))


def reglages_depart(pilotage_reel):
    """Réglages du rejeu avec le pilotage réel demandé (« on » ou « off »)."""
    reglages = dict(REGLAGES)
    reglages["input_boolean.chauffage_pilotage_reel"] = pilotage_reel
    return reglages


class Banc:
    """Monde simulé + intégration chargée. Utilisation : `async with Banc(...) as banc: await banc.avancer_jusqu(s)`."""

    def __init__(self, hass, freezer, hass_storage, nom_fiche, mode="actif", pilotage_reel="on", heures=6, charger=True,
                 entree=None):
        self.hass, self.freezer, self.hass_storage = hass, freezer, hass_storage
        self.nom_fiche, self.mode, self.pilotage_reel, self.heures = nom_fiche, mode, pilotage_reel, heures
        self.appels = []                 # [secondes, domaine, service, données] reçus par les services de commande de HA
        self.lectures = {"calendar.get_events": 0, "weather.get_forecasts": 0}
        self.s = 0
        self.entree = entree
        self._charger = charger
        self._patchs = []

    @property
    def moteur(self):
        return self.entree.runtime_data

    async def __aenter__(self):
        hass = self.hass
        self.monde = R.Rejeu(self.nom_fiche, "actif", self.heures)
        self.monde.initialiser()
        self.monde.passage_monde(0)
        self.monde.contexte.relier_declencheurs(lambda appels: None)      # le monde seul : ses déclencheurs ne font rien
        maj = "2054-12-09T23:00:00+00:00"
        self.hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {
            "version_moteur": 1, "cles": {}, "enregistre_le": maj,
            "reglages": {nom: {"v": v, "a": {}, "maj": maj} for nom, v in reglages_depart(self.pilotage_reel).items()}}}
        # Les composants des services de commande sont chargés avant, sinon leur propre installation (déclenchée par
        # les entités de l'intégration) écraserait les services simulés.
        for composant in ("switch", "number", "climate", "calendar", "persistent_notification"):
            assert await async_setup_component(hass, composant, {})
        for domaine, service in SERVICES_COMMANDE:
            hass.services.async_register(domaine, service, self._faire_service(domaine, service))

        async def lire_calendrier(appel):
            self.lectures["calendar.get_events"] += 1
            return self.monde._evenements(dict(appel.data))

        async def lire_previsions(appel):
            self.lectures["weather.get_forecasts"] += 1
            return self.monde._previsions(dict(appel.data))
        hass.services.async_register("calendar", "get_events", lire_calendrier, supports_response=SupportsResponse.ONLY)
        hass.services.async_register("weather", "get_forecasts", lire_previsions, supports_response=SupportsResponse.ONLY)

        # L'horloge du rejeu pilote aussi les modules du moteur (y compris après un rechargement de l'entrée).
        original = MoteurHA._charger

        def charger(moteur, fiche, donnees):
            original(moteur, fiche, donnees)
            for nom in moteur.modules:
                moteur.modules[nom].datetime = R.FauxDatetime
        patch_charger = patch.object(MoteurHA, "_charger", charger)
        patch_charger.start()
        self._patchs.append(patch_charger)
        self._horloge(0)
        pousser_monde(hass, self.monde)
        if self.entree is None:
            self.entree = creer_entree(self.nom_fiche, self.mode)
        self.entree.add_to_hass(hass)
        if self._charger:
            await self.charger()
        return self

    async def __aexit__(self, *exc):
        for p in self._patchs:
            p.stop()
        self._patchs = []
        return False

    async def charger(self):
        assert await self.hass.config_entries.async_setup(self.entree.entry_id)
        await self.hass.async_block_till_done()
        assert await self.moteur.async_attendre_repos()

    def _faire_service(self, domaine, service):
        async def gerer(appel):
            donnees = dict(appel.data)
            self.monde.appeler(domaine, service, donnees, False)
            self.appels.append([self.monde.maintenant_s, domaine, service, copy.deepcopy(donnees)])
            pousser_monde(self.hass, self.monde)
        return gerer

    def _horloge(self, s):
        self.s = s
        R.Horloge.t = R.DEBUT + dt.timedelta(seconds=s)
        self.monde.maintenant_s = s
        self.freezer.move_to(R.Horloge.t.astimezone(dt.timezone.utc))

    async def avancer_jusqu(self, s_fin):
        """Avance de 5 s en 5 s jusqu'à `s_fin` (secondes depuis le début du scénario)."""
        s = self.s
        while s + R.PAS_S <= s_fin:
            s += R.PAS_S
            self._horloge(s)
            if s % R.PAS_MONDE_S == 0:
                self.monde.passage_monde(s // R.PAS_MONDE_S)
                pousser_monde(self.hass, self.monde)
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()
            assert await self.moteur.async_attendre_repos()
