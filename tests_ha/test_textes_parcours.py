"""Textes : parcours complet de l'assistant (plancher, radiateurs à eau, électrique), des 6 onglets du panneau, de Configurer et
des réparations possibles. Aucun mot de technicien, aucun « None », aucune accolade restante ; en électrique, aucun mot de l'eau
(voir aussi `test_coherence_electrique.py`). Écran des volets : règles remplies plus une vide, rien n'est effacé."""
import json
import re

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.chauffage_predictif import flux_options_volets, tableau
from custom_components.chauffage_predictif.const import DOMAIN  # noqa: F401

from .test_coherence_electrique import EXEMPTES, FR, fautes_de, parcourir_assistant, textes_ecran, toutes_les_chaines
from .test_fonctions import installer as installer_eau
from .test_radiateurs_electriques import installer as installer_elec

INTERDITS_V = re.compile(r"\bmoteur\b|régulateur|tableau de bord|\bvue\b|source du planning|cycle du régulateur|\bNone\b", re.I)
BRUT = re.compile(r"[{}]")


def propres(texte, nom):
    """Fautes de vocabulaire, de « None » et d'accolades dans un texte affiché."""
    res = ["%s : %s" % (nom, m.group(0)) for m in INTERDITS_V.finditer(texte)]
    res += ["%s : accolade %s" % (nom, texte[max(0, m.start() - 20):m.end() + 20]) for m in BRUT.finditer(texte)]
    return res


@pytest.mark.parametrize("type_chauffage", ["plancher", "radiateurs", "electrique"])
async def test_parcours_assistant_complet(hass, services_simules, type_chauffage):
    ecrans, _r = await parcourir_assistant(hass, type_chauffage)
    fautes = []
    for nom, texte in ecrans.items():
        if nom == "fin":
            continue                  # description_placeholders bruts (dictionnaire), pas un texte affiché
        texte = re.sub(r"\{(numero|total)\}", "1", texte)             # numéros du titre « Pièce {numero} sur {total} »
        fautes += propres(texte.replace("'<", "<").replace(">'", ">"), nom)
        if type_chauffage == "electrique" and nom not in EXEMPTES:
            fautes += fautes_de(texte, nom)
    assert fautes == []
    assert "rôle" not in ecrans.get("constat", "").lower()
    # Une seule page pour le calendrier : image de la semaine, phrase, bloc replié, choix.
    assert "calendrier" not in ecrans and "calendrier_choix" in ecrans
    assert "semaine" in ecrans["calendrier_choix"] and "dans la grille" in ecrans["calendrier_choix"]
    assert "Le titre" in ecrans["calendrier_choix"]


async def test_onglets_et_configurer_eau(hass, services_simules):
    entree = await installer_eau(hass, options={"gaz": {}, "piles": True, "essais": True})
    await verifier_panneau_et_configurer(hass, entree, "eau")


async def test_onglets_et_configurer_electrique(hass, services_simules):
    entree, _appels = await installer_elec(hass, services_simules, mode="actif")
    await verifier_panneau_et_configurer(hass, entree, "electrique")


async def verifier_panneau_et_configurer(hass, entree, type_):
    conf = tableau.configuration_depuis_entree(entree, entree.runtime_data)
    assert len(conf["views"]) >= 6
    fautes = []
    for vue in conf["views"]:
        for texte in toutes_les_chaines(vue):
            if "{%" in texte or "{{" in texte:
                continue
            fautes += propres(texte, "onglet " + vue["title"])
            if type_ == "electrique":
                fautes += fautes_de(texte, "onglet " + vue["title"])
    assert fautes == []
    section = FR["options"]["step"]
    for nom in ("constat", "chaudiere", "tetes", "meteo", "calendrier", "options", "avance", "mode", "mise_en_service",
                "volets", "memoire", "essai_tetes", "essai_radiateurs"):
        r = await hass.config_entries.options.async_init(entree.entry_id)
        if nom not in r.get("menu_options", []):
            continue
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": nom})
        if r["type"] is FlowResultType.ABORT:
            fautes += propres(FR["options"]["abort"].get(r["reason"], ""), "abort " + r["reason"])
        elif r["type"] is FlowResultType.FORM:
            texte = textes_ecran(section, r).replace("'<", "<").replace(">'", ">")
            for k, v in (r.get("description_placeholders") or {}).items():
                texte = texte.replace("{" + k + "}", str(v))              # marqueurs du titre aussi
            fautes += propres(texte, "Configurer " + r["step_id"])
            if type_ == "electrique":
                fautes += fautes_de(texte, "Configurer " + r["step_id"])
            hass.config_entries.options.async_abort(r["flow_id"])
    assert fautes == []
    await hass.config_entries.async_unload(entree.entry_id)


def test_reparations_possibles():
    fautes = []
    for cle, corps in FR["issues"].items():
        fautes += propres(re.sub(r"\{[a-z_]+\}", "", "\n".join(toutes_les_chaines(corps))), "réparation " + cle)
    assert fautes == []
    for cle in ("verrou_securite", "apprentissage_en_pause"):
        assert "→" not in json.dumps(FR["issues"][cle], ensure_ascii=False)
    assert "→" not in json.dumps(FR["issues"], ensure_ascii=False)


# ------------------------------------------------------------------ écran des volets : règles remplies plus une vide

DECLARES = {"cover.a": {"nom_piece": "Séjour", "piece": "sejour"}, "cover.b": {"nom_piece": "Chambre", "piece": "chambre"}}
LIBELLES = {"cover.a": "A (Séjour)", "cover.b": "B (Chambre)"}
PIECES = [("sejour", "Séjour"), ("chambre", "Chambre")]


def sections_montrees(actuel):
    schema = flux_options_volets.construire_schema(DECLARES, LIBELLES, PIECES, actuel)
    return [str(c) for c in schema.schema if str(c).startswith("chaine_matin_")]


def regle(i):
    return {"declencheurs": ["cover.a"], "cibles": ["cover.b"], "debut": "07:0%d" % i, "fin": "10:00", "jours": ["mon"]}


def test_volets_regles_remplies_plus_une_vide():
    assert sections_montrees({}) == ["chaine_matin_1"]
    assert sections_montrees({"chaine_matin": [regle(1)]}) == ["chaine_matin_1", "chaine_matin_2"]
    assert len(sections_montrees({"chaine_matin": [regle(1), regle(2)]})) == 3
    assert len(sections_montrees({"chaine_matin": [regle(1), regle(2), regle(3)]})) == 4
    assert len(sections_montrees({"chaine_matin": [regle(1), regle(2), regle(3), regle(4)]})) == 4


def test_volets_regle_non_montree_jamais_effacee():
    actuel = {"chaine_matin": [regle(1), regle(2), regle(3)]}
    saisie = {"actif": True, "chaine_matin_1": {"declencheurs": ["cover.a"], "cibles": ["cover.b"], "debut": "08:00", "fin": "10:00"}}
    res = flux_options_volets.reglages_depuis_saisie(saisie, DECLARES, PIECES, actuel)
    assert [r["debut"] for r in res["chaine_matin"]] == ["08:00", "07:02", "07:03"]
    # Une section montrée puis vidée par la personne : sa règle disparaît, c'est voulu.
    saisie = {"actif": True, "chaine_matin_1": {"debut": "07:00", "fin": "10:00"}, "chaine_matin_2": regle(2), "chaine_matin_3": regle(3)}
    res = flux_options_volets.reglages_depuis_saisie(saisie, DECLARES, PIECES, actuel)
    assert [r["debut"] for r in res["chaine_matin"]] == ["07:02", "07:03"]
