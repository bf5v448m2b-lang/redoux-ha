"""Ergonomie (lot S2) : schémas servis et placés dans les écrans, carte « Où en êtes-vous ? », vue Aide, capteurs."""
import pytest
from homeassistant import config_entries
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component

from .conftest import passer_infos
from custom_components.chauffage_predictif import schemas, tableau
from custom_components.chauffage_predictif.const import DOMAIN

from .test_flux import etape, preparer_maison
from .test_integration import installer


async def test_schema_servi_par_le_serveur_web(hass, hass_client, services_simules):
    """`GET` d'un schéma de l'URL de base : 200, image SVG ; un nom inconnu : 404."""
    assert await async_setup_component(hass, "http", {})
    entree, _ = await installer(hass)
    client = await hass_client()
    rep = await client.get(schemas.URL_BASE + "/decouverte.svg")
    assert rep.status == 200
    assert "image/svg+xml" in rep.headers["Content-Type"]
    assert "<svg" in await rep.text()
    assert (await client.get(schemas.URL_BASE + "/inconnu.svg")).status == 404
    await hass.config_entries.async_unload(entree.entry_id)


async def test_marqueurs_de_l_assistant(hass, services_simules):
    """Les écrans de l'assistant reçoivent le marqueur `schema` rempli avec l'URL de base ; un écran sans image : vide."""
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert schemas.URL_BASE + "/decouverte_simple.svg" in r["description_placeholders"]["schema"]
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    assert schemas.URL_BASE + "/presentation.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {})
    assert schemas.URL_BASE + "/emetteurs.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {"type_chauffage": "radiateurs", "volets_pilotes": False})
    assert schemas.URL_BASE + "/prerequis_radiateurs.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {})
    assert schemas.URL_BASE + "/securite.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {"securite_lue": True})
    assert schemas.URL_BASE + "/principe.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {})
    assert schemas.URL_BASE + "/chaudiere.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {"commande": "relais", "relais": "switch.test_relais"})
    assert schemas.URL_BASE + "/tetes_roles.svg" in r["description_placeholders"]["schema"]
    r = await etape(hass, fid, {"consigne_ouverture": 30, "consigne_fermeture": 5, "avance": {"role": "vanne", "confirmation": "hvac_action"}})
    assert r["step_id"] == "meteo" and r["description_placeholders"]["schema"] == ""      # la météo n'a pas d'image
    r = await etape(hass, fid, {"previsions": "weather.test_meteo", "avance": {}})
    assert r["step_id"] == "consignes" and r["description_placeholders"]["schema"] == ""
    hass.config_entries.flow.async_abort(fid)


async def test_marqueurs_des_options(hass, services_simules):
    """Options : frise de l'étape sur « Mode de marche », schéma des réglages avancés, de la mémoire et de la mise en service."""
    entree, _ = await installer(hass)

    async def ecran(nom):
        r = await hass.config_entries.options.async_init(entree.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": nom})
        hass.config_entries.options.async_abort(r["flow_id"])
        return r

    r = await ecran("mode")
    assert "trois_temps_observation.svg" in r["description_placeholders"]["schema"]
    r = await ecran("avance")
    assert "prechauffe.svg" in r["description_placeholders"]["schema"]
    r = await ecran("memoire")
    assert "memoire.svg" in r["description_placeholders"]["schema"]
    r = await ecran("chaudiere")
    assert "chaudiere.svg" in r["description_placeholders"]["schema"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_capteurs_et_carte_ou_en_etes_vous(hass, services_simules):
    """Le capteur de mise en service publie l'étape et le reste à faire ; la carte du tableau se rend avec le vrai moteur de
    gabarits de HA ; le tableau de l'entrée porte la vue Aide et une ligne « Pourquoi ? » par pièce."""
    entree, moteur = await installer(hass)
    etat = hass.states.get("sensor.chauffage_predictif_mise_en_service")
    assert etat is not None and etat.state == "observation"
    assert etat.attributes["reste_a_faire"] and "Mode de marche" in etat.attributes["reste_a_faire"][0]
    conf = hass.states.get("sensor.chauffage_predictif_configuration")
    assert conf.attributes["version_integration"] and "redemarrage_necessaire" in conf.attributes
    carte = tableau.carte_ou_en_etes_vous()
    texte = Template(carte["content"], hass).async_render()
    assert "Étape 1 sur 3" in texte and "trois_temps_observation.svg" in texte and "Il reste à faire" in texte
    configuration = tableau.configuration_depuis_entree(entree, moteur)
    assert configuration["views"][-1]["title"] == "Aide" and len(configuration["views"][-1]["cards"]) >= 7
    pieces = [v for v in configuration["views"] if v["title"] == "Pièces"][0]["cards"]
    premiere = [c for c in pieces[0]["cards"] if c["type"] == "markdown"][0]
    rendu = Template(premiere["content"], hass).async_render()
    assert "Pourquoi ?" in rendu
    await hass.config_entries.async_unload(entree.entry_id)


async def test_zones_hors_historique(hass, services_simules):
    """Le capteur d'état garde `zones` dans l'état mais l'exclut de l'historique ; `zones_resume` le remplace."""
    entree, _ = await installer(hass)
    entite = hass.data["entity_components"]["sensor"].get_entity("sensor.chauffage_predictif_etat")
    attributs = entite._attributs()
    assert "zones" in attributs and "zones_resume" in attributs
    assert set(attributs["zones_resume"]) == set(attributs["zones"])
    assert "zones" in entite.__class__._unrecorded_attributes
    assert "zones_resume" not in entite.__class__._unrecorded_attributes
    await hass.config_entries.async_unload(entree.entry_id)


async def test_schema_servi_des_le_premier_ecran(hass, hass_client, services_simules):
    """Première installation (aucune entrée) : les schémas de l'assistant sont servis dès l'écran Bienvenue (
    l'image du premier écran était cassée, le chemin n'étant déclaré qu'au chargement d'une entrée)."""
    assert await async_setup_component(hass, "http", {})
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["step_id"] == "user"
    client = await hass_client()
    rep = await client.get(schemas.URL_BASE + "/decouverte.svg")
    assert rep.status == 200
    hass.config_entries.flow.async_abort(r["flow_id"])
