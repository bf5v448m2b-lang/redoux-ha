"""Écrans de l'assistant « Essai des têtes » (lot 8) : colle entre le flux d'options de HA et l'automate `essai_tetes`.

Étapes (HA ne rappelle que `async_step_<step_id>` : `config_flow.py` les délègue ici) :
  `essai_tetes`           choix des têtes + « je suis près des radiateurs » ;
  `essai_tetes_en_cours`  progression (rafraîchie toutes les TIC_S secondes, avec le temps restant) ;
  `essai_tetes_rapport`   résultat par tête, mémorisé dans les options à la validation.
Refus clairs : mode observation, pilotage réel en marche (le moteur commanderait les mêmes têtes), aucune tête.
L'essai ne touche jamais au relais de la chaudière ; il rend aux têtes leur état d'avant, y compris si l'on quitte."""
import asyncio
import copy

import voluptuous as vol
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from . import config_modele, descriptions, essai_pac, essai_tetes, file_radio_ha, mise_en_service, pac, pac_pur, radiateurs_electriques, schemas
from .const import CLE_ESSAI_RADIATEURS, CLE_MODE, MODE_ACTIF

CLE_OPTIONS = "essai_tetes"          # options["essai_tetes"] = {"resultats": {entité: résultat}, "le": horodatage}
NOM_PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"
TIC_S = 10                           # période de rafraîchissement de l'écran de progression


class AccesHA:
    """Accès réel : états lus dans HA, commandes par les services de HA (jamais par le moteur)."""

    def __init__(self, hass):
        self.hass = hass

    def etat(self, entite):
        e = self.hass.states.get(entite)
        if e is None:
            return None
        return e.state, dict(e.attributes)

    async def appeler(self, domaine, service, donnees):
        await file_radio_ha.obtenir(self.hass).appeler(domaine, service, donnees, blocking=True)

    async def dormir(self, secondes):
        await asyncio.sleep(secondes)

    def maintenant(self):
        return self.hass.loop.time()

    def horodatage(self):
        return dt_util.utcnow().isoformat()


def _nom(flux):
    """Préfixe des écrans, des refus et des erreurs : `essai_radiateurs` pour des radiateurs électriques, `essai_pac` pour une
    pompe à chaleur (leurs textes ne parlent pas de têtes), `essai_tetes` sinon."""
    if pac.est_pac(flux.config_entry.options):
        return "essai_pac"
    return "essai_radiateurs" if radiateurs_electriques.est_electrique(flux.config_entry.options) else "essai_tetes"


def _tetes(flux):
    sous = []
    for s in flux.config_entry.subentries.values():
        sous.append({"subentry_type": s.subentry_type, "title": s.title, "unique_id": s.unique_id,
                     "data": copy.deepcopy(dict(s.data))})
    brut = config_modele.entree_vers_fiche({}, copy.deepcopy(dict(flux.config_entry.options)), sous)
    tetes = essai_tetes.tetes_de_fiche(brut, radiateurs_electriques.sans_eau(flux.config_entry.options))
    return _unites(flux, tetes) if pac.est_pac(flux.config_entry.options) else tetes


def _unites(flux, tetes):
    """Têtes virtuelles d'une pompe à chaleur, complétées de ce qu'il faut pour essayer la vraie unité."""
    pilote = getattr(getattr(flux.config_entry, "runtime_data", None), "pac", None)
    if pilote is None:
        return []
    unites = {u.tete: u for u in pilote.unites}
    res = []
    for t in tetes:
        if t["entite"] in unites:
            u = unites[t["entite"]]
            plateforme, nuage = pilote.liaison(u.entite)
            res.append(dict(t, nom=u.nom, unite=u.entite, voisines=pilote.voisines(u.entite), plateforme=plateforme, nuage=nuage))
    return res


def _ecran(flux, step_id, champs, texte, erreurs=None):
    return flux.async_show_form(step_id=step_id, data_schema=vol.Schema(champs), errors=erreurs or {},
                                description_placeholders={"texte": texte, "schema": schemas.image(schemas.pour_type(
                                    "essai_tetes", radiateurs_electriques.type_chauffage(flux.config_entry.options)))})


async def etape_essai_tetes(flux, user_input=None):
    options = dict(flux.config_entry.options)
    nom = _nom(flux)
    if options.get(CLE_MODE) != MODE_ACTIF:
        return flux.async_abort(reason=nom + "_observation")
    moteur = getattr(flux.config_entry, "runtime_data", None)
    if moteur is not None and str(moteur.valeur(NOM_PILOTAGE_REEL)) == "on":
        return flux.async_abort(reason=nom + "_pilotage_actif")
    tetes = _tetes(flux)
    if not tetes:
        return flux.async_abort(reason=nom + "_aucune")
    if nom == "essai_pac":
        refus = _refus_pac(flux, moteur)
        if refus:
            return flux.async_abort(reason=refus)
    erreurs = {}
    if user_input is not None:
        voulues = user_input.get("tetes") or []
        if not voulues:
            erreurs["base"] = nom + "_rien"
        elif user_input.get("proche") is not True:
            erreurs["base"] = nom + "_pas_pres"
        else:
            choisies = []
            for t in tetes:
                if t["entite"] in voulues:
                    choisies.append(t)
            flux._essai_tetes = _demarrer(flux, choisies, tetes)
            return await etape_essai_tetes_en_cours(flux, None)
    deja = (options.get(CLE_OPTIONS) or {}).get("resultats") or {}
    libelles = []
    valeurs = []
    for t in tetes:
        r = deja.get(t["entite"])
        marque = ""
        if isinstance(r, dict):
            marque = " (déjà essayé : réussi)" if r.get("etat") == essai_tetes.REUSSI else " (déjà essayé : échoué)"
            if nom == "essai_pac":
                marque = marque.replace("essayé ", "essayée ").replace("réussi)", "réussie)").replace("échoué)", "échouée)")
        libelles.append(selector.SelectOptionDict(value=t["entite"], label=t["nom"].capitalize() + marque))
        valeurs.append(t["entite"])
    champs = {vol.Required("tetes", default=valeurs): selector.SelectSelector(selector.SelectSelectorConfig(
                  options=libelles, multiple=True, mode=selector.SelectSelectorMode.LIST)),
              vol.Required("proche", default=False): bool}
    if nom == "essai_pac":
        texte = ("Chaque unité va chauffer quelques minutes, puis retrouver son état d'avant. Comptez %s par unité. "
                 "Approchez-vous de la première, puis cochez la case." % (
                     "jusqu'à une demi-heure (les ordres passent par les serveurs du fabricant)" if any(t["nuage"] for t in tetes) else "7 minutes au plus"))
    elif nom == "essai_radiateurs":
        texte = ("Chaque radiateur va s'allumer puis s'éteindre (jusqu'à 6 minutes par radiateur). Les relais "
                 "retrouvent ensuite leur état d'avant. Approchez-vous du premier radiateur, puis cochez la case.")
    else:
        texte = ("Chaque radiateur va s'ouvrir puis se refermer (jusqu'à 6 minutes par tête). Le relais de la chaudière "
                 "n'est jamais touché ; les têtes retrouvent ensuite leur réglage. Approchez-vous du premier radiateur, "
                 "puis cochez la case.")
    return _ecran(flux, nom, champs, texte, erreurs)


def _refus_pac(flux, moteur):
    """Raison de refuser l'essai des unités, ou None : une unité refroidit (la première allumée impose son mode à tout le groupe),
    ou il fait trop chaud dehors pour chauffer."""
    pilote = moteur.pac
    if essai_pac.mode_oppose([u.entite for u in pilote.unites], {u: e["mode"] for u, e in pilote.etats().items()}):
        return "essai_pac_mode_oppose"
    dehors = pac.nombre((moteur.attributs(descriptions.interne("regulateur")) or {}).get("temperature_exterieure"))
    return "essai_pac_trop_chaud" if dehors is not None and dehors > pac_pur.DEHORS_CHAUD_MAX else None


async def _lancer_pac(pilote, essai):
    """L'essai, pilote muet : ses ordres et les changements des unités n'y sont pas pris pour des gestes à la télécommande."""
    await pilote.async_essai(True)
    try:
        return await essai.lancer()
    finally:
        await pilote.async_essai(False)


async def _lancer_radiateurs(hass, essai):
    """L'essai demandé par la personne : les têtes virtuelles acceptent ses ordres, même en simulation (voir `climate.py`)."""
    hass.data[CLE_ESSAI_RADIATEURS] = int(hass.data.get(CLE_ESSAI_RADIATEURS) or 0) + 1
    try:
        return await essai.lancer()
    finally:
        hass.data[CLE_ESSAI_RADIATEURS] -= 1


class AccesPac(AccesHA):
    """Les appels de l'essai comptent dans les échanges du jour, comme ceux du pilote."""

    def __init__(self, hass, pilote):
        super().__init__(hass)
        self.pilote = pilote

    async def appeler(self, domaine, service, donnees):
        if not await self.pilote.async_appeler([(service, donnees)]):
            raise RuntimeError("ordre refusé par l'unité")


def _demarrer(flux, choisies, toutes):
    if _nom(flux) == "essai_pac":
        pilote = flux.config_entry.runtime_data.pac
        essai = essai_pac.EssaiPac(AccesPac(flux.hass, pilote), choisies, flux.config_entry.options.get(CLE_MODE) == MODE_ACTIF)
        tache = flux.hass.async_create_task(_lancer_pac(pilote, essai), name="chauffage_predictif_essai_pac")
        return {"essai": essai, "task": tache, "tic": None, "choisies": choisies, "toutes": toutes}
    electrique = radiateurs_electriques.est_electrique(flux.config_entry.options)
    essai = essai_tetes.Essai(AccesHA(flux.hass), choisies, flux.config_entry.options.get(CLE_MODE) == MODE_ACTIF, electrique=electrique)
    tache = flux.hass.async_create_task(_lancer_radiateurs(flux.hass, essai) if electrique else essai.lancer(),
                                        name="chauffage_predictif_essai_tetes")
    return {"essai": essai, "task": tache, "tic": None, "choisies": choisies, "toutes": toutes}


async def _attendre(tache, secondes):
    await asyncio.wait({tache}, timeout=secondes)


APPAREIL = {"essai_tetes": "Tête", "essai_radiateurs": "Radiateur", "essai_pac": "Unité"}


def _texte_progression(e, nom="essai_tetes"):
    c = e["essai"].etat_courant
    reste = e["essai"].restant_s()
    ligne = "%s %d sur %d : %s\n\n%s" % (APPAREIL[nom], c["indice"], c["total"], c["tete"], c["texte"])
    if reste is not None:
        ligne += "\n\nAttente restante : %s au plus." % essai_tetes._duree(reste)
    return ligne


async def etape_essai_tetes_en_cours(flux, user_input=None):
    e = getattr(flux, "_essai_tetes", None)
    nom = _nom(flux)
    if e is None:
        return flux.async_abort(reason=nom + "_perdu")
    if e["task"].done():
        e["tic"] = None
        return flux.async_show_progress_done(next_step_id=nom + "_rapport")
    if e["tic"] is not None and e["tic"].done():
        e["tic"] = None
        return flux.async_show_progress_done(next_step_id=nom + "_en_cours")
    if e["tic"] is None:
        e["tic"] = flux.hass.async_create_task(_attendre(e["task"], TIC_S))
    return flux.async_show_progress(step_id=nom + "_en_cours", progress_action="essai" if nom == "essai_tetes" else nom,
                                    progress_task=e["tic"],
                                    description_placeholders={"texte": _texte_progression(e, nom)})


def nouvelles_options(options, tetes, nouveaux, maintenant=None):
    """Options avec les résultats mémorisés (avec le nom d'usage de la tête, pour les réparations). Un nouvel essai
    efface la confirmation « je continue quand même » de la tête (réussi ou échoué : la personne rejuge). L'état de la
    mise en service (têtes réussies, échouées, confirmées) se calcule : rien d'autre n'est coché ici."""
    res = copy.deepcopy(dict(options or {}))
    anciens = (res.get(CLE_OPTIONS) or {}).get("resultats") or {}
    resultats = dict(anciens)
    noms = {}
    for t in tetes:
        noms[t["entite"]] = mise_en_service.libelle_tete(t)
    for entite in nouveaux:
        r = dict(nouveaux[entite])
        if entite in noms:
            r["nom"] = noms[entite]
        resultats[entite] = r
    res[CLE_OPTIONS] = {"resultats": resultats, "le": (maintenant or dt_util.utcnow()).isoformat()}
    return mise_en_service.effacer_acceptations(res, list(nouveaux))


async def etape_essai_tetes_rapport(flux, user_input=None):
    e = getattr(flux, "_essai_tetes", None)
    nom = _nom(flux)
    if e is None:
        return flux.async_abort(reason=nom + "_perdu")
    essai = e["essai"]
    erreur = None
    if e["task"].cancelled():
        erreur = "L'essai a été interrompu."
    elif e["task"].exception() is not None:
        erreur = {"essai_radiateurs": "L'essai s'est arrêté sur une erreur ; les radiateurs ont été remis comme avant.",
                  "essai_pac": "L'essai s'est arrêté sur une erreur : vérifiez que l'unité a retrouvé son état d'avant."}.get(
                      nom, "L'essai s'est arrêté sur une erreur ; les têtes ont été remises comme avant.")
    resultats = essai.resultats
    texte = erreur or ""
    if resultats:
        texte += ("\n\n" if texte else "") + essai_tetes.rapport_texte(
            e["choisies"], resultats, nom == "essai_radiateurs", "cette unité" if nom == "essai_pac" else None)
    elif not erreur:
        texte = {"essai_radiateurs": "Aucun radiateur n'a été essayé.", "essai_pac": "Aucune unité n'a été essayée."}.get(
            nom, "Aucune tête n'a été essayée.")
    if user_input is not None:
        flux._essai_tetes = None
        if not resultats:
            return flux.async_abort(reason=nom + "_vide")
        options = nouvelles_options(flux.config_entry.options, e["toutes"], resultats)
        return flux.async_create_entry(title="", data=options)
    return _ecran(flux, nom + "_rapport", {}, texte)


def abandonner(flux):
    """Appelé quand l'écran est quitté : l'automate rétablit la tête en cours puis s'arrête (au plus PAS_S secondes)."""
    e = getattr(flux, "_essai_tetes", None)
    if e is not None:
        e["essai"].abandonner()
        for cle in ("tic",):
            if e.get(cle) is not None and not e[cle].done():
                e[cle].cancel()
