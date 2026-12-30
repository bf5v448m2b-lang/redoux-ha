"""Délestage des radiateurs électriques dans Home Assistant : lit le compteur, appelle `delestage_pur`, et fait suivre les relais.

Les têtes virtuelles (`climate.py`) gardent l'ordre du moteur ; elles demandent ici si leur radiateur peut chauffer. Pendant une
attente, la tête dit qu'elle ne chauffe pas : le moteur n'apprend rien de ce temps-là. Ses alertes « ne suit pas » et « sans effet »
n'ont alors pas d'objet et ne sont pas envoyées."""
import datetime as dt
import logging

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import delestage_pur, descriptions, radiateurs_electriques, reparations

_LOGGER = logging.getLogger(__name__)

CLE_OPTIONS = "delestage"
PERIODE = dt.timedelta(seconds=30)
ID_COMPTEUR = "delestage_compteur_muet"
FACTEURS = {"W": 1.0, "VA": 1.0, "kW": 1000.0, "kVA": 1000.0, "mW": 0.001, "MW": 1000000.0}
SILENCE_APRES_H = 2.0                      # alertes du moteur sans objet pendant une attente et peu après
TEMPERATURE_GEL_C = 8.0


def section(options):
    valeur = (options or {}).get(CLE_OPTIONS)
    return dict(valeur) if hasattr(valeur, "get") else {}


def voulu(options):
    s = section(options)
    return radiateurs_electriques.est_electrique(options) and bool(s.get("active") and s.get("compteur") and s.get("limite_w"))


def watts(etat):
    """Puissance lue en watts, ou None."""
    if etat is None:
        return None
    try:
        valeur = float(etat.state)
    except (TypeError, ValueError):
        return None
    facteur = FACTEURS.get(str(etat.attributes.get("unit_of_measurement") or "W").strip())
    return None if facteur is None or valeur != valeur else max(0.0, valeur * facteur)


def creer(hass, entry, moteur):
    return Delestage(hass, entry, moteur) if voulu(entry.options) else None


class Delestage:
    """Un objet par entrée ; `entry.runtime_data.delestage`, None si la fonction est éteinte."""

    def __init__(self, hass, entry, moteur):
        s = section(entry.options)
        self.hass, self.entry, self.moteur = hass, entry, moteur
        self.compteur = s["compteur"]
        self.cfg = {"limite_w": float(s["limite_w"]), "puissance_w": float(s.get("puissance_w") or delestage_pur.PUISSANCE_DEFAUT_W)}
        self.memoire = {}
        self.resultat = {"eteints": set(), "raison": "", "aveugle": False, "disponible_w": None}
        self.recents = ()                  # ((nom, clé de pièce), ...) mis en attente depuis peu : lu par le fil du moteur
        self._vus = {}
        self._radiateurs = {}              # {identifiant de la tête: tête virtuelle}
        self._tenus = set()                # radiateurs que nous avons mis en attente, et pas encore rendus
        self._abonnes = []
        self._aveugle_depuis = None

    def brancher(self):
        """À la fin du chargement : les têtes sont créées."""
        self.entry.async_on_unload(async_track_state_change_event(self.hass, [self.compteur], self._passer))
        self.entry.async_on_unload(async_track_time_interval(self.hass, self._passer, PERIODE))
        self.entry.async_on_unload(lambda: reparations.effacer(self.hass, ID_COMPTEUR))
        self._passer()

    def abonner(self, rappel):
        self._abonnes.append(rappel)
        return lambda: self._abonnes.remove(rappel) if rappel in self._abonnes else None

    def inscrire(self, tete):
        self._radiateurs[tete.entity_id] = tete
        return lambda: self._radiateurs.pop(tete.entity_id, None)

    def en_attente(self, tete):
        return tete.entity_id in self.resultat["eteints"]

    def peut_chauffer(self, tete):
        """Demandé par la tête juste avant de fermer son relais."""
        self._calculer(tete)
        return not self.en_attente(tete)

    def _calculer(self, demandeur=None):
        """Un radiateur ne compte que s'il chauffe, s'il attend à cause de nous, ou s'il demande à l'instant : un relais ouvert à la
        main ou par une coupure de courant n'est pas refermé d'ici. En simulation, un radiateur allumé par un autre chauffage n'est
        ni coupé ni rallumé."""
        etat, maintenant = self.hass.states.get(self.compteur), dt_util.utcnow()
        zones = (self.moteur.attributs(descriptions.interne("regulateur")) or {}).get("zones") or {}
        radiateurs = {}
        for ident, tete in self._radiateurs.items():
            t, cible = tete.current_temperature, (zones.get(tete.piece) or {}).get("cible_optimisee")
            suivi = tete.commandee and (tete is demandeur or tete.relais_ferme_reel or ident in self._tenus)
            radiateurs[ident] = {"voulu": suivi and tete.available and tete.relais_voulu(), "allume": tete.relais_ferme_reel,
                                 "besoin": cible - t if isinstance(cible, (int, float)) and t is not None else None,
                                 "gel": t is not None and t < TEMPERATURE_GEL_C}
        self.resultat = delestage_pur.decider(
            self.cfg, {"maintenant": maintenant, "conso_w": watts(etat), "mesure": None if etat is None else etat.last_reported,
                       "radiateurs": radiateurs}, self.memoire)
        self._tenus |= self.resultat["eteints"]
        for ident in self.resultat["eteints"]:
            self._vus[ident] = maintenant
        self._vus = {i: h for i, h in self._vus.items() if (maintenant - h).total_seconds() < SILENCE_APRES_H * 3600 and i in self._radiateurs}
        self.recents = tuple((self._radiateurs[i].nom_usage, self._radiateurs[i].piece) for i in self._vus)
        self._signaler(maintenant)

    def _signaler(self, maintenant):
        if not self.resultat["aveugle"]:
            self._aveugle_depuis = None
            reparations.effacer(self.hass, ID_COMPTEUR)
            return
        self._aveugle_depuis = self._aveugle_depuis or maintenant
        if (maintenant - self._aveugle_depuis).total_seconds() >= delestage_pur.MESURE_VIEILLE_MIN * 60:
            reparations.signaler(self.hass, ID_COMPTEUR, ID_COMPTEUR, True)

    @callback
    def _passer(self, *_arguments):
        if self.moteur.observation:
            return                         # observation : aucun relais n'est commandé
        self._calculer()
        rendus, self._tenus = self._tenus - self.resultat["eteints"], set(self.resultat["eteints"])
        for ident, tete in list(self._radiateurs.items()):
            if ident in rendus or (ident in self._tenus and tete.relais_ferme_reel):
                self.hass.async_create_task(tete.suivre_delestage())
        for rappel in list(self._abonnes):
            rappel()

    def adapter_appel(self, domaine, donnees):
        """Alertes du moteur sans objet pour un radiateur mis en attente. Appelé depuis le fil du moteur : ne lit que `recents`."""
        if domaine not in ("persistent_notification", "notify") or not self.recents:
            return donnees
        titre, message = str((donnees or {}).get("title") or ""), str((donnees or {}).get("message") or "")
        if titre == "Chauffage - chauffe sans effet":
            return None
        if titre == "Chauffage - tête thermostatique" and any(nom and nom in message for nom, _piece in self.recents):
            return None
        return donnees

    def etat(self):
        """Attributs du capteur « Délestage »."""
        noms = [self._radiateurs[i].nom_usage for i in sorted(self.resultat["eteints"]) if i in self._radiateurs]
        return {"en_attente": noms, "raison": self.resultat["raison"], "disponible_w": self.resultat["disponible_w"], "limite_w": self.cfg["limite_w"],
                "puissances_apprises": {self._radiateurs[i].nom_usage: w for i, w in delestage_pur.puissances(self.memoire).items() if i in self._radiateurs}}
