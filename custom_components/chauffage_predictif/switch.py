"""Interrupteurs : chauffage général, pilotage réel (verrouillé tant que la mise en service n'est pas faite)…"""
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from . import descriptions, entites_messages, fonctions, mise_en_service, pac, reglages, volets_pur
from .const import DOMAIN, MODE_ACTIF
from .entite import EntiteChauffage, EntiteReglage, appareil_principal, nettoyer_registre

INTERVALLE_DISPONIBILITE_S = 60     # relecture de la disponibilité du pilotage réel (autre moteur devenu muet)


class InterrupteurChauffage(EntiteReglage, SwitchEntity):
    def __init__(self, entry, moteur, ligne):
        suffixe, nom, icone, categorie = ligne
        super().__init__(entry, moteur, "switch", suffixe, nom, appareil_principal(entry), categorie, icone)
        self._suffixe = suffixe

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.moteur.valeur(self.nom_reglage) is None:     # comme une aide « interrupteur » à sa création
            self.moteur.ecrire_reglage(self.nom_reglage, "off")
        if self._suffixe == "pilotage_reel":
            # Disponibilité recalculée quand l'autre moteur change d'état (passage en simulation : sinon
            # l'interrupteur restait indisponible) et chaque minute (l'autre moteur muet depuis une heure ne bloque plus).
            from datetime import timedelta
            from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
            from . import flux_pur
            self.async_on_remove(async_track_state_change_event(
                self.hass, [flux_pur.NOM_ETAT_PYSCRIPT], self._sur_autre_moteur))
            self.async_on_remove(async_track_time_interval(
                self.hass, self._sur_autre_moteur, timedelta(seconds=INTERVALLE_DISPONIBILITE_S)))

    @callback
    def _sur_autre_moteur(self, _evenement):
        if self.available != self._disponible_publie():
            self.async_write_ha_state()

    def _disponible_publie(self):
        etat = self.hass.states.get(self.entity_id)
        return etat is not None and etat.state != "unavailable"

    @property
    def available(self):
        if self._suffixe == "pilotage_reel":
            return descriptions.pilotage_reel_disponible(self.entry.options, self.entry.options.get("mode") == MODE_ACTIF,
                                                         mise_en_service.tetes_de_entree(self.entry),
                                                         autre_moteur=descriptions.autre_moteur_recent(self.hass))
        return True

    @property
    def is_on(self):
        return str(self.moteur.valeur(self.nom_reglage)) == "on"

    async def async_turn_on(self, **kwargs):
        if self._suffixe == "pilotage_reel" and descriptions.autre_moteur_recent(self.hass):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="pilotage_reel_autre_moteur")
        self.moteur.ecrire_reglage(self.nom_reglage, "on")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.moteur.ecrire_reglage(self.nom_reglage, "off")
        self.async_write_ha_state()


class InterrupteurOptionPiles(EntiteChauffage, SwitchEntity):
    """Suivi des piles : option `piles` de l'entrée (la modification recharge l'entrée une fois)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "suivi_piles", "suivi_piles", appareil_principal(entry),
                         descriptions.CONFIG, "mdi:battery-heart-variant")

    @property
    def is_on(self):
        return descriptions.option_active(descriptions.OPTION_PILES, self.entry.options)

    async def async_turn_on(self, **kwargs):
        await reglages.changer_option(self.hass, self.entry, descriptions.OPTION_PILES, True)

    async def async_turn_off(self, **kwargs):
        await reglages.changer_option(self.hass, self.entry, descriptions.OPTION_PILES, False)


class InterrupteurVolets(EntiteChauffage, SwitchEntity):
    """Pilotage réel des volets : éteint par défaut ; refusé si un autre système pilote déjà les volets."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "pilotage_reel_volets", "pilotage_reel_volets", appareil_principal(entry),
                         None, "mdi:window-shutter-auto")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        self.async_write_ha_state()

    @property
    def is_on(self):
        return self.moteur.volets.pilotage_reel_voulu

    async def async_turn_on(self, **kwargs):
        if not await self.moteur.volets.async_regler_pilotage_reel(True):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="volets_autre_pilote")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.moteur.volets.async_regler_pilotage_reel(False)
        self.async_write_ha_state()


class InterrupteurPac(EntiteChauffage, SwitchEntity):
    """Réglage de l'onglet « Pompe à chaleur » : rangé dans les options, changé sans recharger l'intégration."""

    def __init__(self, entry, moteur, cle):
        super().__init__(entry, moteur, "switch", "pac_" + cle, "pac_" + cle, appareil_principal(entry), None, ICONES_PAC[cle])
        self._cle = cle

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.pac.abonner(self.async_write_ha_state))

    @property
    def is_on(self):
        return self.moteur.pac.reglage(self._cle)

    async def async_turn_on(self, **kwargs):
        await self.moteur.pac.async_regler(self._cle, True)

    async def async_turn_off(self, **kwargs):
        await self.moteur.pac.async_regler(self._cle, False)


class ConseilsAeration(EntiteChauffage, SwitchEntity):
    """Prévision du soir et messages pour ouvrir ou refermer les fenêtres, pendant la protection contre la chaleur."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "aeration", "aeration", appareil_principal(entry), descriptions.CONFIG, "mdi:window-open-variant")

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.aeration.abonner(self.async_write_ha_state))

    @property
    def is_on(self):
        return self.moteur.aeration.active

    async def async_turn_on(self, **kwargs):
        self.moteur.aeration.activer(True)

    async def async_turn_off(self, **kwargs):
        self.moteur.aeration.activer(False)


class AnticiperChaleur(EntiteChauffage, SwitchEntity):
    """Conseils d'aération : chaleur cherchée sur 7 jours au lieu de 48 heures."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "aeration_anticiper", "aeration_anticiper", appareil_principal(entry), descriptions.CONFIG,
                         "mdi:calendar-week")

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.aeration.abonner(self.async_write_ha_state))

    @property
    def is_on(self):
        return self.moteur.aeration.anticipe

    async def async_turn_on(self, **kwargs):
        self.moteur.aeration.anticiper(True)

    async def async_turn_off(self, **kwargs):
        self.moteur.aeration.anticiper(False)


class ConfortTemporaire(EntiteChauffage, SwitchEntity):
    """Confort tout de suite dans une zone, pour la durée réglée ; allumé aussi quand une présence l'a déclenché. L'éteindre rend la
    zone à son programme."""

    def __init__(self, entry, moteur, code, nom):
        super().__init__(entry, moteur, "switch", "confort_temporaire_" + code.lower(), None, appareil_principal(entry), None, "mdi:sofa-single")
        self._attr_translation_key = None
        self._attr_name = self.traduire("Confort temporaire : " + nom)
        self._code = code

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.presence.abonner(self.async_write_ha_state))

    @property
    def is_on(self):
        return self.moteur.presence.en_cours(self._code) is not None

    @property
    def extra_state_attributes(self):
        periode = self.moteur.presence.en_cours(self._code)
        return {"explication": self.moteur.presence.texte(self._code), "fin": None if periode is None else periode[1].isoformat()}

    async def async_turn_on(self, **kwargs):
        self.moteur.presence.demander(self._code)

    async def async_turn_off(self, **kwargs):
        self.moteur.presence.annuler(self._code)


class InterrupteurUnite(EntiteChauffage, SwitchEntity):
    """Pilotage d'une unité par Redoux ; éteint, elle est entièrement à la personne."""

    def __init__(self, entry, moteur, unite, rang, appareil):
        super().__init__(entry, moteur, "switch", "pac_piloter_%s_%d" % (unite.piece, rang), "pac_piloter", appareil, None, "mdi:air-conditioner")
        self._attr_translation_key = None
        self._attr_name = self.traduire("Piloter l'" + unite.nom[:1].lower() + unite.nom[1:])
        self._unite = unite.entite

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.pac.abonner(self.async_write_ha_state))

    @property
    def is_on(self):
        return pac.unite_pilotee(self.entry.options, self._unite)

    async def async_turn_on(self, **kwargs):
        await self.moteur.pac.async_piloter(self._unite, True)

    async def async_turn_off(self, **kwargs):
        await self.moteur.pac.async_piloter(self._unite, False)


ICONES_PAC = {"clim_auto": "mdi:snowflake-check", "reprise_confort": "mdi:restart", "nuit_discrete": "mdi:fan-clock"}


class InterrupteurFonctionVolets(EntiteChauffage, SwitchEntity):
    """Une fonction des volets (ouverture du matin, protection solaire, chaînes…) : valeur rangée dans les options des
    volets, changée sans recharger l'intégration et lue à chaque passage du pilotage."""

    def __init__(self, entry, moteur, cle):
        suffixe = "volets_fonction_" + cle
        super().__init__(entry, moteur, "switch", suffixe, suffixe, appareil_principal(entry), None, ICONES_FONCTIONS.get(cle))
        self._cle = cle
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        self.async_write_ha_state()

    @property
    def is_on(self):
        return self.moteur.volets.fonction_active(self._cle)

    async def async_turn_on(self, **kwargs):
        await self.moteur.volets.async_regler_fonction(self._cle, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.moteur.volets.async_regler_fonction(self._cle, False)
        self.async_write_ha_state()


class InterrupteurPiloterVolets(EntiteChauffage, SwitchEntity):
    """Case « Piloter les volets » : coche ou décoche le réglage (l'intégration se recharge, les entités changent)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "piloter_volets", "piloter_volets", appareil_principal(entry), None,
                         "mdi:window-shutter-cog")

    @property
    def is_on(self):
        return self.moteur.volets.actif

    async def async_turn_on(self, **kwargs):
        if not self.moteur.volets.regler_piloter(True):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="volets_aucun_choisi_interrupteur")

    async def async_turn_off(self, **kwargs):
        self.moteur.volets.regler_piloter(False)


ICONES_FONCTIONS = {"matin": "mdi:window-shutter-open", "soir": "mdi:window-shutter", "solaire": "mdi:weather-sunny",
                    "humain": "mdi:hand-back-right", "absence": "mdi:home-export-outline", "presence": "mdi:motion-sensor",
                    "chaine_matin": "mdi:link-variant",
                    "chaine_soir": "mdi:link-variant"}


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = []
    if descriptions.option_active(fonctions.VOLETS, entry.options) and moteur.volets.declares:   # lecture des volets active, au moins un volet
        entites.append(InterrupteurPiloterVolets(entry, moteur))
        for cle in volets_pur.CLES_FONCTIONS:
            entites.append(InterrupteurFonctionVolets(entry, moteur, cle))
    if moteur.volets.actif:
        entites.append(InterrupteurVolets(entry, moteur))
    for ligne in descriptions.INTERRUPTEURS:
        if descriptions.option_active(descriptions.OPTION_DE_L_INTERRUPTEUR.get(ligne[0]), entry.options):
            entites.append(InterrupteurChauffage(entry, moteur, ligne))
    entites.append(InterrupteurOptionPiles(entry, moteur))
    entites += entites_messages.creer(entites_messages.Plage, entry, moteur, entites_messages.INTERRUPTEURS)
    entites += [ConseilsAeration(entry, moteur), AnticiperChaleur(entry, moteur)]
    entites += [ConfortTemporaire(entry, moteur, code, nom) for code, nom in moteur.presence.zones]
    if moteur.pac is not None:
        entites += [InterrupteurPac(entry, moteur, cle) for cle in ("reprise_confort", "nuit_discrete")]
        if moteur.pac.clim["active"]:
            entites.append(InterrupteurPac(entry, moteur, "clim_auto"))
        rangs = {}
        for unite in moteur.pac.unites:
            rangs[unite.piece] = rangs.get(unite.piece, 0) + 1
            entites.append(InterrupteurUnite(entry, moteur, unite, rangs[unite.piece], appareil_principal(entry)))
    async_add_entities(entites)
    nettoyer_registre(hass, entry, "switch", set(e._attr_unique_id for e in entites))
