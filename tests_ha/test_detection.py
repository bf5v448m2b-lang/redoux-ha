"""Lot S3 : détection automatique des appareils dans Home Assistant (ZHA et Zigbee2MQTT fictifs).

Parcours complet de l'assistant sans saisir une seule entité (les écrans sont validés avec leurs valeurs proposées),
reconfiguration d'une pièce, re-détection périodique et réparation « Mettre à jour » appliquée après confirmation."""
import json
import os
import re

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.chauffage_predictif import reparations
from custom_components.chauffage_predictif.const import DOMAIN

RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def charger(nom, sans=()):
    """Registres fictifs ; adresses IEEE fabriquées ici ; les appareils `sans` (et leurs entités) sont retirés."""
    with open(os.path.join(RACINE, "tests", "donnees", nom), encoding="utf-8") as f:
        texte = f.read()
    for i, r in enumerate(sorted(set(re.findall(r"IEEE_[A-Z_]+", texte)))):
        texte = texte.replace(r, ":".join(["%02x" % (16 * (i % 15) + j + 1) for j in range(8)]))
    R = json.loads(texte)
    R["appareils"] = [a for a in R["appareils"] if a["id"] not in sans]
    R["entites"] = [e for e in R["entites"] if e["device_id"] not in sans]
    gardes = [e["entity_id"] for e in R["entites"]]
    R["etats"] = [e for e in R["etats"] if e["entity_id"] in gardes]
    return R


def monter_monde(hass, R):
    """Recopie les registres fictifs dans ceux de Home Assistant (zones, appareils, entités, états)."""
    liste = MockConfigEntry(domain="test")
    liste.add_to_hass(hass)
    zones = {}
    for a in R["areas"]:
        zones[a["area_id"]] = ar.async_get(hass).async_create(a["name"]).id
    appareils = {}
    for a in R["appareils"]:
        d = dr.async_get(hass).async_get_or_create(config_entry_id=liste.entry_id, name=a["name"],
                                                   identifiers={tuple(a["identifiers"][0])})
        dr.async_get(hass).async_update_device(d.id, area_id=zones[a["area_id"]])
        appareils[a["id"]] = d.id
    for e in R["entites"]:
        er.async_get(hass).async_get_or_create(
            e["entity_id"].split(".")[0], e["platform"], e["entity_id"], device_id=appareils[e["device_id"]],
            suggested_object_id=e["entity_id"].split(".", 1)[1],
            disabled_by=er.RegistryEntryDisabler.USER if e.get("disabled_by") else None,
            original_device_class=e.get("device_class"))
    for s in R["etats"]:
        hass.states.async_set(s["entity_id"], s["state"], s["attributes"])
    hass.states.async_set("switch.relais_test", "off", {})
    hass.states.async_set("calendar.cal_test", "off", {})
    hass.states.async_set("weather.meteo_test", "sunny", {})
    return zones, appareils


def appareils_du_monde(hass):
    return dr.async_entries_for_config_entry(dr.async_get(hass), hass.config_entries.async_entries("test")[0].entry_id)


def valeurs_proposees(schema):
    """Ce que la personne valide en appuyant sur « Valider » : les valeurs proposées par chaque écran."""
    res = {}
    for cle, valid in schema.schema.items():
        if isinstance(valid, section):
            res[str(cle)] = valeurs_proposees(valid.schema)
            continue
        suggere = (cle.description or {}).get("suggested_value")
        if suggere is not None:
            res[str(cle)] = suggere
        elif callable(getattr(cle, "default", None)) and cle.default is not None and type(cle.default).__name__ != "Undefined":
            try:
                res[str(cle)] = cle.default()
            except TypeError:
                pass
    return res


async def parcours(hass, emetteur="radiateurs", surcharge=None):
    """Assistant complet : chaque écran est validé avec ses valeurs proposées. Renvoie (résultat final, écrans vus)."""
    surcharge = dict(surcharge or {})
    # Le calendrier de ce monde simulé n'est qu'un état (pas une vraie entité) : on n'écrit rien, on le choisit ensuite.
    surcharge.setdefault("calendrier_choix", {"mode": "existant"})
    surcharge.setdefault("securite", {"securite_lue": True})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    vus = []
    for _ in range(40):
        if r["type"] is FlowResultType.CREATE_ENTRY:
            return r, vus
        assert r["type"] is FlowResultType.FORM, r
        vus.append(r)
        saisie = valeurs_proposees(r["data_schema"])
        saisie.update(surcharge.get(r["step_id"], {}))
        r = await hass.config_entries.flow.async_configure(r["flow_id"], saisie)
    raise AssertionError("l'assistant ne se termine pas")


def pieces_de(entree):
    return {s.data["cle"]: dict(s.data) for s in entree.subentries.values() if s.subentry_type == "piece"}


@pytest.mark.parametrize("fichier", ["registres_zha.json", "registres_z2m.json"])
async def test_parcours_complet_sans_saisir_une_entite(hass, services_simules, fichier):
    monter_monde(hass, charger(fichier))
    r, vus = await parcours(hass, surcharge={"besoins": {"type_chauffage": "radiateurs"}, "user": {"observation": True}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    etapes = [v["step_id"] for v in vus]
    assert etapes.index("constat") > etapes.index("pieces_trouvees") and etapes.index("constat") < etapes.index("piece")
    # Aucun écran de la pièce ou de la tête n'offre de champ texte libre ni d'entité hors « Avancé ».
    for v in vus:
        if v["step_id"] == "piece":
            visibles = [str(k) for k, val in v["data_schema"].schema.items() if not isinstance(val, section)]
            assert "sonde" not in visibles and "tetes" not in visibles and "humidite" not in visibles
            assert {"zone_ha", "appareil_sonde", "appareils_tetes"} <= set(visibles)
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    pieces = pieces_de(entree)
    assert sorted(pieces) == ["bureau", "chambre", "sejour"]
    suffixe = "humidity" if "zha" in fichier else "humidity"
    assert pieces["sejour"]["sonde"] == "sensor.sejour_temperature" and pieces["sejour"]["humidite"] == "sensor.sejour_" + suffixe
    assert pieces["sejour"]["sonde_batterie"] == "sensor.sejour_battery"
    assert pieces["sejour"]["tetes"][0]["entite"] == "climate.sejour_trv"
    assert pieces["sejour"]["tetes"][0]["decalage_entite"] == "number.sejour_trv_local_temperature_calibration"
    assert pieces["chambre"]["tetes"][0].get("batterie") == "sensor.chambre_trv_battery"
    # Une tête (bureau) sans hvac_action : confirmation « aucune », tout en « vanne » (sécurité réduite).
    assert entree.options["tetes"]["confirmation"] == "aucune" and entree.options["tetes"]["role"] == "vanne"
    assert entree.options["tetes"]["consigne_ouverture"] == 30 and entree.options["tetes"]["consigne_fermeture"] == 5
    assert "role_tetes" not in pieces["chambre"]
    # Le constat dit ce qui est à vérifier, sans identifiant d'entité.
    constat = [v for v in vus if v["step_id"] == "constat"][0]["description_placeholders"]["constat"]
    assert "**Bureau** : à vérifier" in constat and "ne dit pas si elle chauffe" in constat
    assert "**Chambre** : prêt" in constat and "climate." not in constat and "sensor." not in constat
    await hass.async_block_till_done()


@pytest.mark.parametrize("fichier", ["registres_zha.json", "registres_z2m.json"])
async def test_role_consigne_propose_par_piece(hass, services_simules, fichier):
    # Sans la tête du bureau, la confirmation est possible : la chambre (sonde déportée) passe en « consigne »,
    # le séjour (tête sans sonde déportée) reste en « vanne ».
    monter_monde(hass, charger(fichier, sans=("d_bur_tete", "d_bur_th")))
    r, vus = await parcours(hass, surcharge={"besoins": {"type_chauffage": "radiateurs"}, "user": {"observation": True}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["tetes"]["confirmation"] == "hvac_action" and entree.options["tetes"]["role"] == "vanne"
    pieces = pieces_de(entree)
    assert pieces["chambre"]["role_tetes"] == "consigne" and "role_tetes" not in pieces["sejour"]
    tete = pieces["chambre"]["tetes"][0]
    assert tete["sonde_deportee"].startswith("number.chambre_trv_external_temperature")
    if "z2m" in fichier:
        assert tete["sonde_deportee_choix"] == "select.chambre_trv_temperature_sensor_select"
        assert tete["choix_externe"] == "external" and tete["choix_interne"] == "internal"
    else:
        assert tete["sonde_deportee_choix"] == "switch.chambre_trv_external_temperature_sensor"
    assert "sonde_deportee" not in pieces["sejour"]["tetes"][0]
    tetes_ecran = [v for v in vus if v["step_id"] == "tetes"][0]
    assert "tête reçoit une température cible" not in tetes_ecran["description_placeholders"]["constat"]
    assert "indiquent si elles chauffent" in tetes_ecran["description_placeholders"]["constat"]


async def test_plancher_toujours_vanne(hass, services_simules):
    monter_monde(hass, charger("registres_zha.json", sans=("d_bur_tete", "d_bur_th")))
    r, _vus = await parcours(hass, surcharge={"besoins": {"type_chauffage": "plancher"}, "user": {"observation": True}})
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["tetes"]["role"] == "vanne"
    assert "role_tetes" not in pieces_de(entree)["chambre"]


async def test_surcharge_avance_et_erreurs(hass, services_simules):
    zones, _app = monter_monde(hass, charger("registres_zha.json"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    # On avance jusqu'à l'écran de la première pièce.
    for _ in range(30):
        if r["step_id"] == "piece":
            break
        saisie = dict(valeurs_proposees(r["data_schema"]), **({"type_chauffage": "radiateurs"} if r["step_id"] == "besoins" else {}),
                     **({"securite_lue": True} if r["step_id"] == "securite" else {}))
        r = await hass.config_entries.flow.async_configure(r["flow_id"], saisie)
    assert r["step_id"] == "piece"
    base = {"nom": "x", "avance_piece": {}, "fenetres_section": {}, "options_piece": {"douche": False, "occupation_nuit": False,
                                                                "chaudiere_seule_limitee": False}}
    # Un appareil de tête choisi comme thermomètre : refusé, jamais proposé comme sonde.
    appareils = {d.name: d.id for d in appareils_du_monde(hass)}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], dict(base, appareil_sonde=appareils["Tête séjour"],
                                                                          appareils_tetes=[appareils["Tête séjour"]]))
    assert r["step_id"] == "piece" and r["errors"] == {"appareil_sonde": "sonde_est_une_tete"}
    # Aucun appareil ni zone : deux erreurs, aucune exception.
    r = await hass.config_entries.flow.async_configure(r["flow_id"], dict(base))
    assert r["errors"] == {"appareil_sonde": "sonde_introuvable", "appareils_tetes": "tetes_introuvables"}
    # « Avancé » l'emporte sur la zone.
    r = await hass.config_entries.flow.async_configure(r["flow_id"], dict(
        base, zone_ha=zones["a_sejour"], avance_piece={"humidite": "sensor.sejour_humidity"}))
    assert r["step_id"] == "piece" and r["description_placeholders"]["numero"] == "2"     # pièce suivante (fenêtres dans l'écran)


async def entree_installee(hass, services_simules, sans=("d_bur_tete", "d_bur_th")):
    monter_monde(hass, charger("registres_zha.json", sans=sans))
    r, _vus = await parcours(hass, surcharge={"besoins": {"type_chauffage": "radiateurs"}, "user": {"observation": True}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    return hass.config_entries.async_entries(DOMAIN)[0]


async def test_reconfiguration_pieces_proposees_sans_saisie(hass, services_simules):
    entree = await entree_installee(hass, services_simules)
    avant = pieces_de(entree)["chambre"]
    sous = [s for s in entree.subentries.values() if s.unique_id == "chambre"][0]
    manager = hass.config_entries.subentries
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": sous.subentry_id})
    assert r["step_id"] == "constat" and "**Chambre**" in r["description_placeholders"]["constat"]
    r = await manager.async_configure(r["flow_id"], {})
    assert r["step_id"] == "piece"
    suggere = valeurs_proposees(r["data_schema"])
    assert "appareil_sonde" in suggere and "appareils_tetes" in suggere and "sonde" not in suggere["avance_piece"]
    for _ in range(10):
        if r["type"] is not FlowResultType.FORM:
            break
        r = await manager.async_configure(r["flow_id"], valeurs_proposees(r["data_schema"]))
    assert r["type"] is FlowResultType.ABORT
    apres = pieces_de(entree)["chambre"]
    assert apres["sonde"] == avant["sonde"] and apres["tetes"] == avant["tetes"]
    # Le détail de la tête (rôle consigne) n'offre que des sélecteurs : entités de l'appareil, options en liste.


async def test_menu_options_constat(hass, services_simules):
    entree = await entree_installee(hass, services_simules)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    assert r["type"] is FlowResultType.MENU and r["menu_options"][0] == "constat"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "constat"})
    assert r["step_id"] == "constat" and "**Chambre** : prêt" in r["description_placeholders"]["constat"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "constat_fait"


async def test_redetection_reparation_mettre_a_jour(hass, services_simules):
    entree = await entree_installee(hass, services_simules)
    reparations.async_controler(hass, entree, avec_entites=True)
    assert not [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("detection_")]
    # Une capacité disparaît (la batterie de la tête du séjour est supprimée) et une autre apparaît (signal du thermomètre
    # de la chambre : un capteur de signal est ajouté à son appareil).
    registre = er.async_get(hass)
    registre.async_remove("sensor.sejour_trv_battery")
    hass.states.async_remove("sensor.sejour_trv_battery")
    d_chambre = [d for d in appareils_du_monde(hass) if d.name == "Thermomètre chambre"][0]
    registre.async_get_or_create("sensor", "zha", "chambre_lqi_nouveau", device_id=d_chambre.id,
                                 suggested_object_id="chambre_linkquality")
    hass.states.async_set("sensor.chambre_linkquality", "100", {})
    sejour_avant = pieces_de(entree)["sejour"]
    assert sejour_avant["tetes"][0]["batterie"] == "sensor.sejour_trv_battery"
    reparations.async_controler(hass, entree, avec_entites=True)
    ident = sorted(i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("detection_"))
    assert ident == ["detection_chambre", "detection_sejour"]
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "detection_sejour")
    assert issue.is_fixable and issue.translation_key == "detection"
    assert "tête" in issue.translation_placeholders["changements"].lower() and "sensor." not in issue.translation_placeholders["changements"]
    # Rien n'est appliqué sans confirmation.
    assert pieces_de(entree)["sejour"] == sejour_avant
    from homeassistant.components.repairs.issue_handler import RepairsFlowManager
    gestionnaire = RepairsFlowManager(hass)
    for ident_corr in ("detection_sejour", "detection_chambre"):
        i = ir.async_get(hass).async_get_issue(DOMAIN, ident_corr)
        r = await gestionnaire.async_init(DOMAIN, data=i.data, context={"issue_id": ident_corr})
        assert r["type"] is FlowResultType.FORM and r["description_placeholders"]["changements"].startswith("- ")
        r = await gestionnaire.async_configure(r["flow_id"], {})
        assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    pieces = pieces_de(entree)
    assert "batterie" not in pieces["sejour"]["tetes"][0]
    assert pieces["chambre"]["sonde_lqi"] == "sensor.chambre_linkquality"
    reparations.async_controler(hass, entree, avec_entites=True)
    assert not [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("detection_")]


async def test_reparation_refuse_une_mise_a_jour_invalide(hass, services_simules):
    """Retirer la sonde déportée d'une pièce en rôle consigne invaliderait la configuration : refusé sans rien changer."""
    entree = await entree_installee(hass, services_simules)
    assert pieces_de(entree)["chambre"]["role_tetes"] == "consigne"
    registre = er.async_get(hass)
    for eid in ("number.chambre_trv_external_temperature", "switch.chambre_trv_external_temperature_sensor"):
        registre.async_remove(eid)
        hass.states.async_remove(eid)
    reparations.async_controler(hass, entree, avec_entites=True)
    i = ir.async_get(hass).async_get_issue(DOMAIN, "detection_chambre")
    assert i is not None
    from homeassistant.components.repairs.issue_handler import RepairsFlowManager
    gestionnaire = RepairsFlowManager(hass)
    avant = pieces_de(entree)["chambre"]
    r = await gestionnaire.async_init(DOMAIN, data=i.data, context={"issue_id": "detection_chambre"})
    r = await gestionnaire.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "mise_a_jour_invalide"
    assert pieces_de(entree)["chambre"] == avant
