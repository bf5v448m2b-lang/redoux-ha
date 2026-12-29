"""Pilotage réel éteint (relecture HACS) : un autre chauffage peut se servir de la chaudière aussi longtemps qu'il veut,
l'intégration n'envoie rien au relais ni aux têtes et le signale seulement."""
import pytest

from .banc_monde import Banc, pousser_monde


@pytest.mark.parametrize("nom_fiche", ["mixte_relais", "radiateurs_3_pieces"])
async def test_autre_chauffage_jamais_coupe(hass, freezer, hass_storage, nom_fiche):
    async with Banc(hass, freezer, hass_storage, nom_fiche, "actif", "off", 2) as banc:
        relais = banc.entree.options["chaudiere"]["relais"]
        await banc.avancer_jusqu(600)
        assert banc.appels == [] or not [a for a in banc.appels if a[1] in ("switch", "climate", "number")]
        banc.monde.appeler("switch", "turn_on", {"entity_id": relais}, False)       # l'autre chauffage allume la chaudière
        pousser_monde(hass, banc.monde)
        await hass.async_block_till_done()
        await banc.avancer_jusqu(600 + 45 * 60)
        assert banc.moteur.erreurs.total == 0, banc.moteur.erreurs.liste()
        assert hass.states.get(relais).state == "on"
        assert not [a for a in banc.appels if a[1] in ("switch", "climate", "number")]
        assert len([a for a in banc.appels if a[1:3] == ["persistent_notification", "create"]
                    and "hors_pilotage" in str(a[3].get("notification_id"))]) == 1
        await hass.config_entries.async_unload(banc.entree.entry_id)
