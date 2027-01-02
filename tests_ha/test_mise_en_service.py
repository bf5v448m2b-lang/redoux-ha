"""Mise en service dans HA : boutons « Pile changée » toujours présents, mise en service mesurée (têtes, simulation), confirmation
d'une tête échouée, réparation « tête échouée »."""
import datetime as dt

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.chauffage_predictif import mise_en_service, reparations
from custom_components.chauffage_predictif.const import DOMAIN

from .test_integration import installer


def _options_actif(entree, echec=None, jours=4):
    tetes = mise_en_service.tetes_de_entree(entree)
    opts = dict(entree.options)
    opts["actif_depuis"] = (dt_util.utcnow() - dt.timedelta(days=jours)).isoformat()
    res = {}
    for t in tetes:
        if t["entite"] == echec:
            res[t["entite"]] = {"etat": "echoue", "raison": "La tête ne chauffe pas.", "nom": mise_en_service.libelle_tete(t)}
        else:
            res[t["entite"]] = {"etat": "reussi", "raison": "ok"}
    opts["essai_tetes"] = {"resultats": res}
    opts["mise_en_service"] = {"relais_pose": True}              # case déclarée (relais de la fiche de test)
    return tetes, opts


async def test_boutons_pile_sans_l_option_piles(hass, services_simules):
    entree, moteur = await installer(hass)
    assert not (entree.options.get("options") or {}).get("piles")
    registre = er.async_get(hass)
    boutons = [e for e in er.async_entries_for_config_entry(registre, entree.entry_id)
               if e.domain == "button" and "pile" in (e.unique_id or "")]
    suffixes = [b.unique_id for b in boutons]
    assert any("piles_tete_" in u for u in suffixes) and any("piles_thermometre_" in u for u in suffixes), suffixes
    assert not any(u.endswith("piles_annuler") for u in suffixes)         # « Annuler » reste lié à l'option
    cible = [b for b in boutons if "piles_tete_" in b.unique_id][0]
    await hass.services.async_call("button", "press", {"entity_id": cible.entity_id}, blocking=True)
    nom = "input_button." + cible.unique_id.split("piles_")[-1].join(["piles_", ""])
    appui = moteur.valeur(nom)
    assert appui is not None and str(appui).startswith("20"), (nom, appui)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_pilotage_reel_indisponible_tant_que_pas_pret(hass, services_simules):
    entree, moteur = await installer(hass, mode="actif")
    pilotage = "switch.chauffage_predictif_pilotage_reel"
    assert hass.states.get(pilotage).state == "unavailable"               # rien d'essayé, simulation inconnue
    tetes, opts = _options_actif(entree)
    hass.config_entries.async_update_entry(entree, options=opts)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mise_en_service.etat(entree.options, tetes=tetes)["etape"] == "pret"
    assert hass.states.get(pilotage).state != "unavailable"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_tete_echouee_confirmation_nommee(hass, services_simules):
    entree, moteur = await installer(hass, mode="actif")
    tetes, opts = _options_actif(entree, echec=None)
    echouee = tetes[0]["entite"]
    tetes, opts = _options_actif(entree, echec=echouee)
    hass.config_entries.async_update_entry(entree, options=opts)
    await hass.async_block_till_done(wait_background_tasks=True)
    pilotage = "switch.chauffage_predictif_pilotage_reel"
    assert hass.states.get(pilotage).state == "unavailable"               # échec non confirmé
    reparations.async_controler(hass, entree)
    ids = [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("tete_echouee_")]
    assert len(ids) == 1
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mise_en_service"})
    assert r["type"] is FlowResultType.FORM
    assert "tetes_acceptees" in [str(k) for k in r["data_schema"].schema]
    selecteur = [v for k, v in r["data_schema"].schema.items() if str(k) == "tetes_acceptees"][0]
    libelle = selecteur.config["options"][0]["label"]
    assert mise_en_service.libelle_tete(tetes[0]) in libelle and "Je continue quand même" in libelle
    assert "climate." not in libelle
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"relais_pose": True, "tetes_acceptees": [echouee]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert echouee in entree.options["mise_en_service"]["tetes_acceptees"]
    await hass.async_block_till_done(wait_background_tasks=True)
    reparations.async_controler(hass, entree)
    ids = [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("tete_echouee_")]
    assert ids == []                                                      # confirmée : réparation effacée
    assert hass.states.get(pilotage).state != "unavailable"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_passage_en_actif_pose_actif_depuis(hass, services_simules):
    entree, moteur = await installer(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mode"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"actif": True})
    assert r["type"] is FlowResultType.CREATE_ENTRY and entree.options["actif_depuis"]
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mode"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"actif": False})
    assert "actif_depuis" not in entree.options
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_autre_moteur_bloque_le_pilotage_reel_pas_la_simulation(hass, services_simules):
    """Autre moteur présent : simulation comptée, aucun ordre ; pilotage réel indisponible et refusé ; phrase claire."""
    from homeassistant.exceptions import ServiceValidationError
    import pytest
    from .test_lot7 import entite
    entree, moteur = await installer(hass, mode="actif")
    pilotage = "switch.chauffage_predictif_pilotage_reel"
    tetes, opts = _options_actif(entree)                          # 4 jours de simulation, têtes essayées, relais déclaré
    hass.config_entries.async_update_entry(entree, options=opts)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(pilotage).state != "unavailable"       # sans autre moteur : prêt
    hass.states.async_set("pyscript.chauffage_regulateur", "simulation", {"mode": "SIMULATION"})
    reparations.async_controler(hass, entree)
    await hass.async_block_till_done(wait_background_tasks=True)
    entite(hass, pilotage).async_schedule_update_ha_state()
    await hass.async_block_till_done()
    assert hass.states.get(pilotage).state != "unavailable"       # l'autre moteur en simulation ne bloque pas
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    etat = mise_en_service.etat(entree.options, tetes=tetes, autre_moteur=True)
    assert mise_en_service.PHRASE_AUTRE_MOTEUR in etat["reste_a_faire"] and etat["etape"] == "a_completer"
    reparations.async_controler(hass, entree)
    await hass.async_block_till_done(wait_background_tasks=True)
    entite(hass, pilotage).async_schedule_update_ha_state()
    await hass.async_block_till_done()
    assert hass.states.get(pilotage).state == "unavailable"
    with pytest.raises(ServiceValidationError):
        await entite(hass, pilotage).async_turn_on()
    assert str(moteur.valeur("input_boolean.chauffage_pilotage_reel")) != "on"
    assert mise_en_service.heures_simulation(entree.options) >= 72           # les 3 jours sont comptés
    assert moteur.commandes_retenues is not None
    await hass.config_entries.async_unload(entree.entry_id)


async def test_pilotage_reel_se_libere_seul_quand_l_autre_moteur_s_arrete(hass, services_simules, freezer):
    """L'autre moteur passe en simulation, l'interrupteur de pilotage réel doit redevenir
    disponible de lui-même (sans rafraîchissement forcé), puis se bloquer de nouveau si l'autre moteur reprend."""
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    entree, moteur = await installer(hass, mode="actif")
    pilotage = "switch.chauffage_predictif_pilotage_reel"
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    tetes, opts = _options_actif(entree)
    hass.config_entries.async_update_entry(entree, options=opts)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(pilotage).state == "unavailable"
    hass.states.async_set("pyscript.chauffage_regulateur", "simulation", {"mode": "SIMULATION"})
    await hass.async_block_till_done()
    assert hass.states.get(pilotage).state != "unavailable"
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    await hass.async_block_till_done()
    assert hass.states.get(pilotage).state == "unavailable"
    # L'autre moteur se tait (retiré, module arrêté) : libre après une heure sans publication, sans autre événement.
    freezer.tick(dt.timedelta(minutes=65))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(pilotage).state != "unavailable"
    await hass.config_entries.async_unload(entree.entry_id)
