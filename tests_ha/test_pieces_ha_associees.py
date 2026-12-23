"""Appareils des pièces rangés d'office dans la pièce de Home Assistant du même nom ; un choix fait ensuite n'est
jamais repris."""
from homeassistant.helpers import area_registry as ar, device_registry as dr

from custom_components.chauffage_predictif import decouverte, descriptions

from .conftest import creer_entree


def test_correspondance_par_nom():
    areas = [{"area_id": "chambre", "name": "Chambre 1"}, {"area_id": "salle_de_bain", "name": "Salle de bain"},
             {"area_id": "sejour", "name": "Séjour"}, {"area_id": "a", "name": "Bureau"}, {"area_id": "b", "name": "bureau"}]
    assert decouverte.piece_ha_correspondante({"nom": "chambre 1"}, areas) == "chambre"
    assert decouverte.piece_ha_correspondante({"nom": "salle de bain"}, areas) == "salle_de_bain"
    assert decouverte.piece_ha_correspondante({"nom": "sejour"}, areas) == "sejour"
    assert decouverte.piece_ha_correspondante({"nom": "chambre"}, areas) is None        # pas de « Chambre » exacte
    assert decouverte.piece_ha_correspondante({"nom": "bureau"}, areas) is None          # deux candidates : rien
    assert decouverte.piece_ha_correspondante({"nom": "x", "zone_ha": "sejour"}, areas) == "sejour"


async def test_appareils_ranges_puis_choix_respecte(hass, services_simules):
    areas = ar.async_get(hass)
    entree = creer_entree()
    entree.add_to_hass(hass)
    titres = {s.unique_id: s.title for s in entree.subentries.values() if s.subentry_type == "piece"}
    cle, titre = next(iter(titres.items()))
    zone = areas.async_create(titre.capitalize())
    autre = areas.async_create("Grenier")
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    reg = dr.async_get(hass)
    app = reg.async_get_device_by_identifier(descriptions.identifiants_appareil(entree.entry_id, cle), entree.entry_id)
    assert app.area_id == zone.id
    assert app.name == titre and app.via_device_id is not None
    # L'utilisateur la range ailleurs : au rechargement, son choix reste.
    reg.async_update_device(app.id, area_id=autre.id)
    assert await hass.config_entries.async_reload(entree.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_device_by_identifier(descriptions.identifiants_appareil(entree.entry_id, cle), entree.entry_id).area_id == autre.id
    await hass.config_entries.async_unload(entree.entry_id)
