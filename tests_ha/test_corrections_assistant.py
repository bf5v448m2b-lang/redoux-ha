"""Corrections de l'assistant après un essai réel : têtes d'une zone sans thermomètre, mémoire d'une installation
précédente, type de chauffage sans préselection, pièce voisine (sens et réciprocité), fenêtres avec volets, météo
recommandée en France. L'écriture dans un calendrier est testée dans `test_calendrier_modele.py`."""
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.chauffage_predictif import flux_pur
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, CLE_MEMOIRE_VEILLE, DOMAIN, PREFIXE_MEMOIRE_ARCHIVE
from custom_components.chauffage_predictif.transfert_memoire import NOM_MODELE

from .conftest import champ_plat, creer_entree, passer_donnees, passer_infos
from .test_detection import valeurs_proposees

ETAPES_DE_BASE = {"user": {"observation": True}, "securite": {"securite_lue": True}, "besoins": {"type_chauffage": "radiateurs"},
                  "calendrier_choix": {"mode": "existant"}}


def ajouter_zone(hass, liste, nom, thermometre=True, tetes=1):
    """Une zone de HA avec un thermomètre (facultatif) et `tetes` têtes, chacun sur son propre appareil."""
    cle = nom.lower().replace("é", "e")
    zone = ar.async_get(hass).async_create(nom)
    appareils, entites = dr.async_get(hass), er.async_get(hass)

    def poser(domaine, suffixe, nom_appareil):
        d = appareils.async_get_or_create(config_entry_id=liste.entry_id, identifiers={("test", "%s_%s" % (suffixe, cle))},
                                          name=nom_appareil)
        entites.async_get_or_create(domaine, "test", "%s_%s" % (suffixe, cle), device_id=d.id,
                                    suggested_object_id="test_%s_%s" % (suffixe, cle))
        appareils.async_update_device(d.id, area_id=zone.id)
        return "%s.test_%s_%s" % (domaine, suffixe, cle)
    if thermometre:
        eid = poser("sensor", "therm", "Thermomètre " + cle)
        hass.states.async_set(eid, "19", {"device_class": "temperature", "friendly_name": "Thermomètre " + cle})
    for i in range(tetes):
        eid = poser("climate", "tete%d" % i, "Tête %d %s" % (i + 1, cle))
        hass.states.async_set(eid, "heat", {"friendly_name": "Tête %d %s" % (i + 1, cle), "hvac_action": "idle"})
    return zone


def monde(hass, orphelin=True):
    """Zone « Salon » complète ; zone « Séjour » avec une tête et sans thermomètre (si `orphelin`) ; relais, calendrier, météo."""
    liste = MockConfigEntry(domain="test")
    liste.add_to_hass(hass)
    ajouter_zone(hass, liste, "Salon")
    if orphelin:
        ajouter_zone(hass, liste, "Séjour", thermometre=False)
    hass.states.async_set("switch.test_relais", "off", {})
    hass.states.async_set("calendar.test_cal", "off", {})
    hass.states.async_set("weather.test_meteo", "sunny", {})
    return liste


async def demarrer(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    return r


async def avancer(hass, r, arret, surcharge=None):
    """Valide chaque écran avec ses valeurs proposées (plus `surcharge[écran]`) jusqu'à l'un des écrans `arret`."""
    surcharge = dict(ETAPES_DE_BASE, **(surcharge or {}))
    for _ in range(40):
        if r["type"] is not FlowResultType.FORM or r["step_id"] in arret:
            return r
        saisie = valeurs_proposees(r["data_schema"])
        saisie.update(surcharge.get(r["step_id"], {}))
        r = await hass.config_entries.flow.async_configure(r["flow_id"], saisie)
    raise AssertionError("l'assistant ne se termine pas")


def proposees(r, nom):
    """Valeur proposée (préremplie) du champ `nom` d'un écran."""
    return (champ_plat(r["data_schema"], nom)[0].description or {}).get("suggested_value")


def champ_valeur(r, nom):
    return champ_plat(r["data_schema"], nom)[1]


# ---------------------------------------------------------------------------------------------------------------
# Type de chauffage : un choix explicite, sans préselection
# ---------------------------------------------------------------------------------------------------------------

async def test_type_de_chauffage_sans_preselection(hass):
    monde(hass)
    r = await demarrer(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"observation": True})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["step_id"] == "besoins"
    assert proposees(r, "type_chauffage") is None
    libelles = [o["label"] for o in champ_valeur(r, "type_chauffage").config["options"]]
    assert libelles == ["Plancher chauffant à eau, avec chaudière gaz (sol tiède, chaleur lente)",
                        "Radiateurs à eau, avec chaudière gaz (chaleur rapide)",
                        "Radiateurs électriques (un relais par radiateur)",
                        "Pompe à chaleur air/air (splits)"]
    assert proposees(r, "volets_pilotes") in (None, False)
    with pytest.raises(Exception):        # sans choix, l'écran est refusé
        await hass.config_entries.flow.async_configure(r["flow_id"], {})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"type_chauffage": "plancher"})
    assert r["step_id"] == "prerequis"
    r = await passer_infos_suite(hass, r)
    assert r["step_id"] == "chaudiere"


async def passer_infos_suite(hass, r):
    """Depuis « Ce qu'il vous faut » : sécurité, puis données (sans mémoire à reprendre)."""
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"securite_lue": True})
    return await hass.config_entries.flow.async_configure(r["flow_id"], {})


# ---------------------------------------------------------------------------------------------------------------
# Têtes rangées dans une zone de HA sans thermomètre
# ---------------------------------------------------------------------------------------------------------------

async def parcours_orphelin(hass, choix):
    r = await avancer(hass, await demarrer(hass), ("tete_sans_thermometre",))
    assert r["step_id"] == "tete_sans_thermometre"
    pl = r["description_placeholders"]
    assert pl["question"] == "Séjour : 1 tête sans thermomètre. À quelle pièce appartient-elle ?"
    assert "Tête 1 sejour" in pl["tetes"] and "climate." not in pl["tetes"]
    options = [o["value"] for o in champ_valeur(r, "piece").config["options"]]
    assert options == ["salon", flux_pur.CLE_IGNORER]                  # les pièces trouvées, puis « Ignorer »
    assert proposees(r, "piece") is None                                # aucune préselection
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"piece": choix})
    assert r["step_id"] == "piece"
    r = await avancer(hass, r, ("rien",))
    assert r["type"] is FlowResultType.CREATE_ENTRY
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    return {s.data["cle"]: dict(s.data) for s in entree.subentries.values() if s.subentry_type == "piece"}


async def test_tete_d_une_zone_sans_thermometre_rattachee_a_une_piece(hass, services_simules):
    monde(hass)
    pieces = await parcours_orphelin(hass, "salon")
    assert sorted(pieces) == ["salon"]
    assert sorted(t["entite"] for t in pieces["salon"]["tetes"]) == ["climate.test_tete0_salon", "climate.test_tete0_sejour"]
    await hass.async_block_till_done()


async def test_tete_d_une_zone_sans_thermometre_ignoree(hass, services_simules):
    monde(hass)
    pieces = await parcours_orphelin(hass, flux_pur.CLE_IGNORER)
    assert [t["entite"] for t in pieces["salon"]["tetes"]] == ["climate.test_tete0_salon"]
    await hass.async_block_till_done()


async def test_pas_d_ecran_sans_zone_orpheline(hass, services_simules):
    monde(hass, orphelin=False)
    r = await avancer(hass, await demarrer(hass), ("tete_sans_thermometre", "options"))
    assert r["step_id"] == "options"


async def test_retour_sur_le_rattachement_ne_double_pas_les_tetes(hass, services_simules):
    monde(hass)
    r = await avancer(hass, await demarrer(hass), ("tete_sans_thermometre",))
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"piece": "salon"})
    assert r["step_id"] == "piece" and len(proposees(r, "appareils_tetes")) == 2
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"revenir": True})
    assert r["step_id"] == "tete_sans_thermometre"
    assert proposees(r, "piece") == "salon"                             # le choix est réaffiché
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"piece": "salon"})
    assert len(proposees(r, "appareils_tetes")) == 2                    # toujours 2, jamais 3
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"revenir": True})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"piece": flux_pur.CLE_IGNORER})
    assert len(proposees(r, "appareils_tetes")) == 1


# ---------------------------------------------------------------------------------------------------------------
# Mémoire d'une installation précédente
# ---------------------------------------------------------------------------------------------------------------

def stocker_ancienne_memoire(hass_storage):
    donnees = {"version_moteur": 1, "reglages": {}, "enregistre_le": "2054-03-07T09:05:00+00:00",
               "cles": {NOM_MODELE: {"v": None, "a": {"zones": {"salon": {}, "chambre": {}}}, "maj": "2054-03-07T09:05:00+00:00"}}}
    hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": donnees}
    return donnees


async def test_pas_de_memoire_pas_d_ecran(hass, hass_storage, services_simules):
    monde(hass)
    r = await demarrer(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "chaudiere"


async def test_memoire_trouvee_reprise(hass, hass_storage, services_simules):
    monde(hass, orphelin=False)
    ancienne = stocker_ancienne_memoire(hass_storage)
    r = await demarrer(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "memoire_trouvee"
    pl = r["description_placeholders"]
    assert "mars 2054" in pl["date"] and "chambre" in pl["pieces"] and "salon" in pl["pieces"]
    assert pl["reprise"] == ""                                          # pas d'ancien moteur : pas de phrase en plus
    assert proposees(r, "choix") == "reprendre"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"choix": "reprendre"})
    assert r["step_id"] == "donnees"
    r = await passer_donnees(hass, r)
    assert r["step_id"] == "chaudiere"
    r = await avancer(hass, r, ("rien",))
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.runtime_data.memoire._derniere["enregistre_le"] == ancienne["enregistre_le"]       # mémoire chargée
    assert not [k for k in hass_storage if k.startswith(PREFIXE_MEMOIRE_ARCHIVE)]                  # rien d'archivé


async def test_memoire_trouvee_repartir_de_zero_archive_puis_retire(hass, hass_storage, services_simules):
    monde(hass, orphelin=False)
    ancienne = stocker_ancienne_memoire(hass_storage)
    hass_storage[CLE_MEMOIRE_VEILLE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE_VEILLE,
                                        "data": {"jour": "2054-03-06", "donnees": ancienne}}
    hass.states.async_set("pyscript.chauffage_regulateur", "ok", {})        # un ancien moteur est présent
    r = await demarrer(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "memoire_trouvee"
    assert "Mémoire apprise" in r["description_placeholders"]["reprise"]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"choix": "zero"})
    assert r["step_id"] == "donnees"
    archives = [k for k in hass_storage if k.startswith(PREFIXE_MEMOIRE_ARCHIVE)]
    assert len(archives) == 1 and hass_storage[archives[0]]["data"]["enregistre_le"] == ancienne["enregistre_le"]
    assert CLE_MEMOIRE not in hass_storage and CLE_MEMOIRE_VEILLE not in hass_storage
    # Revenir ne repropose pas un choix déjà fait : on remonte à l'écran d'avant.
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"revenir": True})
    assert r["step_id"] == "securite"
    r = await avancer(hass, r, ("rien",), {"user": {"observation": True}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.runtime_data.memoire._derniere is None                 # l'entrée démarre sans mémoire
    assert len([k for k in hass_storage if k.startswith(PREFIXE_MEMOIRE_ARCHIVE)]) == 1


async def test_memoire_non_retiree_si_l_archivage_echoue(hass, hass_storage, services_simules, monkeypatch):
    from custom_components.chauffage_predictif.memoire import Memoire

    async def echec(self):
        return None
    monkeypatch.setattr(Memoire, "async_archiver", echec)
    monde(hass, orphelin=False)
    stocker_ancienne_memoire(hass_storage)
    r = await demarrer(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"observation": True})
    r = await passer_infos(hass, r)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"choix": "zero"})
    assert r["step_id"] == "memoire_trouvee" and r["errors"] == {"choix": "archivage_impossible"}
    assert CLE_MEMOIRE in hass_storage                                   # rien n'est retiré sans archive


# ---------------------------------------------------------------------------------------------------------------
# Pièce voisine : sens et réciprocité
# ---------------------------------------------------------------------------------------------------------------

async def test_piece_voisine_reciproque_refusee(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    manager = hass.config_entries.subentries
    sejour = [s for s in entree.subentries.values() if s.unique_id == "sejour"][0]
    # La chambre suit le séjour (réglé dans la petite pièce).
    chambre = [s for s in entree.subentries.values() if s.unique_id == "chambre"][0]
    hass.config_entries.async_update_subentry(entree, chambre, data=dict(chambre.data, ouverte_sur="sejour"))
    # Le séjour ne peut pas suivre la chambre : « une seule des deux peut suivre l'autre ».
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": sejour.subentry_id})
    r = await manager.async_configure(r["flow_id"], {})
    assert r["step_id"] == "piece"
    propose = proposees(r, "fenetres")
    saisie = {"nom": "Séjour", "zone": "Z1", "fenetres_section": {"fenetres": propose},
              "avance_piece": {"sonde": "sensor.test_sejour_temperature",
                               "tetes": ["climate.test_tete_sejour_1", "climate.test_tete_sejour_2"]},
              "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False,
                                "ouverte_sur": "chambre", "tolerance_ouverte": 1.5}}
    # Désormais la chambre n'est plus proposée au séjour : le choix est refusé par l'écran lui-même.
    assert "chambre" not in [o["value"] for o in champ_valeur(r, "ouverte_sur").config["options"]]
    with pytest.raises(InvalidData):
        await manager.async_configure(r["flow_id"], saisie)
    # Sans réciprocité (la chambre ne suit plus le séjour), le même réglage est accepté.
    hass.config_entries.async_update_subentry(entree, chambre, data=dict(chambre.data, ouverte_sur=None))
    _m = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": sejour.subentry_id})
    r = await manager.async_configure(_m["flow_id"], {})
    r = await manager.async_configure(r["flow_id"], saisie)
    assert r["type"] in (FlowResultType.FORM, FlowResultType.ABORT)
    if r["type"] is FlowResultType.FORM:
        assert "ouverte_sur" not in (r.get("errors") or {})


# ---------------------------------------------------------------------------------------------------------------
# Fenêtres et volets
# ---------------------------------------------------------------------------------------------------------------

async def test_volet_propose_dans_chaque_fenetre_et_option_cochee(hass, services_simules):
    monde(hass, orphelin=False)
    hass.states.async_set("cover.test_volet", "open", {})
    r = await avancer(hass, await demarrer(hass), ("piece",))
    assert r["step_id"] == "piece"
    assert set(champ_valeur(r, "fenetres").config["fields"]) == {"orientation", "largeur", "hauteur", "volet"}
    r = await avancer(hass, r, ("options",), {"piece": {"fenetres_section": {"fenetres": [
        {"orientation": "S", "largeur": 120, "hauteur": 140, "volet": "cover.test_volet"}]}}})
    assert r["step_id"] == "options"
    cle = [k for k in r["data_schema"].schema if str(k) == "volets"][0]
    assert cle.default() is True                                         # proposée cochée
    r = await avancer(hass, r, ("rien",))
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["options"]["volets"] is True
    piece = [s for s in entree.subentries.values() if s.subentry_type == "piece"][0]
    assert piece.data["fenetres"][0]["volet"] == "cover.test_volet"
    await hass.async_block_till_done()


async def test_douche_et_humidite_messages_clairs(hass, services_simules):
    """Douche cochée sans capteur d'humidité, puis option « Humidité » décochée : une phrase simple, jamais un chemin de la fiche."""
    liste = monde(hass, orphelin=False)
    r = await avancer(hass, await demarrer(hass), ("piece",))
    saisie = dict(valeurs_proposees(r["data_schema"]), options_piece={"douche": True})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], saisie)
    assert r["errors"] == {"douche": "humidite_manquante"} and r["description_placeholders"]["erreurs"] == ""
    er.async_get(hass).async_get_or_create("sensor", "test", "hum", suggested_object_id="test_hum", config_entry=liste)
    hass.states.async_set("sensor.test_hum", "50", {"device_class": "humidity"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], dict(saisie, avance_piece={"humidite": "sensor.test_hum"}))
    r = await avancer(hass, r, ("options",))
    options = dict(valeurs_proposees(r["data_schema"]), humidite=False)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], options)
    assert r["step_id"] == "options" and r["errors"] == {"humidite": "humidite_necessaire"}


async def test_sans_volet_option_non_cochee_et_champ_absent(hass, services_simules):
    monde(hass, orphelin=False)
    r = await avancer(hass, await demarrer(hass), ("piece",))
    assert "volet" not in champ_valeur(r, "fenetres").config["fields"]
    r = await avancer(hass, r, ("options",), {"piece": {"fenetres_section": {"fenetres": [{"orientation": "S", "largeur": 120, "hauteur": 140}]}}})
    cle = [k for k in r["data_schema"].schema if str(k) == "volets"][0]
    assert cle.default() is False


# ---------------------------------------------------------------------------------------------------------------
# Météo recommandée en France
# ---------------------------------------------------------------------------------------------------------------

async def test_meteo_france_preselectionnee(hass, services_simules):
    monde(hass, orphelin=False)
    hass.states.async_set("weather.a_premiere", "sunny", {})                    # première par ordre alphabétique
    er.async_get(hass).async_get_or_create("weather", "meteo_france", "mf1", suggested_object_id="ville_mf")
    hass.states.async_set("weather.ville_mf", "sunny", {})
    r = await avancer(hass, await demarrer(hass), ("meteo",))
    assert proposees(r, "previsions") == "weather.ville_mf"
    assert "recommandé en France : prévisions à l'heure" in r["description_placeholders"]["conseil"]


async def test_meteo_sans_meteo_france_inchangee(hass, services_simules):
    monde(hass, orphelin=False)
    hass.states.async_set("weather.a_premiere", "sunny", {})
    r = await avancer(hass, await demarrer(hass), ("meteo",))
    assert proposees(r, "previsions") == "weather.a_premiere"
    assert r["description_placeholders"]["conseil"] == ""
