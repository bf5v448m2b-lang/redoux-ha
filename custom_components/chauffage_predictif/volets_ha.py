"""Colle Home Assistant du pilotage des volets : lit les états, appelle `volets_pur.cycle`, envoie les ordres.

Déclenchement : toutes les 5 minutes, à chaque changement d'un volet déclaré (ou du capteur de présence) et au démarrage
de HA. La mémoire (jour, véto, actions manuelles, journal, interrupteur « pilotage réel ») est dans un Store
`chauffage_predictif.volets`, indépendant de la mémoire apprise du moteur.

Les ordres ne partent que si TOUT est réuni : case « Piloter les volets » cochée, interrupteur « Pilotage réel des
volets » allumé, intégration en mode actif (pas en observation), et aucun autre système qui pilote déjà les
volets. Le pilotage des volets ne dépend pas de celui du chauffage : il peut être réel pendant que le chauffage est encore
en simulation. Sinon le module calcule et journalise « aurait fermé… »
sans rien commander. Les entités (interrupteur, capteur, capteur binaire) sont dans `switch.py`, `sensor.py` et
`binary_sensor.py` ; elles lisent cet objet (`moteur.volets`)."""
import asyncio
import copy
import datetime as dt
import logging

from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_call_later, async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import config_modele, const, decisions, descriptions, file_radio, file_radio_ha, fil_ha, flux_pur, langues, pac, protection_solaire, reparations, volets_pur
from .const import CLE_MODE, CLE_SANS_RECHARGEMENT, DOMAIN, MODE_ACTIF

_LOGGER = logging.getLogger(__name__)

CONSIGNE_CONFORT = const.CONSIGNES_INITIALES["confort"]     # réglage de la consigne Confort (entité de l'intégration)
CLE_VOLETS = DOMAIN + ".volets"
VERSION_VOLETS = 1
CLE_OPTIONS = "volets_pilotage"        # options["volets_pilotage"] : réglages de l'écran « Volets »
# Les fonctions activables (`options["volets_pilotage"]["fonctions"]`, {clé: bool}) sont rangées dans les options et non dans
# le Store : l'écran « Volets roulants » et les interrupteurs du panneau lisent et écrivent la même valeur, qui suit les
# sauvegardes de la configuration. Un interrupteur l'écrit sans recharger l'intégration (lecture à chaque passage).
PERIODE = dt.timedelta(minutes=5)
DELAI_SAUVEGARDE_S = 30
PERIODE_CONTROLE_CONCURRENTES = dt.timedelta(hours=1)

# Réglages que le panneau change sans recharger l'intégration (mêmes valeurs que l'écran de Configurer).
REGLAGES_PANNEAU = ("heure_vie", "heure_chambres", "soir_avant_min", "periode", "plafond_chaud")
# Prévisions journalières de la météo (détection de période en secours) : relues au plus toutes les 3 h.
RELECTURE_PREVISIONS_JOUR = dt.timedelta(hours=3)
RETENTATIVE_PREVISIONS_JOUR = dt.timedelta(minutes=15)
DELAI_LECTURE_S = 30

# Partagé avec l'intégration « À la fraîche » : {"ordres": {entité: {h, etat, par}}, "soleil": {par, reel, pilotes, fermes}}.
CLE_COORDINATION = "volets_coordination"

ID_AUTRE_PILOTE = "volets_autre_pilote"
ID_CONCURRENTE = "volets_commande_concurrente"
CONCURRENTES_MAX = 8

# États publiés par le capteur « Volets ».
ETAT_SIMULATION = "simulation"
ETAT_REEL = "reel"


def options_volets(options):
    """Réglages de l'écran « Volets » (dictionnaire, vide s'il n'y en a pas)."""
    valeur = (options or {}).get(CLE_OPTIONS)
    return dict(valeur) if isinstance(valeur, dict) else {}


def autre_pilote(hass):
    """Vrai si le moteur pyscript privé pilote les volets pour de vrai (état de ses volets « reel ») : l'intégration
    doit alors seulement observer. En simulation ou absent, les volets de l'intégration peuvent commander."""
    etat = hass.states.get(descriptions.interne("volets"))
    return etat is not None and flux_pur.etat_reel(etat.state)


def ordres_partages(hass):
    """{entité: {"h", "etat", "par"}} : derniers ordres envoyés aux volets, écrits par chaque intégration avant l'envoi."""
    return hass.data.setdefault(CLE_COORDINATION, {}).setdefault("ordres", {})


def soleil_autre(hass):
    """{pilotes, fermes} si une autre intégration protège des volets du soleil pour de vrai, sinon {}."""
    soleil = volets_pur.as_dict(hass.data.get(CLE_COORDINATION, {}).get("soleil"))
    if not soleil.get("reel") or soleil.get("par") == DOMAIN:
        return {}
    return {"pilotes": list(soleil.get("pilotes") or []), "fermes": list(soleil.get("fermes") or [])}


def pieces_de_entree(entry):
    """[(clé, nom, données)] des pièces de l'entrée."""
    sortie = []
    for sous in entry.subentries.values():
        if sous.subentry_type != config_modele.TYPE_PIECE:
            continue
        donnees = dict(sous.data)
        sortie.append((donnees.get("cle") or sous.unique_id, donnees.get("nom") or sous.title, donnees))
    return sortie


def volets_declares_entree(entry):
    """Volets déclarés dans les fenêtres des pièces : {entité: {piece, nom_piece, vitrages}}."""
    return volets_pur.volets_declares(pieces_de_entree(entry))


class PilotageVolets:
    """Un objet par entrée ; `entry.runtime_data.volets`."""

    def __init__(self, hass, entry, moteur):
        self.hass = hass
        self.entry = entry
        self.moteur = moteur
        self.reglages = options_volets(entry.options)
        self.declares = volets_declares_entree(entry)
        self.vitrages_sans_volet = volets_pur.vitrages_sans_volet(pieces_de_entree(entry))
        self.memoire = {}
        self.publication = {}
        self._plan_en_erreur = False
        self.sans_commande = []            # raisons pour lesquelles aucun ordre ne part (langage courant)
        self._store = Store(hass, VERSION_VOLETS, CLE_VOLETS)
        self._abonnes = []
        self._arrets = []
        self._verrou = asyncio.Lock()
        self._fin_commande = None
        self._annuler_fin = None
        self._dernier_controle = None
        self._arret = False
        self._previsions_jour = []            # prévisions journalières de la météo (choix de la période chaude ou froide)
        self._prochaine_lecture_jour = None

    # ------------------------------------------------------------------ état
    @property
    def actif(self):
        """La case « Piloter les volets » est cochée et au moins un volet est choisi parmi les volets déclarés."""
        return bool(self.reglages.get("actif")) and bool(self._pilotes())

    def _pilotes(self):
        voulus = self.reglages.get("volets") or []
        return [e for e in voulus if e in self.declares]

    def fonctions(self):
        """{clé: bool} des fonctions activables, valeurs par défaut comprises."""
        return volets_pur.fonctions_effectives(self.reglages.get("fonctions"))

    def fonction_active(self, cle):
        return self.fonctions()[cle]

    @property
    def pilotage_reel_voulu(self):
        return bool(self.memoire.get("pilotage_reel"))

    @property
    def mode(self):
        return ETAT_REEL if not self.sans_commande and self.pilotage_reel_voulu else ETAT_SIMULATION

    @property
    def journal(self):
        return [ligne.get("t") for ligne in self.memoire.get("journal", [])]

    @property
    def commande_en_cours(self):
        return self._fin_commande is not None and self.moteur.horloge() < self._fin_commande

    def abonner(self, rappel):
        self._abonnes.append(rappel)

        def desabonner():
            if rappel in self._abonnes:
                self._abonnes.remove(rappel)
        return desabonner

    @callback
    def _notifier(self):
        if not fil_ha.dans_la_boucle(self.hass):         # appelé depuis un autre fil : la boucle de HA s'en charge
            fil_ha.sur_la_boucle(self.hass, self._notifier)
            return
        for rappel in list(self._abonnes):
            try:
                rappel()
            except Exception:
                _LOGGER.exception("abonné des volets en erreur")

    # ------------------------------------------------------------------ démarrage et arrêt
    async def async_demarrer(self):
        contenu = await self._store.async_load()
        if isinstance(contenu, dict):
            self.memoire = contenu
        # La consigne Confort peut monter, même si le pilotage n'est pas coché : la température d'activation la suit.
        self.entry.async_on_unload(self.moteur.abonner(self._sur_reglage_moteur))
        if not self.actif:
            return
        suivis = list(self.declares)
        presence = self.reglages.get("presence")
        if presence:
            suivis.append(presence)
        self._arrets.append(async_track_state_change_event(self.hass, suivis, self._sur_etat))
        self._arrets.append(async_track_time_interval(self.hass, self._sur_periode, PERIODE))
        self._arrets.append(async_at_started(self.hass, self._sur_demarrage))
        self.entry.async_on_unload(self.async_arreter)

    async def async_arreter(self):
        self._arret = True
        for arret in self._arrets:
            if arret is not None:
                arret()
        self._arrets = []
        if self._annuler_fin is not None:
            self._annuler_fin()
            self._annuler_fin = None
        await self._store.async_save(self.memoire)

    @callback
    def _sur_reglage_moteur(self, nom, _ancienne, _nouvelle):
        if nom == CONSIGNE_CONFORT and not self._arret:
            self.entry.async_create_background_task(self.hass, self.async_suivre_confort(), "chauffage_predictif_volets_confort")

    async def async_suivre_confort(self):
        """La consigne Confort a changé : remonte la température d'activation si besoin, puis informe les entités."""
        async with self._verrou:
            self.reglages = options_volets(self.entry.options)
            remontee = self.remonter_plafond()
        self._notifier()
        if remontee and self.actif and not self._arret:
            await self.async_cycle()

    @callback
    def _sur_demarrage(self, _hass):
        self._planifier()

    @callback
    def _sur_periode(self, _maintenant):
        self._planifier()

    @callback
    def _sur_etat(self, _evenement):
        self._planifier()

    def _planifier(self):
        if not self._arret:
            self.entry.async_create_background_task(self.hass, self.async_cycle(), "chauffage_predictif_volets")

    # ------------------------------------------------------------------ interrupteurs des fonctions
    def _ecrire_options(self, options, sans_rechargement):
        """Écrit les options ; sans rechargement de l'entrée si demandé (le compteur survit à deux écritures d'affilée)."""
        if sans_rechargement:
            self.hass.data[CLE_SANS_RECHARGEMENT] = int(self.hass.data.get(CLE_SANS_RECHARGEMENT) or 0) + 1
        modifie = self.hass.config_entries.async_update_entry(self.entry, options=options)
        if sans_rechargement and not modifie:
            restant = int(self.hass.data.get(CLE_SANS_RECHARGEMENT) or 0) - 1
            if restant > 0:
                self.hass.data[CLE_SANS_RECHARGEMENT] = restant
            else:
                self.hass.data.pop(CLE_SANS_RECHARGEMENT, None)
        self.reglages = options_volets(self.entry.options)

    async def async_regler_fonction(self, cle, voulu):
        """Active ou désactive une fonction, sans recharger l'intégration ; un passage suit aussitôt."""
        if cle not in volets_pur.CLES_FONCTIONS:
            raise ValueError("fonction de volets inconnue : %s" % cle)
        options = copy.deepcopy(dict(self.entry.options))
        pilotage = dict(options.get(CLE_OPTIONS) or {})
        fonctions = dict(pilotage.get("fonctions") or {})
        fonctions[cle] = bool(voulu)
        pilotage["fonctions"] = fonctions
        options[CLE_OPTIONS] = pilotage
        self._ecrire_options(options, True)
        self._notifier()
        if self.actif and not self._arret:
            await self.async_cycle()

    # ------------------------------------------------------------------ réglages du panneau (heures, minutes, période, plafond)
    def valeur_reglage(self, cle):
        """Valeur actuelle d'un réglage des volets (celle de l'écran de Configurer : `options["volets_pilotage"]`), valeur par
        défaut comprise : heures « HH:MM », minutes avant le coucher, période, plafond de période chaude."""
        if cle == "heure_vie":
            return self.reglages.get("heure_vie") or volets_pur.HEURE_VIE_DEFAUT
        if cle == "heure_chambres":
            return self.reglages.get("heure_chambres") or volets_pur.HEURE_CHAMBRES_DEFAUT
        if cle == "soir_avant_min":
            valeur = volets_pur.safe_float(self.reglages.get("soir_avant_min"))
            return volets_pur.SOIR_AVANT_DEFAUT_MIN if valeur is None else valeur
        if cle == "periode":
            return volets_pur.periode_choisie(self.reglages)
        if cle == "plafond_chaud":
            return volets_pur.plafond_chaud(self.reglages, self.confort())
        raise ValueError("réglage de volets inconnu : %s" % cle)

    def confort(self):
        """Consigne Confort actuelle (°C), ou None si elle n'est pas encore connue."""
        return volets_pur.safe_float(self.moteur.valeur(CONSIGNE_CONFORT))

    def plafond_minimum(self):
        """Plus petite température d'activation permise (Confort + 2 °C, arrondie au pas de l'entité), ou None."""
        return volets_pur.plafond_minimum_arrondi(self.confort())

    def _ecrire_plafond(self, valeur):
        """Écrit la température d'activation (sans rechargement) ; l'ancien nom « plafond_ete » est retiré."""
        options = copy.deepcopy(dict(self.entry.options))
        pilotage = dict(options.get(CLE_OPTIONS) or {})
        pilotage["plafond_chaud"] = valeur
        pilotage.pop("plafond_ete", None)
        options[CLE_OPTIONS] = pilotage
        self._ecrire_options(options, True)

    def remonter_plafond(self):
        """Quand la consigne Confort monte, la valeur RÉGLÉE est remontée à Confort + 2 °C si elle est devenue plus basse
        (arrondie au pas de l'entité). Elle ne redescend jamais toute seule. Renvoie vrai si elle a été remontée."""
        minimum = self.plafond_minimum()
        regle = volets_pur.plafond_regle(self.reglages)
        if minimum is None or regle is None or regle >= minimum - 1e-9:
            return False
        self._ecrire_plafond(minimum)
        return True

    async def async_regler_valeur(self, cle, valeur):
        """Écrit un réglage dans les options des volets, sans recharger l'intégration ; un passage suit aussitôt. Les anciens
        noms (saison, plafond d'été) sont remplacés par les nouveaux."""
        if cle not in REGLAGES_PANNEAU:
            raise ValueError("réglage de volets inconnu : %s" % cle)
        if cle == "plafond_chaud":
            minimum = self.plafond_minimum()
            if minimum is not None and float(valeur) < minimum - 1e-9:
                phrase = ("La température maximale doit être d'au moins %s °C : 2 °C au-dessus de la température Confort.") % volets_pur.texte_degres(minimum)
                raise ServiceValidationError(langues.de(self.hass, DOMAIN)(phrase))
        options = copy.deepcopy(dict(self.entry.options))
        pilotage = dict(options.get(CLE_OPTIONS) or {})
        pilotage[cle] = valeur
        if cle == "periode":
            pilotage.pop("saison", None)
        if cle == "plafond_chaud":
            pilotage.pop("plafond_ete", None)
        options[CLE_OPTIONS] = pilotage
        self._ecrire_options(options, True)
        self._notifier()
        if self.actif and not self._arret:
            await self.async_cycle()

    def regler_piloter(self, voulu):
        """Coche ou décoche « Piloter les volets » (recharge l'intégration : les entités et les déclencheurs changent).
        Renvoie False si aucun volet n'est choisi."""
        if voulu and not self._pilotes():
            return False
        options = copy.deepcopy(dict(self.entry.options))
        pilotage = dict(options.get(CLE_OPTIONS) or {})
        pilotage["actif"] = bool(voulu)
        options[CLE_OPTIONS] = pilotage
        self._ecrire_options(options, False)
        return True

    # ------------------------------------------------------------------ interrupteur « pilotage réel »
    async def async_regler_pilotage_reel(self, voulu):
        """Allume ou éteint le pilotage réel. Allumer est refusé si un autre système pilote déjà les volets."""
        if voulu and autre_pilote(self.hass):
            self._signaler_autre_pilote(True)
            return False
        self.memoire["pilotage_reel"] = bool(voulu)
        self._store.async_delay_save(lambda: self.memoire, DELAI_SAUVEGARDE_S)
        self._notifier()
        if self.actif and not self._arret:
            await self.async_cycle()
        return True

    # ------------------------------------------------------------------ lecture du monde
    def _libelle(self, entite):
        etat = self.hass.states.get(entite)
        nom = etat.name if etat is not None else None
        if nom and nom != entite:
            return nom
        return "volet de " + str(self.declares[entite]["nom_piece"])

    def _configuration(self):
        pilotes = self._pilotes()
        chambres = self.reglages.get("chambres") or []
        ouverts = self.reglages.get("ouverts_absence") or []
        volets = {}
        for entite, d in self.declares.items():
            volets[entite] = {"piece": d["piece"], "nom_piece": d["nom_piece"], "libelle": self._libelle(entite),
                              "vitrages": d["vitrages"],
                              "chambre": d["piece"] in chambres, "pilote": entite in pilotes,
                              "ouvert_absence": entite in ouverts}
        # Climatisation active (pompe à chaleur) : les volets se ferment avant elle. Le réglage affiché, lui, reste celui de la personne.
        plafond, limite_clim = volets_pur.plafond_chaud(self.reglages, self.confort()), pac.limite_volets(self.entry.options, self.confort())
        return {"latitude": self.hass.config.latitude, "longitude": self.hass.config.longitude,
                "heure_vie": self.reglages.get("heure_vie") or volets_pur.HEURE_VIE_DEFAUT,
                "heure_chambres": self.reglages.get("heure_chambres") or volets_pur.HEURE_CHAMBRES_DEFAUT,
                "soir_avant_min": self.reglages.get("soir_avant_min", volets_pur.SOIR_AVANT_DEFAUT_MIN),
                "plafond_chaud": plafond if limite_clim is None else min(plafond, limite_clim), "limite_clim": limite_clim,
                "confort": self.confort(),
                "periode": volets_pur.periode_choisie(self.reglages),
                "presence_choisie": bool(self.reglages.get("presence")), "volets": volets,
                "vitrages_sans_volet": self.vitrages_sans_volet,
                "fonctions": self.fonctions(),
                "chaine_matin": list(self.reglages.get("chaine_matin") or []),
                "chaine_soir": dict(self.reglages.get("chaine_soir") or {})}

    def _etat_entite(self, entite):
        etat = self.hass.states.get(entite)
        if etat is None:
            return (None, None)
        return (etat.state, volets_pur.safe_float(etat.attributes.get("current_position")))

    def _lire_entrees(self, maintenant):
        regulateur = self.moteur.attributs(descriptions.interne("regulateur")) or {}
        modele = self.moteur.attributs(descriptions.interne("modele")) or {}
        zones_reg = volets_pur.as_dict(regulateur.get("zones"))
        zones_mod = volets_pur.as_dict(volets_pur.as_dict(modele).get("zones"))
        pieces = {}
        absentes = []
        for cle, infos in zones_reg.items():
            infos = volets_pur.as_dict(infos)
            m = volets_pur.as_dict(zones_mod.get(cle))
            pieces[cle] = {"temperature": infos.get("temperature"), "cible": infos.get("cible_optimisee"),
                           "k": m.get("k"), "g_solaire": m.get("g_solaire"), "apports_internes": m.get("apports_internes")}
            code = infos.get("zone_calendrier")
            if infos.get("mode_calendrier") == "ABSENT" and code:
                nom = config_modele.titre_zone(code)
                if nom not in absentes:
                    absentes.append(nom)
        absentes.sort()
        meteo = self.moteur.attributs(descriptions.interne("weather_forecast")) or {}
        # Nébulosité absente (Météo-France) : déduite du temps annoncé, sinon le soleil serait ignoré.
        liste = protection_solaire.completer_nebulosite(volets_pur.as_dict(meteo).get("forecast"))
        secours = self.moteur.attributs(descriptions.interne("learning_snapshot")) or {}
        nuages = None
        capteur_nuages = ((self.entry.options.get("meteo") or {}).get("nuages"))
        if capteur_nuages:
            etat = self.hass.states.get(capteur_nuages)
            nuages = volets_pur.safe_float(etat.state) if etat is not None else None
        presence = False
        if self.reglages.get("presence"):
            etat = self.hass.states.get(self.reglages["presence"])
            presence = etat is not None and etat.state == "on"
        ordres = {e: o for e, o in ordres_partages(self.hass).items()
                  if isinstance(o, dict) and o.get("par") != DOMAIN and e in self.declares}
        changements = {e: self.hass.states.get(e).last_changed for e in ordres if self.hass.states.get(e) is not None}
        return {"maintenant": maintenant, "etats": {e: self._etat_entite(e) for e in self.declares},
                "pieces": pieces, "exterieur": volets_pur.safe_float(regulateur.get("temperature_exterieure")),
                "previsions": volets_pur.previsions_horaires(liste, maintenant, secours=volets_pur.as_dict(secours)),
                "serie_nuages": volets_pur.nebulosite_horaire(liste, maintenant), "nuages": nuages,
                "previsions_jour": list(self._previsions_jour),
                "points_meteo": protection_solaire.points_meteo(liste, maintenant, secours=secours),
                "soleil_autre": soleil_autre(self.hass), "ordres_autres": ordres, "changements": changements,
                "presence": presence, "absence": absentes}

    async def _lire_previsions_jour(self, maintenant):
        """Prévisions journalières (service `weather.get_forecasts`, type « daily », de l'entité météo de l'intégration) :
        relues au plus toutes les 3 h ; après un échec, nouvel essai dans 15 min. En cas d'échec, les dernières prévisions
        lues sont gardées (sans prévisions, le choix de la période repose sur les mesures)."""
        if self._prochaine_lecture_jour is not None and maintenant < self._prochaine_lecture_jour:
            return
        meteo = (self.entry.options.get("meteo") or {}).get("previsions")
        if not meteo:
            self._prochaine_lecture_jour = maintenant + RELECTURE_PREVISIONS_JOUR
            return
        liste = None
        try:
            async with asyncio.timeout(DELAI_LECTURE_S):
                reponse = await self.hass.services.async_call("weather", "get_forecasts", {"entity_id": meteo, "type": "daily"},
                                                              blocking=True, return_response=True)
            brut = volets_pur.as_dict(volets_pur.as_dict(reponse).get(meteo)).get("forecast")
            if isinstance(brut, list):
                liste = brut
        except Exception as erreur:
            _LOGGER.debug("prévisions journalières illisibles : %s", erreur)
        if liste is None:
            self._prochaine_lecture_jour = maintenant + RETENTATIVE_PREVISIONS_JOUR
            return
        self._previsions_jour = liste
        self._prochaine_lecture_jour = maintenant + RELECTURE_PREVISIONS_JOUR

    def _raisons_sans_commande(self):
        raisons = []
        if not self.pilotage_reel_voulu:
            raisons.append("l'interrupteur « Pilotage réel des volets » est éteint")
        if self.entry.options.get(CLE_MODE) != MODE_ACTIF:
            raisons.append("l'intégration est en observation")
        if autre_pilote(self.hass):
            raisons.append("un autre système pilote déjà vos volets")
        return raisons

    # ------------------------------------------------------------------ un passage
    async def async_cycle(self):
        async with self._verrou:
            self.reglages = options_volets(self.entry.options)      # les interrupteurs écrivent les options sans rechargement
            if self._arret or not self.actif:
                return
            maintenant = dt_util.as_local(self.moteur.horloge())
            self.sans_commande = self._raisons_sans_commande()
            self._signaler_autre_pilote(autre_pilote(self.hass))
            await self._controler_concurrentes(maintenant)
            await self._lire_previsions_jour(maintenant)
            ent = self._lire_entrees(maintenant)
            ent["reel"] = not self.sans_commande
            configuration = self._configuration()
            ent["protection"] = await self._protection(configuration, ent)
            try:
                commandes, publication = volets_pur.cycle(configuration, ent, self.memoire)
            except Exception:
                _LOGGER.exception("décision des volets impossible")
                return
            if commandes:
                # Le capteur « commande en cours » passe à vrai AVANT les ordres : les automatisations de la personne
                # peuvent s'en servir pour ignorer nos mouvements.
                self._debuter_commande()
                for entite, service in commandes:
                    ordres_partages(self.hass)[entite] = {
                        "h": dt_util.as_local(self.moteur.horloge()), "par": DOMAIN,
                        "etat": "closed" if service == "close_cover" else "open"}
                    try:
                        await file_radio_ha.obtenir(self.hass).appeler("cover", service, {"entity_id": entite}, blocking=False,
                                                                       ecart_s=file_radio.ECART_VOLETS_S)
                    except Exception as erreur:
                        ordres_partages(self.hass).pop(entite, None)       # rien n'est parti : ce n'est pas notre mouvement
                        _LOGGER.error("ordre au volet impossible (%s) : %s", service, erreur)
            self.publication = decisions.serialisable(publication)
            self._store.async_delay_save(lambda: self.memoire, DELAI_SAUVEGARDE_S)
            self._notifier()

    async def _protection(self, configuration, ent):
        """Plan de protection solaire (période « Automatique »), ou None : l'ancienne détection de période décide alors."""
        if configuration["periode"] != "auto":
            return None
        try:
            plan = await self.hass.async_add_executor_job(protection_solaire.calculer, configuration, ent, self.memoire)
        except Exception:
            if not self._plan_en_erreur:                       # une seule trace, pas une à chaque passage
                _LOGGER.exception("plan de protection solaire impossible, ancienne détection de période utilisée")
            self._plan_en_erreur = True
            return None
        self._plan_en_erreur = False
        return plan

    def _debuter_commande(self):
        self._fin_commande = self.moteur.horloge() + dt.timedelta(seconds=volets_pur.COMMANDE_EN_COURS_S)
        if self._annuler_fin is not None:
            self._annuler_fin()
        self._annuler_fin = async_call_later(self.hass, volets_pur.COMMANDE_EN_COURS_S + 1, self._sur_fin_commande)
        self._notifier()

    @callback
    def _sur_fin_commande(self, _maintenant):
        self._annuler_fin = None
        self._notifier()

    # ------------------------------------------------------------------ réparations
    def _signaler_autre_pilote(self, present):
        if present and self.actif:
            reparations.signaler(self.hass, ID_AUTRE_PILOTE, "volets_autre_pilote", True, schema="")
        else:
            reparations.effacer(self.hass, ID_AUTRE_PILOTE)

    async def _controler_concurrentes(self, maintenant):
        """Automatisations ou scripts qui commandent aussi un volet piloté : signalés, jamais modifiés."""
        if self._dernier_controle is not None and maintenant - self._dernier_controle < PERIODE_CONTROLE_CONCURRENTES:
            return
        self._dernier_controle = maintenant
        noms = reparations._noms_commandes_concurrentes(self.hass, self._pilotes())
        if not noms:
            reparations.effacer(self.hass, ID_CONCURRENTE)
            return
        lignes = ["- " + str(n) for n in noms[:CONCURRENTES_MAX]]
        if len(noms) > CONCURRENTES_MAX:
            lignes.append("- … et %d autre(s)." % (len(noms) - CONCURRENTES_MAX))
        reparations.signaler(self.hass, ID_CONCURRENTE, "volets_commande_concurrente", True, schema="",
                             liste="\n".join(lignes))


def creer(hass, entry, moteur):
    return PilotageVolets(hass, entry, moteur)
