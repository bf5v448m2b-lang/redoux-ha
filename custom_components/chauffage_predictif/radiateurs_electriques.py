"""Radiateurs électriques commandés par relais (module PUR : aucune importation de Home Assistant).

Le moteur ne sait commander que des têtes `climate` (rôle « vanne » : consigne d'ouverture, consigne de fermeture,
confirmation par `hvac_action`). Pour un radiateur électrique, l'intégration crée donc une tête virtuelle par relais
(`climate.py`) : la consigne qu'elle reçoit décide de l'état du relais. Ce module porte ce qui se teste sans Home
Assistant : la règle de décision du relais, les noms d'usage, les identifiants des têtes virtuelles, le contrôle des relais
partagés entre deux pièces.

Données : la sous-entrée d'une pièce garde `relais_radiateurs` (liste d'entités `switch`, un relais par radiateur) et, dans
`tetes`, une tête virtuelle par relais (identifiant et nom fixés ici). `relais_radiateurs` n'appartient pas à la fiche du
moteur : `config_modele.entree_vers_fiche` le retire. Le type de chauffage est gardé dans `options["type_chauffage"]`."""
from .const import PREFIXE_ENTITE
from .moteur import chauffage_fiche

TYPE_ELECTRIQUE = "electrique"
TYPE_PAC = "pac"             # pompe à chaleur air/air (voir `pac.py`)
CLE_TYPE = "type_chauffage"
CLE_RELAIS = "relais_radiateurs"

# Consignes d'ouverture et de fermeture par défaut : celles que le moteur envoie à une tête de rôle « vanne ».
OUVERTURE_DEFAUT_C = chauffage_fiche.CONSIGNE_OUVERTURE_DEFAUT
FERMETURE_DEFAUT_C = chauffage_fiche.CONSIGNE_FERMETURE_DEFAUT
# Bornes de la consigne d'une tête virtuelle : celles que la fiche accepte pour la fermeture (minimum) et l'ouverture (maximum).
CONSIGNE_MIN_C = 5.0
CONSIGNE_MAX_C = 40.0
PAS_CONSIGNE_C = 0.5

# Mots qui commencent un nom de pièce féminin (« cuisine » -> « de la cuisine ») : sans cela, le nom est dit au masculin.
MOTS_FEMININS = ("cuisine", "chambre", "salle", "entrée", "entree", "buanderie", "véranda", "veranda", "cave", "mezzanine",
                 "terrasse", "suite", "pièce", "piece", "lingerie", "bibliothèque", "bibliotheque", "salle", "cour",
                 "garderie", "loggia", "dépendance", "dependance", "chaufferie", "remise", "grange", "serre")


def type_chauffage(options):
    """Type de chauffage d'une entrée : `electrique`, `pac`, `plancher` ou `radiateurs` (déduit de l'émetteur si non noté)."""
    options = options if hasattr(options, "get") else {}
    type_ = options.get(CLE_TYPE)
    if type_ in ("plancher", "radiateurs", TYPE_ELECTRIQUE, TYPE_PAC):
        return type_
    return "plancher" if options.get("emetteur", "plancher") == "plancher" else "radiateurs"


def est_electrique(options):
    return type_chauffage(options) == TYPE_ELECTRIQUE


def sans_eau(options):
    """Chauffage sans chaudière, sans gaz et sans tête réelle : radiateurs électriques ou pompe à chaleur air/air."""
    return type_chauffage(options) in (TYPE_ELECTRIQUE, TYPE_PAC)


MARGE_ORDRE_C = 0.5          # consigne à 0,5 °C près de l'ouverture ou de la fermeture : ordre du moteur (vanne)
HYSTERESIS_BAS_C = 0.3       # thermostat simple : relais fermé sous consigne − 0,3 °C
HYSTERESIS_HAUT_C = 0.2      # … et ouvert au-dessus de consigne + 0,2 °C


def relais_ferme(consigne, ouverture=OUVERTURE_DEFAUT_C, fermeture=FERMETURE_DEFAUT_C, temperature=None,
                 ferme_actuel=False):
    """Règle de décision du relais selon la consigne reçue.

    - Consigne d'ouverture (à 0,5 °C près ou au-dessus) : relais fermé, le radiateur chauffe (ordre du moteur).
    - Consigne de fermeture (à 0,5 °C près ou en dessous) : relais ouvert.
    - Consigne intermédiaire (par exemple la consigne Éco envoyée à la sortie du pilotage réel) : thermostat simple sur
      le thermomètre de la pièce, avec hystérésis. Sans température lisible, le relais s'ouvre : un radiateur ne doit
      jamais chauffer sans mesure.
    `None` si la consigne ou les seuils sont illisibles (rien n'est décidé)."""
    try:
        valeur = float(consigne)
        haut, bas = float(ouverture), float(fermeture)
    except (TypeError, ValueError):
        return None
    if valeur >= haut - MARGE_ORDRE_C:
        return True
    if valeur <= bas + MARGE_ORDRE_C:
        return False
    try:
        mesure = float(temperature)
    except (TypeError, ValueError):
        return False
    if mesure < valeur - HYSTERESIS_BAS_C:
        return True
    if mesure > valeur + HYSTERESIS_HAUT_C:
        return False
    return bool(ferme_actuel)


def consigne_intermediaire(consigne, ouverture=OUVERTURE_DEFAUT_C, fermeture=FERMETURE_DEFAUT_C):
    """Vrai si la consigne est dans la plage « thermostat simple » (ni ordre d'ouverture ni ordre de fermeture)."""
    try:
        valeur = float(consigne)
        return float(fermeture) + MARGE_ORDRE_C < valeur < float(ouverture) - MARGE_ORDRE_C
    except (TypeError, ValueError):
        return False


def consignes_tetes(options):
    """(ouverture, fermeture) des têtes d'après la section `tetes` des options (valeurs par défaut du moteur sinon)."""
    section = options.get("tetes") if hasattr(options, "get") else None
    section = section if hasattr(section, "get") else {}
    ouverture, fermeture = OUVERTURE_DEFAUT_C, FERMETURE_DEFAUT_C
    try:
        if section.get("consigne_ouverture") is not None:
            ouverture = float(section["consigne_ouverture"])
        if section.get("consigne_fermeture") is not None:
            fermeture = float(section["consigne_fermeture"])
    except (TypeError, ValueError):
        pass
    return ouverture, fermeture


def _de_la_piece(nom):
    """« séjour » -> « du séjour », « cuisine » -> « de la cuisine », « entrée » -> « de l'entrée »."""
    nom = str(nom or "").strip()
    bas = nom.lower()
    for article, forme in (("les ", "des "), ("la ", "de la "), ("le ", "du "), ("l'", "de l'"), ("l’", "de l'")):
        if bas.startswith(article):
            return forme + nom[len(article):]
    premier = bas.split(" ")[0] if bas else ""
    if premier in MOTS_FEMININS:
        if premier[:1] in "aeiouyéèêàh":
            return "de l'" + nom
        return "de la " + nom
    if premier[:1] in "aeiouyéèêàh":
        return "de l'" + nom
    return "du " + nom


def nom_tete(nom_piece, rang):
    """Nom d'usage de la tête virtuelle d'un radiateur : « Radiateur du séjour », « Radiateur 2 du séjour » (rang à partir de 1)."""
    if rang <= 1:
        return "Radiateur %s" % _de_la_piece(nom_piece)
    return "Radiateur %d %s" % (rang, _de_la_piece(nom_piece))


def suffixe_tete(cle, rang):
    return "radiateur_%s_%d" % (cle, rang)


def entite_tete(cle, rang):
    """Identifiant fixe de la tête virtuelle du radiateur n° `rang` de la pièce `cle` (même forme que les autres entités
    de l'intégration)."""
    return "climate." + PREFIXE_ENTITE + suffixe_tete(cle, rang)


def identifiant_unique(id_entree, cle, rang):
    return "%s_%s" % (id_entree, suffixe_tete(cle, rang))


def tetes_virtuelles(cle, nom_piece, relais):
    """Têtes de la fiche pour les relais d'une pièce : une tête virtuelle par relais, dans l'ordre."""
    return [{"entite": entite_tete(cle, i + 1), "nom": nom_tete(nom_piece, i + 1)} for i in range(len(relais or []))]


def piece_electrique(piece, relais, cle, nom_piece=None):
    """Copie de la pièce (format sous-entrée) avec ses relais et ses têtes virtuelles ; doublons de relais écartés."""
    p = dict(piece)
    liste = []
    for r in relais or []:
        if isinstance(r, str) and r and r not in liste:
            liste.append(r)
    p[CLE_RELAIS] = liste
    p["tetes"] = tetes_virtuelles(cle, nom_piece or p.get("nom") or cle, liste)
    return p


def relais_de_piece(piece):
    """Relais de radiateurs d'une pièce (liste d'entités)."""
    liste = (piece or {}).get(CLE_RELAIS)
    return [r for r in liste if isinstance(r, str) and r] if isinstance(liste, (list, tuple)) else []


def relais_en_double(pieces):
    """`{relais: [clés des pièces]}` pour chaque relais utilisé dans plusieurs pièces. `pieces` : {clé: données de pièce}."""
    vus = {}
    for cle, p in pieces.items():
        for r in relais_de_piece(p):
            vus.setdefault(r, [])
            if cle not in vus[r]:
                vus[r].append(cle)
    return {r: cles for r, cles in vus.items() if len(cles) > 1}


def relais_pris_ailleurs(relais, pieces, cle):
    """Relais de `relais` déjà utilisés par une autre pièce que `cle` (`pieces` : {clé: données})."""
    pris = []
    for autre, p in pieces.items():
        if autre == cle:
            continue
        for r in relais_de_piece(p):
            if r in relais and r not in pris:
                pris.append(r)
    return pris


def tous_les_relais(pieces):
    """Tous les relais de radiateurs de la configuration (liste sans doublon)."""
    res = []
    for p in pieces:
        for r in relais_de_piece(p):
            if r not in res:
                res.append(r)
    return res

