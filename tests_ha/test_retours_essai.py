"""Retours du premier essai  : retour en arrière, météo préremplie, zones (repère calendrier, déplacement de pièces),
modification après la configuration. Le pré-remplissage du calendrier a ses propres tests."""
import copy

import pytest
from homeassistant import config_entries
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry
from homeassistant.data_entry_flow import FlowResultType

from custom_components.chauffage_predictif import config_flow, flux_pur
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, DOMAIN

from .conftest import champ_plat, creer_entree, passer_infos
from .test_cycle_vie import stocker_memoire
from .test_detection import charger, monter_monde, valeurs_proposees
from .test_flux import etape, preparer_maison
from .test_integration import installer


def champs_de(r):
    return [str(k) for k in r["data_schema"].schema]


# ---------------------------------------------------------------------------------------------------------------
# A2 : retour en arrière
# ---------------------------------------------------------------------------------------------------------------

async def test_retour_assistant_valeurs_gardees(hass, services_simules):
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    assert "revenir" not in champs_de(r)                            # le premier écran n'a rien avant lui
    r = await etape(hass, fid, {"observation": True})
    assert r["step_id"] == "presentation" and champs_de(r)[0] == "revenir"      # case en tête dès le 2e écran
    r = await etape(hass, fid, {})
    assert r["step_id"] == "besoins" and champs_de(r)[0] == "revenir"
    r = await etape(hass, fid, {"revenir": True})
    r = await etape(hass, fid, {})
    r = await etape(hass, fid, {"type_chauffage": "plancher", "volets_pilotes": False})
    assert r["step_id"] == "prerequis"
    r = await etape(hass, fid, {})
    r = await etape(hass, fid, {"securite_lue": True})
    r = await etape(hass, fid, {})                                                  # page des données demandées
    assert r["step_id"] == "chaudiere"
    # « Revenir » : l'écran courant n'est pas validé (aucun champ obligatoire fourni), l'écran d'avant revient rempli.
    for precedent in ("donnees", "securite", "prerequis", "besoins"):
        r = await etape(hass, fid, {"revenir": True})
        assert r["step_id"] == precedent
    suggere = {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}
    assert suggere["type_chauffage"] == "plancher"
    for precedent in ("presentation", "user"):
        r = await etape(hass, fid, {"revenir": True})
        assert r["step_id"] == precedent
    assert "revenir" not in champs_de(r)
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "chaudiere"
    # Le retour refait le chemin : on change d'avis sur le type de chauffage, case « revenir » décochée = écran validé.
    for precedent in ("donnees", "securite", "prerequis", "besoins"):
        r = await etape(hass, fid, {"revenir": True})
        assert r["step_id"] == precedent
    r = await etape(hass, fid, {"revenir": False, "type_chauffage": "electrique", "volets_pilotes": False})
    assert r["step_id"] == "prerequis"
    assert "Radiateurs électriques" in r["description_placeholders"]["prerequis"]


async def test_retour_entre_pieces_et_zones(hass, services_simules):
    monter_monde(hass, charger("registres_zha.json"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    surcharge = {"securite": {"securite_lue": True}, "besoins": {"type_chauffage": "radiateurs"}, "calendrier_choix": {"mode": "existant"}}
    # Jusqu'à la 2e pièce.
    for _ in range(40):
        if r["step_id"] == "piece" and r["description_placeholders"]["numero"] == "2":
            break
        saisie = valeurs_proposees(r["data_schema"])
        saisie.update(surcharge.get(r["step_id"], {}))
        r = await etape(hass, fid, saisie)
    assert r["step_id"] == "piece" and r["description_placeholders"]["numero"] == "2"
    r = await etape(hass, fid, {"revenir": True})
    assert r["step_id"] == "piece" and r["description_placeholders"]["numero"] == "1"       # pièce précédente, valeurs gardées
    assert {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}["nom"]
    # On repart : pièces, zones personnalisées (écran du nom puis écran du repère calendrier), retour entre les deux.
    for _ in range(40):
        if r["step_id"] == "zones_choix":
            break
        saisie = valeurs_proposees(r["data_schema"])
        saisie.update(surcharge.get(r["step_id"], {}))
        r = await etape(hass, fid, saisie)
    r = await etape(hass, fid, {"mode": "personnalise"})
    assert r["step_id"] == "zone"
    r = await etape(hass, fid, {"nom": "Zone jour", "pieces": ["sejour"]})
    assert r["step_id"] == "zone_code"
    assert {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}["code"] == "ZJ"     # initiales
    r = await etape(hass, fid, {"revenir": True})
    assert r["step_id"] == "zone"                                      # rien n'a été enregistré : le nom est reproposé
    r = await etape(hass, fid, {"nom": "Zone jour", "pieces": ["sejour"]})
    r = await etape(hass, fid, {"code": "ZJ"})
    assert r["step_id"] == "zone"                                      # il reste des pièces sans zone
    r = await etape(hass, fid, {"nom": "Zone jour", "pieces": ["chambre", "bureau"]})
    r = await etape(hass, fid, {"code": "ZJ"})
    assert r["errors"] == {"code": "code_en_double"}                   # un repère calendrier ne peut servir deux fois
    r = await etape(hass, fid, {"code": "ZN"})
    assert r["step_id"] == "calendrier_choix"
    assert "ZJ" in r["description_placeholders"]["regle"]
    # Retour jusqu'à la dernière zone : elle n'est plus dans le brouillon, on peut la refaire.
    r = await etape(hass, fid, {"revenir": True})
    assert r["step_id"] == "zone_code"
    r = await etape(hass, fid, {"code": "NU"})
    assert r["step_id"] == "calendrier_choix"
    r = await etape(hass, fid, {"mode": "existant"})
    assert r["step_id"] == "calendrier_existant"
    r = await etape(hass, fid, {"calendrier": "calendar.cal_test"})
    assert r["step_id"] == "options"
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False, "gaz_section": {},
                                "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    zones = {s.unique_id: sorted(s.data["pieces"]) for s in entree.subentries.values() if s.subentry_type == "zone"}
    assert zones == {"ZJ": ["sejour"], "NU": ["bureau", "chambre"]}
    assert entree.options["calendrier"]["entite"] == "calendar.cal_test"


async def _jusqu_a(hass, r, arret, surcharge, numero=None):
    for _ in range(40):
        if r["step_id"] == arret and numero in (None, r["description_placeholders"].get("numero")):
            return r
        saisie = {k: v for k, v in valeurs_proposees(r["data_schema"]).items() if k != "revenir"}
        saisie.update(surcharge.get(r["step_id"], {}))
        r = await etape(hass, r["flow_id"], saisie)
    raise AssertionError("écran jamais atteint : " + arret)


def _affiche(r):
    """Valeurs affichées à l'écran, sections dépliées."""
    return flux_pur.aplatir(valeurs_proposees(r["data_schema"]))


SURCHARGE = {"securite": {"securite_lue": True}, "besoins": {"type_chauffage": "radiateurs", "volets_pilotes": True},
             "calendrier_choix": {"mode": "existant"}, "calendrier_existant": {"calendrier": "calendar.cal_test"}}


@pytest.mark.parametrize("langue", ("fr", "de"))
async def test_rien_n_est_perdu_en_arriere_puis_en_avant(hass, services_simules, langue):
    """Thermomètre changé, tête vidée, fenêtre avec son volet : tout revient, que l'écran soit validé ou quitté par le retour."""
    hass.config.language = langue
    monter_monde(hass, charger("registres_zha.json"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await _jusqu_a(hass, r, "piece", SURCHARGE, "2")
    fid, depart = r["flow_id"], _affiche(r)
    assert depart["appareil_sonde"] and depart["appareils_tetes"]
    autre = next(d.id for d in dr.async_get(hass).devices if d.id != depart["appareil_sonde"])
    fenetre = {"orientation": "S", "largeur": 120, "hauteur": 100, "volet": "cover.essai"}
    saisie = {"revenir": True, "nom": "Mon bureau", "appareil_sonde": autre, flux_pur.SECTION_FENETRES: {"fenetres": [fenetre]},
              "options_piece": {"douche": True}, "avance_piece": {}}
    r = await etape(hass, fid, saisie)                                  # écran quitté sans être validé, têtes vidées
    assert r["step_id"] == "piece" and r["description_placeholders"]["numero"] == "1"
    r = await etape(hass, fid, {"revenir": True})                       # encore un écran en arrière
    assert r["step_id"] != "piece"
    r = await _jusqu_a(hass, r, "piece", SURCHARGE, "2")
    vu = _affiche(r)
    assert vu["nom"] == "Mon bureau" and vu["appareil_sonde"] == autre and vu["fenetres"] == [fenetre] and vu["douche"] is True
    assert not vu.get("appareils_tetes")                                # un champ vidé ne se remplit pas tout seul


async def test_la_saisie_suit_sa_piece_et_les_volets_reviennent(hass, services_simules):
    monter_monde(hass, charger("registres_zha.json"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await _jusqu_a(hass, r, "pieces_trouvees", SURCHARGE)
    toutes = _affiche(r)["pieces"]
    r = await _jusqu_a(hass, r, "piece", SURCHARGE, "2")
    volet = {"orientation": "S", "largeur": 120, "hauteur": 100, "volet": "cover.essai"}
    nom = _affiche(r)["nom"]
    r = await etape(hass, fid, dict(valeurs_proposees(r["data_schema"]), nom=nom + " bis", **{flux_pur.SECTION_FENETRES: {"fenetres": [volet]}}))
    while r["step_id"] != "pieces_trouvees":
        r = await etape(hass, fid, {"revenir": True})
    r = await etape(hass, fid, {"pieces": toutes[1:]})                  # la 1re pièce est retirée : la 2e devient la 1re
    r = await _jusqu_a(hass, r, "piece", SURCHARGE, "1")
    assert _affiche(r)["nom"] == nom + " bis" and _affiche(r)["fenetres"] == [volet]
    r = await _jusqu_a(hass, r, "volets", SURCHARGE)
    reglages = {k: v for k, v in valeurs_proposees(r["data_schema"]).items() if k != "revenir"}
    assert reglages["volets"] == ["cover.essai"]
    r = await etape(hass, fid, dict(reglages, heure_vie="08:45:00", ouverts_absence=["cover.essai"], revenir=True))
    assert r["step_id"] == "options"
    r = await _jusqu_a(hass, r, "volets", SURCHARGE)
    vu = _affiche(r)
    assert vu["heure_vie"] == "08:45:00" and vu["ouverts_absence"] == ["cover.essai"] and vu["volets"] == ["cover.essai"]


async def test_retour_sur_le_repere_de_la_premiere_zone(hass, services_simules):
    """Revenir de la 2e zone au repère de la 1re : c'est bien la 1re qui est affichée et enregistrée."""
    monter_monde(hass, charger("registres_zha.json"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await _jusqu_a(hass, r, "zones_choix", SURCHARGE)
    for saisie in ({"mode": "personnalise"}, {"nom": "Zone jour", "pieces": ["sejour"]}, {"code": "ZJ"},
                   {"nom": "Zone nuit", "pieces": ["chambre", "bureau"]}):
        r = await etape(hass, fid, saisie)
    assert r["step_id"] == "zone_code"
    for attendu in ("zone", "zone_code"):
        r = await etape(hass, fid, {"revenir": True})
        assert r["step_id"] == attendu
    assert r["description_placeholders"]["zone"] == "Zone jour" and _affiche(r)["code"] == "ZJ"
    r = await etape(hass, fid, {"code": "ZJ"})
    assert r["step_id"] == "zone" and _affiche(r)["nom"] == "Zone nuit"


def test_reprise_d_une_saisie():
    champs = [flux_pur.champ("a", "texte", valeur="neuf"), flux_pur.champ("b", "texte", valeur="proposé"),
              flux_pur.champ("c", "choix", valeur="x", options=[("x", "X")]), flux_pur.champ("d", "fichier"),
              flux_pur.champ("e", "texte", valeur="jamais vu")]
    avant = {"a": "ancien", "b": "proposé", "c": "x", "d": None}
    vu = flux_pur.valeurs_proposees(flux_pur.reprendre_saisie(champs, {"a": "ancien", "c": "disparu", "d": "lu"}, avant))
    # pas touché : nouvelle proposition ; vidé : vide ; choix disparu : proposition ; fichier : jamais repris
    assert vu == {"a": "neuf", "b": None, "c": "x", "d": None, "e": "jamais vu"}


def test_retour_ne_rejoue_jamais_une_creation():
    flux = config_flow.ChauffagePredictifFlux()
    flux._pile.extend([("calendrier_choix", None), ("calendrier_creation", None), ("options", None)])
    flux._cal_etat = {"cree": True}
    assert flux._cible_retour("calendrier_creation", None) == ("calendrier_choix", None)
    assert flux._pile == []                                             # le calendrier créé n'est pas recréé
    flux._pile.extend([("calendrier_choix", None)])
    assert flux._cible_retour("besoins", None) == ("besoins", None)   # autres écrans : inchangé


async def test_retour_options_menu(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    assert r["type"] is FlowResultType.MENU and "retour" not in r["menu_options"]            # le menu est le premier écran
    assert "meteo" in r["menu_options"] and "calendrier" in r["menu_options"] and "calendrier_meteo" not in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "chaudiere"})
    assert r["step_id"] == "chaudiere" and champs_de(r)[0] == "revenir"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"revenir": True})
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "init"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "meteo"})
    assert r["step_id"] == "meteo" and champs_de(r)[0] == "revenir"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"revenir": True})
    assert r["type"] is FlowResultType.MENU


# ---------------------------------------------------------------------------------------------------------------
# A4 : météo préremplie sans jugement sur le nom
# ---------------------------------------------------------------------------------------------------------------

async def test_meteo_nebulosite_preremplie_si_couverture_nuageuse(hass, services_simules):
    preparer_maison(hass)
    hass.states.async_set("weather.test_meteo", "sunny", {"cloud_coverage": 20})
    hass.states.async_set("weather.autre", "sunny", {})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "chaudiere"
    for etape_id, saisie in (("tetes", {"commande": "relais", "relais": "switch.test_relais"}),
                             ("meteo", {"consigne_ouverture": 30, "consigne_fermeture": 5,
                                        "avance": {"role": "vanne", "confirmation": "hvac_action"}})):
        r = await etape(hass, fid, saisie)
        assert r["step_id"] == etape_id
    suggere = {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}
    assert suggere["previsions"] == "weather.autre"             # la 1re trouvée (ordre alphabétique), jamais d'après le nom
    assert suggere["nebulosite"] is None                        # elle ne fournit pas de couverture nuageuse
    # Si la 1re entité fournit la couverture nuageuse, elle sert aussi de source de nébulosité.
    hass.states.async_set("weather.autre", "sunny", {"cloud_coverage": 40})
    prop = config_flow.proposer(config_flow.collecter_registres(hass))
    assert flux_pur.valeurs_initiales(prop)["previsions"] == "weather.autre"
    assert flux_pur.valeurs_initiales(prop)["nebulosite"] == "weather.autre"


# ---------------------------------------------------------------------------------------------------------------
# A6 : fenêtres dans l'écran de la pièce
# ---------------------------------------------------------------------------------------------------------------

async def test_ecran_piece_liste_de_fenetres_avec_volet(hass, services_simules):
    modele = creer_entree()
    options = dict(modele.options)
    options["options"] = dict(options.get("options") or {}, volets=True)
    entree = MockConfigEntry(domain=DOMAIN, title=modele.title, data=dict(modele.data), options=options,
                             subentries_data=[{"data": dict(s.data), "subentry_type": s.subentry_type, "title": s.title,
                                               "unique_id": s.unique_id} for s in modele.subentries.values()], unique_id=DOMAIN)
    entree.add_to_hass(hass)
    manager = hass.config_entries.subentries
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "user"})
    assert r["step_id"] == "piece"
    objet = champ_plat(r["data_schema"], "fenetres")[1]
    champs = objet.config["fields"]
    assert objet.config["multiple"] is True and set(champs) == {"orientation", "largeur", "hauteur", "volet"}
    r = await manager.async_configure(r["flow_id"], {
        "nom": "Cuisine", "zone": "Z1",
        "avance_piece": {"sonde": "sensor.test_cuisine_t", "tetes": ["climate.test_tete_cuisine"]},
        "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False},
        "fenetres_section": {"fenetres": [{"orientation": "S", "largeur": 120, "hauteur": 140, "volet": "cover.test_volet"},
                                           {"orientation": "N", "largeur": 60, "hauteur": 100}]}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    cuisine = [s for s in entree.subentries.values() if s.unique_id == "cuisine"][0]
    assert [dict(w) for w in cuisine.data["fenetres"]] == [
        {"surface": 1.68, "orientation": 180, "volet": "cover.test_volet"}, {"surface": 0.6, "orientation": 0}]


# ---------------------------------------------------------------------------------------------------------------
# A7 + A8 + A9 : zones
# ---------------------------------------------------------------------------------------------------------------

async def test_zone_nouvelle_initiales_et_deplacement_de_piece(hass, hass_storage, services_simules):
    stocker_memoire(hass_storage, "0.4.1")["cles"]["pyscript.chauffage_appris_test"] = {"v": {"bureau": 7.5}, "a": {}, "maj": "x"}
    entree, moteur = await installer(hass)
    manager = hass.config_entries.subentries
    avant = {s.unique_id: copy.deepcopy(dict(s.data)) for s in entree.subentries.values()}
    z1 = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "user"})
    pieces = [(o["value"], o["label"]) for k, v in r["data_schema"].schema.items() if str(k) == "pieces" for o in v.config["options"]]
    assert any("actuellement dans" in lib for _c, lib in pieces)          # une pièce d'une autre zone le dit
    r = await manager.async_configure(r["flow_id"], {"nom": "Étage nord", "pieces": ["bureau"]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    zones = {s.unique_id: list(s.data["pieces"]) for s in entree.subentries.values() if s.subentry_type == "zone"}
    assert zones["EN"] == ["bureau"] and "bureau" not in zones[z1.unique_id]            # repère calendrier = initiales, pièce déplacée
    # La pièce déplacée garde tout ce qu'elle a : réglages et mémoire apprise.
    bureau = [s for s in entree.subentries.values() if s.unique_id == "bureau"][0]
    assert dict(bureau.data) == avant["bureau"]
    await entree.runtime_data.memoire.async_sauver()
    assert hass_storage[CLE_MEMOIRE]["data"]["cles"]["pyscript.chauffage_appris_test"]["v"] == {"bureau": 7.5}
    # Reconfigurer la zone « EN » : ajouter « chambre » (prise à l'autre zone, le message le dit), renommer le repère calendrier.
    en = [s for s in entree.subentries.values() if s.unique_id == "EN"][0]
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "reconfigure", "subentry_id": en.subentry_id})
    assert "avertissement" in r["description_placeholders"] and "EN - " in r["description_placeholders"]["avertissement"]
    r = await manager.async_configure(r["flow_id"], {"nom": "Étage nord", "code": "NORD", "pieces": ["bureau", "chambre"]})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "zone_modifiee"
    message = r["description_placeholders"]["message"]
    assert "« EN » à « NORD »" in message and "Renommer les événements" in message
    assert "Chambre a quitté la zone" in message or "chambre a quitté la zone" in message
    await hass.async_block_till_done()
    zones = {s.unique_id: list(s.data["pieces"]) for s in entree.subentries.values() if s.subentry_type == "zone"}
    assert zones["NORD"] == ["bureau", "chambre"] and "chambre" not in zones[z1.unique_id] and "EN" not in zones
    assert dict([s for s in entree.subentries.values() if s.unique_id == "chambre"][0].data) == avant["chambre"]
    await entree.runtime_data.memoire.async_sauver()
    assert hass_storage[CLE_MEMOIRE]["data"]["cles"]["pyscript.chauffage_appris_test"]["v"] == {"bureau": 7.5}


# ---------------------------------------------------------------------------------------------------------------
# A9 : réglages modifiables après la configuration
# ---------------------------------------------------------------------------------------------------------------

async def test_options_prix_kwh_et_calendrier_modifiables(hass, services_simules):
    entree = creer_entree("radiateurs_3_pieces")
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "options"})
    section_gaz = [v for k, v in r["data_schema"].schema.items() if str(k) == "gaz_section"][0]
    assert "prix_kwh" in [str(k) for k in section_gaz.schema.schema]
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"humidite": False, "volets": False, "essais": True, "piles": False,
                       "gaz_section": {"gazpar": "sensor.test_gaz", "prix_kwh": 0.11}, "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert entree.options["options"]["gaz"]["prix_kwh"] == 0.11
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "calendrier"})
    assert r["step_id"] == "calendrier_choix"                                  # les deux mêmes choix que l'assistant
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"mode": "existant"})
    assert r["step_id"] == "calendrier_existant"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"calendrier": "calendar.introuvable"})
    assert r["errors"] == {"base": "calendrier_introuvable"}
    hass.states.async_set("calendar.autre", "off")
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"calendrier": "calendar.autre"})
    assert r["type"] is FlowResultType.CREATE_ENTRY and entree.options["calendrier"]["entite"] == "calendar.autre"
