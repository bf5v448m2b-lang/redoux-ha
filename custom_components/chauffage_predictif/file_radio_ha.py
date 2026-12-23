"""Colle Home Assistant de la file des ordres radio : un seul point de passage pour tout ordre envoyé à un appareil.

Les décisions (écart minimal, priorité de la coupure, doublons, compteur, seuils) sont dans `file_radio.py` (pur). Ici :
l'appel de service de HA, l'attente, la résolution des noms d'usage (appareil du registre) et les réparations.

Une file par instance de HA (le dongle est unique) : `obtenir(hass)`. Le compteur n'est pas conservé au redémarrage."""
import asyncio
import logging
import re
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import file_radio, fil_ha, reparations
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CLE_DONNEES = DOMAIN + "_file_radio"
PERIODE_CONTROLE = timedelta(minutes=5)
ID_REPARATION_TOTAL = "ordres_radio_total"
PREFIXE_REPARATION_APPAREIL = "ordres_radio_appareil_"
NOM_INCONNU = "un appareil"
CLE_SANS_CIBLE = "sans_cible"


def obtenir(hass: HomeAssistant):
    """La file de l'instance de HA (créée au premier besoin)."""
    file = hass.data.get(CLE_DONNEES)
    if file is None:
        file = FileRadio(hass)
        hass.data[CLE_DONNEES] = file
    return file


class FileRadio:
    def __init__(self, hass):
        self.hass = hass
        self.ordonnanceur = file_radio.Ordonnanceur()
        self.doublons = file_radio.Doublons()
        self.compteur = file_radio.Compteur()
        self._noms = {}                    # {cle d'appareil: nom d'usage}
        self._cles = {}                    # {cible (entité ou IEEE): cle d'appareil}
        self._abonnes = []
        self._signales = set()             # identifiants de réparations ouvertes par la file
        self._fournisseurs_pile = {}       # {identifiant de l'entrée: fonction -> entités des appareils à pile}
        self._pile = None                  # clés des appareils à pile (relues toutes les 5 minutes)
        self.sautes = 0                    # ordres identiques sautés depuis le démarrage

    # ------------------------------------------------------------------ horloges (remplaçables dans les tests)
    def horloge(self):
        """Temps monotone (secondes) pour l'espacement."""
        return self.hass.loop.time()

    def maintenant(self):
        """Instant réel (secondes) pour le compteur par heure."""
        return dt_util.utcnow().timestamp()

    def jour(self):
        return dt_util.as_local(dt_util.utcnow()).date().isoformat()

    async def dormir(self, secondes):
        await asyncio.sleep(secondes)

    # ------------------------------------------------------------------ envoi
    async def appeler(self, domaine, service, donnees, *, blocking=True, return_response=False, context=None, ecart_s=None):
        """Remplace `hass.services.async_call` pour les ordres du chauffage. Les appels qui ne vont pas à un appareil passent
        tout de suite. Renvoie la réponse du service, ou None si l'ordre identique venait de partir."""
        arguments = {"blocking": blocking}
        if return_response:
            arguments["return_response"] = True
        if context is not None:
            arguments["context"] = context
        if not file_radio.est_appareil(domaine):
            return await self.hass.services.async_call(domaine, service, donnees, **arguments)
        urgent = file_radio.est_coupure(domaine, service)
        cibles = file_radio.cibles(domaine, donnees)
        texte = file_radio.empreinte(domaine, service, donnees)
        instant = self.maintenant()
        notes = []
        if urgent and cibles:
            for c in cibles:                             # jamais sautée, mais elle devient le dernier ordre de l'appareil
                notes.append((c, self.doublons.noter(instant, c, texte)))
        elif domaine != "zha" and cibles:
            if all(self.doublons.est_doublon(instant, c, texte) for c in cibles):
                self.sautes += 1
                _LOGGER.debug("ordre radio identique sauté (%s.%s)", domaine, service)
                return None
            for c in cibles:
                notes.append((c, self.doublons.noter(instant, c, texte)))
        attente = self.ordonnanceur.reserver(self.horloge(), ecart_s if ecart_s is not None else file_radio.ECART_APPAREILS_S,
                                             urgent)
        if attente > 0:
            await self.dormir(attente)
        self._compter(cibles)
        try:
            return await self.hass.services.async_call(domaine, service, donnees, **arguments)
        except BaseException:
            for c, avant in notes:                       # l'ordre n'est pas parti : un nouvel essai n'est pas un doublon
                self.doublons.oublier(c, avant, instant)
            raise

    # ------------------------------------------------------------------ compteur
    def _compter(self, cibles):
        instant, jour = self.maintenant(), self.jour()
        for cible in cibles or [CLE_SANS_CIBLE]:
            self.compteur.noter(instant, self._cle(cible), jour)
        self._notifier()
        self.controler()

    def _cle(self, cible):
        """Clé de l'appareil physique (le registre regroupe les entités d'un même appareil) ; mémorise son nom d'usage."""
        if cible in self._cles:
            return self._cles[cible]
        cle, nom = cible, None
        try:
            appareil = None
            if cible.startswith("zha:"):
                appareil = dr.async_get(self.hass).async_get_device(identifiers={("zha", cible[4:])})
                nom = "Relais Zigbee"
            elif cible != CLE_SANS_CIBLE:
                ligne = er.async_get(self.hass).async_get(cible)
                if ligne is not None and ligne.device_id:
                    appareil = dr.async_get(self.hass).async_get(ligne.device_id)
                    nom = ligne.name or ligne.original_name
            if appareil is not None:
                cle = "appareil:" + appareil.id
                nom = appareil.name_by_user or appareil.name or nom
            elif cible != CLE_SANS_CIBLE and not cible.startswith("zha:"):
                etat = self.hass.states.get(cible)
                nom = (etat.attributes.get("friendly_name") if etat is not None else None) or None
        except Exception:                                # un registre illisible ne bloque jamais un ordre
            _LOGGER.debug("nom d'appareil illisible", exc_info=True)
        self._noms.setdefault(cle, nom or NOM_INCONNU)
        if nom and self._noms[cle] == NOM_INCONNU:
            self._noms[cle] = nom
        self._cles[cible] = cle
        return cle

    def nom(self, cle):
        return self._noms.get(cle) or NOM_INCONNU

    def ordres_derniere_heure(self):
        return self.compteur.derniere_heure(self.maintenant())[0]

    def publication(self):
        """Attributs du capteur : total du jour, cinq appareils les plus sollicités, une ligne par appareil pour aujourd'hui."""
        total_jour, du_jour = self.compteur.aujourd_hui(self.jour())
        _total, heure = self.compteur.derniere_heure(self.maintenant())
        top = [{"nom": self.nom(c), "derniere_heure": heure.get(c, 0), "aujourd_hui": n}
               for c, n in file_radio.plus_sollicites(du_jour)]
        lignes = ["%s : %d ordre%s" % (self.nom(c), n, "s" if n > 1 else "")
                  for c, n in sorted(du_jour.items(), key=lambda kv: (-kv[1], self.nom(kv[0])))]
        return {"aujourd_hui": total_jour, "plus_sollicites": top, "lignes": lignes, "ordres_sautes": self.sautes}

    # ------------------------------------------------------------------ abonnés (capteur)
    def abonner(self, rappel):
        self._abonnes.append(rappel)

        def desabonner():
            if rappel in self._abonnes:
                self._abonnes.remove(rappel)
        return desabonner

    def _notifier(self):
        if not fil_ha.dans_la_boucle(self.hass):         # appelé depuis un autre fil : la boucle de HA s'en charge
            fil_ha.sur_la_boucle(self.hass, self._notifier)
            return
        for rappel in list(self._abonnes):
            try:
                rappel()
            except Exception:
                _LOGGER.exception("abonné de la file radio en erreur")

    # ------------------------------------------------------------------ réparations
    def brancher(self, entry, fournisseur_pile):
        """Contrôle des seuils toutes les 5 minutes pendant que l'entrée est chargée. `fournisseur_pile()` renvoie les entités
        des appareils à pile (têtes, thermomètres). Renvoie la fonction qui débranche."""
        self._fournisseurs_pile[entry.entry_id] = fournisseur_pile
        arret = async_track_time_interval(self.hass, self._sur_periode, PERIODE_CONTROLE)

        def debrancher():
            arret()
            self._fournisseurs_pile.pop(entry.entry_id, None)
            self._pile = None
            if not self._fournisseurs_pile:                # plus d'entrée : les réparations de la file n'ont plus de sens
                for ancien in self._signales:
                    ir.async_delete_issue(self.hass, DOMAIN, ancien)
                self._signales = set()
        entry.async_on_unload(debrancher)
        return debrancher

    def _sur_periode(self, _maintenant):
        self._pile = None
        self._notifier()
        self.controler()

    def _appareils_a_pile(self):
        if self._pile is not None:
            return self._pile
        cles = set()
        for fournisseur in self._fournisseurs_pile.values():
            try:
                for entite in fournisseur():
                    cles.add(self._cle(entite))
            except Exception:
                _LOGGER.debug("appareils à pile illisibles", exc_info=True)
        self._pile = cles
        return cles

    def controler(self):
        """Ouvre ou efface les réparations selon l'heure écoulée."""
        if not self._fournisseurs_pile and not self._signales:
            return
        total, par = self.compteur.derniere_heure(self.maintenant())
        exces = file_radio.depassements(total, par, self._appareils_a_pile())
        voulus = set()
        if exces["total"] is not None:
            voulus.add(ID_REPARATION_TOTAL)
            reparations.signaler(self.hass, ID_REPARATION_TOTAL, "ordres_radio_total", True, nombre=exces["total"])
        for cle, n in exces["appareils"].items():
            identifiant = PREFIXE_REPARATION_APPAREIL + re.sub(r"[^a-z0-9]+", "_", cle.lower()).strip("_")
            voulus.add(identifiant)
            reparations.signaler(self.hass, identifiant, "ordres_radio_appareil", True, appareil=self.nom(cle), nombre=n)
        for ancien in self._signales - voulus:
            ir.async_delete_issue(self.hass, DOMAIN, ancien)
        self._signales = voulus
