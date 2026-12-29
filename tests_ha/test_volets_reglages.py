"""Réglages des volets dans le panneau (heures d'ouverture, minutes avant le coucher, période, plafond de période chaude),
anciens réglages ignorés sans erreur, choix automatique de la période par les prévisions journalières."""
import datetime as dt

import pytest
from homeassistant.core import SupportsResponse

from custom_components.chauffage_predictif.const import CLE_SANS_RECHARGEMENT

from .test_volets_pilotage import CAPTEUR, covers, ete, heure_figee, monter  # noqa: F401

HEURE_VIE = "time.chauffage_predictif_volets_heure_vie"
HEURE_CHAMBRES = "time.chauffage_predictif_volets_heure_chambres"
SOIR = "number.chauffage_predictif_volets_soir_avant_min"
PLAFOND = "number.chauffage_predictif_volets_plafond_chaud"
PERIODE = "select.chauffage_predictif_volets_periode"


def reglages(entree):
    return entree.options["volets_pilotage"]


async def test_entites_de_reglage_et_valeurs_des_options(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    assert hass.states.get(HEURE_VIE).state == "07:30:00" and hass.states.get(HEURE_CHAMBRES).state == "09:00:00"
    assert float(hass.states.get(SOIR).state) == 30.0 and float(hass.states.get(PLAFOND).state) == 24.0
    assert hass.states.get(PERIODE).state == "chaude"
    assert hass.states.get(PERIODE).attributes["options"] == ["auto", "chaude", "froide"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_changer_un_reglage_ecrit_les_options_sans_rechargement(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    await hass.services.async_call("time", "set_value", {"entity_id": HEURE_VIE, "time": "08:15:00"}, blocking=True)
    await hass.services.async_call("time", "set_value", {"entity_id": HEURE_CHAMBRES, "time": "10:00:00"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": SOIR, "value": -20}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": PLAFOND, "value": 23.5}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": PERIODE, "option": "froide"}, blocking=True)
    await hass.async_block_till_done()
    assert entree.runtime_data is moteur and entree.runtime_data.volets is volets          # aucun rechargement
    assert CLE_SANS_RECHARGEMENT not in hass.data
    r = reglages(entree)
    assert r["heure_vie"] == "08:15" and r["heure_chambres"] == "10:00" and r["soir_avant_min"] == -20.0
    assert r["plafond_chaud"] == 23.5 and r["periode"] == "froide"
    assert hass.states.get(HEURE_VIE).state == "08:15:00" and float(hass.states.get(SOIR).state) == -20.0
    assert hass.states.get(PERIODE).state == "froide" and float(hass.states.get(PLAFOND).state) == 23.5
    # Le pilotage utilise aussitôt les nouvelles valeurs, et l'écran de Configurer propose les mêmes.
    cfg = volets._configuration()
    assert cfg["heure_vie"] == "08:15" and cfg["periode"] == "froide" and cfg["plafond_chaud"] == 23.5 and cfg["soir_avant_min"] == -20.0
    flux = await hass.config_entries.options.async_init(entree.entry_id)
    suite = await hass.config_entries.options.async_configure(flux["flow_id"], {"next_step_id": "volets"})
    defauts = {str(c): c.default() for c in suite["data_schema"].schema if hasattr(c, "default") and callable(c.default)}
    assert defauts["periode"] == "froide" and defauts["plafond_chaud"] == 23.5 and defauts["heure_vie"] == "08:15"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reglages_sans_pilotage_choisi(hass, services_simules, covers):
    """Les réglages existent dès que la lecture des volets est active, même si « Piloter les volets » n'est pas coché."""
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"actif": False})
    assert hass.states.get(HEURE_VIE) is not None and hass.states.get(PERIODE) is not None
    await hass.services.async_call("select", "select_option", {"entity_id": PERIODE, "option": "auto"}, blocking=True)
    await hass.async_block_till_done()
    assert reglages(entree)["periode"] == "auto" and reglages(entree)["actif"] is False
    await hass.config_entries.async_unload(entree.entry_id)


async def test_aucune_entite_de_reglage_sans_lecture_des_volets(hass, services_simules, covers):
    from .conftest import creer_entree
    entree = creer_entree("dix_pieces", "actif")
    entree.add_to_hass(hass)
    options = dict(entree.options)
    options["options"] = dict(options.get("options") or {}, volets=False)
    hass.config_entries.async_update_entry(entree, options=options)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(HEURE_VIE) is None and hass.states.get(PERIODE) is None and hass.states.get(PLAFOND) is None
    await hass.config_entries.async_unload(entree.entry_id)


async def test_anciens_reglages_lus_ou_ignores_sans_erreur(hass, services_simules, covers):
    """Une configuration enregistrée avec l'ancien plafond d'hiver, la saison et les pièces qui suivent la maison démarre."""
    ancien = {"plafond_ete": 22.0, "plafond_hiver": 30.0, "saison": "ete", "suivent_maison": ["sejour"],
              "fonctions": {"suivent": True, "solaire": True}}
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages=ancien)
    r = reglages(entree)
    r.pop("plafond_chaud", None)
    r.pop("periode", None)
    assert hass.states.get(PERIODE).state in ("chaude", "auto")          # l'ancienne saison « ete » vaut période chaude
    volets.reglages = dict(r)
    assert volets.valeur_reglage("periode") == "chaude" and volets.valeur_reglage("plafond_chaud") == 22.5      # 22 réglé, Confort 20,5 + 2
    await volets.async_cycle()
    assert volets.publication["periode"] == "chaude" and "plafond_hiver" not in volets._configuration()
    # Une écriture depuis le panneau remplace les anciens noms.
    await hass.services.async_call("select", "select_option", {"entity_id": PERIODE, "option": "auto"}, blocking=True)
    assert "saison" not in reglages(entree) and reglages(entree)["periode"] == "auto"
    await hass.config_entries.async_unload(entree.entry_id)


async def poser_confort(hass, moteur, valeur):
    """Change la consigne Confort comme le ferait la personne (l'entité de l'intégration)."""
    moteur.ecrire_reglage("input_number.chauffage_confort", str(valeur))
    await hass.async_block_till_done()


async def test_activation_suit_confort(hass, services_simules, covers):
    """Confort 20,5 : 22,5 ; Confort 21,5 : la valeur réglée monte à 23,5 ; Confort 19 : elle reste 23,5 ; saisie 21 refusée."""
    from homeassistant.exceptions import ServiceValidationError
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"plafond_chaud": 22.5})
    await poser_confort(hass, moteur, 20.5)
    assert float(hass.states.get(PLAFOND).state) == 22.5 and reglages(entree)["plafond_chaud"] == 22.5
    assert hass.states.get(PLAFOND).attributes["min"] == 22.5
    await poser_confort(hass, moteur, 21.5)
    assert reglages(entree)["plafond_chaud"] == 23.5 and float(hass.states.get(PLAFOND).state) == 23.5
    assert hass.states.get(PLAFOND).attributes["min"] == 23.5
    assert entree.runtime_data is moteur and CLE_SANS_RECHARGEMENT not in hass.data          # aucun rechargement
    await poser_confort(hass, moteur, 19.0)
    assert reglages(entree)["plafond_chaud"] == 23.5 and float(hass.states.get(PLAFOND).state) == 23.5      # ne redescend pas
    assert hass.states.get(PLAFOND).attributes["min"] == 21.0
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value", {"entity_id": PLAFOND, "value": 20.5}, blocking=True)
    with pytest.raises(ServiceValidationError) as erreur:
        await volets.async_regler_valeur("plafond_chaud", 20.5)
    assert "au moins 21 °C" in str(erreur.value) and "2 °C au-dessus" in str(erreur.value)
    assert reglages(entree)["plafond_chaud"] == 23.5
    await hass.config_entries.async_unload(entree.entry_id)


async def test_valeur_basse_relevee_ecran_refuse(hass, services_simules, covers):
    """Une valeur réglée plus basse que Confort + 2 est relevée à l'usage ; l'écran Volets refuse une saisie trop basse."""
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"plafond_chaud": 21.0})
    await poser_confort(hass, moteur, 20.5)
    await hass.async_block_till_done()
    assert volets._configuration()["plafond_chaud"] >= 22.5 and volets.valeur_reglage("plafond_chaud") >= 22.5
    flux = await hass.config_entries.options.async_init(entree.entry_id)
    suite = await hass.config_entries.options.async_configure(flux["flow_id"], {"next_step_id": "volets"})
    assert suite["description_placeholders"]["minimum"] == "22,5"
    saisie = {c: d for c, d in ((str(k), k.default() if hasattr(k, "default") and callable(k.default) else None)
                                for k in suite["data_schema"].schema)}
    saisie = {c: v for c, v in saisie.items() if v is not None and not c.startswith("fonctions")}
    saisie["plafond_chaud"] = 21.0
    saisie["volets"] = list(reglages(entree)["volets"])
    retour = await hass.config_entries.options.async_configure(flux["flow_id"], saisie)
    assert retour["type"] == "form" and retour["errors"] == {"plafond_chaud": "volets_plafond_trop_bas"}
    await hass.config_entries.async_unload(entree.entry_id)


def previsions_journalieres(nombre_jours, maxi, mini):
    debut = dt.datetime(2043, 7, 15, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    return [{"datetime": (debut + dt.timedelta(days=i)).isoformat(), "temperature": maxi, "templow": mini}
            for i in range(nombre_jours)]


def brancher_meteo(hass, entite, journalieres):
    """Service de lecture de la météo : prévisions journalières données, rien d'autre ; renvoie la liste des appels."""
    appels = []

    async def lire(appel):
        appels.append(appel.data.get("type"))
        liste = journalieres if appel.data.get("type") == "daily" else []
        return {entite: {"forecast": liste}}
    hass.services.async_register("weather", "get_forecasts", lire, supports_response=SupportsResponse.ONLY)
    volets_a_relire(hass)
    return appels


def volets_a_relire(hass):
    """Le passage du démarrage a déjà tenté une lecture (réponse vide de la simulation) : la prochaine est permise tout de suite."""
    for entree in hass.config_entries.async_entries("chauffage_predictif"):
        entree.runtime_data.volets._prochaine_lecture_jour = None


@pytest.mark.parametrize("maxi, mini, attendu", [(27, 18, "chaude"), (27, 12, "froide"), (31, 10, "chaude"), (22, 10, "froide")])
async def test_periode_choisie_par_les_previsions_journalieres(hass, services_simules, covers, maxi, mini, attendu):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"periode": "auto"})
    appels = brancher_meteo(hass, entree.options["meteo"]["previsions"], previsions_journalieres(3, maxi, mini))
    await volets.async_cycle()
    assert appels.count("daily") == 1
    assert volets.publication["periode"] == attendu, volets.publication["periode_raison"]
    attributs = hass.states.get(CAPTEUR).attributes
    assert attributs["periode"] == attendu and attributs["periode_raison"] and attributs["periode_choisie"] == "auto"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_previsions_relues_toutes_les_3_h(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"periode": "auto"})
    appels = brancher_meteo(hass, entree.options["meteo"]["previsions"], previsions_journalieres(3, 27, 18))
    await volets.async_cycle()
    await volets.async_cycle()
    moteur.horloge = lambda: ete(9, 30)                       # 2 h 30 plus tard
    await volets.async_cycle()
    assert appels.count("daily") == 1
    moteur.horloge = lambda: ete(10, 5)                       # plus de 3 h après la lecture
    await volets.async_cycle()
    assert appels.count("daily") == 2
    await hass.config_entries.async_unload(entree.entry_id)


async def test_lecture_des_previsions_en_echec_nouvel_essai_plus_tard(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reglages={"periode": "auto"})
    appels = []

    async def echec(appel):
        appels.append(appel.data.get("type"))
        raise RuntimeError("météo indisponible")
    hass.services.async_register("weather", "get_forecasts", echec, supports_response=SupportsResponse.ONLY)
    volets_a_relire(hass)
    await volets.async_cycle()
    assert volets.publication["periode"] == "froide" and appels.count("daily") == 1        # sans prévisions : période froide
    moteur.horloge = lambda: ete(7, 10)
    await volets.async_cycle()
    assert appels.count("daily") == 1                                                       # pas avant 15 min
    moteur.horloge = lambda: ete(7, 20)
    await volets.async_cycle()
    assert appels.count("daily") == 2
    await hass.config_entries.async_unload(entree.entry_id)


async def test_cartes_du_panneau_reglages_horaires_periode(hass, services_simules, covers):
    from homeassistant.helpers.template import Template

    from custom_components.chauffage_predictif import tableau
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    moteur.aeration.choisir_saison("protection")              # en chauffage, la page ne montre que les horaires
    await volets.async_cycle()
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    vue = [v for v in (await panneau.async_load(False))["views"] if v["title"] == "Volets"][0]
    cartes = vue["cards"]
    titres = [c.get("title") for c in cartes]
    assert titres[1:4] == ["Réglages", "Horaires du jour", "Période en cours"]
    noms = [e["name"] for e in cartes[1]["entities"]]
    assert noms == ["Période", "Ouverture pièces de vie", "Ouverture chambres", "Fermer avant coucher (min)",
                    "Température maximale (°C)", "Pilotage réel des volets"]
    for ligne in cartes[1]["entities"]:
        assert hass.states.get(ligne["entity"]) is not None, ligne
    horaires = Template(cartes[2]["content"], hass).async_render()
    assert "Ouverture prévue aujourd'hui" in horaires and "Fermeture prévue ce soir" in horaires
    periode = Template(cartes[3]["content"], hass).async_render()
    assert "**Période chaude**" in periode and "Fermés pour le soleil :" in periode and "Maintenus fermés (absence, nuit, soir) :" in periode
    await hass.config_entries.async_unload(entree.entry_id)
