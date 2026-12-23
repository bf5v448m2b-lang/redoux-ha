"""Tests transverses : diagnostics par l'API REST (E1) et taille des attributs publiés avec 10 pièces (P12)."""
import json
import os
import sys

import pytest
from homeassistant.setup import async_setup_component

import rejouer_declencheurs as R

from custom_components.chauffage_predictif import transfert_memoire as tm
from custom_components.chauffage_predictif.diagnostics import MASQUE
from custom_components.chauffage_predictif.flux_options_memoire import remplacer_memoire

from .banc_monde import Banc
from .test_integration import installer

RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if os.path.join(RACINE, "suivi") not in sys.path:
    sys.path.insert(0, os.path.join(RACINE, "suivi"))
    sys.path.insert(0, os.path.join(RACINE, "outils"))

IEEE = ":".join(["00", "15", "8d", "00", "01", "23", "45", "67"])
TAILLE_MAX_ATTRIBUTS = 14000       # octets (P12)


async def _api_pret(hass):
    for composant in ("http", "api", "config", "diagnostics"):
        assert await async_setup_component(hass, composant, {})


async def _entree_avec_secrets(hass):
    """Entrée installée dont la configuration contient des données à masquer (IEEE, notifications, position)."""
    entree, moteur = await installer(hass)
    options = dict(entree.options)
    options["notifications"] = {"services": ["notify.mobile_app_telephone_de_jean"]}
    options["chaudiere"] = dict(options.get("chaudiere") or {}, minuterie_interne={"ieee": IEEE})
    hass.config_entries.async_update_entry(entree, options=options, data=dict(entree.data, latitude=33.333, longitude=12.345))
    await hass.async_block_till_done()
    return entree, hass.config_entries.async_get_entry(entree.entry_id).runtime_data


async def test_diagnostics_par_api_rest(hass, hass_client, services_simules):
    """E1 : téléchargement par l'API REST = 200, JSON, mémoire complète, masques ; réimporté = aller-retour identique."""
    await _api_pret(hass)
    entree, moteur = await _entree_avec_secrets(hass)
    client = await hass_client()
    rep = await client.get("/api/diagnostics/config_entry/" + entree.entry_id)
    assert rep.status == 200
    assert "json" in rep.headers["Content-Type"]
    texte = await rep.text()
    enveloppe = json.loads(texte)
    assert set(enveloppe) >= {"home_assistant", "integration_manifest", "data"}
    diag = enveloppe["data"]
    assert diag["format"] == "chauffage_predictif.diagnostic"
    # mémoire complète : tout ce que le moteur exporte (hors date d'enregistrement posée au téléchargement)
    attendue = moteur.exporter()
    memoire = diag["memoire"]
    assert memoire["cles"] and memoire["cles"].keys() == attendue["cles"].keys()
    assert memoire["reglages"].keys() == attendue["reglages"].keys()
    assert memoire["enregistre_le"]
    # masques : aucun secret nulle part dans le fichier
    assert IEEE not in texte and "mobile_app_telephone_de_jean" not in texte
    assert "33.333" not in texte and "12.345" not in texte
    assert MASQUE in json.dumps(diag["configuration"])
    # aller-retour : le fichier téléchargé, réimporté (enveloppe HA acceptée), remplace la mémoire à l'identique
    importee = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(texte)))
    assert importee == memoire
    await remplacer_memoire(hass, entree, importee)
    await hass.async_block_till_done()
    rep2 = await client.get("/api/diagnostics/config_entry/" + entree.entry_id)
    assert rep2.status == 200
    memoire2 = (await rep2.json())["data"]["memoire"]
    # mêmes états et mêmes réglages (seuls les états recalculés par le redémarrage du moteur peuvent bouger : on compare les clés
    # et les réglages, qui ne sont pas recalculés)
    assert memoire2["cles"].keys() == memoire["cles"].keys()
    assert memoire2["reglages"] == memoire["reglages"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_diagnostics_api_refuse_sans_droits(hass, hass_client_no_auth, services_simules):
    """Sans jeton, l'API de diagnostics n'est pas lisible (401)."""
    await _api_pret(hass)
    entree, _ = await installer(hass)
    client = await hass_client_no_auth()
    rep = await client.get("/api/diagnostics/config_entry/" + entree.entry_id)
    assert rep.status == 401
    await hass.config_entries.async_unload(entree.entry_id)


async def test_volet_claude_lit_la_vraie_api(hass, hass_client, hass_access_token, services_simules):
    """`suivi/contexte.py` : liste des entrées puis diagnostic (clé `data`) lus contre la vraie API de HA de test."""
    import contexte
    import ha_api
    await _api_pret(hass)
    entree, moteur = await _entree_avec_secrets(hass)
    client = await hass_client()
    port = client.server.port
    ha = ha_api.ClientHA("http://127.0.0.1:%d" % port, hass_access_token, delai=20)
    # le client est synchrone : exécuté hors de la boucle, qui sert la requête
    entrees = await hass.async_add_executor_job(ha.get, "/api/config/config_entries/entry?domain=chauffage_predictif")
    assert isinstance(entrees, list) and entrees[0]["entry_id"] == entree.entry_id
    brut = await hass.async_add_executor_job(contexte.diagnostic_depuis_ha, ha)
    assert brut["data"]["format"] == "chauffage_predictif.diagnostic"
    fiche_brute = contexte.fiche_brute_depuis_diagnostic(brut)
    assert fiche_brute["notifications"]["services"] == []          # service masqué : liste vide, pas la valeur masquée
    assert fiche_brute["chaudiere"]["minuterie_interne"]["ieee"] == "masque"
    fiche = await hass.async_add_executor_job(lambda: contexte.charger_fiche(client=ha))
    assert sorted(fiche["pieces"]) == sorted(entree.runtime_data.contexte.pyscript.config["chauffage"]["pieces"])
    await hass.config_entries.async_unload(entree.entry_id)


async def test_volet_claude_integration_absente(hass, hass_client, hass_access_token):
    """Sans l'intégration, le volet Claude répond par une erreur claire (pas d'exception brute)."""
    import contexte
    import ha_api
    await _api_pret(hass)
    client = await hass_client()
    ha = ha_api.ClientHA("http://127.0.0.1:%d" % client.server.port, hass_access_token, delai=20)
    with pytest.raises(contexte.ErreurSuivi):
        await hass.async_add_executor_job(contexte.diagnostic_depuis_ha, ha)


def _taille_json(valeur):
    return len(json.dumps(valeur, default=str, ensure_ascii=False).encode("utf-8"))


def _attributs_gardes(attributs):
    """Attributs que l'historique de HA enregistre : tous, sauf ceux que le capteur déclare non enregistrés (P12)."""
    from custom_components.chauffage_predictif.sensor import CapteurChauffage
    return {k: v for k, v in attributs.items() if k not in CapteurChauffage._unrecorded_attributes}


async def test_taille_attributs_dix_pieces(hass, freezer, hass_storage):
    """P12 : fiche de 10 pièces (2 têtes chacune, une en rôle consigne), 24 h de rejeu : attributs du régulateur enregistrés par l'historique ≤ 14 000 o."""
    heures = int(os.environ.get("LOT_T_HEURES", "24"))      # 24 h par défaut (spécification) ; réduit pour une mise au point
    async with Banc(hass, freezer, hass_storage, "dix_pieces", "actif", "on", heures) as banc:
        assert len(banc.moteur.contexte.pyscript.config["chauffage"]["pieces"]) == 10
        maxi = 0
        gros = {}
        s = 0
        while s < heures * 3600 - R.PAS_S:
            s = min(s + 3600, heures * 3600 - R.PAS_S)
            await banc.avancer_jusqu(s)
            gardes = _attributs_gardes(dict(hass.states.get("sensor.chauffage_predictif_etat").attributes))
            taille = _taille_json(gardes)
            if taille > maxi:
                maxi = taille
                gros = gardes
        assert banc.moteur.erreurs.total == 0, banc.moteur.erreurs.liste()
        etat = hass.states.get("sensor.chauffage_predictif_etat")
        assert etat is not None and len(etat.attributes) > 5
        assert "zones" in etat.attributes and "zones_resume" in etat.attributes     # l'état garde tout ; l'historique le résumé
        print("taille max des attributs publiés : %d octets" % maxi)
        detail = sorted([(_taille_json(gros[k]), k) for k in gros], reverse=True)[:6]
        assert maxi <= TAILLE_MAX_ATTRIBUTS, "attributs trop gros : %d octets (plus gros : %s)" % (maxi, detail)
        await hass.config_entries.async_unload(banc.entree.entry_id)
