"""Corrections depuis l'écran des réparations (« fix flows »). HA charge ce fichier pour les réparations corrigeables.

Chaque flux modifie la configuration par les API de HA (options ou sous-entrées) : l'entrée se recharge alors toute seule
et le contrôle (`reparations.py`) efface la réparation. Aucun flux ne touche à la mémoire apprise."""
import asyncio
import copy
from types import MappingProxyType

import voluptuous as vol
from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from . import capacites, config_modele, controles, exploitation, flux_pur
from .const import DOMAIN
from .ecrans_traduits import EcransTraduits
from .moteur import chauffage_fiche, correspondance

NOUVELLE_ZONE = "__nouvelle__"
NOM_GENERAL = "input_boolean.chauffage_general"
NOM_PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
NOM_REGULATEUR = correspondance.PREFIXE_INTERNE + "regulateur"
# Attente maximale d'une publication du régulateur pendant « Réarmer » (il passe toutes les 5 minutes et à chaque
# bascule du chauffage général : 90 s suffisent largement ; au-delà, on abandonne sans rien laisser à moitié fait).
ATTENTE_PUBLICATION_S = 90


def _sous_entree(entry, type_, champ, valeur):
    for s in entry.subentries.values():
        if s.subentry_type == type_ and s.data.get(champ) == valeur:
            return s
    return None


class _Flux(EcransTraduits, RepairsFlow):
    def __init__(self, entry, data):
        self.entry = entry
        self.reparation = data

    async def async_step_init(self, user_input=None):
        return await self.async_step_confirmer()

    async def async_step_confirmer(self, user_input=None):
        if user_input is not None:
            refus = await self.appliquer(user_input)
            if refus:
                return self.async_abort(reason=refus)       # raison dans `fix_flow.abort` de fr.json
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirmer", data_schema=self.schema(), description_placeholders=self.placeholders())

    def schema(self):
        return vol.Schema({})

    def placeholders(self):
        return {}


class FluxCalendrier(_Flux):
    """Choisir (ou rechoisir) le calendrier du chauffage."""
    def schema(self):
        return vol.Schema({vol.Required("calendrier"): selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar"))})

    def placeholders(self):
        return {"lien": controles.LIEN_AJOUT_CALENDRIER}

    async def appliquer(self, saisie):
        options = copy.deepcopy(dict(self.entry.options))
        cal = dict(options.get("calendrier") or {})
        cal["entite"] = saisie["calendrier"]
        options["calendrier"] = cal
        self.hass.config_entries.async_update_entry(self.entry, options=options)


class FluxEntite(_Flux):
    """Remplacer un appareil disparu par un autre du même type, partout où la configuration l'utilise."""
    def schema(self):
        domaine = str(self.reparation["ancienne"]).split(".")[0]
        return vol.Schema({vol.Required("remplacement"): selector.EntitySelector(selector.EntitySelectorConfig(domain=domaine))})

    async def appliquer(self, saisie):
        ancienne = self.reparation["ancienne"]
        nouvelle = saisie["remplacement"]
        options = controles.remplacer_valeur(copy.deepcopy(dict(self.entry.options)), ancienne, nouvelle)
        for s in list(self.entry.subentries.values()):
            donnees = controles.remplacer_valeur(copy.deepcopy(dict(s.data)), ancienne, nouvelle)
            if donnees != dict(s.data):
                self.hass.config_entries.async_update_subentry(self.entry, s, data=donnees)
        self.hass.config_entries.async_update_entry(self.entry, options=options)


class FluxPieceSansZone(_Flux):
    """Ranger une pièce dans une zone existante ou créer une zone pour elle."""
    def _zones(self):
        res = {}
        for s in self.entry.subentries.values():
            if s.subentry_type == config_modele.TYPE_ZONE:
                res[s.data.get("code")] = s.data.get("nom") or str(s.data.get("code"))
        return res

    def schema(self):
        choix = [selector.SelectOptionDict(value=NOUVELLE_ZONE, label="Créer une zone pour cette pièce")]
        for code, nom in self._zones().items():
            choix.append(selector.SelectOptionDict(value=str(code), label=str(nom)))
        return vol.Schema({vol.Required("zone", default=NOUVELLE_ZONE): selector.SelectSelector(
            selector.SelectSelectorConfig(options=choix, mode=selector.SelectSelectorMode.LIST))})

    def placeholders(self):
        piece = _sous_entree(self.entry, config_modele.TYPE_PIECE, "cle", self.reparation["cle"])
        return {"piece": (piece.data.get("nom") if piece else None) or str(self.reparation["cle"])}

    async def appliquer(self, saisie):
        cle = self.reparation["cle"]
        if saisie["zone"] != NOUVELLE_ZONE:
            zone = _sous_entree(self.entry, config_modele.TYPE_ZONE, "code", saisie["zone"])
            if zone is not None:
                donnees = copy.deepcopy(dict(zone.data))
                donnees["pieces"] = list(donnees.get("pieces") or []) + [cle]
                self.hass.config_entries.async_update_subentry(self.entry, zone, data=donnees)
            return
        piece = _sous_entree(self.entry, config_modele.TYPE_PIECE, "cle", cle)
        nom = (piece.data.get("nom") if piece else None) or str(cle)
        base = config_modele.normaliser_code_zone(nom) or "ZONE"
        existants = list(self._zones())
        code = base
        n = 1
        while code in existants:
            n = n + 1
            suffixe = "_%d" % n
            code = base[:config_modele.CODE_ZONE_MAX - len(suffixe)] + suffixe
        sous = ConfigSubentry(data=MappingProxyType({"nom": config_modele.titre_zone(code), "code": code, "pieces": [cle]}),
                              subentry_type=config_modele.TYPE_ZONE, title=config_modele.titre_zone(code), unique_id=code)
        self.hass.config_entries.async_add_subentry(self.entry, sous)


class FluxZoneSansPiece(_Flux):
    """Supprimer une zone vide (aucune mémoire apprise n'y est rattachée : elle l'est aux pièces)."""
    def placeholders(self):
        zone = _sous_entree(self.entry, config_modele.TYPE_ZONE, "code", self.reparation["code"])
        return {"zone": (zone.data.get("nom") if zone else None) or str(self.reparation["code"])}

    async def appliquer(self, saisie):
        zone = _sous_entree(self.entry, config_modele.TYPE_ZONE, "code", self.reparation["code"])
        if zone is not None and not (zone.data.get("pieces") or []):
            self.hass.config_entries.async_remove_subentry(self.entry, zone.subentry_id)


class FluxZonePieceInconnue(_Flux):
    """Retirer d'une zone une pièce qui n'existe plus."""
    def placeholders(self):
        zone = _sous_entree(self.entry, config_modele.TYPE_ZONE, "code", self.reparation["code"])
        return {"zone": (zone.data.get("nom") if zone else None) or str(self.reparation["code"])}

    async def appliquer(self, saisie):
        zone = _sous_entree(self.entry, config_modele.TYPE_ZONE, "code", self.reparation["code"])
        if zone is not None:
            donnees = copy.deepcopy(dict(zone.data))
            donnees["pieces"] = [p for p in (donnees.get("pieces") or []) if p != self.reparation["cle"]]
            self.hass.config_entries.async_update_subentry(self.entry, zone, data=donnees)


class FluxDetection(_Flux):
    """« Mettre à jour » : applique à la pièce les changements détectés sur ses appareils, après confirmation."""
    def placeholders(self):
        piece = _sous_entree(self.entry, config_modele.TYPE_PIECE, "cle", self.reparation["cle"])
        textes = [e["texte"] for e in self.reparation.get("ecarts") or []]
        return {"piece": (piece.data.get("nom") if piece else None) or str(self.reparation["cle"]),
                "changements": "\n".join(["- " + t for t in textes])}

    async def appliquer(self, saisie):
        piece = _sous_entree(self.entry, config_modele.TYPE_PIECE, "cle", self.reparation["cle"])
        if piece is None:
            return "piece_absente"
        donnees = capacites.appliquer_ecarts(copy.deepcopy(dict(piece.data)), self.reparation.get("ecarts") or [])
        if donnees == dict(piece.data):
            return None
        # Jamais une mise à jour qui rendrait la configuration invalide, ni qui priverait de sa sonde déportée une tête
        # en rôle « consigne » (elle règlerait alors sa vanne sur sa propre sonde, dans le radiateur).
        options = copy.deepcopy(dict(self.entry.options))
        role = donnees.get("role_tetes") or (options.get("tetes") or {}).get("role")
        if role == "consigne":
            anciennes = {}
            for t in piece.data.get("tetes") or []:
                anciennes[t.get("entite")] = t
            for t in donnees.get("tetes") or []:
                avant_t = anciennes.get(t.get("entite")) or {}
                if avant_t.get("sonde_deportee") and not (t.get("sonde_deportee") and t.get("sonde_deportee_choix")):
                    return "mise_a_jour_invalide"
        avant = flux_pur.sous_entrees_liste(list(self.entry.subentries.values()))
        apres = copy.deepcopy(avant)
        for s in apres:
            if s["subentry_type"] == config_modele.TYPE_PIECE and s["data"].get("cle") == donnees.get("cle"):
                s["data"] = donnees
        erreurs_avant = chauffage_fiche.charger(config_modele.entree_vers_fiche({}, options, avant))[1]
        erreurs_apres = chauffage_fiche.charger(config_modele.entree_vers_fiche({}, options, apres))[1]
        if len(erreurs_apres) > len(erreurs_avant):
            return "mise_a_jour_invalide"
        self.hass.config_entries.async_update_subentry(self.entry, piece, data=donnees)
        return None


class FluxPyscript(_Flux):
    """Pilotage réel déjà éteint par l'intégration : la simulation continue, rien d'autre à changer."""
    async def appliquer(self, saisie):
        moteur = getattr(self.entry, "runtime_data", None)
        if moteur is not None:
            moteur.pilotage_reel_coupe_autre_moteur = False


class FluxVerrou(_Flux):
    """« Réarmer » : chauffage général coupé, attente d'un passage du régulateur, remis en marche, contrôle."""
    async def appliquer(self, saisie):
        moteur = getattr(self.entry, "runtime_data", None)
        if moteur is None:
            return "moteur_arrete"
        if moteur.observation:
            return "observation"                  # rien n'est verrouillé en observation : on ne touche à rien
        if str(moteur.valeur(NOM_GENERAL)) != "on":
            # Réglage de la personne : jamais modifié. La remise en marche lèvera le blocage (bascule vue par le régulateur).
            return "general_eteint"
        if not await self._ecrire_et_attendre(moteur, "off"):
            return "rearmement_echoue"
        if not await self._ecrire_et_attendre(moteur, "on"):
            return "rearmement_echoue"
        reg = moteur.attributs(NOM_REGULATEUR) or {}
        if reg.get("verrou_chauffe"):
            return "rearmement_echoue"
        return None

    async def _ecrire_et_attendre(self, moteur, valeur):
        """Pose le chauffage général puis attend la publication du régulateur qui suit ; faux si elle ne vient pas."""
        futur = self.hass.loop.create_future()
        depuis = moteur.horloge().replace(microsecond=0)        # le régulateur date ses publications à la seconde

        def rappel(nom, _ancienne, nouvelle):
            if nom != NOM_REGULATEUR or futur.done():
                return
            # Une publication qui a VU la nouvelle valeur du chauffage général (le régulateur la publie) : sans cela, un
            # passage déjà en cours pourrait être pris pour la réponse et le réarmement manquer la bascule.
            if str(getattr(nouvelle, "chauffage_general", None)) != valeur:
                return
            publie = exploitation._lire_date(getattr(nouvelle, "updated_at", None))
            if publie is None or publie >= depuis:
                futur.set_result(True)
        desabonner = moteur.abonner(rappel)
        try:
            moteur.ecrire_reglage(NOM_GENERAL, valeur)
            await asyncio.wait_for(futur, ATTENTE_PUBLICATION_S)
            return True
        except asyncio.TimeoutError:
            return False
        finally:
            desabonner()


class FluxMinuterie(_Flux):
    """Désactiver la minuterie interne du relais (refusée par le relais)."""
    async def appliquer(self, saisie):
        options = copy.deepcopy(dict(self.entry.options))
        chaudiere = dict(options.get("chaudiere") or {})
        mini = dict(chaudiere.get("minuterie_interne") or {})
        mini["actif"] = False
        chaudiere["minuterie_interne"] = mini
        options["chaudiere"] = chaudiere
        self.hass.config_entries.async_update_entry(self.entry, options=options)


class FluxApprentissage(_Flux):
    """« Reprendre » : l'interrupteur des mesures perturbées repasse sur éteint, si plus rien ne chauffe."""
    async def appliquer(self, saisie):
        moteur = getattr(self.entry, "runtime_data", None)
        if moteur is None:
            return "moteur_arrete"
        libre, _moment = exploitation.chauffe_proche(moteur.attributs(NOM_REGULATEUR) or {}, dt_util.utcnow())
        if not libre:
            return "chauffe_proche"                # la situation a changé depuis l'ouverture de la réparation
        moteur.ecrire_reglage(NOM_PERTURBATION, "off")
        return None


FLUX = {
    "calendrier": FluxCalendrier, "entite_disparue": FluxEntite, "piece_sans_zone": FluxPieceSansZone,
    "zone_sans_piece": FluxZoneSansPiece, "zone_piece_inconnue": FluxZonePieceInconnue, "pyscript": FluxPyscript,
    "detection": FluxDetection, "verrou": FluxVerrou, "minuterie": FluxMinuterie, "apprentissage": FluxApprentissage,
}


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data):
    """Point d'entrée de HA : le flux correspondant au type de réparation (`data["type"]`)."""
    entry = hass.config_entries.async_get_entry((data or {}).get("entry_id", ""))
    classe = FLUX.get((data or {}).get("type"))
    if entry is None or classe is None or entry.domain != DOMAIN:
        raise data_entry_flow.UnknownHandler
    return classe(entry, data)
