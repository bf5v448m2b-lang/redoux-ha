"""Réglages des notifications du téléphone : appliqués aux messages du moteur, sans recharger l'intégration."""
import datetime as dt

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif import tableau
from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import creer_entree

E = "%s." + DOMAIN + "_messages_%s"
PANNE = {"title": "Chauffage - relais chaudière", "message": "essai"}


async def preparer(hass, options=None):
    recus = []

    async def noter(appel):
        recus.append(dict(appel.data))
    entree = creer_entree()
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=dict(
        entree.options, mode="actif", notifications={"services": ["notify.mobile_app_test"]}, **(options or {})))
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    hass.services.async_register("notify", "mobile_app_test", noter)
    recus.clear()
    return entree, recus


async def appeler(hass, entree, domaine, service, donnees):
    await hass.async_add_executor_job(entree.runtime_data.appeler_service, domaine, service, donnees, False)
    await hass.async_block_till_done()


def a(heure):
    return dt.datetime(2043, 1, 15, heure, 0, tzinfo=dt_util.get_default_time_zone())


async def test_urgente_le_jour_normale_la_nuit(hass, services_simules, freezer):
    freezer.move_to(a(12))
    entree, recus = await preparer(hass)
    await appeler(hass, entree, "notify", "mobile_app_test", PANNE)
    await appeler(hass, entree, "notify", "mobile_app_test", dict(PANNE, title="Chauffage - résumé du jour"))
    freezer.move_to(a(2))
    await appeler(hass, entree, "notify", "mobile_app_test", PANNE)
    assert [r.get("data", {}).get("push") for r in recus if r["message"] == "essai"] == [{"interruption-level": "time-sensitive"}, None, None]


async def test_reglages_sans_rechargement_puis_attente(hass, services_simules, freezer):
    freezer.move_to(a(2))
    entree, recus = await preparer(hass)
    moteur = entree.runtime_data
    await hass.services.async_call("select", "select_option", {"entity_id": E % ("select", "infos"), "option": "non"}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {"entity_id": E % ("switch", "discret")}, blocking=True)
    await hass.services.async_call("time", "set_value", {"entity_id": E % ("time", "sourdine_fin"), "time": "06:30:00"}, blocking=True)
    await hass.async_block_till_done()
    assert entree.runtime_data is moteur and entree.options["messages"] == {"infos": "non", "discret": False, "sourdine_fin": "06:30"}
    recus.clear()
    await appeler(hass, entree, "notify", "mobile_app_test", dict(PANNE, title="Chauffage - piles"))
    # Deux pannes retenues ; l'une se règle avant le matin.
    for ident, texte in (("relais", "reste"), ("tete", "réglée")):
        await appeler(hass, entree, "persistent_notification", "create", dict(PANNE, message=texte, notification_id=ident))
        await appeler(hass, entree, "notify", "mobile_app_test", dict(PANNE, message=texte))
    await appeler(hass, entree, "persistent_notification", "dismiss", {"notification_id": "tete"})
    assert recus == [] and [m["donnees"]["message"] for m in moteur.messages.attente] == ["reste"]
    # Un rechargement ne perd pas le message retenu.
    assert await hass.config_entries.async_reload(entree.entry_id)
    await hass.async_block_till_done()
    recus.clear()
    freezer.move_to(a(9))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert "reste" in [r["message"] for r in recus] and entree.runtime_data.messages.attente == []


async def test_carte_et_entites_selon_le_telephone(hass, services_simules):
    entree, _recus = await preparer(hass)
    assert hass.states.get(E % ("select", "alertes")).state == "urgente" and hass.states.get(E % ("switch", "sourdine")).state == "off"
    assert hass.states.get(E % ("time", "sourdine_fin")).state == "07:00:00"
    def cartes():
        return [c for v in tableau.configuration_depuis_entree(entree, entree.runtime_data)["views"] if v["title"] == "Réglages" for c in v["cards"]]
    for quand in ("chauffage", "protection"):
        entree.runtime_data.aeration.choisir_saison(quand)
        await hass.async_block_till_done()
        lignes = [x.get("row", x) for c in cartes() if c.get("title") == "Notifications" for x in c["entities"]]
        assert len(lignes) > 15 and all(hass.states.get(x["entity"]) for x in lignes if "entity" in x)
        assert any("messages_ouvrir" in x.get("entity", "") for x in lignes) is (quand == "protection")
        noms = [x.get("name") for x in lignes]
        assert noms.count("Activées") == noms.count("Limitées") == 2      # le nom à côté de la cloche dit l'état
    # L'interrupteur dit l'inverse du réglage : allumé, rien n'est limité.
    for cle in ("calme", "sourdine"):
        for action, etat, limite in (("turn_on", "on", False), ("turn_off", "off", True)):
            await hass.services.async_call("switch", action, {"entity_id": E % ("switch", cle)}, blocking=True)
            assert hass.states.get(E % ("switch", cle)).state == etat and entree.runtime_data.messages.valeur(cle) is limite
    hass.config_entries.async_update_entry(entree, options=dict(entree.options, notifications={"services": []}))
    await hass.async_block_till_done()
    assert hass.states.get(E % ("select", "alertes")) is None
    assert "Notifications" not in [c.get("title") for c in cartes()]
