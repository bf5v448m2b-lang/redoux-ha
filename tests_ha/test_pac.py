"""Pompe à chaleur air/air dans Home Assistant : assistant complet, chauffage, climatisation, observation, simulation, pilotage
réel, gestes à la télécommande, liaison par le nuage, rechargement, essai des unités, textes.

Les unités sont de vraies entités `climate` d'une intégration simulée : leurs ordres passent par les services de HA (contrôle des
bornes et des modes compris). Aucun essai n'a encore été fait sur un vrai appareil."""
import asyncio
import copy
import datetime as dt
import json
import re
import time

import pytest
from homeassistant import config_entries
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, entity_registry as er, issue_registry as ir
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockModule, MockPlatform, mock_integration, mock_platform

from custom_components.chauffage_predictif import config_modele, essai_pac, flux_essai_tetes, moteur_ha, pac, pac_pur, tableau
from custom_components.chauffage_predictif.const import CLE_SANS_RECHARGEMENT, DOMAIN
from custom_components.chauffage_predictif.moteur import chauffage_fiche

from .conftest import fiche, passer_infos
from .test_coherence_electrique import FR, parcourir_assistant, textes_ecran, toutes_les_chaines  # noqa: F401
from .test_essai_tetes import terminer
from .test_flux import etape, preparer_maison

PIECES = ("sejour", "chambre", "bureau")
U_SEJOUR, U_CHAMBRE, U_BUREAU = ("climate.unite_" + c for c in PIECES)
TETE_SEJOUR = "climate.chauffage_predictif_unite_sejour_1"
REEL, GENERAL, PERTURBE = ("switch.chauffage_predictif_" + s for s in ("pilotage_reel", "general", "mesures_perturbees"))
NOM_PERTURBE = "input_boolean.chauffage_apprentissage_perturbe"
HIVER = dt.datetime(2043, 1, 12, 9, 0, tzinfo=dt.timezone.utc)
ETE = dt.datetime(2043, 7, 14, 12, 0, tzinfo=dt.timezone.utc)


class UniteSimulee(ClimateEntity):
    """Unité murale : obéit aussitôt (sauf `sourde`), et note chaque appel reçu."""

    _attr_should_poll = False
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
    _attr_target_temperature_step = 0.5
    _attr_min_temp, _attr_max_temp = 10, 32

    def __init__(self, cle, appels, modes=("off", "heat", "cool", "dry", "fan_only", "heat_cool")):
        self.entity_id = "climate.unite_" + cle
        self._attr_unique_id = cle
        self._attr_name = "Unité " + cle
        self._attr_hvac_modes = [HVACMode(m) for m in modes]
        self._attr_hvac_mode, self._attr_target_temperature, self._attr_current_temperature = HVACMode.OFF, 20.0, 19.0
        self.appels, self.sourde, self.panne = appels, False, False

    def _recevoir(self, **k):
        self.appels.append((self._attr_unique_id, k))
        if self.panne:
            raise RuntimeError("liaison coupée")
        if not self.sourde:
            self.regler(**k)

    def regler(self, mode=None, consigne=None):
        """Change l'unité comme le ferait un ordre ou la télécommande."""
        if mode is not None:
            self._attr_hvac_mode = HVACMode(mode)
        if consigne is not None:
            self._attr_target_temperature = consigne
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        self._recevoir(mode=str(hvac_mode))

    async def async_set_temperature(self, **kwargs):
        self._recevoir(consigne=kwargs["temperature"], **({"mode": str(kwargs["hvac_mode"])} if "hvac_mode" in kwargs else {}))


async def poser_unites(hass, plateforme="unites_test", iot_class="local_polling", modes=None):
    """Les unités simulées, fournies par une intégration locale ou par le nuage."""
    appels, unites = [], {}

    async def installer_plateforme(_hass, _config, ajouter, _decouverte=None):
        for cle in PIECES:
            unites[cle] = UniteSimulee(cle, appels, **({"modes": modes} if modes else {}))
        ajouter(list(unites.values()))
    mock_integration(hass, MockModule(plateforme, partial_manifest={"iot_class": iot_class}))
    mock_platform(hass, plateforme + ".climate", MockPlatform(async_setup_platform=installer_plateforme))
    assert await async_setup_component(hass, "climate", {"climate": [{"platform": plateforme}]})
    await hass.async_block_till_done()
    assert set(unites) == set(PIECES)
    return unites, appels


def entree_pac(mode="actif", clim=None, groupes=None, contacts=None):
    brut = copy.deepcopy(fiche("radiateurs_3_pieces"))
    brut["chaudiere"] = {"commande": "aucune"}
    brut["tetes"] = {"role": "consigne", "confirmation": "hvac_action"}
    for cle, p in brut["pieces"].items():
        brut["pieces"][cle] = pac.piece_pac(p, ["climate.unite_" + cle], cle, contacts=(contacts or {}).get(cle))
    data, options, sous = config_modele.fiche_vers_entree(brut)
    options = dict(options, mode=mode, type_chauffage="pac", pac={"groupes": groupes or {}, "clim": {"active": bool(clim), **(clim or {})}},
                   consignes={"confort": 21.0, "eco": 17.0, "absent": 14.0, "hors_gel": 10.0})
    return MockConfigEntry(domain=DOMAIN, title="Redoux", data=data, options=options, subentries_data=sous, unique_id=DOMAIN)


class Banc:
    """Maison simulée : un calendrier, des prévisions, un thermomètre par pièce, une horloge que l'on avance."""

    def __init__(self, hass, freezer, quand, dehors, temperatures):
        self.hass, self.freezer, self.dehors, self.mode = hass, freezer, dehors, "Confort"
        self.temperatures = dict(zip(PIECES, temperatures))
        freezer.move_to(quand)

    async def installer(self, reel=True, plateforme="unites_test", iot_class="local_polling", modes=None, **options):
        hass = self.hass

        async def evenements(appel):
            return {appel.data["entity_id"]: {"events": [{"summary": mode, "start": debut.isoformat(), "end": fin.isoformat()}
                                                         for mode, debut, fin in self.semaine()]}}

        async def previsions(appel):
            jour = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
            return {appel.data["entity_id"]: {"forecast": [{"datetime": (jour + dt.timedelta(hours=h)).isoformat(), "temperature": self.dehors, "cloud_coverage": 100}
                                                           for h in range(48)]}}
        self.unites, self.appels = await poser_unites(hass, plateforme, iot_class, modes)
        for composant in ("calendar", "weather", "persistent_notification"):
            assert await async_setup_component(hass, composant, {})
        hass.services.async_register("calendar", "get_events", evenements, supports_response=SupportsResponse.ONLY)
        hass.services.async_register("weather", "get_forecasts", previsions, supports_response=SupportsResponse.ONLY)
        self.thermometres()
        self.entree = entree_pac(**options)
        self.entree.add_to_hass(hass)
        assert await hass.config_entries.async_setup(self.entree.entry_id)
        await hass.async_block_till_done()
        await self.moteur.async_attendre_repos()
        await self.regler(GENERAL, True)
        if reel:
            self.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
        self.appels.clear()
        await self.passer(1)
        return self

    def semaine(self):
        """[(mode, début, fin)] du calendrier : le même mode tout le temps, sauf dans les tests qui le remplacent."""
        heure = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
        return [(self.mode, heure - dt.timedelta(hours=6), heure + dt.timedelta(hours=30))]

    @property
    def moteur(self):
        return self.entree.runtime_data

    @property
    def pilote(self):
        return self.moteur.pac

    def thermometres(self, releve=True):
        """Relevés des thermomètres ; `releve` : un relevé identique est transmis aussi (un thermomètre en envoie un de temps en temps)."""
        for cle, t in self.temperatures.items():
            self.hass.states.async_set("sensor.test_%s_temperature" % cle, str(t), {"device_class": "temperature"}, force_update=releve)
            if self.unites[cle]._attr_current_temperature != t:                    # l'unité mesure la même température que la pièce
                self.unites[cle]._attr_current_temperature = t
                self.unites[cle].async_write_ha_state()
        self.hass.states.async_set("weather.test_previsions", "sunny", {"temperature": self.dehors})
        self.hass.states.async_set("calendar.test_chauffage", "off", {})

    async def regler(self, interrupteur, allume):
        await self.hass.services.async_call("switch", "turn_on" if allume else "turn_off", {"entity_id": interrupteur}, blocking=True)

    async def passer(self, minutes, pas=1):
        """Avance l'horloge minute par minute ; le pilote passe à chaque pas, le moteur recalcule toutes les 15 min (son calcul est
        lent sous une horloge figée ; le pilote accepte une publication de 16 min)."""
        for i in range(0, minutes, pas):
            self.freezer.tick(dt.timedelta(minutes=pas))
            self.thermometres(i % 15 == 0)
            if i % 15 == 0:
                for service in ("chauffage_meteo_previsions_test", "chauffage_calendar_test", "chauffage_regulateur_test"):
                    await self.moteur.executer_service(service, {})
            await self.pilote.async_cycle()
            await self.hass.async_block_till_done(wait_background_tasks=True)

    def reparations(self):
        return {i.issue_id for i in ir.async_get(self.hass).issues.values() if i.domain == DOMAIN}

    def sans_passage_automatique(self):
        """Le pilote ne réagit plus de lui-même : le test appelle ses méthodes une à une."""
        for arret in self.pilote._arrets:
            arret()
        self.pilote._arrets = []

    async def fermer(self):
        assert await self.hass.config_entries.async_unload(self.entree.entry_id)
        await self.hass.async_block_till_done()


@pytest.fixture(autouse=True)
def horloge_utc(monkeypatch):
    """L'horloge figée et celle du système donnent la même heure (le moteur lit l'heure du système)."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def hiver(hass, freezer):
    return Banc(hass, freezer, HIVER, 3.0, (18.0, 18.0, 23.5))


@pytest.fixture
def ete(hass, freezer):
    return Banc(hass, freezer, ETE, 31.0, (28.0, 25.0, 28.5))


# ------------------------------------------------------------------ chauffage
async def test_pilotage_reel_chauffe_les_pieces_qui_en_ont_besoin(hass, hiver):
    b = await hiver.installer()
    # Mode puis température (intégration quelconque) ; la pièce déjà chaude reste à l'arrêt : seules les pièces qui demandent tournent.
    assert b.appels == [("sejour", {"mode": "heat"}), ("sejour", {"consigne": 21.0}), ("chambre", {"mode": "heat"}), ("chambre", {"consigne": 21.0})]
    assert hass.states.get(U_SEJOUR).state == "heat" and hass.states.get(U_BUREAU).state == "off"
    zone = b.moteur.attributs(pac_regulateur())["zones"]["sejour"]
    assert zone["etat"] == "CHAUFFE" and zone["role_tetes"] == "consigne"
    # La tête virtuelle : la consigne du moteur, la température de la pièce, et elle dit que l'unité chauffe.
    tete = hass.states.get(TETE_SEJOUR)
    assert tete.attributes["temperature"] == 21.0 and tete.attributes["current_temperature"] == 18.0 and tete.attributes["hvac_action"] == "heating"
    assert tete.attributes["friendly_name"] == "Unité du séjour"
    assert er.async_get(hass).async_get(TETE_SEJOUR).hidden_by is er.RegistryEntryHider.INTEGRATION      # un seul thermostat visible par unité
    # Aucune boucle d'ordres : une heure plus tard, rien n'est renvoyé.
    await b.passer(60)
    assert len(b.appels) == 4 and hass.states.get(PERTURBE).state == "off"
    # À la bonne température l'unité tient sa consigne : elle n'est pas arrêtée ; le moteur met alors ses mesures de côté.
    b.temperatures["sejour"] = 21.0
    await b.passer(60)                       # une hausse brusque est d'abord confirmée par le moteur
    assert hass.states.get(U_SEJOUR).state == "heat" and hass.states.get(PERTURBE).state == "on"
    capteur = hass.states.get("sensor.chauffage_predictif_pac")
    assert capteur.state == "chauffage" and any("Unité du séjour" in x for x in capteur.attributes["lignes"])
    # La consigne a pu être corrigée après la hausse de 3 °C : chaque appel réel est compté, et il y en a peu.
    assert 4 <= capteur.attributes["ordres_jour"] == len(b.appels) <= 6
    assert not {i for i in b.reparations() if i.startswith(("pac_", "verrou", "pause", "commande_concurrente", "detection", "entite_disparue"))}
    await b.fermer()


def pac_regulateur():
    from custom_components.chauffage_predictif import descriptions
    return descriptions.interne("regulateur")


async def test_chauffage_general_eteint_arrete_les_unites(hass, hiver):
    b = await hiver.installer()
    await b.regler(GENERAL, False)
    await b.passer(20)
    assert hass.states.get(U_SEJOUR).state == "off" and b.appels[-1][1] == {"mode": "off"}
    await b.fermer()


async def test_observation_et_simulation_n_envoient_rien(hass, hiver):
    b = await hiver.installer(mode="observation")
    await b.passer(10)
    assert b.appels == [] and b.pilote.sans_commande == "observation seule"
    assert any(x.split(" ", 1)[1].startswith("Aurait réglé Unité du séjour : chauffage à 21 °C") for x in b.pilote.journal)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR, "temperature": 20}, blocking=True)
    await b.fermer()


async def test_simulation_puis_reel_puis_sortie_sans_arret(hass, hiver):
    b = await hiver.installer(reel=False)
    await b.passer(10)
    assert b.appels == [] and "simulation" in b.pilote.sans_commande
    assert b.pilote.memoire["ordres_jour"] > 0
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
    await b.passer(10)
    assert hass.states.get(U_SEJOUR).state == "heat"
    n = len(b.appels)
    assert b.pilote.memoire["ordres_jour"] == n > 0                                # les ordres imaginés n'entament pas le plafond du jour
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "off")
    await b.passer(30)
    # Sortie du pilotage réel : aucun ordre, l'unité continue, et la personne est prévenue.
    assert len(b.appels) == n and hass.states.get(U_SEJOUR).state == "heat"
    message = notification(hass, "chauffage_predictif_pac_arret")
    assert "restent dans leur état" in message and "Unité du séjour : chauffage à 21 °C" in message
    await b.fermer()


def notification(hass, identifiant):
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications
    return (_async_get_or_create_notifications(hass).get(identifiant) or {}).get("message", "")


async def test_un_autre_chauffage_en_service_bloque_les_ordres(hass, hiver):
    b = await hiver.installer(reel=False)
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    b.moteur.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "on")
    await b.pilote.async_cycle()
    assert b.appels == [] and b.pilote.sans_commande == "un autre système de chauffage est en service"
    await b.fermer()


async def test_calcul_ancien_les_unites_ne_sont_plus_commandees(hass, hiver):
    b = await hiver.installer()
    n = len(b.appels)
    b.temperatures["bureau"] = 15.0
    b.thermometres()
    b.freezer.tick(dt.timedelta(minutes=30))              # le moteur ne calcule plus
    await b.pilote.async_cycle()
    assert len(b.appels) == n and b.pilote.sans_commande == "calcul du chauffage attendu"
    await b.fermer()


async def test_ni_pile_ni_radio_ni_chaudiere(hass, hiver):
    """Les unités n'ont pas de pile, leurs consignes virtuelles ne sont pas des ordres radio, et les avertissements du moteur ne
    parlent ni de chaudière ni de têtes."""
    b = await hiver.installer()
    boutons = [e.entity_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN and "piles_" in e.entity_id]
    assert len(boutons) == 3 and all("thermometre" in x for x in boutons)
    assert hass.states.get("sensor.chauffage_predictif_ordres_radio").attributes["aujourd_hui"] == 0
    assert hass.states.get(TETE_SEJOUR).attributes["temperature"] == 21.0                      # la consigne est pourtant bien passée
    creer = lambda titre, message: hass.async_add_executor_job(b.moteur.appeler_service, "persistent_notification", "create",
                                                               {"notification_id": "essai_pac", "title": titre, "message": message}, False)
    await creer("Chauffage - résumé du jour", "Chaudière aujourd'hui : 0 h 00 de marche, 0 démarrage(s).")
    assert notification(hass, "chauffage_predictif_essai_pac") == ""
    await creer("Chauffage - chauffe sans effet", "1.5 h de chauffe pour 0.0 °C de gain. La chaudière n'est pas commandée par le chauffage.")
    assert "unités soufflent" in notification(hass, "chauffage_predictif_essai_pac")           # 18 °C pour 21 : l'alerte est justifiée
    await b.fermer()


async def test_telecommande_temperature_a_un_degre_pres(hass, hiver):
    b = await hiver.installer()
    await b.passer(20)
    n = len(b.appels)
    b.unites["sejour"].regler(consigne=22.0)                                     # 1 °C de plus : accepté
    await b.passer(30)
    assert len(b.appels) == n and hass.states.get(U_SEJOUR).attributes["temperature"] == 22.0
    assert any("22 °C choisis à la main, acceptés" in x for x in b.pilote.journal)
    b.unites["sejour"].regler(consigne=24.0)                                     # 3 °C de plus : 3 minutes, puis la consigne
    await b.passer(2)
    assert hass.states.get(U_SEJOUR).attributes["temperature"] == 24.0
    await b.passer(3)
    assert hass.states.get(U_SEJOUR).attributes["temperature"] in (21.0, 22.0) and len(b.appels) == n + 1
    await b.fermer()


async def test_telecommande_arret_accepte_puis_bouton(hass, hiver):
    """Arrêt à la main : respecté, gardé après un rechargement, rappelé après un jour, rendu par le bouton."""
    b = await hiver.installer()
    await b.regler("switch.%s_pac_reprise_confort" % DOMAIN, False)          # allumée au départ
    await b.passer(20)
    b.unites["sejour"].regler(mode="off")
    await b.passer(3 * 60, pas=5)
    assert hass.states.get(U_SEJOUR).state == "off" and hass.states.get(U_CHAMBRE).state == "heat"
    assert any("Redoux attend que vous la rallumiez" in x for x in hass.states.get("sensor.chauffage_predictif_pac").attributes["lignes"])
    # « Chauffe sans effet » n'a pas d'objet dans une pièce que la personne a cessé de chauffer.
    zones = {"sejour": {"chauffe": True, "temperature": 15.0, "cible_optimisee": 21.0}}
    assert "sejour" in b.pilote._a_la_main
    assert pac.avertissement(pac.TITRE_SANS_EFFET, "1.5 h de chauffe. Suite.", zones, (), [], b.pilote._a_la_main) is None
    assert await hass.config_entries.async_reload(b.entree.entry_id)
    await hass.async_block_till_done()
    await b.moteur.async_attendre_repos()
    await b.passer(20)
    assert hass.states.get(U_SEJOUR).state == "off"
    b.pilote.memoire["unites"][U_SEJOUR]["manque"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=25)).isoformat()
    await b.passer(1)
    assert "pac_arret_oublie" in b.reparations()
    await hass.services.async_call("button", "press", {"entity_id": "button.%s_pac_rendre_main" % DOMAIN}, blocking=True)
    await b.passer(2)
    assert hass.states.get(U_SEJOUR).state == "heat" and "pac_arret_oublie" not in b.reparations()
    await b.fermer()


async def test_pilotage_d_une_seule_unite(hass, hiver):
    b = await hiver.installer()
    await b.passer(20)
    moteur, inter = b.moteur, "switch.%s_pac_piloter_sejour_1" % DOMAIN
    assert hass.states.get(inter).state == "on"
    n = len(b.appels)
    await b.regler(inter, False)
    b.unites["sejour"].regler(mode="cool", consigne=18.0)
    await b.passer(30)
    assert len([a for a in b.appels[n:] if a[0] == "sejour"]) == 0 and hass.states.get(U_SEJOUR).state == "cool"
    assert b.moteur is moteur and b.entree.options["pac"]["sans_pilotage"] == [U_SEJOUR]
    await b.regler(inter, True)
    await b.passer(5)
    assert hass.states.get(U_SEJOUR).state == "heat" and not any("à la main" in x for x in b.pilote.journal)
    await b.fermer()


async def test_contact_de_fenetre_arrete_l_unite(hass, hiver):
    contact = "binary_sensor.fenetre_sejour"
    hass.states.async_set(contact, "off", {"device_class": "window"})
    b = await hiver.installer(contacts={"sejour": [contact]})
    await b.passer(20)
    assert hass.states.get(U_SEJOUR).state == "heat"
    hass.states.async_set(contact, "on", {"device_class": "window"})
    await b.passer(1)
    assert hass.states.get(U_SEJOUR).state == "heat"                               # une minute : on laisse passer
    await b.passer(3)
    assert hass.states.get(U_SEJOUR).state == "off" and hass.states.get(U_CHAMBRE).state == "heat"
    hass.states.async_set(contact, "off", {"device_class": "window"})
    await b.passer(20)
    assert hass.states.get(U_SEJOUR).state == "heat"
    await b.fermer()


async def test_ventilation_discrete_et_interrupteurs(hass, hiver):
    """La ventilation ne part que la nuit, si on le demande, et ne touche pas une vitesse choisie à la main."""
    local = dt_util.get_default_time_zone()                                         # la nuit se compte à l'heure de la maison
    hiver.freezer.move_to(dt.datetime(2043, 1, 12, 14, 0, tzinfo=local))
    b = await hiver.installer()
    for cle in ("sejour", "chambre"):
        u = b.unites[cle]
        u._attr_supported_features |= ClimateEntityFeature.FAN_MODE
        u._attr_fan_modes, u._attr_fan_mode = ["auto", "quiet", "1", "3"], "auto" if cle == "sejour" else "1"

        async def souffler(fan_mode, u=u):
            u.appels.append((u._attr_unique_id, {"ventilation": fan_mode}))
            u._attr_fan_mode = fan_mode
            u.async_write_ha_state()
        u.async_set_fan_mode = souffler
        u.async_write_ha_state()
    b.temperatures.update(sejour=21.0, chambre=21.0)
    await b.regler("switch.%s_pac_nuit_discrete" % DOMAIN, True)
    assert b.entree.options["pac"]["nuit_discrete"] is True and hass.states.get("switch.%s_pac_nuit_discrete" % DOMAIN).state == "on"
    await b.passer(30)
    assert not [a for a in b.appels if "ventilation" in a[1]]                       # en journée : rien
    b.freezer.move_to(dt.datetime(2043, 1, 12, 22, 30, tzinfo=local))
    await b.passer(40)
    assert [a for a in b.appels if "ventilation" in a[1]] == [("sejour", {"ventilation": "quiet"})]
    assert b.pilote.memoire["ordres_jour"] >= len(b.appels) - 1
    await b.fermer()


async def test_programmation_et_vacances_daikin_signalees(hass, hiver):
    b = await hiver.installer()
    b.pilote._programmees = lambda: ["Unité du séjour"]
    b.unites["chambre"]._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
    b.unites["chambre"]._attr_preset_modes, b.unites["chambre"]._attr_preset_mode = ["none", "away"], "away"
    b.unites["chambre"].async_write_ha_state()
    await b.passer(2)
    assert {"pac_programmation", "pac_vacances"} <= b.reparations()
    b.pilote._programmees = lambda: []
    b.unites["chambre"]._attr_preset_mode = "none"
    b.unites["chambre"].async_write_ha_state()
    await b.passer(2)
    assert not {"pac_programmation", "pac_vacances"} & b.reparations()
    await b.fermer()


async def test_programmation_onecta_lue_dans_le_registre(hass, hiver):
    from homeassistant.helpers import device_registry as dr
    b = await hiver.installer()
    lien = MockConfigEntry(domain="daikin_onecta")
    lien.add_to_hass(hass)
    appareil = dr.async_get(hass).async_get_or_create(config_entry_id=lien.entry_id, identifiers={("daikin_onecta", "a")})
    registre = er.async_get(hass)
    unite = registre.async_get_or_create("climate", "daikin_onecta", "a", device_id=appareil.id, config_entry=lien, suggested_object_id="salon")
    choix = registre.async_get_or_create("select", "daikin_onecta", "s", device_id=appareil.id, config_entry=lien, translation_key="schedule")
    b.pilote.unites = [b.pilote.unites[0]._replace(entite=unite.entity_id)]
    for etat, attendu in (("off", []), ("Semaine", ["Unité du séjour"]), ("unavailable", [])):
        hass.states.async_set(choix.entity_id, etat)
        assert b.pilote._programmees() == attendu
    b.sans_passage_automatique()
    await b.fermer()


async def test_unite_sourde_puis_injoignable(hass, hiver):
    b = await hiver.installer(reel=False)
    b.unites["sejour"].sourde = True
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
    await b.passer(40)
    assert "pac_ne_suit_pas" in b.reparations()
    b.unites["sejour"].sourde = False
    await b.passer(90)
    assert "pac_ne_suit_pas" not in b.reparations() and hass.states.get(U_SEJOUR).state == "heat"
    b.unites["chambre"]._attr_available = False
    b.unites["chambre"].async_write_ha_state()
    await b.passer(50)
    assert "pac_injoignable" not in b.reparations()
    await b.passer(15)
    assert "pac_injoignable" in b.reparations()
    b.unites["chambre"]._attr_available = True
    b.unites["chambre"].async_write_ha_state()
    await b.passer(2)
    assert "pac_injoignable" not in b.reparations()
    await b.fermer()


# ------------------------------------------------------------------ climatisation
async def test_climatisation_meme_semaine_et_apprentissage_protege(hass, ete):
    b = await ete.installer(clim={"confort": 26.0})
    assert hass.states.get(U_SEJOUR).state == "cool" and hass.states.get(U_SEJOUR).attributes["temperature"] == 26.0
    assert hass.states.get(U_CHAMBRE).state == "off"                               # 25 °C : rien à rafraîchir
    assert hass.states.get("sensor.chauffage_predictif_pac").state == "climatisation"
    assert hass.states.get(TETE_SEJOUR).attributes["hvac_action"] == "idle"        # le moteur ne croit pas que la pièce chauffe
    await b.passer(2)
    assert hass.states.get(PERTURBE).state == "on" and b.pilote.pause_apprentissage
    # La baisse rapide due à la climatisation n'est pas prise pour une fenêtre ouverte.
    for t in (27.4, 26.8, 26.2):
        b.temperatures["sejour"] = t
        await b.passer(15)
    assert hass.states.get(U_SEJOUR).state == "cool"
    # Changer la température Confort de la clim : sans recharger, l'unité suit.
    moteur = b.moteur
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_clim_confort", "value": 25}, blocking=True)
    await b.passer(10)
    assert b.moteur is moteur and hass.states.get(U_SEJOUR).attributes["temperature"] == 25.0
    # Absence : la climatisation s'arrête, puis les mesures reprennent seules.
    b.mode = "Absent"
    await b.passer(45)
    assert hass.states.get(U_SEJOUR).state == "off" and hass.states.get(PERTURBE).state == "off" and not b.pilote.pause_apprentissage
    await b.fermer()


async def test_mode_automatique_qui_rafraichit(hass, ete):
    """Une unité en mode automatique qui rafraîchit compte comme la climatisation : mesures mises de côté, pas de fausse fenêtre."""
    b = await ete.installer(reel=False)
    assert b.pilote._rafraichies == ()
    b.unites["sejour"]._attr_hvac_action = HVACAction.COOLING
    b.unites["sejour"].regler(mode="heat_cool")
    await b.passer(2)
    assert "sejour" in b.pilote.memoire["clim_vue"] and b.pilote._rafraichies == ("séjour",) and hass.states.get(PERTURBE).state == "on"
    alerte = {"title": "Chauffage - fenêtre", "message": "Fenêtre probablement ouverte : séjour (chute de 0.9 °C)."}

    # Le moteur envoie ses avertissements depuis son propre fil : il ne lit qu'un instantané, jamais la mémoire vivante du pilote.
    class Interdite(dict):
        def get(self, *_a):
            raise AssertionError("mémoire du pilote lue depuis le fil du moteur")
        __getitem__ = __iter__ = get
    vivante, b.pilote.memoire = b.pilote.memoire, Interdite()
    try:
        assert await hass.async_add_executor_job(b.pilote.adapter_appel, "notify", alerte) is None
        autre = dict(alerte, message="Fenêtre probablement ouverte : chambre (chute de 0.9 °C).")
        assert await hass.async_add_executor_job(b.pilote.adapter_appel, "notify", autre) == autre
    finally:
        b.pilote.memoire = vivante
    # Une heure après l'arrêt, une baisse rapide redevient une fenêtre ouverte.
    b.unites["sejour"]._attr_hvac_action = None
    b.unites["sejour"].regler(mode="off")
    await b.passer(65, pas=5)
    assert b.pilote._rafraichies == () and b.pilote.adapter_appel("notify", alerte) == alerte
    await b.fermer()


async def test_debut_du_confort_sans_arret_de_la_climatisation(hass, freezer):
    """Entre l'heure du Confort et le calcul suivant du moteur, le mode qu'il publie est encore Éco : l'unité ne doit pas s'arrêter."""
    b = Banc(hass, freezer, dt.datetime(2043, 7, 14, 16, 2, tzinfo=dt.timezone.utc), 31.0, (26.8, 25.0, 25.0))
    confort = dt.datetime(2043, 7, 14, 17, 0, tzinfo=dt.timezone.utc)
    jour = dt.timedelta(days=1)
    b.semaine = lambda: [("Éco", confort - jour, confort), ("Confort", confort, confort + jour / 4), ("Éco", confort + jour / 4, confort + 2 * jour)]
    await b.installer(clim={"confort": 26.0})
    await b.passer(50)
    assert hass.states.get(U_SEJOUR).state == "cool" and dt.datetime.now().hour == 16           # avance sur le Confort
    for _minute in range(15):
        await b.passer(1)
        assert hass.states.get(U_SEJOUR).state == "cool", b.pilote.journal[-3:]
    assert dt.datetime.now().hour == 17 and not any("arrêt" in x for x in b.pilote.journal)
    await b.fermer()


async def test_les_volets_se_ferment_avant_la_climatisation(hass, ete):
    """Climatisation à 26 °C : aucune pièce ne doit dépasser 25 °C au soleil. Le réglage des volets affiché reste celui de la personne."""
    b = await ete.installer(clim={"confort": 26.0})
    volets = b.moteur.volets
    await volets.async_regler_valeur("plafond_chaud", 28.0)
    assert volets._configuration()["plafond_chaud"] == 25.0 == volets._configuration()["limite_clim"]
    assert volets.valeur_reglage("plafond_chaud") == 28.0
    await volets.async_regler_valeur("plafond_chaud", 24.0)                       # réglage plus bas que la climatisation : gardé
    assert volets._configuration()["plafond_chaud"] == 24.0
    await b.pilote.async_regler_clim("confort", 24.5)
    assert volets._configuration()["plafond_chaud"] == 23.5
    await b.fermer()


async def test_climatisation_manuelle_gardee_quand_la_fonction_est_eteinte(hass, ete):
    b = await ete.installer()
    assert b.moteur.volets._configuration()["limite_clim"] is None
    b.unites["sejour"].regler("cool", 24.0)
    await b.passer(9 * 60, pas=5)
    assert b.appels == [] and hass.states.get(U_SEJOUR).state == "cool"
    assert any("n'y touche pas" in x for x in hass.states.get("sensor.chauffage_predictif_pac").attributes["lignes"])
    await b.fermer()


async def test_temperatures_de_clim_montrent_ce_qui_est_applique(hass, ete):
    """La climatisation reste 3 °C au-dessus du chauffage Confort : l'entité le montre et refuse une valeur qui serait ignorée."""
    b = await ete.installer(reel=False, clim={"confort": 26.0})
    confort, eco = ("number.chauffage_predictif_clim_" + c for c in ("confort", "eco"))
    assert hass.states.get(confort).attributes["min"] == 24.0 and hass.states.get(eco).attributes["min"] == 26.0
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value", {"entity_id": confort, "value": 23}, blocking=True)
    assert b.pilote.clim["confort"] == 26.0
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_confort", "value": 24.5}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(confort).state == "27.5" and hass.states.get(confort).attributes["min"] == 27.5 and hass.states.get(eco).state == "28.0"
    await b.fermer()


async def test_climatisation_eteinte_par_defaut(hass, ete):
    b = await ete.installer()
    await b.passer(10)
    assert b.appels == [] and hass.states.get("number.chauffage_predictif_clim_confort") is None
    await b.fermer()


async def test_pause_posee_par_la_personne_jamais_levee(hass, ete):
    b = await ete.installer(reel=False)
    await b.regler(PERTURBE, True)
    b.unites["sejour"].regler(mode="cool", consigne=25.0)                         # la personne rafraîchit à la main, en simulation
    await b.passer(5)
    b.unites["sejour"].regler(mode="off")
    await b.passer(40)
    assert hass.states.get(PERTURBE).state == "on"
    # Et si elle éteint celle du pilote pendant l'épisode, il ne la remet pas.
    await b.regler(PERTURBE, False)
    b.unites["sejour"].regler(mode="cool")
    await b.passer(2)
    assert hass.states.get(PERTURBE).state == "on"
    await b.regler(PERTURBE, False)
    await b.passer(5)
    assert hass.states.get(PERTURBE).state == "off"
    await b.fermer()


async def test_unite_qui_ne_refroidit_pas(hass, ete):
    b = await ete.installer(clim={"confort": 26.0}, modes=("off", "heat", "fan_only"))
    await b.passer(10)
    assert b.appels == [] and hass.states.get("sensor.chauffage_predictif_pac").state == "arret"
    await b.fermer()


async def test_bouton_froid_en_hiver_les_autres_chauffent(hass, hiver):
    b = await hiver.installer()
    await b.passer(20)
    b.unites["sejour"].regler(mode="cool", consigne=24.0)
    n = len(b.appels)
    await b.passer(10)
    assert "pac_ne_suit_pas" not in b.reparations() and len(b.appels) == n          # ni ordre ni fausse alerte
    # La première unité allumée impose son mode : la chambre chauffe toujours, le séjour attend ; le moteur sait les deux.
    assert hass.states.get("climate.chauffage_predictif_unite_chambre_1").attributes["hvac_action"] == "heating"
    assert hass.states.get(TETE_SEJOUR).attributes["hvac_action"] == "idle"
    assert any("En veille" in x for x in hass.states.get("sensor.chauffage_predictif_pac").attributes["lignes"])
    await b.fermer()


# ------------------------------------------------------------------ liaison et plafond d'échanges
async def test_nuage_reconnu_et_appels_reels_comptes(hass, hiver):
    b = await hiver.installer(plateforme="daikin_onecta", iot_class="cloud_polling")
    assert b.pilote.liaison(U_SEJOUR) == ("daikin_onecta", True)
    assert b.pilote.memoire["ordres_jour"] == len(b.appels) == 4                 # deux ordres, quatre échanges
    # Plafond du jour : même si la maison change sans cesse, jamais plus de 60 appels réels.
    b.pilote.memoire["ordres_jour"] = 59
    b.pilote.memoire["unites"] = {}
    b.unites["sejour"].regler(mode="off")
    b.appels.clear()
    b.temperatures["sejour"] = 5.0                                                # hors gel : ordre urgent de deux appels
    await b.passer(15)
    assert b.pilote.memoire["ordres_jour"] <= 60 and len(b.appels) <= 1
    assert "pac_limite_ordres" in b.reparations()
    await b.fermer()


async def test_daikin_local_un_seul_appel(hass, hiver):
    b = await hiver.installer(plateforme="daikin", iot_class="local_polling")
    assert b.appels == [("sejour", {"consigne": 21.0, "mode": "heat"}), ("chambre", {"consigne": 21.0, "mode": "heat"})]
    await b.fermer()


async def test_arret_echoue_retient_les_departs_du_groupe(hass, hiver):
    b = await hiver.installer()
    await b.passer(5)
    b.sans_passage_automatique()
    b.unites["sejour"].panne = True
    b.appels.clear()
    ordres = [(U_BUREAU, {"mode": "heat", "consigne": 21.0}), (U_SEJOUR, {"mode": "off", "consigne": None})]
    b.unites["sejour"].regler(mode="cool")
    laisses = await b.pilote._envoyer(ordres)
    assert b.appels == [("sejour", {"mode": "off"})]                             # l'arrêt part d'abord ; il échoue : pas de départ
    assert laisses == [(U_BUREAU, ordres[0][1], "une autre unité du groupe n'a pas pu être arrêtée")]
    # Une unité qui n'a pas pu s'arrêter mais tourne dans le même mode ne gêne pas les autres.
    b.unites["sejour"].regler(mode="heat")
    b.appels.clear()
    assert await b.pilote._envoyer(ordres) == [] and [a[0] for a in b.appels] == ["sejour", "bureau", "bureau"]
    b.unites["bureau"].regler(mode="off")
    b.unites["sejour"].regler(mode="cool")
    # Un autre groupe extérieur n'est pas concerné (options changées sans recharger l'intégration).
    hass.data[CLE_SANS_RECHARGEMENT] = 1
    hass.config_entries.async_update_entry(b.entree, options=dict(b.entree.options, pac={"groupes": {"2": [U_BUREAU]}}))
    await hass.async_block_till_done()
    b.appels.clear()
    assert await b.pilote._envoyer(ordres) == []
    assert [a[0] for a in b.appels] == ["sejour", "bureau", "bureau"]
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.fermer()


async def test_ordre_laisse_de_cote_n_a_jamais_existe(hass, hiver, monkeypatch):
    """Entre la décision et l'envoi, une unité disparaît, puis le pilotage réel s'éteint : l'ordre n'est ni compté ni attendu, il
    repart dès que possible, et aucune unité n'est accusée de ne pas suivre."""
    b = await hiver.installer(reel=False)
    vrai, incident = pac_pur.cycle, []

    def cycle(cfg, ent, memoire):
        resultat = vrai(cfg, ent, memoire)
        if resultat[0] and incident:
            incident.pop()()
        return resultat
    monkeypatch.setattr(pac_pur, "cycle", cycle)

    def disparaitre():
        b.unites["sejour"]._attr_available = False
        b.unites["sejour"].async_write_ha_state()
    incident.append(disparaitre)
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
    await b.passer(1)
    assert b.appels == [("chambre", {"mode": "heat"}), ("chambre", {"consigne": 21.0})] and b.pilote.memoire["ordres_jour"] == 2
    assert not b.pilote.memoire["unites"][U_SEJOUR].get("ordre") and not b.pilote.memoire["unites"][U_SEJOUR].get("recents")
    assert any("Unité du séjour : ordre non envoyé, l'unité ne répond plus" in x for x in b.pilote.journal)
    await b.passer(2)
    b.unites["sejour"]._attr_available = True
    b.unites["sejour"].async_write_ha_state()
    await b.passer(1)
    assert hass.states.get(U_SEJOUR).state == "heat" and b.pilote.memoire["ordres_jour"] == len(b.appels) == 4      # sans attendre la réponse d'un ordre jamais parti
    await b.passer(40, pas=5)
    assert "pac_ne_suit_pas" not in b.reparations() and len(b.appels) == 4
    # Pilotage réel éteint juste après la décision : rien ne part, rien n'est compté.
    incident.append(lambda: b.moteur.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "off"))
    b.temperatures["bureau"] = 18.0
    await b.passer(60, pas=5)
    assert len(b.appels) == 4 and not incident and any("Unité du bureau : ordre non envoyé, simulation" in x for x in b.pilote.journal)
    await b.fermer()


async def test_annuler_rend_ordre_recents_geste_et_compte(hass, hiver):
    b = await hiver.installer()
    maintenant = dt.datetime.now(dt.timezone.utc)
    avant = {U_SEJOUR: {"ordre": {"mode": "off"}, "recents": [["h", "off", None]], "main": {"h": "h", "mode": "off"}, "vu": ["off", 20.0]}}
    b.pilote.memoire["unites"][U_SEJOUR] = {"ordre": {"mode": "heat"}, "recents": [["h", "off", None], ["i", "heat", 21.0]], "main": None, "vu": ["off", 20.0]}
    b.pilote.memoire.update(ordres_jour=9, minute={"h": maintenant.isoformat(), "n": 5})
    journal = len(b.pilote.journal)
    b.pilote._annuler([(U_SEJOUR, {"mode": "heat", "consigne": 21.0}, "l'unité ne répond plus")], copy.deepcopy(avant), {U_SEJOUR: {"mode": "off"}}, maintenant)
    assert b.pilote.memoire["unites"][U_SEJOUR] == avant[U_SEJOUR]
    assert b.pilote.memoire["ordres_jour"] == 8 and b.pilote.memoire["minute"]["n"] == 3
    assert len(b.pilote.journal) == journal + 1 and b.pilote.publication["unites"][U_SEJOUR]["raison"] == "ordre non envoyé, l'unité ne répond plus"
    await b.fermer()


# ------------------------------------------------------------------ rechargement, désactivation
async def test_rechargement_garde_memoire_et_unites(hass, hiver):
    b = await hiver.installer()
    await b.passer(10)
    n, ordres = len(b.appels), b.pilote.memoire["ordres_jour"]
    assert await hass.config_entries.async_reload(b.entree.entry_id)
    await hass.async_block_till_done()
    assert len(b.appels) == n and hass.states.get(U_SEJOUR).state == "heat"
    assert b.pilote.memoire["ordres_jour"] == ordres and len([x for x in b.pilote.journal if "restent dans leur état" in x]) == 1
    await b.passer(15)
    assert len(b.appels) == n and not any("à la main" in x for x in b.pilote.journal)
    await b.fermer()


async def test_redemarrage_sans_fausse_annonce(hass, hiver):
    """Au redémarrage, la notification « Redoux ne commande plus vos unités » ne part pas tant que l'interrupteur n'est pas relu."""
    b = await hiver.installer()
    await b.passer(5)
    await b.fermer()
    n = len(b.appels)
    assert await hass.config_entries.async_setup(b.entree.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert b.pilote.memoire["reel_prec"] is True and notification(hass, "chauffage_predictif_pac_arret") == ""
    # L'interrupteur n'est pas encore restauré : rien n'est conclu, rien n'est commandé, la mémoire des unités est intacte.
    memoire = copy.deepcopy(b.pilote.memoire)
    with b.moteur.bus.verrou:
        b.moteur.bus._reglages.entrees.pop("input_boolean.chauffage_pilotage_reel")
    assert b.moteur.valeur("input_boolean.chauffage_pilotage_reel") is None
    await b.pilote.async_cycle()
    assert b.pilote.memoire == memoire and notification(hass, "chauffage_predictif_pac_arret") == "" and len(b.appels) == n
    # Restauré « allumé » : le pilotage reprend sans un mot. Éteint ensuite par la personne : elle est prévenue.
    b.moteur.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "on")
    await b.passer(5)
    assert notification(hass, "chauffage_predictif_pac_arret") == "" and b.pilote.sans_commande == ""
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "off")
    await b.passer(1)
    assert "ne commande plus" in notification(hass, "chauffage_predictif_pac_arret")
    await b.fermer()


async def test_desactivation_previent_sans_arreter(hass, hiver):
    b = await hiver.installer()
    n = len(b.appels)
    await hass.config_entries.async_set_disabled_by(b.entree.entry_id, config_entries.ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert len(b.appels) == n and hass.states.get(U_SEJOUR).state == "heat"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "chauffage_arrete").translation_key == "chauffage_arrete_pac"


# ------------------------------------------------------------------ essai des unités
async def ouvrir_essai(hass, b):
    r = await hass.config_entries.options.async_init(b.entree.entry_id)
    assert "essai_pac" in r["menu_options"] and "pac_groupes" in r["menu_options"]
    assert not {"essai_tetes", "essai_radiateurs", "chaudiere", "tetes", "constat"} & set(r["menu_options"])
    return await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "essai_pac"})


async def test_essai_des_unites(hass, hiver, monkeypatch):
    b = await hiver.installer(reel=False)

    async def dormir(self, secondes):
        self.hass.loop.essai_t = getattr(self.hass.loop, "essai_t", 0) + secondes
        await b.pilote.async_cycle()                                              # le pilote se tait pendant l'essai
        await asyncio.sleep(0)
    monkeypatch.setattr(flux_essai_tetes.AccesHA, "dormir", dormir)
    monkeypatch.setattr(flux_essai_tetes.AccesHA, "maintenant", lambda self: getattr(self.hass.loop, "essai_t", 0))
    r = await ouvrir_essai(hass, b)
    assert r["step_id"] == "essai_pac" and "chauffer quelques minutes" in r["description_placeholders"]["texte"]
    fid = r["flow_id"]
    r = await hass.config_entries.options.async_configure(fid, {"tetes": [TETE_SEJOUR], "proche": False})
    assert r["errors"] == {"base": "essai_pac_pas_pres"}
    r = await hass.config_entries.options.async_configure(fid, {"tetes": [TETE_SEJOUR], "proche": True})
    r = await terminer(hass, r)
    assert r["step_id"] == "essai_pac_rapport"
    texte = r["description_placeholders"]["texte"]
    assert texte.startswith("Réussi : Unité du séjour. L'unité a pris l'ordre") and texte.endswith("Elle a retrouvé son état d'avant.")
    assert [a[1] for a in b.appels] == [{"mode": "heat"}, {"consigne": 20.0}, {"consigne": 20.0}, {"mode": "off"}]
    assert b.pilote.memoire["ordres_jour"] >= 4 and not any("à la main" in x for x in b.pilote.journal)
    r = await hass.config_entries.options.async_configure(fid, {})
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["data"]["essai_tetes"]["resultats"][TETE_SEJOUR]["etat"] == "reussi"
    await hass.async_block_till_done()
    await b.fermer()


async def test_essai_refuse(hass, hiver):
    b = await hiver.installer(reel=False)
    b.unites["bureau"].regler(mode="cool")
    r = await ouvrir_essai(hass, b)
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "essai_pac_mode_oppose"
    b.unites["bureau"].regler(mode="off")
    b.dehors = 27.0
    await b.passer(5)
    r = await ouvrir_essai(hass, b)
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "essai_pac_trop_chaud"
    b.moteur.ecrire_reglage("input_boolean.chauffage_pilotage_reel", "on")
    r = await ouvrir_essai(hass, b)
    assert r["reason"] == "essai_pac_pilotage_actif" and b.appels == []
    await hass.async_block_till_done(wait_background_tasks=True)
    await b.fermer()


# ------------------------------------------------------------------ assistant, Configurer, fonctions
def ajouter_unite(hass, objet, zone_id, modes=("off", "heat", "cool"), **attributs):
    ligne = er.async_get(hass).async_get_or_create("climate", "unites_test", objet, suggested_object_id=objet)
    er.async_get(hass).async_update_entity(ligne.entity_id, area_id=zone_id)
    hass.states.async_set(ligne.entity_id, "off", {"hvac_modes": list(modes), "friendly_name": objet, **attributs})
    return ligne.entity_id


def champs(r):
    return [str(k) for k in r["data_schema"].schema]


async def aller_a_la_piece(hass, simple=False):
    preparer_maison(hass)
    zone_id = ar.async_get(hass).async_get_area_by_name("Séjour").id
    hass.states.async_set("climate.test_tete_sejour", "heat", {"hvac_modes": ["heat", "off"], "hvac_action": "idle"})     # tête thermostatique, à pile
    pile = er.async_get(hass).async_get_or_create("sensor", "test", "pile", suggested_object_id="test_tete_pile",
                                                  device_id=er.async_get(hass).async_get("climate.test_tete_sejour").device_id)
    hass.states.async_set(pile.entity_id, "80", {"device_class": "battery"})
    unites = [ajouter_unite(hass, "mur_1", zone_id), ajouter_unite(hass, "mur_2", None)]
    if simple:
        ajouter_unite(hass, "simple", zone_id, modes=("off", "heat"))
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r, "pac")
    assert r["step_id"] == "meteo"                                                # ni chaudière, ni gaz, ni têtes
    r = await etape(hass, fid, {"previsions": "weather.test_meteo", "avance": {}})
    r = await etape(hass, fid, {"confort": 21, "eco": 17, "absent": 14, "hors_gel": 10})
    r = await etape(hass, fid, {"pieces": ["sejour"]})
    assert r["step_id"] == "piece_pac"
    return fid, r, zone_id, unites


def saisie(zone_id, unites):
    return {"nom": "séjour", "zone_ha": zone_id, "unites": unites, "options_piece": {"douche": False, "occupation_nuit": False},
            "avance_piece": {}, "fenetres_section": {"fenetres": [{"orientation": "SO", "largeur": 150, "hauteur": 200}]}}


async def test_assistant_complet(hass, services_simules):
    fid, r, zone_id, (mur_1, mur_2) = await aller_a_la_piece(hass)
    assert "unites" in champs(r) and not {"relais", "appareils_tetes"} & set(champs(r))
    cle = next(k for k in r["data_schema"].schema if str(k) == "unites")
    assert cle.description["suggested_value"] == [mur_1]                         # l'unité de la même pièce de HA est déjà choisie
    selecteur = r["data_schema"].schema[cle].config
    assert selecteur["include_entities"] == [mur_1, mur_2]                       # la tête thermostatique est écartée
    r = await etape(hass, fid, saisie(zone_id, []))
    assert r["step_id"] == "piece_pac" and r["errors"] == {"unites": "unites_manquantes"}
    r = await etape(hass, fid, saisie(zone_id, [mur_1, mur_2]))
    assert r["step_id"] == "pac_groupes"
    r = await etape(hass, fid, {"plusieurs_groupes": True})
    assert r["step_id"] == "pac_regroupement"
    r = await etape(hass, fid, {"groupe_2": [mur_2], "groupe_3": [mur_2], "groupe_4": []})
    assert r["step_id"] == "pac_regroupement" and r["errors"] == {"groupe_3": "unite_deux_groupes"}
    r = await etape(hass, fid, {"groupe_2": [mur_2], "groupe_3": [], "groupe_4": []})
    assert r["step_id"] == "zones_choix"
    r = await etape(hass, fid, {"mode": "toutes"})
    r = await etape(hass, fid, {"mode": "existant"})
    r = await etape(hass, fid, {"calendrier": "calendar.test_cal"})
    assert r["step_id"] == "options" and "gaz_section" not in champs(r)
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False, "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["type_chauffage"] == "pac" and entree.options["emetteur"] == "radiateurs"
    assert entree.options["chaudiere"] == {"commande": "aucune"} and entree.options["tetes"]["role"] == "consigne"
    assert entree.options["pac"] == {"groupes": {"2": [mur_2]}, "clim": {"active": False}}
    piece = next(s for s in entree.subentries.values() if s.subentry_type == "piece")
    assert piece.data["unites_pac"] == [mur_1, mur_2] and [t["nom"] for t in piece.data["tetes"]] == ["Unité du séjour", "Unité 2 du séjour"]
    assert chauffage_fiche.charger(moteur_ha.fiche_depuis_entree(entree))[1] == []
    await hass.async_block_till_done()
    assert hass.states.get(TETE_SEJOUR) is not None and entree.runtime_data.observation
    # Reconfigurer la pièce : ses unités sont proposées, une tête thermostatique est refusée.
    manager = hass.config_entries.subentries
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": piece.subentry_id})
    assert r["step_id"] == "piece_pac"
    donnees = dict(saisie(zone_id, [mur_1]), zone="JOUR")
    r = await manager.async_configure(r["flow_id"], donnees)
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reconfigure_successful", r
    await hass.async_block_till_done()
    piece = next(s for s in entree.subentries.values() if s.subentry_type == "piece")
    assert piece.data["unites_pac"] == [mur_1] and "role_tetes" not in piece.data
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_retour_en_arriere_oublie_les_groupes_d_une_unite_retiree(hass, services_simules):
    """Une unité rangée dans un second groupe extérieur, puis retirée de sa pièce par un retour en arrière, ne laisse pas de trace."""
    fid, r, zone_id, (mur_1, mur_2) = await aller_a_la_piece(hass)
    r = await etape(hass, fid, saisie(zone_id, [mur_1, mur_2]))
    r = await etape(hass, fid, {"plusieurs_groupes": True})
    r = await etape(hass, fid, {"groupe_2": [mur_2], "groupe_3": [], "groupe_4": []})
    for attendu in ("pac_regroupement", "pac_groupes", "piece_pac"):
        r = await etape(hass, fid, {"revenir": True})
        assert r["step_id"] == attendu
    r = await etape(hass, fid, saisie(zone_id, [mur_1]))
    assert r["step_id"] == "zones_choix"
    for reponse in ({"mode": "toutes"}, {"mode": "existant"}, {"calendrier": "calendar.test_cal"},
                    {"humidite": False, "volets": False, "essais": True, "piles": False, "notifications": []}):
        r = await etape(hass, fid, reponse)
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["options"]["pac"] == {"groupes": {}, "clim": {"active": False}}
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(hass.config_entries.async_entries(DOMAIN)[0].entry_id)


async def test_unite_qui_n_annonce_que_le_chauffage_choisie_a_la_main(hass, services_simules):
    """Elle n'est pas proposée d'office (elle ressemble à une tête), mais la personne peut la choisir ; une tête à pile n'est pas dans la liste."""
    fid, r, zone_id, (mur_1, mur_2) = await aller_a_la_piece(hass, simple=True)
    cle = next(k for k in r["data_schema"].schema if str(k) == "unites")
    assert cle.description["suggested_value"] == [mur_1]
    assert r["data_schema"].schema[cle].config["include_entities"] == [mur_1, mur_2, "climate.simple"]
    r = await etape(hass, fid, saisie(zone_id, ["climate.simple"]))
    assert r["step_id"] == "zones_choix", r


async def test_une_seule_unite_pas_de_question_sur_les_groupes(hass, services_simules):
    fid, r, zone_id, (mur_1, _mur_2) = await aller_a_la_piece(hass)
    r = await etape(hass, fid, saisie(zone_id, [mur_1]))
    assert r["step_id"] == "zones_choix"


async def test_configurer_groupes_mise_en_service_et_fonction_clim(hass, ete):
    b = await ete.installer(reel=False)
    r = await hass.config_entries.options.async_init(b.entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mise_en_service"})
    assert r["step_id"] == "mise_en_service_pac" and "programmations_eteintes" in champs(r) and "relais_pose" not in champs(r)
    hass.config_entries.options.async_abort(r["flow_id"])
    r = await hass.config_entries.options.async_init(b.entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "pac_groupes"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"plusieurs_groupes": True})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"groupe_2": [U_BUREAU], "groupe_3": [], "groupe_4": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert b.pilote.voisines(U_SEJOUR) == [U_CHAMBRE]
    # Fonction « Climatisation » : activée depuis le panneau, elle ajoute ses deux températures et garde les groupes.
    lu = await hass.services.async_call(DOMAIN, "fonctions_lire", {}, blocking=True, return_response=True)
    cles = [f["cle"] for f in lu["fonctions"]]
    assert "clim" in cles and "gaz" not in cles and next(f for f in lu["fonctions"] if f["cle"] == "clim")["active"] is False
    await hass.services.async_call(DOMAIN, "fonction_regler", {"cle": "clim", "active": True}, blocking=True, return_response=True)
    await hass.async_block_till_done()
    assert b.entree.options["pac"] == {"groupes": {"2": [U_BUREAU]}, "clim": {"active": True}}
    assert hass.states.get("number.chauffage_predictif_clim_confort").state == "26.0" and hass.states.get("number.chauffage_predictif_clim_eco").state == "28.0"
    await b.fermer()


# ------------------------------------------------------------------ textes
INTERDITS = re.compile(r"\btêtes?\b|chaudière|\bvannes?\b|plancher|radiateur|\brelais\b|\bNone\b|\bclimate\.|\bmoteur\b", re.I)
EXEMPTES = ("besoins", "user", "presentation", "fin")


async def test_textes_de_l_assistant(hass, services_simules):
    fid, r, zone_id, unites = await aller_a_la_piece(hass)
    section = FR["config"]["step"]
    fautes = []
    for saisir in (saisie(zone_id, unites), {"plusieurs_groupes": True}, {"groupe_2": [unites[1]], "groupe_3": [], "groupe_4": []}, {"mode": "toutes"}):
        texte = textes_ecran(section, r)
        fautes += ["%s : %s" % (r["step_id"], m.group(0)) for m in INTERDITS.finditer(texte)]
        r = await etape(hass, fid, saisir)
        assert not r.get("errors"), r
    assert fautes == []


async def test_panneau_rendu_et_sans_mot_des_autres_types(hass, hiver):
    b = await hiver.installer()
    conf = tableau.configuration_depuis_entree(b.entree, b.moteur)
    vue = next(v for v in conf["views"] if v["title"] == "Pompe à chaleur")
    textes = [Template(c["content"], hass).async_render() for c in vue["cards"] if c["type"] == "markdown"]
    tout = "\n".join(textes)
    assert "**Chauffage** : besoin de chaleur" in tout and "**Unité du séjour** : chauffage à 21 °C" in tout and "4 depuis minuit, 240 au plus par jour" in tout
    assert "Aucun ordre ne part" not in tout and not INTERDITS.search(tout), tout
    fautes = []
    # Toutes les cartes à gabarit des autres onglets, telles qu'elles s'affichent.
    pieces = ""
    for v in conf["views"]:
        for texte in toutes_les_chaines(v):
            if "{%" in texte or "{{" in texte:
                rendu = str(Template(texte, hass).async_render())
                pieces += rendu if v["title"] == "Pièces" else ""
                fautes += ["%s : %s dans « %s »" % (v["title"], m.group(0), rendu[max(0, m.start() - 40):m.end() + 40]) for m in INTERDITS.finditer(rendu)]
    assert "- **Unité du séjour** : chauffage à 21 °C" in pieces and "_Chauffage : T=18.0 °C, cible 21.0 °C : chauffe._" in pieces, pieces
    for v in conf["views"]:
        for texte in toutes_les_chaines(v):
            if "{%" not in texte and "{{" not in texte and "sensor." not in texte and "/schemas/presentation" not in texte:
                fautes += ["%s : %s" % (v["title"], m.group(0)) for m in INTERDITS.finditer(texte)]
    assert fautes == []
    section = FR["options"]["step"]
    for nom in ("meteo", "calendrier", "pac_groupes", "options", "mode", "mise_en_service", "volets", "memoire"):
        r = await hass.config_entries.options.async_init(b.entree.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": nom})
        if r["type"] is FlowResultType.FORM:
            fautes += ["%s : %s" % (r["step_id"], m.group(0)) for m in INTERDITS.finditer(textes_ecran(section, r))]
            hass.config_entries.options.async_abort(r["flow_id"])
    assert fautes == []
    await b.fermer()


def test_reparations_francais_simple():
    for cle in pac.IDS_REPARATIONS + ("chauffage_arrete_pac", "commande_concurrente_pac", "tete_echouee_pac"):
        texte = json.dumps(FR["issues"][cle], ensure_ascii=False)
        assert not INTERDITS.search(texte.replace("{tete}", "")) and "—" not in texte and "**À faire" in texte or cle == "commande_concurrente_pac", cle


def test_essai_pac_attentes():
    assert essai_pac.ATTENTE_S == {True: pac_pur.CONFIRMATION_MIN[True] * 60, False: pac_pur.CONFIRMATION_MIN[False] * 60}
    assert pac.clim({})["active"] is False
