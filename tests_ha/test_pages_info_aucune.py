"""Pages d'information et case de sécurité, choix « Aucune », pièces qui se suivent (sens unique affiché d'office),
fenêtres en section dépliée."""
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, section

from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import champ_plat, creer_entree, passer_infos
from .test_detection import valeurs_proposees
from .test_flux import etape, preparer_maison


def options_de(r, nom):
    """Valeurs des options d'une liste (sélecteur de liste) d'un écran."""
    config = champ_plat(r["data_schema"], nom)[1].config
    return [o["value"] for o in config["options"]]


async def test_ordre_des_ecrans_securite_et_retour(hass, services_simules):
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    vus = [r["step_id"]]
    r = await etape(hass, fid, {"observation": True})
    vus.append(r["step_id"])
    r = await etape(hass, fid, {})
    vus.append(r["step_id"])
    r = await etape(hass, fid, {"type_chauffage": "plancher", "volets_pilotes": False})
    vus.append(r["step_id"])
    assert "Chauffage à eau" in r["description_placeholders"]["prerequis"]
    r = await etape(hass, fid, {})
    vus.append(r["step_id"])
    assert vus == ["user", "presentation", "besoins", "prerequis", "securite"]
    assert "chaudière" in r["description_placeholders"]["securite"]
    # Case non cochée : erreur sur le champ et on reste sur l'écran.
    r = await etape(hass, fid, {"securite_lue": False})
    assert r["step_id"] == "securite" and r["errors"] == {"securite_lue": "securite_non_cochee"}
    assert "securite" in r["description_placeholders"]
    assert not hass.config_entries.async_entries(DOMAIN)
    # « Revenir » fonctionne.
    r = await etape(hass, fid, {"revenir": True})
    assert r["step_id"] == "prerequis"
    r = await etape(hass, fid, {})
    assert r["step_id"] == "securite"
    r = await etape(hass, fid, {"securite_lue": True})
    assert r["step_id"] == "donnees"
    assert "Relais de la chaudière" in r["description_placeholders"]["donnees"]
    r = await etape(hass, fid, {})
    assert r["step_id"] == "chaudiere"


async def test_pages_adaptees_a_l_electrique(hass, services_simules):
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await etape(hass, fid, {})
    with pytest.raises(Exception):                 # aucun choix préselectionné : sans réponse, l'écran est refusé
        await etape(hass, fid, {})
    r = await etape(hass, fid, {"type_chauffage": "electrique", "volets_pilotes": True})
    pl = r["description_placeholders"]["prerequis"]
    assert "Radiateurs électriques" in pl and "Chauffage à eau" not in pl and "type « Volet »" in pl
    r = await etape(hass, fid, {})
    assert "Réglages conseillés des radiateurs" in r["description_placeholders"]["securite"]
    assert "chaudière" not in r["description_placeholders"]["securite"].lower()
    r = await etape(hass, fid, {"securite_lue": True})
    assert "Relais des radiateurs" in r["description_placeholders"]["donnees"]
    assert "Têtes thermostatiques" not in r["description_placeholders"]["donnees"]
    r = await etape(hass, fid, {})
    assert r["step_id"] == "meteo"                   # ni chaudière ni têtes en électrique


async def test_date_d_acceptation_enregistree(hass, services_simules):
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r)
    for _ in range(40):
        if r["type"] is FlowResultType.CREATE_ENTRY:
            break
        from .test_detection import valeurs_proposees
        saisie = valeurs_proposees(r["data_schema"])
        if r["step_id"] == "calendrier_choix":
            saisie = {"mode": "existant"}
        r = await etape(hass, fid, saisie)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    date = hass.config_entries.async_entries(DOMAIN)[0].data["securite_acceptee_le"]
    assert date.startswith("20") and "T" in date


async def lancer_piece_suivie(hass, entree, cle):
    manager = hass.config_entries.subentries
    sous = [s for s in entree.subentries.values() if s.unique_id == cle][0]
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": sous.subentry_id})
    r = await manager.async_configure(r["flow_id"], {})
    assert r["step_id"] == "piece"
    return manager, sous, r


async def test_page_de_la_pièce_suivie_et_aucune(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    chambre = [s for s in entree.subentries.values() if s.unique_id == "chambre"][0]
    hass.config_entries.async_update_subentry(entree, chambre, data=dict(chambre.data, ouverte_sur="sejour"))
    manager, sejour, r = await lancer_piece_suivie(hass, entree, "sejour")
    # La chambre suit le séjour : la page du séjour le dit et ne la propose plus.
    assert "suit cette pièce" in r["description_placeholders"]["suivie_par"] and "Chambre" in r["description_placeholders"]["suivie_par"] \
        or "chambre" in r["description_placeholders"]["suivie_par"].lower()
    assert "chambre" not in options_de(r, "ouverte_sur")
    # Aucune erreur de réciprocité : « Aucune » (valeur par défaut) est acceptée et reste « rien ».
    r2 = await manager.async_configure(r["flow_id"], {
        "nom": "Séjour", "zone": "Z1",
        "fenetres_section": {"fenetres": (champ_plat(r["data_schema"], "fenetres")[0].description or {}).get("suggested_value")},
        "avance_piece": {"sonde": "sensor.test_sejour_temperature",
                         "tetes": ["climate.test_tete_sejour_1", "climate.test_tete_sejour_2"]},
        "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False,
                          "ouverte_sur": "aucune", "tolerance_ouverte": 1.5}})
    assert r2["type"] is FlowResultType.ABORT or "ouverte_sur" not in (r2.get("errors") or {})
    assert [s for s in entree.subentries.values() if s.unique_id == "sejour"][0].data.get("ouverte_sur") is None


async def test_choisir_puis_remettre_aucune(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    manager = hass.config_entries.subentries
    for choix, attendu in (("chambre", "chambre"), ("aucune", None)):
        _m, _s, r = await lancer_piece_suivie(hass, entree, "sejour")
        assert options_de(r, "ouverte_sur")[0] == "aucune"
        r = await manager.async_configure(r["flow_id"], {
            "nom": "Séjour", "zone": "Z1",
            "fenetres_section": {"fenetres": (champ_plat(r["data_schema"], "fenetres")[0].description or {}).get("suggested_value")},
            "avance_piece": {"sonde": "sensor.test_sejour_temperature",
                             "tetes": ["climate.test_tete_sejour_1", "climate.test_tete_sejour_2"]},
            "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False,
                              "ouverte_sur": choix, "tolerance_ouverte": 1.5}})
        for _ in range(4):                       # la reconfiguration passe ensuite par le détail de chaque tête
            if r["type"] is not FlowResultType.FORM:
                break
            assert r["step_id"] == "tete", r
            r = await manager.async_configure(r["flow_id"], valeurs_proposees(r["data_schema"]))
        assert r["type"] is FlowResultType.ABORT, r
        assert [s for s in entree.subentries.values() if s.unique_id == "sejour"][0].data.get("ouverte_sur") == attendu


async def test_fenetres_dans_une_section_depliee(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    _m, _s, r = await lancer_piece_suivie(hass, entree, "sejour")
    cle, valid = champ_plat(r["data_schema"], "fenetres_section")
    assert isinstance(valid, section) and valid.options["collapsed"] is False
    assert "fenetres_nb" in r["description_placeholders"]
