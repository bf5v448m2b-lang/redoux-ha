"""Programme de la semaine dans HA : calendrier dédié, écriture sans doublon, garde-fou, modèle de zone, lecture des
deux calendriers par le moteur."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from custom_components.chauffage_predictif import grille as gr
from custom_components.chauffage_predictif import programme
from custom_components.chauffage_predictif.const import CLE_GRILLES, CLE_SANS_RECHARGEMENT, DOMAIN

from .conftest import creer_entree

PROGRAMME = "calendar.programme_chauffage"


@pytest.fixture(autouse=True)
def stockage_en_memoire():
    """Le calendrier local écrit son fichier dans `.storage` (absent du dossier d'essai) : on l'écrit en mémoire."""
    contenus = {}
    from homeassistant.components.local_calendar.store import LocalCalendarStore

    def _store(self, contenu):
        contenus[str(self._path)] = contenu

    def _load(self):
        return contenus.get(str(self._path), "")
    with patch.object(LocalCalendarStore, "_store", _store), patch.object(LocalCalendarStore, "_load", _load):
        yield contenus


def cases(plages):
    c = ["0"] * gr.NB_CASES
    for a, b in plages:
        for i in range(a, b):
            c[i] = "1"
    return "".join(c)


async def installer(hass, nom_fiche="radiateurs_3_pieces", options=None):
    async_mock_service(hass, "weather", "get_forecasts", response={}, supports_response=SupportsResponse.ONLY)
    entree = creer_entree(nom_fiche, "observation")
    entree.add_to_hass(hass)
    if options:
        hass.config_entries.async_update_entry(entree, options={**entree.options, **options})
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    return entree


def changer_programme(hass, entree, **cles):
    """Change `calendrier.*` dans les options sans recharger l'entrée (comme le fait l'intégration pour le programme)."""
    hass.data[CLE_SANS_RECHARGEMENT] = True
    hass.config_entries.async_update_entry(entree, options={
        **entree.options, "calendrier": {**entree.options["calendrier"], **cles}})


async def appeler(hass, service, donnees=None, reponse=True):
    return await hass.services.async_call(DOMAIN, service, donnees or {}, blocking=True, return_response=reponse)


async def evenements_semaine(hass, entity_id):
    objet = programme._objet_calendrier(hass, entity_id)
    debut = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    debut -= dt.timedelta(days=debut.weekday())
    evts = await objet.async_get_events(hass, debut, debut + dt.timedelta(days=7))
    return debut, sorted((e.summary, e.start, e.end) for e in evts)


async def test_enregistrer_cree_le_calendrier_sans_rechargement(hass):
    """Plus de bouton « Créer » : le premier Enregistrer crée le calendrier réservé, puis écrit la zone."""
    principal = await programme.async_creer_calendrier_local(hass, "Agenda perso")
    entree = await installer(hass, options={"calendrier": {"entite": principal, "zones": ["Z1"]}})
    moteur = entree.runtime_data
    assert not hass.services.has_service(DOMAIN, "programme_creer_calendrier")           # service retiré
    r = await appeler(hass, "programme_lire")
    assert r["calendrier_pret"] is False and r["calendrier_programme"] is None
    assert [z["code"] for z in r["zones"]] == ["Z1"]
    assert gr.valider(r["grilles"]["Z1"]) == [] and r["grilles"]["Z1"]["modele_de"] is None
    g = gr.appliquer(gr.grille_vide(), "lundi", cases([(14, 18)]))
    r = await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": g})
    await hass.async_block_till_done()
    assert r["evenements"] == gr.nombre_periodes(g)
    assert entree.options["calendrier"]["programme"] == PROGRAMME
    assert entree.options["calendrier"]["entite"] == principal
    assert entree.state is ConfigEntryState.LOADED and entree.runtime_data is moteur      # pas de rechargement
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()
    _debut, evts = await evenements_semaine(hass, PROGRAMME)
    assert len(evts) == gr.nombre_periodes(g)
    r = await programme.async_creer_calendrier(hass)
    assert r == {"calendrier_programme": PROGRAMME, "cree": False}                        # déjà créé : rien de plus
    r = await appeler(hass, "programme_lire")
    assert r["calendrier_pret"] is True and r["non_enregistrees"] == []
    # la fiche du moteur ne connaît pas la clé du programme : elle reste valide
    from custom_components.chauffage_predictif.moteur_ha import fiche_depuis_entree
    from custom_components.chauffage_predictif.moteur import chauffage_fiche
    assert chauffage_fiche.charger(fiche_depuis_entree(entree))[1] == []


async def test_lecture_sans_aucune_grille_propose_la_semaine_de_travail(hass):
    entree = await installer(hass, "plancher_5_pieces")
    r = await appeler(hass, "programme_lire")
    assert r["non_enregistrees"] == ["Z1", "Z2", "Z3"] and r["proposees"] == ["Z1", "Z2", "Z3"]
    for c in ("Z1", "Z2", "Z3"):
        assert r["grilles"][c] == gr.proposee() and r["grilles"][c]["modele_de"] is None
    assert r["grilles"]["Z1"]["jours"]["lundi"] == cases([(12, 16), (34, 44)])
    assert entree.options["calendrier"].get("programme") is None            # rien n'est enregistré ni créé par la lecture
    assert len(programme.zones_sans_grille(hass, entree)) == 3
    # après un Enregistrer, la copie de la dernière zone remplace la proposition
    await appeler(hass, "programme_enregistrer", {"zone": "Z2", "grille": gr.proposee()})
    r = await appeler(hass, "programme_lire")
    assert r["proposees"] == [] and r["non_enregistrees"] == ["Z1", "Z3"] and r["grilles"]["Z1"]["modele_de"] == "Z2"
    assert len(programme.zones_sans_grille(hass, entree)) == 2


async def test_ecriture_sans_doublon_et_stockage(hass, hass_storage):
    entree = await installer(hass)
    await programme.async_creer_calendrier(hass)
    g = gr.appliquer(gr.grille_vide(), "lundi", cases([(14, 18), (36, 45)]))
    g = gr.appliquer(g, "samedi", cases([(16, 44)]))
    attendu = gr.nombre_periodes(g)
    r = await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": g})
    assert r["evenements"] == attendu and r["grille"] == g
    debut, premiere = await evenements_semaine(hass, PROGRAMME)
    assert len(premiere) == attendu and {e[0] for e in premiere} == {"Z1 - Confort", "Z1 - Éco"}
    # deuxième écriture de la même grille : mêmes événements, aucun doublon
    r = await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": g})
    _debut, seconde = await evenements_semaine(hass, PROGRAMME)
    assert r["evenements"] == attendu and seconde == premiere
    # sur la semaine, Confort et Éco couvrent 168 h sans chevauchement
    total, precedent = dt.timedelta(0), debut
    for _titre, d, f in sorted(premiere, key=lambda e: e[1]):
        assert d >= precedent, "chevauchement"
        total += f - d
        precedent = f
    assert total == dt.timedelta(days=7)
    confort = [e for e in premiere if e[0] == "Z1 - Confort"]
    assert sorted(e[1].astimezone(dt_util.get_default_time_zone()).hour for e in confort if e[1].weekday() == 0) == [7, 18]
    # une autre grille remplace l'ancienne
    g2 = gr.appliquer(gr.grille_vide(), "lundi", cases([(20, 24)]))
    await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": g2})
    _debut, troisieme = await evenements_semaine(hass, PROGRAMME)
    assert len(troisieme) == gr.nombre_periodes(g2)
    # stockage : la grille et la dernière zone sont gardées
    contenu = hass_storage[CLE_GRILLES]["data"]
    assert contenu["zones"]["Z1"] == g2 and contenu["derniere"] == "Z1"
    r = await appeler(hass, "programme_lire")
    assert r["grilles"]["Z1"] == g2 and r["non_enregistrees"] == []


async def test_validation_et_zone_inconnue(hass):
    await installer(hass)
    await programme.async_creer_calendrier(hass)
    mauvaise = gr.grille_vide()
    mauvaise["jours"]["lundi"] = "0101"
    with pytest.raises(ServiceValidationError):
        await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": mauvaise})
    with pytest.raises(ServiceValidationError):
        await appeler(hass, "programme_enregistrer", {"zone": "Z9", "grille": gr.grille_vide()})
    _debut, evts = await evenements_semaine(hass, PROGRAMME)
    assert evts == []                                         # rien n'a été écrit


async def test_garde_fou_n_ecrit_que_dans_le_calendrier_du_programme(hass):
    entree = await installer(hass)
    # aucun calendrier de programme : il est créé (calendrier réservé, jamais celui de l'utilisateur)
    await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    assert entree.options["calendrier"]["programme"] == PROGRAMME
    # un calendrier local qui est celui de l'utilisateur : refus, et ses événements restent intacts
    perso = await programme.async_creer_calendrier_local(hass, "Mon agenda")
    objet = programme._objet_calendrier(hass, perso)
    debut = dt_util.now() + dt.timedelta(hours=1)
    await objet.async_create_event(dtstart=debut, dtend=debut + dt.timedelta(hours=1), summary="Z1 - Absent")
    changer_programme(hass, entree, entite=perso, programme=perso)
    with pytest.raises(ServiceValidationError):
        await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    # une entité qui n'est pas de la plateforme « calendrier local » : refus
    er.async_get(hass).async_get_or_create("calendar", "autre_plateforme", "uid1", suggested_object_id="autre")
    changer_programme(hass, entree, programme="calendar.autre")
    with pytest.raises(ServiceValidationError):
        await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    # entité absente du registre : refus
    changer_programme(hass, entree, programme="calendar.inconnu")
    with pytest.raises(ServiceValidationError):
        await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    _debut, evts = await evenements_semaine(hass, perso)
    assert [e[0] for e in evts] == ["Z1 - Absent"] or evts == []     # l'événement de l'utilisateur n'a pas été touché
    evts_tous = await objet.async_get_events(hass, debut - dt.timedelta(hours=2), debut + dt.timedelta(hours=3))
    assert [e.summary for e in evts_tous] == ["Z1 - Absent"]


async def test_zone_sans_grille_copie_la_derniere(hass):
    entree = await installer(hass, "plancher_5_pieces")
    await programme.async_creer_calendrier(hass)
    r = await appeler(hass, "programme_lire")
    assert [z["code"] for z in r["zones"]] == ["Z1", "Z2", "Z3"] and r["non_enregistrees"] == ["Z1", "Z2", "Z3"]
    assert all(r["grilles"][c] == gr.proposee() for c in ["Z1", "Z2", "Z3"])      # aucune zone enregistrée : semaine proposée
    g = gr.appliquer(gr.grille_vide(), "lundi", cases([(14, 18)]))
    await appeler(hass, "programme_enregistrer", {"zone": "Z2", "grille": g})
    r = await appeler(hass, "programme_lire")
    assert r["non_enregistrees"] == ["Z1", "Z3"] and r["grilles"]["Z2"] == g
    z1 = r["grilles"]["Z1"]
    assert z1["modele_de"] == "Z2" and z1["jours"] == g["jours"] and z1["suit"] == g["suit"]
    # la copie n'est pas enregistrée et reste indépendante : la modifier ne touche pas Z2
    z1 = gr.appliquer(z1, "lundi", cases([(0, 2)]))
    r2 = await appeler(hass, "programme_lire")
    assert r2["grilles"]["Z2"] == g and r2["grilles"]["Z1"]["jours"]["lundi"] == g["jours"]["lundi"]
    await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": z1})
    r3 = await appeler(hass, "programme_lire")
    assert r3["grilles"]["Z2"] == g and r3["non_enregistrees"] == ["Z3"] and r3["grilles"]["Z3"]["modele_de"] == "Z1"
    # les événements des zones restent séparés
    _debut, evts = await evenements_semaine(hass, PROGRAMME)
    assert {e[0].split(" - ")[0] for e in evts} == {"Z1", "Z2"}


async def test_services_permis_en_observation(hass):
    """Le mode observation ne retient que les commandes du moteur : les services du programme passent."""
    entree = await installer(hass)
    assert entree.runtime_data.mode == "observation"
    await programme.async_creer_calendrier(hass)
    await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    assert entree.runtime_data.commandes_retenues.total == 0 or all(
        c["domaine"] != "calendar" for c in entree.runtime_data.commandes_retenues.liste())


async def _installer_deux_calendriers(hass):
    principal = await programme.async_creer_calendrier_local(hass, "Agenda perso")
    entree = await installer(hass, options={"calendrier": {"entite": principal, "zones": ["Z1"]}})
    await programme.async_creer_calendrier(hass)
    return entree, principal


async def test_le_moteur_lit_les_deux_calendriers(hass, freezer):
    freezer.move_to("2043-12-14 10:00:00+00:00")
    entree, principal = await _installer_deux_calendriers(hass)
    moteur = entree.runtime_data
    # Le moteur lit l'heure du système (`datetime.now().astimezone()`) : les événements sont posés à l'heure locale du système.
    def local(h):
        return dt.datetime(2043, 12, 14, h).astimezone()
    prog = programme._objet_calendrier(hass, PROGRAMME)
    perso = programme._objet_calendrier(hass, principal)
    await prog.async_create_event(dtstart=local(8), dtend=local(20), summary="Z1 - Confort")
    await perso.async_create_event(dtstart=local(12), dtend=local(14), summary="Z1 - Absent")
    donnees = {"entity_id": principal, "start_date_time": local(9).isoformat(), "end_date_time": local(23).isoformat()}
    r = await hass.async_add_executor_job(moteur.appeler_service, "calendar", "get_events", donnees, True)
    assert sorted(e["summary"] for e in r[principal]["events"]) == ["Z1 - Absent", "Z1 - Confort"]

    async def mode():
        await moteur.executer_service("chauffage_calendar_test", {})
        assert await moteur.async_attendre_repos()
        freezer.tick(2)                          # les entités se rafraîchissent une seconde après le moteur
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        return hass.states.get("sensor.chauffage_predictif_z1_mode").state

    freezer.move_to("2043-12-14 10:30:00+00:00")
    assert await mode() == "confort"
    freezer.move_to("2043-12-14 12:30:00+00:00")
    assert await mode() == "absent"                     # l'absence du calendrier de l'utilisateur l'emporte
    freezer.move_to("2043-12-14 15:00:00+00:00")
    assert await mode() == "confort"
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()


async def test_calendrier_du_programme_indisponible(hass, caplog):
    entree, principal = await _installer_deux_calendriers(hass)
    moteur = entree.runtime_data
    perso = programme._objet_calendrier(hass, principal)
    debut = dt_util.now() + dt.timedelta(hours=1)
    await perso.async_create_event(dtstart=debut, dtend=debut + dt.timedelta(hours=1), summary="Z1 - Absent")
    registre = er.async_get(hass)
    changer_programme(hass, entree, programme="calendar.disparu")
    donnees = {"entity_id": principal, "start_date_time": dt_util.now().isoformat(),
               "end_date_time": (dt_util.now() + dt.timedelta(hours=4)).isoformat()}
    for _ in range(2):
        r = await hass.async_add_executor_job(moteur.appeler_service, "calendar", "get_events", donnees, True)
        assert [e["summary"] for e in r[principal]["events"]] == ["Z1 - Absent"]
    assert caplog.text.count("calendrier du programme illisible") == 1          # avertissement journalisé une seule fois
    assert registre is not None


async def test_reinstallation_reprend_le_calendrier_du_programme(hass):
    """Le calendrier « Programme chauffage » d'une installation précédente existe encore : il est repris, sans erreur."""
    principal = await programme.async_creer_calendrier_local(hass, "Agenda perso")
    ancien = await programme.async_creer_calendrier_local(hass, programme.NOM_CALENDRIER_PROGRAMME)
    assert ancien == PROGRAMME
    entree = await installer(hass, options={"calendrier": {"entite": principal, "zones": ["Z1"]}})
    r = await appeler(hass, "programme_enregistrer", {"zone": "Z1", "grille": gr.grille_vide()})
    assert r["evenements"] == gr.nombre_periodes(gr.grille_vide())
    assert entree.options["calendrier"]["programme"] == PROGRAMME
    assert len(hass.config_entries.async_entries("local_calendar")) == 2


async def test_message_d_erreur_en_clair(hass):
    """Le message d'une erreur est le texte de la traduction, jamais sa clé (HA lit les messages en anglais)."""
    principal = await programme.async_creer_calendrier_local(hass, "Agenda perso")
    await installer(hass, options={"calendrier": {"entite": principal, "zones": ["Z1"]}})
    with patch.object(programme, "async_creer_calendrier_local", return_value=None):
        with pytest.raises(ServiceValidationError) as err:
            await programme.async_creer_calendrier(hass)
    assert "programme_creation_impossible" not in str(err.value)
    assert "Local Calendar" in str(err.value)          # Home Assistant écrit ses erreurs en anglais dans le journal


async def test_entite_du_calendrier_attendue_apres_creation(hass):
    """Le calendrier local n'a son entité qu'une fois son entrée chargée, un peu après la création : on l'attend."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    entree = MockConfigEntry(domain="local_calendar", data={"calendar_name": "Essai"})
    entree.add_to_hass(hass)

    def plus_tard():
        er.async_get(hass).async_get_or_create("calendar", "local_calendar", "essai", config_entry=entree,
                                               suggested_object_id="essai")
    hass.loop.call_later(0.6, plus_tard)
    assert await programme.async_attendre_entite_calendrier(hass, entree, delai=5) == "calendar.essai"
    autre = MockConfigEntry(domain="local_calendar", data={"calendar_name": "Jamais"})
    autre.add_to_hass(hass)
    assert await programme.async_attendre_entite_calendrier(hass, autre, delai=0.5) is None


async def test_une_zone_un_titre_mode_seul_met_la_zone_dans_ce_mode(hass):
    """Une seule zone : « Absent » seul (casse, accents, tirets libres) est complété en « Z1 - Absent » ; le titre complet reste."""
    entree, principal = await _installer_deux_calendriers(hass)
    moteur = entree.runtime_data
    assert [z["code"] for z in programme._zones(entree)] == ["Z1"]
    perso = programme._objet_calendrier(hass, principal)
    debut = dt_util.now() + dt.timedelta(hours=1)
    for i, titre in enumerate(("Absent", "hors gel", "ECO", "Z1 - Confort", "Dentiste")):
        await perso.async_create_event(dtstart=debut + dt.timedelta(minutes=i), dtend=debut + dt.timedelta(hours=1, minutes=i),
                                       summary=titre)
    donnees = {"entity_id": principal, "start_date_time": dt_util.now().isoformat(),
               "end_date_time": (dt_util.now() + dt.timedelta(hours=4)).isoformat()}
    r = await hass.async_add_executor_job(moteur.appeler_service, "calendar", "get_events", donnees, True)
    assert sorted(e["summary"] for e in r[principal]["events"]) == sorted(
        ["Z1 - Absent", "Z1 - Hors-gel", "Z1 - Éco", "Z1 - Confort", "Dentiste"])


async def test_une_zone_absent_seul_met_vraiment_la_zone_en_absent(hass, freezer):
    freezer.move_to("2043-12-14 10:00:00+00:00")
    entree, principal = await _installer_deux_calendriers(hass)
    moteur = entree.runtime_data

    def local(h):
        return dt.datetime(2043, 12, 14, h).astimezone()
    prog = programme._objet_calendrier(hass, PROGRAMME)
    perso = programme._objet_calendrier(hass, principal)
    await prog.async_create_event(dtstart=local(8), dtend=local(20), summary="Z1 - Confort")
    await perso.async_create_event(dtstart=local(12), dtend=local(14), summary="Absent")
    freezer.move_to("2043-12-14 12:30:00+00:00")
    await moteur.executer_service("chauffage_calendar_test", {})
    assert await moteur.async_attendre_repos()
    freezer.tick(2)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.chauffage_predictif_z1_mode").state == "absent"
