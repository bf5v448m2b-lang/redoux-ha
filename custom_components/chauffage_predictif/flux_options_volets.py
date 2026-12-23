"""Écran d'options « Volets » : pilotage de l'ouverture, de la fermeture et de la protection contre la chaleur (période
chaude ou froide, plafond de période chaude). Une valeur déjà enregistrée sous un ancien nom (saison, plafond d'été) est lue ;
l'ancien plafond d'hiver et les pièces qui suivent la maison sont ignorés, sans erreur, et disparaissent à l'enregistrement.

Contrat avec le flux d'options : `await etape_volets(flux, user_input)`. Les réglages sont rangés dans
`options["volets_pilotage"]` (clé propre à l'adaptateur HA, jamais lue par le moteur). Rien n'est piloté sans être coché :
la case « Piloter les volets » est décochée par défaut et seuls les volets choisis sont concernés. Ici on règle ; l'ordre
réel est donné par l'interrupteur « Pilotage réel des volets » (éteint par défaut)."""
import copy

import voluptuous as vol
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from . import schemas, volets_ha, volets_pur

CHAMPS_VIDES = ("presence",)
SECTION_FONCTIONS = "fonctions"
SECTIONS_CHAINE_MATIN = tuple(["chaine_matin_%d" % i for i in range(1, volets_pur.CHAINES_MATIN_MAX + 1)])
SECTION_CHAINE_SOIR = "chaine_soir"
CHAMPS_JOURS = list(volets_pur.JOURS)


def _ecran(flux, schema, erreurs=None, texte="", minimum=""):
    return flux.async_show_form(step_id="volets", data_schema=schema, errors=erreurs or {},
                                description_placeholders={"schema": schemas.image("volets"), "texte": texte,
                                                          "minimum": str(minimum)})


def _libelles(flux, declares):
    """{entité: libellé en langage courant} : nom de l'appareil dans HA, sinon « volet de <pièce> »."""
    res = {}
    for entite, d in declares.items():
        etat = flux.hass.states.get(entite)
        nom = etat.name if etat is not None and etat.name != entite else "Volet de " + str(d["nom_piece"])
        res[entite] = "%s (%s)" % (nom, d["nom_piece"])
    return res


def _liste(valeur, permis):
    return [v for v in (valeur or []) if v in permis]


def _section_donnees(saisie, nom):
    valeur = (saisie or {}).get(nom)
    return valeur if isinstance(valeur, dict) else {}


def _regle_matin_actuelle(actuel, rang):
    regles = actuel.get("chaine_matin") or []
    return regles[rang] if rang < len(regles) and isinstance(regles[rang], dict) else {}


def construire_schema(declares, libelles, pieces, actuel):
    """Schéma du formulaire, valeurs actuelles proposées. Pur (aucun accès à HA)."""
    options_volets = [{"value": e, "label": libelles[e]} for e in declares]
    options_pieces = [{"value": cle, "label": nom} for cle, nom in pieces]

    def multiple(options):
        return selector.SelectSelector(selector.SelectSelectorConfig(options=options, multiple=True,
                                                                     mode=selector.SelectSelectorMode.DROPDOWN))

    def nombre(mini, maxi, pas, unite):
        return selector.NumberSelector(selector.NumberSelectorConfig(
            min=mini, max=maxi, step=pas, unit_of_measurement=unite, mode=selector.NumberSelectorMode.BOX))

    def suggere(cle):
        return {"suggested_value": actuel.get(cle)} if actuel.get(cle) not in (None, [], "") else {}

    fonctions_actuelles = volets_pur.fonctions_effectives(actuel.get("fonctions"))
    jours = selector.SelectSelector(selector.SelectSelectorConfig(
        options=CHAMPS_JOURS, multiple=True, translation_key="volets_jours", mode=selector.SelectSelectorMode.DROPDOWN))

    champs = {
        vol.Required("actif", default=bool(actuel.get("actif", False))): selector.BooleanSelector(),
        vol.Optional("volets", description=suggere("volets")): multiple(options_volets),
        vol.Optional("chambres", description=suggere("chambres")): multiple(options_pieces),
        vol.Required("heure_vie", default=actuel.get("heure_vie") or volets_pur.HEURE_VIE_DEFAUT):
            selector.TimeSelector(),
        vol.Required("heure_chambres", default=actuel.get("heure_chambres") or volets_pur.HEURE_CHAMBRES_DEFAUT):
            selector.TimeSelector(),
        vol.Required("soir_avant_min", default=actuel.get("soir_avant_min", volets_pur.SOIR_AVANT_DEFAUT_MIN)):
            nombre(-120, 180, 5, "min"),
        vol.Required("periode", default=volets_pur.periode_choisie(actuel)): selector.SelectSelector(
            selector.SelectSelectorConfig(options=list(volets_pur.PERIODES), translation_key="volets_periode",
                                          mode=selector.SelectSelectorMode.LIST)),
        vol.Required("plafond_chaud", default=volets_pur.plafond_chaud(actuel)): nombre(16, 30, 0.5, "°C"),
        vol.Optional("ouverts_absence", description=suggere("ouverts_absence")): multiple(options_volets),
        vol.Optional("presence", description=suggere("presence")): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor")),
        vol.Optional(SECTION_FONCTIONS): section(vol.Schema({
            vol.Required(cle, default=fonctions_actuelles[cle]): selector.BooleanSelector()
            for cle in volets_pur.CLES_FONCTIONS}), {"collapsed": False}),
    }
    # Les règles déjà remplies, plus UNE vide (4 au plus) : une règle non montrée n'est jamais effacée (voir `reglages_depuis_saisie`).
    remplies = [r for r in (actuel.get("chaine_matin") or []) if isinstance(r, dict)]
    for rang, nom in enumerate(SECTIONS_CHAINE_MATIN[:min(len(remplies) + 1, volets_pur.CHAINES_MATIN_MAX)]):
        regle = _regle_matin_actuelle(actuel, rang)

        def sug(cle, regle=regle):
            return {"suggested_value": regle.get(cle)} if regle.get(cle) not in (None, [], "") else {}
        champs[vol.Optional(nom)] = section(vol.Schema({
            vol.Optional("declencheurs", description=sug("declencheurs")): multiple(options_volets),
            vol.Optional("cibles", description=sug("cibles")): multiple(options_volets),
            vol.Required("debut", default=regle.get("debut") or volets_pur.CHAINE_MATIN_DEBUT_DEFAUT): selector.TimeSelector(),
            vol.Required("fin", default=regle.get("fin") or volets_pur.CHAINE_MATIN_FIN_DEFAUT): selector.TimeSelector(),
            vol.Optional("jours", description={"suggested_value": regle.get("jours") or CHAMPS_JOURS}): jours,
        }), {"collapsed": True})
    soir = actuel.get("chaine_soir") or {}

    def sug_soir(cle):
        return {"suggested_value": soir.get(cle)} if soir.get(cle) not in (None, [], "") else {}
    champs[vol.Optional(SECTION_CHAINE_SOIR)] = section(vol.Schema({
        vol.Optional("surveilles", description=sug_soir("surveilles")): multiple(options_volets),
        vol.Optional("dernier", description=sug_soir("dernier")): selector.SelectSelector(selector.SelectSelectorConfig(
            options=options_volets, multiple=False, mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required("debut", default=soir.get("debut") or volets_pur.CHAINE_SOIR_DEBUT_DEFAUT): selector.TimeSelector(),
        vol.Required("fin", default=soir.get("fin") or volets_pur.CHAINE_SOIR_FIN_DEFAUT): selector.TimeSelector(),
        vol.Required("verif_debut", default=soir.get("verif_debut") or volets_pur.VERIF_SOIR_DEBUT_DEFAUT): selector.TimeSelector(),
        vol.Required("verif_fin", default=soir.get("verif_fin") or volets_pur.VERIF_SOIR_FIN_DEFAUT): selector.TimeSelector(),
        vol.Required("verif_pas_min", default=soir.get("verif_pas_min", volets_pur.VERIF_SOIR_PAS_DEFAUT_MIN)):
            nombre(0, 120, 5, "min"),
    }), {"collapsed": True})
    return vol.Schema(champs)


def _regle_matin(donnees, declares):
    """Règle d'ouverture des volets du matin lue d'une section, ou None si elle est vide."""
    declencheurs = _liste(donnees.get("declencheurs"), declares)
    cibles = _liste(donnees.get("cibles"), declares)
    if not declencheurs and not cibles:
        return None
    jours = [j for j in (donnees.get("jours") or []) if j in volets_pur.JOURS]
    return {"declencheurs": declencheurs, "cibles": cibles,
            "debut": donnees.get("debut") or volets_pur.CHAINE_MATIN_DEBUT_DEFAUT,
            "fin": donnees.get("fin") or volets_pur.CHAINE_MATIN_FIN_DEFAUT,
            "jours": [j for j in volets_pur.JOURS if j in jours]}


def _chaine_soir(donnees, declares):
    """Réglages de la fermeture des volets du soir, ou {} si la section est vide."""
    surveilles = _liste(donnees.get("surveilles"), declares)
    dernier = donnees.get("dernier") if donnees.get("dernier") in declares else None
    if not surveilles and not dernier:
        return {}
    try:
        pas = float(donnees.get("verif_pas_min", volets_pur.VERIF_SOIR_PAS_DEFAUT_MIN))
    except (TypeError, ValueError):
        pas = float(volets_pur.VERIF_SOIR_PAS_DEFAUT_MIN)
    return {"surveilles": surveilles, "dernier": dernier,
            "debut": donnees.get("debut") or volets_pur.CHAINE_SOIR_DEBUT_DEFAUT,
            "fin": donnees.get("fin") or volets_pur.CHAINE_SOIR_FIN_DEFAUT,
            "verif_debut": donnees.get("verif_debut") or volets_pur.VERIF_SOIR_DEBUT_DEFAUT,
            "verif_fin": donnees.get("verif_fin") or volets_pur.VERIF_SOIR_FIN_DEFAUT,
            "verif_pas_min": max(0.0, pas)}


def erreurs_chaines(saisie, declares):
    """{« base »: clé d'erreur} si une règle de chaîne est à moitié remplie. Pur."""
    for nom in SECTIONS_CHAINE_MATIN:
        donnees = _section_donnees(saisie, nom)
        if bool(_liste(donnees.get("declencheurs"), declares)) != bool(_liste(donnees.get("cibles"), declares)):
            return {"base": "volets_chaine_incomplete"}
    donnees = _section_donnees(saisie, SECTION_CHAINE_SOIR)
    surveilles = _liste(donnees.get("surveilles"), declares)
    dernier = donnees.get("dernier") if donnees.get("dernier") in declares else None
    if bool(surveilles) != bool(dernier):
        return {"base": "volets_chaine_soir_incomplete"}
    if dernier and dernier in surveilles:
        return {"base": "volets_chaine_dernier_surveille"}
    return {}


def reglages_depuis_saisie(saisie, declares, pieces, actuel=None):
    """Réglages à enregistrer depuis la saisie (listes limitées aux volets et pièces connus). Pur. `actuel` : réglages
    déjà enregistrés, gardés pour ce que la saisie ne porte pas (ancien formulaire sans les sections)."""
    cles_pieces = [c for c, _n in pieces]
    actuel = actuel or {}
    res = {
        "actif": bool(saisie.get("actif")),
        "volets": _liste(saisie.get("volets"), declares),
        "chambres": _liste(saisie.get("chambres"), cles_pieces),
        "heure_vie": saisie.get("heure_vie") or volets_pur.HEURE_VIE_DEFAUT,
        "heure_chambres": saisie.get("heure_chambres") or volets_pur.HEURE_CHAMBRES_DEFAUT,
        "soir_avant_min": float(saisie.get("soir_avant_min", volets_pur.SOIR_AVANT_DEFAUT_MIN)),
        "periode": volets_pur.periode_choisie(saisie),
        "plafond_chaud": volets_pur.plafond_chaud(saisie),
        "ouverts_absence": _liste(saisie.get("ouverts_absence"), declares),
        "presence": saisie.get("presence") or None,
    }
    base = volets_pur.fonctions_effectives(actuel.get("fonctions"))
    donnees = _section_donnees(saisie, SECTION_FONCTIONS)
    res["fonctions"] = {cle: bool(donnees.get(cle, base[cle])) for cle in volets_pur.CLES_FONCTIONS}
    if any(nom in saisie for nom in SECTIONS_CHAINE_MATIN):
        # Une section absente de la saisie n'était pas montrée : sa règle enregistrée est conservée.
        regles = [_regle_matin(_section_donnees(saisie, nom), declares) if nom in saisie else _regle_matin_actuelle(actuel, rang) or None
                  for rang, nom in enumerate(SECTIONS_CHAINE_MATIN)]
        res["chaine_matin"] = [r for r in regles if r]
    else:
        res["chaine_matin"] = list(actuel.get("chaine_matin") or [])
    if SECTION_CHAINE_SOIR in saisie:
        res["chaine_soir"] = _chaine_soir(_section_donnees(saisie, SECTION_CHAINE_SOIR), declares)
    else:
        res["chaine_soir"] = dict(actuel.get("chaine_soir") or {})
    return res


def erreurs_saisie(reglages, confort=None):
    """{champ: clé d'erreur} : une case cochée sans aucun volet choisi, ou une température d'activation de la protection
    solaire à moins de 2 °C au-dessus de la consigne Confort (`confort` inconnu : pas de contrôle). Pur."""
    erreurs = {}
    minimum = volets_pur.plafond_minimum(confort)
    if minimum is not None and volets_pur.plafond_chaud(reglages) < minimum - 1e-9:
        erreurs["plafond_chaud"] = "volets_plafond_trop_bas"
    if reglages["actif"] and not reglages["volets"]:
        erreurs["volets"] = "volets_aucun_choisi"
    return erreurs


async def etape_volets(flux, user_input=None):
    declares = volets_ha.volets_declares_entree(flux.config_entry)
    if not declares:
        return flux.async_abort(reason="volets_aucun_declare")
    pieces = [(cle, nom) for cle, nom, _d in volets_ha.pieces_de_entree(flux.config_entry)
              if any(d["piece"] == cle for d in declares.values())]
    libelles = _libelles(flux, declares)
    actuel = volets_ha.options_volets(flux.config_entry.options)
    moteur = getattr(flux.config_entry, "runtime_data", None)
    confort = moteur.volets.confort() if moteur is not None and getattr(moteur, "volets", None) is not None else None
    minimum = volets_pur.texte_degres(volets_pur.plafond_minimum_arrondi(confort)) if confort is not None else ""
    if confort is not None:
        actuel = dict(actuel, confort=confort)       # l'écran propose la valeur effective (au moins Confort + 2 °C)
    if user_input is None:
        return _ecran(flux, construire_schema(declares, libelles, pieces, actuel), minimum=minimum)
    reglages = reglages_depuis_saisie(user_input, declares, pieces, actuel)
    erreurs = erreurs_saisie(reglages, confort)
    erreurs.update(erreurs_chaines(user_input, declares))
    if erreurs:
        return _ecran(flux, construire_schema(declares, libelles, pieces, reglages), erreurs, minimum=minimum)
    options = copy.deepcopy(dict(flux.config_entry.options))
    options[volets_ha.CLE_OPTIONS] = reglages
    return flux.async_create_entry(data=options)
