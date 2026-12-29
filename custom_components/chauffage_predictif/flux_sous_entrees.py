"""Sous-entrées « pièce » et « zone » : ajout depuis la page de l'intégration et reconfiguration."""
import copy

from homeassistant.config_entries import ConfigSubentryFlow, SubentryFlowResult

from . import config_modele, decouverte, flux_pur, pac, radiateurs_electriques, reglages, schemas
from . import capacites
from .flux_outils import FormulaireMixin, collecter_registres, proposer, texte_constat


class _Base(FormulaireMixin, ConfigSubentryFlow):
    def _options(self):
        return copy.deepcopy(dict(self._get_entry().options))

    def _sous(self):
        return flux_pur.sous_entrees_liste(list(self._get_entry().subentries.values()))

    def _zones(self):
        res = []
        for s in self._sous():
            if s["subentry_type"] == config_modele.TYPE_ZONE:
                res.append({"code": s["data"].get("code"), "nom": s["data"].get("nom") or s["data"].get("code"),
                            "pieces": list(s["data"].get("pieces") or [])})
        return res

    def _pieces(self):
        res = {}
        for s in self._sous():
            if s["subentry_type"] == config_modele.TYPE_PIECE:
                res[s["data"].get("cle")] = s["data"]
        return res


class FluxPiece(_Base):
    """Ajout ou reconfiguration d'une pièce (écrans 8 et 9 de l'assistant, plus le détail des têtes)."""

    # « user » est ici le choix de la pièce à ajouter (et non la bienvenue de l'assistant).
    SCHEMAS_ECRAN = dict(schemas.SCHEMA_ECRAN, user="decouverte")

    def __init__(self):
        self._reg = None
        self._prop = flux_pur.proposition_vide()
        self._cle = None
        self._proposee = None
        self._existant = None
        self._piece = None
        self._zone = None
        self._tete_i = 0

    @property
    def _electrique(self):
        return radiateurs_electriques.est_electrique(self._options())

    @property
    def _pac(self):
        return pac.est_pac(self._options())

    @property
    def _sans_eau(self):
        return radiateurs_electriques.sans_eau(self._options())

    def _type_chauffage(self):
        return radiateurs_electriques.type_chauffage(self._options())

    def _charger_registres(self):
        if self._reg is None:
            self._reg = collecter_registres(self.hass)
            self._prop = proposer(self._reg, self._sans_eau)

    # ---------------------------------------------------------------- ajout
    async def async_step_user(self, user_input=None) -> SubentryFlowResult:
        self._charger_registres()
        champs = flux_pur.f_choix_piece(self._prop, list(self._pieces()))
        if len(champs[0]["options"]) == 1:             # rien de proposé : saisie directe
            return await self._aller_piece()
        if user_input is None:
            return self._montrer("user", champs)
        choix = user_input["choix"]
        for p in self._prop["pieces"]:
            if p["cle"] == choix:
                self._proposee = p
        if self._proposee is not None and not self._sans_eau:
            return await self.async_step_constat()
        return await self._aller_piece()

    # ---------------------------------------------------------------- reconfiguration
    async def async_step_reconfigure(self, user_input=None) -> SubentryFlowResult:
        self._charger_registres()
        sous = self._get_reconfigure_subentry()
        self._existant = copy.deepcopy(dict(sous.data))
        self._cle = self._existant.get("cle") or sous.unique_id
        if self._sans_eau:               # aucune tête à constater : on passe à la pièce
            return await self._aller_piece()
        return await self.async_step_constat()

    # ---------------------------------------------------------------- ce que l'intégration a trouvé
    async def async_step_constat(self, user_input=None):
        if user_input is not None:
            return await self._aller_piece()
        if self._existant is not None:
            saisie = flux_pur.saisie_piece(self._existant, None, self._reg)
            nom = self._existant.get("nom") or self._cle
        else:
            saisie = flux_pur.saisie_piece_proposee(self._proposee)
            nom = self._proposee["nom"]
        emetteur = self._options().get("emetteur", "plancher")
        texte = await texte_constat(self.hass, self._reg, [(nom, saisie)], emetteur)
        return self._montrer("constat", flux_pur.f_constat(), placeholders={"constat": texte})

    def _zone_courante(self):
        for z in self._zones():
            if self._cle in z["pieces"]:
                return z["code"]
        return None

    # ---------------------------------------------------------------- pièce
    async def _aller_piece(self):
        """Écran de la pièce : version « pompe à chaleur », « radiateurs électriques » (sans mot sur les têtes) ou eau."""
        if self._pac:
            return await self.async_step_piece_pac()
        if self._electrique:
            return await self.async_step_piece_electrique()
        return await self.async_step_piece()

    async def async_step_piece(self, user_input=None):
        return await self._corps_piece(user_input)

    async def async_step_piece_electrique(self, user_input=None):
        """Même écran que `piece` pour des radiateurs électriques : ses textes ne parlent pas de têtes."""
        return await self._corps_piece(user_input)

    async def async_step_piece_pac(self, user_input=None):
        """Même écran que `piece` pour une pompe à chaleur : les unités de la pièce à la place des têtes."""
        return await self._corps_piece(user_input)

    async def _corps_piece(self, user_input=None):
        etape = "piece_pac" if self._pac else "piece_electrique" if self._electrique else "piece"
        options = self._options()
        zones = [(z["code"], "%s (%s)" % (z["nom"], z["code"])) for z in self._zones()]
        # Les pièces qui suivent déjà celle-ci ne sont pas proposées (un seul sens possible) : la page le dit.
        cle_courante = self._cle or (self._proposee or {}).get("cle")
        suivantes = flux_pur.pieces_qui_suivent(cle_courante, self._pieces())
        exclues = [c for c, _n in suivantes] + [cle_courante]
        autres = [(c, p.get("nom") or c) for c, p in self._pieces().items() if c not in exclues]
        if self._existant is not None:
            valeurs = flux_pur.saisie_piece(self._existant, self._zone_courante(), self._reg)
        elif self._proposee is not None:
            valeurs = flux_pur.saisie_piece_proposee(self._proposee)
        else:
            valeurs = {}
        if len(zones) == 1 and not valeurs.get("zone"):
            valeurs["zone"] = zones[0][0]
        # Champ « volet » proposé si l'option est active OU si une fenêtre en a déjà un : sinon la valeur existante
        # serait refusée à l'enregistrement (« Field volet is not allowed »).
        a_volet = any((w or {}).get("volet") for w in (valeurs or {}).get("fenetres") or [])
        electrique, est_pac, unites = self._electrique, self._pac, None
        if est_pac:
            unites = pac.unites_possibles(self._reg)
            if self._proposee is not None:
                valeurs["unites"] = pac.unites_proposees(self._reg, self._proposee.get("zone_ha_id"), self._pieces(), None)
        champs = flux_pur.f_piece(self._prop, valeurs, autres, zones,
                                  bool((options.get("options") or {}).get("volets")) or a_volet, electrique, unites)
        pl = {"suivie_par": flux_pur.texte_suivie_par(suivantes),
              "fenetres_nb": flux_pur.texte_fenetres_enregistrees(len((self._existant or {}).get("fenetres") or [])),
              "trouve": flux_pur.texte_trouve(electrique, est_pac)}
        if user_input is None:
            return self._montrer(etape, champs, placeholders=pl)
        s = flux_pur.nettoyer(user_input)
        plat, detectee, err_app = flux_pur.saisie_resolue(user_input, self._reg, None, electrique or est_pac)
        if electrique or est_pac:
            autres_pieces = {c: p for c, p in self._pieces().items() if c != (self._cle or (self._proposee or {}).get("cle"))}
            err_app.update(flux_pur.erreurs_unites(plat.get("unites"), autres_pieces, None, self._reg) if est_pac
                           else flux_pur.erreurs_relais(plat.get("relais"), autres_pieces, None))
        err_app.update(flux_pur.erreurs_humidite(plat, bool((options.get("options") or {}).get("humidite"))))
        if err_app:
            return self._montrer(etape, flux_pur.avec_saisie(champs, user_input), err_app, pl)
        _fenetres, err_fenetres = flux_pur.fenetres_depuis_saisie(plat.get("fenetres"))
        if err_fenetres:
            return self._montrer(etape, flux_pur.avec_saisie(champs, user_input), {"fenetres": err_fenetres}, pl)
        role = flux_pur.role_effectif(self._existant or {}, options.get("tetes"))
        cle = self._cle or (self._proposee["cle"] if self._proposee and self._proposee["cle"] not in self._pieces()
                            else flux_pur.cle_piece_libre(s.get("nom") or "piece", list(self._pieces())))
        associees = {}
        for e in plat.get("tetes") or []:
            associees[e] = decouverte.entites_associees(e, self._reg)
        piece = flux_pur.piece_depuis_saisie(plat, role, cle, detectee, self._existant, associees)
        if electrique:             # une tête virtuelle par relais (voir `climate.py`)
            piece = radiateurs_electriques.piece_electrique(piece, plat.get("relais"), cle, piece.get("nom"))
        elif est_pac:              # une tête virtuelle par unité
            piece = pac.piece_pac(piece, plat.get("unites"), cle, piece.get("nom"), plat.get("contacts"))
        # Rôle commun « consigne » mais têtes sans sonde déportée utilisable : cette pièce reste en « vanne ».
        if self._existant is None and role == "consigne" and detectee["details"] and not est_pac \
                and capacites.proposer_reglages(options.get("emetteur"), detectee["details"])["role"] == "vanne":
            piece["role_tetes"] = "vanne"
        zone = s.get("zone")
        brut = flux_pur.brut_avec_piece(options, self._get_entry().subentries.values(), piece, zone)
        err = flux_pur.erreurs_vers_appareils(flux_pur.erreurs_etape(brut, "piece", cle))
        if "calendrier" in err:
            err["zone"] = err.pop("calendrier")
        err.update(flux_pur.erreurs_fenetres(brut, cle))
        for champ_, message in flux_pur.erreur_suivi_reciproque(cle, piece.get("ouverte_sur"), self._pieces()).items():
            err.setdefault(champ_, message)
        if err:
            return self._montrer(etape, flux_pur.avec_saisie(champs, user_input), err, pl)
        self._cle, self._piece, self._zone = cle, piece, zone
        self._tete_i = 0
        if self._existant is not None and piece["tetes"] and not (electrique or est_pac):
            return await self.async_step_tete()
        return self._terminer()

    # ---------------------------------------------------------------- détail d'une tête (reconfiguration)
    async def async_step_tete(self, user_input=None):
        tetes = self._piece["tetes"]
        t = tetes[self._tete_i]
        role = flux_pur.role_effectif(self._existant or {}, self._options().get("tetes"))
        dev = capacites.appareil_de(t.get("entite"), self._reg)
        cap = capacites.tete(dev, self._reg) if dev else None
        options_choix = (cap or {}).get("options") if (cap or {}).get("type_choix") == "select" else None
        entites = capacites.entites_appareil(dev, self._reg) if dev else None
        champs = flux_pur.f_tete(role == "consigne", flux_pur.saisie_tete(t), options_choix, entites)
        pl = {"numero": str(self._tete_i + 1), "total": str(len(tetes))}
        if user_input is None:
            return self._montrer("tete", champs, placeholders=pl)
        nouvelle = flux_pur.tete_depuis_saisie(user_input, t, flux_pur.noms_champs(champs))
        test = copy.deepcopy(self._piece)
        test["tetes"][self._tete_i] = nouvelle
        brut = flux_pur.brut_avec_piece(self._options(), self._get_entry().subentries.values(), test, self._zone)
        err = flux_pur.erreurs_etape(brut, "piece", self._cle)
        if err:
            return self._montrer("tete", flux_pur.avec_saisie(champs, user_input), err, pl)
        self._piece["tetes"][self._tete_i] = nouvelle
        self._tete_i += 1
        if self._tete_i < len(tetes):
            return await self.async_step_tete()
        return self._terminer()

    def _terminer(self):
        piece = self._piece
        entree = self._get_entry()
        # La pièce est rangée dans la zone choisie (les autres zones la perdent) avant l'enregistrement.
        if self._zone is not None:
            for code, membres in flux_pur.repartition_zone(self._zones(), self._cle, self._zone):
                for sous in entree.subentries.values():
                    if sous.subentry_type == config_modele.TYPE_ZONE and sous.data.get("code") == code:
                        self.hass.config_entries.async_update_subentry(entree, sous, data=dict(sous.data, pieces=membres))
        if self._existant is not None:
            return self.async_update_and_abort(entree, self._get_reconfigure_subentry(), title=piece.get("nom"), data=piece)
        return self.async_create_entry(title=piece.get("nom") or self._cle, data=piece, unique_id=self._cle)


class FluxZone(_Base):
    """Ajout ou reconfiguration d'une zone de programmation : nom, repère calendrier (initiales du nom si laissé vide), pièces.

    Une pièce n'est que dans une zone : cocher ici une pièce d'une autre zone l'en retire (et le message de fin le dit).
    Ce déplacement ne touche à aucun réglage ni à la mémoire apprise de la pièce (seules les listes des zones changent)."""

    def __init__(self):
        self._code_actuel = None

    async def async_step_user(self, user_input=None) -> SubentryFlowResult:
        return await self.async_step_zone(user_input)

    async def async_step_reconfigure(self, user_input=None) -> SubentryFlowResult:
        self._code_actuel = (self._get_reconfigure_subentry().data or {}).get("code")
        return await self.async_step_zone(user_input)

    def _choix_pieces(self, zones):
        """[(clé, libellé)] de toutes les pièces ; celles d'une autre zone le disent dans leur libellé."""
        ailleurs = {}
        for z in zones:
            if z["code"] != self._code_actuel:
                for cle in z["pieces"]:
                    ailleurs[cle] = z["nom"]
        res = []
        for cle, p in self._pieces().items():
            nom = p.get("nom") or cle
            res.append((cle, "%s (actuellement dans « %s »)" % (nom, ailleurs[cle]) if cle in ailleurs else nom))
        return res, ailleurs

    async def async_step_zone(self, user_input=None):
        zones = self._zones()
        autres_codes = [z["code"] for z in zones if z["code"] != self._code_actuel]
        courante = None
        for z in zones:
            if z["code"] == self._code_actuel:
                courante = z
        choix, ailleurs = self._choix_pieces(zones)
        valeurs = {"nom": courante["nom"], "code": courante["code"], "pieces": courante["pieces"]} if courante else \
            {"pieces": [c for c, _l in choix if c not in ailleurs]}
        champs = flux_pur.f_zone(valeurs, choix, "")
        avert = ""
        if courante:
            avert = ("\n\nSi vous changez le repère calendrier, un bouton de la page Accueil renommera les événements « %s - » du calendrier."
                     % courante["code"])
        if user_input is None:
            return self._montrer("zone", champs, placeholders={"titres": self._titres(valeurs.get("code")), "avertissement": avert})
        err = flux_pur.valider_zone(user_input, autres_codes, self._code_actuel)
        s = flux_pur.nettoyer(user_input)
        code = flux_pur.code_zone_effectif(user_input, autres_codes)
        zone = {"nom": s.get("nom", code).strip(), "code": code, "pieces": [c for c in s.get("pieces") or []]}
        if not err:
            brut = flux_pur.brut_avec_zone(self._options(), self._get_entry().subentries.values(), zone, self._code_actuel)
            err = flux_pur.erreurs_etape(brut, "zone")
        if err:
            return self._montrer("zone", flux_pur.avec_saisie(champs, user_input), err,
                                 {"titres": self._titres(code), "avertissement": avert})
        entree = self._get_entry()
        # Pièces cochées qui venaient d'une autre zone : elles la quittent (message de fin).
        quittees = []
        noms = {z["code"]: z["nom"] for z in zones}
        pieces = self._pieces()
        for cle, code_autre in flux_pur.pieces_deplacees(zones, self._code_actuel, zone["pieces"]):
            quittees.append("%s a quitté la zone « %s »." % ((pieces.get(cle) or {}).get("nom") or cle, noms.get(code_autre)))
        for code_autre, membres in flux_pur.autres_zones_apres_deplacement(zones, self._code_actuel, zone["pieces"]):
            for sous in entree.subentries.values():
                if sous.subentry_type == config_modele.TYPE_ZONE and sous.data.get("code") == code_autre:
                    self.hass.config_entries.async_update_subentry(entree, sous, data=dict(sous.data, pieces=membres))
        if self._code_actuel is not None:
            message = "Zone enregistrée."
            if self._code_actuel != code:
                message += (" Son repère calendrier est passé de « %s » à « %s ». Pour renommer les événements du calendrier, "
                            "appuyez sur « Renommer les événements » dans la page Accueil."
                            % (self._code_actuel, code))
                await reglages.signaler_renommage(self.hass, entree, self._code_actuel, code)
            if quittees:
                message += " " + " ".join(quittees)
            self.hass.config_entries.async_update_subentry(entree, self._get_reconfigure_subentry(), title=zone["nom"],
                                                           data=zone, unique_id=code)
            return self.async_abort(reason="zone_modifiee", description_placeholders={"message": message})
        return self.async_create_entry(title=zone["nom"], data=zone, unique_id=code)

    def _titres(self, code):
        if not code:
            return "(le repère calendrier sera déduit du nom)"
        # Une seule zone une fois celle-ci enregistrée : les titres s'écrivent sans repère.
        nombre = len(self._zones()) + (0 if self._code_actuel is not None else 1)
        return ", ".join(config_modele.titres_evenements(code, nombre))
