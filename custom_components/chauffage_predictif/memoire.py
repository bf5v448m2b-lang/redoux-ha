"""Mémoire du moteur dans le stockage de Home Assistant (`Store`) : survit aux mises à jour de l'intégration.

Format du contenu : `{"version_moteur", "cles": {nom: {"v", "a", "maj"}}, "reglages": {...}, "enregistre_le"}`, noms
internes inchangés (`pyscript.chauffage_*`) pour la reprise depuis le moteur pyscript et pour le suivi.

Règles :
- la mémoire n'est JAMAIS effacée : si le contenu est illisible ou d'une version inconnue, on ne l'écrase pas
  (`protegee`), on le signale ;
- sauvegarde différée de 300 s (un seul minuteur à la fois) et écriture finale à l'arrêt ;
- copie de la veille (`chauffage_predictif.memoire_veille`) : l'état de la mémoire en fin de la dernière journée
  précédente, mise à jour au premier enregistrement de chaque nouvelle journée ;
- à la suppression de l'entrée, archivage `chauffage_predictif.memoire_archive_AAAAMMJJ` (la mémoire n'est pas effacée) ;
- le contenu enregistré garde la version de l'intégration qui l'a écrit (`version_integration`) : au chargement par
  une autre version, copie `chauffage_predictif.memoire_avant_maj_<ancienne version>` (P10, jamais effacée).
"""
import copy
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (DOMAIN, CLE_MEMOIRE, CLE_MEMOIRE_VEILLE, DELAI_SAUVEGARDE_S, PREFIXE_MEMOIRE_ARCHIVE, VERSION_MEMOIRE)
from .decisions import jour_local

_LOGGER = logging.getLogger(__name__)

CLE_ENREGISTRE_LE = "enregistre_le"
CLE_VERSION_INTEGRATION = "version_integration"
# Copie de la mémoire avant une mise à jour de l'intégration ; `inconnue` : mémoire écrite avant que
# la version soit enregistrée.
CLE_TEMOIN_PILOTAGE = DOMAIN + ".temoin_pilotage"
PREFIXE_MEMOIRE_AVANT_MAJ = DOMAIN + ".memoire_avant_maj_"
VERSION_ANCIENNE_INCONNUE = "inconnue"


class MemoireIllisible(Exception):
    """Le contenu du stockage n'a pas le format attendu."""


class ArchivageImpossible(Exception):
    """La mémoire n'a pas pu être archivée : rien n'est retiré."""


class _StoreMemoire(Store):
    """Store de la mémoire : migration de version (seule la version 1 existe pour l'instant)."""

    async def _async_migrate_func(self, old_major_version, old_minor_version, old_data):
        if old_major_version == VERSION_MEMOIRE:
            return old_data
        raise MemoireIllisible("version de mémoire inconnue : %s" % (old_major_version,))


def verifier(donnees):
    """Contrôle minimal du contenu d'une mémoire ; lève MemoireIllisible sinon."""
    if not isinstance(donnees, dict) or not isinstance(donnees.get("cles"), dict) \
            or not isinstance(donnees.get("reglages"), dict) or "version_moteur" not in donnees:
        raise MemoireIllisible("contenu de mémoire inattendu")


class Memoire:
    """Lecture, sauvegarde différée, copie de la veille et archivage de la mémoire d'une entrée."""

    def __init__(self, hass: HomeAssistant, fournisseur=None):
        self.hass = hass
        self._store = _StoreMemoire(hass, VERSION_MEMOIRE, CLE_MEMOIRE)
        self._veille = Store(hass, VERSION_MEMOIRE, CLE_MEMOIRE_VEILLE)
        self._fournisseur = fournisseur       # () -> dictionnaire à enregistrer (appelé dans la boucle)
        self._annuler_minuteur = None
        self._derniere = None                 # dernier contenu connu du stockage (pour la copie de la veille)
        self.protegee = False                 # vrai : contenu illisible, on n'écrit plus par-dessus
        self.gelee = False                    # vrai : mémoire remplacée par un import, plus aucune écriture avant rechargement
        self.erreur = None
        self.version = None                   # version de l'intégration en cours (posée par le moteur) ; None : non suivie
        self.copie_avant_maj = None           # clé de la copie faite à ce chargement (mise à jour détectée), sinon None

    async def async_charger(self):
        """Contenu enregistré (dictionnaire) ou None s'il n'y en a pas ; ne lève pas pour un contenu illisible."""
        try:
            donnees = await self._store.async_load()
            if donnees is not None:
                verifier(donnees)
        except Exception as erreur:     # contenu illisible ou version inconnue : on protège, on n'écrase pas
            _LOGGER.error("mémoire illisible, elle ne sera pas écrasée : %s", erreur)
            self.protegee = True
            self.erreur = str(erreur)
            return None
        self._derniere = copy.deepcopy(donnees)
        if donnees is not None and self.version is not None:
            ancienne = donnees.get(CLE_VERSION_INTEGRATION) or VERSION_ANCIENNE_INCONNUE
            if ancienne != self.version:
                self.copie_avant_maj = await self._copier_avant_maj(donnees, ancienne)
        return donnees

    async def _copier_avant_maj(self, donnees, ancienne):
        """Copie intégrale de la mémoire lue avant sa première réécriture par la nouvelle version ; ne lève pas (un
        échec est journalisé : la mise à jour continue). Jamais d'écrasement : suffixe _2, _3… si la clé existe."""
        base = PREFIXE_MEMOIRE_AVANT_MAJ + str(ancienne)
        try:
            cle = base
            numero = 1
            while True:
                copie = Store(self.hass, VERSION_MEMOIRE, cle)
                if await copie.async_load() is None:
                    break
                numero = numero + 1
                cle = "%s_%d" % (base, numero)
            await copie.async_save(copy.deepcopy(donnees))
        except Exception as erreur:
            _LOGGER.error("copie de la mémoire avant mise à jour impossible : %s", erreur)
            return None
        _LOGGER.info("mémoire copiée avant la mise à jour dans %s", cle)
        return cle

    def brancher(self, fournisseur):
        self._fournisseur = fournisseur

    @callback
    def planifier(self):
        """Demande une sauvegarde dans 300 s (sans effet si une est déjà prévue ou si la mémoire est protégée)."""
        if self.protegee or self.gelee or self._annuler_minuteur is not None or self._fournisseur is None:
            return
        from homeassistant.helpers.event import async_call_later
        self._annuler_minuteur = async_call_later(self.hass, DELAI_SAUVEGARDE_S, self._echeance)

    async def _echeance(self, _maintenant):
        self._annuler_minuteur = None
        await self.async_sauver()

    @callback
    def annuler_minuteur(self):
        if self._annuler_minuteur is not None:
            self._annuler_minuteur()
            self._annuler_minuteur = None

    async def async_sauver(self):
        """Enregistre tout de suite la mémoire courante (copie de la veille d'abord, au changement de journée)."""
        self.annuler_minuteur()
        if self.protegee or self.gelee or self._fournisseur is None:
            return False
        donnees = self._fournisseur()
        donnees[CLE_ENREGISTRE_LE] = dt_util.now().isoformat()
        if self.version is not None:
            donnees[CLE_VERSION_INTEGRATION] = self.version
        await self._copier_veille(donnees)
        await self._store.async_save(donnees)
        self._derniere = copy.deepcopy(donnees)
        return True

    async def _copier_veille(self, nouvelles):
        """Si le dernier enregistrement date d'un jour précédent, il devient la « veille »."""
        if not self._derniere:
            return
        jour_ancien = jour_local(self._derniere.get(CLE_ENREGISTRE_LE))
        jour_nouveau = jour_local(nouvelles.get(CLE_ENREGISTRE_LE))
        if jour_ancien is None or jour_nouveau is None or jour_ancien >= jour_nouveau:
            return
        await self._veille.async_save({"jour": jour_ancien, "donnees": self._derniere})

    async def async_apercu(self):
        """Lecture seule de la mémoire en place : `{"enregistre_le", "pieces", "illisible"}` ; None s'il n'y en a pas.
        Une mémoire illisible est signalée (`illisible`), jamais écrasée."""
        donnees = await self.async_charger()
        if donnees is None:
            return {"enregistre_le": None, "pieces": [], "illisible": True} if self.protegee else None
        from .transfert_memoire import pieces_de_la_memoire
        return {"enregistre_le": donnees.get(CLE_ENREGISTRE_LE), "pieces": pieces_de_la_memoire(donnees), "illisible": False}

    async def async_repartir_de_zero(self):
        """Archive la mémoire (`async_archiver`) PUIS retire la mémoire courante et la copie de la veille : la prochaine
        installation démarre sans mémoire. Renvoie la clé de l'archive. Si l'archivage échoue, lève `ArchivageImpossible`
        et ne retire rien."""
        try:
            cle = await self.async_archiver()
        except Exception as erreur:
            raise ArchivageImpossible(str(erreur))
        if cle is None:
            raise ArchivageImpossible("aucune archive créée")
        await self._store.async_remove()
        await self._veille.async_remove()
        self._derniere = None
        return cle

    async def async_archiver(self):
        """Copie la mémoire dans `memoire_archive_AAAAMMJJ` (suffixe _2, _3… si le jour est déjà pris) ; renvoie la clé."""
        try:
            donnees = await self._store.async_load()
        except Exception:       # contenu illisible : on en garde une copie brute du fichier, sans l'interpréter
            return await self._archiver_brut()
        if donnees is None:
            return None
        base = PREFIXE_MEMOIRE_ARCHIVE + dt_util.now().strftime("%Y%m%d")
        cle = base
        numero = 1
        while True:
            archive = Store(self.hass, VERSION_MEMOIRE, cle)
            if await archive.async_load() is None:
                break
            numero = numero + 1
            cle = "%s_%d" % (base, numero)
        await archive.async_save(donnees)
        return cle

    async def _archiver_brut(self):
        """Copie octet pour octet du fichier de la mémoire (contenu illisible par le Store). Renvoie la clé ou None."""
        base = PREFIXE_MEMOIRE_ARCHIVE + dt_util.now().strftime("%Y%m%d")
        source = self.hass.config.path(".storage", CLE_MEMOIRE)
        return await self.hass.async_add_executor_job(_copier_fichier, source, self.hass.config.path(".storage", base), base)

    async def async_charger_veille(self):
        """Copie de la veille (dictionnaire de mémoire) ou None ; lecture seule."""
        try:
            contenu = await self._veille.async_load()
            donnees = (contenu or {}).get("donnees")
            if donnees is not None:
                verifier(donnees)
        except Exception:
            return None
        return donnees

    async def async_remplacer(self, donnees):
        """Remplace la mémoire (import validé par l'appelant) : écrit d'abord la mémoire courante, l'archive, puis
        enregistre la nouvelle. Ensuite cette instance ne reçoit plus d'écriture (`gelee`) : l'entrée doit être
        rechargée, sinon l'arrêt réécrirait l'ancienne mémoire. Renvoie la clé de l'archive (None s'il n'y avait rien)."""
        verifier(donnees)
        await self.async_sauver()
        cle = await self.async_archiver()
        self.annuler_minuteur()
        self.gelee = True
        if self.version is not None:        # la mémoire importée est lue par cette version : pas de copie « avant mise à jour »
            donnees = dict(donnees)
            donnees[CLE_VERSION_INTEGRATION] = self.version
        await self._store.async_save(donnees)
        self._derniere = None
        return cle


class TemoinPilotage:
    """« Pilotage réel » allumé ou quitté, dans un petit fichier à part, écrit à chaque changement. Il dit à qui est la chaudière
    quand la mémoire est perdue ou illisible. Contenu : `{"pilotage": bool, "quitte_le": horodatage ou None}`."""

    def __init__(self, hass: HomeAssistant):
        self._store = Store(hass, VERSION_MEMOIRE, CLE_TEMOIN_PILOTAGE)

    async def async_lire(self):
        """Contenu, ou None (jamais écrit, ou illisible)."""
        try:
            contenu = await self._store.async_load()
        except Exception as erreur:
            _LOGGER.warning("témoin du pilotage illisible : %s", erreur)
            return None
        return contenu if isinstance(contenu, dict) and isinstance(contenu.get("pilotage"), bool) else None

    async def async_noter(self, pilotage):
        await self._store.async_save({"pilotage": bool(pilotage), "quitte_le": None if pilotage else dt_util.utcnow().isoformat()})

    async def async_remettre_a_zero(self):
        """Entrée supprimée : une nouvelle installation ne doit pas croire que Redoux pilotait."""
        if await self.async_lire() is not None:
            await self._store.async_save({"pilotage": False, "quitte_le": None})


def _copier_fichier(source, destination, base):
    """Dans l'exécuteur : copie `source` vers un nom d'archive libre (suffixe _2, _3… si besoin)."""
    import os
    import shutil
    if not os.path.exists(source):
        return None
    cible = destination
    cle = base
    numero = 1
    while os.path.exists(cible):
        numero = numero + 1
        cle = "%s_%d" % (base, numero)
        cible = "%s_%d" % (destination, numero)
    shutil.copyfile(source, cible)
    return cle
