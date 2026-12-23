"""Colle Home Assistant du décalage des têtes appris : mesures en fin de période Confort, Store dédié, valeurs appliquées.

Les mesures sont prises à chaque passage Confort -> autre mode d'une pièce (lu dans l'état publié du régulateur). Les
écarts sont gardés dans un Store `chauffage_predictif.decalages_tetes`, indépendant de la mémoire apprise : il n'est jamais
effacé (ni à la désactivation de la fonction, ni à la suppression de l'entrée).

La valeur apprise ne passe pas par la fiche (le moteur figé n'y connaît qu'un décalage unique) : `MoteurHA.appeler_service`
l'échange, au moment de l'appel `number.set_value` du moteur, contre la valeur de la tête (voir `decalage_tetes.traiter_appel`).
En observation, aucun appel ne part (barrière du mode) : la valeur est seulement calculée et montrée."""
import logging

from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import config_modele, decalage_tetes, fil_ha
from .const import DOMAIN
from .moteur import correspondance

_LOGGER = logging.getLogger(__name__)

CLE_STORE = DOMAIN + ".decalages_tetes"
VERSION_STORE = 1
DELAI_SAUVEGARDE_S = 30
NOM_REGULATEUR = correspondance.PREFIXE_INTERNE + "regulateur"
MODE_CONFORT = "CONFORT"
# Décalage de passage donné au moteur quand la personne n'en a saisi aucun : il ne sert qu'à lui faire appeler le service
# de décalage de chaque tête ; l'appel est remplacé par la valeur apprise, ou n'est pas envoyé (`traiter_appel`).
DECALAGE_DE_PASSAGE = 0.0


def pieces_de_entree(entry):
    """{clé: données de la pièce} dans l'ordre des sous-entrées."""
    res = {}
    for sous in entry.subentries.values():
        if sous.subentry_type != config_modele.TYPE_PIECE:
            continue
        donnees = dict(sous.data)
        res[donnees.get("cle") or sous.unique_id] = donnees
    return res


def fiche_pour_moteur(brut, options, tetes):
    """Fiche transmise au moteur : si la fonction est active et qu'aucun décalage fixe n'est saisi, une valeur de passage
    est posée pour que le moteur appelle le service de décalage de chaque tête (la colle la remplace ou la retient)."""
    if not decalage_tetes.actif(options, tetes):
        return brut
    sec = brut.get("tetes")
    sec = dict(sec) if isinstance(sec, dict) else {}
    if sec.get("decalage") is None:
        sec["decalage"] = DECALAGE_DE_PASSAGE
        brut = dict(brut)
        brut["tetes"] = sec
    return brut


class DecalagesTetes:
    """Un objet par entrée ; `entry.runtime_data.decalages` (créé avec le moteur, avant son démarrage)."""

    def __init__(self, hass, entry, moteur):
        self.hass = hass
        self.entry = entry
        self.moteur = moteur
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self.donnees = {"tetes": {}, "jours_chauffe": {}}
        pieces = pieces_de_entree(entry)
        self.tetes = decalage_tetes.tetes_a_decalage(dict(entry.options), pieces)
        self.actif = decalage_tetes.actif(dict(entry.options), self.tetes)
        self.fixe_voulu = (entry.options.get("tetes") or {}).get("decalage") is not None
        self._par_entite = {t["decalage_entite"]: t for t in self.tetes}
        self._modes = {}               # pièce -> dernier mode demandé publié
        self._confort = {}             # pièce -> dernières valeurs publiées pendant un Confort
        self._abonnes = []
        self._desabonner = None

    # ------------------------------------------------------------------ cycle de vie
    async def async_charger(self):
        try:
            donnees = await self._store.async_load()
        except Exception:
            _LOGGER.exception("décalages des têtes : stockage illisible, il est conservé tel quel")
            self.actif = False       # jamais d'écriture par-dessus un contenu qu'on ne sait pas lire
            return
        if isinstance(donnees, dict):
            self.donnees["tetes"] = dict(donnees.get("tetes") or {})
            self.donnees["jours_chauffe"] = dict(donnees.get("jours_chauffe") or {})

    def brancher(self):
        if self.actif and self._desabonner is None:
            self._desabonner = self.moteur.abonner(self._sur_moteur)

    async def async_arreter(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None
        if self.actif or self.donnees["tetes"]:
            await self._store.async_save(self._contenu())

    def _contenu(self):
        return {"tetes": self.donnees["tetes"], "jours_chauffe": self.donnees["jours_chauffe"]}

    def _sauver(self):
        self._store.async_delay_save(self._contenu, DELAI_SAUVEGARDE_S)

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
                _LOGGER.exception("abonné des décalages en erreur")

    # ------------------------------------------------------------------ lecture
    def _mesures(self, tete):
        return list((self.donnees["tetes"].get(tete) or {}).get("mesures") or [])

    def appliquee(self, tete):
        return (self.donnees["tetes"].get(tete) or {}).get("appliquee")

    def appris(self):
        """{entité de décalage: valeur apprise appliquée} des têtes qui ont une valeur (vide si la fonction est coupée)."""
        res = {}
        if not self.actif:
            return res
        for t in self.tetes:
            v = self.appliquee(t["tete"])
            if v is not None:
                res[t["decalage_entite"]] = float(v)
        return res

    def entites_decalage(self):
        return set(self._par_entite)

    def textes_par_piece(self):
        """{clé de pièce: [phrases]} pour l'onglet Pièces (une phrase par tête)."""
        res = {}
        for t in self.tetes:
            nom = t.get("nom") or "Tête %d" % t["numero"]
            res.setdefault(t["piece"], []).append("%s : %s" % (nom, decalage_tetes.texte_tete(
                self.appliquee(t["tete"]), self._mesures(t["tete"]))))
        return res

    def nombre_apprises(self):
        return len(self.appris())

    # ------------------------------------------------------------------ pas et limites de l'entité de décalage
    def _pas_limites(self, tete):
        etat = self.hass.states.get(tete["decalage_entite"])
        attrs = etat.attributes if etat is not None else {}

        def nombre(cle):
            try:
                return float(attrs.get(cle))
            except (TypeError, ValueError):
                return None
        return nombre("step"), nombre("min"), nombre("max")

    def valeur_affichee(self, entite):
        """Décalage actuellement affiché pour une entité de décalage (None si illisible)."""
        etat = self.hass.states.get(entite)
        try:
            return float(etat.state) if etat is not None else None
        except (TypeError, ValueError):
            return None

    # ------------------------------------------------------------------ suivi des publications du régulateur
    @callback
    def _sur_moteur(self, nom, _ancienne, _nouvelle):
        if nom != NOM_REGULATEUR:
            return
        attributs = self.moteur.attributs(NOM_REGULATEUR)
        zones = attributs.get("zones") if hasattr(attributs, "get") else None
        if not isinstance(zones, dict):
            return
        maintenant = self.moteur.horloge()
        jour = dt_util.as_local(maintenant).date().isoformat()
        change = False
        for cle in set(t["piece"] for t in self.tetes):
            zone = zones.get(cle)
            if not isinstance(zone, dict):
                continue
            mode = zone.get("mode_demande")
            if zone.get("chauffe"):
                jours = self.donnees["jours_chauffe"].get(cle) or []
                nouveaux = decalage_tetes.noter_chauffe(jours, jour)
                if nouveaux != jours:
                    self.donnees["jours_chauffe"][cle] = nouveaux
                    change = True
            precedent = self._modes.get(cle)
            if precedent == MODE_CONFORT and mode != MODE_CONFORT:
                if self._mesurer_piece(cle, zone, jour, maintenant):
                    change = True
            if mode == MODE_CONFORT:
                self._confort[cle] = {"temperature": zone.get("temperature"), "cible": zone.get("cible_demandee"),
                                      "fenetre": zone.get("fenetre")}
            self._modes[cle] = mode
        if change:
            self._sauver()
            self._notifier()

    def _age_min(self, etat, maintenant):
        dates = [getattr(etat, "last_updated", None), getattr(etat, "last_reported", None)]
        dates = [d for d in dates if d is not None]
        if not dates:
            return None
        return (maintenant - max(dates)).total_seconds() / 60.0

    def _mesurer_piece(self, cle, zone, jour, maintenant):
        """Fin de période Confort d'une pièce : une mesure par tête qui en remplit les conditions. Vrai si le Store change."""
        confort = self._confort.get(cle) or {}
        pieces = pieces_de_entree(self.entry)
        sonde = (pieces.get(cle) or {}).get("sonde")
        etat_piece = self.hass.states.get(sonde) if sonde else None
        try:
            temp_piece = float(etat_piece.state) if etat_piece is not None else None
        except (TypeError, ValueError):
            temp_piece = None
        age_piece = self._age_min(etat_piece, maintenant) if etat_piece is not None else None
        fenetre_ouverte = confort.get("fenetre") not in (None, "non") or zone.get("fenetre") not in (None, "non")
        change = False
        for t in self.tetes:
            if t["piece"] != cle:
                continue
            etat_tete = self.hass.states.get(t["tete"])
            try:
                temp_tete = float(etat_tete.attributes.get("current_temperature")) if etat_tete is not None else None
            except (TypeError, ValueError):
                temp_tete = None
            ecart, _raison = decalage_tetes.evaluer_mesure(
                jours_chauffe=self.donnees["jours_chauffe"].get(cle), aujourdhui=jour, temp_tete=temp_tete,
                age_tete_min=self._age_min(etat_tete, maintenant) if etat_tete is not None else None,
                temp_piece=temp_piece, age_piece_min=age_piece, consigne_confort=confort.get("cible"),
                fenetre_ouverte=fenetre_ouverte, decalage_actuel=self._decalage_courant(t))
            if ecart is None or not self._piece_au_confort(confort):
                continue
            fiche_tete = self.donnees["tetes"].setdefault(t["tete"], {"mesures": [], "appliquee": None})
            fiche_tete["mesures"] = decalage_tetes.ajouter_mesure(fiche_tete.get("mesures"), jour, ecart)
            pas, mini, maxi = self._pas_limites(t)
            apprise = decalage_tetes.valeur_apprise(fiche_tete["mesures"], pas, mini, maxi)
            if decalage_tetes.a_changer(fiche_tete.get("appliquee"), apprise, pas):
                fiche_tete["appliquee"] = apprise
            change = True
        return change

    @staticmethod
    def _piece_au_confort(confort):
        """Dernière température publiée pendant le Confort à 0,5 °C de la consigne Confort (la température du thermomètre est
        testée séparément dans `evaluer_mesure`)."""
        try:
            return abs(float(confort.get("temperature")) - float(confort.get("cible"))) <= decalage_tetes.TOLERANCE_CONFORT
        except (TypeError, ValueError):
            return False

    def _decalage_courant(self, tete):
        return self.valeur_affichee(tete["decalage_entite"])


def creer(hass, entry, moteur):
    return DecalagesTetes(hass, entry, moteur)
