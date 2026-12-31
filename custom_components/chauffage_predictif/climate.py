"""Têtes virtuelles des radiateurs électriques : une entité `climate` par relais de radiateur.

Le moteur commande des têtes en rôle « vanne » (consigne d'ouverture ou de fermeture, confirmation par `hvac_action`). Ici,
la consigne reçue décide du relais (règle de `radiateurs_electriques.relais_ferme`) et `hvac_action` dit si le relais est
réellement fermé. Rien n'est commandé au démarrage : l'état du relais est lu, jamais forcé.

Le relais n'est commandé qu'en pilotage réel, chauffage général allumé (`MoteurHA.commande_radiateurs`), et pendant l'essai des
radiateurs demandé par la personne. Le reste du temps, l'entité refuse les ordres et sa consigne recopie l'état du relais, qui
appartient à un autre chauffage. En quittant le pilotage réel, le relais est éteint, puis n'est plus touché (`sortir`).

Pompe à chaleur air/air : une tête virtuelle par unité, de rôle « consigne ». Elle garde la consigne du moteur et ne commande
rien ; les ordres aux vraies unités partent du pilote (`pac_ha.py`)."""
import datetime as dt
import logging

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import decisions, file_radio_ha, langues, pac, pac_ha, radiateurs_electriques as rad
from .const import CLE_ESSAI_RADIATEURS, CLE_RADIATEURS_EN_SORTIE, DOMAIN
from .entite import nettoyer_registre, pieces_de

_LOGGER = logging.getLogger(__name__)

ETATS_ILLISIBLES = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)
REPRISE_SORTIE_S = 60          # sortie du pilotage réel : l'arrêt est renvoyé chaque minute tant que le relais ne répond pas « éteint »


def _nombre(valeur):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


class RadiateurElectrique(ClimateEntity, RestoreEntity):
    """Tête virtuelle d'un radiateur électrique : sa consigne ouvre ou ferme le relais."""

    # Le nom d'usage est complet (« Radiateur du séjour ») : l'entité n'est rattachée à aucun appareil, sinon HA y ajouterait
    # le nom de l'appareil de la pièce (« séjour Radiateur du séjour »).
    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_supported_features = (ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON
                                | ClimateEntityFeature.TURN_OFF)
    _attr_target_temperature_step = rad.PAS_CONSIGNE_C
    _attr_min_temp = rad.CONSIGNE_MIN_C
    _attr_max_temp = rad.CONSIGNE_MAX_C
    _attr_icon = "mdi:radiator"

    def __init__(self, entry, moteur, cle, rang, nom, relais, sonde):
        self.entry = entry
        self.moteur = moteur
        self.entity_id = rad.entite_tete(cle, rang)
        self._attr_unique_id = rad.identifiant_unique(entry.entry_id, cle, rang)
        self.nom_usage = nom                  # en français : le moteur cite ce nom dans ses messages
        self._attr_name = langues.de(moteur.hass, DOMAIN)(nom)
        self._relais = relais
        self.piece = cle
        self._sonde = sonde
        self._ouverture, self._fermeture = rad.consignes_tetes(entry.options)
        self._mode = HVACMode.HEAT
        self._consigne = self._fermeture      # au départ : radiateur arrêté
        self._essayee = False                 # ordre reçu pendant un essai des radiateurs
        self._sortie_fin = None               # sortie du pilotage réel en cours : heure limite des reprises
        self._reprise = None

    # ------------------------------------------------------------------ état publié
    @property
    def _etat_relais(self):
        etat = self.hass.states.get(self._relais)
        return None if etat is None else etat.state

    @property
    def available(self):
        return self._etat_relais not in ETATS_ILLISIBLES

    @property
    def hvac_mode(self):
        return self._mode

    @property
    def target_temperature(self):
        return self._consigne

    @property
    def hvac_action(self):
        if self._mode == HVACMode.OFF:
            return HVACAction.OFF
        return HVACAction.HEATING if self._etat_relais == STATE_ON else HVACAction.IDLE

    @property
    def current_temperature(self):
        if not self._sonde:
            return None
        etat = self.hass.states.get(self._sonde)
        return None if etat is None else _nombre(etat.state)

    # ------------------------------------------------------------------ cycle de vie
    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        ancien = await self.async_get_last_state()
        if ancien is not None:
            if ancien.state in (HVACMode.HEAT, HVACMode.OFF):
                self._mode = HVACMode(ancien.state)
            consigne = _nombre(ancien.attributes.get(ATTR_TEMPERATURE))
            if consigne is not None:
                self._consigne = consigne
        # Rien n'est commandé au démarrage : la consigne s'aligne sur le relais réellement lu (un relais ouvert par une
        # coupure de courant ne doit pas être refermé par une consigne restaurée ; le moteur renverra la bonne consigne).
        # Seule exception, en pilotage réel : une consigne intermédiaire choisie par la personne est gardée, le thermostat simple
        # reprend au prochain relevé du thermomètre.
        en_thermostat = self._mode == HVACMode.HEAT and rad.consigne_intermediaire(self._consigne, self._ouverture, self._fermeture)
        if not (en_thermostat and self.moteur.commande_radiateurs):
            self._aligner()
        if self.moteur.delestage is not None:
            self.async_on_remove(self.moteur.delestage.inscrire(self))
        self.async_on_remove(self.moteur.inscrire_radiateur(self))
        suivis = [self._relais] + ([self._sonde] if self._sonde else [])
        self.async_on_remove(async_track_state_change_event(self.hass, suivis, self._sur_changement))
        self.async_on_remove(self._abandonner_sortie)
        # Redoux commandait encore ce radiateur (Éco tenu par une version avant la 0.5.4, mémoire perdue, arrêt sans réponse avant
        # un rechargement) : il est éteint une fois, sinon il resterait allumé sans pilote.
        if not self.moteur.commande_radiateurs and not self.moteur.observation and (
                en_thermostat or self.moteur.memoire_perdue or self._relais in self.hass.data.get(CLE_RADIATEURS_EN_SORTIE, ())):
            self.sortir()
            self.moteur.prevenir_radiateurs()

    @callback
    def _aligner(self):
        """La consigne recopie l'état du relais, que Redoux ne commande pas."""
        etat = self._etat_relais
        if etat in (STATE_ON, STATE_OFF):
            self._consigne = self._ouverture if etat == STATE_ON else self._fermeture
            if self._mode == HVACMode.OFF and etat == STATE_ON:
                self._mode = HVACMode.HEAT          # relais fermé : le mode « arrêt » ne dit plus vrai

    @callback
    def _sur_changement(self, _evenement):
        if self._etat_relais == STATE_OFF:
            self._finir_sortie()                    # le relais a répondu : s'il se rallume, ce n'est plus notre affaire
        if not self._autorisee:
            self._aligner()
        self.async_write_ha_state()
        # Consigne intermédiaire (choisie par la personne sur cette tête) : la tête est un thermostat simple, le relais suit
        # le thermomètre de la pièce. Seulement quand Redoux commande les radiateurs.
        if (self._mode == HVACMode.HEAT and self.moteur.commande_radiateurs
                and rad.consigne_intermediaire(self._consigne, self._ouverture, self._fermeture)):
            self.hass.async_create_task(self._appliquer_sans_erreur())

    # ------------------------------------------------------------------ sortie du pilotage réel
    @callback
    def sortir(self):
        """Redoux ne commande plus ce radiateur : son relais est éteint. L'arrêt est renvoyé chaque minute jusqu'à ce que le relais
        réponde « éteint », pendant 15 minutes au plus. Ensuite, plus rien : un autre chauffage peut le rallumer."""
        self._essayee = False
        if self._etat_relais == STATE_OFF:
            self._finir_sortie()
            self._aligner()
            self.async_write_ha_state()
            return
        self._annuler_reprise()
        self._sortie_fin = dt_util.utcnow() + dt.timedelta(seconds=decisions.SORTIE_PILOTAGE_MAX_S)
        self.hass.data.setdefault(CLE_RADIATEURS_EN_SORTIE, set()).add(self._relais)
        self.hass.async_create_task(self._eteindre_en_sortant())

    async def _eteindre_en_sortant(self, _maintenant=None):
        self._reprise = None
        if self._sortie_fin is None:
            return
        if self.moteur.commande_radiateurs or dt_util.utcnow() > self._sortie_fin:
            self._finir_sortie()
            return
        if self.available:
            try:
                await self._envoyer(False)
            except Exception as erreur:              # relais injoignable : nouvel essai dans une minute
                _LOGGER.warning("radiateur : relais non éteint (%s)", erreur)
        if self._sortie_fin is not None:             # encore sans réponse
            self._reprise = async_call_later(self.hass, REPRISE_SORTIE_S, self._eteindre_en_sortant)

    @callback
    def _annuler_reprise(self):
        if self._reprise is not None:
            self._reprise()
            self._reprise = None

    @callback
    def _abandonner_sortie(self):
        """Tête retirée : plus aucune reprise d'ici. Le relais reste noté, l'arrêt ou le rechargement de l'intégration prend la suite."""
        self._annuler_reprise()
        self._sortie_fin = None

    @callback
    def _finir_sortie(self):
        self._annuler_reprise()
        if self._sortie_fin is not None:
            self._sortie_fin = None
            self.hass.data.get(CLE_RADIATEURS_EN_SORTIE, set()).discard(self._relais)

    async def _appliquer_sans_erreur(self):
        try:
            await self._appliquer()
        except Exception as erreur:          # relais injoignable : réessayé au prochain relevé du thermomètre
            _LOGGER.warning("radiateur : relais non commandé (%s)", erreur)
        self.async_write_ha_state()

    # ------------------------------------------------------------------ commandes
    @property
    def _en_essai(self):
        return bool(self.hass.data.get(CLE_ESSAI_RADIATEURS)) and not self.moteur.observation

    @property
    def _autorisee(self):
        """Seuls moments où un ordre peut allumer ce relais."""
        return self.moteur.commande_radiateurs or self._en_essai

    def _refuser_sans_pilotage(self):
        if self.moteur.observation:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="radiateur_observation")
        if not self._autorisee:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="radiateur_simulation")
        self._essayee = self._en_essai

    async def _commander_relais(self, ferme):
        """Ferme ou ouvre le relais s'il n'est pas déjà dans cet état ; une erreur du relais remonte à l'appelant."""
        if (self._etat_relais == STATE_ON) == ferme:
            return
        if not self.available:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="radiateur_indisponible")
        await self._envoyer(ferme)
        if ferme and not self._autorisee:            # pilotage réel éteint pendant que l'ordre attendait son tour dans la file radio
            await self._envoyer(False)

    async def _envoyer(self, ferme):
        try:
            await file_radio_ha.obtenir(self.hass).appeler("switch", "turn_on" if ferme else "turn_off",
                                                           {"entity_id": self._relais}, blocking=True, context=self._context)
        except HomeAssistantError:
            raise
        except Exception as erreur:
            raise HomeAssistantError("le relais du radiateur n'a pas répondu : %s" % erreur) from erreur

    @property
    def relais_ferme_reel(self):
        return self._etat_relais == STATE_ON

    @property
    def commandee(self):
        """Le radiateur suit un ordre de Redoux ou de l'essai. Sinon il appartient à un autre chauffage : le délestage l'ignore."""
        return self.moteur.commande_radiateurs or (self._essayee and self._en_essai)

    def relais_voulu(self):
        """Ce que demande la consigne (ouvert si le mode est « arrêt »), délestage mis à part. Pendant une attente, un thermostat
        simple entre ses deux seuils veut toujours chauffer : le relais ouvert ne vient pas de lui."""
        avant = self.relais_ferme_reel or (self.moteur.delestage is not None and self.moteur.delestage.en_attente(self))
        return self._mode == HVACMode.HEAT and bool(rad.relais_ferme(
            self._consigne, self._ouverture, self._fermeture, self.current_temperature, avant))

    async def suivre_delestage(self):
        if self.commandee:
            await self._appliquer_sans_erreur()

    async def _appliquer(self):
        """Met le relais dans l'état que décide la consigne, si la puissance de la maison le permet."""
        ferme = self.relais_voulu()
        if ferme and self.moteur.delestage is not None and not self.moteur.delestage.peut_chauffer(self):
            ferme = False
        await self._commander_relais(ferme)

    async def async_set_temperature(self, **kwargs):
        consigne = _nombre(kwargs.get(ATTR_TEMPERATURE))
        if consigne is None:
            return
        self._refuser_sans_pilotage()
        self._consigne = min(max(consigne, self._attr_min_temp), self._attr_max_temp)
        self.async_write_ha_state()
        await self._appliquer()
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        self._refuser_sans_pilotage()
        self._mode = HVACMode(hvac_mode)
        self.async_write_ha_state()
        await self._appliquer()
        self.async_write_ha_state()


class UnitePac(ClimateEntity, RestoreEntity):
    """Tête virtuelle d'une unité de pompe à chaleur : la consigne du moteur, la température de la pièce, et si l'unité chauffe.
    Masquée des tableaux de bord : elle ne commande rien et ferait double emploi avec le vrai thermostat de l'unité."""

    _attr_has_entity_name = False
    _attr_entity_registry_visible_default = False
    _attr_should_poll = False
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_hvac_mode = HVACMode.HEAT
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_target_temperature_step = rad.PAS_CONSIGNE_C
    _attr_min_temp = rad.CONSIGNE_MIN_C
    _attr_max_temp = rad.CONSIGNE_MAX_C
    _attr_icon = "mdi:air-conditioner"

    def __init__(self, entry, moteur, cle, rang, nom, unite, sonde):
        self.entry = entry
        self.moteur = moteur
        self.entity_id = pac.entite_tete(cle, rang)
        self._attr_unique_id = "%s_%s" % (entry.entry_id, pac.suffixe_tete(cle, rang))
        self.nom_usage = nom                  # en français : le moteur cite ce nom dans ses messages
        self._attr_name = langues.de(moteur.hass, DOMAIN)(nom)
        self._unite = unite
        self._sonde = sonde
        self._attr_target_temperature = None

    @property
    def current_temperature(self):
        etat = self.hass.states.get(self._sonde) if self._sonde else None
        return None if etat is None else _nombre(etat.state)

    @property
    def hvac_action(self):
        return HVACAction.HEATING if self.moteur.pac is not None and self.moteur.pac.chauffe(self._unite) else HVACAction.IDLE

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        ancien = await self.async_get_last_state()
        if ancien is not None:
            self._attr_target_temperature = _nombre(ancien.attributes.get(ATTR_TEMPERATURE))
        # Les voisines comptent aussi : l'une d'elles peut mettre celle-ci en veille.
        suivis = [u.entite for u in pac_ha.unites_de_entree(self.entry)] + ([self._sonde] if self._sonde else [])
        self.async_on_remove(async_track_state_change_event(self.hass, suivis, self._sur_changement))

    @callback
    def _sur_changement(self, _evenement):
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs):
        if self.moteur.observation:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unite_observation")
        consigne = _nombre(kwargs.get(ATTR_TEMPERATURE))
        if consigne is not None:
            self._attr_target_temperature = min(max(consigne, self._attr_min_temp), self._attr_max_temp)
            self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        """Un seul mode : rien à changer (le moteur le renvoie parfois avec sa consigne)."""


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    voulus = set()
    if pac.est_pac(entry.options):
        for sous_id, cle, titre, donnees in pieces_de(entry):
            entites = [UnitePac(entry, moteur, cle, rang, pac.nom_unite(donnees.get("nom") or titre, rang), unite, donnees.get("sonde"))
                       for rang, unite in enumerate(pac.unites_de_piece(donnees), start=1)]
            voulus.update(e._attr_unique_id for e in entites)
            if entites:
                async_add_entities(entites, config_subentry_id=sous_id)
    if rad.est_electrique(entry.options):
        for sous_id, cle, titre, donnees in pieces_de(entry):
            entites = []
            for rang, relais in enumerate(rad.relais_de_piece(donnees), start=1):
                nom = rad.nom_tete(donnees.get("nom") or titre, rang)
                e = RadiateurElectrique(entry, moteur, cle, rang, nom, relais, donnees.get("sonde"))
                voulus.add(e._attr_unique_id)
                entites.append(e)
            if entites:
                async_add_entities(entites, config_subentry_id=sous_id)
    nettoyer_registre(hass, entry, "climate", voulus)
