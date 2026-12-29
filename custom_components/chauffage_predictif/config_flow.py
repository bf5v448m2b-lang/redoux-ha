"""Assistant initial et options de « Redoux ».

Toute la logique (valeurs proposées, schémas, conversions, validation) est dans `flux_pur.py` ; ce module ne fait
qu'enchaîner les écrans. Les pièces et les zones se gèrent ensuite en sous-entrées (`flux_sous_entrees.py`)."""
import copy
import importlib

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
import voluptuous as vol
from homeassistant.core import callback
from homeassistant.helpers import selector as sel
from homeassistant.util import dt as dt_util

from . import (config_modele, decalage_tetes, decouverte, descriptions, flux_options_volets, flux_pur, langues, mise_en_service, pac, pac_ha, radiateurs_electriques, schemas,
               textes_info, volets_ha, volets_pur)
from .const import CLE_MODE, DOMAIN, MODE_ACTIF, MODE_OBSERVATION, TITRE
from .flux_outils import FormulaireMixin, activer_retour, collecter_registres, lire_fichier_importe, proposer, texte_constat
from .schemas_flux import SchemaRetour
from .flux_sous_entrees import FluxPiece, FluxZone
from .memoire import ArchivageImpossible, Memoire

from .flux_calendrier import FluxCalendrierMixin           # écrans « calendrier des exceptions : créer ou choisir »
from .flux_options_presence import OptionsPresenceMixin

# Écran d'une pièce : version à eau, version « radiateurs électriques » et version « pompe à chaleur » (textes sans tête).
ETAPES_PIECE = ("piece", "piece_electrique", "piece_pac")


class _AdaptateurCalendrier:
    """Branche les écrans du calendrier sur les formulaires de l'intégration (case « Revenir », erreurs traduites,
    valeurs réaffichées) et garde le retour en arrière sûr : jamais de calendrier créé en double.

    Interface avec `FluxCalendrierMixin` : `_calendrier_entite` (entité choisie ou créée), `await _apres_calendrier()`."""

    _cal_etat = None
    _calendrier_entite = None

    def _codes_zones(self):
        """Repères des zones : celles du brouillon de l'assistant, ou celles de l'entrée dans Configurer."""
        brouillon = getattr(self, "_b", None)
        if brouillon is not None:
            return [z["code"] for z in brouillon.zones]
        entree = getattr(self, "config_entry", None)
        return [sous.data.get("code") for sous in (entree.subentries.values() if entree is not None else [])
                if sous.subentry_type == config_modele.TYPE_ZONE and sous.data.get("code")]

    def _regle_calendrier(self):
        """Règle du titre d'un événement, selon le nombre de zones."""
        codes = self._codes_zones()
        if len(codes) == 1:
            return "Le titre est le nom du mode. Exemple : « Absent »."
        return "Le titre commence par le repère de la zone, puis le mode. Exemple : « %s - Absent »." % (
            codes[0] if codes else flux_pur.CODE_ZONE_DEFAUT)

    def _montrer_cal(self, etape, champs, cle_erreur=None, placeholders=None):
        if etape == "calendrier_choix":
            placeholders = dict(placeholders or {}, regle=self._regle_calendrier())
        return self._montrer(etape, champs, {"base": cle_erreur} if cle_erreur else None, placeholders)

    def _cible_retour(self, etape, repere):
        if etape == "calendrier_creation" and (self._cal_etat or {}).get("cree"):
            # Le calendrier est déjà créé : on ne le crée pas une 2e fois, on revient au choix.
            while self._pile and self._pile[-1][0] != "calendrier_choix":
                self._pile.pop()
            if self._pile:
                self._pile.pop()
            return "calendrier_choix", None
        return etape, repere


def _pyscript_present(hass):
    return hass.states.get(flux_pur.NOM_ETAT_PYSCRIPT) is not None


@activer_retour
class ChauffagePredictifFlux(_AdaptateurCalendrier, FluxCalendrierMixin, FormulaireMixin, ConfigFlow, domain=DOMAIN):
    """Assistant de première mise en service (spécification, § 2 B)."""

    VERSION = 1

    def __init__(self):
        self._b = flux_pur.Brouillon()
        self._reg = None
        self._prop = flux_pur.proposition_vide()
        self._initial = {}
        self._file = []            # pièces proposées cochées (avec les têtes rattachées)
        self._file_base = []       # les mêmes, sans rattachement (point de départ de `_file`)
        self._zones_orphelines = []   # zones de HA avec des têtes mais sans thermomètre
        self._rattaches = {}       # {indice de zone sans thermomètre : clé de la pièce choisie ou « ignorer »}
        self._j = 0                # zone sans thermomètre en cours
        self._memoire_apercu = None   # mémoire d'une installation précédente (écran « Mémoire trouvée »)
        self._memoire_retiree = False  # vrai : « repartir de zéro » fait (archivée puis retirée)
        self._securite_acceptee_le = None   # date ISO d'acceptation des consignes de sécurité (écran « securite »)
        self._type = None          # plancher | radiateurs | electrique | pac (écran « besoins »)
        self._pac_groupes = {}         # pompe à chaleur : unités des groupes extérieurs 2, 3 et 4
        self._volets_pilotes = False   # « Piloter les volets » cochée à l'écran « besoins »
        self._volets_montres = []      # volets proposés au dernier affichage de cet écran
        self._volets_reglages = None   # réglages de l'écran des volets (fin de l'assistant)
        self._i = 0
        self._piece = None
        self._zone_nom = None      # zone en cours de saisie : {"nom", "pieces"}, entre ses deux écrans
        self._reglages = None      # réglages proposés par la détection (têtes)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OptionsChauffage()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {"piece": FluxPiece, "zone": FluxZone}

    def _cles_pieces(self):
        return [(p["cle"], p["nom"]) for p in self._file]

    @property
    def _electrique(self):
        return self._type == radiateurs_electriques.TYPE_ELECTRIQUE

    @property
    def _pac(self):
        return self._type == radiateurs_electriques.TYPE_PAC

    @property
    def _sans_eau(self):
        """Ni chaudière, ni gaz, ni tête réelle : radiateurs électriques ou pompe à chaleur."""
        return self._electrique or self._pac

    def _type_chauffage(self):
        return self._type

    # ------------------------------------------------------------ retour en arrière
    def _repere(self, etape):
        if etape in ETAPES_PIECE:
            return self._i
        if etape == "tete_sans_thermometre":
            return self._j
        if etape in ("zone", "zone_code"):
            return len(self._b.zones)
        return None

    def _cle_saisie(self, etape, repere):
        """La saisie d'une pièce ou d'une zone sans thermomètre la suit, même si la liste des pièces change ensuite."""
        if etape in ETAPES_PIECE and repere < len(self._file):
            return etape, self._file[repere]["cle"]
        if etape == "tete_sans_thermometre" and repere < len(self._zones_orphelines):
            return etape, self._zones_orphelines[repere]["zone_ha"]
        return etape, repere

    def _cible_retour(self, etape, repere):
        if etape == "memoire_trouvee" and self._memoire_retiree:
            # La mémoire est déjà archivée et retirée : on ne revient pas sur ce choix, on remonte d'un écran.
            return self._pile.pop() if self._pile else ("user", None)
        return super()._cible_retour(etape, repere)

    def _appliquer_rattachements(self):
        self._file = flux_pur.pieces_avec_tetes_rattachees(self._file_base, self._zones_orphelines, self._rattaches)

    def _restaurer(self, etape, repere):
        """Remet le brouillon comme avant l'écran où l'on revient."""
        if etape in ETAPES_PIECE:
            gardees = [p["cle"] for p in self._file[:repere]]
            self._b.pieces = {c: p for c, p in self._b.pieces.items() if c in gardees}
            self._i = repere
            self._b.zones = []
        elif etape == "besoins":
            self._b.pieces = {}
            self._i = 0
            self._b.zones = []
            self._j = 0
            self._rattaches = {}
        elif etape in ("pieces_trouvees", "constat"):
            self._b.pieces = {}
            self._i = 0
            self._b.zones = []
            self._j = 0
            self._rattaches = {}
            self._appliquer_rattachements()
        elif etape == "tete_sans_thermometre":
            self._b.pieces = {}
            self._i = 0
            self._b.zones = []
            self._j = repere
            self._rattaches = {i: c for i, c in self._rattaches.items() if i < repere}
            self._appliquer_rattachements()
        elif etape == "zones_choix":
            self._b.zones = []
        elif etape in ("zone", "zone_code"):
            self._b.zones = self._b.zones[:repere]
            saisie = flux_pur.nettoyer(self._saisie_gardee("zone", repere))
            if etape == "zone_code" and saisie.get("nom"):       # le repère affiché est celui de cette zone, pas de la suivante
                self._zone_nom = self._zone_saisie(saisie)

    # ------------------------------------------------------------ interface du calendrier (mixin de saisie)
    async def _apres_calendrier(self):
        """Fin des écrans du calendrier : le calendrier choisi ou créé devient celui de la fiche, puis les options."""
        entite = self._calendrier_entite or (self._b.sections.get("calendrier") or {}).get("entite")
        if not entite:
            return await self.async_step_calendrier_choix()
        cal = dict(self._b.sections.get("calendrier") or {})
        cal["entite"] = entite
        self._b.sections["calendrier"] = cal
        return await self.async_step_options()

    # ------------------------------------------------------------ 1. bienvenue
    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        # Première installation : `async_setup` n'a pas encore tourné (aucune entrée), les schémas ne seraient pas servis.
        await schemas.async_enregistrer(self.hass)
        await langues.preparer(self.hass, DOMAIN)
        present = _pyscript_present(self.hass)
        avert = ("""

**Un autre système de chauffage est en service : la simulation est possible, mais le pilotage réel restera bloqué tant que cet autre système commande.**""") if descriptions.autre_moteur_recent(self.hass) else ""
        champs = flux_pur.f_bienvenue(present)
        if user_input is None:
            return self._montrer("user", champs, placeholders={"avertissement": avert})
        self._b.mode = MODE_OBSERVATION if user_input.get("observation", True) else MODE_ACTIF
        # Début de la simulation (mesurée par la mise en service) : l'instant du passage en mode actif.
        self._actif_depuis = dt_util.utcnow().isoformat() if self._b.mode == MODE_ACTIF else None
        self._reg = collecter_registres(self.hass)
        self._prop = proposer(self._reg)
        self._initial = flux_pur.valeurs_initiales(self._prop)
        return await self.async_step_presentation()

    # ------------------------------------------------------------ 1 ter. pages d'information (présentation, données, sécurité)
    async def async_step_presentation(self, user_input=None):
        """Ce que fait l'intégration (écran sans champ)."""
        if user_input is not None:
            return await self.async_step_besoins()
        return self._montrer("presentation", [])

    async def async_step_besoins(self, user_input=None):
        """Ce que vous voulez : le type de chauffage (il règle l'émetteur, la chaudière et le gaz) et le pilotage des volets."""
        champs = flux_pur.f_besoins()
        if user_input is None:
            return self._montrer("besoins", champs)
        if self._type not in (None, user_input["type_chauffage"]):
            self._saisies.pop(("pieces_trouvees", None), None)      # autre chauffage, autres pièces proposées
        self._type = user_input["type_chauffage"]
        self._volets_pilotes = bool(user_input.get("volets_pilotes"))
        self._b.type_chauffage = self._type
        self._b.sections["emetteur"] = flux_pur.EMETTEUR_DU_TYPE.get(self._type, flux_pur.EMETTEUR_SANS_EAU)
        if self._sans_eau:
            # Aucune chaudière commandée, aucune tête réelle (une tête virtuelle par relais ou par unité).
            self._b.sections["chaudiere"] = {"commande": "aucune"}
            self._b.sections.pop("tetes", None)
            if self._pac:
                self._b.sections["tetes"] = dict(flux_pur.TETES_PAC)
            self._reglages = None
        else:
            self._b.sections.pop("chaudiere", None)
            if self._b.sections.get("tetes") == flux_pur.TETES_PAC:      # retour en arrière depuis une pompe à chaleur
                self._b.sections.pop("tetes")
        # Les pièces proposées dépendent du type : des têtes à eau, ou seulement un thermomètre par pièce.
        self._prop = proposer(self._reg, self._sans_eau)
        self._initial = flux_pur.valeurs_initiales(self._prop)
        return await self.async_step_prerequis()

    def _volets_detectes(self):
        return bool(self._prop.get("volets"))

    async def async_step_prerequis(self, user_input=None):
        """Ce qu'il vous faut, selon les choix de l'écran précédent (écran sans champ)."""
        if user_input is not None:
            return await self.async_step_securite()
        texte = textes_info.prerequis(self._type, self._volets_pilotes, self._volets_detectes())
        return self._montrer("prerequis", flux_pur.f_prerequis(), placeholders={"prerequis": texte, "schema": schemas.image(schemas.nom_prerequis(self._type, self._volets_pilotes))})

    async def async_step_securite(self, user_input=None):
        """Consignes de sécurité à lire : la case à cocher est obligatoire ; la date d'acceptation est gardée."""
        champs = flux_pur.f_securite()
        pl = {"securite": textes_info.securite(False, self._type)}
        if user_input is None:
            return self._montrer("securite", champs, placeholders=pl)
        if not user_input.get(flux_pur.CHAMP_SECURITE):
            return self._montrer("securite", champs, {flux_pur.CHAMP_SECURITE: "securite_non_cochee"}, pl)
        self._securite_acceptee_le = dt_util.utcnow().isoformat()
        return await self._apres_bienvenue()

    async def async_step_donnees(self, user_input=None):
        """Ce qui sera demandé, et pourquoi (écran sans champ) ; les lignes suivent le type de chauffage."""
        if user_input is not None:
            return await self._apres_donnees()
        return self._montrer("donnees", [], placeholders={"donnees": textes_info.donnees(self._type)})

    async def _apres_donnees(self):
        """Eau : la chaudière puis les têtes. Électrique et pompe à chaleur : ni l'une ni les autres, on passe à la météo."""
        if self._sans_eau:
            return await self.async_step_meteo()
        return await self.async_step_chaudiere()

    # ------------------------------------------------------------ 1 bis. mémoire d'une installation précédente
    async def _apres_bienvenue(self):
        """Une mémoire laissée par une installation précédente est proposée (reprise ou nouveau départ) avant la suite."""
        if not self._async_current_entries():
            self._memoire_apercu = await Memoire(self.hass).async_apercu()
            if self._memoire_apercu is not None:
                return await self.async_step_memoire_trouvee()
        return await self.async_step_donnees()

    async def async_step_memoire_trouvee(self, user_input=None):
        apercu = self._memoire_apercu or {}
        instant = dt_util.parse_datetime(apercu.get("enregistre_le") or "")
        reprise = ("\n\n" + flux_pur.PHRASE_REPRISE_PYSCRIPT) if _pyscript_present(self.hass) else ""
        pl = {"date": flux_pur.date_lisible(dt_util.as_local(instant) if instant else None),
              "pieces": flux_pur.texte_pieces_memoire(apercu.get("pieces")), "reprise": reprise}
        champs = flux_pur.f_memoire_trouvee()
        if user_input is None:
            return self._montrer("memoire_trouvee", champs, placeholders=pl)
        if user_input.get("choix") == flux_pur.CHOIX_MEMOIRE_ZERO:
            try:
                await Memoire(self.hass).async_repartir_de_zero()
            except ArchivageImpossible:      # rien n'est retiré sans archive
                return self._montrer("memoire_trouvee", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)),
                                     {"choix": "archivage_impossible"}, pl)
            self._memoire_retiree = True
        return await self.async_step_donnees()

    # ------------------------------------------------------------ 3. chaudière
    async def async_step_chaudiere(self, user_input=None):
        relais = self._initial.get("relais")
        ieee = decouverte.ieee_zha(relais, self._reg) if relais else None
        champs = flux_pur.f_chaudiere(self._prop, {"relais": relais, "marche": self._initial.get("marche")}, ieee)
        if user_input is None:
            return self._montrer("chaudiere", champs)
        choisi = flux_pur.nettoyer(user_input).get("relais")
        ieee_choisi = decouverte.ieee_zha(choisi, self._reg) if choisi else None
        sec = flux_pur.section_chaudiere(user_input, None, ieee_choisi)
        self._b.sections["chaudiere"] = sec
        err = flux_pur.erreurs_etape(self._b.brut_provisoire(), "chaudiere")
        if err:
            return self._montrer("chaudiere", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err)
        return await self.async_step_tetes()

    # ------------------------------------------------------------ 4. têtes
    async def async_step_tetes(self, user_input=None):
        # Valeurs proposées par la détection (rôle, confirmation, bornes) ; la personne ne fait que les valider.
        self._reglages = flux_pur.reglages_proposes(self._b.sections.get("emetteur", "plancher"),
                                                    self._prop.get("pieces"), self._reg)
        commun = self._reglages["commun"]
        champs = flux_pur.f_tetes(flux_pur.valeurs_tetes(commun), commun["decalage"])
        pl = {"constat": flux_pur.constat_tetes(commun)}
        if user_input is None:
            return self._montrer("tetes", champs, placeholders=pl)
        self._b.sections["tetes"] = flux_pur.section_tetes(user_input)
        err = flux_pur.erreurs_etape(self._b.brut_provisoire(), "tetes")
        if err:
            return self._montrer("tetes", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err, pl)
        return await self.async_step_meteo()

    # ------------------------------------------------------------ 5. météo (le calendrier vient après les zones)
    async def async_step_meteo(self, user_input=None):
        valeurs = {"previsions": self._initial.get("previsions"), "nebulosite": self._initial.get("nebulosite")}
        champs = flux_pur.f_meteo(self._prop, valeurs)
        recommandee = valeurs["previsions"] in (self._prop.get("meteo_france") or [])
        pl = {"conseil": "\n\n**Météo-France trouvée** : elle est choisie pour les prévisions (recommandé en France : "
                         "prévisions à l'heure)." if recommandee else ""}
        if user_input is None:
            return self._montrer("meteo", champs, placeholders=pl)
        meteo, ext = flux_pur.sections_meteo(user_input)
        self._b.sections["meteo"] = meteo
        self._b.sections["exterieur"] = ext
        err = flux_pur.erreurs_etape(self._b.brut_provisoire(), "calendrier_meteo")
        if err:
            return self._montrer("meteo", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err, pl)
        return await self.async_step_consignes()

    # ------------------------------------------------------------ 6. consignes
    async def async_step_consignes(self, user_input=None):
        if user_input is None:
            return self._montrer("consignes", flux_pur.f_consignes())
        s = flux_pur.aplatir(user_input)
        for nom in self._b.consignes:
            if s.get(nom) is not None:
                self._b.consignes[nom] = float(s[nom])
        return await self.async_step_pieces_trouvees()

    # ------------------------------------------------------------ 7. pièces trouvées
    async def async_step_pieces_trouvees(self, user_input=None):
        champs = flux_pur.f_pieces_trouvees(self._prop)
        aide = {"incompletes": flux_pur.incompletes_texte(self._prop)}
        if not champs[0]["options"]:
            return await self._apres_pieces()
        if user_input is None:
            return self._montrer("pieces_trouvees", champs, placeholders=aide)
        choisies = user_input.get("pieces") or []
        self._file_base = [copy.deepcopy(p) for p in self._prop["pieces"] if p["cle"] in choisies]
        # Zones de HA avec des têtes mais sans thermomètre : proposées après le constat (sans pièce, rien à rattacher).
        self._zones_orphelines = flux_pur.zones_sans_thermometre(self._prop) if self._file_base else []
        self._rattaches = {}
        self._j = 0
        self._appliquer_rattachements()
        self._i = 0
        self._b.pieces = {}
        if not self._file:
            return await self._piece_suivante()
        if self._sans_eau:               # aucune tête à constater : on passe aux pièces
            self._j = 0
            return await self._zone_suivante()
        return await self.async_step_constat()

    # ------------------------------------------------------------ 7 bis. ce que l'intégration a trouvé
    async def async_step_constat(self, user_input=None):
        if user_input is not None:
            self._j = 0
            return await self._zone_suivante()
        entrees = [(p["nom"], flux_pur.saisie_piece_proposee(p)) for p in self._file]
        texte = await texte_constat(self.hass, self._reg, entrees, self._b.sections.get("emetteur", "plancher"))
        return self._montrer("constat", flux_pur.f_constat(), placeholders={"constat": texte})

    async def _zone_suivante(self):
        """Écran de rattachement de la zone sans thermomètre suivante, puis les pièces."""
        if self._j < len(self._zones_orphelines):
            return await self.async_step_tete_sans_thermometre()
        return await self._piece_suivante()

    async def async_step_tete_sans_thermometre(self, user_input=None):
        """Une zone de HA a des têtes mais pas de thermomètre : à quelle pièce trouvée appartiennent-elles ?"""
        zone = self._zones_orphelines[self._j]
        champs = flux_pur.f_tete_sans_thermometre([(p["cle"], p.get("zone_ha") or p["nom"]) for p in self._file_base])
        pl = {"question": flux_pur.question_tetes_sans_thermometre(zone), "tetes": flux_pur.noms_tetes_zone(zone)}
        if user_input is None:
            return self._montrer("tete_sans_thermometre", champs, placeholders=pl)
        self._rattaches[self._j] = user_input["piece"]
        self._appliquer_rattachements()
        self._j += 1
        return await self._zone_suivante()

    async def _piece_suivante(self):
        if self._i >= len(self._file):
            return await self._apres_pieces()
        return await getattr(self, "async_step_" + self._etape_piece)()

    @property
    def _etape_piece(self):
        return "piece_pac" if self._pac else "piece_electrique" if self._electrique else "piece"

    # ------------------------------------------------------------ 8. pièce n / N (avec ses fenêtres)
    async def async_step_piece(self, user_input=None):
        return await self._corps_piece(user_input)

    async def async_step_piece_electrique(self, user_input=None):
        """Même écran que `piece` pour des radiateurs électriques : ses textes ne parlent pas de têtes."""
        return await self._corps_piece(user_input)

    async def async_step_piece_pac(self, user_input=None):
        """Même écran que `piece` pour une pompe à chaleur : les unités de la pièce à la place des têtes."""
        return await self._corps_piece(user_input)

    async def _corps_piece(self, user_input=None):
        etape = self._etape_piece
        proposee = self._file[self._i]
        # Les pièces déjà vues qui suivent celle-ci ne sont pas proposées (un seul sens possible) : la page le dit.
        suivantes = flux_pur.pieces_qui_suivent(proposee["cle"], self._b.pieces)
        exclues = [c for c, _n in suivantes] + [proposee["cle"]]
        autres = [(p["cle"], p["nom"]) for p in self._file if p["cle"] not in exclues]
        proposees = flux_pur.saisie_piece_proposee(proposee)
        unites = None
        if self._pac:                    # les unités rangées dans la même pièce de Home Assistant sont déjà choisies
            unites = pac.unites_possibles(self._reg)
            proposees["unites"] = pac.unites_proposees(self._reg, proposee.get("zone_ha_id"), self._b.pieces, proposee["cle"])
        champs = flux_pur.f_piece(self._prop, proposees, autres,
                                  volets=self._volets_pilotes or self._volets_detectes(), electrique=self._electrique, unites=unites)
        pl = {"numero": str(self._i + 1), "total": str(len(self._file)), "zone_ha": proposee.get("zone_ha") or "",
              "suivie_par": flux_pur.texte_suivie_par(suivantes), "fenetres_nb": "",
              "trouve": flux_pur.texte_trouve(self._electrique, self._pac)}
        if user_input is None:
            return self._montrer(etape, champs, placeholders=pl)
        plat, detectee, err = flux_pur.saisie_resolue(user_input, self._reg, None, self._sans_eau)
        if self._electrique:
            err.update(flux_pur.erreurs_relais(plat.get("relais"), self._b.pieces, proposee["cle"]))
        if self._pac:
            err.update(flux_pur.erreurs_unites(plat.get("unites"), self._b.pieces, proposee["cle"], self._reg))
        err.update(flux_pur.erreurs_humidite(plat))
        if err:
            return self._montrer(etape, flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err, pl)
        _fenetres, err_f = flux_pur.fenetres_depuis_saisie(plat.get("fenetres"))
        if err_f:
            return self._montrer(etape, flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)),
                                 {"fenetres": err_f}, pl)
        role_commun = flux_pur.role_effectif({}, self._b.sections.get("tetes"))
        role = flux_pur.role_piece(self._reglages, proposee["cle"], role_commun)
        associees = {}
        for e in plat.get("tetes") or []:
            associees[e] = decouverte.entites_associees(e, self._reg)
        piece = flux_pur.piece_depuis_saisie(plat, role, proposee["cle"], detectee, None, associees)
        if role != role_commun:
            piece["role_tetes"] = role
        if self._electrique:             # une tête virtuelle par relais (voir `climate.py`)
            piece = radiateurs_electriques.piece_electrique(piece, plat.get("relais"), proposee["cle"], piece.get("nom"))
        elif self._pac:                  # une tête virtuelle par unité
            piece = pac.piece_pac(piece, plat.get("unites"), proposee["cle"], piece.get("nom"), plat.get("contacts"))
        prevues = [p["cle"] for p in self._file]
        brut = self._b.brut_provisoire(piece, prevues)
        err = flux_pur.erreurs_vers_appareils(flux_pur.erreurs_etape(brut, "piece", proposee["cle"]))
        err.update(flux_pur.erreurs_fenetres(brut, proposee["cle"]))
        for champ_, message in flux_pur.erreur_suivi_reciproque(proposee["cle"], piece.get("ouverte_sur"), self._b.pieces).items():
            err.setdefault(champ_, message)
        if err:
            return self._montrer(etape, flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err, pl)
        self._b.pieces[proposee["cle"]] = piece
        self._i += 1
        return await self._piece_suivante()

    # ------------------------------------------------------------ 9. zones de programmation
    async def _apres_pieces(self):
        if not self._b.pieces:
            self._b.zones = [{"nom": self.traduire("Toute la maison"), "code": flux_pur.CODE_ZONE_DEFAUT, "pieces": []}]
            return await self.async_step_calendrier_choix()
        if self._pac and len(self._unites_choisies()) > 1:
            return await self.async_step_pac_groupes()
        return await self.async_step_zones_choix()

    # ------------------------------------------------------------ 8 bis. pompe à chaleur : groupes extérieurs
    def _unites_choisies(self):
        """[(unité, nom d'usage)] des pièces déjà saisies."""
        return [(u, pac.nom_unite(p.get("nom") or c, i)) for c, p in self._b.pieces.items()
                for i, u in enumerate(pac.unites_de_piece(p), start=1)]

    async def async_step_pac_groupes(self, user_input=None):
        """Un seul groupe extérieur (cas ordinaire), ou plusieurs ?"""
        if user_input is None:
            return self._montrer("pac_groupes", flux_pur.f_pac_groupes())
        if user_input.get("plusieurs_groupes"):
            return await self.async_step_pac_regroupement()
        self._pac_groupes = {}
        return await self.async_step_zones_choix()

    async def async_step_pac_regroupement(self, user_input=None):
        champs = flux_pur.f_pac_regroupement(self._unites_choisies())
        if user_input is None:
            return self._montrer("pac_regroupement", champs)
        err = pac.erreurs_groupes(user_input)
        if err:
            return self._montrer("pac_regroupement", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err)
        self._pac_groupes = {g: list(user_input["groupe_" + g]) for g in pac.GROUPES_CHOIX if user_input.get("groupe_" + g)}
        return await self.async_step_zones_choix()

    async def async_step_zones_choix(self, user_input=None):
        if user_input is None:
            return self._montrer("zones_choix", flux_pur.f_zones_choix())
        pieces = [(c, p["nom"]) for c, p in self._b.pieces.items()]
        if user_input["mode"] == "personnalise":
            self._b.zones = []
            return await self.async_step_zone()
        self._b.zones = [dict(z, nom=self.traduire(z["nom"])) if user_input["mode"] == "toutes" else z
                         for z in flux_pur.zones_automatiques(user_input["mode"], pieces)]
        return await self.async_step_calendrier_choix()

    def _pieces_libres(self):
        affectees = []
        for z in self._b.zones:
            affectees += z["pieces"]
        return [(c, p["nom"]) for c, p in self._b.pieces.items() if c not in affectees]

    def _zone_saisie(self, saisie):
        libres = [c for c, _n in self._pieces_libres()]
        return {"nom": saisie["nom"].strip(), "pieces": [c for c in saisie.get("pieces") or [] if c in libres]}

    async def async_step_zone(self, user_input=None):
        """Zone sur mesure, 1re moitié : son nom et ses pièces."""
        libres = self._pieces_libres()
        champs = flux_pur.f_zone_nom(libres)
        pl = {"restantes": ", ".join([n for _c, n in libres])}
        if user_input is None:
            return self._montrer("zone", champs, placeholders=pl)
        s = flux_pur.nettoyer(user_input)
        err = {}
        if not s.get("nom"):
            err["nom"] = "nom_manquant"
        if not s.get("pieces"):
            err["pieces"] = "zone_sans_piece"
        if err:
            return self._montrer("zone", flux_pur.avec_valeurs(champs, s), err, pl)
        self._zone_nom = self._zone_saisie(s)
        return await self.async_step_zone_code()

    async def async_step_zone_code(self, user_input=None):
        """Zone sur mesure, 2e moitié : son repère calendrier (initiales du nom, modifiable)."""
        codes = [z["code"] for z in self._b.zones]
        champs = flux_pur.f_zone_code(flux_pur.initiales_zone(self._zone_nom["nom"], codes))
        pl = {"zone": self._zone_nom["nom"]}
        if user_input is None:
            return self._montrer("zone_code", champs, placeholders=pl)
        saisie = dict(flux_pur.nettoyer(user_input), nom=self._zone_nom["nom"], pieces=self._zone_nom["pieces"])
        err = flux_pur.valider_zone(saisie, codes)
        if err:
            return self._montrer("zone_code", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)),
                                 {"code": err["code"]} if "code" in err else None, pl)
        self._b.zones.append({"nom": self._zone_nom["nom"], "code": flux_pur.code_zone_effectif(saisie, codes),
                              "pieces": self._zone_nom["pieces"]})
        if self._pieces_libres():
            return await self.async_step_zone()
        return await self.async_step_calendrier_choix()

    # ------------------------------------------------------------ 10. calendrier : écran `calendrier_choix` (mixin)

    # ------------------------------------------------------------ 11. options
    async def async_step_options(self, user_input=None):
        humidite = False
        volets = False                   # une fenêtre avec un volet : l'option « volets » est proposée cochée
        for p in self._b.pieces.values():
            if p.get("humidite"):
                humidite = True
            for fenetre in p.get("fenetres") or []:
                if (fenetre or {}).get("volet"):
                    volets = True
        services = flux_pur.services_notification((self._reg or {}).get("services"))
        volets = volets or self._volets_pilotes
        champs = flux_pur.f_options(services, None, humidite, volets, self._sans_eau)
        if user_input is None:
            return self._montrer("options", champs)
        opt, notif = flux_pur.sections_options(user_input)
        if self._volets_pilotes:
            opt["volets"] = True          # piloter les volets suppose de les lire
        self._b.sections["options"] = opt
        self._b.sections["notifications"] = notif
        brut = self._b.brut()
        err = flux_pur.erreur_option_humidite(opt, self._b.pieces.values()) or flux_pur.erreurs_etape(brut, "options")
        base = flux_pur.erreurs_base(brut)
        if err or base:
            if base and not err:
                err = {"humidite": base[0]}
            return self._montrer("options", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err)
        if self._volets_pilotes and self._volets_declares():
            return await self.async_step_volets()
        return self._creer_entree()

    # ------------------------------------------------------------ 12. volets (fin de l'assistant, si leur pilotage est voulu)
    def _volets_declares(self):
        """Volets déclarés dans les fenêtres des pièces saisies : {entité: {piece, nom_piece, vitrages}}."""
        return volets_pur.volets_declares([(c, p.get("nom") or c, p) for c, p in self._b.pieces.items()])

    async def async_step_volets(self, user_input=None):
        """Réglage du pilotage des volets (même écran que dans Configurer). Le pilotage réel reste éteint."""
        declares = self._volets_declares()
        pieces = [(c, p.get("nom") or c) for c, p in self._b.pieces.items() if any(d["piece"] == c for d in declares.values())]
        libelles = flux_options_volets._libelles(self, declares)
        actuel = self._volets_reglages or {"actif": True, "volets": list(declares)}
        saisie = self._saisie_gardee("volets")
        if user_input is None and saisie:
            # Écran déjà rempli : les réglages reviennent, et un volet déclaré depuis est proposé en plus.
            actuel = flux_options_volets.reglages_depuis_saisie(saisie, declares, pieces, actuel)
            actuel["volets"] += [v for v in declares if v not in self._volets_montres]
        self._volets_montres = list(declares)
        champs = flux_options_volets.construire_schema(declares, libelles, pieces, actuel).schema
        erreurs = None
        if user_input is not None:
            reglages = flux_options_volets.reglages_depuis_saisie(user_input, declares, pieces, actuel)
            erreurs = flux_options_volets.erreurs_saisie(reglages)
            erreurs.update(flux_options_volets.erreurs_chaines(user_input, declares))
            if not erreurs:
                self._volets_reglages = reglages
                return self._creer_entree()
            champs = flux_options_volets.construire_schema(declares, libelles, pieces, reglages).schema
        retour = self._retour_possible("volets")
        schema = dict(champs)
        if retour:
            schema = dict([(vol.Optional("revenir", default=False), sel.BooleanSelector())] + list(schema.items()))
        return self.async_show_form(step_id="volets", data_schema=(SchemaRetour if retour else vol.Schema)(schema),
                                    errors=erreurs or {},
                                    description_placeholders={"schema": schemas.image("volets"), "texte": ""})

    def _creer_entree(self):
        data, options, sous = self._b.entree()
        if self._volets_reglages is not None:
            options[volets_ha.CLE_OPTIONS] = self._volets_reglages
        if self._pac:
            # Après un retour en arrière, une unité citée dans un groupe a pu être retirée de sa pièce.
            choisies = [u for u, _nom in self._unites_choisies()]
            groupes = {g: [u for u in unites if u in choisies] for g, unites in self._pac_groupes.items()}
            options[pac.CLE_OPTIONS] = {"groupes": {g: unites for g, unites in groupes.items() if unites}, "clim": {"active": False}}
        if getattr(self, "_securite_acceptee_le", None):
            data[flux_pur.CLE_SECURITE_ACCEPTEE] = self._securite_acceptee_le
        if getattr(self, "_actif_depuis", None):
            options["actif_depuis"] = self._actif_depuis
        return self.async_create_entry(title=self.traduire(TITRE), data=data, options=options, subentries=sous,
                                       description_placeholders={"schema": schemas.pour_etape(
                                           mise_en_service.OBSERVATION if self._b.mode == MODE_OBSERVATION
                                           else mise_en_service.SIMULATION)})


@activer_retour
class OptionsChauffage(_AdaptateurCalendrier, FluxCalendrierMixin, OptionsPresenceMixin, FormulaireMixin, OptionsFlow):
    """Options : menu de réglages, mode de marche, import de fiche ; mise en service et mémoire (lot 6)."""

    def __init__(self):
        self._reg = None
        self._prop = None
        self._import = None
        self._calendrier_entite = None

    # ---------------------------------------------------------------- interface du calendrier (mixin de saisie)
    async def _apres_calendrier(self):
        """Fin des écrans du calendrier : enregistre le calendrier choisi ou créé."""
        opts = self._opts()
        if self._calendrier_entite:
            cal = dict(opts.get("calendrier") or {})
            cal["entite"] = self._calendrier_entite
            opts["calendrier"] = cal
        return self.async_create_entry(data=opts)

    # ---------------------------------------------------------------- outils
    def _type_chauffage(self):
        """Seule la pompe à chaleur a des images propres dans ces écrans (celles de l'électrique sont choisies par leurs flux)."""
        return radiateurs_electriques.TYPE_PAC if pac.est_pac(self._opts()) else None

    def _opts(self):
        return copy.deepcopy(dict(self.config_entry.options))

    def _sous(self):
        return flux_pur.sous_entrees_liste(list(self.config_entry.subentries.values()))

    def _brut(self, opts):
        return config_modele.entree_vers_fiche({}, opts, self._sous())

    def _proposition(self):
        if self._prop is None:
            self._reg = collecter_registres(self.hass)
            self._prop = proposer(self._reg)
        return self._prop

    def _cles_pieces(self):
        res = []
        for s in self._sous():
            if s["subentry_type"] == config_modele.TYPE_PIECE:
                res.append((s["data"].get("cle"), s["data"].get("nom") or s["data"].get("cle")))
        return res

    async def _etape(self, step_id, champs, appliquer, user_input, etape, placeholders=None):
        if user_input is not None:
            opts = self._opts()
            err = appliquer(opts, user_input) or {}
            if not err:
                err = flux_pur.erreurs_etape(self._brut(opts), etape)
            if not err:
                return self.async_create_entry(data=opts)
            return self._montrer(step_id, flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err, placeholders)
        return self._montrer(step_id, champs, placeholders=placeholders)

    # ---------------------------------------------------------------- menu
    async def async_step_init(self, user_input=None):
        self._calendrier_entite = (self._opts().get("calendrier") or {}).get("entite")      # proposé au choix « existant »
        opts = self._opts()
        essai = "essai_tetes"
        if radiateurs_electriques.sans_eau(opts):
            entrees = ["meteo", "calendrier"]          # radiateurs électriques et pompe à chaleur : ni chaudière ni têtes à régler
            essai = "essai_pac" if pac.est_pac(opts) else "essai_radiateurs"
            if pac.est_pac(opts) and len(self._unites()) > 1:
                entrees.append("pac_groupes")
        else:
            entrees = ["constat", "chaudiere", "tetes", "meteo", "calendrier"]
        entrees += ["options", "volets"] + self._entrees_presence() + ["avance", "mode", "mise_en_service", essai, "memoire", "importer_fiche"]
        return self._montrer_menu("init", entrees)

    # ---------------------------------------------------------------- ce que l'intégration a trouvé
    async def async_step_constat(self, user_input=None):
        if user_input is not None:
            return self.async_abort(reason="constat_fait")
        self._proposition()
        entrees = []
        for s in self._sous():
            if s["subentry_type"] == config_modele.TYPE_PIECE:
                entrees.append((s["data"].get("nom") or s["data"].get("cle"), flux_pur.saisie_piece(s["data"], None, self._reg)))
        texte = await texte_constat(self.hass, self._reg, entrees, self._opts().get("emetteur", "plancher"))
        return self._montrer("constat", flux_pur.f_constat(), placeholders={"constat": texte})

    # ---------------------------------------------------------------- chaudière
    async def async_step_chaudiere(self, user_input=None):
        opts = self._opts()
        sec = opts.get("chaudiere") or {}
        prop = self._proposition()
        ieee = decouverte.ieee_zha(sec.get("relais"), self._reg) if sec.get("relais") else None
        pieces = {s["data"].get("cle"): s["data"] for s in self._sous() if s["subentry_type"] == config_modele.TYPE_PIECE}
        champs = flux_pur.f_chaudiere(prop, flux_pur.saisie_chaudiere(sec), ieee, self._cles_pieces(),
                                      config_modele.piece_securite_par_defaut(pieces))

        def appliquer(o, saisie):
            choisi = flux_pur.nettoyer(saisie).get("relais")
            ieee_c = decouverte.ieee_zha(choisi, self._reg) if choisi else None
            o["chaudiere"] = flux_pur.section_chaudiere(saisie, sec, ieee_c)
        return await self._etape("chaudiere", champs, appliquer, user_input, "chaudiere")

    # ---------------------------------------------------------------- têtes
    async def async_step_tetes(self, user_input=None):
        opts = self._opts()
        sec = opts.get("tetes") or {}
        pieces = {s["data"].get("cle"): s["data"] for s in self._sous() if s["subentry_type"] == config_modele.TYPE_PIECE}
        a_decalage = decalage_tetes.tetes_a_decalage(opts, pieces)
        champs = flux_pur.f_tetes(sec, apprendre=decalage_tetes.case_cochee(opts, a_decalage) if a_decalage else None)
        pl = {"constat": "Réglages actuels des têtes : ne les changez que si une tête réagit mal."}

        def appliquer(o, saisie):
            o["tetes"] = flux_pur.section_tetes(saisie)
            choix = flux_pur.aplatir(saisie).get("apprendre_decalage")
            if isinstance(choix, bool):
                o[decalage_tetes.CLE_OPTION] = {"actif": choix}
        return await self._etape("tetes", champs, appliquer, user_input, "tetes", pl)

    # ---------------------------------------------------------------- pompe à chaleur : groupes extérieurs
    def _unites(self):
        return [(u.entite, u.nom) for u in pac_ha.unites_de_entree(self.config_entry)]

    def _enregistrer_groupes(self, groupes):
        opts = self._opts()
        opts[pac.CLE_OPTIONS] = dict(pac.reglages(opts), groupes=groupes)
        return self.async_create_entry(data=opts)

    async def async_step_pac_groupes(self, user_input=None):
        if user_input is None:
            return self._montrer("pac_groupes", flux_pur.f_pac_groupes(pac.groupes_saisis(self._opts())))
        if user_input.get("plusieurs_groupes"):
            return await self.async_step_pac_regroupement()
        return self._enregistrer_groupes({})

    async def async_step_pac_regroupement(self, user_input=None):
        champs = flux_pur.f_pac_regroupement(self._unites(), pac.groupes_saisis(self._opts()))
        if user_input is None:
            return self._montrer("pac_regroupement", champs)
        err = pac.erreurs_groupes(user_input)
        if err:
            return self._montrer("pac_regroupement", flux_pur.avec_valeurs(champs, flux_pur.nettoyer(user_input)), err)
        return self._enregistrer_groupes({g: list(user_input["groupe_" + g]) for g in pac.GROUPES_CHOIX if user_input.get("groupe_" + g)})

    # ---------------------------------------------------------------- météo
    async def async_step_meteo(self, user_input=None):
        opts = self._opts()
        champs = flux_pur.f_meteo(self._proposition(), flux_pur.saisie_meteo(opts))

        def appliquer(o, saisie):
            meteo, ext = flux_pur.sections_meteo(saisie, o)
            o["meteo"] = meteo
            if ext:
                o["exterieur"] = ext
            else:
                o.pop("exterieur", None)
        return await self._etape("meteo", champs, appliquer, user_input, "calendrier_meteo")

    # ---------------------------------------------------------------- calendrier à lire
    async def async_step_calendrier(self, user_input=None):
        """« Calendrier à lire » : les deux mêmes choix que l'assistant (créer un calendrier vide, ou en lire un existant)."""
        return await self.async_step_calendrier_choix()

    # ---------------------------------------------------------------- options et notifications
    async def async_step_options(self, user_input=None):
        opts = self._opts()
        self._proposition()
        services = flux_pur.services_notification(self._reg.get("services"))
        courantes = flux_pur.saisie_options(opts.get("options"), opts.get("notifications"))
        for s in courantes["notifications"]:
            if s not in services:
                services.append(s)
        champs = flux_pur.f_options(services, courantes, electrique=radiateurs_electriques.sans_eau(opts))

        def appliquer(o, saisie):
            o["options"], o["notifications"] = flux_pur.sections_options(saisie, o.get("options"))
            return flux_pur.erreur_option_humidite(o["options"], [s["data"] for s in self._sous()
                                                                  if s["subentry_type"] == config_modele.TYPE_PIECE])
        return await self._etape("options", champs, appliquer, user_input, "options")

    # ---------------------------------------------------------------- réglages avancés
    async def async_step_avance(self, user_input=None):
        opts = self._opts()
        champs = flux_pur.f_avance(opts.get("reglages"), opts.get("emetteur", "plancher"))

        def appliquer(o, saisie):
            reg, err = flux_pur.section_reglages(saisie)
            if err:
                return err
            o["reglages"] = reg
        return await self._etape("avance", champs, appliquer, user_input, "avance")

    # ---------------------------------------------------------------- mode de marche
    async def async_step_mode(self, user_input=None):
        opts = self._opts()
        actif = opts.get(CLE_MODE, MODE_OBSERVATION) == MODE_ACTIF
        champs = flux_pur.f_mode(actif)
        frise = {"schema": schemas.pour_etape(mise_en_service.OBSERVATION if not actif else mise_en_service.SIMULATION)}
        if user_input is None:
            return self._montrer("mode", champs, placeholders=frise)
        deja_actif = opts.get(CLE_MODE) == MODE_ACTIF
        opts[CLE_MODE] = MODE_ACTIF if user_input.get("actif") else MODE_OBSERVATION
        # La simulation se mesure depuis le passage en actif ; elle s'efface au retour en observation.
        if opts[CLE_MODE] == MODE_ACTIF and not deja_actif:
            opts["actif_depuis"] = dt_util.utcnow().isoformat()
        elif opts[CLE_MODE] != MODE_ACTIF:
            opts.pop("actif_depuis", None)
        return self.async_create_entry(data=opts)

    # ---------------------------------------------------------------- pilotage des volets
    async def async_step_volets(self, user_input=None):
        return await self._deleguer("volets", user_input, ".flux_options_volets")

    # ---------------------------------------------------------------- mise en service et mémoire (lot 6)
    async def _deleguer(self, nom, user_input, module_nom=".flux_options_memoire"):
        try:
            module = await self.hass.async_add_import_executor_job(
                importlib.import_module, module_nom, __package__)
        except ImportError:
            return self.async_abort(reason="bientot_disponible")
        return await getattr(module, "etape_" + nom)(self, user_input)

    async def async_step_mise_en_service(self, user_input=None):
        return await self._deleguer("mise_en_service", user_input)

    async def async_step_mise_en_service_electrique(self, user_input=None):
        """Même écran que `mise_en_service` pour des radiateurs électriques (textes sans têtes ni chaudière)."""
        return await self._deleguer("mise_en_service", user_input)

    async def async_step_mise_en_service_pac(self, user_input=None):
        """Même écran que `mise_en_service` pour une pompe à chaleur."""
        return await self._deleguer("mise_en_service", user_input)

    # ---------------------------------------------------------------- essai des têtes (lot 8)
    async def async_step_essai_tetes(self, user_input=None):
        return await self._deleguer("essai_tetes", user_input, ".flux_essai_tetes")

    async def async_step_essai_tetes_en_cours(self, user_input=None):
        return await self._deleguer("essai_tetes_en_cours", user_input, ".flux_essai_tetes")

    async def async_step_essai_tetes_rapport(self, user_input=None):
        return await self._deleguer("essai_tetes_rapport", user_input, ".flux_essai_tetes")

    # Mêmes écrans pour des radiateurs électriques : leurs textes parlent de radiateurs, pas de têtes.
    async def async_step_essai_radiateurs(self, user_input=None):
        return await self._deleguer("essai_tetes", user_input, ".flux_essai_tetes")

    async def async_step_essai_radiateurs_en_cours(self, user_input=None):
        return await self._deleguer("essai_tetes_en_cours", user_input, ".flux_essai_tetes")

    async def async_step_essai_radiateurs_rapport(self, user_input=None):
        return await self._deleguer("essai_tetes_rapport", user_input, ".flux_essai_tetes")

    # Mêmes écrans pour une pompe à chaleur : essai court du chauffage de chaque unité.
    async def async_step_essai_pac(self, user_input=None):
        return await self._deleguer("essai_tetes", user_input, ".flux_essai_tetes")

    async def async_step_essai_pac_en_cours(self, user_input=None):
        return await self._deleguer("essai_tetes_en_cours", user_input, ".flux_essai_tetes")

    async def async_step_essai_pac_rapport(self, user_input=None):
        return await self._deleguer("essai_tetes_rapport", user_input, ".flux_essai_tetes")

    @callback
    def async_remove(self):
        """Écran quitté : l'essai des têtes en cours rend aux têtes leur état d'avant."""
        if getattr(self, "_essai_tetes", None) is not None:
            from . import flux_essai_tetes
            flux_essai_tetes.abandonner(self)

    async def async_step_memoire(self, user_input=None):
        return await self._deleguer("memoire", user_input)

    # ---------------------------------------------------------------- import d'une fiche
    async def async_step_importer_fiche(self, user_input=None):
        champs = flux_pur.f_import()
        if user_input is None:
            return self._montrer("importer_fiche", champs)
        brut, message = await self.hass.async_add_executor_job(
            lire_fichier_importe, (self.hass, user_input["fichier"]))
        if brut is None:
            return self._montrer("importer_fiche", champs, {"fichier": "fichier_illisible"}, {"detail": message})
        nb_pieces, nb_zones, erreurs = flux_pur.apercu_import(brut)
        if erreurs:
            return self._montrer("importer_fiche", champs, {"fichier": "fiche_invalide"},
                                 {"erreurs": "\n\n**À corriger dans le fichier :**\n- " + "\n- ".join(erreurs[:8])})
        self._import = brut
        return await self.async_step_importer_confirmer()

    async def async_step_importer_confirmer(self, user_input=None):
        nb_pieces, nb_zones, _e = flux_pur.apercu_import(self._import)
        pl = {"pieces": str(nb_pieces), "zones": str(nb_zones)}
        if user_input is None:
            return self._montrer("importer_confirmer", flux_pur.f_confirmer(), placeholders=pl)
        if not user_input.get("confirmer"):
            return self.async_abort(reason="import_annule")
        from homeassistant.config_entries import ConfigSubentry
        from types import MappingProxyType
        _data, nouvelles, sous = config_modele.fiche_vers_entree(self._import)
        opts = self._opts()
        for section in config_modele.SECTIONS_OPTIONS:
            opts.pop(section, None)
        opts.update(nouvelles)
        entree = self.config_entry
        for sid in list(entree.subentries):
            self.hass.config_entries.async_remove_subentry(entree, sid)
        for s in sous:
            self.hass.config_entries.async_add_subentry(entree, ConfigSubentry(
                data=MappingProxyType(s["data"]), subentry_type=s["subentry_type"], title=s["title"],
                unique_id=s["unique_id"]))
        return self.async_create_entry(data=opts)
