"""Fonctions des volets dans HA : interrupteurs des fonctions des volets (sans rechargement), « Piloter les volets », écran d'options avec
sections, onglet Volets du panneau, chaînes d'ouverture et de fermeture."""
import datetime as dt

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.chauffage_predictif import tableau, volets_ha, volets_pur
from custom_components.chauffage_predictif.const import CLE_SANS_RECHARGEMENT, DOMAIN

from .test_volets_pilotage import CHAMBRE, SEJOUR, covers, ete, heure_figee, monter, poser_volets, situation_chaude  # noqa: F401

PREFIXE = "switch.chauffage_predictif_volets_fonction_"
PILOTER = "switch.chauffage_predictif_piloter_volets"
UTC = dt.timezone.utc


def interrupteurs(hass):
    return {c: hass.states.get(PREFIXE + c) for c in volets_pur.CLES_FONCTIONS}


async def test_interrupteurs_des_fonctions_et_valeurs_par_defaut(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    etats = interrupteurs(hass)
    assert all(e is not None for e in etats.values())
    assert [c for c, e in etats.items() if e.state == "off"] == ["chaine_matin", "chaine_soir"]
    assert hass.states.get(PILOTER).state == "on"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_changer_une_fonction_ne_recharge_pas_l_integration(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True)
    with situation_chaude():
        await hass.services.async_call("switch", "turn_off", {"entity_id": PREFIXE + "solaire"}, blocking=True)
        await hass.async_block_till_done()
        assert entree.runtime_data is moteur and entree.runtime_data.volets is volets       # pas de rechargement
        assert CLE_SANS_RECHARGEMENT not in hass.data
        assert entree.options["volets_pilotage"]["fonctions"]["solaire"] is False
        assert hass.states.get(PREFIXE + "solaire").state == "off"
        assert volets.fonction_active("solaire") is False
        assert covers["close"] == []                                  # plus de protection solaire : aucune fermeture
        await hass.services.async_call("switch", "turn_on", {"entity_id": PREFIXE + "solaire"}, blocking=True)
        await hass.async_block_till_done()
    assert entree.runtime_data is moteur and hass.states.get(PREFIXE + "solaire").state == "on"
    assert covers["close"] != []                                      # la protection revient, lue au passage suivant
    await hass.config_entries.async_unload(entree.entry_id)


async def test_deux_changements_d_affilee_sans_rechargement(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    await hass.services.async_call("switch", "turn_off", {"entity_id": PREFIXE + "matin"}, blocking=False)
    await hass.services.async_call("switch", "turn_off", {"entity_id": PREFIXE + "soir"}, blocking=False)
    await hass.services.async_call("switch", "turn_on", {"entity_id": PREFIXE + "chaine_soir"}, blocking=False)
    await hass.async_block_till_done()
    assert entree.runtime_data is moteur
    assert CLE_SANS_RECHARGEMENT not in hass.data
    f = entree.options["volets_pilotage"]["fonctions"]
    assert f["matin"] is False and f["soir"] is False and f["chaine_soir"] is True
    await hass.config_entries.async_unload(entree.entry_id)


async def test_piloter_les_volets_recharge_et_refuse_sans_volet(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    await hass.services.async_call("switch", "turn_off", {"entity_id": PILOTER}, blocking=True)
    await hass.async_block_till_done()
    assert entree.options["volets_pilotage"]["actif"] is False
    assert entree.runtime_data is not moteur                            # rechargée : les entités du pilotage disparaissent
    assert hass.states.get(PILOTER).state == "off"
    with pytest.raises(ServiceValidationError):
        entree.runtime_data.volets.reglages["volets"] = []
        hass.config_entries.async_update_entry(entree, options={**entree.options, "volets_pilotage": {"actif": False, "volets": []}})
        await hass.async_block_till_done()
        await hass.services.async_call("switch", "turn_on", {"entity_id": PILOTER}, blocking=True)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ecran_options_avec_sections(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    flux = await hass.config_entries.options.async_init(entree.entry_id)
    await hass.config_entries.options.async_configure(flux["flow_id"], {"next_step_id": "volets"})
    base = {"actif": True, "volets": [SEJOUR, CHAMBRE], "heure_vie": "07:30:00", "heure_chambres": "09:00:00",
            "soir_avant_min": 30, "plafond_chaud": 24, "periode": "auto"}
    incomplet = await hass.config_entries.options.async_configure(
        flux["flow_id"], dict(base, chaine_matin_1={"declencheurs": [CHAMBRE], "cibles": [], "debut": "07:00:00", "fin": "10:00:00", "jours": ["mon"]}))
    assert incomplet["type"] == "form" and incomplet["errors"] == {"base": "volets_chaine_incomplete"}
    soir_mauvais = await hass.config_entries.options.async_configure(
        flux["flow_id"], dict(base, chaine_soir={"surveilles": [SEJOUR], "dernier": SEJOUR, "debut": "19:00:00", "fin": "05:00:00",
                                                  "verif_debut": "21:00:00", "verif_fin": "01:00:00", "verif_pas_min": 30}))
    assert soir_mauvais["errors"] == {"base": "volets_chaine_dernier_surveille"}
    fin = await hass.config_entries.options.async_configure(
        flux["flow_id"],
        dict(base,
             fonctions={"matin": False, "soir": True, "solaire": True, "humain": False, "absence": True, "presence": True,
                        "chaine_matin": True, "chaine_soir": True},
             chaine_matin_1={"declencheurs": [CHAMBRE], "cibles": [SEJOUR], "debut": "07:00:00", "fin": "10:00:00",
                             "jours": ["tue", "mon"]},
             chaine_soir={"surveilles": [SEJOUR], "dernier": CHAMBRE, "debut": "19:00:00", "fin": "05:00:00",
                          "verif_debut": "21:00:00", "verif_fin": "01:00:00", "verif_pas_min": 30}))
    assert fin["type"] == "create_entry"
    enr = fin["data"]["volets_pilotage"]
    assert enr["fonctions"]["matin"] is False and enr["fonctions"]["humain"] is False and enr["fonctions"]["chaine_soir"] is True
    assert enr["chaine_matin"] == [{"declencheurs": [CHAMBRE], "cibles": [SEJOUR], "debut": "07:00:00", "fin": "10:00:00",
                                    "jours": ["mon", "tue"]}]
    assert enr["chaine_soir"]["dernier"] == CHAMBRE and enr["chaine_soir"]["verif_pas_min"] == 30.0
    assert "suivent_maison" not in enr and "plafond_hiver" not in enr and "saison" not in enr
    await hass.async_block_till_done()
    assert hass.states.get(PREFIXE + "matin").state == "off" and hass.states.get(PREFIXE + "chaine_matin").state == "on"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_onglet_volets_du_panneau(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    moteur.aeration.choisir_saison("protection")              # en chauffage, la page ne montre que les horaires
    conf = tableau.configuration_depuis_entree(entree, moteur)
    vue = [v for v in conf["views"] if v["title"] == "Volets"][0]
    texte = str(vue)
    for cle in volets_pur.CLES_FONCTIONS:
        assert PREFIXE + cle in texte
    assert PILOTER in texte and "pilotage_reel_volets" in texte and "Horaires du jour" in texte
    for entite in (PREFIXE + c for c in volets_pur.CLES_FONCTIONS):
        assert hass.states.get(entite) is not None            # toute entité du panneau existe
    await hass.config_entries.async_unload(entree.entry_id)


async def geste(hass, moteur, heure, etats):
    """Changements d'état à l'instant `heure` : l'horloge avance d'abord (un passage démarre dès le changement d'état),
    puis on attend la fin des passages qu'ils ont lancés."""
    moteur.horloge = lambda: heure
    for entite, etat in etats.items():
        hass.states.async_set(entite, etat, {"current_position": 100 if etat == "open" else 0})
    await hass.async_block_till_done()


async def demarrer_chaine(hass, services_simules, covers, regles, reel, heure, etats):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=reel, reglages=regles)
    await hass.async_block_till_done()
    await geste(hass, moteur, heure, etats)
    covers["open"].clear()
    covers["close"].clear()
    return entree, moteur, volets


async def test_chaine_du_matin_declenchee_par_une_personne_seulement(hass, services_simules, covers):
    regle = {"declencheurs": [CHAMBRE], "cibles": [SEJOUR], "debut": "07:00", "fin": "10:00", "jours": []}
    reglages = {"chaine_matin": [regle], "fonctions": {"chaine_matin": True, "matin": False, "solaire": False, "soir": False}}
    entree, moteur, volets = await demarrer_chaine(hass, services_simules, covers, reglages, True, ete(6, 55),
                                                   {SEJOUR: "closed", CHAMBRE: "closed"})
    await geste(hass, moteur, ete(7, 0), {CHAMBRE: "open"})                       # la personne ouvre la chambre
    assert [c.data["entity_id"] for c in covers["open"]] == [SEJOUR]
    assert any("règle du matin" in t for t in volets.journal)
    assert hass.states.get("binary_sensor.chauffage_predictif_commande_volets").state == "on"
    covers["open"].clear()
    await geste(hass, moteur, ete(7, 1), {SEJOUR: "open"})                        # le volet a obéi : pas un geste de la personne
    assert covers["open"] == [] and covers["close"] == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_chaine_du_matin_en_simulation_journal_seulement(hass, services_simules, covers):
    regle = {"declencheurs": [CHAMBRE], "cibles": [SEJOUR], "debut": "07:00", "fin": "10:00", "jours": []}
    reglages = {"chaine_matin": [regle], "fonctions": {"chaine_matin": True, "matin": False, "solaire": False, "soir": False}}
    entree, moteur, volets = await demarrer_chaine(hass, services_simules, covers, reglages, False, ete(6, 55),
                                                   {SEJOUR: "closed", CHAMBRE: "closed"})
    await geste(hass, moteur, ete(7, 0), {CHAMBRE: "open"})
    assert covers["open"] == []
    assert any("Aurait ouvert" in t and "règle du matin" in t for t in volets.journal)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_chaine_du_soir_verification_periodique(hass, services_simules, covers):
    soir = {"surveilles": [SEJOUR], "dernier": CHAMBRE, "debut": "19:00", "fin": "05:00", "verif_debut": "21:00",
            "verif_fin": "01:00", "verif_pas_min": 30}
    reglages = {"chaine_soir": soir, "fonctions": {"chaine_soir": True, "matin": False, "solaire": False, "soir": False}}
    entree, moteur, volets = await demarrer_chaine(hass, services_simules, covers, reglages, True,
                                                   dt.datetime(2043, 7, 15, 18, 50, tzinfo=UTC),
                                                   {SEJOUR: "closed", CHAMBRE: "open"})
    moteur.horloge = lambda: dt.datetime(2043, 7, 15, 19, 5, tzinfo=UTC)                  # 21 h 05 à Paris
    await volets.async_cycle()
    await hass.async_block_till_done()
    assert [c.data["entity_id"] for c in covers["close"]] == [CHAMBRE]
    assert any("règle du soir" in t and "vérification" in t for t in volets.journal)
    await hass.config_entries.async_unload(entree.entry_id)
