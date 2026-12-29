"""Présence et Confort temporaire dans Home Assistant : le programme lu par le moteur, ce qui est un geste sur place et ce qui n'en est
pas un, la zone d'un appareil, l'écran de Configurer, la fonction de l'onglet, le rechargement."""
import copy
import datetime as dt

import pytest
from homeassistant.core import Context
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.chauffage_predictif import descriptions, fonctions_ha, presence_ha, tableau
from custom_components.chauffage_predictif.const import DOMAIN

from .test_pac import Banc, PIECES, horloge_utc  # noqa: F401

CONFORT_Z1 = "switch.%s_confort_temporaire_z1" % DOMAIN
VOLET = "cover.sejour"


def quand(heure, jour=13):
    return dt.datetime(2043, 1, jour, int(heure), int(heure % 1 * 60), tzinfo=dt_util.get_default_time_zone())


@pytest.fixture
async def maison(hass, freezer):
    """Mercredi, Confort de 6 h 30 à 8 h et de 17 h à 22 h 30, Éco le reste du temps ; il est 9 h 30."""
    b = Banc(hass, freezer, quand(9.5), 3.0, (18.0, 18.0, 18.0))

    def semaine():
        jour = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
        res = [("Éco", jour, jour + dt.timedelta(days=3))]
        for j in range(3):
            res += [("Confort", quand(6.5, 13 + j), quand(8, 13 + j)), ("Confort", quand(17, 13 + j), quand(22.5, 13 + j))]
        return res
    b.semaine = semaine
    hass.states.async_set(VOLET, "closed", {"current_position": 0})
    hass.states.async_set("binary_sensor.presence_bureau", "off", {"device_class": "occupancy"})
    return b


async def installer(b, presence, **k):
    from . import test_pac
    origine = test_pac.entree_pac

    def entree(**options):
        e = origine(**options)
        b.hass.config_entries  # noqa: B018
        nouvelles = dict(e.options, presence=presence)
        object.__setattr__(e, "options", type(e.options)(nouvelles))
        for sous in list(e.subentries.values()):
            if sous.data.get("cle") == "sejour":
                donnees = copy.deepcopy(dict(sous.data))
                donnees["fenetres"] = [{"orientation": 180, "surface": 2.0, "volet": VOLET}]
                object.__setattr__(sous, "data", type(sous.data)(donnees))
        return e
    test_pac.entree_pac = entree
    try:
        return await b.installer(**k)
    finally:
        test_pac.entree_pac = origine


def mode(b):
    return b.moteur.attributs(descriptions.interne("calendar_state"))["zones"]["Z1"]["current"]


def geste(b, etat="open", position=100, contexte=None):
    b.hass.states.async_set(VOLET, etat, {"current_position": position}, context=contexte)


async def test_volet_manoeuvre_sur_place_met_la_zone_en_confort(hass, maison):
    b = await installer(maison, {"active": True})
    assert mode(b) == "ECO"
    geste(b)
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.moteur.async_attendre_repos()
    assert mode(b) == "CONFORT"
    etat = hass.states.get(CONFORT_Z1)
    assert etat.state == "on" and etat.attributes["explication"] == "Confort jusqu'à 14 h (volet manœuvré)"
    assert dt.datetime.fromisoformat(etat.attributes["fin"]) == quand(14)
    zone = b.moteur.attributs(descriptions.interne("regulateur"))["zones"]["sejour"]
    assert zone["cible_optimisee"] == 21.0                                       # le moteur chauffe vraiment vers le Confort
    # À 14 h, retour au programme.
    b.freezer.move_to(quand(14.05))
    await b.passer(2)
    b.pilote and b.moteur.presence._passer()
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.moteur.async_attendre_repos()
    assert mode(b) == "ECO" and hass.states.get(CONFORT_Z1).state == "off"
    await b.fermer()


CAS_PAS_UN_GESTE = ["automatisation", "application", "service", "service_groupe", "retour", "trop_peu", "course_reelle", "course_lente",
                    "liste_en_texte", "groupe_de_groupes", "scene", "scene_allumee", "bouton_du_volet", "bouton_par_piece"]


def ranger_volet_et_bouton(hass):
    """Le volet et son bouton « position favorite » : deux entités du même appareil, comme avec TaHoma."""
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    autre = MockConfigEntry(domain="tahoma")
    autre.add_to_hass(hass)
    appareil = dr.async_get(hass).async_get_or_create(config_entry_id=autre.entry_id, identifiers={("tahoma", "volet")})
    hass.states.async_remove(VOLET)                                              # le registre refuse un nom déjà pris par un état
    for domaine, nom in (("cover", "sejour"), ("button", "sejour_favorite")):
        ligne = er.async_get(hass).async_get_or_create(domaine, "tahoma", nom, suggested_object_id=nom, device_id=appareil.id, config_entry=autre)
        assert ligne.entity_id == "%s.%s" % (domaine, nom)
    hass.states.async_set(VOLET, "closed", {"current_position": 0})


@pytest.mark.parametrize("cas", CAS_PAS_UN_GESTE)
async def test_ce_qui_n_est_pas_un_geste(hass, maison, cas):
    b = await installer(maison, {"active": True})
    hass.states.async_set("cover.tous", "closed", {"entity_id": [VOLET]})
    hass.states.async_set("cover.toute_la_maison", "closed", {"entity_id": ["cover.tous"]})
    for domaine, service in (("cover", "open_cover"), ("scene", "turn_on"), ("homeassistant", "turn_on"), ("button", "press")):
        hass.services.async_register(domaine, service, lambda appel: None)

    async def ordre(domaine, service, donnees):
        """Ordre sans compte ni parent, comme ceux d'une automatisation horaire ou d'une autre intégration."""
        await hass.services.async_call(domaine, service, donnees, blocking=True, context=Context())
        b.freezer.tick(dt.timedelta(seconds=2))
    if cas == "automatisation":
        geste(b, contexte=Context(parent_id="x"))
    elif cas == "application":
        geste(b, contexte=Context(user_id="u"))
    elif cas == "service":
        await hass.services.async_call("cover", "open_cover", {"entity_id": VOLET}, blocking=True)
        b.freezer.tick(dt.timedelta(seconds=40))                                 # la fin de course n'a plus le contexte de l'appel
        geste(b)
    elif cas == "service_groupe":
        await hass.services.async_call("cover", "open_cover", {"entity_id": "cover.tous"}, blocking=True)
        geste(b)
    elif cas == "retour":
        hass.states.async_set(VOLET, "unavailable")
        geste(b)
        b.freezer.tick(dt.timedelta(seconds=30))
        geste(b, "closed", 0)
    elif cas == "course_reelle":                                                 # relevé d'un vrai volet : un nouveau contexte à chaque état
        await ordre("cover", "open_cover", {"entity_id": VOLET})
        for attente, etat, position in ((0, "opening", 0), (20, "opening", 60), (2, "open", 100)):
            b.freezer.tick(dt.timedelta(seconds=attente))
            geste(b, etat, position)
    elif cas == "course_lente":                                                  # la fin de course arrive plus de 5 minutes après l'ordre
        await ordre("cover", "open_cover", {"entity_id": VOLET})
        geste(b, "opening", 0)
        b.freezer.tick(dt.timedelta(minutes=6))
        geste(b, "opening", 50)
        geste(b, "open", 100)
    elif cas == "liste_en_texte":
        await ordre("cover", "open_cover", {"entity_id": "cover.autre, " + VOLET})
        geste(b)
    elif cas == "groupe_de_groupes":
        await ordre("cover", "open_cover", {"entity_id": "cover.toute_la_maison"})
        geste(b)
    elif cas == "scene":                                                         # scène de la box : elle ne dit pas quels volets bougent
        await ordre("scene", "turn_on", {"entity_id": "scene.matin"})
        geste(b)
    elif cas == "scene_allumee":
        await ordre("homeassistant", "turn_on", {"entity_id": "scene.matin"})
        geste(b)
    elif cas == "bouton_du_volet":
        ranger_volet_et_bouton(hass)
        await ordre("button", "press", {"entity_id": "button.sejour_favorite"})
        geste(b, "open", 40)
    elif cas == "bouton_par_piece":
        await ordre("button", "press", {"area_id": "sejour"})
        geste(b, "open", 40)
    else:
        geste(b, "closed", 3)
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.moteur.async_attendre_repos()
    assert mode(b) == "ECO" and hass.states.get(CONFORT_Z1).state == "off"
    b.freezer.tick(dt.timedelta(minutes=10))
    geste(b, "closing", 100)                                                     # dix minutes plus tard, une vraie main
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(CONFORT_Z1).state == "on"
    await b.fermer()


async def test_confort_temporaire_sans_detection(hass, maison):
    """L'interrupteur marche même fonction éteinte, survit à un rechargement, et s'arrête à la demande."""
    b = await installer(maison, {})
    geste(b)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(CONFORT_Z1).state == "off"                             # détection éteinte
    await hass.services.async_call("number", "set_value", {"entity_id": "number.%s_confort_temporaire_duree" % DOMAIN, "value": 3}, blocking=True)
    moteur = b.moteur
    await b.regler(CONFORT_Z1, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.moteur.async_attendre_repos()
    assert b.moteur is moteur and mode(b) == "CONFORT"
    assert "Confort jusqu'à 12 h" in hass.states.get(CONFORT_Z1).attributes["explication"]
    assert await hass.config_entries.async_reload(b.entree.entry_id)
    await hass.async_block_till_done()
    await b.moteur.async_attendre_repos()
    assert hass.states.get(CONFORT_Z1).state == "on" and mode(b) == "CONFORT"
    await b.regler(CONFORT_Z1, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.moteur.async_attendre_repos()
    assert mode(b) == "ECO"
    await b.fermer()


async def test_un_passage_sans_effet_n_ecrit_rien(hass, maison, monkeypatch):
    b = await installer(maison, {"active": True})
    presence, ecrits, vus = b.moteur.presence, [], []
    presence._passer()
    monkeypatch.setattr(presence._store, "async_delay_save", lambda *a: ecrits.append(a))
    presence.abonner(lambda: vus.append(1))
    for _ in range(30):
        b.freezer.tick(dt.timedelta(minutes=1))
        presence._passer()
    assert ecrits == [] and vus == []
    await b.fermer()


async def test_personnes_sorties(hass, maison):
    hass.states.async_set("person.a", "home")
    b = await installer(maison, {"active": True, "personnes": ["person.a"]})
    geste(b)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(CONFORT_Z1).state == "on"
    hass.states.async_set("person.a", "not_home")
    b.moteur.presence._passer()
    b.freezer.tick(dt.timedelta(minutes=16))
    b.moteur.presence._passer()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(CONFORT_Z1).state == "off"
    await b.fermer()


async def test_zone_d_un_appareil(hass, maison):
    """Avec plusieurs zones, un appareil compte pour la zone de sa pièce de Home Assistant ; sans pièce, il est signalé."""
    b = await installer(maison, {})
    bureau = ar.async_get(hass).async_get_or_create("Bureau")
    ligne = er.async_get(hass).async_get_or_create("binary_sensor", "test", "p", suggested_object_id="presence_bureau_2")
    er.async_get(hass).async_update_entity(ligne.entity_id, area_id=bureau.id)
    zones = [{"code": "Z1", "nom": "Jour", "pieces": ["sejour"], "sous_id": "a"}, {"code": "Z2", "nom": "Nuit", "pieces": ["chambre", "bureau"], "sous_id": "b"}]
    original = presence_ha.reglages.zones_de
    presence_ha.reglages.zones_de = lambda entry: zones
    try:
        places, perdues = presence_ha.zones_des_appareils(hass, b.entree, [VOLET, ligne.entity_id, "switch.inconnu"])
    finally:
        presence_ha.reglages.zones_de = original
    assert places == {VOLET: "Z1", ligne.entity_id: "Z2"} and perdues == ["switch.inconnu"]
    await b.fermer()


async def test_ecran_et_fonction(hass, maison):
    b = await installer(maison, {})
    lues = {f["cle"]: f for f in (await fonctions_ha.async_lire(hass))["fonctions"]}
    assert lues["presence"]["active"] is False and lues["presence"]["etat_prerequis"][0].startswith("✓ 1 appareil") and "delestage" not in lues
    r = await hass.config_entries.options.async_init(b.entree.entry_id)
    assert "presence" in r["menu_options"] and "delestage" not in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "presence"})
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "presence"
    saisie = {"active": True, "capteurs": ["binary_sensor.presence_bureau"], "pivot": "20:00:00", "marge_min": 30, "meme_absent": False}
    r = await hass.config_entries.options.async_configure(r["flow_id"], saisie)
    assert r["errors"] == {"pivot": "presence_pivot"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], dict(saisie, pivot="13:30:00"))
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert b.entree.options["presence"]["active"] and presence_ha.reglages_purs(b.entree.options)["pivot"] == 13.5
    vues = tableau.configuration_tableau({"options": dict(b.entree.options)}, [], ["Z1"])["views"]
    assert "Présence" in [v["title"] for v in vues]
    assert hass.states.get("sensor.%s_presence" % DOMAIN).state == "0"
    # Capteur occupé plus de 5 minutes : Confort.
    await b.moteur.async_attendre_repos()
    hass.states.async_set("binary_sensor.presence_bureau", "on", {"device_class": "occupancy"})
    b.moteur.presence._passer()
    b.freezer.tick(dt.timedelta(minutes=6))
    b.moteur.presence._passer()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(CONFORT_Z1).state == "on"
    assert set(PIECES)
    await b.fermer()
