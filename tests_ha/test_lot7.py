"""Lot 7 : parcours de bout en bout dans Home Assistant (assistant, observation, mise en service, sous-entrées,
réparations, diagnostics et mémoire, déchargement, panneau)."""
import contextlib
import datetime as dt
import json
import uuid

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif import mise_en_service, reparations, repairs, tableau
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, DOMAIN, PREFIXE_MEMOIRE_ARCHIVE
from custom_components.chauffage_predictif.diagnostics import MASQUE, async_get_config_entry_diagnostics

from .banc_monde import Banc
from .conftest import creer_entree, passer_infos
from .test_flux import etape, preparer_maison
from .test_integration import installer

COMMANDES = ["climate.set_temperature", "climate.set_hvac_mode", "switch.turn_on", "switch.turn_off", "number.set_value",
             "persistent_notification.create", "persistent_notification.dismiss", "notify.mobile_app_test"]
NOM_CONFORT = "input_number.chauffage_confort"


def entite(hass, entity_id):
    """Objet entité de l'intégration (le banc simule les services `switch.*`, on agit donc sur l'objet)."""
    from homeassistant.helpers.entity_platform import async_get_platforms
    for plateforme in async_get_platforms(hass, DOMAIN):
        for e in plateforme.entities.values():
            if e.entity_id == entity_id:
                return e
    raise KeyError(entity_id)


def ids_reparations(hass):
    return sorted(i for (d, i) in ir.async_get(hass).issues if d == DOMAIN)


# ---------------------------------------------------------------------------------------------------------------
# 1. Assistant complet -> entrée en observation -> entités et appareils
# ---------------------------------------------------------------------------------------------------------------

async def lancer_assistant(hass, premiere_saisie=None):
    """Assistant complet sur une maison fictive (une pièce découverte) ; renvoie l'entrée créée."""
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {} if premiere_saisie is None else premiere_saisie)     # la case d'observation est cochée par défaut
    r = await passer_infos(hass, r)
    assert r["step_id"] == "chaudiere"
    r = await etape(hass, fid, {"commande": "relais", "relais": "switch.test_relais"})
    r = await etape(hass, fid, {"consigne_ouverture": 30, "consigne_fermeture": 5,
                                "avance": {"role": "vanne", "confirmation": "hvac_action"}})
    r = await etape(hass, fid, {"previsions": "weather.test_meteo", "avance": {}})
    r = await etape(hass, fid, {"confort": 21, "eco": 17, "absent": 14, "hors_gel": 10})
    assert r["step_id"] == "pieces_trouvees"
    texte_incompletes = str(r["description_placeholders"])
    r = await etape(hass, fid, {"pieces": ["sejour"]})
    assert r["step_id"] == "constat"
    r = await etape(hass, fid, {})
    r = await etape(hass, fid, {"nom": "séjour", "avance_piece": {"sonde": "sensor.test_therm_sejour", "tetes": ["climate.test_tete_sejour"]},
                                "fenetres_section": {"fenetres": [{"orientation": "SO", "largeur": 150, "hauteur": 200}]},
                                "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False}})
    assert r["step_id"] == "zones_choix"
    r = await etape(hass, fid, {"mode": "toutes"})
    assert r["step_id"] == "calendrier_choix"
    r = await etape(hass, fid, {"mode": "existant"})
    r = await etape(hass, fid, {"calendrier": "calendar.test_cal"})
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False,
                                "gaz_section": {}, "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)[0], texte_incompletes


async def test_assistant_decouverte_entree_observation_entites(hass, services_simules):
    preparer_maison(hass)
    # Une 2e zone de HA incomplète (un thermomètre, aucune tête) : listée en texte, sans pièce proposée.
    liste = hass.config_entries.async_entries("test")[0]
    bureau = ar.async_get(hass).async_create("Bureau")
    appareils = dr.async_get(hass)
    d_b = appareils.async_get_or_create(config_entry_id=liste.entry_id, identifiers={("test", "therm_bureau")}, name="Thermomètre bureau")
    er.async_get(hass).async_get_or_create("sensor", "test", "therm_bureau", device_id=d_b.id, suggested_object_id="test_therm_bureau")
    appareils.async_update_device(d_b.id, area_id=bureau.id)
    hass.states.async_set("sensor.test_therm_bureau", "18", {"device_class": "temperature"})

    entree, incompletes = await lancer_assistant(hass)
    assert "Bureau" in incompletes                                      # zone incomplète signalée en texte
    assert entree.state is ConfigEntryState.LOADED
    assert entree.options["mode"] == "observation"                       # observation par défaut
    assert entree.runtime_data.mode == "observation" and entree.runtime_data.observation
    # Entités : toutes préfixées ; appareil principal + un appareil par pièce ; entités de pièce rattachées à la sous-entrée.
    registre = er.async_get(hass)
    entites = er.async_entries_for_config_entry(registre, entree.entry_id)
    assert len(entites) > 20
    for e in entites:
        assert e.entity_id.split(".")[1].startswith("chauffage_predictif_"), e.entity_id
    piece = [s for s in entree.subentries.values() if s.subentry_type == "piece"][0]
    de_la_piece = [e for e in entites if e.config_subentry_id == piece.subentry_id]
    assert de_la_piece and all("sejour" in e.entity_id for e in de_la_piece)
    appareils = dr.async_entries_for_config_entry(dr.async_get(hass), entree.entry_id)
    assert sorted(a.name for a in appareils) == sorted(["Chauffage prédictif", "séjour"])
    assert hass.states.get("switch.chauffage_predictif_pilotage_reel").state == "unavailable"
    # Les consignes saisies à l'assistant sont celles du moteur.
    assert float(entree.runtime_data.valeur(NOM_CONFORT)) == 21.0
    assert float(hass.states.get("number.chauffage_predictif_confort").state) == 21.0
    # Le panneau est inscrit, aucune réparation de tableau.
    assert tableau.URL_PANNEAU in hass.data["lovelace"].dashboards
    assert "tableau_indisponible" not in ids_reparations(hass)
    assert await hass.config_entries.async_unload(entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# 2. Observation sur plusieurs heures : aucune commande hors lectures
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("nom_fiche", ["mixte_relais", "plancher_5_pieces"])
async def test_observation_6h_sans_commande(hass, freezer, hass_storage, nom_fiche):
    """6 h simulées (monde du rejeu, pilotage réel demandé) : aucun appel vers climate, switch, number, notifications ;
    le moteur calcule et journalise ce qu'il aurait commandé ; l'état des têtes et du relais reste celui du départ."""
    async with Banc(hass, freezer, hass_storage, nom_fiche, "observation", "on", 6) as banc:
        departs = {}
        for nom in banc.monde.valeurs:
            departs[nom] = (banc.monde.valeurs[nom], dict(banc.monde.attrs.get(nom, {})).get("temperature"))
        await banc.avancer_jusqu(6 * 3600 - 5)
        assert banc.appels == []                                              # rien n'a atteint les services de commande
        assert banc.lectures["calendar.get_events"] > 20 and banc.lectures["weather.get_forecasts"] > 0
        moteur = banc.moteur
        assert moteur.erreurs.total == 0, moteur.erreurs.liste()
        retenues = moteur.commandes_retenues.liste()
        assert len(retenues) > 5                                              # il a bien décidé de commander
        assert {c["domaine"] for c in retenues} & {"climate", "number", "switch", "persistent_notification"}
        for c in retenues:
            assert c["domaine"] not in ("calendar", "weather")                # les lectures ne sont jamais « retenues »
        # Le monde n'a rien reçu : les têtes et le relais n'ont pas bougé.
        for nom in departs:
            if nom.startswith(("climate.", "switch.")):
                assert banc.monde.valeurs[nom] == departs[nom][0], nom
                assert dict(banc.monde.attrs.get(nom, {})).get("temperature") == departs[nom][1], nom
        await hass.config_entries.async_unload(banc.entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# 3. Passage en actif refusé si moteur pyscript récent ; mise en service et pilotage réel
# ---------------------------------------------------------------------------------------------------------------

async def test_simulation_acceptee_meme_avec_moteur_pyscript_recent(hass, freezer, services_simules):
    entree, moteur = await installer(hass)
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mode"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"actif": True})
    assert r["type"] is FlowResultType.CREATE_ENTRY and entree.options["mode"] == "actif"
    await hass.async_block_till_done()
    assert entree.runtime_data.mode == "actif"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_mise_en_service_puis_pilotage_reel(hass, freezer, hass_storage):
    """Mode actif sans mise en service : pilotage réel indisponible et aucune commande ; la liste de contrôle remplie,
    l'interrupteur s'allume depuis l'interface et le moteur pilote réellement les têtes et le relais."""
    async with Banc(hass, freezer, hass_storage, "mixte_relais", "actif", "off", 6) as banc:
        pilotage = "switch.chauffage_predictif_pilotage_reel"
        assert hass.states.get(pilotage).state == "unavailable"
        await banc.avancer_jusqu(2 * 3600)
        commandes = [a for a in banc.appels if a[1] in ("climate", "switch", "number")]
        assert commandes == []                                                # simulation : rien n'est piloté
        # Mise en service : têtes essayées et simulation de 3 jours MESURÉES (options posées comme le font l'essai et le
        # passage en actif), puis l'écran des options (cases déclarées).
        tetes = mise_en_service.tetes_de_entree(banc.entree)
        opts = dict(banc.entree.options)
        opts["actif_depuis"] = (dt_util.utcnow() - dt.timedelta(days=4)).isoformat()
        opts["essai_tetes"] = {"resultats": {t["entite"]: {"etat": "reussi", "raison": "ok"} for t in tetes}}
        hass.config_entries.async_update_entry(banc.entree, options=opts)
        await hass.async_block_till_done(wait_background_tasks=True)
        r = await hass.config_entries.options.async_init(banc.entree.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mise_en_service"})
        assert r["type"] is FlowResultType.FORM and r["step_id"] == "mise_en_service"
        champs = [str(k) for k in r["data_schema"].schema]
        assert "relais_pose" in champs                                        # chaudière avec relais
        assert "securite_plancher" in champs                                  # plancher commandé par relais
        assert "{schema}" not in str(r["description_placeholders"]) and r["description_placeholders"]["reste"]
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"relais_pose": False})
        assert r["type"] is FlowResultType.CREATE_ENTRY
        assert "valide_le" not in banc.entree.options["mise_en_service"]      # une case manque : non validée
        await hass.async_block_till_done()
        assert hass.states.get(pilotage).state == "unavailable"
        r = await hass.config_entries.options.async_init(banc.entree.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mise_en_service"})
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {"relais_pose": True, "securite_plancher": True})
        assert banc.entree.options["mise_en_service"]["valide_le"]
        await hass.async_block_till_done(wait_background_tasks=True)
        await banc.moteur.async_attendre_repos()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(pilotage).state == "off"                       # disponible, éteint
        await entite(hass, pilotage).async_turn_on()                # (le service `switch.turn_on` est simulé par le banc)
        assert hass.states.get(pilotage).state == "on"
        assert banc.moteur.valeur("input_boolean.chauffage_pilotage_reel") == "on"
        debut = len(banc.appels)
        await banc.avancer_jusqu(6 * 3600 - 5)
        pilotes = [a for a in banc.appels[debut:] if a[1] in ("climate", "switch", "number")]
        assert pilotes, "le pilotage réel n'a envoyé aucune commande"
        assert any(a[1] == "climate" and a[2] == "set_temperature" for a in pilotes)
        assert banc.moteur.erreurs.total == 0, banc.moteur.erreurs.liste()
        await hass.config_entries.async_unload(banc.entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# 4. Sous-entrées : ajout, reconfiguration, suppression, entités nettoyées
# ---------------------------------------------------------------------------------------------------------------

def entites_de_piece(hass, entree, sous_id):
    registre = er.async_get(hass)
    return [e for e in er.async_entries_for_config_entry(registre, entree.entry_id) if e.config_subentry_id == sous_id]


async def test_sous_entrees_ajout_reconfiguration_suppression(hass, services_simules):
    entree, moteur = await installer(hass)
    registre, appareils = er.async_get(hass), dr.async_get(hass)
    avant = len(er.async_entries_for_config_entry(registre, entree.entry_id))
    manager = hass.config_entries.subentries
    # --- ajout d'une pièce
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "user"})
    r = await manager.async_configure(r["flow_id"], {
        "nom": "Cuisine", "zone": "Z1",
        "avance_piece": {"sonde": "sensor.test_cuisine_t", "tetes": ["climate.test_tete_cuisine"]},
        "fenetres_section": {"fenetres": [{"orientation": "N", "largeur": 100, "hauteur": 100}]},
        "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED and entree.runtime_data is not moteur         # entrée rechargée
    cuisine = [s for s in entree.subentries.values() if s.unique_id == "cuisine"][0]
    cuisine_id = cuisine.subentry_id
    ajoutees = entites_de_piece(hass, entree, cuisine_id)
    # Les boutons « Pile changée » (toujours présents, D8) portent le nom de l'appareil suivi, pas celui de la pièce.
    assert ajoutees and all(e.entity_id.split(".")[1].startswith("chauffage_predictif_cuisine")
                            for e in ajoutees if e.domain != "button")
    assert any(e.domain == "sensor" for e in ajoutees)
    assert len(er.async_entries_for_config_entry(registre, entree.entry_id)) == avant + len(ajoutees)
    appareil = [a for a in dr.async_entries_for_config_entry(appareils, entree.entry_id) if a.name == "Cuisine"]
    assert len(appareil) == 1
    for e in ajoutees:
        assert hass.states.get(e.entity_id) is not None, e.entity_id
    # --- reconfiguration : le nom change, la clé et les entités restent
    ids_avant = sorted(e.entity_id for e in ajoutees)
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": cuisine_id})
    assert r["step_id"] == "constat"
    r = await manager.async_configure(r["flow_id"], {})
    r = await manager.async_configure(r["flow_id"], {
        "nom": "Cuisine ouverte", "zone": "Z1",
        "fenetres_section": {}, "avance_piece": {"sonde": "sensor.test_cuisine_t", "tetes": ["climate.test_tete_cuisine"]},
        "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False}})
    while r["type"] is FlowResultType.FORM:
        if r["step_id"] == "tete":
            r = await manager.async_configure(r["flow_id"], {"nom": "unique", "avance": {}})
        else:
            raise AssertionError(r["step_id"])
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert sorted(e.entity_id for e in entites_de_piece(hass, entree, cuisine_id)) == ids_avant
    assert [a for a in dr.async_entries_for_config_entry(appareils, entree.entry_id) if a.name == "Cuisine ouverte"]
    # --- suppression : entités et appareil retirés, la zone n'a plus la pièce
    assert hass.config_entries.async_remove_subentry(entree, cuisine_id)
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED
    assert entites_de_piece(hass, entree, cuisine_id) == []
    restes = [e.entity_id for e in er.async_entries_for_config_entry(registre, entree.entry_id) if "cuisine" in e.entity_id]
    assert restes == [], restes
    assert len(er.async_entries_for_config_entry(registre, entree.entry_id)) == avant
    assert not [a for a in dr.async_entries_for_config_entry(appareils, entree.entry_id) if a.name.startswith("Cuisine")]
    for e in ajoutees:
        assert hass.states.get(e.entity_id) is None
    assert entree.runtime_data.erreurs.total == 0, entree.runtime_data.erreurs.liste()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_sous_entree_zone_ajout_suppression(hass, services_simules):
    entree, moteur = await installer(hass)
    manager = hass.config_entries.subentries
    zone1 = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "reconfigure", "subentry_id": zone1.subentry_id})
    r = await manager.async_configure(r["flow_id"], {"nom": "Jour", "code": "Z1", "pieces": ["sejour", "chambre"]})
    await hass.async_block_till_done()          # (le bureau est un instant sans zone : réparation, puis rechargement)
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "user"})
    r = await manager.async_configure(r["flow_id"], {"nom": "Bureau", "code": "BUREAU", "pieces": ["bureau"]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    nouvelle = [s for s in entree.subentries.values() if s.unique_id == "BUREAU"][0]
    assert entites_de_piece(hass, entree, nouvelle.subentry_id) == []         # une zone ne porte aucune entité
    assert "BUREAU" in entree.runtime_data.contexte.pyscript.config["chauffage"]["calendrier"]["zones"]
    hass.config_entries.async_remove_subentry(entree, nouvelle.subentry_id)
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED
    assert "BUREAU" not in entree.runtime_data.contexte.pyscript.config["chauffage"]["calendrier"]["zones"]
    await hass.config_entries.async_unload(entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# 5. Réparations et leurs corrections (par le gestionnaire de réparations de HA)
# ---------------------------------------------------------------------------------------------------------------

async def corriger(hass, identifiant, saisie):
    """Ouvre la réparation par le gestionnaire de HA, valide son formulaire et renvoie le résultat final."""
    from homeassistant.components.repairs.issue_handler import RepairsFlowManager
    issue = ir.async_get(hass).async_get_issue(DOMAIN, identifiant)
    assert issue is not None and issue.is_fixable, identifiant
    gestionnaire = RepairsFlowManager(hass)
    r = await gestionnaire.async_init(DOMAIN, data=issue.data, context={"issue_id": identifiant})
    assert r["type"] is FlowResultType.FORM, r
    r = await gestionnaire.async_configure(r["flow_id"], saisie)
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()


async def test_reparations_et_corrections(hass, services_simules):
    entree, moteur = await installer(hass)
    # Entité configurée disparue : réparation ; correction = la remplacer partout.
    reparations.async_controler(hass, entree, avec_entites=True)
    disparues = [i for i in ids_reparations(hass) if i.startswith("entite_disparue_")]
    assert disparues
    identifiant = "entite_disparue_sensor_test_sejour_temperature"
    assert identifiant in disparues, disparues
    issue = ir.async_get(hass).async_get_issue(DOMAIN, identifiant)
    assert issue.translation_key == "entite_disparue" and issue.translation_placeholders
    assert "sensor.test_sejour_temperature" not in str(issue.translation_placeholders)       # jamais d'identifiant à l'écran
    hass.states.async_set("sensor.exemple_nouveau_thermometre", "19", {"device_class": "temperature"})
    await corriger(hass, identifiant, {"remplacement": "sensor.exemple_nouveau_thermometre"})
    sejour = [s for s in entree.subentries.values() if s.unique_id == "sejour"][0]
    assert sejour.data["sonde"] == "sensor.exemple_nouveau_thermometre"
    reparations.async_controler(hass, entree, avec_entites=True)
    assert identifiant not in ids_reparations(hass)
    # Calendrier absent : corrigé par un autre calendrier.
    assert "calendrier_absent" in ids_reparations(hass)
    hass.states.async_set("calendar.exemple_nouveau", "off")
    await corriger(hass, "calendrier_absent", {"calendrier": "calendar.exemple_nouveau"})
    assert entree.options["calendrier"]["entite"] == "calendar.exemple_nouveau"
    reparations.async_controler(hass, entree, avec_entites=True)
    assert "calendrier_absent" not in ids_reparations(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reparations_pieces_et_zones(hass, services_simules):
    entree, moteur = await installer(hass)
    zone = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    pieces = list(zone.data["pieces"])
    # Zone sans pièce : la zone existe mais ne contient plus aucune pièce.
    donnees = dict(zone.data)
    donnees["pieces"] = []
    hass.config_entries.async_update_subentry(entree, zone, data=donnees)
    await hass.async_block_till_done()
    ids = ids_reparations(hass)
    assert "zone_sans_piece_" + zone.data["code"].lower() in ids, ids
    assert [i for i in ids if i.startswith("piece_sans_zone_")]
    # Correction d'une pièce sans zone : nouvelle zone créée pour elle.
    cle = pieces[0]
    await corriger(hass, "piece_sans_zone_" + cle, {"zone": "__nouvelle__"})
    codes = [s.data["code"] for s in entree.subentries.values() if s.subentry_type == "zone"]
    assert len(codes) == 2
    # Correction d'une zone vide : supprimée.
    await corriger(hass, "zone_sans_piece_" + zone.data["code"].lower(), {})
    assert zone.subentry_id not in entree.subentries
    # Les autres pièces restent sans zone tant qu'on ne les range pas : réparations toujours présentes, puis effacées.
    zone_restante = [s.data["code"] for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    for i in [i for i in ids_reparations(hass) if i.startswith("piece_sans_zone_")]:
        await corriger(hass, i, {"zone": zone_restante})
    assert [i for i in ids_reparations(hass) if i.startswith(("piece_sans_zone_", "zone_sans_piece_"))] == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reparation_moteur_pyscript_actif(hass, freezer, services_simules):
    """Simulation à côté d'un autre moteur : aucune réparation. Pilotage réel allumé puis autre moteur qui apparaît :
    pilotage réel éteint, réparation ouverte, simulation conservée ; elle s'efface quand l'autre moteur se tait."""
    entree = creer_entree(mode="actif")
    entree.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    pilotage = "input_boolean.chauffage_pilotage_reel"
    moteur.ecrire_reglage(pilotage, "on")                       # pilotage réel déjà allumé (aucun autre moteur)
    reparations.async_controler(hass, entree)
    assert "moteur_pyscript_actif" not in ids_reparations(hass)
    hass.states.async_set("pyscript.chauffage_regulateur", "simulation", {"mode": "SIMULATION"})   # simulation : rien
    reparations.async_controler(hass, entree)
    assert str(moteur.valeur(pilotage)) == "on" and "moteur_pyscript_actif" not in ids_reparations(hass)
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})      # passe en réel : coupé
    reparations.async_controler(hass, entree)
    assert str(moteur.valeur(pilotage)) == "off" and entree.options["mode"] == "actif"
    assert "moteur_pyscript_actif" in ids_reparations(hass)
    reparations.async_controler(hass, entree)                   # le pilotage est éteint : la réparation reste ouverte
    assert "moteur_pyscript_actif" in ids_reparations(hass)
    await corriger(hass, "moteur_pyscript_actif", {})
    assert entree.options["mode"] == "actif" and entree.runtime_data.mode == "actif"
    assert "moteur_pyscript_actif" not in ids_reparations(hass)
    reparations.async_controler(hass, entree)                   # simulation seule : rien de nouveau
    assert "moteur_pyscript_actif" not in ids_reparations(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reparations_effacees_a_la_suppression(hass, services_simules):
    entree, moteur = await installer(hass)
    reparations.async_controler(hass, entree, avec_entites=True)
    assert ids_reparations(hass)
    await hass.config_entries.async_unload(entree.entry_id)
    await hass.config_entries.async_remove(entree.entry_id)
    assert ids_reparations(hass) == []


# ---------------------------------------------------------------------------------------------------------------
# 6. Diagnostics et import de la mémoire (aller-retour par l'écran des options)
# ---------------------------------------------------------------------------------------------------------------

async def test_diagnostics_masques(hass, services_simules):
    entree, moteur = await installer(hass)
    options = dict(entree.options)
    options["notifications"] = {"services": ["notify.mobile_app_telephone_exemple"]}
    adresse = ":".join(["00", "11", "22", "33", "44", "55", "66", "77"])         # adresse radio fictive
    options["secours_ieee"] = {"ieee": adresse}
    hass.config_entries.async_update_entry(entree, options=options)
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, entree)
    texte = json.dumps(diag, default=str)
    assert adresse not in texte and "telephone_exemple" not in texte
    assert MASQUE in texte
    assert diag["configuration"]["mode"] == "observation" and diag["versions"]["home_assistant"]
    assert diag["memoire"]["reglages"] and diag["memoire"]["cles"]
    await hass.config_entries.async_unload(entree.entry_id)


@contextlib.contextmanager
def fichier_televerse(dossier, texte):
    chemin = dossier / "diagnostic.json"
    chemin.write_text(texte, encoding="utf-8")
    yield chemin


async def importer(hass, entree, texte, tmp_path, confirmer=True):
    """Parcours des options : Mémoire -> Restaurer depuis un fichier -> résumé -> confirmation."""
    from unittest.mock import patch
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "memoire"})
    assert r["step_id"] == "memoire"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"action": "fichier"})
    assert r["step_id"] == "memoire" and "fichier" in [str(k) for k in r["data_schema"].schema]
    with patch("homeassistant.components.file_upload.process_uploaded_file", lambda hass_, fid: fichier_televerse(tmp_path, texte)):
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"fichier": uuid.uuid4().hex})
    if r["type"] is FlowResultType.FORM and r.get("errors"):
        return r
    assert r["type"] is FlowResultType.FORM and "confirmer" in [str(k) for k in r["data_schema"].schema]
    assert "séjour" in r["description_placeholders"]["texte"].lower() or "sejour" in r["description_placeholders"]["texte"].lower()
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"confirmer": confirmer})
    return r


async def test_export_import_aller_retour_par_les_options(hass, hass_storage, services_simules, tmp_path):
    entree, moteur = await installer(hass)
    moteur.ecrire_reglage(NOM_CONFORT, "21.5")
    diag = await async_get_config_entry_diagnostics(hass, entree)
    texte = json.dumps(diag, default=str)
    moteur.ecrire_reglage(NOM_CONFORT, "18.0")                      # la mémoire change après la sauvegarde
    # Fichier tronqué : refusé, rien n'est remplacé.
    r = await importer(hass, entree, texte[: len(texte) // 2], tmp_path)
    assert r["errors"] == {"base": "fichier_refuse"}
    hass.config_entries.options.async_abort(r["flow_id"])
    # Autre version de format : refusée.
    autre = dict(diag, version_diagnostic=999)
    r = await importer(hass, entree, json.dumps(autre, default=str), tmp_path)
    assert r["errors"] == {"base": "fichier_refuse"}
    hass.config_entries.options.async_abort(r["flow_id"])
    assert moteur.valeur(NOM_CONFORT) == "18.0"
    # Fichier valide : confirmation demandée, puis mémoire remplacée (ancienne archivée) et entrée rechargée.
    r = await importer(hass, entree, texte, tmp_path, confirmer=False)
    assert r["errors"] == {"base": "confirmation_requise"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"confirmer": True})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    nouveau = entree.runtime_data
    assert nouveau is not moteur and nouveau.valeur(NOM_CONFORT) == "21.5"
    archives = [c for c in hass_storage if c.startswith(PREFIXE_MEMOIRE_ARCHIVE)]
    assert len(archives) == 1
    assert hass_storage[archives[0]]["data"]["reglages"][NOM_CONFORT]["v"] == "18.0"        # l'ancienne mémoire est gardée
    assert float(hass.states.get("number.chauffage_predictif_confort").state) == 21.5
    await hass.config_entries.async_unload(entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# 7. Déchargement / rechargement sans minuterie résiduelle ; panneau inscrit et retiré
# ---------------------------------------------------------------------------------------------------------------

async def test_dechargement_rechargement_sans_minuterie(hass, freezer, hass_storage, services_simules):
    entree, moteur = await installer(hass)
    assert tableau.URL_PANNEAU in hass.data["lovelace"].dashboards
    moteur.ecrire_reglage(NOM_CONFORT, "21.0")
    await hass.config_entries.async_unload(entree.entry_id)
    assert entree.state is ConfigEntryState.NOT_LOADED
    # Plus aucun abonnement ni minuterie du moteur ; panneau retiré ; états des entités indisponibles.
    assert moteur._desabonner == [] and moteur._annuler_maintien is None and moteur._annuler_demarrage is None
    assert moteur._abonnes == [] and moteur._tampon == [] and len(moteur._file) == 0
    assert tableau.URL_PANNEAU in hass.data["lovelace"].dashboards         # un rechargement ne ferme pas le tableau de bord
    calcul = moteur.dernier_calcul
    appels = len(services_simules["calendar.get_events"])
    for _ in range(36):                                                     # 3 h simulées sans le moteur
        freezer.tick(dt.timedelta(seconds=300))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert moteur.dernier_calcul == calcul and len(services_simules["calendar.get_events"]) == appels
    # Rechargements : la mémoire (réglage de l'utilisateur) est reprise, le panneau revient, aucun doublon.
    for _ in range(2):
        assert await hass.config_entries.async_setup(entree.entry_id)
        await hass.async_block_till_done()
        assert entree.runtime_data.valeur(NOM_CONFORT) == "21.0"
        assert tableau.URL_PANNEAU in hass.data["lovelace"].dashboards
        assert "tableau_indisponible" not in ids_reparations(hass)
        await entree.runtime_data.async_attendre_repos()
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entree.entry_id)
        assert tableau.URL_PANNEAU in hass.data["lovelace"].dashboards
    assert not [c for c in hass_storage if c.startswith(PREFIXE_MEMOIRE_ARCHIVE)]       # rien d'archivé sans suppression


async def test_panneau_inscrit_et_retire(hass, services_simules):
    from homeassistant.components.frontend import DATA_PANELS
    entree, moteur = await installer(hass)
    assert tableau.URL_PANNEAU in hass.data[DATA_PANELS]
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    config = await panneau.async_load(False)
    assert config["title"] and [v["title"] for v in config["views"]]
    assert "sejour" in json.dumps(config, ensure_ascii=False).lower()          # suit les pièces de l'entrée
    await hass.config_entries.async_unload(entree.entry_id)
    assert tableau.URL_PANNEAU in hass.data[DATA_PANELS]                       # déchargement seul (rechargement) : reste
    await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    assert hass.data["lovelace"].dashboards[tableau.URL_PANNEAU] is panneau    # mis à jour sur place, sans doublon
    await hass.config_entries.async_set_disabled_by(entree.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert tableau.URL_PANNEAU not in hass.data[DATA_PANELS]                   # désactivation : retiré
    assert tableau.URL_PANNEAU not in hass.data["lovelace"].dashboards
