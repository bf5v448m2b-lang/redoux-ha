"""Adaptateur Home Assistant du moteur : un objet `MoteurHA` par entrée (dans `entry.runtime_data`).

Il crée le contexte et l'instance de modules du moteur (spécification, § 3.4), charge la mémoire, branche les
déclencheurs sur les horloges et les états de HA, exécute les fonctions du moteur une par une dans un fil
d'exécution (jamais dans la boucle de HA) et applique la barrière du mode de marche (observation : aucune commande).

Aucune variable de module mutable : tout l'état appartient à l'objet. La logique de décision est dans `decisions.py`.
"""
import asyncio
import collections
import concurrent.futures
import copy
import datetime as dt
import functools
import logging
import threading
import time

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.event import (async_track_point_in_utc_time, async_track_state_change_event,
                                         async_track_time_change, async_track_time_interval)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util
from homeassistant.util.async_ import run_callback_threadsafe

from . import (decalage_tetes, decalage_tetes_ha, decisions, file_radio_ha, messages_ha, programme, radiateurs_electriques, reparations,
               version_code)
from .const import (BOUTON_RECALCULER, CLE_MODE, CLE_RADIATEURS_EN_SORTIE, DELAI_APPEL_S, DOMAIN, ATTENTE_DECHARGEMENT_S,
                    ETATS_SUIVI, MODE_ACTIF, MODE_OBSERVATION, SEUIL_CALCUL_LONG_S, SERVICES_MOTEUR, TAILLE_JOURNAL_ERREURS, TITRE)
from .memoire import Memoire, TemoinPilotage
from .moteur import correspondance, runtime

_LOGGER = logging.getLogger(__name__)

NOM_PILOTAGE_REEL = decisions.NOM_PILOTAGE_REEL
NOM_GENERAL = "input_boolean.chauffage_general"
NOTIFICATION_RADIATEURS = DOMAIN + "_radiateurs_arret"

# Les échéances « startup » passent avant toutes les autres (comme sous pyscript) ; ensuite l'ordre fixe des modules.
PHASE_DEMARRAGE = 0
PHASE_NORMALE = 1

# Clé de `hass.data[DOMAIN]` : octets de tous les fichiers `.py` relevés au démarrage de HA (E2, P13).
CLE_CODE_DEMARRAGE = "code_demarrage"
# Clé de `hass.data` : entrées dont les relais ont déjà été coupés à l'arrêt. Depuis, la personne les commande elle-même.
CLE_RELAIS_RENDUS = DOMAIN + "_relais_rendus"

# Réparations du cycle de vie (créées et effacées ici).
ID_REDEMARRAGE = "redemarrage_necessaire"
ID_CHAUFFAGE_ARRETE = "chauffage_arrete"

type MoteurConfigEntry = ConfigEntry["MoteurHA"]


def relais_a_couper(entry):
    """Entité du relais de la chaudière à couper si l'entrée est en mode actif avec une commande par relais, sinon
    None (observation : le chauffage n'a jamais rien commandé ; commande « aucune » : pas de relais)."""
    if entry.options.get(CLE_MODE) != MODE_ACTIF:
        return None
    chaudiere = entry.options.get("chaudiere") or {}
    if chaudiere.get("commande", "relais") != "relais":
        return None
    return chaudiere.get("relais") or None


def relais_radiateurs_a_couper(entry):
    """Relais des radiateurs électriques à couper : tous ceux des pièces si l'entrée est en mode actif avec un chauffage
    électrique, sinon aucun (observation : rien n'a jamais été commandé)."""
    from . import radiateurs_electriques
    if entry.options.get(CLE_MODE) != MODE_ACTIF or not radiateurs_electriques.est_electrique(entry.options):
        return []
    pieces = [dict(s.data) for s in entry.subentries.values() if s.subentry_type == "piece"]
    return radiateurs_electriques.tous_les_relais(pieces)


async def async_pilotait(hass, entry):
    """Redoux commandait-il le chauffage (voir `decisions.pilotait`) ? D'après le moteur s'il est encore là. Sinon (entrée
    supprimée, démarrage en échec), d'après le témoin du pilotage, puis la mémoire enregistrée, puis sa copie de la veille."""
    moteur = getattr(entry, "runtime_data", None)
    if moteur is not None and moteur.contexte is not None:
        contenu = moteur.exporter()
    else:
        memoire = Memoire(hass)
        contenu = await memoire.async_charger()
        temoin = await TemoinPilotage(hass).async_lire()
        if contenu is None and temoin is not None:
            return decisions.pilotait_temoin(temoin, dt_util.utcnow())
        if temoin is not None and temoin["pilotage"]:       # mémoire recréée après une perte : elle ne sait pas que Redoux pilotait
            return True
        if contenu is None:
            contenu = await memoire.async_charger_veille()
    return decisions.pilotait(contenu, dt_util.utcnow())


def _en_sortie(hass, relais):
    """Parmi `relais`, ceux des radiateurs éteints à la sortie du pilotage réel qui n'ont pas encore répondu « éteint »."""
    return [r for r in relais if r in hass.data.get(CLE_RADIATEURS_EN_SORTIE, ())]


def relais_commandes(entry):
    """Relais que l'entrée commande avec ses réglages actuels (aucun en observation)."""
    return [r for r in [relais_a_couper(entry)] + relais_radiateurs_a_couper(entry) if r]


async def _eteindre(hass, cibles):
    """Éteint les relais allumés de `cibles`. Renvoie (au moins un éteint, tous éteints à coup sûr)."""
    coupe, tous = False, True
    for relais in cibles:
        etat = hass.states.get(relais)
        if etat is None or etat.state != "on":
            tous = tous and etat is not None and etat.state == "off"
            continue
        try:
            await file_radio_ha.obtenir(hass).appeler("switch", "turn_off", {"entity_id": relais}, blocking=True)
            coupe = True
        except Exception as erreur:
            tous = False
            _LOGGER.error("un relais du chauffage n'a pas pu être coupé : %s", erreur)
    return coupe, tous


async def async_couper_relais_abandonnes(hass, entry):
    """Rechargement après un changement de réglages : un relais que Redoux commandait et qu'il ne commandera plus (passage en
    observation, relais remplacé ou retiré) ne reste pas allumé sans pilote. Les autres ne sont pas touchés."""
    actuels = relais_commandes(entry)
    abandonnes = [r for r in entry.runtime_data.relais_commandes if r not in actuels]
    if not abandonnes or hass.is_stopping:
        return False
    if not await async_pilotait(hass, entry):
        abandonnes = _en_sortie(hass, abandonnes)
    return (await _eteindre(hass, abandonnes))[0]


async def async_couper_relais(hass, entry):
    """P11 : l'entrée est désactivée, supprimée ou ne démarre pas. Coupe les relais allumés que Redoux commandait (chaudière ou
    radiateurs électriques) et lève la réparation « le chauffage ne tourne plus ». En simulation, rien n'est envoyé : les relais
    appartiennent à un autre chauffage. Une seule fois jusqu'au prochain démarrage réussi. Jamais appelée lors d'un simple
    rechargement. Renvoie True si un relais a été coupé."""
    from . import pac_ha
    rendus = hass.data.setdefault(CLE_RELAIS_RENDUS, set())
    if hass.is_stopping or entry.options.get(CLE_MODE) != MODE_ACTIF or entry.entry_id in rendus:
        return False
    if await async_pilotait(hass, entry):
        pac_ha.prevenir_arret(hass, entry)       # pompe à chaleur : les unités restent dans leur état, la personne est prévenue
        cibles = relais_commandes(entry)
    else:
        cibles = _en_sortie(hass, relais_commandes(entry))
    hass.data.pop(CLE_RADIATEURS_EN_SORTIE, None)
    coupe, tous = await _eteindre(hass, cibles)
    if cibles and tous:
        rendus.add(entry.entry_id)
    if coupe:
        cle = "chauffage_arrete_electrique" if relais_radiateurs_a_couper(entry) else "chauffage_arrete"
        reparations.signaler(hass, ID_CHAUFFAGE_ARRETE, cle, False, schema="")
    return coupe


def fiche_depuis_entree(entry):
    """Fiche brute (format `maison.yaml`) reconstruite depuis l'entrée et ses sous-entrées (conversion du lot 2)."""
    try:
        from . import config_modele
    except ImportError as erreur:
        raise ConfigEntryError("conversion de la configuration indisponible : %s" % erreur) from erreur
    # Les sous-entrées de HA portent des `data` en lecture seule (mappingproxy) : on les passe en dictionnaires ordinaires.
    sous_entrees = []
    for sous in entry.subentries.values():
        sous_entrees.append({"subentry_type": sous.subentry_type, "title": sous.title, "unique_id": sous.unique_id,
                             "data": copy.deepcopy(dict(sous.data))})
    return config_modele.entree_vers_fiche(dict(entry.data), dict(entry.options), sous_entrees)


class BusHA(runtime.Bus):
    """Bus du runtime protégé par un verrou : le moteur écrit depuis le fil d'exécution, les entités depuis la boucle.

    Les abonnés du bus sont appelés pendant l'écriture, donc sous le verrou, dans le fil de l'écrivain : ils doivent
    rester brefs (la colle les renvoie dans la boucle)."""

    def __init__(self, horloge=None):
        super().__init__(horloge)
        self.verrou = threading.RLock()

    def est_persiste(self, nom):
        with self.verrou:
            return nom in self._persistees


def _verrouiller(nom):
    methode = getattr(runtime.Bus, nom)

    @functools.wraps(methode)
    def enveloppe(self, *args, **kwargs):
        with self.verrou:
            return methode(self, *args, **kwargs)
    return enveloppe


for _nom in ("lire", "attributs", "existe", "ecrire", "supprimer", "persister", "noms", "lire_reglage", "poser_reglage",
             "attributs_reglage", "noms_reglages", "exporter", "restaurer"):
    setattr(BusHA, _nom, _verrouiller(_nom))


class MondeHA(runtime.Monde):
    """Lectures et appels du moteur vers HA (appelés depuis le fil d'exécution du moteur)."""

    def __init__(self, moteur):
        self._moteur = moteur

    def lire(self, nom):
        return self._moteur.lire_etat_ha(nom)

    def appeler(self, domaine, service, donnees, reponse):
        return self._moteur.appeler_service(domaine, service, donnees, reponse)


class MoteurHA:
    """Un moteur par entrée de configuration."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, fiche_brute=None):
        self.hass = hass
        self.entry = entry
        self.mode = entry.options.get(CLE_MODE, MODE_OBSERVATION)
        self.relais_commandes = relais_commandes(entry)      # réglages de ce chargement (voir `async_couper_relais_abandonnes`)
        self._pilotage_note = None                  # dernière valeur écrite dans le témoin ; None : pas encore lu
        self._temoin_lu = None                      # témoin du pilotage lu au démarrage (voir `_sortir_si_memoire_perdue`)
        self.memoire_perdue = False                 # Redoux pilotait, et sa mémoire ne le dit plus
        self._radiateurs = []                       # têtes virtuelles des radiateurs électriques (voir `climate.py`)
        self._radiateurs_commandes = False          # dernière valeur vue de `commande_radiateurs`
        self._fiche_imposee = fiche_brute           # bancs : fiche fournie sans passer par la conversion de l'entrée
        self.horloge = dt_util.utcnow
        self.bus = BusHA(self.horloge)
        self.contexte = None
        self.modules = {}
        self.memoire = Memoire(hass)
        self.temoin = TemoinPilotage(hass)
        self.decalages = decalage_tetes_ha.creer(hass, entry, self)     # décalage des têtes appris (Store dédié)
        self.pac = None                             # pilote de la pompe à chaleur air/air (posé par `__init__._installer`)
        self.presence = None                        # présence et Confort temporaire (posé par `__init__._installer`)
        self.aeration = None                        # conseils d'aération et saison affichée (idem)
        self.messages = None                        # réglages des messages du téléphone (idem)
        self.delestage = None                       # délestage des radiateurs électriques (idem ; None pour les autres types)
        self.commandes_retenues = decisions.Anneau()
        self.pilotage_reel_coupe_autre_moteur = False   # pilotage réel éteint car un autre moteur est réapparu
        self.erreurs = decisions.Anneau(TAILLE_JOURNAL_ERREURS)
        self.dernier_calcul = None                  # horodatage du dernier calcul terminé
        self.demarre = False
        self._arret = False
        self._abonnes = []
        self._desabonner = []
        self._annuler_maintien = None
        self._annuler_demarrage = None
        self._tampon = []                           # [(phase, Appel, futur)] reçus dans l'instant, triés avant file
        self._vidage_demande = False
        self._file = collections.deque()
        self._runner = None
        self._verrou_calcul = threading.Lock()
        self._monde = MondeHA(self)
        self._noms_ha = []
        self.version_integration = None             # version du manifeste (posée au démarrage)
        self.classement_code = version_code.IDENTIQUE
        self.empreinte_moteur = ""                  # empreinte des 11 modules chargés
        self._sources = None                        # octets de l'instantané du démarrage (si colle ou fiche changée)

    # ------------------------------------------------------------------ propriétés
    @property
    def observation(self):
        return self.mode != MODE_ACTIF

    @property
    def pilotage_reel(self):
        """L'interrupteur « Pilotage réel » est allumé, en mode actif."""
        return not self.observation and str(self.valeur(NOM_PILOTAGE_REEL)) == "on"

    @property
    def commande_radiateurs(self):
        """Redoux commande les radiateurs électriques : « Pilotage réel » et « Chauffage général » allumés. Sinon il les a éteints
        en s'arrêtant, et ne leur envoie plus rien : un autre chauffage peut s'en servir."""
        return self.pilotage_reel and str(self.valeur(NOM_GENERAL)) == "on"

    @property
    def fiche_invalide(self):
        return bool(getattr(self.modules.get("regulateur"), "ERREURS_FICHE", None))

    # ------------------------------------------------------------------ démarrage
    async def async_demarrer(self):
        """Charge la mémoire et le moteur, puis branche les déclencheurs ; le démarrage des fonctions attend HA."""
        fiche = self._fiche_imposee
        await self.decalages.async_charger()
        if fiche is None:
            fiche = decalage_tetes_ha.fiche_pour_moteur(fiche_depuis_entree(self.entry), dict(self.entry.options),
                                                        self.decalages.tetes)
        from homeassistant.loader import async_get_integration
        self.version_integration = str((await async_get_integration(self.hass, DOMAIN)).version)
        self.memoire.version = self.version_integration
        await self._classer_code()
        donnees = await self.memoire.async_charger()
        self._temoin_lu = await self.temoin.async_lire()
        try:
            await self.hass.async_add_executor_job(self._charger, fiche, donnees)
        except ConfigEntryError:
            raise
        except Exception as erreur:
            raise ConfigEntryError("le moteur n'a pas pu être chargé : %s" % erreur) from erreur
        self.contexte.relier_declencheurs(self._planifier_threadsafe)
        self.bus.abonner(self._sur_changement_bus)
        self.memoire.brancher(self.exporter)
        self._pilotage_note = bool((self._temoin_lu or {}).get("pilotage"))
        self._radiateurs_commandes = self.commande_radiateurs
        await self._noter_pilotage()
        self._brancher_horloges()
        self.decalages.brancher()
        self._desabonner.append(self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_FINAL_WRITE, self._ecriture_finale))
        self._annuler_demarrage = async_at_started(self.hass, self._demarrage)

    async def _classer_code(self):
        """E2 / P13 : relit le disque et le compare à l'instantané du démarrage de HA. Si la colle ou la fiche a changé
        (redémarrage nécessaire), les modules du moteur sont chargés depuis l'instantané, cohérents avec l'ancienne colle."""
        try:
            disque = await self.hass.async_add_executor_job(version_code.lire_fichiers, version_code.DOSSIER_PAQUET)
        except OSError as erreur:
            _LOGGER.error("lecture du code sur le disque impossible : %s", erreur)
            return
        instantane = self.hass.data.get(DOMAIN, {}).get(CLE_CODE_DEMARRAGE)
        if instantane is None:          # pas d'instantané (banc sans `async_setup`) : le disque fait foi
            instantane = disque
        e_instantane = version_code.empreintes(instantane)
        e_disque = version_code.empreintes(disque)
        self.classement_code = version_code.classer(e_instantane, e_disque)
        if self.classement_code == version_code.COLLE_OU_FICHE:
            self._sources = version_code.sources_moteur(instantane)
            self.empreinte_moteur = e_instantane["moteur"]
            _LOGGER.warning("mise à jour installée : redémarrage de Home Assistant nécessaire (moteur chargé depuis "
                            "l'instantané du démarrage)")
        else:
            self._sources = None
            self.empreinte_moteur = e_disque["moteur"]

    def infos_code(self):
        """Version de l'intégration, empreinte du moteur chargé et redémarrage nécessaire (diagnostics, `lire_etat`)."""
        return version_code.infos(self.version_integration, self.classement_code, self.empreinte_moteur)

    def appliquer_reparations_cycle_vie(self):
        """À appeler après le branchement du contrôle des réparations : « redémarrage nécessaire » selon le classement
        du code ; l'arrêt de sécurité d'une exécution précédente est effacé (le démarrage a réussi)."""
        if self.classement_code == version_code.COLLE_OU_FICHE:
            reparations.signaler(self.hass, ID_REDEMARRAGE, "redemarrage_necessaire", True, schema="")
        else:
            reparations.effacer(self.hass, ID_REDEMARRAGE)
        reparations.effacer(self.hass, ID_CHAUFFAGE_ARRETE)

    def _charger(self, fiche, donnees):
        """Dans le fil d'exécution : contexte (mémoire restaurée avant les modules) puis chargement des modules."""
        try:
            persistance = runtime.Persistance(donnees)
            self.contexte = runtime.Contexte(fiche, monde=self._monde, horloge=self.horloge, persistance=persistance,
                                             bus=self.bus)
        except ValueError as erreur:
            # Mémoire d'un format ou de noms inconnus : on repart d'un bus vide SANS jamais écraser le stockage.
            _LOGGER.error("mémoire non restaurée (%s) : le stockage est conservé tel quel", erreur)
            self.memoire.protegee = True
            self.memoire.erreur = str(erreur)
            self.bus = BusHA(self.horloge)
            self.contexte = runtime.Contexte(fiche, monde=self._monde, horloge=self.horloge, bus=self.bus)
        for nom, valeur in decisions.reglages_initiaux(self.entry.options).items():
            if self.bus.lire_reglage(nom) is None:
                self.bus.poser_reglage(nom, valeur)
        self._neutraliser_reel_restaure()
        self._sortir_si_memoire_perdue()
        self.modules = runtime.charger_instance(self.contexte, None, self._sources)

    def _neutraliser_reel_restaure(self):
        """Un « reel » restauré de la mémoire (repris de l'ancien moteur, ou resté d'une exécution précédente) ne dit rien du
        présent : tant que le moteur n'a pas recalculé, l'état publié ne peut pas annoncer un pilotage réel que le réglage
        « Pilotage réel » (ou le mode de marche) n'autorise pas. L'état est ramené à « simulation » ; le premier calcul le
        republie. Aucun ordre ne part de cet état : le moteur ne commande qu'après son propre calcul."""
        nom = correspondance.PREFIXE_INTERNE + "regulateur"
        if self.bus.lire(nom) not in ("reel", "suspendu"):
            return
        demande = str(self.bus.lire_reglage(NOM_PILOTAGE_REEL)) == "on"
        if demande and self.entry.options.get(CLE_MODE) == MODE_ACTIF:
            return
        attributs = dict(self.bus.attributs(nom) or {})
        attributs["mode"] = "SIMULATION_AUCUNE_COMMANDE"
        attributs["pilotage_reel_demande"] = False
        self.bus.ecrire(nom, "simulation", attributs)

    def _sortir_si_memoire_perdue(self):
        """Redoux pilotait, mais sa mémoire ne le dit plus (fichier perdu ou illisible) : « Pilotage réel » est donc éteint. Le
        moteur traite alors ce démarrage comme une sortie du pilotage réel : il éteint le relais et le vérifie, au lieu de
        laisser la chaudière allumée sans pilote."""
        if self.observation or self.pilotage_reel or not (self._temoin_lu or {}).get("pilotage"):
            return
        _LOGGER.warning("le pilotage réel était allumé et la mémoire ne le dit plus : sortie du pilotage réel")
        self.memoire_perdue = True
        attributs = dict(self.bus.attributs(decisions.NOM_MEMOIRE_REGULATEUR) or {}, reel_prec=True)
        self.bus.ecrire(decisions.NOM_MEMOIRE_REGULATEUR, "ok", attributs)

    async def _noter_pilotage(self):
        """« Pilotage réel » a changé : écrit tout de suite, sans attendre la sauvegarde différée. Rien si c'est déjà noté."""
        if self._pilotage_note is None or self._pilotage_note == self.pilotage_reel:
            return
        self._pilotage_note = self.pilotage_reel
        await self.temoin.async_noter(self._pilotage_note)
        await self.memoire.async_sauver()

    @callback
    def inscrire_radiateur(self, tete):
        """Une tête virtuelle est prête : elle sera prévenue de la sortie du pilotage réel. Renvoie de quoi la retirer."""
        self._radiateurs.append(tete)
        return lambda: self._radiateurs.remove(tete)

    @callback
    def _suivre_radiateurs(self):
        """« Pilotage réel » ou « Chauffage général » a changé. À l'extinction, les radiateurs électriques sont éteints une fois,
        comme la chaudière ; ensuite, plus aucun ordre."""
        avant, self._radiateurs_commandes = self._radiateurs_commandes, self.commande_radiateurs
        if not self._radiateurs:
            return
        if self._radiateurs_commandes:
            persistent_notification.async_dismiss(self.hass, NOTIFICATION_RADIATEURS)
        elif avant:
            for tete in list(self._radiateurs):
                tete.sortir()
            if not self.pilotage_reel:
                self.prevenir_radiateurs()

    @callback
    def prevenir_radiateurs(self):
        messages_ha.afficher(
            self.hass, "Redoux éteint vos radiateurs et ne les commande plus. Remettez votre ancien chauffage en route, ou "
            "allumez-les vous-même : sans cela, le logement n'est plus chauffé.", TITRE, NOTIFICATION_RADIATEURS)

    def _brancher_horloges(self):
        plan = decisions.plan_declencheurs(self.contexte.declencheurs)
        for delai in plan["periodes"]:
            self._desabonner.append(async_track_time_interval(
                self.hass, functools.partial(self._sur_periode, delai), delai))
        for heure, minute in plan["horaires"]:
            self._desabonner.append(async_track_time_change(
                self.hass, functools.partial(self._sur_horaire, heure, minute), hour=heure, minute=minute, second=0))
        self._noms_ha = plan["noms_ha"]

    @callback
    def _demarrage(self, _hass):
        """HA tourne : on suit les états de HA, puis `startup` (ordre fixe) et premier passage des périodes."""
        self._annuler_demarrage = None
        if self._arret:
            return
        self.demarre = True
        if self._noms_ha:
            self._desabonner.append(async_track_state_change_event(self.hass, self._noms_ha, self._sur_etat_ha))
        self._planifier(self.contexte.declencheurs.appels_demarrage(), PHASE_DEMARRAGE)
        self._planifier(decisions.appels_premiere_echeance(self.contexte.declencheurs), PHASE_NORMALE)

    # ------------------------------------------------------------------ déclencheurs
    @callback
    def _sur_periode(self, delai, _maintenant):
        self._planifier(decisions.appels_periode(self.contexte.declencheurs, delai))

    @callback
    def _sur_horaire(self, heure, minute, _maintenant):
        self._planifier(decisions.appels_horaire(self.contexte.declencheurs, heure, minute))

    @callback
    def _sur_etat_ha(self, evenement):
        nom = evenement.data["entity_id"]
        ancien = evenement.data.get("old_state")
        nouveau = evenement.data.get("new_state")
        with self.bus.verrou:
            self.contexte.signaler_changement(nom, None if ancien is None else str(ancien.state),
                                              None if nouveau is None else str(nouveau.state))
        self._reprogrammer_maintien()

    def _sur_changement_bus(self, nom, ancienne, nouvelle):
        """Écriture du bus (n'importe quel fil) : tout est renvoyé dans la boucle. Ne doit jamais lever."""
        try:
            self.hass.loop.call_soon_threadsafe(self._diffuser, nom, ancienne, nouvelle)
        except RuntimeError:        # boucle fermée (arrêt de HA)
            pass

    @callback
    def _diffuser(self, nom, ancienne, nouvelle):
        if self._arret:
            return
        genre = correspondance.cible(nom)[0]
        if genre == correspondance.PROPRE or (genre == correspondance.INTERNE and self.bus.est_persiste(nom)):
            self.memoire.planifier()
        if nom == NOM_PILOTAGE_REEL:
            self.hass.async_create_task(self._noter_pilotage())
        if nom in (NOM_PILOTAGE_REEL, NOM_GENERAL):
            self._suivre_radiateurs()
        self._reprogrammer_maintien()
        for rappel in list(self._abonnes):
            try:
                rappel(nom, ancienne, nouvelle)
            except Exception:
                _LOGGER.exception("abonné du moteur en erreur")

    @callback
    def _reprogrammer_maintien(self):
        """Une minuterie unique, à la plus proche fin de `state_hold` en cours."""
        if self._annuler_maintien is not None:
            self._annuler_maintien()
            self._annuler_maintien = None
        if self._arret:
            return
        with self.bus.verrou:
            proche = self.contexte.declencheurs.prochaine_echeance()
        if proche is not None:
            self._annuler_maintien = async_track_point_in_utc_time(self.hass, self._sur_maintien, proche)

    @callback
    def _sur_maintien(self, _maintenant):
        self._annuler_maintien = None
        with self.bus.verrou:
            appels = self.contexte.declencheurs.echeances(self.horloge())
        self._planifier(appels)
        self._reprogrammer_maintien()

    # ------------------------------------------------------------------ file d'exécution
    def _planifier_threadsafe(self, appels):
        try:
            self.hass.loop.call_soon_threadsafe(self._planifier, appels, PHASE_NORMALE)
        except RuntimeError:
            pass

    @callback
    def _planifier(self, appels, phase=PHASE_NORMALE, futur=None):
        if self._arret:
            if futur is not None and not futur.done():
                futur.cancel()
            return
        for appel in appels:
            self._tampon.append((phase, appel, futur))
        if self._tampon and not self._vidage_demande:
            self._vidage_demande = True
            self.hass.loop.call_soon(self._transferer)

    @callback
    def _transferer(self):
        """Échéances simultanées : ordre fixe (phase, puis ordre des modules), stable à rang égal."""
        self._vidage_demande = False
        tampon = self._tampon
        self._tampon = []

        def rang(element):
            module = element[1].module
            return element[0], (runtime.ORDRE.index(module) if module in runtime.ORDRE else len(runtime.ORDRE))
        tampon.sort(key=rang)
        for _phase, appel, futur in tampon:
            self._file.append((appel, futur))
        if self._file and (self._runner is None or self._runner.done()):
            self._runner = self.hass.async_create_background_task(self._vider(), "chauffage_predictif_moteur")

    async def _vider(self):
        while self._file and not self._arret:
            appel, futur = self._file.popleft()
            try:
                resultat = await self.hass.async_add_executor_job(self._executer, appel)
            except Exception as erreur:        # déjà journalisée par `_executer`
                if futur is not None and not futur.done():
                    futur.set_exception(erreur)
            else:
                if futur is not None and not futur.done():
                    futur.set_result(resultat)
        while self._file:
            _appel, futur = self._file.popleft()
            if futur is not None and not futur.done():
                futur.cancel()

    def _executer(self, appel):
        """Dans le fil d'exécution : un seul calcul à la fois (verrou)."""
        with self._verrou_calcul:
            if self._arret:
                return None
            debut = time.monotonic()
            try:
                return appel.lancer()
            except Exception as erreur:
                _LOGGER.exception("erreur dans %s.%s", appel.module, getattr(appel.fonction, "__name__", "?"))
                self.erreurs.ajouter({"heure": self.horloge().isoformat(), "module": appel.module,
                                      "fonction": getattr(appel.fonction, "__name__", "?"), "erreur": repr(erreur)})
                raise
            finally:
                duree = time.monotonic() - debut
                self.dernier_calcul = self.horloge()
                if duree > SEUIL_CALCUL_LONG_S:
                    _LOGGER.warning("calcul long : %s.%s a duré %.0f s (le suivant a attendu)", appel.module,
                                    getattr(appel.fonction, "__name__", "?"), duree)

    async def executer_service(self, nom_fonction, donnees):
        """Exécute la fonction `@service` du moteur dans la file ; renvoie son résultat."""
        modele = self.contexte.declencheurs.services.get(nom_fonction)
        if modele is None:
            raise KeyError("fonction du moteur absente : " + nom_fonction)
        appel = runtime.Appel(modele.fonction, modele.module, dict(donnees))
        futur = self.hass.loop.create_future()
        self._planifier([appel], PHASE_NORMALE, futur)
        return await futur

    async def async_attendre_repos(self):
        """Attend que la file soit vide et qu'aucun calcul ne tourne (bancs). Sans minuterie : utilisable avec une horloge figée."""
        while True:
            if self._vidage_demande or self._tampon:
                await asyncio.sleep(0)
            elif self._runner is not None and not self._runner.done():
                await asyncio.wait({self._runner})
            elif self._file:
                await asyncio.sleep(0)
            else:
                return True

    # ------------------------------------------------------------------ monde (fil d'exécution du moteur)
    def _dans_la_boucle(self):
        return threading.get_ident() == self.hass.loop_thread_id

    def lire_etat_ha(self, nom):
        """Lecture fraîche d'un état de HA depuis le fil du moteur, au format `Valeur` (jamais de lecture d'un réglage)."""
        if self._dans_la_boucle():
            etat = self.hass.states.get(nom)
        else:
            etat = run_callback_threadsafe(self.hass.loop, self.hass.states.get, nom).result(DELAI_APPEL_S)
        return decisions.valeur_depuis_etat(runtime, etat)

    def appeler_service(self, domaine, service, donnees, reponse):
        """Appel de service du moteur : barrière du mode, puis appel bloquant dans la boucle (délai de 60 s)."""
        if self._arret:
            raise RuntimeError("moteur arrêté : appel de service refusé")
        if self.decalages.actif:
            # Décalage de chaque tête : la valeur apprise remplace celle que le moteur envoie à toutes (voir `decalage_tetes`).
            cible = (donnees or {}).get("entity_id")
            actuelle = None
            if isinstance(cible, str) and cible in self.decalages.entites_decalage():
                valeur = self.lire_etat_ha(cible)       # lecture sûre depuis le fil du moteur
                try:
                    actuelle = float(valeur) if valeur is not None else None
                except (TypeError, ValueError):
                    actuelle = None
            donnees = decalage_tetes.traiter_appel(domaine, service, donnees, self.decalages.entites_decalage(),
                                                   self.decalages.appris(), self.decalages.fixe_voulu, actuelle)
            if donnees is None:
                return None
        donnees = decisions.adapter_avertissement(domaine, donnees, self.entry.options)      # installations sans chaudière
        if donnees is not None and self.pac is not None:             # pompe à chaleur : ni têtes, ni vannes (voir `pac_ha.py`)
            donnees = self.pac.adapter_appel(domaine, donnees)
        if donnees is not None and self.delestage is not None:       # radiateur mis en attente : ses alertes n'ont pas d'objet
            donnees = self.delestage.adapter_appel(domaine, donnees)
        if donnees is None:
            return None
        if domaine == "switch" and self.fiche_invalide and not self.pilotage_reel:
            # Configuration invalide : le moteur coupe le relais par sécurité, mais en simulation il n'est pas à lui.
            _LOGGER.debug("simulation : commande retenue %s.%s", domaine, service)
            return None
        if (domaine == "climate" and not self.observation and not self.commande_radiateurs
                and radiateurs_electriques.est_electrique(self.entry.options)):
            # À sa sortie du pilotage réel, le moteur envoie Éco à chaque tête : une vraie tête la tient seule, mais un radiateur
            # électrique ne la tiendrait que commandé par Redoux. Il est éteint à la place (voir `_suivre_radiateurs`).
            _LOGGER.debug("radiateurs non commandés : ordre retenu %s.%s", domaine, service)
            return None
        action, domaine, service, donnees = decisions.decider(self.mode, domaine, service, donnees)
        if action == decisions.RETENIR:
            self.commandes_retenues.ajouter(decisions.entree_commande(self.horloge(), domaine, service, donnees))
            _LOGGER.debug("observation : commande retenue %s.%s", domaine, service)
            return None
        if self.messages is not None:                                # téléphone : aucun, normal, urgent, ou plus tard
            donnees = self.messages.traiter(domaine, service, donnees)
            if donnees is None:
                return None
        donnees = messages_ha.traduits(self.hass, domaine, donnees)
        if self._dans_la_boucle():
            raise RuntimeError("appel de service du moteur depuis la boucle de HA")
        programme_cal = None
        if (domaine, service) == ("calendar", "get_events") and reponse:
            # Le programme de la semaine est dans un second calendrier : le moteur lit les deux comme un seul.
            programme_cal = programme.a_fusionner(self.entry, donnees)
        if programme_cal is not None:
            appel = programme.async_get_events_fusionnes(self.hass, donnees, programme_cal)
        elif (domaine, service) == ("calendar", "get_events") and reponse:
            appel = self._lire_evenements(domaine, service, donnees)
        elif self.pac is not None and domaine == "climate":
            # Têtes virtuelles d'une pompe à chaleur : rien ne part par radio, les ordres aux unités viennent de `pac_ha.py`.
            appel = self.hass.services.async_call(domaine, service, donnees, blocking=True)
        else:
            # Les ordres aux appareils passent par la file radio (écart minimal, coupure prioritaire, doublons, compteur).
            appel = file_radio_ha.obtenir(self.hass).appeler(domaine, service, donnees, blocking=True,
                                                             return_response=bool(reponse))
        if self.presence is not None and (domaine, service) == ("calendar", "get_events") and reponse:
            appel = self._completer(appel)
        futur = asyncio.run_coroutine_threadsafe(appel, self.hass.loop)
        try:
            return futur.result(DELAI_APPEL_S)
        except concurrent.futures.TimeoutError:
            futur.cancel()
            raise

    async def _completer(self, lecture):
        """Programme lu, plus les périodes de Confort temporaire et de présence (voir `presence_ha.py`)."""
        return self.presence.completer(await lecture)

    async def _lire_evenements(self, domaine, service, donnees):
        """Lecture d'un calendrier sans programme local : une seule zone, les titres « mode seul » sont complétés."""
        reponse = await file_radio_ha.obtenir(self.hass).appeler(domaine, service, donnees, blocking=True, return_response=True)
        return programme.reecrire_titres(self.hass, reponse)

    # ------------------------------------------------------------------ interface publique (entités, services)
    def zones_sans_grille(self):
        """Noms des zones dont la semaine n'est pas encore enregistrée dans l'onglet Programme (« reste à faire »)."""
        return programme.zones_sans_grille(self.hass, self.entry)

    def valeur(self, nom):
        """Valeur (texte) d'un état interne du moteur ou d'un réglage de l'utilisateur ; None si absent."""
        genre = correspondance.cible(nom)[0]
        if genre == correspondance.PROPRE:
            return self.bus.lire_reglage(nom)
        return self.bus.lire(nom)

    def attributs(self, nom):
        genre = correspondance.cible(nom)[0]
        if genre == correspondance.PROPRE:
            return self.bus.attributs_reglage(nom)
        return self.bus.attributs(nom)

    def abonner(self, rappel):
        """`rappel(nom, ancienne, nouvelle)` est appelé dans la boucle à chaque changement ; renvoie le désabonnement."""
        self._abonnes.append(rappel)

        def desabonner():
            if rappel in self._abonnes:
                self._abonnes.remove(rappel)
        return desabonner

    def ecrire_reglage(self, nom, valeur):
        """Pose la valeur d'un réglage de l'utilisateur (entité de l'intégration) ; déclenche le moteur comme sous HA."""
        self.bus.poser_reglage(nom, valeur)

    async def appuyer(self, nom_bouton):
        """Bouton : `recalculer` relance le calcul ; un bouton « pile changée » reçoit l'horodatage de l'appui."""
        if nom_bouton == BOUTON_RECALCULER:
            await self.executer_service(SERVICES_MOTEUR["recalculer"], {})
            return
        self.bus.poser_reglage(nom_bouton, self.horloge().isoformat())

    def signaler_suivi(self, etat):
        if etat not in ETATS_SUIVI:
            raise ValueError("état de suivi inconnu : " + str(etat))
        self.bus.ecrire(correspondance.PREFIXE_INTERNE + "suivi_claude", etat)

    def exporter(self):
        """Contenu à enregistrer dans le stockage (états persistés et réglages)."""
        return self.bus.exporter()

    def etat_complet(self):
        """Bus interne complet, clé par clé (service `lire_etat`, diagnostics)."""
        cles = {}
        with self.bus.verrou:
            for nom in self.bus.noms():
                valeur = self.bus.lire(nom)
                cles[nom] = {"etat": None if valeur is None else str(valeur), "attributs": self.bus.attributs(nom)}
            reglages = {}
            for nom in self.bus.noms_reglages():
                valeur = self.bus.lire_reglage(nom)
                reglages[nom] = None if valeur is None else str(valeur)
        return decisions.serialisable({
            "mode": self.mode,
            "demarre": self.demarre,
            "dernier_calcul": None if self.dernier_calcul is None else self.dernier_calcul.isoformat(),
            "commandes_retenues": self.commandes_retenues.total,
            "memoire_protegee": self.memoire.protegee,
            "code": self.infos_code(),
            "cles": cles,
            "reglages": reglages,
        })

    # ------------------------------------------------------------------ arrêt
    async def _ecriture_finale(self, _evenement):
        await self.memoire.async_sauver()

    async def async_decharger(self):
        """Annule tout, attend la fin du calcul en cours, sauvegarde immédiatement la mémoire."""
        self._arret = True
        if self._annuler_demarrage is not None:
            self._annuler_demarrage()
            self._annuler_demarrage = None
        if self._annuler_maintien is not None:
            self._annuler_maintien()
            self._annuler_maintien = None
        for annuler in self._desabonner:
            annuler()
        self._desabonner = []
        for _phase, _appel, futur in self._tampon:
            if futur is not None and not futur.done():
                futur.cancel()
        self._tampon = []
        for _appel, futur in list(self._file):
            if futur is not None and not futur.done():
                futur.cancel()
        self._file.clear()
        if self._runner is not None and not self._runner.done():
            await asyncio.wait({self._runner}, timeout=ATTENTE_DECHARGEMENT_S)
        self._abonnes = []
        await self.decalages.async_arreter()
        if self.contexte is not None:
            await self.memoire.async_sauver()
        self.memoire.annuler_minuteur()
