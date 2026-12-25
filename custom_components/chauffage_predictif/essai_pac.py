"""Essai des unités d'une pompe à chaleur air/air : automate PUR (aucune importation de Home Assistant), même interface que
`essai_tetes.Essai`. Le monde extérieur est l'objet `acces` décrit dans `essai_tetes.py`.

Une unité après l'autre : chauffage demandé un peu au-dessus de la température de la pièce, on attend que l'unité montre l'ordre
reçu, on la laisse chauffer quelques minutes, puis elle retrouve TOUJOURS son état d'avant (y compris sur abandon ou erreur).

Refus : une unité du même groupe extérieur tourne dans le mode opposé. La première unité allumée impose son mode ; l'unité
essayée se mettrait en veille, voyant clignotant, et l'essai ne prouverait rien."""
from . import essai_tetes, pac, pac_pur
from .essai_tetes import ECHOUE, ETATS_INJOIGNABLES, REUSSI, EchecTete, RefusObservation

ECART_ESSAI_C = 2.0                # consigne d'essai au-dessus de la température de la pièce
# Temps laissé à l'unité pour montrer l'ordre reçu : un état relu par le nuage du fabricant peut dater de 10 min et plus.
ATTENTE_S = {True: 25 * 60, False: 4 * 60}
MARCHE_S = 3 * 60                  # chauffage laissé en marche, le temps de sentir l'air tiédir
PAS_S = 5


def mode_oppose(entites, modes):
    """Vrai si l'une de ces unités tourne dans un mode opposé au chauffage. `modes` : {entité: mode}."""
    return any(modes.get(e) in pac.MODES_OPPOSES for e in entites)


class EssaiPac(essai_tetes.Essai):
    """`tetes` : têtes virtuelles de la fiche, complétées de `unite` (la vraie entité), `voisines` (autres unités du groupe
    extérieur) et `nuage`. Les résultats sont rangés par tête virtuelle, comme ceux des autres types de chauffage."""

    def __init__(self, acces, tetes, mode_actif, progression=None):
        super().__init__(acces, tetes, mode_actif, progression)
        self._autorisees = {t["unite"] for t in tetes}
        self._commande = False

    def _lire(self, entite):
        e = self.acces.etat(entite)
        if e is None or e[0] in ETATS_INJOIGNABLES:
            raise EchecTete("l'unité ne répond pas (elle est injoignable ou hors ligne).")
        return e[0], dict(e[1] or {})

    async def _attendre(self, tete, vrai, libelle):
        """Attend que `vrai(mode, attributs)` ; secondes écoulées, ou None après le délai de l'unité."""
        debut, limite = self.acces.maintenant(), ATTENTE_S[tete["nuage"]]
        while True:
            if vrai(*self._lire(tete["unite"])):
                return self.acces.maintenant() - debut
            ecoule = self.acces.maintenant() - debut
            if ecoule >= limite:
                return None
            self._noter(tete, libelle, limite - ecoule)
            await self._dormir(PAS_S)

    async def essayer(self, tete):
        if not self.mode_actif:
            raise RefusObservation("essai des unités refusé en mode observation")
        avant, self._commande = None, False
        resultat = {"etat": ECHOUE, "raison": "Échec."}
        try:
            self._noter(tete, "Approchez-vous de l'unité.")
            mode, attributs = self._lire(tete["unite"])
            modes = {v: (self.acces.etat(v) or (None,))[0] for v in [tete["unite"]] + tete["voisines"]}
            if mode_oppose(modes, modes):
                raise EchecTete("une unité tourne en climatisation ou en mode automatique : arrêtez-la, puis refaites l'essai.")
            avant = (mode, pac.nombre(attributs.get("temperature")))
            resultat = {"etat": REUSSI, "raison": await self._chauffer(tete, attributs, mode)}
        except EchecTete as erreur:
            resultat = {"etat": ECHOUE, "raison": erreur.raison[:1].upper() + erreur.raison[1:]}
        finally:
            if self._commande:                       # aussi sur abandon ou annulation de la tâche
                reste = await self._rendre_unite(tete, avant)
                if reste:
                    resultat["raison"] += " Attention, à vérifier : %s." % reste
                elif resultat["etat"] == REUSSI:
                    resultat["raison"] += " Elle a retrouvé son état d'avant."
        resultat["le"] = self.acces.horodatage()
        return resultat

    async def _chauffer(self, tete, attributs, mode):
        if not pac.sait_chauffer(attributs):
            raise EchecTete("cette unité ne propose pas le chauffage.")
        piece = self.acces.etat(tete["sonde_piece"]) if tete.get("sonde_piece") else None
        t = None if piece is None else pac.nombre(piece[0])
        if t is None:
            raise EchecTete("la température de la pièce est illisible en ce moment : réessayez plus tard.")
        consigne = self._consigne(t, attributs, mode)
        self._noter(tete, "Chauffage demandé : l'unité doit se mettre en marche.", ATTENTE_S[tete["nuage"]])
        self._commande = True                    # à partir d'ici, l'état d'avant est toujours rendu
        for service, donnees in pac.appels(tete["unite"], {"mode": pac_pur.CHAUD, "consigne": consigne}, mode, tete.get("plateforme")):
            await self._appeler("climate", service, donnees.pop("entity_id"), **donnees)

        def suivi(m, a):
            relue = pac.nombre(a.get("temperature"))
            return m == pac_pur.CHAUD and relue is not None and abs(relue - consigne) <= pac_pur.ARRONDI_UNITE_C
        delai = await self._attendre(tete, suivi, "Chauffage demandé : on attend que l'unité montre l'ordre reçu.")
        if delai is None:
            raise EchecTete("l'unité n'a pas montré l'ordre de chauffage en %s." % essai_tetes._duree(ATTENTE_S[tete["nuage"]]))
        fin = self.acces.maintenant() + MARCHE_S
        while self.acces.maintenant() < fin:
            self._noter(tete, "L'unité chauffe : l'air doit devenir tiède en quelques minutes.", fin - self.acces.maintenant())
            await self._dormir(PAS_S)
        return "L'unité a pris l'ordre de chauffage en %s." % essai_tetes._duree(delai)

    def _consigne(self, temperature, attributs, mode):
        """Un peu au-dessus de la pièce ; nettement différente de la consigne en place si l'unité chauffe déjà, sinon elle montrerait
        « l'ordre reçu » sans avoir rien reçu."""
        actuelle = pac.nombre(attributs.get("temperature")) if mode == pac_pur.CHAUD else None
        possibles = [pac_pur.arrondir(temperature + ecart, pac.plage(attributs, pac_pur.PLAGE_CHAUD), pac.pas(attributs), pac_pur.CHAUD)
                     for ecart in (ECART_ESSAI_C, 2 * ECART_ESSAI_C, 0.0)]
        return next((c for c in possibles if actuelle is None or abs(c - actuelle) > pac_pur.ARRONDI_UNITE_C), possibles[0])

    async def _rendre_unite(self, tete, avant):
        """Température d'avant, puis mode d'avant ; renvoie ce qui n'a pas pu être rendu ("" si tout l'est). L'arrêt part en dernier :
        avec certaines liaisons, changer un réglage d'une unité éteinte la rallume. L'état affiché peut être en retard sur l'unité :
        les deux ordres partent toujours."""
        mode, consigne = avant
        restes = []
        # En ventilation, la température affichée n'est pas celle du chauffage : elle ne peut pas être rendue.
        connue = consigne is not None and mode != pac_pur.VENTILATION
        if connue:
            try:
                await self._appeler("climate", "set_temperature", tete["unite"], temperature=consigne)
            except EchecTete:
                connue = False
        if not connue and mode != pac_pur.ARRET:       # à l'arrêt, la température réglée n'a pas d'effet
            restes.append("la température réglée pour l'essai est restée")
        if mode != pac_pur.CHAUD:
            try:
                await self._appeler("climate", "set_hvac_mode", tete["unite"], hvac_mode=mode)
            except EchecTete:
                restes.append("l'unité est restée en chauffage")
        return " et ".join(restes)
