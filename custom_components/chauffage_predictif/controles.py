"""Contrôles de cohérence de la configuration, pour les réparations (module PUR : aucune importation de HA).

Chaque contrôle renvoie des « problèmes » : dictionnaires
`{"id", "cle", "marqueurs", "corrigeable", "gravite", "data"}` où
- `id` est l'identifiant stable de la réparation (le même problème garde le même identifiant, il est effacé quand il disparaît) ;
- `cle` est la clé de traduction (section `issues` de `fr.json`) ;
- `marqueurs` sont les textes insérés dans le message (jamais d'identifiant d'entité : des mots) ;
- `corrigeable` : vrai si un « fix flow » (`repairs.py`) corrige depuis l'écran ; `data` : ce dont ce flux a besoin ;
- `gravite` : `erreur` ou `avertissement`.
"""
import datetime as dt
import re

from . import config_modele
from .moteur import correspondance
from .config_modele import TYPE_PIECE, TYPE_ZONE, _champ, _donnees, _liste_sous_entrees

ERREUR = "erreur"
AVERTISSEMENT = "avertissement"

ID_CONFIGURATION = "configuration_invalide"
ID_CALENDRIER = "calendrier_absent"
ID_PYSCRIPT = "moteur_pyscript_actif"
ID_MEMOIRE = "memoire_protegee"
ID_TABLEAU = "tableau_indisponible"
ID_REGLAGE_BAS = "reglage_sous_conseil"
PREFIXE_ENTITE_DISPARUE = "entite_disparue_"

# Réparations d'exploitation (calculées par `exploitation.py`, effacées par `reparations.async_controler`).
ID_VERROU = "verrou_securite"
ID_PAUSE = "pause_securite"
ID_MOTEUR_ERREUR = "moteur_en_erreur"
ID_MINUTERIE = "minuterie_refusee"
ID_APPRENTISSAGE = "apprentissage_en_pause"
ID_CONCURRENTE = "commande_concurrente"
ID_FUSEAU = "fuseau_different"

IDS_EXPLOITATION = (ID_VERROU, ID_PAUSE, ID_MOTEUR_ERREUR, ID_MINUTERIE, ID_APPRENTISSAGE, ID_CONCURRENTE, ID_FUSEAU)

# Identifiants et préfixes que `reparations.async_controler` a le droit d'effacer : ceux de la
# configuration et de l'exploitation, plus ceux de la mise en service (`mise_en_service.problemes`). Une réparation
# gérée ailleurs (tableau, mise à jour du code, arrêt de sécurité) n'y figure pas : son propre module la crée et l'efface.
IDS_GERES = (ID_CONFIGURATION, ID_CALENDRIER, ID_PYSCRIPT, ID_MEMOIRE, ID_REGLAGE_BAS) + IDS_EXPLOITATION
PREFIXE_DETECTION = "detection_"
PREFIXES_GERES = (PREFIXE_ENTITE_DISPARUE, PREFIXE_DETECTION, "piece_sans_zone_", "zone_sans_piece_", "zone_piece_inconnue_",
                  "piece_plusieurs_zones_", "code_zone_double_", "code_zone_invalide_", "cle_piece_double_",
                  "tete_echouee_")


def est_gere(identifiant):
    """Vrai si `async_controler` peut effacer cette réparation quand son problème a disparu."""
    if identifiant in IDS_GERES:
        return True
    for prefixe in PREFIXES_GERES:
        if identifiant.startswith(prefixe):
            return True
    return False

# Un moteur pyscript du chauffage qui a publié depuis moins de 1 h est considéré actif (spécification, § 2 D).
NOM_REGULATEUR_PYSCRIPT = correspondance.PREFIXE_INTERNE + "regulateur"   # nom de l'ancien moteur, lu seulement
DELAI_PYSCRIPT_ACTIF_S = 3600

LIEN_AJOUT_CALENDRIER = "/config/integrations/dashboard/add?domain=local_calendar"

# Domaines dont une valeur texte de la configuration est un identifiant d'entité à surveiller.
DOMAINES_ENTITES = ("climate", "sensor", "binary_sensor", "switch", "number", "select", "cover", "weather", "calendar")
_RE_ENTITE = re.compile(r"^(" + "|".join(DOMAINES_ENTITES) + r")\.[a-z0-9_]+$")

# Dernier mot du chemin -> description en français de l'usage de l'appareil (sans identifiant).
USAGES = {
    "relais": "le relais de la chaudière",
    "marche": "le capteur de marche de la chaudière",
    "previsions": "les prévisions météo",
    "nebulosite": "la prévision des nuages",
    "nuages": "le capteur de nuages",
    "uv": "le capteur d'UV",
    "sonde": "le thermomètre",
    "humidite": "le capteur d'humidité",
    "sonde_batterie": "la batterie du thermomètre",
    "sonde_rssi": "le signal du thermomètre",
    "sonde_lqi": "la qualité du signal du thermomètre",
    "tetes": "une tête de radiateur",
    "relais_radiateurs": "le relais d'un radiateur",
    "unites_pac": "une unité de la pompe à chaleur",
    "contacts_fenetre": "un contact de fenêtre",
    "capteurs": "un capteur de présence",
    "appareils": "un appareil suivi pour la présence",
    "personnes": "une personne suivie",
    "compteur": "le compteur de puissance",
    "volet": "un volet",
    "gazpar": "le compteur de gaz",
}
# Radiateurs électriques : les « têtes » sont des têtes virtuelles, une par relais (voir `climate.py`).
USAGES_ELECTRIQUE = {"tetes": "un radiateur"}
USAGES_PAC = {"tetes": "une unité de la pompe à chaleur"}


def _slug(texte):
    return re.sub(r"[^a-z0-9]+", "_", str(texte).lower()).strip("_")


def _noms(sous_entrees):
    """({clé de pièce: nom}, {code de zone: nom}) depuis les sous-entrées."""
    pieces = {}
    zones = {}
    for s in _liste_sous_entrees(sous_entrees):
        d = _donnees(s)
        if _champ(s, "subentry_type") == TYPE_PIECE:
            cle = d.get("cle", _champ(s, "unique_id"))
            pieces[cle] = d.get("nom") or str(cle)
        elif _champ(s, "subentry_type") == TYPE_ZONE:
            zones[d.get("code")] = d.get("nom") or str(d.get("code"))
    return pieces, zones


# ------------------------------------------------------------------ textes d'erreur de la fiche, en langage d'écran (P8)

# Titres d'écran de repli, quand les libellés de la traduction ne sont pas (encore) chargés. Les étapes sont celles de
# `config_modele.TABLE_CHAMPS`.
ECRANS_DEFAUT = {
    "emetteur": "Type de chauffage", "chaudiere": "Chaudière", "tetes": "Têtes thermostatiques",
    "calendrier_meteo": "Météo", "zone": "Zone", "options": "Options", "avance": "Réglages avancés",
    "piece": "Pièce", "fenetre": "Fenêtres", "base": "Configuration",
}
# Titres d'écran imposés (le titre de la traduction contient parfois un marqueur `{numero}` ou un nom d'étape de flux).
ECRANS_FIXES = {"piece": "Pièce", "fenetre": "Pièce", "zone": "Zone", "base": "Configuration"}
# Étape de la table des champs -> identifiant de l'étape dans la traduction(les fenêtres sont dans l'écran de la
# pièce ; le calendrier à lire et la météo sont deux écrans, ce que `_etiquette_chemin` distingue par le champ).
ETAPE_TRADUCTION = {"fenetre": "piece"}
LIBELLE_FENETRES = "Fenêtres"
ECRAN_CALENDRIER = "Calendrier à lire"
# Clés de premier niveau sans champ de formulaire propre.
RACINES_DEFAUT = {"pieces": "Liste des pièces", "reglages": "Réglages avancés"}
GENERIQUE_ECRAN = "un réglage de la configuration"

_MOTIF_CHEMIN = r"[a-z_]\w*(?:\.\w+|\[\d+\])*"
_RE_CHEMIN_ENTRE_GUILLEMETS = re.compile("«\\s*(" + _MOTIF_CHEMIN + ")(?:\\s*:[^»]*)?\\s*»")


def libelles_depuis_traduction(traduction):
    """Libellés d'écran et de champs, depuis le contenu de `translations/fr.json` (module pur).

    Renvoie `{"ecrans": {étape: titre}, "champs": {"étape.champ": libellé}}` ; les sections repliées sont aplaties."""
    ecrans = {}
    champs = {}
    sources = []
    sources.append(((traduction.get("config") or {}).get("step") or {}))
    sources.append(((traduction.get("options") or {}).get("step") or {}))
    piece = ((traduction.get("config_subentries") or {}).get("piece") or {}).get("step") or {}
    if piece.get("piece"):
        sources.append({"piece": piece["piece"]})
    for etapes in sources:
        for nom in etapes:
            etape = etapes[nom]
            if not isinstance(etape, dict):
                continue
            titre = str(etape.get("title") or "")
            if titre != "" and "{" not in titre:
                ecrans[nom] = titre
            lots = [etape.get("data") or {}]
            sections = etape.get("sections") or {}
            for section in sections:
                lots.append((sections[section] or {}).get("data") or {})
            for lot in lots:
                for champ in lot:
                    champs[nom + "." + champ] = str(lot[champ])
    return {"ecrans": ecrans, "champs": champs}


def _etiquette_chemin(chemin, libelles):
    """« Écran › champ » d'un chemin de fiche, ou None s'il ne désigne aucun champ connu."""
    libelles = libelles or {}
    ecrans = dict(ECRANS_DEFAUT)
    ecrans.update(libelles.get("ecrans") or {})
    for etape in ECRANS_FIXES:
        ecrans[etape] = ECRANS_FIXES[etape]
    champs = libelles.get("champs") or {}
    if chemin in ("pieces", "reglages"):
        return RACINES_DEFAUT[chemin]
    trouve = config_modele._rattacher("« " + chemin + " »")
    etape, champ = trouve["etape"], trouve["champ"]
    if etape == "base" and champ == "base":
        return None
    ecran = ecrans.get(etape, GENERIQUE_ECRAN)
    if etape == "calendrier_meteo" and champ == "calendrier":
        ecran = ECRAN_CALENDRIER
    if trouve.get("piece"):
        noms = libelles.get("pieces") or {}
        ecran = "%s %s" % (ecran, noms.get(trouve["piece"], trouve["piece"]))
    if etape == "fenetre":
        return "%s › %s" % (ecran, LIBELLE_FENETRES)
    cle_trad = ETAPE_TRADUCTION.get(etape, etape)
    libelle = champs.get(cle_trad + "." + champ) or champs.get(etape + "." + champ)
    if libelle is None:
        for cle in champs:
            if cle.endswith("." + champ):
                libelle = champs[cle]
                break
    if libelle is None:
        return ecran
    return "%s › %s" % (ecran, libelle)


def phrase_ecran(erreur, libelles=None):
    """Remplace, dans une phrase d'erreur de la fiche, chaque chemin technique (« chaudiere.relais ») par le nom de
    l'écran et du champ tels que l'utilisateur les voit (« Chaudière › Relais de la chaudière »).

    `libelles` : sortie de `libelles_depuis_traduction` (+ `"pieces": {clé: nom}`) ; sans elle, titres d'écran de repli.
    Un mot entre guillemets qui n'est pas un chemin (une valeur comme « vanne ») reste tel quel."""
    def remplacer(m):
        chemin = m.group(1)
        if "." not in chemin and "[" not in chemin and chemin not in ("emetteur", "pieces", "reglages", "version_fiche"):
            return m.group(0)
        etiquette = _etiquette_chemin(chemin, libelles)
        if etiquette is None:
            return GENERIQUE_ECRAN if "." in chemin else m.group(0)
        return "« %s »" % etiquette
    texte = _RE_CHEMIN_ENTRE_GUILLEMETS.sub(remplacer, str(erreur))
    # « un identifiant de la forme switch.objet » -> « un appareil existant » (aucune forme technique à l'écran).
    return re.sub(r"un identifiant de la forme \w+\.objet", "un appareil existant dans Home Assistant", texte)


# ------------------------------------------------------------------ configuration et zones

def problemes_configuration(erreurs_fiche, anomalies, sous_entrees, libelles=None):
    """Réparations de la configuration : validation de la fiche et incohérences pièces / zones."""
    res = []
    pieces, zones = _noms(sous_entrees)
    if erreurs_fiche:
        libelles = dict(libelles or {})
        libelles["pieces"] = pieces
        liste = []
        for e in erreurs_fiche[:3]:
            liste.append("- " + phrase_ecran(e, libelles))
        reste = len(erreurs_fiche) - 3
        if reste > 0:
            liste.append("- … et %d autre(s)." % reste)
        res.append({"id": ID_CONFIGURATION, "cle": "configuration_invalide", "corrigeable": False, "gravite": ERREUR,
                    "marqueurs": {"erreurs": "\n".join(liste), "schema": ""}, "data": {}})
    for a in anomalies:
        type_ = a.get("type")
        cle = a.get("cle")
        code = a.get("code")
        if type_ == "piece_sans_zone":
            res.append({"id": "piece_sans_zone_" + _slug(cle), "cle": "piece_sans_zone", "corrigeable": True,
                        "gravite": AVERTISSEMENT, "marqueurs": {"piece": pieces.get(cle, str(cle))},
                        "data": {"type": "piece_sans_zone", "cle": str(cle)}})
        elif type_ == "zone_sans_piece":
            res.append({"id": "zone_sans_piece_" + _slug(code), "cle": "zone_sans_piece", "corrigeable": True,
                        "gravite": AVERTISSEMENT, "marqueurs": {"zone": zones.get(code, str(code))},
                        "data": {"type": "zone_sans_piece", "code": str(code)}})
        elif type_ == "zone_piece_inconnue":
            for c in a.get("codes") or []:
                res.append({"id": "zone_piece_inconnue_%s_%s" % (_slug(c), _slug(cle)), "cle": "zone_piece_inconnue",
                            "corrigeable": True, "gravite": ERREUR, "marqueurs": {"zone": zones.get(c, str(c))},
                            "data": {"type": "zone_piece_inconnue", "code": str(c), "cle": str(cle)}})
        elif type_ == "piece_dans_plusieurs_zones":
            noms = []
            for c in a.get("codes") or []:
                noms.append("« %s »" % zones.get(c, str(c)))
            res.append({"id": "piece_plusieurs_zones_" + _slug(cle), "cle": "piece_plusieurs_zones", "corrigeable": False,
                        "gravite": ERREUR, "marqueurs": {"piece": pieces.get(cle, str(cle)), "zones": ", ".join(noms)},
                        "data": {}})
        elif type_ == "code_zone_en_double":
            res.append({"id": "code_zone_double_" + _slug(code), "cle": "code_zone_double", "corrigeable": False,
                        "gravite": ERREUR, "marqueurs": {"code": str(code)}, "data": {}})
        elif type_ == "code_zone_invalide":
            res.append({"id": "code_zone_invalide_" + _slug(code), "cle": "code_zone_invalide", "corrigeable": False,
                        "gravite": ERREUR, "marqueurs": {"code": str(code)}, "data": {}})
        elif type_ == "cle_en_double":
            res.append({"id": "cle_piece_double_" + _slug(cle), "cle": "cle_piece_double", "corrigeable": False,
                        "gravite": ERREUR, "marqueurs": {"piece": pieces.get(cle, str(cle))}, "data": {}})
    return res


# ------------------------------------------------------------------ entités configurées

def references_entites(options, sous_entrees):
    """Entités référencées par la configuration : liste de `(entity_id, usage en français)`.

    Le calendrier est traité à part (`problemes_calendrier`) ; les doublons sont fusionnés (premier usage gardé)."""
    refs = []
    vus = []
    propres = {"electrique": USAGES_ELECTRIQUE, "pac": USAGES_PAC}.get((options or {}).get("type_chauffage"), {})

    def parcourir(valeur, chemin, nom_piece):
        if isinstance(valeur, dict):
            for k in valeur:
                parcourir(valeur[k], chemin + [str(k)], nom_piece)
        elif isinstance(valeur, (list, tuple)):
            for v in valeur:
                parcourir(v, chemin, nom_piece)
        elif isinstance(valeur, str) and _RE_ENTITE.match(valeur):
            if chemin[:2] == ["calendrier", "entite"] or valeur in vus:
                return
            vus.append(valeur)
            usage = "un appareil de la configuration"
            for mot in reversed(chemin):
                if mot in USAGES:
                    usage = propres.get(mot, USAGES[mot])
                    break
            if nom_piece is not None:
                usage = "%s de la pièce « %s »" % (usage, nom_piece)
            refs.append((valeur, usage))

    # Les groupes extérieurs d'une pompe à chaleur ne citent que des unités déjà rangées dans leur pièce (`unites_pac`).
    parcourir({k: v for k, v in (options or {}).items() if k != "pac"}, [], None)
    for s in _liste_sous_entrees(sous_entrees):
        if _champ(s, "subentry_type") == TYPE_PIECE:
            d = _donnees(s)
            parcourir(d, [], d.get("nom") or str(d.get("cle")))
    return refs


def problemes_entites_disparues(refs, existe):
    """Une réparation par entité configurée qui n'existe plus (`existe(entity_id) -> bool`)."""
    res = []
    for entite, usage in refs:
        if existe(entite):
            continue
        res.append({"id": PREFIXE_ENTITE_DISPARUE + _slug(entite), "cle": "entite_disparue", "corrigeable": True,
                    "gravite": AVERTISSEMENT, "marqueurs": {"usage": usage},
                    "data": {"type": "entite_disparue", "ancienne": entite}})
    return res


def problemes_calendrier(options, existe):
    """Calendrier non choisi ou disparu : le moteur ne saurait pas quand chauffer."""
    cal = (options or {}).get("calendrier")
    entite = cal.get("entite") if isinstance(cal, dict) else None
    if isinstance(entite, str) and entite != "" and existe(entite):
        return []
    cle = "calendrier_absent" if not entite else "calendrier_disparu"
    return [{"id": ID_CALENDRIER, "cle": cle, "corrigeable": True, "gravite": ERREUR,
             "marqueurs": {"lien": LIEN_AJOUT_CALENDRIER}, "data": {"type": "calendrier"}}]


# ------------------------------------------------------------------ moteur pyscript, mémoire

def problemes_detection(ecarts, sous_entrees, maxi=3):
    """Une réparation « Mettre à jour » par pièce dont la détection a changé (`capacites.ecarts`) : elle montre les
    changements (noms d'usage) et rien n'est appliqué sans la confirmation de la personne."""
    noms, _zones = _noms(sous_entrees)
    par_piece = {}
    for e in ecarts or []:
        par_piece.setdefault(e["cle"], []).append(e)
    res = []
    for cle in sorted(par_piece):
        liste = par_piece[cle]
        textes = [e["texte"] for e in liste[:maxi]]
        if len(liste) > maxi:
            textes.append("et %d autre(s)" % (len(liste) - maxi))
        res.append({"id": PREFIXE_DETECTION + _slug(cle), "cle": "detection",
                    "marqueurs": {"piece": noms.get(cle, str(cle)), "changements": " ; ".join(textes)},
                    "corrigeable": True, "gravite": AVERTISSEMENT,
                    "data": {"type": "detection", "cle": cle, "ecarts": liste}})
    return res


def probleme_pyscript(pilotage_reel, derniere_publication, maintenant):
    """Moteur pyscript qui commande peut-être en même temps : seulement si le pilotage réel est (ou vient d'être
    coupé parce qu'il était) allumé ; la simulation à côté d'un autre moteur n'envoie rien et reste permise.

    `derniere_publication` : datetime aware du dernier état du régulateur de l'ancien moteur, ou None."""
    if not pilotage_reel or derniere_publication is None:
        return []
    age = (maintenant - derniere_publication).total_seconds()
    if age > DELAI_PYSCRIPT_ACTIF_S:
        return []
    return [{"id": ID_PYSCRIPT, "cle": "moteur_pyscript_actif", "corrigeable": True, "gravite": ERREUR,
             "marqueurs": {}, "data": {"type": "pyscript"}}]


def probleme_memoire(protegee, erreur):
    if not protegee:
        return []
    return [{"id": ID_MEMOIRE, "cle": "memoire_protegee", "corrigeable": False, "gravite": ERREUR,
             "marqueurs": {"detail": str(erreur or "contenu illisible")}, "data": {}}]


# ------------------------------------------------------------------ aide aux « fix flows »

def remplacer_valeur(objet, ancienne, nouvelle):
    """Copie de `objet` où toute valeur texte égale à `ancienne` (dans les dictionnaires et listes) devient `nouvelle`."""
    if isinstance(objet, dict):
        sortie = {}
        for k in objet:
            sortie[k] = remplacer_valeur(objet[k], ancienne, nouvelle)
        return sortie
    if isinstance(objet, (list, tuple)):
        sortie = []
        for v in objet:
            sortie.append(remplacer_valeur(v, ancienne, nouvelle))
        return sortie
    if isinstance(objet, str) and objet == ancienne:
        return nouvelle
    return objet


def age_depuis(iso, maintenant):
    try:
        return (maintenant - dt.datetime.fromisoformat(iso)).total_seconds()
    except (TypeError, ValueError):
        return None
