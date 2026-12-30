"""Simulation (seconde relecture HACS) : désactiver, supprimer ou ne pas réussir à démarrer l'intégration n'envoie rien aux
relais tant que « Pilotage réel » est éteint. Ils appartiennent à un autre chauffage."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.exceptions import ConfigEntryError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.chauffage_predictif import decisions, moteur_ha
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, CLE_MEMOIRE_VEILLE
from custom_components.chauffage_predictif.memoire import CLE_TEMOIN_PILOTAGE
from custom_components.chauffage_predictif.moteur_ha import MoteurHA

from . import test_radiateurs_electriques as tr
from .conftest import creer_entree
from .test_cycle_vie import PILOTAGE, RELAIS, appels_relais, ids_reparations, simuler_relais, stocker_memoire
from .test_delestage import COMPTEUR, compteur
from .test_integration import installer

GESTES = ("desactiver", "supprimer", "echec")
NOM_MEMOIRE = decisions.NOM_MEMOIRE_REGULATEUR


async def demarrer_en_echec(hass, entree):
    async def echec(self):
        raise ConfigEntryError("panne simulée")
    with patch.object(MoteurHA, "async_demarrer", echec):
        assert not await hass.config_entries.async_setup(entree.entry_id)
        await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.SETUP_ERROR


async def arreter(hass, entree, geste):
    if geste == "desactiver":
        assert await hass.config_entries.async_set_disabled_by(entree.entry_id, ConfigEntryDisabler.USER)
    elif geste == "supprimer":
        await hass.config_entries.async_remove(entree.entry_id)
    else:                                                   # déjà chargée : on l'arrête, puis elle ne redémarre pas
        assert await hass.config_entries.async_unload(entree.entry_id)
        await demarrer_en_echec(hass, entree)
    await hass.async_block_till_done()


@pytest.mark.parametrize("geste", GESTES)
async def test_simulation_chaudiere_jamais_coupee(hass, services_simules, geste):
    entree, moteur = await installer(hass, "actif")
    assert not moteur.pilotage_reel
    turn_off = simuler_relais(hass, "on")
    await arreter(hass, entree, geste)
    assert turn_off == [] and hass.states.get(RELAIS).state == "on"
    assert not [i for i in ids_reparations(hass) if i.startswith("chauffage_arrete")]


@pytest.mark.parametrize("geste", GESTES)
async def test_simulation_radiateurs_jamais_coupes(hass, services_simules, geste):
    entree, appels = await tr.installer(hass, services_simules, etat="on")
    await arreter(hass, entree, geste)
    assert appels == [] and hass.states.get(tr.R_BUREAU).state == "on"
    assert not [i for i in ids_reparations(hass) if i.startswith("chauffage_arrete")]


@pytest.mark.parametrize("geste", GESTES)
async def test_pilotage_reel_chaudiere_coupee(hass, services_simules, geste):
    entree, moteur = await installer(hass, "actif")
    moteur.ecrire_reglage(PILOTAGE, "on")
    await hass.async_block_till_done()
    assert await moteur.async_attendre_repos()
    turn_off = simuler_relais(hass, "on")
    await arreter(hass, entree, geste)
    assert len(appels_relais(turn_off)) == 1 and "chauffage_arrete" in ids_reparations(hass)


@pytest.mark.parametrize("geste", GESTES)
async def test_pilotage_reel_tout_juste_quitte(hass, services_simules, geste):
    """Le moteur attend encore que le relais réponde « éteint » : l'arrêt est envoyé une dernière fois."""
    entree, moteur = await installer(hass, "actif")
    memoire = dict(moteur.attributs(NOM_MEMOIRE) or {}, relais_sortie=dt_util.utcnow().isoformat())
    moteur.bus.ecrire(NOM_MEMOIRE, "ok", memoire)
    turn_off = simuler_relais(hass, "on")
    await arreter(hass, entree, geste)
    assert len(appels_relais(turn_off)) == 1


async def test_supprimer_apres_coup_ne_recoupe_pas(hass, hass_storage, services_simules):
    """Relais coupé une fois à l'arrêt ; rallumé depuis par la personne ou un autre chauffage, il n'est plus touché."""
    entree, moteur = await installer(hass, "actif")
    moteur.ecrire_reglage(PILOTAGE, "on")
    await hass.async_block_till_done()
    turn_off = simuler_relais(hass, "on")
    await arreter(hass, entree, "desactiver")
    assert len(appels_relais(turn_off)) == 1
    hass.data.pop(moteur_ha.CLE_RELAIS_RENDUS)              # Home Assistant redémarré entre-temps
    await arreter(hass, entree, "supprimer")
    assert len(appels_relais(turn_off)) == 1


async def test_supprimer_apres_un_demarrage_en_echec_ne_recoupe_pas(hass, hass_storage, services_simules):
    stocker_memoire(hass_storage, "0.5.3", "on")
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    turn_off = simuler_relais(hass, "on")
    await demarrer_en_echec(hass, entree)
    assert len(appels_relais(turn_off)) == 1
    await arreter(hass, entree, "supprimer")
    assert len(appels_relais(turn_off)) == 1


@pytest.mark.parametrize("geste", GESTES)
async def test_radiateur_laisse_en_eco_est_coupe(hass, services_simules, geste):
    """Après la sortie du pilotage réel, la tête tient encore la consigne Éco : sans Redoux, ce radiateur chaufferait sans fin."""
    entree, appels = await tr.installer(hass, services_simules)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": tr.TETE_SEJOUR_1, "temperature": 21}, blocking=True)
    assert appels == [("on", tr.R_SEJOUR_1)]
    hass.states.async_set(tr.R_BUREAU, "on")                # celui-ci est allumé par un autre chauffage
    await hass.async_block_till_done()
    await arreter(hass, entree, geste)
    assert appels == [("on", tr.R_SEJOUR_1), ("off", tr.R_SEJOUR_1)] and hass.states.get(tr.R_BUREAU).state == "on"


async def test_delestage_en_simulation_ne_touche_pas_un_autre_chauffage(hass, services_simules, freezer):
    compteur(hass, 9000)
    entree = tr.entree_electrique("actif")
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=dict(
        entree.options, delestage={"active": True, "compteur": COMPTEUR, "limite_w": 5000, "puissance_w": 1500}))
    tr.monter_relais(hass, "on")
    eteints = async_mock_service(hass, "switch", "turn_off")
    assert await hass.config_entries.async_setup(entree.entry_id)
    appels = tr.services_relais(hass)
    await hass.async_block_till_done()
    for _ in range(4):
        freezer.tick(dt.timedelta(seconds=30))
        compteur(hass, 9000)
        await hass.async_block_till_done()
    assert eteints == [] and appels == []
    # Pilotage réel allumé : les mêmes radiateurs sont à Redoux, le délestage joue.
    entree.runtime_data.bus.poser_reglage(PILOTAGE, "on")
    freezer.tick(dt.timedelta(seconds=30))
    compteur(hass, 9000)
    await hass.async_block_till_done()
    assert [a for a in appels if a[0] == "off"]
    await hass.config_entries.async_unload(entree.entry_id)


@pytest.mark.parametrize("pilotage, coupe", [("off", False), ("on", True)])
async def test_configuration_invalide(hass, services_simules, pilotage, coupe):
    entree, moteur = await installer(hass, "actif")
    moteur.bus.poser_reglage(PILOTAGE, pilotage)
    await hass.async_block_till_done()
    assert await moteur.async_attendre_repos()
    turn_off = simuler_relais(hass, "on")
    regulateur = moteur.modules["regulateur"]
    with patch.object(regulateur, "ERREURS_FICHE", ["erreur simulée"]), patch.object(regulateur, "relais_fiche_invalide", lambda: RELAIS):
        await hass.async_add_executor_job(regulateur.arret_fiche_invalide)
    assert bool(appels_relais(turn_off)) is coupe
    await hass.config_entries.async_unload(entree.entry_id)


async def changer(hass, entree, **options):
    hass.config_entries.async_update_entry(entree, options=dict(entree.options, **options))
    await hass.async_block_till_done()
    assert await entree.runtime_data.async_attendre_repos()


@pytest.mark.parametrize("pilotage", ["on", "off"])
@pytest.mark.parametrize("changement", ["observation", "relais"])
async def test_relais_abandonne_par_un_reglage(hass, services_simules, changement, pilotage):
    """Pilotage réel : un relais allumé que Redoux ne commandera plus est éteint. Simulation : il n'est pas touché."""
    entree, moteur = await installer(hass, "actif")
    moteur.ecrire_reglage(PILOTAGE, pilotage)
    await hass.async_block_till_done()
    assert await moteur.async_attendre_repos()
    turn_off = simuler_relais(hass, "on")
    await changer(hass, entree, notes="autre réglage")                              # réglage sans rapport : rien n'est coupé ici
    assert await moteur_ha.async_couper_relais_abandonnes(hass, entree) is False
    turn_off.clear()
    autre = {"mode": "observation"} if changement == "observation" else {
        "chaudiere": dict(entree.options["chaudiere"], relais="switch.test_autre")}
    await changer(hass, entree, **autre)
    assert bool(appels_relais(turn_off)) is (pilotage == "on")
    assert not [i for i in ids_reparations(hass) if i.startswith("chauffage_arrete")]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_radiateur_en_eco_eteint_au_passage_en_observation(hass, services_simules):
    entree, appels = await tr.installer(hass, services_simules)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": tr.TETE_SEJOUR_1, "temperature": 21}, blocking=True)
    hass.states.async_set(tr.R_BUREAU, "on")                # allumé par un autre chauffage
    await changer(hass, entree, mode="observation")
    assert appels == [("on", tr.R_SEJOUR_1), ("off", tr.R_SEJOUR_1)] and hass.states.get(tr.R_BUREAU).state == "on"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_memoire_illisible_la_veille_fait_foi(hass, hass_storage, services_simules):
    veille = stocker_memoire(hass_storage, "0.5.3", "on")
    hass_storage[CLE_MEMOIRE]["data"] = {"contenu": "illisible"}
    hass_storage[CLE_MEMOIRE_VEILLE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE_VEILLE,
                                        "data": {"jour": "2000-01-01", "donnees": veille}}
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    turn_off = simuler_relais(hass, "on")
    await demarrer_en_echec(hass, entree)
    assert len(appels_relais(turn_off)) == 1


def test_pilotait_d_apres_la_memoire():
    maintenant = dt.datetime(2055, 1, 1, 12, tzinfo=dt.timezone.utc)

    def contenu(v=None, **memoire):
        return {"reglages": {PILOTAGE: {"v": v}}, "cles": {NOM_MEMOIRE: {"v": "ok", "a": memoire}}}
    il_y_a = lambda minutes: (maintenant - dt.timedelta(minutes=minutes)).isoformat()
    assert decisions.pilotait(contenu("on"), maintenant)
    assert decisions.pilotait(contenu("off", reel_prec=True), maintenant)
    assert decisions.pilotait(contenu("off", relais_sortie=il_y_a(14)), maintenant)
    assert not decisions.pilotait(contenu("off", relais_sortie=il_y_a(16)), maintenant)
    assert not decisions.pilotait(contenu("off", reel_prec=False, relais_sortie=None), maintenant)
    for vide in (None, {}, {"reglages": {}, "cles": {}}, "illisible"):
        assert not decisions.pilotait(vide, maintenant)


# ------------------------------------------------------------------ mémoire perdue : le témoin du pilotage
def poser_temoin(hass_storage, pilotage, quitte_le=None):
    hass_storage[CLE_TEMOIN_PILOTAGE] = {"version": 1, "minor_version": 1, "key": CLE_TEMOIN_PILOTAGE,
                                         "data": {"pilotage": pilotage, "quitte_le": quitte_le}}


async def test_temoin_suit_l_interrupteur(hass, hass_storage, services_simules):
    entree, moteur = await installer(hass, "actif")
    assert CLE_TEMOIN_PILOTAGE not in hass_storage                                  # simulation : rien à écrire
    for valeur in ("on", "off"):
        moteur.ecrire_reglage(PILOTAGE, valeur)
        await hass.async_block_till_done()
        assert hass_storage[CLE_TEMOIN_PILOTAGE]["data"]["pilotage"] is (valeur == "on")
        assert hass_storage[CLE_MEMOIRE]["data"]["reglages"][PILOTAGE]["v"] == valeur       # écrit sans attendre 5 minutes
    assert hass_storage[CLE_TEMOIN_PILOTAGE]["data"]["quitte_le"]
    await hass.config_entries.async_remove(entree.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[CLE_TEMOIN_PILOTAGE]["data"] == {"pilotage": False, "quitte_le": None}


@pytest.mark.parametrize("memoire", ["absente", "illisible"])
@pytest.mark.parametrize("pilotage", [True, False])
async def test_memoire_perdue_le_temoin_fait_foi(hass, hass_storage, services_simules, memoire, pilotage):
    """Ni mémoire ni copie de la veille : le relais n'est coupé que si Redoux pilotait, au démarrage réussi comme en échec."""
    def perdre():
        poser_temoin(hass_storage, pilotage, None if pilotage else "2000-01-01T10:00:00+00:00")
        hass_storage.pop(CLE_MEMOIRE, None)
        if memoire == "illisible":
            stocker_memoire(hass_storage)
            hass_storage[CLE_MEMOIRE]["data"] = {"contenu": "illisible"}
    perdre()
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    turn_off = simuler_relais(hass, "on")
    await demarrer_en_echec(hass, entree)
    assert bool(appels_relais(turn_off)) is pilotage
    turn_off.clear()
    perdre()
    assert await hass.config_entries.async_reload(entree.entry_id)
    turn_off = simuler_relais(hass, "on")
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    assert await moteur.async_attendre_repos()
    await moteur.appuyer("recalculer")
    await hass.async_block_till_done()
    assert not moteur.pilotage_reel
    sortie = moteur.attributs(NOM_MEMOIRE).get("relais_sortie")
    assert bool(appels_relais(turn_off)) is pilotage and bool(sortie) is pilotage
    assert hass_storage[CLE_TEMOIN_PILOTAGE]["data"]["pilotage"] is False
    await hass.config_entries.async_unload(entree.entry_id)
