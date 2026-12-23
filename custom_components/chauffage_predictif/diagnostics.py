"""Diagnostics téléchargeables (Paramètres → Appareils et services → Chauffage prédictif → ⋮ → Télécharger les diagnostics).

Le fichier sert aussi de SAUVEGARDE : il contient la mémoire complète, reprise par l'étape « Mémoire » des options.
Confidentialité : sont masqués les adresses matérielles (IEEE, MAC), adresses IP, courriels, jetons, position
géographique, noms des services de notification (ils portent le nom d'un appareil personnel). La MÉMOIRE n'est pas
retouchée (elle ne contient que des mesures apprises, et doit rester identique pour l'import).
Fonctions pures hors `async_get_config_entry_diagnostics` (aucune importation de HA au chargement du module)."""
import copy
import re

from .const import DOMAIN
from .transfert_memoire import FORMAT_DIAGNOSTIC, VERSION_DIAGNOSTIC

MASQUE = "**REDACTED**"

# Clés dont la valeur est toujours masquée, où qu'elles soient dans la configuration.
CLES_MASQUEES = ("ieee", "services", "latitude", "longitude", "token", "access_token", "password", "api_key",
                 "mac", "ip", "adresse", "email", "title_notification")

_MOTIFS = [
    re.compile(r"\b(?:[0-9a-fA-F]{2}:){7}[0-9a-fA-F]{2}\b"),            # adresse IEEE (ZigBee)
    re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b"),         # adresse MAC
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),                         # adresse IPv4
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                            # courriel
]


def masquer(valeur):
    """Copie de `valeur` : clés sensibles remplacées, motifs sensibles masqués dans les textes."""
    if isinstance(valeur, dict):
        sortie = {}
        for k in valeur:
            if str(k).lower() in CLES_MASQUEES:
                sortie[k] = MASQUE
            else:
                sortie[k] = masquer(valeur[k])
        return sortie
    if isinstance(valeur, (list, tuple)):
        sortie = []
        for v in valeur:
            sortie.append(masquer(v))
        return sortie
    if isinstance(valeur, str):
        texte = valeur
        for motif in _MOTIFS:
            texte = motif.sub(MASQUE, texte)
        return texte
    return valeur


def masquer_commandes(commandes):
    """Journal des commandes retenues : service de notification masqué, motifs masqués dans les données."""
    sortie = []
    for c in commandes:
        c = copy.deepcopy(c)
        if c.get("domaine") == "notify":
            c["service"] = MASQUE
        sortie.append(masquer(c))
    return sortie


def construire(entree, sous_entrees, erreurs_fiche, memoire, commandes, erreurs_moteur, etat_memoire, versions,
               reparations, programme=None):
    """Dictionnaire du diagnostic. `entree` : {titre, mode, options, data} ; `sous_entrees` : liste de dictionnaires
    {subentry_type, title, data}. `programme` : {calendrier, grilles} du programme de la semaine (lecture seule)."""
    subs = []
    for s in sous_entrees:
        subs.append({"type": s.get("subentry_type"), "titre": s.get("title"), "data": s.get("data")})
    return {
        "format": FORMAT_DIAGNOSTIC,
        "version_diagnostic": VERSION_DIAGNOSTIC,
        "versions": versions,
        "configuration": masquer({
            "titre": entree.get("titre"), "mode": entree.get("mode"), "data": entree.get("data"),
            "options": entree.get("options"), "sous_entrees": subs, "erreurs_fiche": list(erreurs_fiche)}),
        "etat_memoire": etat_memoire,
        "reparations": list(reparations),
        "programme": masquer(programme or {"calendrier": None, "grilles": {}}),
        "commandes_retenues": masquer_commandes(commandes),
        "erreurs_moteur": masquer(list(erreurs_moteur)),
        "memoire": memoire,
    }


async def async_get_config_entry_diagnostics(hass, entry):
    """Point d'entrée de HA."""
    from homeassistant.const import __version__ as version_ha
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.loader import async_get_integration

    from . import config_modele
    from .memoire import Memoire
    from .moteur import chauffage_fiche

    moteur = getattr(entry, "runtime_data", None)
    sous = []
    for s in entry.subentries.values():
        sous.append({"subentry_type": s.subentry_type, "title": s.title, "unique_id": s.unique_id,
                     "data": copy.deepcopy(dict(s.data))})
    erreurs_fiche = chauffage_fiche.charger(config_modele.entree_vers_fiche(dict(entry.data), dict(entry.options), sous))[1]
    if moteur is not None:
        from homeassistant.util import dt as dt_util
        memoire = moteur.exporter()
        memoire["enregistre_le"] = dt_util.now().isoformat()
        commandes = moteur.commandes_retenues.liste()
        erreurs = moteur.erreurs.liste()
        etat_memoire = {"protegee": moteur.memoire.protegee, "erreur": moteur.memoire.erreur}
    else:
        memoire = await Memoire(hass).async_charger() or {}
        commandes, erreurs = [], []
        etat_memoire = {"protegee": False, "erreur": "intégration non chargée : mémoire lue dans le stockage"}
    integration = await async_get_integration(hass, DOMAIN)
    registre = ir.async_get(hass)
    reparations = []
    for (domaine, identifiant) in registre.issues:
        if domaine == DOMAIN:
            reparations.append(identifiant)
    from . import programme
    donnees_programme = {"calendrier": programme.entite_programme(entry), "grilles": programme.grilles_enregistrees(hass)}
    versions = {"integration": str(integration.version), "home_assistant": version_ha}
    if moteur is not None:       # version, empreinte du moteur chargé, redémarrage nécessaire (E2)
        versions["code"] = moteur.infos_code()
    return construire({"titre": entry.title, "mode": entry.options.get("mode"), "data": dict(entry.data),
                       "options": copy.deepcopy(dict(entry.options))}, sous, erreurs_fiche, memoire, commandes, erreurs,
                      etat_memoire, versions, reparations, donnees_programme)
