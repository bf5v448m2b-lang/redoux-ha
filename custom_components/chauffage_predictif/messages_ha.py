"""Réglages des messages du téléphone dans Home Assistant : appliqués à chaque envoi du moteur, sans le modifier.

`traiter` est appelé depuis le fil du moteur : il ne lit que des options immuables, et la boucle fait le reste."""
import copy
import datetime as dt
import logging

from homeassistant.components import persistent_notification
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import fil_ha, langues, messages_pur
from .const import CLE_SANS_RECHARGEMENT, DOMAIN

_LOGGER = logging.getLogger(__name__)

CLE_OPTIONS = "messages"
CLE_STORE, VERSION_STORE = DOMAIN + ".messages", 1
PERIODE = dt.timedelta(minutes=1)


def ecrire(hass, entry, section, valeurs):
    """Écrit des réglages dans une section des options, sans recharger l'intégration."""
    options = copy.deepcopy(dict(entry.options))
    options[section] = dict(options.get(section) or {}, **valeurs)
    if options != dict(entry.options):
        hass.data[CLE_SANS_RECHARGEMENT] = int(hass.data.get(CLE_SANS_RECHARGEMENT) or 0) + 1
        hass.config_entries.async_update_entry(entry, options=options)


def traduits(hass, domaine, donnees):
    """Données d'une notification, titre et texte dans la langue de Home Assistant. Les autres appels ne changent pas."""
    traduire = langues.de(hass, DOMAIN)
    if not traduire.actif or domaine not in ("notify", "persistent_notification") or not isinstance(donnees, dict):
        return donnees
    return dict(donnees, **{c: traduire(donnees[c]) for c in ("title", "message") if isinstance(donnees.get(c), str)})


def afficher(hass, texte, titre, identifiant):
    """Notification dans Home Assistant, dans sa langue."""
    traduire = langues.de(hass, DOMAIN)
    persistent_notification.async_create(hass, traduire(texte), title=traduire(titre), notification_id=identifiant)


def voulus(options):
    """Les réglages n'ont de sens que si un téléphone est choisi."""
    return bool(((options or {}).get("notifications") or {}).get("services"))


class PiloteMessages:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.attente = []
        self._jumelles = {}                # (titre, message) -> identifiant de la notification affichée dans Home Assistant
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self._abonnes = []

    async def async_charger(self):
        contenu = await self._store.async_load()
        self.attente = list((contenu or {}).get("attente") or [])
        self.entry.async_on_unload(async_track_time_interval(self.hass, self._passer, PERIODE))

    # ------------------------------------------------------------------ réglages
    def valeur(self, cle):
        return messages_pur.valeur(self.entry.options.get(CLE_OPTIONS), cle)

    @callback
    def regler(self, cle, valeur):
        """Écrit un réglage sans recharger l'intégration."""
        if valeur == self.valeur(cle):
            return
        ecrire(self.hass, self.entry, CLE_OPTIONS, {cle: valeur})
        for rappel in list(self._abonnes):
            rappel()
        self._passer()

    def abonner(self, rappel):
        self._abonnes.append(rappel)
        return lambda: self._abonnes.remove(rappel) if rappel in self._abonnes else None

    # ------------------------------------------------------------------ messages du moteur
    def _decider(self, titre):
        return messages_pur.decider(self.entry.options.get(CLE_OPTIONS), messages_pur.famille(titre), dt_util.now().strftime("%H:%M"))

    def traiter(self, domaine, service, donnees):
        """Données de l'appel, adaptées, ou None s'il ne doit pas partir maintenant."""
        if domaine == "persistent_notification":
            identifiant = donnees.get("notification_id")
            if service == "create" and identifiant is not None:
                if len(self._jumelles) > 100:
                    self._jumelles = {}
                self._jumelles[(donnees.get("title"), donnees.get("message"))] = identifiant
            elif service == "dismiss" and identifiant is not None:
                fil_ha.sur_la_boucle(self.hass, self._oublier, identifiant)
            return donnees
        if domaine != "notify" or not donnees.get("message"):
            return donnees
        decision = self._decider(donnees.get("title"))
        if decision == "attendre":
            fil_ha.sur_la_boucle(self.hass, self._retenir, service, dict(donnees),
                                 self._jumelles.get((donnees.get("title"), donnees["message"])))
            return None
        return None if decision == "non" else messages_pur.habiller(service, donnees, decision)

    @callback
    def _retenir(self, service, donnees, identifiant):
        self.attente = messages_pur.mettre_en_attente(self.attente, service, donnees, identifiant)
        self._sauver()

    @callback
    def _oublier(self, identifiant):
        reste = messages_pur.oublier(self.attente, identifiant)
        if len(reste) != len(self.attente):
            self.attente = reste
            self._sauver()

    def _sauver(self):
        self.hass.async_create_task(self._store.async_save({"attente": self.attente}))

    @callback
    def _passer(self, _maintenant=None):
        """Fin de la plage, ou plage éteinte : les messages retenus partent."""
        if not self.attente:
            return
        reste = []
        for m in self.attente:
            decision = self._decider(m["donnees"].get("title"))
            if decision == "attendre":
                reste.append(m)
            elif decision != "non" and self.hass.services.has_service("notify", m["service"]):
                self.hass.async_create_task(self._envoyer(m["service"], messages_pur.habiller(m["service"], m["donnees"], decision)))
        if len(reste) != len(self.attente):
            self.attente = reste
            self._sauver()

    async def _envoyer(self, service, donnees):
        try:
            await self.hass.services.async_call("notify", service, traduits(self.hass, "notify", donnees), blocking=True)
        except Exception as erreur:
            _LOGGER.warning("message retenu non envoyé au téléphone : %s", erreur)
