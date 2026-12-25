"""Décalage des têtes appris (module PUR : aucune importation de Home Assistant, aucune entrée-sortie).

Une tête thermostatique lit parfois une température très différente de celle de sa pièce (tête montée sur une nourrice
chaude, par exemple). Quand la maison est en régime, à la fin d'une période Confort, on mesure l'écart entre la
température lue par la tête et celle du thermomètre de la pièce, puis on en déduit le décalage à envoyer à la tête.

Choix de la mesure. La température lue par la tête contient déjà le décalage envoyé. Pour que les mesures restent
comparables quand ce décalage change, on garde l'écart « brut » : (tête - pièce) - décalage actuel de la tête. Le décalage
appris est l'opposé de la médiane des écarts bruts : la tête lirait alors la température de la pièce.

Le moteur figé envoie un seul décalage pour toutes les têtes (celui de la fiche). La colle remplace donc, au moment de
l'appel de service, la valeur envoyée à chaque tête par sa valeur apprise (voir `traiter_appel`). Les valeurs, les bornes
et les âges de mesure sont des constantes nommées ci-dessous."""

import datetime as dt

# Mesures nécessaires avant d'appliquer une valeur, et nombre de mesures gardées pour la médiane.
MESURES_MIN = 3
MESURES_GARDEES = 5
# Pas d'arrondi quand l'entité de décalage de la tête n'en annonce pas, et bornes de repli.
PAS_DEFAUT = 0.5
LIMITES_DEFAUT = (-10.0, 10.0)
# Âge maximal (minutes) de la température de la tête et de celle de la pièce.
AGE_MAX_MIN = 15.0
# Écart maximal (°C) entre la température de la pièce et sa consigne Confort.
TOLERANCE_CONFORT = 0.5
# La pièce doit avoir chauffé au moins JOURS_CHAUFFE_MIN des JOURS_FENETRE derniers jours (aujourd'hui compris).
JOURS_FENETRE = 3
JOURS_CHAUFFE_MIN = 2
# Jours de chauffe gardés par pièce.
JOURS_GARDES = 7
# Tolérance de comparaison d'un décalage lu et d'un décalage voulu.
EPSILON = 0.01

CLE_OPTION = "decalage_appris"      # options["decalage_appris"] = {"actif": bool}


# ------------------------------------------------------------------ activation

def tetes_a_decalage(options, pieces):
    """Têtes réelles dont le décalage peut être appris : [{"tete", "piece", "nom_piece", "decalage_entite", "numero"}].

    `pieces` : {clé: dictionnaire de la pièce}. Sont écartées : les têtes de rôle « consigne » (le moteur ne leur envoie
    jamais de décalage) et toute tête d'un chauffage électrique (têtes virtuelles)."""
    options = options if hasattr(options, "get") else {}
    if options.get("type_chauffage") in ("electrique", "pac"):
        return []
    role_commun = (options.get("tetes") or {}).get("role") or "vanne"
    res = []
    for cle, piece in (pieces or {}).items():
        piece = piece if isinstance(piece, dict) else {}
        if (piece.get("role_tetes") or role_commun) == "consigne":
            continue
        for i, t in enumerate(piece.get("tetes") or [], start=1):
            if isinstance(t, dict) and t.get("entite") and t.get("decalage_entite"):
                res.append({"tete": t["entite"], "piece": cle, "nom_piece": piece.get("nom") or cle,
                            "decalage_entite": t["decalage_entite"], "numero": i, "nom": t.get("nom")})
    return res


def actif(options, tetes):
    """Vrai si l'apprentissage est activé : case cochée dans « Têtes thermostatiques » ; par défaut cochée dès qu'une tête
    a une entité de décalage. `tetes` : sortie de `tetes_a_decalage`."""
    if not tetes:
        return False
    choix = ((options or {}).get(CLE_OPTION) or {}).get("actif") if hasattr(options, "get") else None
    return bool(choix) if isinstance(choix, bool) else True


def case_cochee(options, tetes):
    """Valeur proposée à la case « Apprendre le décalage des têtes »."""
    return actif(options, tetes)


# ------------------------------------------------------------------ mesure

def _jours_recents(jours, aujourdhui):
    """Nombre de jours distincts de `jours` (dates ISO) parmi les JOURS_FENETRE derniers jours, aujourd'hui compris."""
    try:
        fin = dt.date.fromisoformat(aujourdhui)
    except (TypeError, ValueError):
        return 0
    recents = set()
    for j in jours or []:
        try:
            d = dt.date.fromisoformat(j)
        except (TypeError, ValueError):
            continue
        if 0 <= (fin - d).days < JOURS_FENETRE:
            recents.add(d)
    return len(recents)


def noter_chauffe(jours, jour):
    """Liste des jours de chauffe avec `jour` (sans doublon, JOURS_GARDES derniers)."""
    res = list(jours or [])
    if jour not in res:
        res.append(jour)
    res.sort()
    return res[-JOURS_GARDES:]


def ecart_brut(temp_tete, temp_piece, decalage_actuel):
    """Écart de la tête sans l'effet du décalage qu'elle porte : (tête - pièce) - décalage actuel."""
    return round((float(temp_tete) - float(temp_piece)) - float(decalage_actuel), 2)


def evaluer_mesure(*, jours_chauffe, aujourdhui, temp_tete, age_tete_min, temp_piece, age_piece_min, consigne_confort,
                   fenetre_ouverte, decalage_actuel):
    """(écart brut ou None, raison du refus ou None).

    Conditions : la pièce a chauffé au moins 2 des 3 derniers jours ; les deux mesures ont moins de 15 minutes ; la pièce est
    à 0,5 °C de sa consigne Confort ; aucune fenêtre ouverte détectée ; décalage actuel de la tête lisible."""
    if _jours_recents(jours_chauffe, aujourdhui) < JOURS_CHAUFFE_MIN:
        return None, "la pièce n'a pas assez chauffé ces derniers jours"
    for valeur in (temp_tete, temp_piece, consigne_confort, decalage_actuel):
        if valeur is None:
            return None, "une mesure manque"
    for age in (age_tete_min, age_piece_min):
        if age is None or age >= AGE_MAX_MIN:
            return None, "une mesure est trop ancienne"
    if fenetre_ouverte:
        return None, "une fenêtre est ouverte"
    if abs(float(temp_piece) - float(consigne_confort)) > TOLERANCE_CONFORT:
        return None, "la pièce n'est pas à sa température Confort"
    return ecart_brut(temp_tete, temp_piece, decalage_actuel), None


def ajouter_mesure(mesures, jour, valeur):
    """Liste des mesures avec la nouvelle, MESURES_GARDEES dernières seulement."""
    res = [dict(m) for m in mesures or []]
    res.append({"jour": jour, "valeur": round(float(valeur), 2)})
    return res[-MESURES_GARDEES:]


# ------------------------------------------------------------------ valeur apprise

def mediane(valeurs):
    v = sorted(float(x) for x in valeurs)
    n = len(v)
    if n == 0:
        return None
    if n % 2 == 1:
        return v[n // 2]
    return (v[n // 2 - 1] + v[n // 2]) / 2.0


def arrondir_au_pas(valeur, pas, mini, maxi):
    """`valeur` arrondie au pas le plus proche, puis bornée par [mini, maxi]."""
    pas = float(pas) if pas and float(pas) > 0 else PAS_DEFAUT
    arrondi = round(float(valeur) / pas) * pas
    arrondi = max(float(mini), min(float(maxi), arrondi))
    return round(arrondi, 4) + 0.0


def valeur_apprise(mesures, pas=None, mini=None, maxi=None):
    """Décalage appris (opposé de la médiane des écarts bruts, arrondi au pas, borné) ; None sous MESURES_MIN mesures."""
    valeurs = [m["valeur"] for m in (mesures or [])[-MESURES_GARDEES:]]
    if len(valeurs) < MESURES_MIN:
        return None
    bas = LIMITES_DEFAUT[0] if mini is None else mini
    haut = LIMITES_DEFAUT[1] if maxi is None else maxi
    return arrondir_au_pas(-mediane(valeurs), pas or PAS_DEFAUT, bas, haut)


def a_changer(appliquee, apprise, pas=None):
    """Vrai si la valeur apprise remplace la valeur appliquée : première valeur, ou écart d'au moins un pas."""
    if apprise is None:
        return False
    if appliquee is None:
        return True
    pas = float(pas) if pas and float(pas) > 0 else PAS_DEFAUT
    return abs(float(apprise) - float(appliquee)) >= pas - EPSILON


# ------------------------------------------------------------------ appel de service du moteur

def traiter_appel(domaine, service, donnees, entites, appris, fixe_voulu, valeur_actuelle):
    """Adapte l'appel `number.set_value` du moteur sur le décalage d'une tête. Renvoie `donnees` (éventuellement avec la
    valeur apprise) ou None quand l'appel ne doit pas partir.

    - `entites` : ensemble des entités de décalage des têtes ; tout autre appel passe sans changement ;
    - `appris` : {entité de décalage: valeur apprise appliquée} ;
    - `fixe_voulu` : vrai si la personne a saisi un décalage fixe dans « Têtes thermostatiques » ; sinon le moteur reçoit une
      valeur de passage qui n'est jamais envoyée ;
    - `valeur_actuelle` : décalage actuellement affiché pour cette entité (None si inconnu).

    Une tête sans valeur apprise reçoit le décalage fixe de la personne, ou rien. Une tête dont le décalage affiché est déjà
    la valeur apprise ne reçoit rien (le moteur renverrait sinon la même commande à chaque cycle)."""
    if (domaine, service) != ("number", "set_value"):
        return donnees
    cible = (donnees or {}).get("entity_id")
    if not isinstance(cible, str) or cible not in entites:
        return donnees
    valeur = appris.get(cible)
    if valeur is None:
        return donnees if fixe_voulu else None
    if valeur_actuelle is not None and abs(float(valeur_actuelle) - float(valeur)) < EPSILON:
        return None
    nouvelles = dict(donnees)
    nouvelles["value"] = float(valeur)
    return nouvelles


# ------------------------------------------------------------------ affichage

def texte_nombre(valeur):
    """Nombre à la française avec le vrai signe moins : −5,5 ; 0 ; 1,5."""
    v = float(valeur)
    texte = ("%g" % abs(v)).replace(".", ",")
    return ("−" + texte) if v < 0 else texte


def texte_tete(appliquee, mesures):
    """Phrase de l'onglet Pièces pour une tête."""
    n = len(mesures or [])
    if appliquee is None:
        return "Décalage en cours d'apprentissage (%d mesure%s sur %d)" % (n, "s" if n > 1 else "", MESURES_MIN)
    return "Décalage appris : %s °C (%d mesure%s)" % (texte_nombre(appliquee), n, "s" if n > 1 else "")
