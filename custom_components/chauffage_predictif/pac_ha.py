"""Pilote de la pompe à chaleur air/air : lit ce que le moteur publie et l'état des unités, appelle `pac_pur.cycle`, envoie les
ordres. Un passage par minute au plus, et à chaque changement d'une unité ou du moteur.

Les ordres ne partent que si TOUT est réuni : intégration en mode actif, interrupteur « Pilotage réel » allumé, aucun autre
moteur de chauffage en service, calcul du moteur récent. Sinon le pilote calcule et note « Aurait réglé… ». Quand le pilotage
réel s'arrête, ou quand l'intégration est déchargée, les unités restent dans leur état : jamais d'arrêt brutal.

La mémoire (gestes, corrections apprises, ordres du jour, journal) est dans un Store à part."""
import asyncio
import collections
import copy
import datetime as dt
import logging

from homeassistant.components import persistent_notification
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from . import const, descriptions, pac, pac_pur, reparations
from .const import CLE_MODE, CLE_SANS_RECHARGEMENT, DOMAIN, MODE_ACTIF
from .entite import pieces_de

_LOGGER = logging.getLogger(__name__)

CLE_STORE = DOMAIN + ".pac"
VERSION_STORE = 1
DELAI_SAUVEGARDE_S = 30
PERIODE = dt.timedelta(minutes=1)
DELAI_ORDRE_S = 30                         # attente maximale de la réponse d'un appel de service
CALCUL_AGE_MAX_MIN = 16.0                  # le moteur calcule toutes les 5 min : au-delà, sa demande n'est plus suivie
LIBERATION_MIN = 15.0                      # l'apprentissage reprend quand plus aucune unité ne le fausse depuis ce temps

NOM_PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"
NOM_GENERAL = "input_boolean.chauffage_general"
NOM_PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
NOM_CONFORT = const.CONSIGNES_INITIALES["confort"]
NOTIFICATION_ARRET = DOMAIN + "_pac_arret"


# Unité configurée : entité, clé de la pièce, nom d'usage, tête virtuelle que voit le moteur.
Unite = collections.namedtuple("Unite", "entite piece nom tete")


def unites_de_entree(entry):
    """Unités configurées, dans l'ordre des pièces."""
    res = []
    for _sous, cle, titre, donnees in pieces_de(entry):
        for rang, entite in enumerate(pac.unites_de_piece(donnees), start=1):
            res.append(Unite(entite, cle, pac.nom_unite(donnees.get("nom") or titre, rang), pac.entite_tete(cle, rang)))
    return res


async def async_plateforme(hass, entite):
    """(intégration qui fournit l'entité ou None, vrai si ses ordres passent par le nuage)."""
    ligne = er.async_get(hass).async_get(entite)
    if ligne is None:
        return None, True
    try:
        classe = (await async_get_integration(hass, ligne.platform)).iot_class
    except Exception:                      # intégration inconnue : prudence
        classe = None
    return ligne.platform, pac.par_nuage(ligne.platform, classe)


def creer(hass, entry, moteur):
    """Le pilote de l'entrée, ou None pour un autre type de chauffage."""
    return PilotePac(hass, entry, moteur) if pac.est_pac(entry.options) else None


def prevenir_arret(hass, entry):
    """Intégration désactivée, supprimée ou qui ne démarre pas : les unités en marche le restent, la personne est prévenue."""
    if not pac.est_pac(entry.options) or entry.options.get(CLE_MODE) != MODE_ACTIF or hass.is_stopping:
        return False
    for u in unites_de_entree(entry):
        etat = hass.states.get(u.entite)
        if etat is not None and etat.state not in pac.ETATS_ILLISIBLES + (pac_pur.ARRET,):
            reparations.signaler(hass, "chauffage_arrete", "chauffage_arrete_pac", False, schema="")
            return True
    return False


class PilotePac:
    """Un objet par entrée ; `entry.runtime_data.pac`."""

    def __init__(self, hass, entry, moteur):
        self.hass, self.entry, self.moteur = hass, entry, moteur
        self.unites = unites_de_entree(entry)
        self._noms_pieces = {cle: donnees.get("nom") or titre for _sous, cle, titre, donnees in pieces_de(entry)}
        self.memoire = {}
        self.publication = {}
        self.sans_commande = ""            # pourquoi aucun ordre ne part, en langage courant
        self._rafraichies = ()             # noms des pièces rafraîchies depuis peu : instantané lu par le fil du moteur
        self._a_la_main = ()               # clés des pièces que la personne a cessé de chauffer : idem
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self._contacts = {cle: pac.contacts_de_piece(donnees) for _sous, cle, _titre, donnees in pieces_de(entry)}
        self._plateformes = {}
        self._abonnes = []
        self._arrets = []
        self._verrou = asyncio.Lock()
        self._en_attente = False
        self._essai = False
        self._arret = False

    # ------------------------------------------------------------------ état
    @property
    def reel(self):
        """Les ordres partent vers les unités."""
        self.sans_commande = self._pourquoi_sans_commande()
        return not self.sans_commande

    def _pourquoi_sans_commande(self):
        if self._arret:
            return "l'intégration s'arrête"
        if self.moteur.observation:
            return "observation seule"
        if descriptions.autre_moteur_recent(self.hass):
            return "un autre chauffage est en service"
        if str(self.moteur.valeur(NOM_PILOTAGE_REEL)) != "on":
            return "simulation : le pilotage réel est éteint"
        return ""

    @property
    def journal(self):
        return [ligne.get("t") for ligne in self.memoire.get("journal", [])]

    @property
    def clim(self):
        return pac.clim(self.entry.options)

    def consignes_clim(self):
        """{"confort", "eco"} réellement appliquées : la climatisation reste au-dessus de la consigne de chauffage Confort."""
        confort, eco = pac_pur.consignes_clim({"clim": self.clim}, pac.nombre(self.moteur.valeur(NOM_CONFORT)))
        return {"confort": confort, "eco": eco}

    def minimum_clim(self, cle):
        """Plus petite température de climatisation permise : 3 °C au-dessus du chauffage Confort ; l'Éco, au moins le Confort."""
        if cle == "eco":
            return self.consignes_clim()["confort"]
        chauffage = pac.nombre(self.moteur.valeur(NOM_CONFORT))
        return pac.CLIM_MIN_C if chauffage is None else max(pac.CLIM_MIN_C, chauffage + pac_pur.ECART_CHAUD_FROID_C)

    @property
    def pause_apprentissage(self):
        """Les mesures sont mises de côté par le pilote lui-même (et non par la personne)."""
        return bool((self.memoire.get("mesures") or {}).get("nous"))

    def etat(self, unite):
        etat = self.hass.states.get(unite)
        return pac.etat_unite(None if etat is None else etat.state, None if etat is None else etat.attributes)

    def _attributs(self, unite):
        etat = self.hass.states.get(unite)
        return {} if etat is None else dict(etat.attributes)

    def etats(self):
        return {u.entite: self.etat(u.entite) for u in self.unites}

    def attributs_publies(self):
        """Attributs du capteur « Pompe à chaleur » : tout ce que montre l'onglet du panneau."""
        etats = self.etats()
        return {"lignes": pac.lignes_unites(self.publication, etats), "groupes": pac.lignes_groupes(self.publication),
                "pieces": {cle: pac.lignes_unites(self.publication, etats, cle) for cle in self._noms_pieces},
                "ordres_jour": self.publication.get("ordres_jour", 0), "journal": self.journal,
                "limite_jour": min([pac_pur.ORDRES_JOUR_MAX[self.liaison(u.entite)[1]] for u in self.unites], default=None),
                "aucune_commande_car": self.sans_commande,
                "apprentissage_en_pause": self.pause_apprentissage, "unites": copy.deepcopy(self.publication.get("unites") or {})}

    def abonner(self, rappel):
        self._abonnes.append(rappel)

        def desabonner():
            if rappel in self._abonnes:
                self._abonnes.remove(rappel)
        return desabonner

    @callback
    def _notifier(self):
        for rappel in list(self._abonnes):
            try:
                rappel()
            except Exception:
                _LOGGER.exception("abonné de la pompe à chaleur en erreur")

    # ------------------------------------------------------------------ démarrage et arrêt
    async def async_demarrer(self):
        contenu = await self._store.async_load()
        if isinstance(contenu, dict):
            self.memoire = contenu
        for u in self.unites:
            self._plateformes[u.entite] = await async_plateforme(self.hass, u.entite)
        self._arrets.append(self.moteur.abonner(self._sur_moteur))
        if self.unites:
            suivis = [u.entite for u in self.unites] + [c for contacts in self._contacts.values() for c in contacts]
            self._arrets.append(async_track_state_change_event(self.hass, suivis, self._planifier))
        self._arrets.append(async_track_time_interval(self.hass, self._planifier, PERIODE))
        self._arrets.append(async_at_started(self.hass, self._planifier))
        self.entry.async_on_unload(self.async_arreter)

    async def async_arreter(self):
        """Déchargement : plus aucun ordre, les unités gardent leur état, la mémoire est écrite. Sans effet la seconde fois."""
        if self._arret:
            return
        self._arret = True
        for arret in self._arrets:
            arret()
        self._arrets = []
        async with self._verrou:               # un ordre en route se termine
            if self.memoire.get("reel_prec"):
                pac_pur.journaliser(self.memoire, dt_util.now(), "Redoux s'arrête ou se recharge : vos unités restent dans leur état")
            await self._store.async_save(self.memoire)

    @callback
    def _sur_moteur(self, nom, _ancienne, _nouvelle):
        if nom in (descriptions.interne("regulateur"), NOM_PILOTAGE_REEL, NOM_GENERAL, NOM_CONFORT):
            self._planifier()

    @callback
    def _planifier(self, *_arguments):
        """Un passage dès que possible ; plusieurs demandes d'affilée n'en font qu'un."""
        if self._arret or self._en_attente:
            return
        self._en_attente = True
        self.entry.async_create_background_task(self.hass, self._passage(), "chauffage_predictif_pac")

    async def _passage(self):
        try:
            await self.async_cycle()
        except Exception:
            _LOGGER.exception("passage de la pompe à chaleur en erreur")

    # ------------------------------------------------------------------ un passage
    async def async_cycle(self):
        async with self._verrou:
            self._en_attente = False
            if self._arret or self._essai or not self.hass.is_running or self._pilotage_inconnu():
                return
            maintenant = dt_util.now()
            reel = self.reel
            self._suivre_sortie(reel, maintenant)
            reg = self.moteur.attributs(descriptions.interne("regulateur")) or {}
            zones = reg.get("zones") if isinstance(reg.get("zones"), dict) else {}
            age = pac_pur.minutes_depuis(reg.get("updated_at"), maintenant)
            frais = self.moteur.dernier_calcul is not None and age is not None and age <= CALCUL_AGE_MAX_MIN
            self._proteger_apprentissage(zones, reel and reg.get("mode") == "REEL", maintenant)
            if frais:
                cfg, ent, limitees = self._entree(reg, zones, reel, maintenant)
                avant = copy.deepcopy(self.memoire.get("unites") or {})
                commandes, self.publication = pac_pur.cycle(cfg, ent, self.memoire)
                for unite, (mode, raison) in limitees.items():
                    ligne = self.publication["unites"][unite]
                    if self.publication["groupes"][ligne["groupe"]]["mode"] == mode:
                        ligne["raison"] = raison
                self._annuler(await self._envoyer(commandes), avant, ent["splits"], maintenant)
                await self._ventiler(self.publication["ventilations"])
            else:
                self.sans_commande = self.sans_commande or "calcul du chauffage attendu"
            self._suivre_absentes(maintenant)
            self._reparations(maintenant)
            self._a_la_main = self._pieces_a_la_main()
            self._rafraichies = tuple(self._noms_pieces[cle] for cle in self._noms_pieces if self._clim_recente(cle, maintenant))
            self._store.async_delay_save(lambda: self.memoire, DELAI_SAUVEGARDE_S)
        self._notifier()

    def _pilotage_inconnu(self):
        """Démarrage : Redoux pilotait avant l'arrêt et l'interrupteur « Pilotage réel » n'est pas encore restauré. Rien n'est conclu,
        sinon la personne lirait à tort que Redoux ne commande plus rien, et les gestes en cours seraient oubliés."""
        return bool(self.memoire.get("reel_prec")) and self.moteur.valeur(NOM_PILOTAGE_REEL) is None

    def _clim_recente(self, cle, maintenant):
        """La climatisation tourne dans la pièce, ou y a tourné depuis moins d'une heure."""
        age = pac_pur.minutes_depuis((self.memoire.get("clim_vue") or {}).get(cle), maintenant)
        return age is not None and age < pac.APRES_CLIM_FENETRE_MIN

    def _contact_ouvert(self, cle, maintenant):
        """Une fenêtre de la pièce est ouverte depuis CONTACT_OUVERT_MIN, d'après son contact."""
        for contact in self._contacts.get(cle, ()):
            etat = self.hass.states.get(contact)
            if etat is not None and etat.state == "on" and (maintenant - etat.last_changed).total_seconds() >= pac.CONTACT_OUVERT_MIN * 60:
                return True
        return False

    def _pieces_a_la_main(self):
        """Pièces dont aucune unité ne chauffe parce que la personne l'a voulu : une chauffe sans effet y est normale."""
        pieces = {}
        for u in (self.publication.get("unites") or {}).values():
            pieces.setdefault(pac.cle_piece(u["piece"]), []).append(not u["pilote"] or u["main"] not in (None, pac_pur.CHAUD))
        return tuple(cle for cle, toutes in pieces.items() if all(toutes))

    def _programmees(self):
        """Noms des unités dont une programmation est allumée dans l'application du fabricant (Onecta la montre dans une liste)."""
        registre, noms = er.async_get(self.hass), []
        for u in self.unites:
            ligne = registre.async_get(u.entite)
            if not pac.unite_pilotee(self.entry.options, u.entite) or ligne is None or ligne.device_id is None or ligne.platform not in pac.PLATEFORMES_NUAGE:
                continue
            for voisine in er.async_entries_for_device(registre, ligne.device_id):
                etat = self.hass.states.get(voisine.entity_id)
                if voisine.domain == "select" and voisine.translation_key == "schedule" and voisine.platform == ligne.platform \
                        and etat is not None and etat.state not in ("off", "unknown", "unavailable"):
                    noms.append(u.nom)
                    break
        return noms

    def _entree(self, reg, zones, reel, maintenant):
        """(cfg, ent, {unité: (mode qu'elle ne propose pas, explication)}) pour `pac_pur.cycle`."""
        calendrier = (self.moteur.attributs(descriptions.interne("calendar_state")) or {}).get("zones") or {}
        previsions = (self.moteur.attributs(descriptions.interne("weather_forecast")) or {}).get("forecast")
        confort = pac.nombre(self.moteur.valeur(NOM_CONFORT))
        general = str(self.moteur.valeur(NOM_GENERAL)) == "on"
        pieces, splits, limitees = {}, {}, {}
        for unite, cle, nom, _tete in self.unites:
            attributs = self._attributs(unite)
            if cle not in pieces:
                zone = zones.get(cle) or {}
                evenements = (calendrier.get(zone.get("zone_calendrier")) or {}).get("events")
                pieces[cle] = pac.demande_piece(zone, evenements, maintenant, general, confort, self._clim_recente(cle, maintenant),
                                                 self._contact_ouvert(cle, maintenant))
            piece = cle
            if attributs.get("hvac_modes") or self.etat(unite)["disponible"]:
                chauffe, refroidit = pac.sait_chauffer(attributs), pac.sait_refroidir(attributs)
                piece, pieces[piece] = pac.piece_vue(cle, pieces[cle], chauffe, refroidit)
                if not refroidit:
                    limitees[unite] = (pac_pur.FROID, "cette unité ne sait pas refroidir")
                elif not chauffe:
                    limitees[unite] = (pac_pur.CHAUD, "cette unité ne sait pas chauffer")
            splits[unite] = {"piece": piece, "nom": nom, "groupe": pac.groupe_de(self.entry.options, unite),
                             "pilote": pac.unite_pilotee(self.entry.options, unite),
                             "nuage": self.liaison(unite)[1],
                             "chaud": pac.plage(attributs, pac_pur.PLAGE_CHAUD), "froid": pac.plage(attributs, pac_pur.PLAGE_FROID),
                             "pas": pac.pas(attributs)}
        ent = {"maintenant": maintenant, "reel": reel, "dehors": pac.nombre(reg.get("temperature_exterieure")),
               "dehors_moyen": pac.dehors_moyen(previsions, maintenant), "pieces": pieces, "splits": self.etats()}
        cfg = {"splits": splits, "clim": self.clim, "reprise_confort": self.reglage("reprise_confort"),
               "nuit_discrete": self.reglage("nuit_discrete")}
        return cfg, ent, limitees

    async def _ventiler(self, ventilations):
        """Vitesses de ventilation décidées pour la nuit, déjà comptées par `pac_pur`."""
        for unite, vitesse in ventilations:
            if self.reel and self.etat(unite)["disponible"]:
                await self.async_appeler([("set_fan_mode", {"entity_id": unite, "fan_mode": vitesse})], 1)

    async def _envoyer(self, commandes):
        """Arrêts, puis unités qui quittent l'ancien mode, puis les autres : la première unité allumée impose son mode au groupe.
        Un arrêt qui échoue retient les départs du même groupe dans un autre mode : ils se mettraient en veille.
        Renvoie les ordres laissés de côté : [(unité, ordre, raison)]. Un appel tenté, même refusé, n'en fait pas partie."""
        groupes = {u: pac.groupe_de(self.entry.options, u) for u, _o in commandes}
        en_marche, laisses = {}, []          # en_marche : {groupe: mode d'une unité qui n'a pas pu être arrêtée}
        commandes = sorted(commandes, key=lambda c: (c[1]["mode"] != pac_pur.ARRET, self.etat(c[0])["mode"] == pac_pur.ARRET))
        for unite, ordre in commandes:
            etat, attributs, groupe = self.etat(unite), self._attributs(unite), groupes[unite]
            plateforme, nuage = self.liaison(unite)
            a_faire = pac.appels(unite, ordre, etat["mode"], plateforme)
            depart = ordre["mode"] != pac_pur.ARRET
            raison = None
            if not self.reel:                                      # relu juste avant chaque ordre
                raison = self.sans_commande
            elif not etat["disponible"]:
                raison = "l'unité ne répond plus"
            elif depart and en_marche.get(groupe, ordre["mode"]) != ordre["mode"]:
                raison = "une autre unité du groupe n'a pas pu être arrêtée"
            elif depart and ordre["mode"] not in [str(m) for m in attributs.get("hvac_modes") or []]:
                raison = "l'unité ne propose pas ce mode"
            elif self.memoire.get("ordres_jour", 0) + len(a_faire) - 1 > pac_pur.ORDRES_JOUR_MAX[nuage]:
                raison = "nombre d'échanges du jour atteint"       # le plafond porte sur les appels réels ; un est déjà compté
            if raison is not None:
                laisses.append((unite, ordre, raison))
            elif not await self.async_appeler(a_faire, 1) and not depart:
                en_marche[groupe] = etat["mode"]
        return laisses

    def _annuler(self, laisses, avant, etats, maintenant):
        """Un ordre décidé puis laissé de côté n'a jamais existé pour l'unité : sa mémoire (ordre, ordres récents, choix de la
        personne, dernier état vu) redevient celle d'avant le passage, et il n'est plus compté. Sinon `pac_pur` attendrait sa réponse, puis signalerait à
        tort une unité qui ne suit pas. Le journal garde la décision, suivie de la raison. `avant` : mémoire des unités avant le
        passage ; `etats` : unités telles que le passage les a vues."""
        for unite, ordre, raison in laisses:
            self.memoire["unites"][unite] = avant.get(unite, {})
            self.memoire["ordres_jour"] = max(0, self.memoire.get("ordres_jour", 0) - 1)
            minute = self.memoire.get("minute") or {}
            if "n" in minute:
                minute["n"] = max(0, minute["n"] - pac_pur.appels_de(etats[unite]["mode"], (ordre["mode"], ordre["consigne"])))
            ligne = self.publication["unites"][unite]
            ligne["raison"] = "ordre non envoyé, " + raison
            pac_pur.journaliser(self.memoire, maintenant, "%s : %s" % (ligne["nom"], ligne["raison"]))
        self.publication["ordres_jour"] = self.memoire.get("ordres_jour", 0)

    async def async_appeler(self, a_faire, deja_comptes=0):
        """Envoie les appels d'un ordre dans l'ordre et les compte ; faux si l'un d'eux échoue (les suivants ne partent pas)."""
        for rang, (service, donnees) in enumerate(a_faire):
            if rang >= deja_comptes:
                self.memoire["ordres_jour"] = self.memoire.get("ordres_jour", 0) + 1
            jour = dt_util.now().date().isoformat()
            self.memoire["appels_reels"] = {"jour": jour, "n": self._appels_reels(jour) + 1}
            try:
                async with asyncio.timeout(DELAI_ORDRE_S):
                    await self.hass.services.async_call("climate", service, donnees, blocking=True)
            except Exception as erreur:          # l'unité n'a pas pris l'ordre : `pac_pur` le verra et réessaiera
                _LOGGER.warning("ordre non pris par une unité de la pompe à chaleur : %s", erreur)
                return False
        return True

    def _appels_reels(self, jour):
        """Appels vraiment envoyés ce jour-là, essais compris (la simulation compte aussi ses ordres imaginés dans `ordres_jour`)."""
        reels = self.memoire.get("appels_reels") or {}
        return reels.get("n", 0) if reels.get("jour") == jour else 0

    def liaison(self, unite):
        """(intégration qui fournit l'unité, vrai si ses ordres passent par le nuage du fabricant)."""
        return self._plateformes.get(unite, (None, True))

    def voisines(self, unite):
        """Les autres unités du même groupe extérieur."""
        groupe = pac.groupe_de(self.entry.options, unite)
        return [u.entite for u in self.unites if u.entite != unite and pac.groupe_de(self.entry.options, u.entite) == groupe]

    def en_veille(self, unite):
        """Une autre unité du groupe impose le mode opposé : cette unité ne chauffe pas et ne refroidit pas."""
        return pac.en_veille(self.etat(unite)["mode"], [self.etat(v)["mode"] for v in self.voisines(unite)],
                             pac.mode_groupe(self.publication, unite))

    def chauffe(self, unite):
        """L'unité donne vraiment de la chaleur (lu par sa tête virtuelle, donc par le moteur)."""
        etat = self.hass.states.get(unite)
        return etat is not None and pac.chauffe_reelle(etat.state, etat.attributes) and not self.en_veille(unite)

    # ------------------------------------------------------------------ entrée et sortie du pilotage réel
    def _suivre_sortie(self, reel, maintenant):
        """Entrée et sortie du pilotage réel."""
        avant, self.memoire["reel_prec"] = self.memoire.get("reel_prec"), reel
        if reel:
            persistent_notification.async_dismiss(self.hass, NOTIFICATION_ARRET)
            if not avant:          # les ordres imaginés en simulation ne disent rien des vraies unités : ni attente, ni mode à quitter
                for m in (self.memoire.get("unites") or {}).values():
                    for cle in ("ordre", "simule", "recents", "marche_mode", "marche_depuis"):
                        m.pop(cle, None)
                for groupe in (self.memoire.get("groupes") or {}).values():
                    groupe.pop("derniere_marche", None)
                self.memoire["ordres_jour"] = self._appels_reels(maintenant.date().isoformat())     # le plafond du jour ne porte que sur eux
        if not avant or reel:
            return
        etats = self.etats()
        lignes = "\n".join("- %s : %s" % (u.nom, pac.texte_etat(etats[u.entite]["mode"], etats[u.entite]["consigne"])) for u in self.unites)
        pac_pur.journaliser(self.memoire, maintenant, "Fin du pilotage réel : vos unités restent dans leur état")
        persistent_notification.async_create(
            self.hass, "Redoux ne commande plus vos unités. Elles restent dans leur état :\n%s\n\nRéglez-les vous-même si besoin."
            % lignes, title=const.TITRE, notification_id=NOTIFICATION_ARRET)

    # ------------------------------------------------------------------ apprentissage du moteur
    def _proteger_apprentissage(self, zones, reel, maintenant):
        """Met les mesures de côté (réglage « Mesures perturbées », que le moteur respecte déjà) quand une unité rafraîchit, ou
        chauffe sans demande du moteur. Le réglage posé par la personne n'est jamais touché ; si elle éteint celui du pilote,
        il n'est pas remis avant la fin de l'épisode."""
        suivi = self.memoire.setdefault("mesures", {})
        fausse = False
        for unite, cle, _nom, _tete in self.unites:
            etat = self.hass.states.get(unite)
            if etat is None:
                continue
            if self.en_veille(unite):
                continue
            if pac.rafraichit(etat.state, etat.attributes):
                self.memoire.setdefault("clim_vue", {})[cle] = maintenant.isoformat()
            fausse = fausse or pac.mesures_faussees(etat.state, etat.attributes, zones.get(cle), reel)
        allume = str(self.moteur.valeur(NOM_PERTURBATION)) == "on"
        if suivi.get("nous") and not allume:
            suivi["nous"] = False
        if fausse:
            suivi["vue"] = maintenant.isoformat()
            if not suivi.get("episode"):
                suivi["episode"] = True
                if not allume:
                    self.moteur.ecrire_reglage(NOM_PERTURBATION, "on")
                    suivi["nous"] = True
            return
        depuis = pac_pur.minutes_depuis(suivi.get("vue"), maintenant)
        if suivi.get("episode") and (depuis is None or depuis >= LIBERATION_MIN):
            suivi["episode"] = False
            if suivi.get("nous"):
                suivi["nous"] = False
                self.moteur.ecrire_reglage(NOM_PERTURBATION, "off")

    # ------------------------------------------------------------------ avertissements du moteur
    def adapter_appel(self, domaine, donnees):
        """Avertissement du moteur avant son envoi : ses textes parlent de chaudière et de têtes. Renvoie les données de l'appel,
        adaptées si besoin, ou None si l'avertissement n'a pas d'objet ici. Appelé depuis le fil du moteur : ne lit que des
        valeurs immuables et le bus du moteur (verrouillé), jamais la mémoire du pilote, que la boucle modifie."""
        if domaine not in ("persistent_notification", "notify") or not (donnees or {}).get("message"):
            return donnees
        zones = (self.moteur.attributs(descriptions.interne("regulateur")) or {}).get("zones")
        message = pac.avertissement(donnees.get("title"), donnees["message"], zones, self._rafraichies, [u.nom for u in self.unites],
                                    self._a_la_main)
        return None if message is None else dict(donnees, message=message)

    # ------------------------------------------------------------------ réparations
    def _suivre_absentes(self, maintenant):
        absentes = self.memoire.setdefault("absentes", {})
        presentes = {u for u, e in self.etats().items() if e["disponible"]}
        for u in self.unites:
            if u.entite in presentes:
                absentes.pop(u.entite, None)
            else:
                absentes.setdefault(u.entite, maintenant.isoformat())

    def _reparations(self, maintenant):
        presentes = []
        for identifiant, cle, marqueurs in pac.problemes(self.publication, self.memoire["absentes"], maintenant, self.etats(),
                                                                self._programmees()):
            presentes.append(identifiant)
            reparations.signaler(self.hass, identifiant, cle, True, **marqueurs)
        for identifiant in pac.IDS_REPARATIONS:
            if identifiant not in presentes:
                reparations.effacer(self.hass, identifiant)

    # ------------------------------------------------------------------ réglages du panneau
    def reglage(self, cle):
        return pac.reglage_main(self.entry.options, cle)

    async def async_regler_clim(self, cle, valeur):
        """Température Confort ou Éco de la climatisation."""
        await self.async_regler("clim_" + cle, float(valeur))

    async def async_piloter(self, unite, voulu):
        """Interrupteur d'une unité : Redoux la commande, ou la laisse entièrement à la personne. Rien ne lui est envoyé en l'éteignant."""
        exclues = [u.entite for u in self.unites if u.entite != unite and not pac.unite_pilotee(self.entry.options, u.entite)]
        await self.async_regler("sans_pilotage", exclues + ([] if voulu else [unite]))

    async def async_rendre_main(self):
        """Bouton « Rendre la main à Redoux » : arrêts, modes et températures choisis à la main sont oubliés."""
        async with self._verrou:
            splits = {u.entite: {"nom": u.nom} for u in self.unites}
            pac_pur.rendre_tout({"splits": splits}, self.memoire, dt_util.now())
        self._planifier()

    async def async_regler(self, cle, valeur):
        """Réglage de l'onglet, écrit dans les options sans recharger l'intégration."""
        options = copy.deepcopy(dict(self.entry.options))
        options[pac.CLE_OPTIONS] = pac.options_avec(options, cle, valeur)
        if options == dict(self.entry.options):
            return
        self.hass.data[CLE_SANS_RECHARGEMENT] = int(self.hass.data.get(CLE_SANS_RECHARGEMENT) or 0) + 1
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self._notifier()
        self._planifier()

    # ------------------------------------------------------------------ essai des unités
    async def async_essai(self, en_cours):
        """Pendant l'essai demandé par la personne, le pilote se tait ; à la fin, les changements de l'essai ne sont pas pris
        pour des gestes à la télécommande."""
        async with self._verrou:
            self._essai = en_cours
            if not en_cours:
                for m in (self.memoire.get("unites") or {}).values():
                    for cle in ("vu", "ordre", "simule", "recents"):
                        m.pop(cle, None)
        if not en_cours:
            self._planifier()
