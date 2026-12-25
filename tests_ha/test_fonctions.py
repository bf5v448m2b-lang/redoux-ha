"""Fonctions facultatives du panneau : services `fonctions_lire` et `fonction_regler`, refus clairs, options écrites,
rechargement de l'entrée, onglets du tableau de bord présents ou absents, mémoire apprise gardée."""
import datetime as dt

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError

from custom_components.chauffage_predictif import tableau
from custom_components.chauffage_predictif.const import CLE_CHANGEMENT_FONCTION, DOMAIN

from .conftest import creer_entree
from .test_radiateurs_electriques import entree_electrique, monter_relais

NOM_CONFORT = "input_number.chauffage_confort"
GAZPAR = "sensor.gazpar_compteur"
DEHORS = "sensor.jardin_temperature"


async def installer(hass, nom_fiche="mixte_relais", mode="observation", options=None, etats=True):
    """Entrée installée ; `options` : correctifs de la section `options` posés avant le démarrage."""
    if etats:
        hass.states.async_set(GAZPAR, "12.5", {"friendly_name": "Gazpar de la maison", "device_class": "energy", "daily": [1, 2]})
        hass.states.async_set(DEHORS, "8.0", {"friendly_name": "Thermomètre du jardin", "device_class": "temperature"})
        hass.states.async_set("sensor.test_sejour_temperature", "19.0", {"device_class": "temperature"})
    entree = creer_entree(nom_fiche, mode)
    entree.add_to_hass(hass)
    if options:
        sections = dict(entree.options.get("options") or {})
        sections.update(options)
        hass.config_entries.async_update_entry(entree, options={**entree.options, "options": sections})
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    await entree.runtime_data.async_attendre_repos()
    return entree


async def appeler(hass, service, donnees=None):
    return await hass.services.async_call(DOMAIN, service, donnees or {}, blocking=True, return_response=True)


async def regler(hass, cle, active, reglages=None):
    donnees = {"cle": cle, "active": active}
    if reglages is not None:
        donnees["reglages"] = reglages
    return await appeler(hass, "fonction_regler", donnees)


async def recharger_fini(hass, entree):
    """Attend la fin du rechargement lancé par le changement d'options."""
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED
    await entree.runtime_data.async_attendre_repos()


async def vues(hass):
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    return [v["title"] for v in (await panneau.async_load(False))["views"]]


def une_fonction(lecture, cle):
    return [f for f in lecture["fonctions"] if f["cle"] == cle][0]


# ------------------------------------------------------------------------------------------------ lecture
async def test_lire_les_fonctions_chauffage_a_eau(hass, services_simules):
    entree = await installer(hass)
    lecture = await appeler(hass, "fonctions_lire")
    assert lecture["type_chauffage"] == "plancher" and lecture["rechargement"] is False
    assert [f["cle"] for f in lecture["fonctions"]] == [        # pas de délestage sans radiateur électrique
        "gaz", "volets", "presence", "humidite", "piles", "essais", "exterieur", "notifications"]
    for f in lecture["fonctions"]:
        assert f["titre"] and f["phrase"] and f["prerequis"] and f["etat_prerequis"]
        texte = " ".join([f["titre"], f["phrase"], f["prerequis"]] + f["etat_prerequis"] + [c["nom"] for c in f["choix"]])
        assert "sensor." not in texte and "notify." not in texte and "cover." not in texte      # noms d'usage seulement
    gaz = une_fonction(lecture, "gaz")
    assert gaz["choix"] == [{"valeur": GAZPAR, "nom": "Gazpar de la maison"}] and gaz["etat_prerequis"][0].startswith("✓")
    assert gaz["active"] is False and gaz["onglet"] == "gaz" and gaz["onglet_titre"] == "Gaz"
    assert une_fonction(lecture, "volets")["etat_prerequis"][0].startswith("✗")        # aucune fenêtre avec un volet
    assert une_fonction(lecture, "humidite")["etat_prerequis"][0].startswith("✗")
    assert une_fonction(lecture, "essais")["active"] is True
    exterieur = [c["valeur"] for c in une_fonction(lecture, "exterieur")["choix"]]
    assert DEHORS in exterieur and "sensor.test_sejour_temperature" not in exterieur    # pas la sonde d'une pièce
    notif = une_fonction(lecture, "notifications")["choix"]
    assert notif == [{"valeur": "notify.mobile_app_test", "nom": "Application mobile : test"}]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_lire_electrique_sans_gaz(hass, services_simules):
    entree = entree_electrique("observation")
    entree.add_to_hass(hass)
    monter_relais(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    lecture = await appeler(hass, "fonctions_lire")
    assert lecture["type_chauffage"] == "electrique"
    assert [f["cle"] for f in lecture["fonctions"]] == [
        "delestage", "volets", "presence", "humidite", "piles", "essais", "exterieur", "notifications"]
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True, {"prix_kwh": 0.1})
    assert err.value.translation_key == "fonction_indisponible"
    assert "gaz" not in (entree.options.get("options") or {})
    assert "Gaz" not in await vues(hass)
    await hass.config_entries.async_unload(entree.entry_id)


# ------------------------------------------------------------------------------------------------ gaz
async def test_gaz_refus_puis_activation_puis_desactivation(hass, services_simules):
    entree = await installer(hass, etats=False)               # aucun capteur Gazpar
    options = dict(entree.options)
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True, {"prix_kwh": 0.1})
    assert err.value.translation_key == "fonction_gaz_sans_capteur"
    assert dict(entree.options) == options                    # rien n'a été écrit
    hass.states.async_set(GAZPAR, "1", {"friendly_name": "Gazpar", "device_class": "gas", "daily": []})
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True)
    assert err.value.translation_key == "fonction_gaz_prix"
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True, {"prix_kwh": 50})
    assert err.value.translation_key == "fonction_gaz_prix"
    assert "Gaz" not in await vues(hass)
    # Mémoire de l'utilisateur à garder au travers des rechargements.
    entree.runtime_data.ecrire_reglage(NOM_CONFORT, "21.0")
    moteur_avant = entree.runtime_data
    reponse = await regler(hass, "gaz", True, {"prix_kwh": 0.106})
    assert reponse == {"ok": True, "onglet": "gaz"}
    # Tant que l'entrée se recharge, la lecture le dit (la carte attend) ; une fois chargée, plus.
    try:
        assert (await appeler(hass, "fonctions_lire"))["rechargement"] is True
    except ServiceValidationError as err:                     # déchargée : la carte réessaie
        assert err.translation_key == "moteur_absent"
    assert entree.options["options"]["gaz"] == {"gazpar": GAZPAR, "prix_kwh": 0.106, "debut_journee_h": 6}
    await recharger_fini(hass, entree)
    assert entree.runtime_data is not moteur_avant
    lecture = await appeler(hass, "fonctions_lire")
    assert lecture["rechargement"] is False and une_fonction(lecture, "gaz")["active"] is True
    assert CLE_CHANGEMENT_FONCTION not in hass.data
    assert "Gaz" in await vues(hass)
    assert entree.runtime_data.valeur(NOM_CONFORT) == "21.0"                          # mémoire apprise et réglages gardés
    assert hass.states.get("sensor.chauffage_predictif_gaz_jour_kwh") is not None
    # Désactivation : seule l'option est retirée.
    cles_avant = set(entree.runtime_data.exporter()["cles"])
    reponse = await regler(hass, "gaz", False)
    assert reponse == {"ok": True, "onglet": None}
    await recharger_fini(hass, entree)
    assert "gaz" not in entree.options["options"] and entree.options["options"]["essais"] is True
    assert "Gaz" not in await vues(hass)
    assert entree.runtime_data.valeur(NOM_CONFORT) == "21.0"
    assert cles_avant <= set(entree.runtime_data.exporter()["cles"])                  # rien d'appris n'a été effacé
    assert (await regler(hass, "gaz", False)) == {"ok": True, "onglet": None}         # déjà désactivée : rien à faire
    await hass.async_block_till_done()
    assert CLE_CHANGEMENT_FONCTION not in hass.data
    await hass.config_entries.async_unload(entree.entry_id)


async def test_gaz_plusieurs_capteurs_il_faut_choisir(hass, services_simules):
    entree = await installer(hass)
    hass.states.async_set("sensor.gazpar_autre", "1", {"device_class": "energy", "daily": []})
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True, {"prix_kwh": 0.1})
    assert err.value.translation_key == "fonction_gaz_choix"
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "gaz", True, {"prix_kwh": 0.1, "gazpar": "sensor.inconnu"})
    assert err.value.translation_key == "fonction_gaz_choix"
    await regler(hass, "gaz", True, {"prix_kwh": "0.12", "gazpar": "sensor.gazpar_autre", "debut_journee_h": 7})
    await recharger_fini(hass, entree)
    assert entree.options["options"]["gaz"] == {"gazpar": "sensor.gazpar_autre", "prix_kwh": 0.12, "debut_journee_h": 7}
    await hass.config_entries.async_unload(entree.entry_id)


# ------------------------------------------------------------------------------------------------ volets, humidité
async def test_volets_sans_fenetre_declaree_refus(hass, services_simules):
    entree = await installer(hass)
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "volets", True)
    assert err.value.translation_key == "fonction_volets_sans_fenetre"
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "humidite", True)
    assert err.value.translation_key == "fonction_humidite_sans_capteur"
    assert not (entree.options.get("options") or {}).get("volets") and "Volets" not in await vues(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_volets_et_humidite_avec_leurs_onglets(hass, services_simules):
    entree = await installer(hass, "dix_pieces", options={"volets": False, "humidite": False})
    vues_avant = await vues(hass)
    assert "Volets" not in vues_avant and "Humidité" not in vues_avant
    lecture = await appeler(hass, "fonctions_lire")
    assert une_fonction(lecture, "volets")["etat_prerequis"][0].startswith("✓")
    assert une_fonction(lecture, "humidite")["etat_prerequis"][0].startswith("✓")
    assert (await regler(hass, "volets", True)) == {"ok": True, "onglet": "volets"}
    await recharger_fini(hass, entree)
    assert (await regler(hass, "humidite", True)) == {"ok": True, "onglet": None}          # l'humidité n'a pas d'onglet
    await recharger_fini(hass, entree)
    titres = await vues(hass)
    assert "Humidité" not in titres and titres.index("Volets") < titres.index("Fonctions") < titres.index("Aide")
    assert entree.options["options"]["volets"] is True and entree.options["options"]["humidite"] is True
    # Pilotage en cours : désactiver la lecture des volets arrête aussi leur pilotage (sans effacer ses réglages).
    options = dict(entree.options)
    options["volets_pilotage"] = {"actif": True, "volets": ["cover.test_sejour_1"], "heure_vie": "07:45"}
    hass.config_entries.async_update_entry(entree, options=options)
    await recharger_fini(hass, entree)
    assert entree.runtime_data.volets.actif is True
    await regler(hass, "volets", False)
    await recharger_fini(hass, entree)
    assert entree.options["volets_pilotage"]["actif"] is False and entree.options["volets_pilotage"]["heure_vie"] == "07:45"
    assert entree.runtime_data.volets.actif is False and "Volets" not in await vues(hass)
    await hass.config_entries.async_unload(entree.entry_id)


# ------------------------------------------------------------------------------------------------ piles, essais
async def test_piles_et_essais(hass, services_simules):
    entree = await installer(hass)
    titres0 = await vues(hass)
    assert "Piles et signal" not in titres0 and "Essais" in titres0                            # essais : coché dans la fiche, piles : non
    assert (await regler(hass, "piles", True)) == {"ok": True, "onglet": "piles"}
    await recharger_fini(hass, entree)
    titres = await vues(hass)
    assert "Piles et signal" in titres and "Essais" in titres and titres.index("Piles et signal") < titres.index("Essais")
    assert hass.states.get("switch.chauffage_predictif_essais") is not None
    assert (await regler(hass, "essais", False)) == {"ok": True, "onglet": None}
    await recharger_fini(hass, entree)
    assert "Essais" not in await vues(hass) and entree.options["options"]["essais"] is False
    assert hass.states.get("switch.chauffage_predictif_essais") is None
    assert (await regler(hass, "essais", True)) == {"ok": True, "onglet": "essais"}
    await recharger_fini(hass, entree)
    assert "Essais" in await vues(hass) and hass.states.get("switch.chauffage_predictif_essais") is not None
    await hass.config_entries.async_unload(entree.entry_id)


# ------------------------------------------------------------------------------------------------ extérieur, messages
async def test_thermometre_exterieur_et_notifications(hass, services_simules):
    entree = await installer(hass)
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "exterieur", True, {"sonde": "sensor.test_sejour_temperature"})
    assert err.value.translation_key == "fonction_exterieur_choix"
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "notifications", True, {"services": []})
    assert err.value.translation_key == "fonction_notifications_choix"
    assert (await regler(hass, "exterieur", True, {"sonde": DEHORS})) == {"ok": True, "onglet": None}
    await recharger_fini(hass, entree)
    assert entree.options["exterieur"]["sonde"] == DEHORS
    assert (await regler(hass, "notifications", True, {"services": ["notify.mobile_app_test"]})) == {"ok": True, "onglet": None}
    await recharger_fini(hass, entree)
    assert entree.options["notifications"] == {"services": ["notify.mobile_app_test"]}
    lecture = await appeler(hass, "fonctions_lire")
    assert une_fonction(lecture, "exterieur")["active"] and une_fonction(lecture, "notifications")["active"]
    assert une_fonction(lecture, "exterieur")["reglages"] == {"sonde": DEHORS}
    await regler(hass, "exterieur", False)
    await recharger_fini(hass, entree)
    await regler(hass, "notifications", False)
    await recharger_fini(hass, entree)
    assert "exterieur" not in entree.options and entree.options["notifications"] == {"services": []}
    await hass.config_entries.async_unload(entree.entry_id)


async def test_fonction_inconnue_refusee(hass, services_simules):
    entree = await installer(hass)
    with pytest.raises(ServiceValidationError) as err:
        await regler(hass, "teleportation", True)
    assert err.value.translation_key == "fonction_inconnue"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_marque_de_rechargement_expire(hass, services_simules):
    """Si le rechargement n'a pas lieu, la marque posée par le changement de fonction tombe seule après une minute."""
    entree = await installer(hass)
    from homeassistant.util import dt as dt_util
    hass.data[CLE_CHANGEMENT_FONCTION] = {"entry_id": entree.entry_id, "le": dt_util.utcnow()}
    assert (await appeler(hass, "fonctions_lire"))["rechargement"] is True
    hass.data[CLE_CHANGEMENT_FONCTION] = {"entry_id": entree.entry_id, "le": dt_util.utcnow() - dt.timedelta(seconds=120)}
    assert (await appeler(hass, "fonctions_lire"))["rechargement"] is False
    assert CLE_CHANGEMENT_FONCTION not in hass.data
    await hass.config_entries.async_unload(entree.entry_id)


async def test_entree_non_chargee_les_services_refusent(hass, services_simules):
    entree = await installer(hass)
    await hass.config_entries.async_unload(entree.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await appeler(hass, "fonctions_lire")
    assert err.value.translation_key == "moteur_absent"


async def test_changement_de_fonction_cree_une_notification(hass, services_simules):
    from homeassistant.components import persistent_notification
    from custom_components.chauffage_predictif import fonctions_ha
    entree = await installer(hass)
    reponse = await regler(hass, "piles", True)
    await recharger_fini(hass, entree)
    notifications = persistent_notification._async_get_or_create_notifications(hass)
    n = notifications[fonctions_ha.id_notification("piles")]
    assert n["title"] == "Redoux"
    assert n["message"] == fonctions_ha.texte_notification("piles", True, "piles") and "activé" in n["message"]
    assert n["message"].endswith("L'onglet Piles et signal est ajouté.")
    assert "sensor." not in n["message"]
    assert reponse["onglet"] == "piles"
    await regler(hass, "piles", False)
    await recharger_fini(hass, entree)
    n = persistent_notification._async_get_or_create_notifications(hass)[fonctions_ha.id_notification("piles")]
    assert n["message"].endswith("désactivé.") and "onglet" not in n["message"]
    assert len([k for k in persistent_notification._async_get_or_create_notifications(hass) if k.endswith("fonction_piles")]) == 1


def test_texte_de_la_notification():
    from custom_components.chauffage_predictif import fonctions, fonctions_ha
    titre = fonctions.titre("gaz")
    assert fonctions_ha.texte_notification("gaz", True, None) == "%s : activé." % titre
    assert fonctions_ha.texte_notification("gaz", False, None) == "%s : désactivé." % titre
    assert fonctions_ha.texte_notification("volets", True, "volets") == "%s : activé. L'onglet Volets est ajouté." % fonctions.titre("volets")
