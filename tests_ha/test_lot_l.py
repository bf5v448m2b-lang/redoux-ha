"""Suites de l'audit dans HA : valeurs de départ des réglages, réparation « plus bas que conseillé », carte du panneau, décalage des têtes
appris (mesure, observation, pilotage réel, affichage, case de Configurer), reprise des appareils des piles, calendriers muets.
Dates d'exemple en 2043."""
import contextlib
import copy
import datetime as dt
import json
from unittest.mock import patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.core import ServiceRegistry
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.chauffage_predictif import config_modele, controles, programme, reparations, tableau
from custom_components.chauffage_predictif import transfert_memoire as tm
from custom_components.chauffage_predictif.const import CLE_MEMOIRE, DOMAIN

from .conftest import creer_entree, fiche
from .test_integration import installer

NOM_REGULATEUR = "pyscript.chauffage_regulateur"
CLE_DECALAGES = DOMAIN + ".decalages_tetes"
DEC1 = "number.test_tete_sejour_1_decalage"
DEC2 = "number.test_tete_sejour_2_decalage"
TETE1 = "climate.test_tete_sejour_1"
TETE2 = "climate.test_tete_sejour_2"
SONDE = "sensor.test_sejour_temperature"


def ids(hass):
    return sorted(i for (d, i) in ir.async_get(hass).issues if d == DOMAIN)


def memoire_avec(reglages):
    return {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {
        "version_moteur": 1, "cles": {}, "enregistre_le": "2043-02-01T10:00:00+00:00",
        "reglages": {nom: {"v": v, "a": {}, "maj": "2043-02-01T10:00:00+00:00"} for nom, v in reglages.items()}}}


# ----------------------------------------------------------------------------------------------------- réglages chiffrés
async def test_creation_neuve_valeurs_conseillees(hass, services_simules):
    entree, moteur = await installer(hass)
    attendu = {"cycle_min": 15, "fenetre_delta": 0.8, "fenetre_duree": 10, "attente_solaire": 45, "essais_budget_h": 6,
               "confort": 20.5, "eco": 17, "absent": 10.5, "hors_gel": 10}
    for suffixe, valeur in attendu.items():
        etat = hass.states.get("number.chauffage_predictif_" + suffixe)
        assert float(etat.state) == valeur, suffixe
    reparations.async_controler(hass, entree, avec_entites=False)
    assert controles.ID_REGLAGE_BAS not in ids(hass)            # valeurs conseillées : aucun avertissement
    await hass.config_entries.async_unload(entree.entry_id)


async def test_consignes_de_l_assistant_gardees(hass, services_simules):
    data, options, sous = config_modele.fiche_vers_entree(fiche())
    options = dict(options, mode="observation", consignes={"confort": 21.0, "eco": 18.0, "absent": 12.0, "hors_gel": 11.0})
    entree = MockConfigEntry(domain=DOMAIN, title="Chauffage prédictif", data=data, options=options, subentries_data=sous,
                             unique_id=DOMAIN)
    entree.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get("number.chauffage_predictif_confort").state) == 21.0
    assert float(hass.states.get("number.chauffage_predictif_hors_gel").state) == 11.0
    assert float(hass.states.get("number.chauffage_predictif_cycle_min").state) == 15.0
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reglage_existant_jamais_modifie_reparation_puis_effacee(hass, hass_storage, services_simules):
    hass_storage[CLE_MEMOIRE] = memoire_avec({"input_number.chauffage_cycle_min": "5.0",
                                              "input_number.chauffage_fenetre_delta": "0.3"})
    entree, moteur = await installer(hass)
    assert float(hass.states.get("number.chauffage_predictif_cycle_min").state) == 5.0       # valeur existante conservée
    assert float(hass.states.get("number.chauffage_predictif_fenetre_delta").state) == 0.3
    assert float(hass.states.get("number.chauffage_predictif_fenetre_duree").state) == 10.0  # sans valeur : la valeur conseillée
    reparations.async_controler(hass, entree, avec_entites=False)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, controles.ID_REGLAGE_BAS)
    assert issue is not None and issue.severity == ir.IssueSeverity.WARNING and not issue.is_fixable
    assert "Un cycle court fait démarrer la chaudière plus souvent." in issue.translation_placeholders["liste"]
    assert "prise pour une fenêtre ouverte" in issue.translation_placeholders["liste"]
    assert "number." not in issue.translation_placeholders["liste"]
    # La valeur remonte : la réparation disparaît dès l'écriture, sans attendre le contrôle périodique.
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_cycle_min", "value": 15},
                                   blocking=True)
    assert controles.ID_REGLAGE_BAS in ids(hass)              # la fenêtre ouverte reste sous le conseil
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_fenetre_delta", "value": 0.8},
                                   blocking=True)
    assert controles.ID_REGLAGE_BAS not in ids(hass)
    # Plus bas à nouveau : la réparation revient aussitôt.
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_attente_solaire", "value": 30},
                                   blocking=True)
    assert controles.ID_REGLAGE_BAS in ids(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_carte_du_panneau_reglages_bas(hass, hass_storage, services_simules):
    hass_storage[CLE_MEMOIRE] = memoire_avec({"input_number.chauffage_cycle_min": "5.0"})
    entree, moteur = await installer(hass)
    carte = tableau.carte_reglages_bas()
    contenu = Template(carte["card"]["content"], hass).async_render()
    assert "Durée minimale d'un cycle" in contenu and "5 min (valeur conseillée : 15 min)" in contenu
    assert "Un cycle court fait démarrer la chaudière plus souvent." in contenu
    assert "Attente du soleil" not in contenu and "fenêtre" not in contenu.lower().replace("fenêtre ouverte", "")
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_cycle_min", "value": 15},
                                   blocking=True)
    contenu = Template(carte["card"]["content"], hass).async_render()
    assert "Durée minimale d'un cycle" not in contenu
    # La carte est dans la vue Maison, avant « En ce moment ».
    config = tableau.configuration_depuis_entree(entree, moteur)
    maison = [v for v in config["views"] if v["path"] == "maison"][0]
    assert any(c.get("type") == "conditional" and c["card"].get("title") == "Réglages plus bas que conseillé" for c in maison["cards"])
    await hass.config_entries.async_unload(entree.entry_id)


# ----------------------------------------------------------------------------------------------------- décalage des têtes
def entree_avec_decalages(mode="observation", decalage_fixe=None, appris=None):
    brut = fiche()
    for numero, entite in ((1, DEC1), (2, DEC2)):
        brut["pieces"]["sejour"]["tetes"][numero - 1]["decalage_entite"] = entite
    if decalage_fixe is not None:
        brut["tetes"]["decalage"] = decalage_fixe
    data, options, sous = config_modele.fiche_vers_entree(brut)
    options = dict(options, mode=mode)
    if appris is not None:
        options["decalage_appris"] = {"actif": appris}
    return MockConfigEntry(domain=DOMAIN, title="Chauffage prédictif", data=data, options=options, subentries_data=sous,
                           unique_id=DOMAIN)


async def installer_decalages(hass, **ch):
    entree = entree_avec_decalages(**ch)
    entree.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    assert await moteur.async_attendre_repos()
    return entree, moteur


def poser_etats(hass, temp_tete=26.0, temp_piece=20.3, decalage=-3.0):
    hass.states.async_set(SONDE, str(temp_piece), {"unit_of_measurement": "°C"})
    hass.states.async_set(TETE1, "heat", {"current_temperature": temp_tete, "temperature": 5})
    hass.states.async_set(DEC1, str(decalage), {"min": -10, "max": 10, "step": 0.5})


def publier(moteur, mode, chauffe=True, temperature=20.4, fenetre="non"):
    """Publie l'état du régulateur d'une pièce, comme après un cycle ; le gestionnaire des décalages le lit tel quel."""
    zones = {"sejour": {"mode_demande": mode, "chauffe": chauffe, "temperature": temperature, "cible_demandee": 20.5,
                        "fenetre": fenetre}}
    original = moteur.attributs
    moteur.attributs = lambda nom: {"zones": zones} if nom == NOM_REGULATEUR else original(nom)
    try:
        moteur.decalages._sur_moteur(NOM_REGULATEUR, None, None)
    finally:
        moteur.attributs = original


async def journee(hass, freezer, moteur, jour, **etats):
    """Un jour : le séjour chauffe en Confort, puis la période Confort se termine (mesure)."""
    freezer.move_to("2043-02-%02d 18:00:00+00:00" % jour)
    poser_etats(hass, **etats)
    publier(moteur, "CONFORT")
    freezer.tick(dt.timedelta(minutes=2))
    poser_etats(hass, **etats)
    publier(moteur, "ECO")


async def test_decalage_appris_en_fin_de_confort(hass, freezer, hass_storage, services_simules):
    freezer.move_to("2043-02-01 10:00:00+00:00")
    entree, moteur = await installer_decalages(hass)
    d = moteur.decalages
    assert d.actif and [t["tete"] for t in d.tetes] == [TETE1, TETE2]
    for jour in (1, 2):
        await journee(hass, freezer, moteur, jour)
    # Jour 1 : la pièce n'a chauffé qu'un jour, mesure refusée ; jour 2 : première mesure (écart brut 8,7).
    assert [m["valeur"] for m in d._mesures(TETE1)] == [8.7]
    assert d.appris() == {}
    assert d.textes_par_piece()["sejour"][0].endswith("Décalage en cours d'apprentissage (1 mesure sur 3)")
    await journee(hass, freezer, moteur, 3)
    await journee(hass, freezer, moteur, 4)
    assert len(d._mesures(TETE1)) == 3
    assert d.appris() == {DEC1: -8.5}                                      # opposé de 8,7 arrondi au pas de 0,5
    assert d.textes_par_piece()["sejour"][0].endswith("Décalage appris : −8,5 °C (3 mesures)")
    assert "(0 mesure sur 3)" in d.textes_par_piece()["sejour"][1]       # la seconde tête n'a aucune mesure : rien d'inventé
    # Affichage : capteur et carte de l'onglet Pièces.
    etat = hass.states.get("sensor.chauffage_predictif_decalages_tetes")
    await hass.async_block_till_done()
    etat = hass.states.get("sensor.chauffage_predictif_decalages_tetes")
    assert etat.state == "1" and "Décalage appris : −8,5 °C (3 mesures)" in etat.attributes["pieces"]["sejour"][0]
    config = tableau.configuration_depuis_entree(entree, moteur)
    pieces = [v for v in config["views"] if v["path"] == "pieces"][0]
    markdowns = [c["content"] for pile in pieces["cards"] for c in pile.get("cards", []) if c.get("type") == "markdown"]
    rendu = [Template(c, hass).async_render() for c in markdowns if "decalages_tetes" in c]
    assert len(rendu) == 1 and "Décalage appris : −8,5 °C (3 mesures)" in rendu[0] and "**Têtes**" in rendu[0]
    # Le Store dédié reçoit les mesures.
    await hass.config_entries.async_unload(entree.entry_id)
    assert hass_storage[CLE_DECALAGES]["data"]["tetes"][TETE1]["appliquee"] == -8.5
    assert len(hass_storage[CLE_DECALAGES]["data"]["tetes"][TETE1]["mesures"]) == 3


async def test_decalage_mesure_refusee_hors_conditions(hass, freezer, services_simules):
    freezer.move_to("2043-02-01 10:00:00+00:00")
    entree, moteur = await installer_decalages(hass)
    d = moteur.decalages
    await journee(hass, freezer, moteur, 1)
    await journee(hass, freezer, moteur, 2, temp_piece=22.0)                      # pièce à plus de 0,5 °C de la consigne Confort
    assert d._mesures(TETE1) == []
    freezer.move_to("2043-02-03 18:00:00+00:00")
    poser_etats(hass)
    publier(moteur, "CONFORT", fenetre="ouverte")
    publier(moteur, "ECO")
    assert d._mesures(TETE1) == []                                               # fenêtre ouverte
    freezer.move_to("2043-02-04 18:00:00+00:00")
    poser_etats(hass)
    publier(moteur, "CONFORT")
    freezer.tick(dt.timedelta(minutes=20))                                         # mesures vieilles de 20 minutes
    publier(moteur, "ECO")
    assert d._mesures(TETE1) == []
    freezer.move_to("2043-02-05 18:00:00+00:00")
    poser_etats(hass)
    publier(moteur, "CONFORT")
    publier(moteur, "ECO")
    assert len(d._mesures(TETE1)) == 1                                           # conditions réunies : une mesure
    await hass.config_entries.async_unload(entree.entry_id)


async def test_decalage_observation_aucune_commande(hass, freezer, services_simules):
    freezer.move_to("2043-02-01 10:00:00+00:00")
    entree, moteur = await installer_decalages(hass)
    for jour in (1, 2, 3, 4):
        await journee(hass, freezer, moteur, jour)
    assert moteur.decalages.appris() == {DEC1: -8.5}
    appels = async_mock_service(hass, "number", "set_value")       # après le chargement : le service du composant est remplacé
    donnees = {"entity_id": DEC1, "value": 0.0}
    await hass.async_add_executor_job(moteur.appeler_service, "number", "set_value", donnees, False)
    assert appels == []                                                         # observation : rien ne part
    retenue = moteur.commandes_retenues.liste()[-1]
    assert retenue["service"] == "set_value" and retenue["donnees"]["value"] == -8.5       # la valeur apprise est seulement montrée
    await hass.config_entries.async_unload(entree.entry_id)


async def test_decalage_pilotage_reel_valeur_apprise_envoyee_une_fois(hass, hass_storage, services_simules):
    hass_storage[CLE_DECALAGES] = {"version": 1, "minor_version": 1, "key": CLE_DECALAGES, "data": {
        "tetes": {TETE1: {"mesures": [{"jour": "2043-02-0%d" % i, "valeur": 8.7} for i in (1, 2, 3)], "appliquee": -8.5}},
        "jours_chauffe": {}}}
    entree, moteur = await installer_decalages(hass, mode="actif")
    assert moteur.decalages.appris() == {DEC1: -8.5}                              # le Store est relu au démarrage
    poser_etats(hass, decalage=-3.0)
    appels = async_mock_service(hass, "number", "set_value")       # après le chargement : le service du composant est remplacé
    donnees = {"entity_id": DEC1, "value": 0.0}
    await hass.async_add_executor_job(moteur.appeler_service, "number", "set_value", donnees, False)
    envoyes = [dict(c.data) for c in appels if c.data.get("entity_id") == DEC1]
    assert envoyes == [{"entity_id": DEC1, "value": -8.5}]
    # Le décalage affiché est déjà la valeur apprise : le moteur ne renvoie pas la commande à chaque cycle.
    hass.states.async_set(DEC1, "-8.5", {"min": -10, "max": 10, "step": 0.5})
    await hass.async_add_executor_job(moteur.appeler_service, "number", "set_value", donnees, False)
    assert len([c for c in appels if c.data.get("entity_id") == DEC1]) == 1
    # Une tête sans valeur apprise et sans décalage fixe saisi : aucune commande de décalage.
    await hass.async_add_executor_job(moteur.appeler_service, "number", "set_value", {"entity_id": DEC2, "value": 0.0}, False)
    assert [c for c in appels if c.data.get("entity_id") == DEC2] == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_decalage_fixe_de_la_personne_pour_les_tetes_sans_valeur(hass, hass_storage, services_simules):
    entree, moteur = await installer_decalages(hass, mode="actif", decalage_fixe=-6)
    assert moteur.decalages.fixe_voulu and moteur.decalages.appris() == {}
    poser_etats(hass, decalage=0.0)
    appels = async_mock_service(hass, "number", "set_value")
    await hass.async_add_executor_job(moteur.appeler_service, "number", "set_value", {"entity_id": DEC1, "value": -6.0}, False)
    assert [c.data["value"] for c in appels if c.data.get("entity_id") == DEC1] == [-6.0]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_fiche_du_moteur_avec_valeur_de_passage(hass, services_simules):
    """Sans décalage fixe saisi, le moteur reçoit une valeur de passage pour appeler le service de chaque tête ; la fiche de
    la configuration n'est pas modifiée."""
    entree, moteur = await installer_decalages(hass)
    assert moteur.modules["regulateur"].DECALAGE_TETE == 0.0
    assert entree.options["tetes"].get("decalage") is None
    await hass.config_entries.async_unload(entree.entry_id)
    entree2, moteur2 = await installer_decalages(hass, decalage_fixe=-6)
    assert moteur2.modules["regulateur"].DECALAGE_TETE == -6.0
    await hass.config_entries.async_unload(entree2.entry_id)


async def test_decalage_fonction_coupee_ou_sans_entite(hass, services_simules):
    entree, moteur = await installer_decalages(hass, appris=False)
    assert not moteur.decalages.actif and moteur.decalages.appris() == {}
    assert hass.states.get("sensor.chauffage_predictif_decalages_tetes") is None
    assert moteur.modules["regulateur"].DECALAGE_TETE is None                    # rien n'est envoyé aux têtes
    await hass.config_entries.async_unload(entree.entry_id)
    entree3, moteur3 = await installer(hass)                                      # têtes sans entité de décalage
    assert not moteur3.decalages.actif and not moteur3.decalages.tetes
    await hass.config_entries.async_unload(entree3.entry_id)


async def test_case_apprendre_le_decalage_dans_configurer(hass):
    entree = entree_avec_decalages()
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "tetes"})
    assert r["step_id"] == "tetes"
    cles = {str(k): k for k in r["data_schema"].schema}
    assert "apprendre_decalage" in cles and cles["apprendre_decalage"].default() is True        # cochée par défaut
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"consigne_ouverture": 30, "consigne_fermeture": 5, "apprendre_decalage": False,
                       "avance": {"role": "vanne", "confirmation": "aucune"}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert entree.options["decalage_appris"] == {"actif": False}
    assert "apprendre_decalage" not in entree.options["tetes"]                    # jamais dans la fiche du moteur
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "tetes"})
    cles = {str(k): k for k in r["data_schema"].schema}
    assert cles["apprendre_decalage"].default() is False                          # le choix est gardé


async def test_pas_de_case_sans_entite_de_decalage(hass):
    entree = creer_entree()
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "tetes"})
    assert "apprendre_decalage" not in [str(k) for k in r["data_schema"].schema]


# ----------------------------------------------------------------------------------------------------- reprise des piles
class FauxFlux:
    def __init__(self, hass, entree):
        self.hass = hass
        self.config_entry = entree

    def async_show_form(self, **kw):
        return {"type": "form", **kw}

    def async_create_entry(self, **kw):
        return {"type": "create_entry", **kw}

    async def async_step_init(self):
        return {"type": "menu_principal"}


def memoire_piles(entree, memoire):
    """Mémoire d'un ancien moteur : suivi des piles aux clés `tete_salon`, `tete_sejour`… (dates en 2043)."""
    suivi = {"pose": "2043-01-05T10:00:00+01:00", "rssi_ref": -58.0, "lqi_ref": 168.0, "bandes": [3, 0, 0, 0]}
    modifiee = copy.deepcopy(memoire)
    modifiee["cles"]["pyscript.chauffage_piles_memoire"] = {"v": "ok", "maj": "2043-02-10T08:00:00+01:00", "a": {
        "version": 2, "maj": "2043-02-10T08:00:00+01:00",
        "appareils": {"tete_vieille": dict(suivi, rssi_ref=-61.0)},
        "vies": [{"id": "tete_vieille_2043-01-05T10:00", "appareil": "tete_vieille", "libelle": "Tête sejour gauche",
                  "famille": "tete", "jours": 41.0}]}}
    return modifiee


async def test_reprise_des_appareils_des_piles(hass, services_simules):
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    from custom_components.chauffage_predictif.diagnostics import async_get_config_entry_diagnostics
    entree, moteur = await installer(hass, mode="actif")
    diag = await async_get_config_entry_diagnostics(hass, entree)
    memoire = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(json.dumps(diag, default=str))))
    memoire["cles"].pop("pyscript.chauffage_piles_memoire", None)
    ancienne = memoire_piles(entree, memoire)
    connus = fm.appareils_connus(entree)
    assert "tete_sejour_1" in connus
    flux = FauxFlux(hass, entree)
    etat = fm._etat(flux)
    r = await fm._proposer(flux, etat, ancienne, "de l'ancien moteur")
    assert r["description_placeholders"]["titre"] == "Appareils à rapprocher"
    assert "Tête sejour gauche" in r["description_placeholders"]["texte"]
    schema = {str(k): k for k in r["data_schema"].schema}
    assert schema["appareil_correspond"].default() == "tete_sejour_1"                 # proposition : même pièce, rang 1
    r = await fm.etape_memoire(flux, {"appareil_correspond": "tete_sejour_1"})
    assert "Confirmer" in r["description_placeholders"]["titre"]
    assert "Suivi des piles de « Tête sejour gauche » repris pour : %s" % connus["tete_sejour_1"] in r["description_placeholders"]["texte"]
    a = flux._memoire_etat["memoire"]["cles"]["pyscript.chauffage_piles_memoire"]["a"]
    assert list(a["appareils"]) == ["tete_sejour_1"] and a["appareils"]["tete_sejour_1"]["rssi_ref"] == -61.0
    assert a["vies"][0]["appareil"] == "tete_sejour_1" and a["vies"][0]["jours"] == 41.0
    r = await fm.etape_memoire(flux, {"confirmer": True})
    assert r["type"] == "create_entry"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reprise_des_appareils_ne_pas_reprendre(hass, services_simules):
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    from custom_components.chauffage_predictif.diagnostics import async_get_config_entry_diagnostics
    entree, moteur = await installer(hass, mode="actif")
    diag = await async_get_config_entry_diagnostics(hass, entree)
    memoire = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(json.dumps(diag, default=str))))
    memoire["cles"].pop("pyscript.chauffage_piles_memoire", None)
    ancienne = memoire_piles(entree, memoire)
    flux = FauxFlux(hass, entree)
    etat = fm._etat(flux)
    await fm._proposer(flux, etat, ancienne, "du fichier")
    r = await fm.etape_memoire(flux, {"appareil_correspond": tm.AUCUNE})
    assert "non repris" in r["description_placeholders"]["texte"]
    a = flux._memoire_etat["memoire"]["cles"]["pyscript.chauffage_piles_memoire"]["a"]
    assert list(a["appareils"]) == ["tete_vieille"]                                   # laissé tel quel
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reprise_de_l_ancien_moteur_remet_a_zero_le_compte_des_jours(hass, services_simules):
    """La reprise depuis l'ancien moteur (états lus dans HA) repart de zéro pour les jours d'apprentissage de l'émetteur."""
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    entree, moteur = await installer(hass, mode="actif")
    nom = tm.NOM_DALLE_MEMOIRE
    hass.states.async_set(nom, "ok", {"demarrage": "2042-09-01T00:00:00+02:00", "jours_absence": ["2043-01-01"] * 1})
    flux = FauxFlux(hass, entree)
    etat = fm._etat(flux)
    r = await fm._pyscript(flux, etat)
    memoire = flux._memoire_etat["memoire"]
    assert memoire["cles"][nom]["a"]["jours_apprentissage"] == []
    assert memoire["cles"][nom]["a"]["jours_absence"] == ["2043-01-01"]
    await hass.config_entries.async_unload(entree.entry_id)


# ----------------------------------------------------------------------------------------------------- calendriers muets
PROGRAMME = "calendar.programme_chauffage"


@pytest.fixture
def stockage_calendriers():
    from homeassistant.components.local_calendar.store import LocalCalendarStore
    contenus = {}

    def _store(self, contenu):
        contenus[str(self._path)] = contenu

    def _load(self):
        return contenus.get(str(self._path), "")
    with patch.object(LocalCalendarStore, "_store", _store), patch.object(LocalCalendarStore, "_load", _load):
        yield contenus


@contextlib.contextmanager
def muet(*entites):
    """Les lectures `calendar.get_events` de ces calendriers échouent (calendrier qui ne répond plus)."""
    original = ServiceRegistry.async_call

    async def appel(self, domaine, service, service_data=None, *args, **kw):
        if domaine == "calendar" and service == "get_events" and (service_data or {}).get("entity_id") in entites:
            raise RuntimeError("calendrier indisponible")
        return await original(self, domaine, service, service_data, *args, **kw)
    with patch.object(ServiceRegistry, "async_call", appel):
        yield


async def _deux_calendriers(hass):
    from .test_programme import _installer_deux_calendriers
    return await _installer_deux_calendriers(hass)


async def _lire(hass, moteur, principal):
    donnees = {"entity_id": principal, "start_date_time": dt_util.now().isoformat(),
               "end_date_time": (dt_util.now() + dt.timedelta(hours=4)).isoformat()}
    return await hass.async_add_executor_job(moteur.appeler_service, "calendar", "get_events", donnees, True)


async def test_calendrier_des_exceptions_muet_la_grille_reste_lue(hass, stockage_calendriers):
    entree, principal = await _deux_calendriers(hass)
    moteur = entree.runtime_data
    prog = programme._objet_calendrier(hass, PROGRAMME)
    debut = dt_util.now() + dt.timedelta(hours=1)
    await prog.async_create_event(dtstart=debut, dtend=debut + dt.timedelta(hours=1), summary="Z1 - Confort")
    with muet(principal):                                                      # le calendrier des exceptions ne répond plus
        for i in range(programme.ECHECS_AVANT_REPARATION):
            r = await _lire(hass, moteur, principal)
            assert [e["summary"] for e in r[principal]["events"]] == ["Z1 - Confort"]       # la grille reste lue
            if i < programme.ECHECS_AVANT_REPARATION - 1:
                assert programme.ID_EXCEPTIONS_MUET not in ids(hass)                         # pas de réparation pour une panne brève
        issue = ir.async_get(hass).async_get_issue(DOMAIN, programme.ID_EXCEPTIONS_MUET)
        assert issue is not None and issue.severity == ir.IssueSeverity.WARNING and not issue.is_fixable
        assert "calendar." not in issue.translation_placeholders["nom"]            # un nom d'usage, jamais un identifiant
        assert programme.ID_PROGRAMME_MUET not in ids(hass)
    await _lire(hass, moteur, principal)                                       # le calendrier répond de nouveau
    assert programme.ID_EXCEPTIONS_MUET not in ids(hass)


async def test_calendrier_du_programme_muet_les_exceptions_restent_lues(hass, stockage_calendriers):
    entree, principal = await _deux_calendriers(hass)
    moteur = entree.runtime_data
    perso = programme._objet_calendrier(hass, principal)
    debut = dt_util.now() + dt.timedelta(hours=1)
    await perso.async_create_event(dtstart=debut, dtend=debut + dt.timedelta(hours=1), summary="Z1 - Absent")
    with muet(PROGRAMME):
        for _ in range(programme.ECHECS_AVANT_REPARATION):
            r = await _lire(hass, moteur, principal)
            assert [e["summary"] for e in r[principal]["events"]] == ["Z1 - Absent"]
        issue = ir.async_get(hass).async_get_issue(DOMAIN, programme.ID_PROGRAMME_MUET)
        assert issue is not None and issue.severity == ir.IssueSeverity.WARNING and not issue.is_fixable
        assert programme.ID_EXCEPTIONS_MUET not in ids(hass)
    await _lire(hass, moteur, principal)
    assert programme.ID_PROGRAMME_MUET not in ids(hass)


async def test_les_deux_calendriers_muets_l_erreur_remonte(hass, stockage_calendriers):
    entree, principal = await _deux_calendriers(hass)
    moteur = entree.runtime_data
    with muet(principal, PROGRAMME):
        with pytest.raises(Exception):
            await _lire(hass, moteur, principal)
    assert programme.ID_EXCEPTIONS_MUET not in ids(hass) and programme.ID_PROGRAMME_MUET not in ids(hass)
