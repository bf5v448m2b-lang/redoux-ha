"""Outils des flux qui dépendent de HA : lecture des registres, formulaires, lecture d'un fichier téléversé."""
import copy

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from . import decouverte, flux_pur, schemas
from .ecrans_traduits import EcransTraduits
from .const import DOMAIN
from .schemas_flux import construire_schema, erreurs_vers_formulaire


def collecter_registres(hass):
    """Registres et états de HA au format attendu par `decouverte` (listes de dictionnaires, lecture seule)."""
    areas = [{"area_id": a.id, "name": a.name} for a in ar.async_get(hass).async_list_areas()]
    appareils = []
    for d in dr.async_get(hass).devices:
        appareils.append({"id": d.id, "area_id": d.area_id, "identifiers": [list(i) for i in d.identifiers],
                          "name": d.name_by_user or d.name})
    entites = []
    for e in er.async_get(hass).entities.values():
        entites.append({"entity_id": e.entity_id, "device_id": e.device_id, "area_id": e.area_id,
                        "platform": e.platform, "categorie": str(e.entity_category) if e.entity_category else None,
                        "disabled_by": str(e.disabled_by) if e.disabled_by else None,
                        "device_class": e.device_class or e.original_device_class})
    etats = []
    propres = {e["entity_id"] for e in entites if e["platform"] == DOMAIN}       # nos têtes virtuelles : jamais des têtes à détecter
    for s in hass.states.async_all():
        if s.entity_id in propres:
            continue
        etats.append({"entity_id": s.entity_id, "state": s.state, "attributes": dict(s.attributes)})
    services = []
    for domaine, liste in hass.services.async_services().items():
        services.append({"domain": domaine, "services": {nom: {} for nom in liste}})
    return {"areas": areas, "appareils": appareils, "entites": entites, "etats": etats, "services": services}


def proposer(reg, electrique=False):
    return decouverte.proposer(reg["areas"], reg["appareils"], reg["entites"], reg["etats"], reg["services"], electrique)


# Durée de l'historique lu pour juger la fréquence des relevés d'un thermomètre (6 h : au moins 4 relevés même lents).
DUREE_HISTORIQUE_H = 6


async def historique_releves(hass, entites):
    """{entité: [instants en secondes]} des changements d'état des thermomètres sur les dernières heures ; {} si
    l'historique (recorder) n'est pas disponible. Jamais d'erreur : le jugement de fréquence est alors omis."""
    if not entites or "recorder" not in hass.config.components:
        return {}
    try:
        from datetime import timedelta
        from homeassistant.components.recorder import get_instance, history
        from homeassistant.util import dt as dt_util
        fin = dt_util.utcnow()
        debut = fin - timedelta(hours=DUREE_HISTORIQUE_H)
        brut = await get_instance(hass).async_add_executor_job(
            lambda: history.get_significant_states(hass, debut, fin, list(entites), None, False, False, True))
        res = {}
        for eid, etats in brut.items():
            res[eid] = [e.last_changed.timestamp() for e in etats]
        return res
    except Exception:       # historique absent ou illisible : pas de jugement sur la fréquence
        return {}


async def texte_constat(hass, registres, entrees, emetteur):
    """Texte de l'écran « Ce que l'intégration a trouvé » (historique des thermomètres lu si possible)."""
    sondes = []
    for _nom, saisie in entrees:
        _plat, r, _err = flux_pur.saisie_resolue(saisie, registres)
        if r["sonde"]:
            sondes.append(r["sonde"])
    historique = await historique_releves(hass, sondes)
    return flux_pur.constat_pieces(registres, entrees, emetteur, historique)


ETAPE_RETOUR = "retour"          # entrée « ← Retour » des menus (étape qui réaffiche l'écran précédent)
ECRANS_SANS_REPRISE = ("importer_confirmer",)     # une confirmation se redonne à chaque fois
CLE_REVENIR = "revenir"          # case « ← Revenir à l'écran précédent » en tête des formulaires


def _enveloppe_retour(methode, etape):
    """Enveloppe d'une étape `async_step_<etape>` d'un flux à retour : mémorise la saisie (réaffichée dès que l'écran
    revient, en arrière comme en avant), traite la case de retour et note l'écran affiché dans la pile."""
    async def enveloppe(self, user_input=None):
        if user_input is not None and CLE_REVENIR in user_input:
            demande = user_input.get(CLE_REVENIR)
            user_input = {k: v for k, v in user_input.items() if k != CLE_REVENIR}
            if demande:
                if user_input:               # l'écran quitté n'est pas validé, mais rien de ce qui y est saisi n'est perdu
                    self._garder_saisie(user_input)
                return await self._revenir()
        if user_input is not None:
            self._garder_saisie(user_input)
        resultat = await methode(self, user_input)
        self._noter_resultat(resultat)
        return resultat
    enveloppe._retour_enveloppe = True
    enveloppe.__name__ = methode.__name__
    return enveloppe


def activer_retour(classe):
    """Décorateur de classe  : ajoute le retour en arrière à toutes les étapes `async_step_*` du flux, y compris
    celles d'un mixin. HA n'a pas de bouton « Précédent » : chaque écran à partir du 2e propose la case « Revenir à
    l'écran précédent », les menus une entrée « Retour »."""
    classe.RETOUR = True
    paquet = classe.__module__.rsplit(".", 1)[0]
    for nom in dir(classe):
        if not nom.startswith("async_step_") or nom == "async_step_" + ETAPE_RETOUR:
            continue
        methode = getattr(classe, nom)
        # Seules les étapes de l'intégration sont enveloppées, jamais celles de HA (ignorer, reauth…).
        if not getattr(methode, "__module__", "").startswith(paquet):
            continue
        if not getattr(methode, "_retour_enveloppe", False):
            setattr(classe, nom, _enveloppe_retour(methode, nom[len("async_step_"):]))
    return classe


class FormulaireMixin(EcransTraduits):
    """Affichage d'un formulaire décrit par `flux_pur` (champs, erreurs rattachées, textes d'aide)."""

    SCHEMAS_ECRAN = None          # table propre au flux (écran -> schéma) ; sinon `schemas.SCHEMA_ECRAN`
    RETOUR = False                # vrai pour un flux décoré par `activer_retour`

    # ---------------------------------------------------------------- retour en arrière
    @property
    def _pile(self):
        """Écrans affichés, du premier au dernier : [(identifiant d'étape, repère)] ; le dernier est l'écran courant."""
        if not hasattr(self, "_pile_ecrans"):
            self._pile_ecrans = []
            self._saisies = {}          # {clé de l'écran : (saisie, valeurs proposées à ce moment)}
            self._proposes = {}         # {clé de l'écran : valeurs proposées au dernier affichage}
        return self._pile_ecrans

    def _type_chauffage(self):
        """Type de chauffage connu du flux (`plancher`, `radiateurs`, `electrique`), ou None s'il n'est pas encore choisi :
        il choisit la variante des images et des textes. À surcharger."""
        return None

    def _repere(self, etape):
        """Repère d'un écran qui se répète (ex. : le numéro de la pièce) ; None pour un écran unique. À surcharger."""
        return None

    def _cle_saisie(self, etape, repere):
        """Clé où la saisie d'un écran est gardée. À surcharger quand le repère peut désigner autre chose plus tard
        (la 2e pièce n'est plus la même si la liste des pièces change)."""
        return etape, repere

    def _garder_saisie(self, saisie):
        if self._pile:
            cle = self._cle_saisie(*self._pile[-1])
            self._saisies[cle] = (copy.deepcopy(saisie), self._proposes.get(cle) or {})

    def _saisie_gardee(self, etape, repere=None):
        """Dernière saisie de l'écran, validée ou non, ou None."""
        return (self._saisies.get(self._cle_saisie(etape, repere)) or (None, None))[0] if self._pile else None

    def _restaurer(self, etape, repere):
        """Remet l'état du flux comme avant l'écran (`etape`, `repere`) quand on y revient. À surcharger."""

    def _cible_retour(self, etape, repere):
        """Écran où le retour mène réellement (par défaut, l'écran précédent) ; peut retirer d'autres écrans de la pile
        pour ne jamais rejouer une action (écriture, création). À surcharger."""
        return etape, repere

    def _noter_resultat(self, resultat):
        """Note dans la pile l'écran (formulaire ou menu) que renvoie une étape."""
        if not self.RETOUR or not isinstance(resultat, dict) or resultat.get("type") not in ("form", "menu"):
            return
        entree = (resultat.get("step_id"), self._repere(resultat.get("step_id")))
        if not self._pile or self._pile[-1] != entree:
            self._pile.append(entree)

    def _retour_possible(self, etape):
        """Vrai s'il existe un écran avant `etape` (affiché maintenant, ou déjà noté en cas de nouvel affichage)."""
        if not self.RETOUR:
            return False
        entree = (etape, self._repere(etape))
        avant = self._pile[:-1] if self._pile and self._pile[-1] == entree else self._pile
        return len(avant) >= 1

    async def _revenir(self):
        """Réaffiche l'écran précédent avec les valeurs déjà saisies, sans valider l'écran courant."""
        if len(self._pile) < 2:
            etape = self._pile[-1][0] if self._pile else "user"
            return await getattr(self, "async_step_" + etape)(None)
        self._pile.pop()
        etape, repere = self._cible_retour(*self._pile.pop())
        self._restaurer(etape, repere)
        return await getattr(self, "async_step_" + etape)(None)

    async def async_step_retour(self, user_input=None):
        """Entrée « ← Retour » d'un menu."""
        return await self._revenir()

    def _montrer_menu(self, step_id, options, **kwargs):
        """Menu avec, à partir du 2e écran, l'entrée « ← Retour »."""
        liste = list(options)
        if self._retour_possible(step_id):
            liste.append(ETAPE_RETOUR)
        return self.async_show_menu(step_id=step_id, menu_options=liste, **kwargs)

    def _montrer(self, step_id, champs, erreurs=None, placeholders=None):
        errors, texte = erreurs_vers_formulaire(erreurs)
        retour = self._retour_possible(step_id)
        if self.RETOUR and step_id not in ECRANS_SANS_REPRISE:
            self._pile                       # crée la mémoire des écrans au premier affichage
            cle = self._cle_saisie(step_id, self._repere(step_id))
            proposes = flux_pur.valeurs_proposees(champs)
            if cle in self._saisies:
                champs = flux_pur.reprendre_saisie(champs, *self._saisies[cle])
            if not erreurs or cle not in self._proposes:     # après une erreur, les champs portent déjà la saisie
                self._proposes[cle] = proposes
        if retour:
            champs = [flux_pur.champ(CLE_REVENIR, "booleen", valeur=False)] + list(champs)
        # S2 : l'image de l'écran (vide s'il n'en a pas) ; un appelant peut la remplacer par un marqueur « schema ».
        pl = {"erreurs": texte, "schema": schemas.pour_ecran(step_id, self.SCHEMAS_ECRAN, self._type_chauffage())}
        pl.update(placeholders or {})
        return self.async_show_form(step_id=step_id, data_schema=construire_schema(champs, retour=retour),
                                    errors=errors or None, description_placeholders=pl)


def lire_fichier_importe(hass_executor_args):
    """(à exécuter dans l'exécuteur) texte du fichier téléversé, puis fiche lue en YAML ; (None, message) si illisible."""
    from homeassistant.components.file_upload import process_uploaded_file
    import yaml
    hass, file_id = hass_executor_args
    try:
        with process_uploaded_file(hass, file_id) as chemin:
            texte = chemin.read_text(encoding="utf-8")
        brut = yaml.safe_load(texte)
    except Exception as erreur:        # fichier absent, encodage ou YAML illisible : message simple
        return None, str(erreur)[:120]
    if not isinstance(brut, dict):
        return None, "le fichier ne contient pas une configuration de chauffage"
    return brut, None


def copie(valeur):
    return copy.deepcopy(valeur)
