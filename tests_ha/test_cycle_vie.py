"""Cycle de vie : code chargé, copie de la mémoire avant mise à jour, relais coupé quand l'entrée est désactivée,
supprimée ou ne démarre pas."""
import copy
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import issue_registry as ir

from custom_components.chauffage_predictif import moteur_ha, version_code
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, DOMAIN
from custom_components.chauffage_predictif.diagnostics import async_get_config_entry_diagnostics
from custom_components.chauffage_predictif.moteur_ha import MoteurHA

from .conftest import creer_entree
from .test_integration import installer

RELAIS = "switch.test_chaudiere"
CLE_AVANT_MAJ = DOMAIN + ".memoire_avant_maj_"


def ids_reparations(hass):
    return sorted(i for (d, i) in ir.async_get(hass).issues if d == DOMAIN)


PILOTAGE = "input_boolean.chauffage_pilotage_reel"


def stocker_memoire(hass_storage, version=None, pilotage=None):
    donnees = {"version_moteur": 1, "cles": {}, "reglages": {}, "enregistre_le": "2000-01-01T10:00:00+00:00"}
    if pilotage is not None:
        donnees["reglages"][PILOTAGE] = {"v": pilotage, "a": {}, "maj": "2000-01-01T10:00:00+00:00"}
    if version is not None:
        donnees["version_integration"] = version
    hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": donnees}
    return donnees


# ---------------------------------------------------------------------------------------------------------------
# E2 / P13 : code chargé
# ---------------------------------------------------------------------------------------------------------------

async def test_code_identique_aucune_reparation(hass, services_simules):
    entree, moteur = await installer(hass)
    assert moteur.classement_code == version_code.IDENTIQUE
    infos = moteur.infos_code()
    assert infos["redemarrage_necessaire"] is False and infos["version_integration"] == "0.5.5"
    assert len(infos["empreinte_moteur"]) == 16
    assert "redemarrage_necessaire" not in ids_reparations(hass)
    assert moteur.etat_complet()["code"] == infos
    diag = await async_get_config_entry_diagnostics(hass, entree)
    assert diag["versions"]["code"] == infos


async def test_colle_changee_reparation_et_instantane(hass, services_simules):
    entree, moteur = await installer(hass)
    empreinte_avant = moteur.infos_code()["empreinte_moteur"]
    snapshot = hass.data[DOMAIN][moteur_ha.CLE_CODE_DEMARRAGE]
    disque_reel = version_code.lire_fichiers(version_code.DOSSIER_PAQUET)
    # Le disque reçoit une mise à jour de la colle ET du module « gaz » ; l'instantané garde la version du démarrage,
    # marquée d'une sentinelle pour reconnaître le module chargé.
    disque = dict(disque_reel)
    disque["__init__.py"] = disque_reel["__init__.py"] + b"\n# mise a jour\n"
    disque["moteur/gaz.py"] = disque_reel["moteur/gaz.py"] + b"\nVERSION_DISQUE = 1\n"
    snapshot["moteur/gaz.py"] = disque_reel["moteur/gaz.py"] + b"\nSENTINELLE_INSTANTANE = 42\n"
    with patch.object(version_code, "lire_fichiers", return_value=disque):
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
        moteur = entree.runtime_data
        assert moteur.classement_code == version_code.COLLE_OU_FICHE
        assert moteur.infos_code()["redemarrage_necessaire"] is True
        assert getattr(moteur.modules["gaz"], "SENTINELLE_INSTANTANE", None) == 42      # instance de l'instantané
        assert not hasattr(moteur.modules["gaz"], "VERSION_DISQUE")
        assert "redemarrage_necessaire" in ids_reparations(hass)
        assert moteur.infos_code()["empreinte_moteur"] != empreinte_avant
        # Les rechargements suivants gardent la réparation.
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
        assert "redemarrage_necessaire" in ids_reparations(hass)
    # Le disque redevient identique à l'instantané : la réparation est effacée.
    snapshot["moteur/gaz.py"] = disque_reel["moteur/gaz.py"]
    assert await hass.config_entries.async_reload(entree.entry_id)
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    assert moteur.classement_code == version_code.IDENTIQUE
    assert "redemarrage_necessaire" not in ids_reparations(hass)
    assert not hasattr(moteur.modules["gaz"], "SENTINELLE_INSTANTANE")


async def test_moteur_seul_changé_pas_de_reparation(hass, services_simules):
    entree, moteur = await installer(hass)
    disque_reel = version_code.lire_fichiers(version_code.DOSSIER_PAQUET)
    disque = dict(disque_reel)
    disque["moteur/gaz.py"] = disque_reel["moteur/gaz.py"] + b"\nVERSION_DISQUE = 1\n"
    with patch.object(version_code, "lire_fichiers", return_value=disque):
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
    assert entree.runtime_data.classement_code == version_code.MOTEUR_SEUL
    assert entree.runtime_data.infos_code()["redemarrage_necessaire"] is False
    assert "redemarrage_necessaire" not in ids_reparations(hass)


# ---------------------------------------------------------------------------------------------------------------
# P10 : copie de la mémoire avant mise à jour
# ---------------------------------------------------------------------------------------------------------------

async def test_memoire_ancienne_version_copiee(hass, hass_storage, services_simules):
    ancienne = stocker_memoire(hass_storage, "0.1.0")
    entree, moteur = await installer(hass)
    copie = hass_storage[CLE_AVANT_MAJ + "0.1.0"]["data"]
    assert copie == ancienne                                     # copie identique, avant toute réécriture
    assert moteur.memoire.copie_avant_maj == CLE_AVANT_MAJ + "0.1.0"
    # L'enregistrement courant porte maintenant la nouvelle version ; la copie reste intacte.
    await moteur.memoire.async_sauver()
    assert hass_storage[CLE_MEMOIRE]["data"]["version_integration"] == "0.5.5"
    assert hass_storage[CLE_AVANT_MAJ + "0.1.0"]["data"] == ancienne
    # Même version au rechargement suivant : aucune nouvelle copie.
    assert await hass.config_entries.async_reload(entree.entry_id)
    await hass.async_block_till_done()
    copies = [k for k in hass_storage if k.startswith(CLE_AVANT_MAJ)]
    assert copies == [CLE_AVANT_MAJ + "0.1.0"]
    assert entree.runtime_data.memoire.copie_avant_maj is None


async def test_memoire_meme_version_pas_de_copie(hass, hass_storage, services_simules):
    stocker_memoire(hass_storage, "0.5.5")
    await installer(hass)
    assert [k for k in hass_storage if k.startswith(CLE_AVANT_MAJ)] == []


async def test_memoire_sans_version_copiee_comme_inconnue(hass, hass_storage, services_simules):
    ancienne = stocker_memoire(hass_storage, None)
    await installer(hass)
    assert hass_storage[CLE_AVANT_MAJ + "inconnue"]["data"] == ancienne


async def test_memoire_nouvelle_installation_pas_de_copie(hass, hass_storage, services_simules):
    await installer(hass)
    assert [k for k in hass_storage if k.startswith(CLE_AVANT_MAJ)] == []


# ---------------------------------------------------------------------------------------------------------------
# P11 / D7 : relais coupé
# ---------------------------------------------------------------------------------------------------------------

def espion_couper():
    """Espion de `async_couper_relais` : liste des valeurs renvoyées."""
    original = moteur_ha.async_couper_relais
    retours = []

    async def espion(hass, entry):
        retour = await original(hass, entry)
        retours.append(retour)
        return retour
    return patch.object(moteur_ha, "async_couper_relais", espion), retours


def simuler_relais(hass, etat):
    """Pose le relais dans l'état voulu et remplace `switch.turn_off` par un simulateur (la plateforme `switch`, chargée
    par l'intégration, réenregistre le vrai service) ; renvoie la liste des appels."""
    hass.states.async_set(RELAIS, etat)
    return async_mock_service(hass, "switch", "turn_off")


def appels_relais(services_simules):
    res = []
    for appel in services_simules:
        if appel.data.get("entity_id") == RELAIS:
            res.append(appel)
    return res


async def test_desactivation_coupe_le_relais(hass, services_simules):
    entree, moteur = await installer(hass, "actif")
    moteur.ecrire_reglage(PILOTAGE, "on")
    await hass.async_block_till_done()
    turn_off = simuler_relais(hass, "on")
    patcher, retours = espion_couper()
    with patcher:
        assert await hass.config_entries.async_set_disabled_by(entree.entry_id, ConfigEntryDisabler.USER)
        await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.NOT_LOADED
    assert retours == [True]
    assert len(appels_relais(turn_off)) == 1
    assert "chauffage_arrete" in ids_reparations(hass)
    # Réactivation : le démarrage réussi efface la réparation.
    assert await hass.config_entries.async_set_disabled_by(entree.entry_id, None)
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED
    assert "chauffage_arrete" not in ids_reparations(hass)


async def test_desactivation_relais_deja_eteint_rien(hass, services_simules):
    entree, moteur = await installer(hass, "actif")
    turn_off = simuler_relais(hass, "off")
    assert await hass.config_entries.async_set_disabled_by(entree.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert appels_relais(turn_off) == []
    assert "chauffage_arrete" not in ids_reparations(hass)


async def test_rechargement_ne_coupe_pas(hass, services_simules):
    entree, moteur = await installer(hass, "actif")
    simuler_relais(hass, "on")
    patcher, retours = espion_couper()
    with patcher:
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
    assert retours == []                                          # la fonction n'a même pas été appelée
    assert "chauffage_arrete" not in ids_reparations(hass)


async def test_observation_ne_coupe_rien(hass, services_simules):
    entree, moteur = await installer(hass, "observation")
    turn_off = simuler_relais(hass, "on")
    patcher, retours = espion_couper()
    with patcher:
        assert await hass.config_entries.async_set_disabled_by(entree.entry_id, ConfigEntryDisabler.USER)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_remove(entree.entry_id) is not None
        await hass.async_block_till_done()
    assert retours == [False]                                     # appelée à la désactivation : refusée ; plus à la suppression
    assert turn_off == []
    assert ids_reparations(hass) == []


async def test_suppression_coupe_le_relais(hass, services_simules):
    entree, moteur = await installer(hass, "actif")
    moteur.ecrire_reglage(PILOTAGE, "on")
    await hass.async_block_till_done()
    turn_off = simuler_relais(hass, "on")
    await hass.config_entries.async_remove(entree.entry_id)
    await hass.async_block_till_done()
    assert len(appels_relais(turn_off)) == 1
    assert ids_reparations(hass) == ["chauffage_arrete"]


async def test_commande_aucune_pas_de_relais(hass, services_simules):
    entree = creer_entree("radiateurs_3_pieces", "actif")
    options = copy.deepcopy(dict(entree.options))
    options["chaudiere"] = {"commande": "aucune"}
    assert moteur_ha.relais_a_couper(type("E", (), {"options": options})()) is None


async def test_echec_de_demarrage_coupe_le_relais(hass, hass_storage, services_simules):
    stocker_memoire(hass_storage, "0.5.3", "on")
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    turn_off = simuler_relais(hass, "on")

    async def echec(self):
        raise ConfigEntryError("panne simulée")
    with patch.object(MoteurHA, "async_demarrer", echec):
        assert not await hass.config_entries.async_setup(entree.entry_id)
        await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.SETUP_ERROR
    assert len(appels_relais(turn_off)) == 1
    assert "chauffage_arrete" in ids_reparations(hass)


async def test_echec_de_demarrage_en_observation_ne_coupe_rien(hass, services_simules):
    entree = creer_entree("radiateurs_3_pieces", "observation")
    entree.add_to_hass(hass)
    turn_off = simuler_relais(hass, "on")

    async def echec(self):
        raise ConfigEntryError("panne simulée")
    with patch.object(MoteurHA, "async_demarrer", echec):
        assert not await hass.config_entries.async_setup(entree.entry_id)
    assert appels_relais(turn_off) == []
    assert ids_reparations(hass) == []
