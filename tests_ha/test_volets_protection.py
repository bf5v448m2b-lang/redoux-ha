"""Protection solaire en période « Automatique » dans HA : prévisions horaires sans nébulosité, limite réglée, prévisions perdues, et
voisinage avec l'intégration « Protection thermique » (ordres partagés, soleil délégué)."""
import datetime as dt

from custom_components.chauffage_predictif import descriptions, volets_ha
from custom_components.chauffage_predictif.const import DOMAIN

from .test_volets_pilotage import CAPTEUR, CHAMBRE, SEJOUR, covers, ete, heure_figee, monter, poser_volets  # noqa: F401

COORDINATION = "volets_coordination"
PREVISIONS = descriptions.interne("weather_forecast")


def brancher(moteur, maxi=33.0, mini=20.0, temperature=24.0):
    """Le moteur connaît la température de chaque pièce et 60 h de prévisions sans nébulosité (comme Météo-France)."""
    debut = ete(6)
    liste = [{"datetime": (debut + dt.timedelta(hours=h)).isoformat(), "condition": "sunny",
              "temperature": maxi if 8 <= (debut + dt.timedelta(hours=h)).hour <= 19 else mini} for h in range(60)]
    pieces = {d["piece"]: {"temperature": temperature} for d in moteur.volets.declares.values()}
    original = moteur.attributs

    def attributs(nom):
        if nom == PREVISIONS:
            return {"forecast": liste}
        if nom == descriptions.interne("regulateur"):
            return {"zones": pieces, "temperature_exterieure": 24.0}
        return original(nom)
    moteur.attributs = attributs
    return liste


def cibles(appels):
    return [a.data["entity_id"] for a in appels]


async def test_automatique_ferme_selon_la_limite_reglee(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "auto", "plafond_chaud": 25.0})
    brancher(moteur)
    await volets.async_cycle()
    assert cibles(covers["close"]) == [SEJOUR] and covers["open"] == []
    attributs = hass.states.get(CAPTEUR).attributes
    assert attributs["periode"] == "chaude" and "limite de 25 °C" in attributs["periode_raison"].replace("\xa0", " ")
    assert "°C prévus" in volets.journal[-1]
    ordre = hass.data[COORDINATION]["ordres"][SEJOUR]
    assert ordre["etat"] == "closed" and ordre["par"] == DOMAIN and ordre["h"] == ete(7) and ordre["h"].tzinfo is not None
    await hass.config_entries.async_unload(entree.entry_id)


async def test_journee_douce_le_soleil_entre(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "auto", "plafond_chaud": 28.0})
    brancher(moteur, maxi=19.0, mini=12.0, temperature=20.0)
    await volets.async_cycle()
    assert covers["close"] == [] and volets.publication["periode"] == "froide"
    assert "aucune pièce ne dépassera" in volets.publication["periode_raison"]
    assert not hass.data[COORDINATION]["ordres"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_plan_en_erreur_ou_sans_previsions_ancienne_detection(hass, services_simules, covers, monkeypatch):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "auto"})
    brancher(moteur).clear()
    await volets.async_cycle()
    assert "indisponibles" in volets.publication["periode_raison"] and covers["close"] == []
    brancher(moteur)

    def panne(*_a):
        raise RuntimeError("panne")
    monkeypatch.setattr(volets_ha.protection_solaire, "calculer", panne)
    await volets.async_cycle()
    assert volets.publication["periode"] == "froide" and covers["close"] == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_soleil_laisse_a_l_autre_integration(hass, services_simules, covers):
    """En réel, elle seule protège ses volets ; en simulation, ou une fois retirée, Redoux protège comme avant."""
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "auto", "plafond_chaud": 25.0})
    brancher(moteur)
    soleil = {"par": "protection_thermique", "reel": True, "pilotes": [SEJOUR, CHAMBRE], "fermes": [SEJOUR]}
    hass.data.setdefault(COORDINATION, {"ordres": {}})["soleil"] = soleil
    await volets.async_cycle()
    assert covers["close"] == [] and covers["open"] == []
    assert "Protection thermique" in volets.publication["periode_raison"]
    poser_volets(hass, "closed")                                                     # un matin, volets fermés
    await hass.async_block_till_done(wait_background_tasks=True)                     # les passages déclenchés par ce changement
    volets.memoire = {"pilotage_reel": True}
    covers["open"].clear()
    await volets.async_cycle()
    assert cibles(covers["open"]) == [CHAMBRE]
    poser_volets(hass, "open")
    await hass.async_block_till_done(wait_background_tasks=True)
    volets.memoire = {"pilotage_reel": True}
    covers["close"].clear()
    soleil["reel"] = False
    await volets.async_cycle()
    assert cibles(covers["close"]) == [SEJOUR]
    await hass.config_entries.async_unload(entree.entry_id)
    assert hass.data[COORDINATION]["soleil"] is soleil                              # jamais retiré par Redoux


async def test_ordre_de_l_autre_integration_n_est_pas_un_geste(hass, services_simules, covers, freezer):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "froide"})
    await volets.async_cycle()
    hass.data[COORDINATION]["ordres"][SEJOUR] = {"h": ete(7, 1), "etat": "closed", "par": "protection_thermique"}
    moteur.horloge = lambda: ete(7, 2)
    freezer.move_to(ete(7, 2))                                                       # l'heure du changement compte
    hass.states.async_set(SEJOUR, "closed", {"current_position": 0})
    hass.states.async_set(CHAMBRE, "closed", {"current_position": 0})               # celui-ci, c'est la personne
    await hass.async_block_till_done(wait_background_tasks=True)
    assert list(volets.memoire["gestes"]) == [CHAMBRE]
    assert not volets.memoire["volets"][SEJOUR].get("manuel_depuis") and volets.memoire["volets"][CHAMBRE]["manuel_depuis"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_plan_impossible_une_seule_trace_et_ordre_efface(hass, services_simules, covers, caplog, monkeypatch):
    """Une donnée illisible ne remplit pas le journal ; un ordre qui n'est pas parti ne passe pas pour le nôtre."""
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True, reglages={"periode": "auto", "plafond_chaud": 25.0})
    brancher(moteur)
    from custom_components.chauffage_predictif import file_radio_ha, protection_solaire

    def casse(*_a):
        raise ValueError("pièce illisible")
    with monkeypatch.context() as m:
        m.setattr(protection_solaire, "calculer", casse)
        for _ in range(3):
            await volets.async_cycle()
    assert caplog.text.count("plan de protection solaire impossible") == 1

    async def refuse(*_a, **_k):
        raise RuntimeError("clé Zigbee absente")
    monkeypatch.setattr(file_radio_ha.obtenir(hass), "appeler", refuse)
    volets.memoire = {"pilotage_reel": True}
    await volets.async_cycle()
    assert "ordre au volet impossible" in caplog.text and hass.data[COORDINATION]["ordres"] == {}
    await hass.config_entries.async_unload(entree.entry_id)
