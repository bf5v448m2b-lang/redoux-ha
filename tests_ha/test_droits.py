"""Droits des services (relecture HACS) : ce qui change la configuration est réservé aux administrateurs ; la semaine
reste modifiable par toute la maison."""
import pytest
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from custom_components.chauffage_predictif import programme
from custom_components.chauffage_predictif.const import DOMAIN

from .test_programme import installer, stockage_en_memoire  # noqa: F401


async def appeler(hass, service, donnees, personne):
    return await hass.services.async_call(DOMAIN, service, donnees, blocking=True, return_response=True,
                                          context=Context(user_id=personne.id if personne else None))


@pytest.mark.parametrize("active", [True, False])
async def test_fonction_reservee_aux_administrateurs(hass, hass_read_only_user, active):
    entree = await installer(hass)
    avant = dict(entree.options)
    with pytest.raises(Unauthorized):
        await appeler(hass, "fonction_regler", {"cle": "essais", "active": active}, hass_read_only_user)
    assert dict(entree.options) == avant


async def test_fonction_ouverte_a_l_administrateur(hass, hass_admin_user):
    await installer(hass)
    assert isinstance(await appeler(hass, "fonction_regler", {"cle": "essais", "active": True}, hass_admin_user), dict)
    await hass.async_block_till_done()


async def test_premier_enregistrement_reserve_puis_semaine_ouverte(hass, hass_read_only_user, hass_admin_user):
    entree = await installer(hass)
    lecture = await hass.services.async_call(DOMAIN, "programme_lire", {}, blocking=True, return_response=True)
    zone = lecture["zones"][0]["code"]
    grille = lecture["grilles"][zone]
    avant, entrees = dict(entree.options), len(hass.config_entries.async_entries())
    with pytest.raises(ServiceValidationError) as err:
        await appeler(hass, "programme_enregistrer", {"zone": zone, "grille": grille}, hass_read_only_user)
    assert err.value.translation_key == "programme_administrateur"
    assert dict(entree.options) == avant and len(hass.config_entries.async_entries()) == entrees      # rien créé, rien changé
    await appeler(hass, "programme_enregistrer", {"zone": zone, "grille": grille}, hass_admin_user)
    apres = dict(entree.options)
    assert programme.entite_programme(entree) is not None
    reponse = await appeler(hass, "programme_enregistrer", {"zone": zone, "grille": grille}, hass_read_only_user)
    assert "evenements" in reponse and dict(entree.options) == apres      # la semaine seulement


async def test_automatisation_sans_utilisateur(hass):
    """Une automatisation n'a pas d'utilisateur : acceptée, comme par les services d'administration de Home Assistant."""
    await installer(hass)
    lecture = await hass.services.async_call(DOMAIN, "programme_lire", {}, blocking=True, return_response=True)
    zone = lecture["zones"][0]["code"]
    grille = lecture["grilles"][zone]
    assert "evenements" in await appeler(hass, "programme_enregistrer", {"zone": zone, "grille": grille}, None)
