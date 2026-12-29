"""Modèle de configuration de l'intégration : conversion fiche <-> entrée de configuration + sous-entrées.

Module PUR (aucune importation de Home Assistant, aucune entrée-sortie) : il se teste sans HA.

La « fiche » est le dictionnaire au format de `maison.yaml` (`version_fiche: 1`) que le moteur lit
(`chauffage_fiche.charger`). Dans HA, la même information est répartie ainsi :

- `data` de l'entrée : `{"version_schema": 1}` ;
- `options` de l'entrée : les sections de la maison, sous le nom qu'elles ont dans la fiche (`SECTIONS_OPTIONS`),
  sauf `pieces` (sous-entrées) et `calendrier.zones` (sous-entrées) ; les autres clés d'`options` (mode de marche…)
  appartiennent à l'adaptateur HA et sont ignorées ici ;
- sous-entrées de type `piece` : `data` = dictionnaire de la pièce au format fiche, sans `calendrier`, plus `cle` ;
- sous-entrées de type `zone` : `data` = `{"nom", "code", "pieces": [cle, ...]}`.
  `pieces[cle].calendrier` est reconstruit depuis la zone qui contient la pièce. Une pièce qu'aucune zone ne contient
  garde son `calendrier` d'origine dans ses données (la validation de la fiche le signalera comme avant).

L'ordre des pièces et des zones est celui des sous-entrées (la première pièce est la pièce de sécurité par défaut).
Une sous-entrée peut être un dictionnaire (`subentry_type`, `title`, `unique_id`, `data`), un objet HA
(`ConfigSubentry`) ou un élément d'un mapping (`entry.subentries.values()`).

Les codes de zone du calendrier sont libres (`JOUR`, `CHAMBRES`…) : lettres majuscules ASCII, chiffres et `_`.
"""
import copy
import re
import unicodedata

from collections.abc import Mapping

VERSION_SCHEMA = 1
# Doit rester égal à `chauffage_fiche.VERSION_FICHE` (un banc le vérifie).
VERSION_FICHE = 1

TYPE_PIECE = "piece"
TYPE_ZONE = "zone"

# Sections de la fiche conservées telles quelles dans les options de l'entrée (ordre de la fiche).
SECTIONS_OPTIONS = ["emetteur", "chaudiere", "tetes", "calendrier", "meteo", "exterieur", "notifications",
                    "options", "reglages"]

# Modes proposés dans les titres d'événements du calendrier (le moteur reconnaît aussi « Hors gel », « Hors_gel »…).
MODES_TITRES = ["Confort", "Éco", "Absent", "Hors-gel"]

# Clé d'une pièce qui porte les relais de ses radiateurs électriques (voir `radiateurs_electriques.py`) ; jamais dans la fiche.
CLE_RELAIS_RADIATEURS = "relais_radiateurs"
# Idem pour les unités d'une pompe à chaleur air/air (voir `pac.py`).
CLE_UNITES_PAC = "unites_pac"
CLE_CONTACTS_PAC = "contacts_fenetre"          # contacts de ses fenêtres (facultatif) : la pompe à chaleur s'arrête s'ils s'ouvrent
# Clés d'une pièce propres à l'adaptateur : retirées de la fiche du moteur, gardées dans la sous-entrée.
CLES_HORS_FICHE = (CLE_RELAIS_RADIATEURS, CLE_UNITES_PAC, CLE_CONTACTS_PAC)

# Tolérance d'arrivée (°C sous la consigne visés à l'arrivée de la préchauffe) écrite dans la fiche quand la personne n'a rien
# saisi. Le moteur figé garde 0,3 par défaut ; la colle pose 0,5 (valeur retenue pour la maison de référence). Réglable de 0 à 1,5.
TOLERANCE_ARRIVEE_DEFAUT = 0.5
CLE_TOLERANCE_ARRIVEE = "TOLERANCE_ARRIVEE"

# Pièce de sécurité par défaut (têtes ouvertes quand le relais est fermé à la main) : la première pièce dont le nom (ou la pièce
# de Home Assistant) évoque une pièce de vie, accents et casse ignorés.
MOTS_PIECE_DE_VIE = ("salon", "sejour", "piece de vie", "salle a manger", "living", "salle de sejour", "salle commune",
                     # les autres langues de l'intégration
                     "living room", "lounge", "dining room", "wohnzimmer", "esszimmer", "woonkamer", "eetkamer", "soggiorno", "salotto",
                     "sala da pranzo", "comedor", "sala de estar", "pokoj dzienny", "jadalnia")

CODE_ZONE_MAX = 20     # longueur maximale d'un code de zone (limite de `chauffage_fiche._zone_valide`)


# ============================================================
# CODES DE ZONE ET TITRES D'ÉVÉNEMENTS
# ============================================================

def normaliser_code_zone(texte):
    """Code de zone du calendrier proposé à partir d'un texte libre : majuscules ASCII, chiffres et `_`.

    « Pièces de vie » -> `PIECES_DE_VIE`. Renvoie "" si rien d'utilisable. Le moteur coupe le titre d'un événement
    au premier « - » : le code n'en contient jamais."""
    decompose = unicodedata.normalize("NFKD", str(texte or ""))
    sans_accent = "".join(c for c in decompose if not unicodedata.combining(c))
    code = re.sub(r"[^A-Za-z0-9]+", "_", sans_accent).strip("_").upper()
    return code[:CODE_ZONE_MAX].rstrip("_")


def code_zone_valide(code):
    """Vrai si le code est utilisable dans un titre d'événement : 1 à 20 caractères parmi A-Z, 0-9 et `_`."""
    return isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,%d}" % CODE_ZONE_MAX, code) is not None


def titre_zone(code):
    """Début du titre d'événement affiché à l'utilisateur : `CHAMBRES` -> `Chambres` (le moteur ignore la casse)."""
    return str(code).capitalize()


def titres_evenements(code, nombre_zones=2):
    """Titres exacts à saisir dans le calendrier pour une zone : [« Chambres - Confort », « Chambres - Éco »…]. Avec une
    seule zone (`nombre_zones` = 1), le repère est inutile : [« Confort », « Éco », « Absent », « Hors-gel »]."""
    if nombre_zones == 1:
        return list(MODES_TITRES)
    return ["%s - %s" % (titre_zone(code), mode) for mode in MODES_TITRES]


def _texte_simple(texte):
    """Texte sans accent ni casse, ponctuation remplacée par des espaces, entouré d'espaces (« _salon_ » -> « salon »)."""
    decompose = unicodedata.normalize("NFKD", str(texte or ""))
    sans_accent = "".join(c for c in decompose if not unicodedata.combining(c)).lower()
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", sans_accent).split()) + " "


def mode_depuis_titre_seul(titre):
    """Mode (« Confort », « Éco », « Absent » ou « Hors-gel ») si le titre n'est que le nom d'un mode, sans zone ; sinon None.
    Insensible à la casse, aux accents, aux espaces et aux tirets : « eco », « Éco », « hors gel », « horsgel »."""
    compact = _texte_simple(titre).replace(" ", "")
    for mode in MODES_TITRES:
        if compact == _texte_simple(mode).replace(" ", ""):
            return mode
    return None


def titre_complet_une_zone(titre, code):
    """Titre lu par le moteur quand l'installation n'a qu'une zone : « Absent » devient « <CODE> - Absent ». Un titre qui
    n'est pas seulement un mode reste tel quel."""
    mode = mode_depuis_titre_seul(titre) if isinstance(titre, str) else None
    return "%s - %s" % (code, mode) if mode else titre


def reecrire_titres_reponse(reponse, code):
    """Copie d'une réponse de `calendar.get_events` ({entité: {"events": [...]}}) dont les titres « mode seul » sont
    complétés avec le code de la zone unique. Renvoie `reponse` telle quelle s'il n'y a rien à changer."""
    if not code or not isinstance(reponse, dict):
        return reponse
    sortie, change = {}, False
    for entite, bloc in reponse.items():
        evenements = bloc.get("events") if isinstance(bloc, dict) else None
        if not isinstance(evenements, list):
            sortie[entite] = bloc
            continue
        nouveaux = []
        for ev in evenements:
            titre = ev.get("summary") if isinstance(ev, dict) else None
            complet = titre_complet_une_zone(titre, code)
            if complet != titre:
                ev = dict(ev, summary=complet)
                change = True
            nouveaux.append(ev)
        sortie[entite] = dict(bloc, events=nouveaux)
    return sortie if change else reponse


def evoque_piece_de_vie(texte):
    """Vrai si le texte (nom de pièce, pièce de Home Assistant) évoque une pièce de vie."""
    simple = _texte_simple(texte)
    for mot in MOTS_PIECE_DE_VIE:
        if (" %s " % mot) in simple or (" %ss " % mot) in simple:
            return True
    return False


def _surface_vitree(donnees):
    total = 0.0
    for f in (donnees or {}).get("fenetres") or []:
        try:
            total += max(0.0, float(f.get("surface")))
        except (AttributeError, TypeError, ValueError):
            continue
    return total


def piece_securite_par_defaut(pieces):
    """Clé de la pièce de sécurité quand la personne n'en a pas choisi (None s'il n'y a aucune pièce).

    `pieces` : {clé: dictionnaire de la pièce au format fiche} dans l'ordre de la liste. Ordre des critères : la première
    pièce de vie par son nom (ou sa pièce de Home Assistant, ou sa clé) ; à défaut la pièce de plus grande surface vitrée
    déclarée si elle est connue ; à défaut la première pièce."""
    cles = list(pieces or {})
    if not cles:
        return None
    for cle in cles:
        d = pieces[cle] if isinstance(pieces[cle], dict) else {}
        if evoque_piece_de_vie(d.get("nom")) or evoque_piece_de_vie(d.get("zone_ha")) or evoque_piece_de_vie(cle):
            return cle
    meilleure, surface = cles[0], 0.0
    for cle in cles:
        v = _surface_vitree(pieces[cle] if isinstance(pieces[cle], dict) else {})
        if v > surface:
            meilleure, surface = cle, v
    return meilleure


# ============================================================
# SOUS-ENTRÉES (formes acceptées)
# ============================================================

def _champ(objet, nom, defaut=None):
    if isinstance(objet, dict):
        return objet.get(nom, defaut)
    return getattr(objet, nom, defaut)


def _liste_sous_entrees(sous_entrees):
    """Liste de sous-entrées depuis une liste, un mapping (id -> sous-entrée) ou None."""
    if sous_entrees is None:
        return []
    if isinstance(sous_entrees, dict):
        return list(sous_entrees.values())
    return list(sous_entrees)


def _donnees(sous_entree):
    d = _champ(sous_entree, "data")
    # ConfigSubentry.data est un mappingproxy dans HA : toute table est acceptée, copiée en dict.
    return dict(d) if isinstance(d, Mapping) else {}


# ============================================================
# FICHE -> ENTRÉE
# ============================================================

def fiche_vers_entree(brut):
    """Fiche brute (dictionnaire de `maison.yaml`) -> `(data, options, sous_entrees)`.

    `sous_entrees` : liste de dictionnaires `{"subentry_type", "title", "unique_id", "data"}`, les pièces d'abord (dans
    l'ordre de la fiche) puis les zones (dans l'ordre de `calendrier.zones`). Ne modifie pas `brut`, ne valide rien
    (une fiche invalide donne une entrée qui redonne la même erreur)."""
    brut = brut if isinstance(brut, dict) else {}
    options = {}
    for section in SECTIONS_OPTIONS:
        if section in brut:
            options[section] = copy.deepcopy(brut[section])
    calendrier = options.get("calendrier")
    codes = []
    if isinstance(calendrier, dict):
        zones = calendrier.pop("zones", None)
        if isinstance(zones, list):
            for z in zones:
                if isinstance(z, str):
                    codes.append(z)
    # Pièce -> zone : la première zone de la liste qui porte son code.
    pieces_brut = brut.get("pieces") if isinstance(brut.get("pieces"), dict) else {}
    membres = {}
    for code in codes:
        membres.setdefault(code, [])
    pieces = []
    zone_de = {}
    for cle in pieces_brut:
        piece = pieces_brut[cle]
        donnees = copy.deepcopy(piece) if isinstance(piece, dict) else {}
        cal = donnees.get("calendrier")
        if isinstance(cal, str) and cal in membres:
            membres[cal].append(cle)
            zone_de[cle] = cal
            donnees.pop("calendrier")
        donnees["cle"] = cle
        nom = donnees.get("nom")
        titre = nom if isinstance(nom, str) and nom.strip() != "" else str(cle)
        pieces.append({"subentry_type": TYPE_PIECE, "title": titre, "unique_id": str(cle), "data": donnees})
    sous_entrees = list(pieces)
    deja = []
    for code in codes:
        # Un code en double garde sa place (la validation de la fiche le signale) ; les pièces vont à la première.
        liste = membres[code] if code not in deja else []
        deja.append(code)
        sous_entrees.append({"subentry_type": TYPE_ZONE, "title": titre_zone(code), "unique_id": code,
                             "data": {"nom": titre_zone(code), "code": code, "pieces": list(liste)}})
    return {"version_schema": VERSION_SCHEMA}, options, sous_entrees


# ============================================================
# ENTRÉE -> FICHE
# ============================================================

def entree_vers_fiche(data, options, sous_entrees):
    """`(data, options, sous_entrees)` d'une entrée -> fiche brute au format `maison.yaml` (prête pour `charger`).

    Les clés d'`options` qui ne sont pas des sections de la fiche sont ignorées. Ne lève pas d'exception sur des
    données incomplètes : la validation (`chauffage_fiche.charger`) les signale."""
    options = options if isinstance(options, dict) else {}
    liste = _liste_sous_entrees(sous_entrees)
    brut = {"version_fiche": VERSION_FICHE}
    for section in SECTIONS_OPTIONS:
        if section in options:
            brut[section] = copy.deepcopy(options[section])
    zones = []
    zone_de = {}
    for s in liste:
        if _champ(s, "subentry_type") != TYPE_ZONE:
            continue
        d = _donnees(s)
        code = d.get("code")
        zones.append(code)
        for cle in d.get("pieces") or []:
            if cle not in zone_de:
                zone_de[cle] = code
    calendrier = brut.get("calendrier")
    if not isinstance(calendrier, dict):
        calendrier = {}
    calendrier["zones"] = zones
    calendrier.pop("programme", None)       # calendrier du programme : géré par la colle (`programme.py`), inconnu de la fiche
    brut["calendrier"] = calendrier
    reglages = brut.get("reglages")
    if reglages is None or (isinstance(reglages, dict) and reglages.get(CLE_TOLERANCE_ARRIVEE) is None):
        reglages = dict(reglages) if isinstance(reglages, dict) else {}
        reglages[CLE_TOLERANCE_ARRIVEE] = TOLERANCE_ARRIVEE_DEFAUT
        brut["reglages"] = reglages
    pieces = {}
    for s in liste:
        if _champ(s, "subentry_type") != TYPE_PIECE:
            continue
        d = copy.deepcopy(_donnees(s))
        cle = d.pop("cle", None)
        for hors_fiche in CLES_HORS_FICHE:       # relais ou unités : propres à l'adaptateur, inconnus de la fiche
            d.pop(hors_fiche, None)
        if cle is None:
            cle = _champ(s, "unique_id")
        if cle in zone_de:
            d["calendrier"] = zone_de[cle]
        pieces[cle] = d
    brut["pieces"] = pieces
    chaudiere = brut.get("chaudiere")
    if isinstance(chaudiere, dict) and chaudiere.get("piece_securite") is None and pieces:
        # Sans choix de la personne : une pièce de vie (le moteur prendrait sinon la première pièce de la liste).
        chaudiere["piece_securite"] = piece_securite_par_defaut(pieces)
    return brut


# ============================================================
# COHÉRENCE ENTRE PIÈCES ET ZONES
# ============================================================

def anomalies(sous_entrees):
    """Incohérences entre pièces et zones, pour les réparations et les formulaires.

    Liste de dictionnaires `{"type": ..., "cle" ou "code": ...}` ; types : `cle_en_double` (deux pièces de même clé),
    `piece_sans_zone`, `zone_sans_piece`, `zone_piece_inconnue` (une zone cite une clé qui n'existe pas),
    `piece_dans_plusieurs_zones`, `code_zone_en_double`, `code_zone_invalide`."""
    liste = _liste_sous_entrees(sous_entrees)
    res = []
    cles = []
    codes = []
    appartenance = {}
    for s in liste:
        d = _donnees(s)
        if _champ(s, "subentry_type") == TYPE_PIECE:
            cle = d.get("cle", _champ(s, "unique_id"))
            if cle in cles:
                res.append({"type": "cle_en_double", "cle": cle})
            else:
                cles.append(cle)
        elif _champ(s, "subentry_type") == TYPE_ZONE:
            code = d.get("code")
            if not code_zone_valide(code):
                res.append({"type": "code_zone_invalide", "code": code})
            if code in codes:
                res.append({"type": "code_zone_en_double", "code": code})
            codes.append(code)
            membres = d.get("pieces") or []
            if len(membres) == 0:
                res.append({"type": "zone_sans_piece", "code": code})
            for cle in membres:
                appartenance.setdefault(cle, [])
                appartenance[cle].append(code)
    for code_cle in appartenance:
        if code_cle not in cles:
            res.append({"type": "zone_piece_inconnue", "cle": code_cle, "codes": list(appartenance[code_cle])})
        if len(appartenance[code_cle]) > 1:
            res.append({"type": "piece_dans_plusieurs_zones", "cle": code_cle, "codes": list(appartenance[code_cle])})
    for cle in cles:
        if cle not in appartenance:
            res.append({"type": "piece_sans_zone", "cle": cle})
    return res


# ============================================================
# ERREURS DE VALIDATION -> CHAMPS DES FORMULAIRES
# ============================================================

# Table explicite : (motif du chemin cité entre « » dans la phrase, étape du formulaire, champ).
# Le chemin est celui de la fiche (`chaudiere.relais`, `pieces.sejour.sonde`…). Le premier motif qui correspond gagne.
# Étapes : emetteur, chaudiere, tetes, calendrier_meteo, zone, options, avance, piece, fenetre, base.
# `piece` : formulaire d'une pièce (clé dans « piece ») ; `fenetre` : une fenêtre d'une pièce (« index » 1..n).
TABLE_CHAMPS = [
    (r"emetteur", "emetteur", "emetteur"),
    (r"version_fiche", "base", "base"),
    (r"calendrier\.entite", "calendrier_meteo", "calendrier"),
    (r"calendrier\.zones", "zone", "code"),
    (r"chaudiere\.relais", "chaudiere", "relais"),
    (r"chaudiere\.marche", "chaudiere", "marche"),
    (r"chaudiere\.commande", "chaudiere", "commande"),
    (r"chaudiere\.piece_securite", "chaudiere", "piece_securite"),
    (r"chaudiere\.minuterie_interne\.actif", "chaudiere", "minuterie"),
    (r"chaudiere\.minuterie_interne\.minutes", "chaudiere", "minuterie_minutes"),
    (r"chaudiere\.minuterie_interne\.ieee", "chaudiere", "minuterie"),
    (r"chaudiere\.minuterie_interne", "chaudiere", "minuterie"),
    (r"tetes\.consigne_ouverture", "tetes", "consigne_ouverture"),
    (r"tetes\.consigne_fermeture", "tetes", "consigne_fermeture"),
    (r"tetes\.decalage", "tetes", "decalage"),
    (r"tetes\.confirmation", "tetes", "confirmation"),
    (r"tetes\.role", "tetes", "role"),
    (r"meteo\.previsions", "calendrier_meteo", "previsions"),
    (r"meteo\.nebulosite", "calendrier_meteo", "nebulosite"),
    (r"meteo\.nuages", "calendrier_meteo", "nuages"),
    (r"meteo\.uv", "calendrier_meteo", "uv"),
    (r"exterieur\.sonde", "calendrier_meteo", "sonde_exterieure"),
    (r"exterieur\.batterie", "calendrier_meteo", "exterieur_batterie"),
    (r"exterieur\.rssi", "calendrier_meteo", "exterieur_rssi"),
    (r"exterieur\.lqi", "calendrier_meteo", "exterieur_lqi"),
    (r"notifications\.services", "options", "notifications"),
    (r"options\.humidite", "options", "humidite"),
    (r"options\.volets", "options", "volets"),
    (r"options\.essais", "options", "essais"),
    (r"options\.piles", "options", "piles"),
    (r"options\.piece_reference_humidite", "options", "piece_reference_humidite"),
    (r"options\.gaz\.gazpar", "options", "gazpar"),
    (r"options\.gaz\.prix_kwh", "options", "prix_kwh"),
    (r"options\.gaz\.debut_journee_h", "options", "debut_journee_h"),
    (r"options\.gaz", "options", "gazpar"),
    (r"reglages\.(?P<nom>\w+)", "avance", "{nom}"),
    (r"reglages", "avance", "reglages"),
]

# Champs d'une pièce (formulaire « piece ») : fin du chemin `pieces.<cle>.<champ>`.
CHAMPS_PIECE = ["nom", "calendrier", "sonde", "sonde_nom", "humidite", "sonde_batterie", "sonde_rssi", "sonde_lqi",
                "role_tetes", "tetes", "douche", "occupation_nuit", "g_transmis", "chaudiere_seule_limitee",
                "ouverte_sur", "tolerance_ouverte"]

_RE_CHEMIN = re.compile("^« ([^»]+) »")
_RE_PIECE = re.compile(r"^pieces\.(?P<cle>\w+)(?:\.(?P<champ>\w+)(?:\[(?P<index>\d+)\])?(?:\.(?P<sous>\w+))?)?$")
_RE_DEUX_PIECES = re.compile(r"\((?P<a>\w+) et (?P<b>\w+)\)")


def _erreur(etape, champ, message, piece=None, index=None):
    return {"etape": etape, "champ": champ, "piece": piece, "index": index, "message": message}


def erreurs_par_champ(erreurs):
    """Rattache les phrases d'erreur de `chauffage_fiche.charger` aux champs des formulaires.

    Renvoie une liste de dictionnaires `{"etape", "champ", "piece", "index", "message"}` (même ordre que `erreurs`).
    Ce qui ne se rattache à aucun champ connu (clé inconnue, fiche illisible, pièces manquantes…) va à
    `etape == "base"` : le formulaire l'affiche en erreur générale. `piece` = clé de la pièce concernée ou None ;
    `index` = numéro (à partir de 1) de la tête ou de la fenêtre concernée ou None."""
    res = []
    for phrase in erreurs or []:
        res.append(_rattacher(str(phrase)))
    return res


def champs_de_etape(rattachees, etape, piece=None):
    """`{champ: message}` (premier message de chaque champ) pour une étape, en réponse à `erreurs_par_champ`.

    Pour l'étape `piece`, `piece` limite aux erreurs de cette pièce. Les erreurs `base` ne sont pas incluses."""
    res = {}
    for e in rattachees:
        if e["etape"] != etape:
            continue
        if etape in ("piece", "fenetre") and piece is not None and e["piece"] != piece:
            continue
        if e["champ"] not in res:
            res[e["champ"]] = e["message"]
    return res


def _rattacher(phrase):
    if phrase.startswith("Nom de zone de calendrier invalide") or phrase.startswith("Zone de calendrier en double"):
        return _erreur("zone", "code", phrase)
    if phrase.startswith("La tête "):
        m = _RE_DEUX_PIECES.search(phrase)
        if m:
            return _erreur("piece", "tetes", phrase, piece=m.group("b"))
        return _erreur("base", "base", phrase)
    trouve = _RE_CHEMIN.match(phrase)
    if not trouve or phrase.startswith("Clé inconnue"):
        return _erreur("base", "base", phrase)
    chemin = trouve.group(1)
    m = _RE_PIECE.match(chemin)
    if m:
        return _rattacher_piece(phrase, m)
    for motif, etape, champ in TABLE_CHAMPS:
        r = re.fullmatch(motif, chemin)
        if r:
            nom = r.groupdict().get("nom")
            return _erreur(etape, champ.replace("{nom}", nom) if nom else champ, phrase)
    return _erreur("base", "base", phrase)


def _rattacher_piece(phrase, m):
    cle = m.group("cle")
    champ = m.group("champ")
    index = int(m.group("index")) if m.group("index") else None
    if champ is None or champ not in CHAMPS_PIECE and champ != "fenetres":
        return _erreur("base", "base", phrase, piece=cle)
    if champ == "fenetres":
        return _erreur("fenetre", m.group("sous") or "fenetres", phrase, piece=cle, index=index)
    if champ == "tetes":
        return _erreur("piece", "tetes", phrase, piece=cle, index=index)
    return _erreur("piece", champ, phrase, piece=cle)
