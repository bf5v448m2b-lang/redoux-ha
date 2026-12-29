"""Services de l'intégration (spécification, § 1.3) : schémas de saisie et appels du moteur.

Chaque service du moteur (`@service`) est exposé sous un nom court (table `SERVICES_MOTEUR` de `const.py`) ; les
champs reprennent les paramètres de la fonction du moteur. `lire_etat` (réponse seule) et `signaler_suivi` sont
réalisés par la colle."""
import datetime as dt

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from . import fonctions_ha, langues, programme
from .const import DOMAIN, ETATS_SUIVI, SERVICES_MOTEUR


def _horodatage(valeur):
    """Date saisie (objet ou texte) -> texte ISO avec fuseau (fuseau de HA si absent)."""
    if isinstance(valeur, str):
        analyse = dt_util.parse_datetime(valeur)
        if analyse is None:
            raise vol.Invalid("date illisible : %s" % valeur)
        valeur = analyse
    if not isinstance(valeur, dt.datetime):
        raise vol.Invalid("date attendue")
    if valeur.tzinfo is None:
        valeur = valeur.replace(tzinfo=dt_util.get_default_time_zone())
    return valeur.isoformat()


HORODATAGE = vol.All(vol.Any(cv.string, dt.datetime), _horodatage)
MODE_ESSAI = vol.All(cv.string, vol.Upper, vol.In(["CONFORT", "ECO"]))
QUOI = vol.In(["tout", "pertes", "solaire", "chauffe"])

SCHEMAS = {
    "essai_programmer": vol.Schema({
        vol.Required("zone"): cv.string,
        vol.Required("mode"): MODE_ESSAI,
        vol.Required("debut"): HORODATAGE,
        vol.Required("fin"): HORODATAGE,
        vol.Optional("motif"): cv.string,
    }),
    "essai_annuler": vol.Schema({
        vol.Optional("zone"): cv.string,
        vol.Optional("identifiant"): cv.string,
    }),
    "apprentissage_reinitialiser": vol.Schema({
        vol.Optional("zone"): cv.string,
        vol.Optional("quoi", default="tout"): QUOI,
        vol.Required("confirmer"): cv.boolean,
    }),
    "apprentissage_amorcer_solaire": vol.Schema({
        vol.Required("zone"): cv.string,
        vol.Required("gain"): vol.Coerce(float),
        vol.Optional("poids", default=20): vol.All(vol.Coerce(int), vol.Range(min=4)),
    }),
    "modele_dalle_ecarter": vol.Schema({
        vol.Required("depuis"): HORODATAGE,
        vol.Optional("raison", default="defaut_chauffe"): cv.string,
    }),
    "gaz_importer_heures": vol.Schema({
        vol.Required("heures"): dict,
    }),
    "piles_importer": vol.Schema({
        vol.Required("donnees"): dict,
        vol.Optional("forcer", default=False): cv.boolean,
    }),
    "recalculer": vol.Schema({}),
    "lire_etat": vol.Schema({}),
    "signaler_suivi": vol.Schema({vol.Required("etat"): vol.In(ETATS_SUIVI)}),
    # Programme de la semaine : pas des commandes de chauffage (aucune barrière du mode observation).
    "programme_enregistrer": vol.Schema({vol.Required("zone"): cv.string, vol.Required("grille"): dict}),
    "programme_lire": vol.Schema({}),
    # Fonctions facultatives du panneau (réglages de l'entrée, pas des commandes de chauffage).
    "fonctions_lire": vol.Schema({}),
    "fonction_regler": vol.Schema({vol.Required("cle"): cv.string, vol.Required("active"): cv.boolean,
                                   vol.Optional("reglages"): dict}),
}


def _moteur(hass: HomeAssistant):
    entrees = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entrees:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="moteur_absent")
    return entrees[0].runtime_data


async def _administrateur(hass, appel):
    """Vrai pour un administrateur, et pour une automatisation (aucun utilisateur), comme `async_register_admin_service`."""
    if not appel.context.user_id:
        return True
    utilisateur = await hass.auth.async_get_user(appel.context.user_id)
    return utilisateur is not None and utilisateur.is_admin


def _fabrique_service_moteur(hass, nom):
    fonction = SERVICES_MOTEUR[nom]

    async def appeler(appel: ServiceCall):
        moteur = _moteur(hass)
        donnees = dict(appel.data)
        if nom == "apprentissage_reinitialiser":
            if donnees.pop("confirmer") is not True:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="confirmation_requise")
        await moteur.executer_service(fonction, donnees)
    return appeler


def enregistrer(hass: HomeAssistant):
    """Déclare les services du domaine (une seule fois, à l'initialisation de l'intégration)."""
    for nom in SERVICES_MOTEUR:
        hass.services.async_register(DOMAIN, nom, _fabrique_service_moteur(hass, nom), schema=SCHEMAS[nom])

    async def lire_etat(appel: ServiceCall):
        return _moteur(hass).etat_complet()

    async def signaler_suivi(appel: ServiceCall):
        _moteur(hass).signaler_suivi(appel.data["etat"])

    hass.services.async_register(DOMAIN, "lire_etat", lire_etat, schema=SCHEMAS["lire_etat"],
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "signaler_suivi", signaler_suivi, schema=SCHEMAS["signaler_suivi"])

    async def programme_enregistrer(appel: ServiceCall):
        # Ouvert à toute la maison : il n'écrit que la semaine. Le tout premier enregistrement crée le calendrier du
        # programme et change la configuration : réservé à un administrateur.
        if programme.creation_necessaire(hass) and not await _administrateur(hass, appel):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="programme_administrateur")
        return await programme.async_enregistrer(hass, appel.data["zone"], appel.data["grille"])

    async def programme_lire(appel: ServiceCall):
        return await programme.async_lire(hass)

    hass.services.async_register(DOMAIN, "programme_enregistrer", programme_enregistrer,
                                 schema=SCHEMAS["programme_enregistrer"], supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "programme_lire", programme_lire, schema=SCHEMAS["programme_lire"],
                                 supports_response=SupportsResponse.ONLY)

    async def fonctions_lire(appel: ServiceCall):
        return langues.de(hass, DOMAIN).tout(await fonctions_ha.async_lire(hass))

    async def fonction_regler(appel: ServiceCall):
        return langues.de(hass, DOMAIN).tout(await fonctions_ha.async_regler(hass, appel.data["cle"], appel.data["active"], appel.data.get("reglages")))

    hass.services.async_register(DOMAIN, "fonctions_lire", fonctions_lire, schema=SCHEMAS["fonctions_lire"],
                                 supports_response=SupportsResponse.ONLY)
    # Change la configuration et recharge l'intégration : administrateurs seulement.
    async_register_admin_service(hass, DOMAIN, "fonction_regler", fonction_regler, schema=SCHEMAS["fonction_regler"],
                                 supports_response=SupportsResponse.OPTIONAL)
