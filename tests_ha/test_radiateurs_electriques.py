"""Radiateurs électriques par relais : têtes virtuelles (climate), assistant sans chaudière ni têtes, relais partagés,
coupure des relais à la désactivation, absence de réparation de chaudière à tort."""
import copy

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.chauffage_predictif import config_modele, moteur_ha, radiateurs_electriques as rad
from custom_components.chauffage_predictif.const import DOMAIN
from custom_components.chauffage_predictif.moteur import chauffage_fiche

from .conftest import fiche, passer_infos
from .test_flux import etape, preparer_maison

R_SEJOUR_1 = "switch.test_rad_sejour_1"
R_SEJOUR_2 = "switch.test_rad_sejour_2"
R_CHAMBRE = "switch.test_rad_chambre"
R_BUREAU = "switch.test_rad_bureau"
TETE_SEJOUR_1 = "climate.chauffage_predictif_radiateur_sejour_1"
TETE_SEJOUR_2 = "climate.chauffage_predictif_radiateur_sejour_2"
TETE_CHAMBRE = "climate.chauffage_predictif_radiateur_chambre_1"
RELAIS = {"sejour": [R_SEJOUR_1, R_SEJOUR_2], "chambre": [R_CHAMBRE], "bureau": [R_BUREAU]}


def entree_electrique(mode="observation"):
    """Entrée électrique : la fiche de test sans chaudière ni têtes réelles, une tête virtuelle par relais."""
    brut = copy.deepcopy(fiche("radiateurs_3_pieces"))
    brut["chaudiere"] = {"commande": "aucune"}
    brut.pop("tetes", None)
    for cle, p in brut["pieces"].items():
        p["relais_radiateurs"] = list(RELAIS[cle])
        p["tetes"] = rad.tetes_virtuelles(cle, p["nom"], RELAIS[cle])
    data, options, sous = config_modele.fiche_vers_entree(brut)
    options = dict(options, mode=mode, type_chauffage="electrique")
    return MockConfigEntry(domain=DOMAIN, title="Redoux", data=data, options=options,
                           subentries_data=sous, unique_id=DOMAIN)


def monter_relais(hass, etat="off"):
    """Relais et thermomètres fictifs (états posés avant le démarrage de l'intégration)."""
    for cle, liste in RELAIS.items():
        for r in liste:
            hass.states.async_set(r, etat)
        hass.states.async_set("sensor.test_%s_temperature" % cle, "18.5", {"device_class": "temperature"})


def services_relais(hass):
    """Les services du relais changent vraiment son état (comme un relais Zigbee) ; liste des ordres reçus.
    À poser après le démarrage : le chargement de la plateforme « switch » de HA enregistre ses propres services."""
    appels = []

    async def allumer(call):
        appels.append(("on", call.data["entity_id"]))
        hass.states.async_set(call.data["entity_id"], "on")

    async def eteindre(call):
        appels.append(("off", call.data["entity_id"]))
        hass.states.async_set(call.data["entity_id"], "off")
    hass.services.async_register("switch", "turn_on", allumer)
    hass.services.async_register("switch", "turn_off", eteindre)
    return appels


async def installer(hass, services_simules, mode="actif", etat="off"):
    entree = entree_electrique(mode)
    entree.add_to_hass(hass)
    monter_relais(hass, etat)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    await entree.runtime_data.async_attendre_repos()
    return entree, services_relais(hass)


def piloter(entree):
    """« Pilotage réel » et « Chauffage général » allumés, sans lancer de calcul : les ordres du test sont les seuls."""
    for nom in (moteur_ha.NOM_PILOTAGE_REEL, moteur_ha.NOM_GENERAL):
        entree.runtime_data.bus._reglages.ecrire(nom, "on", None)
    entree.runtime_data._radiateurs_commandes = True
    entree.runtime_data._planifier = lambda *_a, **_k: None
    assert entree.runtime_data.commande_radiateurs


async def test_tetes_virtuelles_creees_avec_noms_d_usage(hass, services_simules):
    entree, _appels = await installer(hass, services_simules)
    for eid, nom in ((TETE_SEJOUR_1, "Radiateur du séjour"), (TETE_SEJOUR_2, "Radiateur 2 du séjour"),
                     (TETE_CHAMBRE, "Radiateur de la chambre")):
        etat = hass.states.get(eid)
        assert etat is not None and etat.attributes["friendly_name"] == nom
        assert etat.state == "heat" and etat.attributes["hvac_action"] == "idle"
        assert etat.attributes["current_temperature"] == 18.5
        assert etat.attributes["min_temp"] == 5 and etat.attributes["max_temp"] == 40
    # Têtes rangées dans la sous-entrée de leur pièce, sans appareil : le nom d'usage reste « Radiateur du séjour ».
    registre = er.async_get(hass)
    assert registre.async_get(TETE_SEJOUR_1).device_id is None and registre.async_get(TETE_SEJOUR_1).config_subentry_id is not None
    # Le moteur a chargé la fiche : têtes virtuelles en rôle vanne, aucune chaudière commandée.
    fiche_moteur, erreurs = chauffage_fiche.charger(moteur_ha.fiche_depuis_entree(entree))
    assert erreurs == [] and fiche_moteur["chaudiere"]["commande"] == "aucune"
    assert [t["entite"] for t in fiche_moteur["pieces"]["sejour"]["tetes"]] == [TETE_SEJOUR_1, TETE_SEJOUR_2]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_consigne_d_ouverture_ferme_le_relais_puis_fermeture_l_ouvre(hass, services_simules):
    entree, appels = await installer(hass, services_simules)
    piloter(entree)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 30}, blocking=True)
    assert appels == [("on", R_SEJOUR_1)]
    assert hass.states.get(R_SEJOUR_2).state == "off"                         # l'autre radiateur n'est pas touché
    etat = hass.states.get(TETE_SEJOUR_1)
    assert etat.attributes["hvac_action"] == "heating" and etat.attributes["temperature"] == 30
    # Une consigne identique ne renvoie aucun ordre.
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 30}, blocking=True)
    assert appels == [("on", R_SEJOUR_1)]
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 5}, blocking=True)
    assert appels[-1] == ("off", R_SEJOUR_1) and hass.states.get(TETE_SEJOUR_1).attributes["hvac_action"] == "idle"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_mode_arret_ouvre_le_relais_et_chauffage_le_referme(hass, services_simules):
    entree, appels = await installer(hass, services_simules)
    piloter(entree)
    await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": TETE_CHAMBRE, "hvac_mode": "heat"}, blocking=True)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_CHAMBRE, "temperature": 30}, blocking=True)
    assert hass.states.get(R_CHAMBRE).state == "on"
    await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": TETE_CHAMBRE, "hvac_mode": "off"}, blocking=True)
    assert hass.states.get(R_CHAMBRE).state == "off" and hass.states.get(TETE_CHAMBRE).attributes["hvac_action"] == "off"
    await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": TETE_CHAMBRE, "hvac_mode": "heat"}, blocking=True)
    assert hass.states.get(R_CHAMBRE).state == "on"                          # la consigne 30 reste : le relais se referme
    await hass.config_entries.async_unload(entree.entry_id)


async def test_relais_indisponible_tete_indisponible(hass, services_simules):
    entree, appels = await installer(hass, services_simules)
    hass.states.async_set(R_BUREAU, "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("climate.chauffage_predictif_radiateur_bureau_1").state == "unavailable"
    hass.states.async_set(R_BUREAU, "off")
    await hass.async_block_till_done()
    assert hass.states.get("climate.chauffage_predictif_radiateur_bureau_1").state == "heat"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_observation_aucun_ordre_au_relais(hass, services_simules):
    entree, appels = await installer(hass, services_simules, mode="observation")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 30}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": TETE_SEJOUR_1, "hvac_mode": "off"}, blocking=True)
    assert appels == [] and hass.states.get(R_SEJOUR_1).state == "off"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_demarrage_ne_commande_rien_et_aligne_la_consigne_sur_le_relais(hass, services_simules):
    entree, appels = await installer(hass, services_simules, etat="on")
    assert appels == []                                                       # rien n'est commandé au démarrage
    etat = hass.states.get(TETE_SEJOUR_1)
    assert etat.attributes["temperature"] == 30 and etat.attributes["hvac_action"] == "heating"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_aucune_reparation_de_chaudiere_a_tort(hass, services_simules):
    entree, _appels = await installer(hass, services_simules)
    await hass.async_block_till_done()
    ids = {i.issue_id for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN}
    interdits = [i for i in ids if i.startswith(("verrou_securite", "pause_securite", "minuterie", "chauffage_arrete", "detection_",
                                                  "entite_disparue_", "configuration_invalide", "commande_concurrente"))]
    assert interdits == [], ids
    await hass.config_entries.async_unload(entree.entry_id)


async def test_pas_de_resume_de_chaudiere_le_soir(hass, services_simules):
    """Le résumé du soir du moteur ne parle que de la chaudière : il n'est pas envoyé à une installation qui n'en a pas."""
    entree, _appels = await installer(hass, services_simules)
    recus = []

    async def noter(appel):
        recus.append(appel.data["title"])
    hass.services.async_register("notify", "telephone_test", noter)
    for titre in ("Chauffage - résumé du jour", "Chauffage - sonde"):
        await hass.async_add_executor_job(entree.runtime_data.appeler_service, "notify", "telephone_test", {"title": titre, "message": "essai"}, False)
    assert recus == ["Chauffage - sonde"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_desactivation_coupe_les_relais_allumes(hass, services_simules):
    entree, appels = await installer(hass, services_simules, mode="actif", etat="off")
    entree.runtime_data.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "on")
    hass.states.async_set(R_SEJOUR_2, "on")
    hass.states.async_set(R_BUREAU, "on")
    assert await moteur_ha.async_couper_relais(hass, entree) is True
    assert sorted(appels) == [("off", R_BUREAU), ("off", R_SEJOUR_2)]
    assert moteur_ha.relais_a_couper(entree) is None                          # aucun relais de chaudière
    await hass.config_entries.async_unload(entree.entry_id)
    # En observation, rien n'a jamais été commandé : rien à couper.
    entree2 = entree_electrique("observation")
    assert moteur_ha.relais_radiateurs_a_couper(entree2) == []


async def test_menu_des_options_sans_chaudiere_ni_tetes(hass, services_simules):
    entree, _appels = await installer(hass, services_simules)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    assert r["type"] is FlowResultType.MENU
    for absent in ("chaudiere", "tetes", "constat"):
        assert absent not in r["menu_options"]
    for present in ("meteo", "calendrier", "options", "essai_radiateurs", "mise_en_service"):
        assert present in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "options"})
    assert "gaz_section" not in [str(k) for k in r["data_schema"].schema]
    hass.config_entries.options.async_abort(r["flow_id"])
    await hass.config_entries.async_unload(entree.entry_id)


async def test_relais_deja_utilise_par_une_autre_piece(hass, services_simules):
    entree, _appels = await installer(hass, services_simules)
    manager = hass.config_entries.subentries
    chambre = [s for s in entree.subentries.values() if s.unique_id == "chambre"][0]
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": chambre.subentry_id})
    assert r["step_id"] == "piece_electrique"                                           # pas d'écran « constat » en électrique
    assert "relais" in [str(k) for k in r["data_schema"].schema]
    saisie = {"nom": "chambre", "zone": "Z1", "relais": [R_SEJOUR_1],
              "avance_piece": {"sonde": "sensor.test_chambre_temperature"},
              "options_piece": {"douche": False, "occupation_nuit": False, "ouverte_sur": "aucune", "tolerance_ouverte": 1.5},
              "fenetres_section": {"fenetres": [{"orientation": "E", "largeur": 100, "hauteur": 120}]}}
    r2 = await manager.async_configure(r["flow_id"], saisie)
    assert r2["type"] is FlowResultType.FORM and r2["errors"] == {"relais": "relais_deja_utilise"}
    r3 = await manager.async_configure(r["flow_id"], dict(saisie, relais=[R_CHAMBRE, "switch.test_rad_chambre_2"]))
    assert r3["type"] is FlowResultType.ABORT, r3                           # enregistrée, sans détail des têtes
    donnees = [s for s in entree.subentries.values() if s.unique_id == "chambre"][0].data
    assert donnees["relais_radiateurs"] == [R_CHAMBRE, "switch.test_rad_chambre_2"]
    assert [t["entite"] for t in donnees["tetes"]] == ["climate.chauffage_predictif_radiateur_chambre_1",
                                                         "climate.chauffage_predictif_radiateur_chambre_2"]
    assert donnees["tetes"][1]["nom"] == "Radiateur 2 de la chambre"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# Assistant complet en électrique
# ---------------------------------------------------------------------------------------------------------------

def preparer_maison_electrique(hass):
    preparer_maison(hass)
    hass.states.async_set("switch.test_rad_a", "off", {})
    hass.states.async_set("switch.test_rad_b", "off", {})
    hass.states.async_set("cover.test_volet", "open", {"current_position": 100})


async def parcours_electrique(hass, volets_pilotes=False):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    vus = [r["step_id"]]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r, "electrique", volets_pilotes)
    vus.append(r["step_id"])
    assert r["step_id"] == "meteo"                                            # ni chaudière ni têtes
    r = await etape(hass, fid, {"previsions": "weather.test_meteo", "avance": {}})
    r = await etape(hass, fid, {"confort": 21, "eco": 17, "absent": 14, "hors_gel": 10})
    assert r["step_id"] == "pieces_trouvees"
    pieces = [o["value"] for o in r["data_schema"].schema["pieces"].config["options"]]
    assert pieces == ["sejour"]                                               # le thermomètre suffit à proposer la pièce
    r = await etape(hass, fid, {"pieces": ["sejour"]})
    assert r["step_id"] == "piece_electrique" and "constat" not in vus                  # aucun écran « constat »
    return fid, r


def saisie_piece(zone_id, relais, volet=None):
    fenetre = {"orientation": "SO", "largeur": 150, "hauteur": 200}
    if volet:
        fenetre["volet"] = volet
    return {"nom": "séjour", "zone_ha": zone_id, "relais": relais,
            "options_piece": {"douche": False, "occupation_nuit": False}, "avance_piece": {},
            "fenetres_section": {"fenetres": [fenetre]}}


async def test_assistant_electrique_complet(hass, services_simules):
    preparer_maison_electrique(hass)
    fid, r = await parcours_electrique(hass)
    assert "relais" in [str(k) for k in r["data_schema"].schema] and "appareils_tetes" not in [str(k) for k in r["data_schema"].schema]
    assert "relais" in r["description_placeholders"]["trouve"]
    zone_id = ar.async_get(hass).async_get_area_by_name("Séjour").id
    r = await etape(hass, fid, saisie_piece(zone_id, []))
    assert r["step_id"] == "piece_electrique" and r["errors"] == {"relais": "relais_manquants"}
    r = await etape(hass, fid, saisie_piece(zone_id, ["switch.test_rad_a", "switch.test_rad_b"]))
    assert r["step_id"] == "zones_choix"
    r = await etape(hass, fid, {"mode": "toutes"})
    r = await etape(hass, fid, {"mode": "existant"})
    r = await etape(hass, fid, {"calendrier": "calendar.test_cal"})
    assert r["step_id"] == "options"
    assert "gaz_section" not in [str(k) for k in r["data_schema"].schema]       # pas de suivi du gaz
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False, "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["type_chauffage"] == "electrique" and entree.options["emetteur"] == "radiateurs"
    assert entree.options["chaudiere"] == {"commande": "aucune"} and "tetes" not in entree.options
    assert "gaz" not in entree.options["options"]
    piece = [s for s in entree.subentries.values() if s.subentry_type == "piece"][0]
    assert piece.data["relais_radiateurs"] == ["switch.test_rad_a", "switch.test_rad_b"]
    assert [t["entite"] for t in piece.data["tetes"]] == [TETE_SEJOUR_1, TETE_SEJOUR_2]
    assert [t["nom"] for t in piece.data["tetes"]] == ["Radiateur du séjour", "Radiateur 2 du séjour"]
    await hass.async_block_till_done()
    assert hass.states.get(TETE_SEJOUR_1) is not None and hass.states.get(TETE_SEJOUR_2) is not None
    assert entree.runtime_data.observation                                      # le pilotage reste éteint
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_assistant_electrique_avec_volets_propose_leur_reglage(hass, services_simules):
    preparer_maison_electrique(hass)
    fid, r = await parcours_electrique(hass, volets_pilotes=True)
    zone_id = ar.async_get(hass).async_get_area_by_name("Séjour").id
    r = await etape(hass, fid, saisie_piece(zone_id, ["switch.test_rad_a"], "cover.test_volet"))
    assert r["step_id"] == "zones_choix"
    r = await etape(hass, fid, {"mode": "toutes"})
    r = await etape(hass, fid, {"mode": "existant"})
    r = await etape(hass, fid, {"calendrier": "calendar.test_cal"})
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False, "notifications": []})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "volets"       # l'écran de réglage des volets
    assert "revenir" in [str(k) for k in r["data_schema"].schema]
    r = await etape(hass, fid, {"actif": True, "volets": [], "heure_vie": "07:30", "heure_chambres": "09:00",
                                "soir_avant_min": 30, "plafond_chaud": 24.0, "periode": "auto"})
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"volets": "volets_aucun_choisi"}
    r = await etape(hass, fid, {"actif": True, "volets": ["cover.test_volet"], "heure_vie": "07:30", "heure_chambres": "09:00",
                                "soir_avant_min": 30, "plafond_chaud": 24.0, "periode": "auto"})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["options"]["volets"] is True                           # la lecture est activée
    assert entree.options["volets_pilotage"]["actif"] is True and entree.options["volets_pilotage"]["volets"] == ["cover.test_volet"]
    await hass.async_block_till_done()
    assert hass.states.get("switch.chauffage_predictif_pilotage_reel_volets").state == "off"     # pilotage réel éteint
    assert await hass.config_entries.async_unload(entree.entry_id)


# ---------------------------------------------------------------------------------------------------------------
# Essai des têtes sur les têtes virtuelles
# ---------------------------------------------------------------------------------------------------------------

async def test_essai_des_tetes_sur_les_tetes_virtuelles(hass, services_simules, monkeypatch):
    import asyncio
    from custom_components.chauffage_predictif import flux_essai_tetes
    from .test_essai_tetes import lancer, terminer

    class AccesInstantane(flux_essai_tetes.AccesHA):
        temps = 0.0

        async def dormir(self, secondes):
            await asyncio.sleep(0)
            AccesInstantane.temps += secondes

        def maintenant(self):
            return AccesInstantane.temps

    monkeypatch.setattr(flux_essai_tetes, "AccesHA", AccesInstantane)
    monkeypatch.setattr(flux_essai_tetes, "TIC_S", 0.01)
    entree, appels = await installer(hass, services_simules, mode="actif")
    tetes = [TETE_SEJOUR_1, TETE_SEJOUR_2, TETE_CHAMBRE, "climate.chauffage_predictif_radiateur_bureau_1"]
    r = await lancer(hass, entree)
    assert r["type"] == "form" and r["step_id"] == "essai_radiateurs"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"tetes": tetes, "proche": True})
    r = await terminer(hass, r)
    if r["type"] is FlowResultType.FORM:
        assert r["step_id"] == "essai_radiateurs_rapport"
        texte = r["description_placeholders"]["texte"]
        assert texte.count("Réussi") == 4 and "climate." not in texte and "switch." not in texte
        r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    resultats = entree.options["essai_tetes"]["resultats"]
    assert sorted(resultats) == sorted(tetes) and all(x["etat"] == "reussi" for x in resultats.values()), resultats
    assert ("on", R_SEJOUR_1) in appels and ("off", R_SEJOUR_1) in appels                 # chaque relais a été fermé puis rouvert
    for relais in (R_SEJOUR_1, R_SEJOUR_2, R_CHAMBRE, R_BUREAU):
        assert hass.states.get(relais).state == "off"                                     # état d'avant rétabli
    assert all(a[1] in sum(RELAIS.values(), []) for a in appels)                           # aucun autre appareil commandé
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_consigne_intermediaire_thermostat_simple_sur_le_thermometre(hass, services_simules):
    """En pilotage réel, la personne règle 18 °C sur la tête : le relais ne reste pas fermé sans fin, il suit le thermomètre de
    la pièce, avec hystérésis."""
    entree, appels = await installer(hass, services_simules)
    piloter(entree)
    sonde = "sensor.test_sejour_temperature"
    hass.states.async_set(sonde, "17.2", {"device_class": "temperature"})
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 18}, blocking=True)
    await hass.async_block_till_done()
    assert appels[-1] == ("on", R_SEJOUR_1)                                    # pièce froide : il chauffe
    hass.states.async_set(sonde, "18.4", {"device_class": "temperature"})
    await hass.async_block_till_done()
    assert appels[-1] == ("off", R_SEJOUR_1)                                   # consigne + 0,2 dépassée : il s'arrête
    n = len(appels)
    hass.states.async_set(sonde, "18.0", {"device_class": "temperature"})      # dans l'hystérésis : rien ne bouge
    await hass.async_block_till_done()
    assert len(appels) == n
    await hass.config_entries.async_unload(entree.entry_id)


async def test_simulation_la_tete_refuse_les_ordres_et_recopie_le_relais(hass, services_simules):
    entree, appels = await installer(hass, services_simules)
    for service, donnees in (("set_temperature", {"temperature": 30}), ("set_temperature", {"temperature": 18}), ("set_hvac_mode", {"hvac_mode": "off"})):
        with pytest.raises(ServiceValidationError) as refus:
            await hass.services.async_call("climate", service, dict(donnees, entity_id=TETE_SEJOUR_1), blocking=True)
        assert refus.value.translation_key == "radiateur_simulation"
    for etat, consigne in (("on", 30), ("off", 5)):                           # un autre chauffage commande le relais
        hass.states.async_set(R_SEJOUR_1, etat)
        await hass.async_block_till_done()
        assert hass.states.get(TETE_SEJOUR_1).attributes["temperature"] == consigne
    assert appels == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_consigne_eco_en_observation_aucun_ordre(hass, services_simules):
    entree, appels = await installer(hass, services_simules, mode="observation")
    hass.states.async_set("sensor.test_sejour_temperature", "15.0", {"device_class": "temperature"})
    await hass.async_block_till_done()
    assert appels == []
    await hass.config_entries.async_unload(entree.entry_id)
