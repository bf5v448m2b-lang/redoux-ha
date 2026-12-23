"""Runtime du moteur : exécute les modules du chauffage hors de pyscript, sans Home Assistant.

Module PUR (aucune importation de Home Assistant) : bus d'états internes, persistance sérialisable, déclencheurs,
objets d'environnement (`state`, `service`, `log`, `task`, `pyscript`, décorateurs) et chargeur d'instances.

Les modules du moteur sont de vrais modules Python, chargés par le mécanisme d'import standard (`importlib`), sans
exécution de source transformée. Chaque instance (une par entrée de configuration, ou une par rejeu) a son propre
contexte : fiche, bus, déclencheurs, journal. Rien n'est partagé entre instances ; après le chargement, ni les
modules d'une instance ni `chauffage_fiche` ne restent dans `sys.modules`.

Sémantique copiée de pyscript 3.0.1 (lecture de `state.py` et `decorators/state.py`) :
- `state.get("domaine.entite")` renvoie une chaîne (`Valeur`) portant `last_updated`, `last_changed`, `last_reported`
  et les attributs ; `"domaine.entite.attribut"` renvoie l'attribut ; un nom inexistant lève `NameError` ;
- `state.getattr` renvoie une copie des attributs (`None` si le nom n'existe pas) ;
- `state.set` convertit la valeur en texte ; sans valeur, la valeur existante est gardée ; sans attributs, les attributs
  existants sont gardés ; `last_changed` ne bouge que si la valeur change, `last_updated` si la valeur ou les
  attributs changent, `last_reported` à chaque écriture (règles de la machine d'états de HA) ;
- `state.persist` : nom `pyscript.*` seulement ; crée la valeur par défaut si le nom n'existe pas, sinon ajoute les
  attributs par défaut manquants ;
- un déclencheur sur un nom seul se déclenche quand la VALEUR change (les attributs seuls ne comptent pas) ; une
  expression « NOM == 'x' » est réévaluée à chaque changement de valeur du nom ; `state_hold` n'envoie l'appel que si
  la condition reste vraie pendant la durée donnée.
"""
import copy
import datetime as dt
import importlib
import importlib.machinery
import importlib.util
import inspect
import itertools
import logging
import os
import re
import sys
import threading

from . import _env
from . import correspondance
from .correspondance import INTERNE, PROPRE, HA

# Ordre fixe d'exécution des échéances simultanées et de chargement des modules (spécification, § 3.1).
ORDRE = ["fiche", "calendrier", "collecte", "garde_apprentissage", "regulateur", "apprentissage", "modele_dalle",
         "garde_fou", "gaz", "piles", "essais"]

DOSSIER_MOTEUR = os.path.dirname(os.path.abspath(__file__))
PAQUET = __package__

# Version du format de persistance (clé `version_moteur`).
VERSION_PERSISTANCE = 1

# Longueur maximale d'une valeur d'état dans HA (constante de HA : MAX_LENGTH_STATE_STATE).
LONGUEUR_MAX_VALEUR = 255

# Attributs « virtuels » d'un état (jamais copiés comme attributs).
ATTRIBUTS_VIRTUELS = ("entity_id", "last_changed", "last_updated", "last_reported")

_VERROU_CHARGEMENT = threading.RLock()
_COMPTEUR_INSTANCES = itertools.count(1)


class FormeNonPriseEnCharge(ValueError):
    """Forme de déclencheur ou de décorateur que le runtime ne reconnaît pas."""


# ---------------------------------------------------------------------------------------------------------------
# États
# ---------------------------------------------------------------------------------------------------------------

class Valeur(str):
    """Valeur d'un état : une chaîne qui porte aussi les attributs et les dates (comme `StateVal` de pyscript)."""

    def __new__(cls, valeur, attributs=None, entity_id=None, last_updated=None, last_changed=None,
                last_reported=None):
        nouveau = super().__new__(cls, valeur)
        nouveau.__dict__ = dict(attributs or {})
        nouveau.entity_id = entity_id
        nouveau.last_updated = last_updated
        nouveau.last_changed = last_changed
        nouveau.last_reported = last_reported
        return nouveau


def attributs_de(valeur):
    """Attributs d'une `Valeur` (copie, sans les attributs virtuels)."""
    attributs = dict(valeur.__dict__)
    for nom in ATTRIBUTS_VIRTUELS:
        attributs.pop(nom, None)
    return attributs


class _Table:
    """Table d'états à la manière de la machine d'états de HA (valeur, attributs, trois dates par nom)."""

    def __init__(self, horloge):
        self.horloge = horloge
        self.entrees = {}

    def valeur(self, nom):
        entree = self.entrees.get(nom)
        if entree is None or entree["v"] is None:
            return None
        return Valeur(entree["v"], entree["a"], nom, entree["updated"], entree["changed"], entree["reported"])

    def attributs(self, nom):
        entree = self.entrees.get(nom)
        if entree is None:
            return None
        return dict(entree["a"])

    def ecrire(self, nom, valeur=None, attributs=None, supplement=None):
        """Écriture à la manière de `hass.states.async_set` ; renvoie (ancienne, nouvelle) si l'état a changé, sinon None.

        Une valeur absente (None) garde la valeur existante ; si le nom n'existe pas, l'entrée reste sans valeur
        (seulement possible par l'écriture du « monde » : `state.set` de pyscript exige une valeur)."""
        maintenant = self.horloge()
        ancien = self.entrees.get(nom)
        ancienne = self.valeur(nom)
        if valeur is None:
            texte = ancien["v"] if ancien is not None else None
        else:
            texte = str(valeur)
            if len(texte) > LONGUEUR_MAX_VALEUR:
                raise ValueError("valeur d'état trop longue pour " + nom)
        if attributs is None:
            nouveaux = dict(ancien["a"]) if ancien is not None else {}
        else:
            nouveaux = dict(attributs)
        if supplement:
            nouveaux.update(supplement)
        if ancien is not None and ancien["v"] == texte and ancien["a"] == nouveaux:
            ancien["reported"] = maintenant
            return None
        changed = maintenant
        if ancien is not None and ancien["v"] == texte:
            changed = ancien["changed"]
        self.entrees[nom] = {"v": texte, "a": nouveaux, "changed": changed, "updated": maintenant,
                             "reported": maintenant}
        return ancienne, self.valeur(nom)


class Bus:
    """États internes du moteur (`pyscript.chauffage_*`) et réglages de l'utilisateur (entités propres), en mémoire.

    Aucun de ces noms n'est écrit dans HA. `abonner(rappel)` : `rappel(nom, ancienne, nouvelle)` est appelé après
    chaque changement réel (valeur ou attributs) ; `ancienne` vaut None pour une première écriture."""

    def __init__(self, horloge=None):
        self.horloge = horloge or (lambda: dt.datetime.now(dt.timezone.utc))
        self._internes = _Table(self.horloge)
        self._reglages = _Table(self.horloge)
        self._persistees = set()
        self._abonnes = []

    # --- abonnements ---
    def abonner(self, rappel):
        self._abonnes.append(rappel)

    def _signaler(self, nom, resultat):
        if resultat is None:
            return
        for rappel in list(self._abonnes):
            rappel(nom, resultat[0], resultat[1])

    # --- états internes ---
    @staticmethod
    def _verifier_interne(nom):
        if correspondance.cible(nom)[0] != INTERNE:
            raise NameError("nom non interne : " + nom)

    def lire(self, nom):
        self._verifier_interne(nom)
        return self._internes.valeur(nom)

    def attributs(self, nom):
        self._verifier_interne(nom)
        return self._internes.attributs(nom)

    def existe(self, nom):
        self._verifier_interne(nom)
        return nom in self._internes.entrees

    def ecrire(self, nom, valeur=None, attributs=None, **supplement):
        """Équivalent de `state.set` (valeur, attributs, ou attributs supplémentaires en arguments nommés)."""
        self._verifier_interne(nom)
        self._signaler(nom, self._internes.ecrire(nom, valeur, attributs, supplement or None))

    def supprimer(self, nom):
        """Équivalent de `state.delete` : retire le nom du bus (et le signale). Sans effet sur ce qui est persisté ailleurs."""
        self._verifier_interne(nom)
        ancienne = self._internes.valeur(nom)
        if nom in self._internes.entrees:
            del self._internes.entrees[nom]
            self._signaler(nom, (ancienne, None))

    def persister(self, nom, valeur_defaut=None, attributs_defaut=None):
        """Équivalent de `state.persist`."""
        self._verifier_interne(nom)
        self._persistees.add(nom)
        existe = nom in self._internes.entrees
        if not existe and valeur_defaut is not None:
            self.ecrire(nom, valeur_defaut, attributs_defaut)
        elif existe and attributs_defaut is not None:
            actuels = self._internes.entrees[nom]["a"]
            manquants = {}
            for cle in attributs_defaut:
                if cle not in actuels:
                    manquants[cle] = attributs_defaut[cle]
            self.ecrire(nom, self._internes.entrees[nom]["v"], None, **manquants)

    def noms(self):
        return sorted(self._internes.entrees.keys())

    # --- réglages de l'utilisateur (entités propres de l'intégration) ---
    @staticmethod
    def _verifier_propre(nom):
        if correspondance.cible(nom)[0] != PROPRE:
            raise NameError("nom qui n'est pas un réglage de l'utilisateur : " + nom)

    def lire_reglage(self, nom):
        self._verifier_propre(nom)
        return self._reglages.valeur(nom)

    def poser_reglage(self, nom, valeur, attributs=None):
        """Pose la valeur d'un réglage (écrite par l'entité de l'intégration ou par le scénario d'un rejeu)."""
        self._verifier_propre(nom)
        self._signaler(nom, self._reglages.ecrire(nom, valeur, attributs))

    def attributs_reglage(self, nom):
        self._verifier_propre(nom)
        return self._reglages.attributs(nom)

    def noms_reglages(self):
        return sorted(self._reglages.entrees.keys())

    # --- persistance ---
    def exporter(self):
        """Dictionnaire sérialisable en JSON : états persistés et réglages (format du Store de l'intégration)."""
        cles = {}
        for nom in sorted(self._persistees):
            entree = self._internes.entrees.get(nom)
            if entree is None or entree["v"] is None:
                continue
            cles[nom] = {"v": entree["v"], "a": copy.deepcopy(entree["a"]), "maj": entree["updated"].isoformat()}
        reglages = {}
        for nom in sorted(self._reglages.entrees.keys()):
            entree = self._reglages.entrees[nom]
            if entree["v"] is None:
                continue
            reglages[nom] = {"v": entree["v"], "a": copy.deepcopy(entree["a"]), "maj": entree["updated"].isoformat()}
        return {"version_moteur": VERSION_PERSISTANCE, "cles": cles, "reglages": reglages}

    def restaurer(self, donnees):
        """Recharge les états persistés et les réglages ; à faire AVANT le chargement des modules.

        Les clés non persistées ne figurent jamais dans `donnees` : elles repartent de zéro, comme sous pyscript.
        Dates restaurées : `maj` pour les trois dates (aucune autre n'est conservée)."""
        if not isinstance(donnees, dict) or donnees.get("version_moteur") != VERSION_PERSISTANCE:
            raise ValueError("format de mémoire inconnu (version_moteur attendue : %d)" % VERSION_PERSISTANCE)
        for nom, entree in donnees.get("cles", {}).items():
            self._verifier_interne(nom)
            self._internes.entrees[nom] = self._entree_restauree(entree)
            self._persistees.add(nom)
        for nom, entree in donnees.get("reglages", {}).items():
            self._verifier_propre(nom)
            self._reglages.entrees[nom] = self._entree_restauree(entree)

    @staticmethod
    def _entree_restauree(entree):
        maj = dt.datetime.fromisoformat(entree["maj"])
        return {"v": str(entree["v"]), "a": copy.deepcopy(entree["a"]), "changed": maj, "updated": maj,
                "reported": maj}


class Persistance:
    """Mémoire du moteur sous forme de dictionnaire JSON (le stockage lui-même est dans la colle HA, lot 3)."""

    def __init__(self, donnees=None):
        self.donnees = donnees

    def capturer(self, bus):
        self.donnees = bus.exporter()
        return self.donnees

    def appliquer(self, bus):
        if self.donnees is not None:
            bus.restaurer(self.donnees)


# ---------------------------------------------------------------------------------------------------------------
# Monde (lectures et appels vers HA, ou simulés)
# ---------------------------------------------------------------------------------------------------------------

class Monde:
    """Interface du monde extérieur. `MoteurHA` (lot 3) et le rejeu en fournissent chacun une réalisation."""

    def lire(self, nom):
        """État du nom `domaine.entite` : `Valeur` (avec attributs et dates) ou None s'il n'existe pas."""
        raise NotImplementedError

    def appeler(self, domaine, service, donnees, reponse):
        """Appel de service ; renvoie la réponse si `reponse` est vrai, sinon None."""
        raise NotImplementedError


class _EtatPyscript:
    """Objet `state` des modules (API de pyscript : get, getattr, set, persist, exist)."""

    def __init__(self, contexte):
        self._contexte = contexte

    def _lire_racine(self, racine):
        genre = correspondance.cible(racine)[0]
        if genre == INTERNE:
            return self._contexte.bus.lire(racine)
        if genre == PROPRE:
            return self._contexte.bus.lire_reglage(racine)
        return self._contexte.monde.lire(racine)

    def get(self, nom):
        parties = nom.split(".")
        if len(parties) != 2 and len(parties) != 3:
            raise NameError("invalid name '%s' (should be 'domain.entity' or 'domain.entity.attr')" % nom)
        racine = parties[0] + "." + parties[1]
        valeur = self._lire_racine(racine)
        if valeur is None:
            raise NameError("name '%s' is not defined" % racine)
        if len(parties) == 2:
            return valeur
        try:
            return getattr(valeur, parties[2])
        except AttributeError:
            raise AttributeError("state '%s' has no attribute '%s'" % (racine, parties[2]))

    def getattr(self, nom):
        if isinstance(nom, Valeur):
            return attributs_de(nom)
        if nom.count(".") != 1:
            raise NameError("invalid name %s (should be 'domain.entity')" % nom)
        genre = correspondance.cible(nom)[0]
        if genre == INTERNE:
            return self._contexte.bus.attributs(nom)       # une entrée sans valeur peut avoir des attributs
        if genre == PROPRE:
            return self._contexte.bus.attributs_reglage(nom)
        valeur = self._contexte.monde.lire(nom)
        if valeur is None:
            return None
        return attributs_de(valeur)

    def set(self, nom, valeur=None, new_attributes=None, **kwargs):
        if nom.count(".") != 1:
            raise NameError("invalid name %s (should be 'domain.entity')" % nom)
        if isinstance(valeur, Valeur):
            if new_attributes is None:
                new_attributes = attributs_de(valeur)
            valeur = str(valeur)
        if correspondance.cible(nom)[0] != INTERNE:
            raise NameError("écriture refusée : %s n'est pas un état interne du moteur" % nom)
        if valeur is None and not self._contexte.bus.existe(nom):
            raise ValueError("state.set sans valeur sur un nom inexistant : " + nom)
        self._contexte.bus.ecrire(nom, valeur, new_attributes, **kwargs)

    def persist(self, nom, default_value=None, default_attributes=None):
        if nom.count(".") != 1 or not nom.startswith("pyscript."):
            raise NameError("invalid name %s (should be 'pyscript.entity')" % nom)
        self._contexte.bus.persister(nom, default_value, default_attributes)

    def exist(self, nom):
        parties = nom.split(".")
        if len(parties) != 2 and len(parties) != 3:
            return False
        valeur = self._lire_racine(parties[0] + "." + parties[1])
        if valeur is None:
            return False
        if len(parties) == 2:
            return True
        return parties[2] in valeur.__dict__ or parties[2] in ATTRIBUTS_VIRTUELS


class _Service:
    """Objet `service` des modules : décorateur `@service` (enregistre la fonction) et `service.call(...)`."""

    def __init__(self, contexte):
        self._contexte = contexte

    def __call__(self, fonction=None, *args, **kwargs):
        if not callable(fonction) or args or kwargs:
            raise FormeNonPriseEnCharge("seule la forme `@service` sans argument est prise en charge")
        self._contexte.declencheurs.enregistrer_service(fonction)
        return fonction

    def call(self, domaine, nom, **donnees):
        reponse = bool(donnees.pop("return_response", False))
        donnees.pop("blocking", None)
        return self._contexte.monde.appeler(domaine, nom, donnees, reponse)


class _Tache:
    """Objet `task` : aucune fonction n'est utilisée par les modules ; tout appel est refusé explicitement."""

    def __getattr__(self, nom):
        raise NotImplementedError("task.%s n'est pas pris en charge par le runtime" % nom)


def _pyscript_compile(fonction=None, *args, **kwargs):
    """`@pyscript_compile` : sous pyscript, compile la fonction en Python natif ; ici elle l'est déjà."""
    if not callable(fonction) or args or kwargs:
        raise FormeNonPriseEnCharge("seule la forme `@pyscript_compile` sans argument est prise en charge")
    return fonction


class _Pyscript:
    """Objet `pyscript` : seule la configuration (`pyscript.config["chauffage"]` = fiche brute) est utilisée."""

    def __init__(self, fiche_brute):
        self.config = {"chauffage": fiche_brute}


# ---------------------------------------------------------------------------------------------------------------
# Déclencheurs
# ---------------------------------------------------------------------------------------------------------------

_RE_PERIODE = re.compile(r"^period\(now,\s*(\d+)\s*(min|hour)\)$")
_RE_CRON = re.compile(r"^cron\(\s*(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*\s*\)$")
_RE_NOM = re.compile(r"^\w+\.\w+$")
_RE_EXPRESSION = re.compile(r"^\s*(\w+\.\w+)\s*==\s*(?:'([^']*)'|\"([^\"]*)\")\s*$")


class Appel:
    """Un appel de fonction du moteur à faire (déclenché par un état, une échéance ou un service)."""

    def __init__(self, fonction, module, arguments):
        self.fonction = fonction
        self.module = module
        self.arguments = arguments

    def lancer(self):
        """Appelle la fonction avec les arguments qu'elle accepte (comme pyscript : les autres sont ignorés)."""
        parametres = inspect.signature(self.fonction).parameters
        accepte_tout = False
        for p in parametres.values():
            if p.kind == inspect.Parameter.VAR_KEYWORD:
                accepte_tout = True
        arguments = {}
        for cle in self.arguments:
            if accepte_tout or cle in parametres:
                arguments[cle] = self.arguments[cle]
        return self.fonction(**arguments)


class _DeclencheurEtat:
    def __init__(self, fonction, module, noms, expression, maintien):
        self.fonction = fonction
        self.module = module
        self.noms = noms                 # noms seuls : se déclenche quand la valeur change
        self.expression = expression     # (nom, valeur attendue) ou None
        self.maintien = maintien         # state_hold (secondes) ou None
        self.debut_vrai = None
        self.arguments_vrai = None


class Declencheurs:
    """Enregistre les fonctions décorées (au lieu d'agir) et calcule quelles fonctions appeler.

    Formes reconnues (toute autre forme lève `FormeNonPriseEnCharge` au chargement) : `time_trigger("startup")`,
    `time_trigger("period(now, Nmin|Nhour)")`, `time_trigger("cron(m h * * *)")` (plusieurs arguments permis),
    `state_trigger(nom | [noms])`, `state_trigger("nom == 'x'", state_hold=secondes)`, `@service`."""

    def __init__(self):
        self.module_courant = None
        self.demarrage = []          # [(rang, Appel)]
        self.periodes = []           # [(Appel, timedelta)]
        self.crons = []              # [(Appel, minute, heure)]
        self.etats = []              # [_DeclencheurEtat]
        self.services = {}           # nom -> Appel
        self._rang = itertools.count()

    # --- enregistrement ---
    def _appel(self, fonction, arguments=None):
        return Appel(fonction, self.module_courant, arguments or {})

    def time_trigger(self, *args, **kwargs):
        if kwargs or not args:
            raise FormeNonPriseEnCharge("time_trigger : arguments nommés ou absents non pris en charge")
        formes = []
        for arg in args:
            if not isinstance(arg, str):
                raise FormeNonPriseEnCharge("time_trigger : argument non textuel (peut-être `@time_trigger` sans parenthèses)")
            if arg == "startup":
                formes.append(("startup", None))
                continue
            trouve = _RE_PERIODE.match(arg)
            if trouve:
                nombre = int(trouve.group(1))
                if nombre <= 0:
                    raise FormeNonPriseEnCharge("time_trigger : période nulle : " + arg)
                unite = dt.timedelta(minutes=nombre) if trouve.group(2) == "min" else dt.timedelta(hours=nombre)
                formes.append(("period", unite))
                continue
            trouve = _RE_CRON.match(arg)
            if trouve and int(trouve.group(1)) < 60 and int(trouve.group(2)) < 24:
                formes.append(("cron", (int(trouve.group(1)), int(trouve.group(2)))))
                continue
            raise FormeNonPriseEnCharge("time_trigger : forme non prise en charge : " + repr(arg))

        def decorateur(fonction):
            for genre, valeur in formes:
                if genre == "startup":
                    self.demarrage.append((next(self._rang), self._appel(fonction, {"trigger_type": "time",
                                                                                     "trigger_time": "startup"})))
                elif genre == "period":
                    self.periodes.append((self._appel(fonction, {"trigger_type": "time"}), valeur))
                else:
                    self.crons.append((self._appel(fonction, {"trigger_type": "time"}), valeur[0], valeur[1]))
            return fonction
        return decorateur

    def state_trigger(self, *args, **kwargs):
        maintien = None
        for cle in kwargs:
            if cle != "state_hold":
                raise FormeNonPriseEnCharge("state_trigger : argument nommé non pris en charge : " + cle)
        if "state_hold" in kwargs:
            maintien = kwargs["state_hold"]
            if isinstance(maintien, bool) or not isinstance(maintien, (int, float)) or maintien <= 0:
                raise FormeNonPriseEnCharge("state_trigger : state_hold doit être un nombre de secondes positif")
        elements = []
        for arg in args:
            if isinstance(arg, (list, tuple)):
                for element in arg:
                    elements.append(element)
            else:
                elements.append(arg)
        if not elements:
            raise FormeNonPriseEnCharge("state_trigger : aucun nom (peut-être `@state_trigger` sans parenthèses)")
        noms = []
        expression = None
        for element in elements:
            if not isinstance(element, str):
                raise FormeNonPriseEnCharge("state_trigger : élément non textuel : " + repr(element))
            if _RE_NOM.match(element):
                correspondance.cible(element)       # lève NomInconnu pour un nom réservé non listé
                noms.append(element)
                continue
            trouve = _RE_EXPRESSION.match(element)
            if trouve and expression is None:
                correspondance.cible(trouve.group(1))
                attendu = trouve.group(2) if trouve.group(2) is not None else trouve.group(3)
                expression = (trouve.group(1), attendu)
                continue
            raise FormeNonPriseEnCharge("state_trigger : forme non prise en charge : " + repr(element))
        if expression is not None and noms:
            raise FormeNonPriseEnCharge("state_trigger : noms seuls et expression mélangés non pris en charge")
        if maintien is not None and expression is None:
            raise FormeNonPriseEnCharge("state_trigger : state_hold n'est pris en charge qu'avec une expression")

        def decorateur(fonction):
            self.etats.append(_DeclencheurEtat(fonction, self.module_courant, noms, expression, maintien))
            return fonction
        return decorateur

    def enregistrer_service(self, fonction):
        nom = fonction.__name__
        if nom in self.services:
            raise FormeNonPriseEnCharge("service enregistré deux fois : " + nom)
        self.services[nom] = self._appel(fonction)

    # --- exploitation ---
    def trier(self, appels):
        """Ordre fixe des échéances simultanées : ORDRE des modules, puis ordre d'enregistrement."""
        def rang(appel):
            if appel.module in ORDRE:
                return ORDRE.index(appel.module)
            return len(ORDRE)
        indexes = list(range(len(appels)))
        indexes.sort(key=lambda i: (rang(appels[i]), i))
        return [appels[i] for i in indexes]

    def appels_demarrage(self):
        return self.trier([appel for _, appel in self.demarrage])

    def notifier(self, nom, ancienne, nouvelle, maintenant):
        """Changement d'état d'un nom : renvoie les appels à faire tout de suite (ordre fixe).

        Un maintien (`state_hold`) démarre ici ; l'appel sera rendu par `echeances`."""
        dus = []
        valeur_change = ancienne != nouvelle     # comparaison de chaînes : les attributs seuls ne comptent pas
        if not valeur_change:
            return dus
        arguments = {"trigger_type": "state", "var_name": nom, "value": nouvelle, "old_value": ancienne}
        for d in self.etats:
            if nom in d.noms:
                dus.append(Appel(d.fonction, d.module, dict(arguments)))
            elif d.expression is not None and d.expression[0] == nom:
                vrai = nouvelle is not None and str(nouvelle) == d.expression[1]
                if not vrai:
                    d.debut_vrai = None
                    d.arguments_vrai = None
                elif d.maintien is None:
                    dus.append(Appel(d.fonction, d.module, dict(arguments)))
                elif d.debut_vrai is None:
                    d.debut_vrai = maintenant
                    d.arguments_vrai = dict(arguments)
        return self.trier(dus)

    def echeances(self, maintenant):
        """Appels dont le maintien (`state_hold`) est arrivé à terme à `maintenant` (ordre fixe)."""
        dus = []
        for d in self.etats:
            if d.debut_vrai is not None and (maintenant - d.debut_vrai).total_seconds() >= d.maintien:
                dus.append(Appel(d.fonction, d.module, d.arguments_vrai))
                d.debut_vrai = None
                d.arguments_vrai = None
        return self.trier(dus)

    def prochaine_echeance(self):
        """Date de la plus proche fin de maintien en cours, ou None."""
        proche = None
        for d in self.etats:
            if d.debut_vrai is not None:
                fin = d.debut_vrai + dt.timedelta(seconds=d.maintien)
                if proche is None or fin < proche:
                    proche = fin
        return proche


# ---------------------------------------------------------------------------------------------------------------
# Contexte et chargement
# ---------------------------------------------------------------------------------------------------------------

class Contexte:
    """Tout ce qui appartient à UNE instance du moteur : fiche, bus, persistance, déclencheurs, monde, journal.

    `objets` remplace, pour les bancs, certains objets d'environnement (ex. un faux `state`) ; `datetime` des
    modules se remplace après chargement (`module.datetime = ...`)."""

    def __init__(self, fiche_brute, monde=None, horloge=None, objets=None, fabrique_journal=None, persistance=None,
                 bus=None):
        self.horloge = horloge or (lambda: dt.datetime.now(dt.timezone.utc))
        self.bus = bus if bus is not None else Bus(self.horloge)
        self.persistance = persistance or Persistance()
        self.declencheurs = Declencheurs()
        self.monde = monde or Monde()
        self.pyscript = _Pyscript(copy.deepcopy(fiche_brute))
        self.objets = dict(objets or {})
        self.fabrique_journal = fabrique_journal or self._journal_standard
        self.modules = {}
        self.numero = None
        self._etat = _EtatPyscript(self)
        self._service = _Service(self)
        self._tache = _Tache()
        self._rappel_appels = None
        self.persistance.appliquer(self.bus)

    @staticmethod
    def _journal_standard(nom_module):
        return logging.getLogger(PAQUET + "." + nom_module)

    def relier_declencheurs(self, rappel):
        """`rappel(appels)` reçoit les appels déclenchés par les changements du bus (le consommateur les exécute)."""
        self._rappel_appels = rappel
        self.bus.abonner(self.signaler_changement)

    def signaler_changement(self, nom, ancienne, nouvelle):
        """Changement d'état venu du bus ou de HA (colle) : calcule les appels et les remet au consommateur."""
        appels = self.declencheurs.notifier(nom, ancienne, nouvelle, self.horloge())
        if appels and self._rappel_appels is not None:
            self._rappel_appels(appels)

    def objet(self, nom, module):
        """Objet d'environnement `nom` pour le module en cours de chargement."""
        if nom in self.objets:
            return self.objets[nom]
        if nom == "state":
            return self._etat
        if nom == "service":
            return self._service
        if nom == "log":
            return self.fabrique_journal(module)
        if nom == "task":
            return self._tache
        if nom == "pyscript":
            return self.pyscript
        if nom == "time_trigger":
            return self.declencheurs.time_trigger
        if nom == "state_trigger":
            return self.declencheurs.state_trigger
        if nom == "pyscript_compile":
            return _pyscript_compile
        raise AttributeError(nom)


class _Chargement:
    """Ce que `_env` voit pendant le chargement d'un module : le contexte et le nom du module."""

    def __init__(self, contexte, module):
        self.contexte = contexte
        self.module = module

    def objet(self, nom):
        return self.contexte.objet(nom, self.module)


class _ChargeurInstantane(importlib.machinery.SourceFileLoader):
    """Chargeur standard dont le texte source vient d'un instantané en mémoire (octets pris au démarrage de HA) et non
    du disque : aucun texte transformé, import ordinaire. Le cache d'octets-code du disque est ignoré (il correspond
    à la version du disque, pas à l'instantané) : `path_stats` échoue, le chargeur compile donc la source fournie."""

    def __init__(self, nom, chemin, octets):
        super().__init__(nom, chemin)
        self._octets_instantane = octets

    def get_data(self, path):
        if path == self.path:
            return self._octets_instantane
        return super().get_data(path)

    def path_stats(self, path):
        raise OSError("instantané : pas de statistiques de fichier")


def charger_instance(contexte, modules=None, sources=None):
    """Charge les modules du moteur pour ce contexte et renvoie {nom: module}.

    `modules` : sous-ensemble de ORDRE (bancs) ; par défaut les 11 modules, dans l'ordre ORDRE. `sources` : octets du
    texte de chaque module, par chemin relatif (`moteur/<nom>.py`) ; un module présent est chargé depuis ces octets
    (instantané du démarrage) au lieu du disque (P13). À appeler dans l'exécuteur (l'import lit des fichiers). Chargement sous verrou : `_env.CHARGEMENT` et l'entrée provisoire
    `sys.modules["chauffage_fiche"]` sont rétablis même en cas d'erreur ; les modules ne restent pas dans `sys.modules`.
    """
    noms = []
    demandes = list(ORDRE if modules is None else modules)
    for nom in demandes:
        if nom not in ORDRE:
            raise ValueError("module inconnu : " + nom)
    for nom in ORDRE:
        if nom in demandes:
            noms.append(nom)
    with _VERROU_CHARGEMENT:
        if contexte.numero is None:
            contexte.numero = next(_COMPTEUR_INSTANCES)
        absent = object()
        ancienne_fiche = sys.modules.get("chauffage_fiche", absent)
        module_fiche = importlib.import_module(PAQUET + ".chauffage_fiche")
        sys.modules["chauffage_fiche"] = module_fiche
        try:
            for nom in noms:
                contexte.declencheurs.module_courant = nom
                nom_unique = "%s.%s_i%d" % (PAQUET, nom, contexte.numero)
                chemin = os.path.join(DOSSIER_MOTEUR, nom + ".py")
                octets = None if sources is None else sources.get("moteur/" + nom + ".py")
                if octets is None:
                    spec = importlib.util.spec_from_file_location(nom_unique, chemin)
                else:
                    spec = importlib.util.spec_from_file_location(
                        nom_unique, chemin, loader=_ChargeurInstantane(nom_unique, chemin, octets))
                module = importlib.util.module_from_spec(spec)
                sys.modules[nom_unique] = module
                _env.CHARGEMENT = _Chargement(contexte, nom)
                try:
                    spec.loader.exec_module(module)
                finally:
                    _env.CHARGEMENT = None
                    sys.modules.pop(nom_unique, None)
                contexte.modules[nom] = module
        finally:
            contexte.declencheurs.module_courant = None
            _env.CHARGEMENT = None
            if ancienne_fiche is absent:
                sys.modules.pop("chauffage_fiche", None)
            else:
                sys.modules["chauffage_fiche"] = ancienne_fiche
    return dict(contexte.modules)
