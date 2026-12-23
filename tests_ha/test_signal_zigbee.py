"""Suivi du signal Zigbee dans HA : capteurs de la fiche, capteurs de diagnostic de l'appareil (ZHA, Zigbee2MQTT), capteurs
désactivés signalés, relais et volets seulement s'ils ont un capteur de signal, onglet « Piles et signal »."""
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: F401

from custom_components.chauffage_predictif import tableau

from .test_fonctions import installer, vues

SIGNAL = "sensor.chauffage_predictif_signal_zigbee"


def appareil_avec_capteurs(hass, entree, nom, entite_principale, capteurs, desactives=()):
    """Appareil du registre qui porte l'entité principale et des capteurs de diagnostic : {suffixe: (classe ou None, valeur)}."""
    appareils = dr.async_get(hass)
    appareil = appareils.async_get_or_create(config_entry_id=entree.entry_id, identifiers={("zha", nom)}, name=nom)
    registre = er.async_get(hass)
    domaine, reste = entite_principale.split(".", 1)
    registre.async_get_or_create(domaine, "zha", nom + "_principale", suggested_object_id=reste, device_id=appareil.id,
                                 config_entry=entree)
    for suffixe, (classe, valeur) in capteurs.items():
        ligne = registre.async_get_or_create("sensor", "zha", nom + "_" + suffixe, suggested_object_id="%s_%s" % (nom, suffixe),
                                             device_id=appareil.id, original_device_class=classe, config_entry=entree,
                                             disabled_by=er.RegistryEntryDisabler.USER if suffixe in desactives else None)
        if suffixe not in desactives and valeur is not None:
            hass.states.async_set(ligne.entity_id, str(valeur), {"device_class": classe} if classe else {})
    return appareil


async def test_signal_des_capteurs_de_la_fiche(hass, services_simules):
    """La fiche déclare le RSSI et le LQI du thermomètre du séjour et du thermomètre extérieur."""
    hass.states.async_set("sensor.test_sejour_rssi", "-72", {"device_class": "signal_strength"})
    hass.states.async_set("sensor.test_sejour_lqi", "130")
    hass.states.async_set("sensor.test_exterieur_rssi", "-88", {"device_class": "signal_strength"})
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    signal = entree.runtime_data.signal
    assert signal.actif
    signal.rafraichir()
    await hass.async_block_till_done()
    par_nom = {a["nom"]: a for a in signal.appareils}
    exterieur = par_nom["Thermomètre extérieur"]
    assert exterieur["libelle"] == "Très faible" and exterieur["valeur"] == "−88 dBm"
    sejour = [a for a in signal.appareils if a["cle"] == "thermometre_sejour"][0]
    assert sejour["libelle"] == "Correct" and sejour["valeur"] == "−72 dBm" and sejour["mesure_il_y_a_min"] in (0, 1)
    assert signal.appareils[0]["niveau"] >= signal.appareils[1]["niveau"] if signal.appareils[1]["niveau"] is not None else True
    assert signal.appareils[0]["cle"] == "thermometre_exterieur"                   # le plus faible en premier
    etat = hass.states.get(SIGNAL)
    assert int(etat.state) == signal.nombre_faibles >= 1
    assert any("Très faible : Thermomètre extérieur (−88 dBm)" in ligne for ligne in etat.attributes["lignes"])
    assert "signal faible" in etat.attributes["resume"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_signal_lqi_seul_et_capteurs_de_diagnostic_de_l_appareil(hass, services_simules):
    """Un relais Zigbee2MQTT n'a que « linkquality » ; un volet ZHA a un RSSI ; un volet sans capteur n'est pas listé."""
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    appareil_avec_capteurs(hass, entree, "relais_chaudiere", "switch.test_chaudiere", {"linkquality": (None, 35)})
    appareil_avec_capteurs(hass, entree, "volet_sejour", "cover.test_sejour_1", {"rssi": ("signal_strength", -60)})
    signal = entree.runtime_data.signal
    signal.rafraichir()
    cles = {a["cle"]: a for a in signal.appareils}
    assert cles["relais_chaudiere"]["libelle"] == "Très faible" and "qualité 35 sur 255" in cles["relais_chaudiere"]["valeur"]
    assert cles["volet_test_sejour_1"]["libelle"] == "Bon"
    assert "volet_test_cuisine_1" not in cles                      # aucun capteur de signal : pas forcément un appareil Zigbee
    await hass.config_entries.async_unload(entree.entry_id)


async def test_capteur_de_signal_desactive_n_est_pas_liste(hass, services_simules):
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    appareil_avec_capteurs(hass, entree, "volet_cuisine", "cover.test_cuisine_1", {"rssi": ("signal_strength", None)},
                           desactives=("rssi",))
    signal = entree.runtime_data.signal
    signal.rafraichir()
    assert "volet_test_cuisine_1" not in {a["cle"] for a in signal.appareils}
    await hass.config_entries.async_unload(entree.entry_id)


async def test_seuls_les_appareils_suivis_sont_listes(hass, services_simules):
    hass.states.async_set("sensor.test_sejour_rssi", "-72", {"device_class": "signal_strength"})
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    signal = entree.runtime_data.signal
    signal.rafraichir()
    assert [a["cle"] for a in signal.appareils] == ["thermometre_sejour"]
    assert len(signal.lignes) == 1 and "non suivi" not in signal.lignes[0] and "activez" not in signal.lignes[0]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_aucun_signal_suivi_dit_comment_activer_les_capteurs(hass, services_simules):
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    signal = entree.runtime_data.signal
    signal.rafraichir()
    assert signal.appareils == [] and signal.lignes == []
    assert "activez les capteurs de signal dans Home Assistant" in signal.resume
    await hass.config_entries.async_unload(entree.entry_id)


async def test_valeur_indisponible_et_moyennes_du_jour(hass, services_simules):
    hass.states.async_set("sensor.test_sejour_rssi", "unavailable")
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    signal = entree.runtime_data.signal
    signal.rafraichir()
    assert "thermometre_sejour" not in {a["cle"] for a in signal.appareils}
    hass.states.async_set("sensor.test_sejour_rssi", "-70")
    signal.rafraichir()
    signal.rafraichir()
    jour = list(signal.jours["thermometre_sejour"])[0]
    assert signal.jours["thermometre_sejour"][jour] == [-140.0, 2]           # deux mesures du jour, moyenne gardée pour la tendance
    await hass.config_entries.async_unload(entree.entry_id)


async def test_suivi_du_signal_avec_le_suivi_des_piles_et_onglet(hass, services_simules):
    entree = await installer(hass, "dix_pieces", options={"piles": False})
    assert not entree.runtime_data.signal.actif and hass.states.get(SIGNAL) is None
    assert "Piles et signal" not in await vues(hass)
    await hass.config_entries.async_unload(entree.entry_id)
    from homeassistant.core import HomeAssistant  # noqa: F401
    entree = await installer(hass, "dix_pieces", options={"piles": True})
    assert entree.runtime_data.signal.actif and hass.states.get(SIGNAL) is not None
    titres = await vues(hass)
    assert "Piles et signal" in titres and "Piles" not in titres
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    vue = [v for v in (await panneau.async_load(False))["views"] if v["title"] == "Piles et signal"][0]
    assert vue["icon"] == "mdi:battery-charging-wireless" and vue["path"] == "piles"
    assert vue["cards"][0]["title"].startswith("Signal Zigbee") and "USB 3" in vue["cards"][0]["content"]
    assert SIGNAL.split(".", 1)[1] in vue["cards"][1]["content"]
    from homeassistant.helpers.template import Template
    avant = Template(vue["cards"][1]["content"], hass).async_render()
    assert "Les mesures de signal s'affichent" not in avant                # le capteur publie déjà ses lignes
    hass.states.async_set("sensor.test_exterieur_rssi", "-80", {"device_class": "signal_strength"})
    entree.runtime_data.signal.rafraichir()
    await hass.async_block_till_done()
    rendu = Template(vue["cards"][1]["content"], hass).async_render()
    assert "- 🟠 Faible : Thermomètre extérieur (\u221280 dBm), mesure " in rendu and "tendance : pas encore assez de jours" in rendu
    assert "non suivi" not in rendu
    await hass.config_entries.async_unload(entree.entry_id)
