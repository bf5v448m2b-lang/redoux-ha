"""Conseils d'aération et saison affichée dans Home Assistant : un passage toutes les 5 minutes, indépendant du moteur.

Les conseils ne partent que pendant la saison de protection : l'hiver, ouvrir les fenêtres pour rafraîchir n'a pas de sens."""
import asyncio
import datetime as dt
import logging

from homeassistant.components import persistent_notification
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import aeration, aeration_meteo, aeration_pur, descriptions, messages_ha, messages_pur, saison, tableau, volets_ha, volets_pur
from . import protection_coeur as coeur
from .const import CLE_MODE, DOMAIN, MODE_ACTIF, TITRE

_LOGGER = logging.getLogger(__name__)

CLE_STORE, VERSION_STORE = DOMAIN + ".aeration", 1
PERIODE = dt.timedelta(minutes=5)
RELECTURE_S, NOUVEL_ESSAI_S = 30 * 60, 4 * 60
VALABLES_S = 6 * 3600
ETIQUETTE = DOMAIN + "_aeration"
RAFRAICHIT = ("cool", "dry")


class PiloteAeration:
    """Un objet par entrée ; `entry.runtime_data.aeration`."""

    def __init__(self, hass, entry, moteur):
        self.hass, self.entry, self.moteur = hass, entry, moteur
        self.memoire = {}
        self.publication = dict(aeration_pur.VIDE)
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self._abonnes = []
        self._verrou = asyncio.Lock()
        self._essai = None
        self._arret = False
        self._en_erreur = False

    async def async_demarrer(self):
        contenu = await self._store.async_load()
        self.memoire = contenu if isinstance(contenu, dict) else {}
        for cle, vide in (("saison", {}), ("pieces", {}), ("previsions", None), ("clim", None)):
            self.memoire.setdefault(cle, vide)
        self.memoire["aerer"] = dict(aeration.memoire_vide(), **(self.memoire.get("aerer") or {}))
        self.entry.async_on_unload(async_at_started(self.hass, self._sur_demarrage))
        self.entry.async_on_unload(self._arreter)

    @callback
    def _sur_demarrage(self, _hass):
        self.entry.async_on_unload(async_track_time_interval(self.hass, self._passer, PERIODE))
        self._passer()

    @callback
    def _arreter(self):
        self._arret = True
        self.hass.async_create_task(self._store.async_save(self.memoire))

    def abonner(self, rappel):
        self._abonnes.append(rappel)
        return lambda: self._abonnes.remove(rappel) if rappel in self._abonnes else None

    @callback
    def _notifier(self):
        for rappel in list(self._abonnes):
            rappel()

    # ------------------------------------------------------------------ réglages
    @property
    def active(self):
        return bool((self.entry.options.get("aeration") or {}).get("active", True))

    @callback
    def activer(self, voulu):
        messages_ha.ecrire(self.hass, self.entry, "aeration", {"active": bool(voulu)})
        self._notifier()
        self._passer()

    @property
    def anticipe(self):
        """Chaleur cherchée sur 7 jours ; éteint : 48 heures."""
        return bool((self.entry.options.get("aeration") or {}).get("anticiper", True))

    @callback
    def anticiper(self, voulu):
        messages_ha.ecrire(self.hass, self.entry, "aeration", {"anticiper": bool(voulu)})
        self._notifier()
        self._passer()

    @property
    def choix_saison(self):
        choix = (self.entry.options.get("affichage") or {}).get("saison")
        return choix if choix in saison.CHOIX else "auto"

    @property
    def saison(self):
        return self.memoire["saison"].get("valeur", saison.CHAUFFAGE) if self.choix_saison == "auto" else self.choix_saison

    @callback
    def choisir_saison(self, choix):
        avant = self.saison
        messages_ha.ecrire(self.hass, self.entry, "affichage", {"saison": choix})
        self._saison_changee(avant)
        self._notifier()
        self._passer()

    def _saison_changee(self, avant):
        if self.saison != avant:
            tableau.actualiser(self.hass, self.saison)

    # ------------------------------------------------------------------ un passage
    @callback
    def _passer(self, _maintenant=None):
        if not self._arret:
            self.entry.async_create_background_task(self.hass, self.async_passage(), DOMAIN + "_aeration")

    async def async_passage(self):
        async with self._verrou:
            if self._arret:
                return
            try:
                await self._passage()
                self._en_erreur = False
            except Exception:
                if not self._en_erreur:              # une seule trace, pas une à chaque passage
                    _LOGGER.exception("conseils d'aération impossibles")
                self._en_erreur = True
        self._notifier()

    async def _lire_meteo(self, h):
        """[[instant, °C, nuages, temps, vent, rafales]] relus toutes les 30 min ; en panne, les derniers servent 6 h."""
        entite = (self.entry.options.get("meteo") or {}).get("previsions")
        gardees = self.memoire["previsions"]
        if gardees and gardees["entite"] != entite:
            gardees = self.memoire["previsions"] = None
        if entite and not (gardees and h - gardees["h"] < RELECTURE_S) and not (self._essai and h - self._essai < NOUVEL_ESSAI_S):
            self._essai = h
            try:
                points = await aeration_meteo.lire_previsions(self.hass, entite)
                if aeration_meteo.suffisantes(points, h):
                    fin = h + (coeur.HORIZON_H + 12) * 3600
                    loin = await aeration_meteo.lire_loin(self.hass, entite, points, h)
                    gardees = self.memoire["previsions"] = {"h": h, "entite": entite, "points": [p for p in points if p[0] <= fin], "loin": loin}
            except Exception as erreur:
                _LOGGER.debug("prévisions horaires illisibles : %s", erreur)
        return entite, gardees["points"] if gardees and h - gardees["h"] <= VALABLES_S else None

    def _clim(self, h):
        """Pompe à chaleur en train de rafraîchir : personne n'ouvre les fenêtres."""
        if self.moteur.pac is None:
            return None
        for unite in self.moteur.pac.unites:
            etat = self.hass.states.get(unite.entite)
            if etat is not None and (etat.state in RAFRAICHIT or etat.attributes.get("hvac_action") in ("cooling", "drying")):
                self.memoire["clim"] = h
        return aeration.etat_clim(self.memoire["clim"], h)

    def _memoire_piece(self, cle):
        return self.memoire["pieces"].setdefault(cle, {"k_aeration": coeur.K_AERATION_DEPART, "nuits_fermees": 0})

    async def _passage(self):
        tz, volets = dt_util.get_default_time_zone(), self.moteur.volets
        maintenant = dt_util.now()
        h = maintenant.timestamp()
        entite, points = await self._lire_meteo(h)
        ent, cfg = volets._lire_entrees(maintenant), volets._configuration()
        dehors = aeration_meteo.temperature(self.hass, (self.entry.options.get("exterieur") or {}).get("sonde"))
        actuelle, temps = aeration_meteo.meteo_actuelle(self.hass, entite)
        leve = coeur.position_soleil(dt_util.utcnow(), cfg["latitude"], cfg["longitude"])[0] > 0
        au_soleil = dehors is not None and aeration.capteur_au_soleil(dehors[0], actuelle, leve)
        loin = (self.memoire["previsions"] or {}).get("loin") if points and self.anticipe else None
        ent.update(loin=aeration_pur.points_relatifs(loin or [], h), reel=volets.mode == volets_ha.ETAT_REEL, points_meteo=aeration_pur.points_relatifs(points or [], h),
                   dehors_sur=dehors[0] if dehors and not au_soleil and h - dehors[1] <= aeration_pur.MESURE_FIGEE_S else None)
        liste = volets_ha.pieces_de_entree(self.entry)
        noms, mem = {cle: nom for cle, nom, _d in liste}, self.memoire["aerer"]
        ouvertes = mem["creneau"]["pieces"] if self._ouvert() else []
        pieces = {cle: {"mesure": aeration_meteo.temperature(self.hass, d.get("sonde")), "k": self._memoire_piece(cle)["k_aeration"],
                        "ouverte": cle in ouvertes, "aeree": aeration.piece_aeree(self._memoire_piece(cle))} for cle, _n, d in liste}
        reglages = self.entry.options.get(messages_ha.CLE_OPTIONS)
        heures, minutes = messages_pur.valeur(reglages, "prevision_heure").split(":")
        annonce = int(heures) + int(minutes) / 60
        coucher = (aeration.a_l_heure(h, tz, aeration.fin_de_soiree(annonce)) - h) / 3600
        matin = (aeration.a_l_heure(h, tz, aeration.MATIN_H) - h) / 3600
        calcul = await self.hass.async_add_executor_job(
            aeration_pur.calculer, cfg, ent, volets.memoire, pieces, coucher if coucher > 0 else None, matin if matin > 0 else matin + 24)
        if self._arret:
            return
        resultats, clim = calcul["pieces"], self._clim(h)
        menacees = [r for r in resultats.values() if r["volets"]]
        zones = volets_pur.as_dict(volets_pur.as_dict(self.moteur.attributs(descriptions.interne("regulateur"))).get("zones"))
        avant = self.saison
        saison.suivre(self.memoire["saison"], h, any(volets_pur.as_dict(z).get("chauffe") for z in zones.values()),
                      bool(menacees) or (calcul["maison"] or {}).get("debut") is not None)
        self._saison_changee(avant)
        en_cours = self.active and self.saison == saison.PROTECTION
        vue = {"h": h, "maison": calcul["maison"], "dehors": dehors, "meteo": actuelle, "au_soleil": au_soleil, "temps": temps,
               "heure_annonce": annonce, "clim": clim, "points": points,
               "chaud": any(r["mesure"] is not None and r["mesure"] > r["limite"] - coeur.MARGE_AERER_C for r in resultats.values()),
               "forte_chaleur": any(max(r["sans"], r["mesure"] or 0) > r["limite"] for r in resultats.values()),
               "muets": {f: aeration.plage_du_moment(messages_pur.plages_muettes(reglages, f), maintenant.strftime("%H:%M"))
                         for f in ("creneau", "ouvrir", "fermer")},
               "prevenir_ouvrir": messages_pur.valeur(reglages, messages_pur.OUVRIR) != "non",
               "dedans": {cle: p["mesure"] for cle, p in pieces.items()}, "dehors_meteo": ent["dehors_sur"] is None,
               "dehors_affiche": ent["dehors_sur"] if ent["dehors_sur"] is not None else actuelle if actuelle is not None else calcul["dehors"]}
        if en_cours:
            messages = aeration.passer(mem, vue, noms, tz)
            if messages:
                await self._store.async_save(self.memoire)          # noté avant l'envoi : un redémarrage ne répète rien
            await self._envoyer(messages, reglages, mem, h, tz)
        else:
            mem["creneau"] = mem["favorable"] = None
        if aeration.perimee(mem, h):
            await self._effacer()
        reference = ent["dehors_sur"] if ent["dehors_sur"] is not None else None if au_soleil else calcul["dehors"]
        for cle, r in resultats.items():
            aeration.suivre_piece(self._memoire_piece(cle), h, self._ouvert() and cle in mem["creneau"]["pieces"], r["mesure"], reference, r["modele"])
        self.publication = aeration_pur.publier(mem, vue, resultats, noms, tz, maintenant,
                                                ent["reel"] and volets.fonction_active("solaire"))
        self._store.async_delay_save(lambda: self.memoire, 600)

    def _ouvert(self):
        creneau = self.memoire["aerer"]["creneau"]
        return bool(creneau and creneau["ouvert"] is not None and not creneau["finie"])

    # ------------------------------------------------------------------ messages
    def _telephones(self):
        return [s.split(".", 1)[1] for s in (self.entry.options.get("notifications") or {}).get("services") or []
                if self.hass.services.has_service("notify", s.split(".", 1)[1])]

    async def _appeler(self, service, donnees):
        try:
            await self.hass.services.async_call("notify", service, messages_ha.traduits(self.hass, "notify", donnees), blocking=False)
        except Exception as erreur:
            _LOGGER.warning("conseil d'aération non envoyé : %s", erreur)

    async def _envoyer(self, messages, reglages, mem, h, tz):
        """Dans Home Assistant et sur les téléphones. Chaque message remplace le précédent. Rien ne part en observation."""
        if self.entry.options.get(CLE_MODE) != MODE_ACTIF:
            return
        for famille, texte in messages:
            prevision = famille == "creneau"
            if not messages_pur.valeur(reglages, "prevision") if prevision else messages_pur.valeur(reglages, famille) == "non":
                continue
            decision = "normale" if prevision else messages_pur.decider(reglages, famille, dt_util.now().strftime("%H:%M"))
            messages_ha.afficher(self.hass, texte, TITRE, ETIQUETTE)
            aeration.noter_affichee(mem, famille, h, tz)
            for service in self._telephones():
                etiquette = {"data": {"tag": ETIQUETTE}} if service.startswith("mobile_app_") else {}
                await self._appeler(service, messages_pur.habiller(service, dict({"title": TITRE, "message": texte}, **etiquette), decision))

    async def _effacer(self):
        persistent_notification.async_dismiss(self.hass, ETIQUETTE)
        for service in self._telephones():
            if service.startswith("mobile_app_"):    # ailleurs, l'ordre s'afficherait comme un message
                await self._appeler(service, {"message": "clear_notification", "data": {"tag": ETIQUETTE}})
