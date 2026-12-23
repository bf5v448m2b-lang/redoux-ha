"""Lot 8 dans HA : assistant « essai des têtes » (options -> Essai des têtes), commandes réelles seulement en mode actif."""
import asyncio

from homeassistant import data_entry_flow
from homeassistant.core import ServiceCall

from custom_components.chauffage_predictif import flux_essai_tetes, mise_en_service
from custom_components.chauffage_predictif.const import DOMAIN

from .test_integration import installer

TETES = ["climate.test_tete_sejour_1", "climate.test_tete_sejour_2", "climate.test_tete_chambre_1",
         "climate.test_tete_bureau_1"]


def poser_tetes(hass, muette=None):
    appels = []
    for t in TETES:
        hass.states.async_set(t, "auto", {"temperature": 18.5, "hvac_action": "idle", "min_temp": 5, "max_temp": 35})

    async def set_temperature(appel: ServiceCall):
        appels.append(("set_temperature", appel.data["entity_id"], appel.data["temperature"]))
        e = hass.states.get(appel.data["entity_id"])
        hass.states.async_set(appel.data["entity_id"], e.state, dict(e.attributes, temperature=appel.data["temperature"]))

    async def set_hvac_mode(appel: ServiceCall):
        appels.append(("set_hvac_mode", appel.data["entity_id"], appel.data["hvac_mode"]))
        e = hass.states.get(appel.data["entity_id"])
        hass.states.async_set(appel.data["entity_id"], appel.data["hvac_mode"], dict(e.attributes))

    hass.services.async_register("climate", "set_temperature", set_temperature)
    hass.services.async_register("climate", "set_hvac_mode", set_hvac_mode)
    return appels


class AccesRapide(flux_essai_tetes.AccesHA):
    """Horloge simulée : chaque pause fait avancer le temps ; les têtes qui ne sont pas « muettes » réagissent."""
    muettes = ()
    temps = 0.0

    async def dormir(self, secondes):
        await asyncio.sleep(0)
        AccesRapide.temps += secondes
        for t in TETES:
            if t in self.muettes:
                continue
            e = self.hass.states.get(t)
            action = "heating" if float(e.attributes["temperature"]) > 20 else "idle"
            self.hass.states.async_set(t, e.state, dict(e.attributes, hvac_action=action))

    def maintenant(self):
        return AccesRapide.temps


async def terminer(hass, r):
    for _ in range(50):
        if r["type"] not in (data_entry_flow.FlowResultType.SHOW_PROGRESS, data_entry_flow.FlowResultType.SHOW_PROGRESS_DONE):
            return r
        await hass.async_block_till_done()
        await asyncio.sleep(0)
        r = await hass.config_entries.options.async_configure(r["flow_id"])
    raise AssertionError("progression sans fin")


async def lancer(hass, entree):
    r = await hass.config_entries.options.async_init(entree.entry_id)
    nom = "essai_radiateurs" if entree.options.get("type_chauffage") == "electrique" else "essai_tetes"
    assert r["type"] == "menu" and nom in r["menu_options"]
    return await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": nom})


async def test_refus_en_observation(hass, services_simules):
    entree, moteur = await installer(hass, mode="observation")
    appels = poser_tetes(hass)
    r = await lancer(hass, entree)
    assert r["type"] == "abort" and r["reason"] == "essai_tetes_observation"
    assert appels == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_refus_pilotage_reel(hass, services_simules):
    entree, moteur = await installer(hass, mode="actif")
    poser_tetes(hass)
    moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
    r = await lancer(hass, entree)
    assert r["type"] == "abort" and r["reason"] == "essai_tetes_pilotage_actif"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_essai_complet_reussi_coche_la_case(hass, services_simules, monkeypatch):
    monkeypatch.setattr(flux_essai_tetes, "AccesHA", AccesRapide)
    monkeypatch.setattr(flux_essai_tetes, "TIC_S", 0.01)
    AccesRapide.muettes = ()
    entree, moteur = await installer(hass, mode="actif")
    appels = poser_tetes(hass)
    r = await lancer(hass, entree)
    assert r["type"] == "form" and r["step_id"] == "essai_tetes"
    r2 = await hass.config_entries.options.async_configure(r["flow_id"], {"tetes": TETES, "proche": False})
    assert r2["errors"] == {"base": "essai_tetes_pas_pres"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"tetes": TETES, "proche": True})
    r = await terminer(hass, r)
    assert r["type"] == "form" and r["step_id"] == "essai_tetes_rapport"
    assert r["description_placeholders"]["texte"].count("Réussi") == 4
    assert "climate." not in r["description_placeholders"]["texte"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry"
    opts = entree.options
    assert all(opts["essai_tetes"]["resultats"][t]["etat"] == "reussi" for t in TETES)
    assert mise_en_service.etat(opts, tetes=mise_en_service.tetes_de_entree(entree))["tetes"] == {t: "reussi" for t in TETES}
    for t in TETES:                                    # état d'avant rétabli
        e = hass.states.get(t)
        assert e.state == "auto" and e.attributes["temperature"] == 18.5
    assert all(a[1] in TETES for a in appels)         # seules les têtes sont commandées
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_tete_muette_ne_coche_pas(hass, services_simules, monkeypatch):
    monkeypatch.setattr(flux_essai_tetes, "AccesHA", AccesRapide)
    monkeypatch.setattr(flux_essai_tetes, "TIC_S", 0.01)
    AccesRapide.muettes = (TETES[1],)
    entree, moteur = await installer(hass, mode="actif")
    poser_tetes(hass)
    r = await lancer(hass, entree)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"tetes": TETES, "proche": True})
    r = await terminer(hass, r)
    assert r["description_placeholders"]["texte"].count("Échoué") == 1
    r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry"
    assert entree.options["essai_tetes"]["resultats"][TETES[1]]["etat"] == "echoue"
    etat = mise_en_service.etat(entree.options, tetes=mise_en_service.tetes_de_entree(entree))
    assert etat["tetes"][TETES[1]] == "echoue" and any("Échec" not in p and "échou" in p for p in etat["reste_a_faire"])
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_abandon_rend_les_tetes(hass, services_simules, monkeypatch):
    monkeypatch.setattr(flux_essai_tetes, "AccesHA", AccesRapide)
    monkeypatch.setattr(flux_essai_tetes, "TIC_S", 0.01)
    AccesRapide.muettes = ()
    entree, moteur = await installer(hass, mode="actif")
    poser_tetes(hass)
    r = await lancer(hass, entree)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"tetes": TETES, "proche": True})
    hass.config_entries.options.async_abort(r["flow_id"])      # l'utilisateur ferme la fenêtre
    for _ in range(20):
        await asyncio.sleep(0)
    await hass.async_block_till_done()
    for t in TETES:
        e = hass.states.get(t)
        assert e.state == "auto" and e.attributes["temperature"] == 18.5
    assert "essai_tetes" not in entree.options
    await hass.config_entries.async_unload(entree.entry_id)
