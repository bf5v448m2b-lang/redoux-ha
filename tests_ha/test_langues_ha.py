"""Home Assistant dans une autre langue : assistant, page, entités, messages et calendrier traduits ; le moteur, lui, décide pareil."""
import datetime as dt
import re

import pytest
from homeassistant.components import persistent_notification
from homeassistant.helpers import device_registry as dr, entity_registry as er, translation
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from custom_components.chauffage_predictif import descriptions, langues, messages_ha, programme, tableau
from custom_components.chauffage_predictif import grille as gr
from custom_components.chauffage_predictif.const import DOMAIN

from .test_programme import _installer_deux_calendriers, installer, stockage_en_memoire  # noqa: F401

NOMS = {"en": "Warm Spell", "de": "Tauwetter", "nl": "Dooi", "it": "Disgelo", "es": "Veranillo", "pl": "Odwilż"}
FRANCAIS = re.compile(r"\b(volets?|pièces?|heures?|vous|aucune?|chauffe|réglages?|depuis|le|les|est|pas)\b", re.I)
AUSSI_ETRANGERS = {"it": {"le", "pas"}, "es": {"le", "pas"}, "de": {"pas"}, "nl": {"les", "pas"}, "pl": {"pas", "les"}, "en": set()}


def textes(noeud, champ=None):
    if isinstance(noeud, dict):
        return [t for c, v in noeud.items() if c != "textes" for t in textes(v, c)]
    if isinstance(noeud, list):
        return [t for v in noeud for t in textes(v, champ)]
    return [noeud] if champ in langues.CHAMPS_PAGE and isinstance(noeud, str) else []


def verifier(texte, langue, permis=()):
    """Aucun mot français hors des valeurs Jinja, des adresses et des noms donnés par la personne."""
    net = re.sub(r"\{[{%].*?[}%]\}|\]\([^)]*\)", " ", texte, flags=re.S)
    for nom in permis:
        net = net.replace(nom, " ").replace(nom.lower(), " ").replace(nom.capitalize(), " ")
    restes = [m.group(0) for m in FRANCAIS.finditer(net) if m.group(0).lower() not in AUSSI_ETRANGERS[langue]]
    assert not restes, (langue, restes, net[:400])


@pytest.mark.parametrize("langue", NOMS)
async def test_page_et_entites(hass, langue):
    hass.config.language = langue
    entree = await installer(hass)
    page = tableau.traduite(tableau.configuration_depuis_entree(entree, entree.runtime_data), langues.de(hass, DOMAIN))
    assert page["title"] == NOMS[langue]
    pieces = [s.title for s in entree.subentries.values()]
    for t in textes(page):
        verifier(t, langue, pieces)
    cartes = [c for v in page["views"] for c in v.get("cards") or [] if c.get("textes")]
    assert cartes and all([fr != t or langue == "en" for c in cartes for fr, t in c["textes"].items() if " " in fr])
    appareils = [d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entree.entry_id) if d.name == NOMS[langue]]
    assert len(appareils) == 1 and "prédictif" not in appareils[0].model
    for e in er.async_get(hass).entities.values():
        if e.platform == DOMAIN and e.original_name:
            verifier(e.original_name, langue, pieces)


async def test_ni_code_ni_mot_oublie(hass):
    """Relevés sur un téléphone en anglais : « Garde-fou », « suspendus », « 9 j », « CIBLE_ATTEINTE », « Hors-gel »."""
    hass.config.language = "en"
    entree = await installer(hass)
    page = textes(tableau.traduite(tableau.configuration_depuis_entree(entree, entree.runtime_data), langues.de(hass, DOMAIN)))
    assert "Safeguard" in page and "Frost protection" in page
    assert not [t for t in page if "Garde-fou" in t or "Hors-gel" in t or "“Confort”" in t]
    assert hass.states.get("sensor.chauffage_predictif_modele_dalle").attributes["unit_of_measurement"] == "d"
    codes = [d for d in descriptions.descriptions_principales() + descriptions.descriptions_piece("sejour", "x") if d["code_etat"]]
    assert {d["cle_trad"] for d in codes} == {"source_planning", "source_exterieure", "garde_fou", "essais_etat", "etat_piece"}
    connus = {code.lower() for code, _phrase in tableau.PHRASES_ETAT} | {"inconnu"}
    for langue in ("fr", *NOMS):
        noms = await translation.async_get_translations(hass, langue, "entity", [DOMAIN])
        debut = "component.%s.entity.sensor." % DOMAIN
        for d in codes:
            assert [c for c in noms if c.startswith(debut + d["cle_trad"] + ".state.")], (langue, d["cle_trad"])
        assert {c.rsplit(".", 1)[1] for c in noms if c.startswith(debut + "etat_piece.state.")} == connus
        etat = hass.states.get("sensor.chauffage_predictif_garde_fou").state
        assert debut + "garde_fou.state." + etat in noms


async def test_le_calendrier_parle_allemand(hass, freezer):
    """Le programme s'écrit « Z1 - Komfort », l'absence se note « Z1 - Abwesend » : le moteur les comprend."""
    freezer.move_to("2043-12-14 10:00:00+00:00")
    hass.config.language = "de"
    entree, principal = await _installer_deux_calendriers(hass)
    moteur = entree.runtime_data

    def local(h):
        return dt.datetime(2043, 12, 14, h).astimezone()
    evenements = programme.evenements_zone("Z1", gr.proposee(), local(0).date(), "de")
    assert {e["summary"] for e in evenements} == {"Z1 - Komfort", "Z1 - Eco"}
    prog = programme._objet_calendrier(hass, (entree.options["calendrier"])["programme"])
    perso = programme._objet_calendrier(hass, principal)
    await prog.async_create_event(dtstart=local(8), dtend=local(20), summary="Z1 - Komfort")
    await perso.async_create_event(dtstart=local(12), dtend=local(14), summary="Z1 - Abwesend")

    async def mode():
        await moteur.executer_service("chauffage_calendar_test", {})
        assert await moteur.async_attendre_repos()
        freezer.tick(2)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        return hass.states.get("sensor.chauffage_predictif_z1_mode").state

    freezer.move_to("2043-12-14 10:30:00+00:00")
    assert await mode() == "confort"
    freezer.move_to("2043-12-14 12:30:00+00:00")
    assert await mode() == "absent"
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()


async def test_message_du_moteur_traduit(hass):
    hass.config.language = "en"
    await installer(hass)
    donnees = {"title": "Chauffage - fenêtre", "message": "Fenêtre probablement ouverte : séjour (chute de 1.2 °C).", "data": {"tag": "x"}}
    traduits = messages_ha.traduits(hass, "notify", donnees)
    assert "séjour" in traduits["message"] and "1.2 °C" in traduits["message"] and traduits["data"] == {"tag": "x"}
    verifier(traduits["title"] + " " + traduits["message"], "en", ["séjour"])
    assert messages_ha.traduits(hass, "switch", donnees) is donnees
    messages_ha.afficher(hass, "Aucun ordre envoyé aujourd'hui.", "Redoux", "essai")
    affichee = persistent_notification._async_get_or_create_notifications(hass)["essai"]
    assert affichee["title"] == "Warm Spell" and "ordre" not in affichee["message"]


async def test_assistant_dans_une_autre_langue(hass):
    hass.config.language = "nl"
    async_mock_service(hass, "notify", "mobile_app_exemple")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["type"] in ("form", "menu")
    for texte in (r.get("description_placeholders") or {}).values():
        verifier(re.sub(r"\(.*?\)", "", str(texte)), "nl")
    schema = r.get("data_schema")
    assert schema is None or schema.schema is not None
