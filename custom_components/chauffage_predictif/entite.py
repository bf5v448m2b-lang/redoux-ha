"""Socle commun des entités : appareils, identifiants forcés, mise à jour groupée, nettoyage du registre.

La logique de valeur est dans `descriptions.py` (pure). Ici seulement ce qui touche Home Assistant.
Mise à jour : un seul abonné du moteur par entrée (`Diffuseur`) ; à chaque écriture du bus il programme UN
rafraîchissement groupé (délai court) qui ne réécrit que les entités dont la valeur a changé.
"""
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo, Entity
from homeassistant.helpers.event import async_call_later

from . import config_modele, decouverte, descriptions, langues, pac
from .const import DOMAIN, TITRE
from .moteur import chauffage_fiche
from .moteur_ha import fiche_depuis_entree

_LOGGER = logging.getLogger(__name__)

# Délai de regroupement des rafraîchissements (s) : le moteur écrit plusieurs états par passage.
DELAI_RAFRAICHISSEMENT_S = 1.0
FABRICANT = TITRE


def appareil_principal(entry):
    return DeviceInfo(identifiers={descriptions.identifiants_appareil(entry.entry_id)}, name=TITRE,
                      manufacturer=FABRICANT, model="Chauffage prédictif", entry_type=DeviceEntryType.SERVICE)


# Identifiant (registre des appareils) de l'appareil principal de chaque entrée, posé par `associer_pieces_ha` avant la
# création des entités : les appareils des pièces s'y rattachent par `via_device_id` (`via_device` est retiré en 2027.8).
_ID_PRINCIPAL = {}


def appareil_piece(entry, cle, titre, donnees):
    extra = {}
    principal = _ID_PRINCIPAL.get(entry.entry_id)
    if principal:
        extra["via_device_id"] = principal
    zone_ha = donnees.get("zone_ha") if isinstance(donnees, dict) else None
    if isinstance(zone_ha, str) and zone_ha.strip():
        extra["suggested_area"] = zone_ha
    return DeviceInfo(identifiers={descriptions.identifiants_appareil(entry.entry_id, cle)}, name=titre,
                      manufacturer=FABRICANT, model="Pièce", **extra)


def appareil_traduit(appareil, traduire):
    """Appareil au nom et au modèle dans la langue de Home Assistant ; le nom d'une pièce ne change pas."""
    if not traduire.actif:
        return appareil
    return DeviceInfo(**dict(appareil, **{c: traduire(appareil[c]) for c in ("name", "manufacturer", "model")
                                          if appareil.get(c) and (c != "name" or appareil[c] == TITRE)}))


def associer_pieces_ha(hass, entry):
    """Range l'appareil d'une pièce, à sa création, dans la pièce de Home Assistant du même nom. Un appareil existant
    n'est jamais déplacé."""
    from homeassistant.helpers import area_registry as ar, device_registry as dr
    areas = [{"area_id": a.id, "name": a.name} for a in ar.async_get(hass).async_list_areas()]
    registre, traduire = dr.async_get(hass), langues.de(hass, DOMAIN)
    principal = registre.async_get_or_create(config_entry_id=entry.entry_id,
                                             identifiers={descriptions.identifiants_appareil(entry.entry_id)}, name=traduire(TITRE),
                                             manufacturer=traduire(FABRICANT), model=traduire("Chauffage prédictif"),
                                             entry_type=DeviceEntryType.SERVICE)
    _ID_PRINCIPAL[entry.entry_id] = principal.id
    for sous_id, cle, titre, donnees in pieces_de(entry):
        ident = descriptions.identifiants_appareil(entry.entry_id, cle)
        if registre.async_get_device_by_identifier(ident, entry.entry_id) is not None:
            continue
        area_id = decouverte.piece_ha_correspondante(dict(donnees, titre=titre), areas)
        if area_id is None:
            continue
        appareil = registre.async_get_or_create(config_entry_id=entry.entry_id, config_subentry_id=sous_id,
                                                identifiers={ident}, name=titre, manufacturer=traduire(FABRICANT), model=traduire("Pièce"))
        registre.async_update_device(appareil.id, area_id=area_id)


def pieces_de(entry):
    """[(identifiant de sous-entrée, clé, titre, données)] des pièces de l'entrée, dans l'ordre."""
    sortie = []
    for sous in entry.subentries.values():
        if sous.subentry_type != config_modele.TYPE_PIECE:
            continue
        donnees = dict(sous.data)
        sortie.append((sous.subentry_id, donnees.get("cle") or sous.unique_id, sous.title, donnees))
    return sortie


def codes_zones(entry):
    sortie = []
    for sous in entry.subentries.values():
        if sous.subentry_type == config_modele.TYPE_ZONE and sous.data.get("code"):
            sortie.append(sous.data["code"])
    return sortie


def appareils_piles(moteur):
    """Appareils suivis par le module des piles (tête, thermomètres), d'après la fiche chargée."""
    try:
        fiche, erreurs = chauffage_fiche.charger(fiche_depuis_entree(moteur.entry))
        if erreurs:
            return {}
        appareils = chauffage_fiche.appareils_piles(fiche)
        if pac.est_pac(moteur.entry.options):      # unités branchées sur le secteur : seuls les thermomètres ont une pile
            appareils = {cle: a for cle, a in appareils.items() if a["famille"] != "tete"}
        return appareils
    except Exception:
        _LOGGER.exception("appareils des piles illisibles")
        return {}


def nettoyer_registre(hass: HomeAssistant, entry, plateforme, voulus):
    """Retire du registre les entités de cette plateforme qui ne sont plus décrites (pièce ou option supprimée)."""
    registre = er.async_get(hass)
    for e in list(er.async_entries_for_config_entry(registre, entry.entry_id)):
        if e.domain == plateforme and e.unique_id not in voulus:
            registre.async_remove(e.entity_id)


class Diffuseur:
    """Un abonné du moteur par entrée ; rafraîchissement groupé des entités calculées."""

    def __init__(self, hass, moteur):
        self.hass = hass
        self.moteur = moteur
        self.entites = []
        self._annuler = None
        self._desabonner = moteur.abonner(self._sur_changement)
        moteur.entry.async_on_unload(self.arreter)

    def arreter(self):
        """Déchargement de l'entrée : plus d'abonné ni de minuterie en attente."""
        self._desabonner()
        if self._annuler is not None:
            self._annuler()
            self._annuler = None
        self.entites = []

    def ajouter(self, entite):
        self.entites.append(entite)

    def retirer(self, entite):
        if entite in self.entites:
            self.entites.remove(entite)

    @callback
    def _sur_changement(self, _nom, _ancienne, _nouvelle):
        if self._annuler is None and self.entites:
            self._annuler = async_call_later(self.hass, DELAI_RAFRAICHISSEMENT_S, self._rafraichir)

    @callback
    def _rafraichir(self, _maintenant):
        self._annuler = None
        for entite in list(self.entites):
            try:
                entite.rafraichir()
            except Exception:
                _LOGGER.exception("rafraîchissement d'une entité en erreur")


def diffuseur_de(hass, moteur):
    diffuseur = getattr(moteur, "diffuseur_entites", None)
    if diffuseur is None:
        diffuseur = Diffuseur(hass, moteur)
        moteur.diffuseur_entites = diffuseur
    return diffuseur


class EntiteChauffage(Entity):
    """Entité de l'intégration : nom d'usage traduit, identifiant `<plateforme>.chauffage_predictif_<suffixe>`."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init_subclass__(cls, **details):
        """Les attributs, écrits en français, sont publiés dans la langue de Home Assistant."""
        super().__init_subclass__(**details)
        attributs = cls.__dict__.get("extra_state_attributes")
        if isinstance(attributs, property):
            cls.extra_state_attributes = property(lambda self: self.traduire.tout(attributs.fget(self)))

    def __init__(self, entry, moteur, plateforme, suffixe, cle_trad, appareil, categorie=None, icone=None):
        self.entry = entry
        self.moteur = moteur
        self.traduire = langues.de(moteur.hass, DOMAIN)
        if self.traduire.actif and isinstance(getattr(self, "_attr_native_unit_of_measurement", None), str):
            self._attr_native_unit_of_measurement = self.traduire(self._attr_native_unit_of_measurement)
        self.entity_id = descriptions.entity_id(plateforme, suffixe)
        self._attr_unique_id = descriptions.unique_id(entry.entry_id, suffixe)
        self._attr_translation_key = cle_trad
        self._attr_device_info = appareil if appareil is None else appareil_traduit(appareil, self.traduire)
        if categorie == descriptions.CONFIG:
            from homeassistant.const import EntityCategory
            self._attr_entity_category = EntityCategory.CONFIG
        elif categorie == descriptions.DIAGNOSTIC:
            from homeassistant.const import EntityCategory
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if icone:
            self._attr_icon = icone

    def rafraichir(self):
        """Réécrit l'état si besoin (redéfini par les entités calculées)."""
        self.async_write_ha_state()


class EntiteCalculee(EntiteChauffage):
    """Entité dont l'état vient d'une fonction pure de `descriptions` ; réécrite seulement si elle change."""

    def __init__(self, entry, moteur, description, appareil):
        super().__init__(entry, moteur, description["plateforme"], description["suffixe"], description["cle_trad"],
                         appareil, description["categorie"], description["icone"])
        self.description = description
        self._derniere = None
        self._premiere = True

    def _lire(self):
        return self.description["valeur"](self.moteur)

    def _attributs(self):
        return None

    async def async_added_to_hass(self):
        diffuseur_de(self.hass, self.moteur).ajouter(self)

    async def async_will_remove_from_hass(self):
        diffuseur_de(self.hass, self.moteur).retirer(self)

    def rafraichir(self):
        courant = (self._lire(), self._attributs())
        if self._premiere or courant != self._derniere:
            self._premiere = False
            self._derniere = courant
            self.async_write_ha_state()


class EntiteReglage(EntiteChauffage):
    """Entité portée par un réglage de l'utilisateur du moteur (interrupteur, nombre, bouton) : mise à jour immédiate."""

    def __init__(self, entry, moteur, plateforme, suffixe, nom_reglage, appareil, categorie=None, icone=None):
        super().__init__(entry, moteur, plateforme, suffixe, suffixe, appareil, categorie, icone)
        self.nom_reglage = nom_reglage
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.abonner(self._sur_reglage)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_reglage(self, nom, _ancienne, _nouvelle):
        if nom == self.nom_reglage:
            self.async_write_ha_state()
