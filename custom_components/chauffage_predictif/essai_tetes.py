"""Essai des têtes thermostatiques (lot 8) : automate PUR, sans aucune importation de Home Assistant.

Le monde extérieur est injecté par un objet `acces` (HA dans `flux_essai_tetes.py`, un monde simulé dans les bancs) :
  acces.etat(entite)                       -> None ou (état en texte, dictionnaire d'attributs)
  await acces.appeler(domaine, service, donnees)   (lève une exception si la commande échoue)
  await acces.dormir(secondes)
  acces.maintenant()                       -> secondes (horloge monotone)
  acces.horodatage()                       -> texte ISO (date de l'essai)

Règles :
- jamais en mode observation (`RefusObservation`) ;
- seules les entités des têtes (climate, et leur sonde déportée) sont commandées : jamais le relais de la chaudière ;
- l'état relevé avant l'essai (mode, consigne, sonde déportée, choix de sonde) est TOUJOURS rétabli, y compris sur
  abandon, erreur ou annulation ;
- aucune valeur inventée : température de la pièce illisible, tête injoignable ou sans `hvac_action` = échec expliqué
  en clair (sans identifiant), jamais un « réussi » par défaut.
Le résultat de chaque tête est `{"etat": "reussi" | "echoue", "raison": texte, "le": horodatage}`."""
import asyncio

# Attente maximale (en secondes) d'une réaction d'une tête, puis pas d'interrogation (décision de la spécification, lot 8 :
# 3 minutes comme dans le guide d'installation, § 7).
ATTENTE_MAX_S = 180
PAS_S = 5
# Rôle « consigne » : écarts demandés autour de la température de la pièce (guide d'installation, § 7).
ECART_CONSIGNE_C = 2.0
ECART_SONDE_C = 3.0
# Pas d'une consigne de tête (arrondi des consignes d'essai).
PAS_CONSIGNE_C = 0.5

ROLE_VANNE = "vanne"
ROLE_CONSIGNE = "consigne"
ETATS_INJOIGNABLES = (None, "unavailable", "unknown")

REUSSI = "reussi"
ECHOUE = "echoue"


class RefusObservation(Exception):
    """L'essai envoie de vraies commandes : refusé en mode observation."""


class Abandon(Exception):
    """La personne a quitté l'assistant : on rétablit l'état d'avant puis on s'arrête."""


class EchecTete(Exception):
    """Échec d'une tête, avec la raison en clair."""

    def __init__(self, raison):
        Exception.__init__(self, raison)
        self.raison = raison


# Messages affichés pendant et après l'essai : (version têtes à eau, version radiateurs électriques). Pour des radiateurs
# électriques il n'y a ni tête ni vanne : le relais du radiateur s'allume et s'éteint.
MESSAGES = {
    "refus": ("commande refusée vers un appareil qui n'est pas une tête (anomalie interne).",
              "commande refusée vers un appareil qui n'est pas un radiateur (anomalie interne)."),
    "injoignable": ("la tête ne répond pas (elle est injoignable ou hors ligne).",
                    "le relais du radiateur ne répond pas (il est injoignable ou hors ligne)."),
    "sans_action": ("la tête ne dit pas si elle chauffe : l'essai ne peut pas la juger.",
                    "le radiateur ne dit pas s'il chauffe : l'essai ne peut pas le juger."),
    "ouverture": ("Ouverture demandée : la tête doit se mettre à chauffer.",
                  "Allumage demandé : le radiateur doit se mettre à chauffer."),
    "ouverture_attente": ("Ouverture demandée : on attend que la tête se mette à chauffer.",
                          "Allumage demandé : on attend que le radiateur se mette à chauffer."),
    "ouverture_echec": ("la tête ne s'est pas mise à chauffer en %s après la demande d'ouverture.",
                        "le radiateur ne s'est pas mis à chauffer en %s après la demande d'allumage."),
    "fermeture": ("Fermeture demandée : la tête doit s'arrêter de chauffer.",
                  "Extinction demandée : le radiateur doit s'arrêter de chauffer."),
    "fermeture_attente": ("Fermeture demandée : on attend que la tête s'arrête.",
                          "Extinction demandée : on attend que le radiateur s'arrête."),
    "fermeture_echec": ("la tête s'est ouverte mais ne s'est pas refermée en %s.",
                        "le radiateur s'est allumé mais ne s'est pas éteint en %s."),
    "reussi": ("S'est ouverte en %s puis refermée correctement. Le contrôle des 30 minutes (la tête ne doit pas se "
               "refermer seule radiateur chaud) reste à observer.",
               "S'est allumé en %s puis éteint correctement."),
    "repos": ("La tête chauffait déjà : on la met d'abord au repos.",
              "Le radiateur chauffait déjà : on l'éteint d'abord."),
    "repos_attente": ("La tête chauffait déjà : on attend qu'elle se mette au repos.",
                      "Le radiateur chauffait déjà : on attend qu'il s'éteigne."),
    "repos_echec": ("la tête chauffait déjà et ne se met pas au repos : l'essai ne peut pas conclure.",
                    "le radiateur chauffait déjà et ne s'éteint pas : l'essai ne peut pas conclure."),
}


def _nombre(valeur):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


def _entites(piece, cle):
    res = piece.get(cle)
    return res if isinstance(res, str) and res else None


def tetes_de_fiche(brut, electrique=False):
    """Liste des têtes de la fiche (format `maison.yaml`) : une entrée par tête, dans l'ordre des pièces.
    Chaque entrée : entite, nom (texte pour l'écran, sans identifiant), piece, role, sonde_piece, sonde_deportee,
    choix, externe, interne, ouverture, fermeture, confirmation."""
    brut = brut if isinstance(brut, dict) else {}
    section = brut.get("tetes") if isinstance(brut.get("tetes"), dict) else {}
    pieces = brut.get("pieces") if isinstance(brut.get("pieces"), dict) else {}
    res = []
    for cle in pieces:
        piece = pieces[cle] if isinstance(pieces[cle], dict) else {}
        liste = piece.get("tetes") if isinstance(piece.get("tetes"), list) else []
        role = piece.get("role_tetes") or section.get("role") or ROLE_VANNE
        nom_piece = str(piece.get("nom") or cle)
        for i in range(len(liste)):
            brute = liste[i]
            d = brute if isinstance(brute, dict) else {"entite": brute}
            entite = _entites(d, "entite")
            if entite is None:
                continue
            nom = "radiateur " + nom_piece
            if len(liste) > 1:
                nom = nom + (" (n° %d)" if electrique else " (tête %d)") % (i + 1)
            res.append({
                "entite": entite, "nom": nom, "piece": nom_piece, "role": role,
                "sonde_piece": _entites(piece, "sonde"), "sonde_deportee": _entites(d, "sonde_deportee"),
                "choix": _entites(d, "sonde_deportee_choix"), "externe": d.get("choix_externe"),
                "interne": d.get("choix_interne"),
                "ouverture": _nombre(section.get("consigne_ouverture", 30)),
                "fermeture": _nombre(section.get("consigne_fermeture", 5)),
                "confirmation": section.get("confirmation", "hvac_action")})
    return res


def entites_commandables(tetes):
    """Ensemble des seules entités que l'essai a le droit de commander (têtes, sondes déportées, choix de sonde)."""
    res = set()
    for t in tetes:
        for cle in ("entite", "sonde_deportee", "choix"):
            if t.get(cle):
                res.add(t[cle])
    return res


def tout_reussi(tetes, resultats):
    """Vrai si chaque tête de la configuration a un dernier résultat « réussi »."""
    if not tetes:
        return False
    for t in tetes:
        r = (resultats or {}).get(t["entite"])
        if not isinstance(r, dict) or r.get("etat") != REUSSI:
            return False
    return True


def _duree(secondes):
    s = int(max(0, secondes))
    return "%d min %02d s" % (s // 60, s % 60) if s >= 60 else "%d s" % s


def rapport_texte(tetes, resultats, electrique=False, appareil=None):
    """Rapport en clair, une ligne par tête essayée (jamais d'identifiant d'entité). `appareil` : nom de l'appareil dans la dernière
    phrase (« cette unité »), sinon radiateur ou tête."""
    lignes = []
    for t in tetes:
        r = (resultats or {}).get(t["entite"])
        if not isinstance(r, dict):
            continue
        if r.get("etat") == REUSSI:
            lignes.append("Réussi : %s. %s" % (t["nom"], r.get("raison") or ""))
        else:
            lignes.append("Échoué : %s. %s Réglez le problème puis refaites l'essai ; sinon, le pilotage réel vous demandera "
                          "de confirmer que vous continuez quand même avec %s." % (
                              t["nom"], r.get("raison") or "", appareil or ("ce radiateur" if electrique else "cette tête")))
    return "\n\n".join(lignes)


class Essai:
    """Automate d'essai : `await essai.lancer()` essaie les têtes une par une et retourne `{entite: résultat}`."""

    def __init__(self, acces, tetes, mode_actif, progression=None, electrique=False):
        self.acces = acces
        self.electrique = electrique
        self.tetes = tetes
        self.mode_actif = mode_actif
        self.resultats = {}
        self.etat_courant = {"indice": 0, "total": len(tetes), "tete": "", "texte": "", "fin": None}
        self._progression = progression
        self._abandon = False
        self._autorisees = entites_commandables(tetes)

    def _m(self, cle):
        """Message `cle` de `MESSAGES`, dans la version du type de chauffage."""
        return MESSAGES[cle][1 if self.electrique else 0]

    def abandonner(self):
        """Demande l'arrêt : la tête en cours est rétablie à son état d'avant au prochain pas (au plus PAS_S)."""
        self._abandon = True

    # ------------------------------------------------------------ entrées-sorties gardées
    def _noter(self, tete, texte, fin_s=None):
        self.etat_courant["tete"] = tete["nom"]
        self.etat_courant["texte"] = texte
        self.etat_courant["fin"] = (self.acces.maintenant() + fin_s) if fin_s is not None else None
        if self._progression is not None:
            self._progression(self.etat_courant)

    def restant_s(self):
        fin = self.etat_courant.get("fin")
        return None if fin is None else max(0, fin - self.acces.maintenant())

    async def _appeler(self, domaine, service, entite, **donnees):
        if entite not in self._autorisees:       # garde-fou : jamais le relais, jamais une entité étrangère
            raise EchecTete(self._m("refus"))
        corps = {"entity_id": entite}
        corps.update(donnees)
        try:
            await self.acces.appeler(domaine, service, corps)
        except Exception:
            raise EchecTete("la commande n'a pas été acceptée par l'appareil.")

    async def _dormir(self, secondes):
        await self.acces.dormir(secondes)
        if self._abandon:
            raise Abandon()

    def _lire(self, entite):
        """(état, attributs) d'une entité, ou EchecTete si elle ne répond plus."""
        e = self.acces.etat(entite)
        if e is None or e[0] in ETATS_INJOIGNABLES:
            raise EchecTete(self._m("injoignable"))
        return e[0], dict(e[1] or {})

    async def _attendre_action(self, tete, chauffe, libelle):
        """Attend (ATTENTE_MAX_S) que `hvac_action` soit « heating » (chauffe=True) ou autre chose (chauffe=False)."""
        debut = self.acces.maintenant()
        while True:
            _etat, attrs = self._lire(tete["entite"])
            action = attrs.get("hvac_action")
            if action is None:
                raise EchecTete(self._m("sans_action"))
            if (str(action) == "heating") == chauffe:
                return True
            ecoule = self.acces.maintenant() - debut
            if ecoule >= ATTENTE_MAX_S:
                return False
            self._noter(tete, libelle, ATTENTE_MAX_S - ecoule)
            await self._dormir(PAS_S)

    def _borner(self, tete, valeur):
        _e, attrs = self._lire(tete["entite"])
        mini = _nombre(attrs.get("min_temp"))
        maxi = _nombre(attrs.get("max_temp"))
        if mini is not None and valeur < mini:
            valeur = mini
        if maxi is not None and valeur > maxi:
            valeur = maxi
        return valeur

    # ------------------------------------------------------------ relevé et rétablissement
    def _relever(self, tete):
        etat, attrs = self._lire(tete["entite"])
        rel = {"mode": etat, "consigne": _nombre(attrs.get("temperature")), "action": attrs.get("hvac_action"),
               "valeur_sonde": None, "choix": None}
        if tete.get("sonde_deportee"):
            e = self.acces.etat(tete["sonde_deportee"])
            if e is not None and e[0] not in ETATS_INJOIGNABLES:
                rel["valeur_sonde"] = _nombre(e[0])
        if tete.get("choix"):
            e = self.acces.etat(tete["choix"])
            if e is not None and e[0] not in ETATS_INJOIGNABLES:
                rel["choix"] = e[0]
        return rel

    async def _rendre(self, tete, rel):
        """Rétablit l'état relevé ; retourne la liste de ce qui n'a pas pu l'être (vide si tout va bien)."""
        echecs = []
        entite = tete["entite"]
        courant = self.acces.etat(entite)
        if rel["consigne"] is not None:
            if courant is None or _nombre((courant[1] or {}).get("temperature")) != rel["consigne"]:
                try:
                    await self._appeler("climate", "set_temperature", entite, temperature=rel["consigne"])
                except EchecTete:
                    echecs.append("la consigne")
        if courant is not None and courant[0] != rel["mode"] and rel["mode"] not in ETATS_INJOIGNABLES:
            try:
                await self._appeler("climate", "set_hvac_mode", entite, hvac_mode=rel["mode"])
            except EchecTete:
                echecs.append("le mode")
        if tete.get("sonde_deportee") and rel["valeur_sonde"] is not None:
            try:
                await self._appeler("number", "set_value", tete["sonde_deportee"], value=rel["valeur_sonde"])
            except EchecTete:
                echecs.append("la sonde déportée")
        if tete.get("choix") and rel["choix"] is not None:
            try:
                await self._remettre_choix(tete, rel["choix"])
            except EchecTete:
                echecs.append("le choix de sonde")
        return echecs

    async def _remettre_choix(self, tete, valeur):
        choix = tete["choix"]
        if choix.startswith("switch."):
            await self._appeler("switch", "turn_on" if valeur == "on" else "turn_off", choix)
        else:
            await self._appeler("select", "select_option", choix, option=valeur)

    async def _choisir_sonde_externe(self, tete):
        choix = tete.get("choix")
        if not choix:
            return
        if choix.startswith("switch."):
            await self._appeler("switch", "turn_on", choix)
        elif tete.get("externe") is not None:
            await self._appeler("select", "select_option", choix, option=tete["externe"])

    # ------------------------------------------------------------ essai d'une tête
    async def essayer(self, tete):
        if not self.mode_actif:
            raise RefusObservation("essai des têtes refusé en mode observation")
        rel = None
        resultat = None
        try:
            self._noter(tete, "Approchez-vous du %s." % tete["nom"])
            rel = self._relever(tete)
            if tete["role"] == ROLE_CONSIGNE:
                raison = await self._essai_consigne(tete, rel)
            else:
                raison = await self._essai_vanne(tete, rel)
            resultat = {"etat": REUSSI, "raison": raison}
        except EchecTete as erreur:
            resultat = {"etat": ECHOUE, "raison": erreur.raison[0].upper() + erreur.raison[1:]
                        if erreur.raison else "Échec."}
        finally:
            # Toujours rendre à la tête son état d'avant (aussi sur abandon ou annulation de la tâche).
            if rel is not None:
                echecs = await self._rendre(tete, rel)
                if echecs and resultat is not None:
                    resultat["raison"] += " Attention : %s n'ont pas pu être remis comme avant, à vérifier." % (
                        ", ".join(echecs))
        resultat["le"] = self.acces.horodatage()
        return resultat

    async def _mode_chauffe(self, tete):
        _e, _a = self._lire(tete["entite"])
        if _e != "heat":
            await self._appeler("climate", "set_hvac_mode", tete["entite"], hvac_mode="heat")

    async def _essai_vanne(self, tete, rel):
        # Même avec `confirmation: aucune`, l'essai exige `hvac_action` (sans elle la tête n'est pas jugeable).
        ouverture = tete["ouverture"]
        fermeture = tete["fermeture"]
        if ouverture is None or fermeture is None:
            raise EchecTete("les consignes d'ouverture et de fermeture ne sont pas lisibles dans la configuration.")
        await self._mettre_au_repos(tete, rel, fermeture)
        self._noter(tete, self._m("ouverture"), ATTENTE_MAX_S)
        await self._mode_chauffe(tete)
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=ouverture)
        debut = self.acces.maintenant()
        if not await self._attendre_action(tete, True, self._m("ouverture_attente")):
            raise EchecTete(self._m("ouverture_echec") % _duree(ATTENTE_MAX_S))
        delai = self.acces.maintenant() - debut
        self._noter(tete, self._m("fermeture"), ATTENTE_MAX_S)
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=fermeture)
        if not await self._attendre_action(tete, False, self._m("fermeture_attente")):
            raise EchecTete(self._m("fermeture_echec") % _duree(ATTENTE_MAX_S))
        return self._m("reussi") % _duree(delai)

    async def _mettre_au_repos(self, tete, rel, consigne_repos):
        """Si la tête chauffait déjà au départ, on la met d'abord au repos : sinon l'essai ne prouverait rien."""
        if str(rel.get("action")) != "heating":
            return
        self._noter(tete, self._m("repos"), ATTENTE_MAX_S)
        await self._mode_chauffe(tete)
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=consigne_repos)
        if not await self._attendre_action(tete, False, self._m("repos_attente")):
            raise EchecTete(self._m("repos_echec"))

    def _temperature_piece(self, tete):
        if not tete.get("sonde_piece"):
            raise EchecTete("la pièce n'a pas de thermomètre : impossible de calculer la consigne d'essai.")
        e = self.acces.etat(tete["sonde_piece"])
        t = None if e is None else _nombre(e[0])
        if t is None:
            raise EchecTete("la température de la pièce est illisible en ce moment : réessayez plus tard.")
        return t

    async def _essai_consigne(self, tete, rel):
        t_piece = self._temperature_piece(tete)
        haute = self._borner(tete, -(-(t_piece + ECART_CONSIGNE_C) // PAS_CONSIGNE_C) * PAS_CONSIGNE_C)
        basse = self._borner(tete, (t_piece - ECART_CONSIGNE_C) // PAS_CONSIGNE_C * PAS_CONSIGNE_C)
        if haute < t_piece + 1 or basse > t_piece - 1:
            raise EchecTete("les limites de réglage de la tête ne permettent pas un essai (consigne trop proche de la "
                            "température de la pièce).")
        await self._mettre_au_repos(tete, rel, basse)
        await self._mode_chauffe(tete)
        self._noter(tete, "Consigne plus chaude que la pièce : la tête doit se mettre à chauffer.", ATTENTE_MAX_S)
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=haute)
        if not await self._attendre_action(tete, True, "Consigne plus chaude demandée : on attend que la tête chauffe."):
            raise EchecTete("la tête ne se met pas à chauffer quand on lui demande plus chaud (en %s)." % _duree(ATTENTE_MAX_S))
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=basse)
        if not await self._attendre_action(tete, False, "Consigne plus fraîche demandée : on attend que la tête s'arrête."):
            raise EchecTete("la tête continue de chauffer quand on lui demande moins chaud (en %s)." % _duree(ATTENTE_MAX_S))
        suite = ""
        if tete.get("sonde_deportee"):
            suite = await self._essai_sonde_deportee(tete, t_piece)
        return "Obéit aux consignes plus chaude et plus fraîche.%s" % suite

    async def _essai_sonde_deportee(self, tete, t_piece):
        """Envoie à la tête une valeur de sonde 3 °C sous la pièce, puis une consigne égale à la pièce : elle doit chauffer."""
        e = self.acces.etat(tete["sonde_deportee"])
        if e is None or e[0] in ETATS_INJOIGNABLES:
            raise EchecTete("la sonde déportée de la tête ne répond pas.")
        attrs = e[1] or {}
        valeur = round(t_piece - ECART_SONDE_C, 1)
        mini = _nombre(attrs.get("min"))
        if mini is not None and valeur < mini:
            valeur = mini
        if valeur > t_piece - 1:
            raise EchecTete("les limites de la sonde déportée ne permettent pas d'envoyer une valeur sous la température "
                            "de la pièce.")
        await self._choisir_sonde_externe(tete)
        self._noter(tete, "Sonde déportée : valeur plus fraîche envoyée, la tête doit chauffer.", ATTENTE_MAX_S)
        await self._appeler("number", "set_value", tete["sonde_deportee"], value=valeur)
        consigne = self._borner(tete, round(t_piece * 2) / 2)
        await self._appeler("climate", "set_temperature", tete["entite"], temperature=consigne)
        if not await self._attendre_action(tete, True, "Sonde déportée : on attend que la tête chauffe."):
            raise EchecTete("la tête ne tient pas compte de la sonde déportée (elle ne chauffe pas quand on lui envoie "
                            "une température plus fraîche que la consigne).")
        _e, a = self._lire(tete["entite"])
        affichee = _nombre(a.get("current_temperature"))
        if affichee is None:
            suivi = " La température affichée par la tête n'a pas pu être lue."
        elif abs(affichee - valeur) <= 0.6:
            suivi = " La température affichée par la tête suit la valeur envoyée."
        else:
            suivi = " La température affichée par la tête ne suit pas la valeur envoyée (ce n'est pas garanti)."
        return " La sonde déportée est prise en compte." + suivi

    # ------------------------------------------------------------ série
    async def lancer(self):
        """Essaie les têtes une par une. Retourne `{entite: résultat}` (têtes essayées avant un éventuel abandon)."""
        if not self.mode_actif:
            raise RefusObservation("essai des têtes refusé en mode observation")
        for i in range(len(self.tetes)):
            tete = self.tetes[i]
            self.etat_courant["indice"] = i + 1
            try:
                self.resultats[tete["entite"]] = await self.essayer(tete)
            except Abandon:
                break
            except asyncio.CancelledError:
                raise
        self.etat_courant["fin"] = None
        return self.resultats
