"""Colle Home Assistant des fonctions facultatives (services `fonctions_lire` et `fonction_regler`).

`fonctions_lire` rassemble ce que HA sait (capteurs Gazpar, thermomètres libres, services de messages, fenêtres avec volet,
capteurs d'humidité) et le passe à `fonctions.py`, qui décide. `fonction_regler` vérifie les prérequis, écrit les options de
l'entrée, ce qui recharge l'intégration (`__init__._recharger`) ; elle ne touche ni à la mémoire apprise ni à l'historique.

Pendant le rechargement, `fonctions_lire` répond `rechargement: true` (marque posée ici, levée au début du chargement
suivant, ou après `DUREE_CHANGEMENT_FONCTION_S` si le rechargement n'a pas lieu) : la carte attend la fin avant de recharger
la page. L'entrée n'est alors plus chargée un instant : l'appel échoue et la carte réessaie."""
import logging

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import config_modele, decouverte, delestage_ha, flux_outils, flux_pur, fonctions, pac, presence_ha, programme, radiateurs_electriques, volets_ha
from .const import CLE_CHANGEMENT_FONCTION, CLE_RECHARGEMENT, DOMAIN, DUREE_CHANGEMENT_FONCTION_S
from .entite import pieces_de
from .moteur import chauffage_fiche

_LOGGER = logging.getLogger(__name__)

TITRE_NOTIFICATION = "Redoux"


def _refuser(traduction, **valeurs):
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key=traduction, translation_placeholders=valeurs)


def contexte(hass: HomeAssistant, entry):
    """Ce que HA a trouvé pour les fonctions (voir `fonctions.py`)."""
    options = dict(entry.options)
    registre = er.async_get(hass)
    etats = [{"entity_id": s.entity_id, "attributes": dict(s.attributes)} for s in hass.states.async_all("sensor")]
    plateformes = {}
    for e in etats:
        reg = registre.async_get(e["entity_id"])
        if reg is not None:
            plateformes[e["entity_id"]] = reg.platform
    pieces = list(pieces_de(entry))
    sondes = [donnees.get("sonde") for _s, _c, _t, donnees in pieces]
    fenetres_volets = 0
    humidites = 0
    for _cle, _nom, donnees in volets_ha.pieces_de_entree(entry):
        for fenetre in donnees.get("fenetres") or []:
            if (fenetre or {}).get("volet"):
                fenetres_volets += 1
        if donnees.get("humidite"):
            humidites += 1
    etats_unites = [hass.states.get(u) for _s, _c, _t, donnees in pieces for u in pac.unites_de_piece(donnees)]
    unites_froid = sum(1 for etat in etats_unites if etat is not None and pac.sait_refroidir(etat.attributes))
    reg = flux_outils.collecter_registres(hass)
    analyse = decouverte.analyser(reg["etats"], reg["entites"], reg["appareils"], reg["areas"], reg["services"])
    thermometres = [{"entite": t["entite"], "nom": t["nom"]} for t in analyse["thermometres"]]
    actuel = (options.get("exterieur") or {}).get("sonde")
    if actuel and actuel not in [t["entite"] for t in thermometres]:
        etat = hass.states.get(actuel)
        thermometres.append({"entite": actuel, "nom": etat.name if etat is not None else actuel})
    presence, delestage = presence_ha.section(options), delestage_ha.section(options)
    return {"gazpar": fonctions.candidats_gazpar(etats, plateformes),
            "temoins": len(presence_ha.volets_des_pieces(entry)) + len(presence.get("capteurs") or []) + len(presence.get("appareils") or []),
            "delestage_regle": bool(delestage.get("compteur") and delestage.get("limite_w")),
            "unites_froid": unites_froid, "fenetres_volets": fenetres_volets, "humidites": humidites,
            "thermometres": fonctions.candidats_thermometres(thermometres, sondes, actuel),
            "notifications": fonctions.candidats_notifications(flux_pur.services_notification(reg["services"]))}


def rechargement_en_cours(hass: HomeAssistant, entry):
    """Un changement de fonction vient d'être demandé et le rechargement n'est pas fini, ou un rechargement est programmé."""
    if entry.entry_id in hass.data.get(CLE_RECHARGEMENT, set()):
        return True
    marque = hass.data.get(CLE_CHANGEMENT_FONCTION)
    if not marque:
        return False
    if (dt_util.utcnow() - marque["le"]).total_seconds() > DUREE_CHANGEMENT_FONCTION_S:
        hass.data.pop(CLE_CHANGEMENT_FONCTION, None)
        return False
    return marque["entry_id"] == entry.entry_id


async def async_lire(hass: HomeAssistant):
    """`{"type_chauffage", "rechargement", "fonctions": [...]}` : une ligne par fonction utile pour ce type de chauffage."""
    entry = programme.entree_chargee(hass)
    options = dict(entry.options)
    ctx = contexte(hass, entry)
    type_ = radiateurs_electriques.type_chauffage(options)
    return {"type_chauffage": type_, "rechargement": rechargement_en_cours(hass, entry),
            "fonctions": [fonctions.description(c, options, ctx) for c in fonctions.pertinentes(type_)]}


def _erreurs_fiche(entry, options):
    brut = config_modele.entree_vers_fiche({}, options, flux_pur.sous_entrees_liste(list(entry.subentries.values())))
    return list(chauffage_fiche.charger(brut)[1])


async def async_regler(hass: HomeAssistant, cle, active, reglages=None):
    """Active ou désactive une fonction. Renvoie `{"ok": True, "onglet": adresse de l'onglet ajouté ou None}`."""
    entry = programme.entree_chargee(hass)
    options = dict(entry.options)
    type_ = radiateurs_electriques.type_chauffage(options)
    if cle not in fonctions.TOUTES:
        _refuser("fonction_inconnue", cle=str(cle))
    if cle not in fonctions.pertinentes(type_):
        _refuser("fonction_indisponible", fonction=fonctions.titre(cle))
    ctx = contexte(hass, entry)
    if active:
        motif = fonctions.refus(cle, ctx, options, reglages)
        if motif is not None:
            _refuser(motif[0], **motif[1])
    nouvelles = fonctions.options_apres(cle, active, options, ctx, reglages)
    if nouvelles == options:
        return {"ok": True, "onglet": None}
    if active:
        # Une erreur de la fiche déjà présente ne bloque pas : seule une erreur nouvelle, venue de ce changement, refuse.
        avant = _erreurs_fiche(entry, options)
        if [e for e in _erreurs_fiche(entry, nouvelles) if e not in avant]:
            _refuser("fonction_configuration_invalide", fonction=fonctions.titre(cle))
    onglet = fonctions.adresse_onglet(cle) if active and not fonctions.est_active(cle, options) else None
    hass.data[CLE_CHANGEMENT_FONCTION] = {"entry_id": entry.entry_id, "le": dt_util.utcnow()}
    hass.config_entries.async_update_entry(entry, options=nouvelles)      # recharge l'entrée (`__init__._recharger`)
    _notifier_changement(hass, cle, active, onglet)
    return {"ok": True, "onglet": onglet}


def id_notification(cle):
    """Identifiant de la notification d'une fonction (une par fonction, remplacée à chaque changement)."""
    return "%s_fonction_%s" % (DOMAIN, cle)


def texte_notification(cle, active, onglet):
    """« <Fonction> : activé. » ou « <Fonction> : désactivé. », plus l'onglet ajouté quand il en apparaît un."""
    message = "%s : %s." % (fonctions.titre(cle), "activé" if active else "désactivé")
    if onglet:
        message += " L'onglet %s est ajouté." % fonctions.ONGLETS[cle][1]
    return message


def _notifier_changement(hass, cle, active, onglet):
    persistent_notification.async_create(hass, texte_notification(cle, active, onglet), title=TITRE_NOTIFICATION,
                                         notification_id=id_notification(cle))
