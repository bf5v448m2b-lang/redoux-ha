"""Réglages depuis le tableau de bord : logique pure (sans Home Assistant).

Validation des noms de zone, libellés des listes de zones, et renommage des événements du calendrier quand le nom
court d'une zone change. Le titre lu par le moteur est « CODE - mode » (voir `moteur/calendrier.py`, `parse_message` :
séparation au premier tiret, code comparé en majuscules, mode reconnu parmi Confort, Éco, Absent, Hors-gel)."""
from . import config_modele, flux_pur

# Fenêtre de recherche des événements à renommer (jours avant / après aujourd'hui) : large, pour trouver les séries
# répétées et les absences posées à l'avance. Choix de la spécification C2.
FENETRE_AVANT_J = 7
FENETRE_APRES_J = 60

# Longueur maximale du nom d'une zone (le champ texte de l'entité).
NOM_ZONE_MAX = 40

# Modes reconnus après le tiret, comme `MODE_TITRES` du moteur (majuscules, accents retirés, « - », « _ » et espaces ignorés).
MODES_RECONNUS = ("CONFORT", "ECO", "ABSENT", "HORSGEL")
_TIRETS = ("–", "—", "−")


def _normaliser_tirets(texte):
    """Remplace les tirets typographiques par « - » (même longueur : les positions restent valides)."""
    for t in _TIRETS:
        texte = texte.replace(t, "-")
    return texte


def mode_reconnu(texte):
    """Vrai si `texte` (ce qui suit le premier tiret du titre) est un mode que le moteur reconnaît."""
    cle = str(texte).upper()
    for accent in ("É", "È", "Ê"):
        cle = cle.replace(accent, "E")
    for sep in ("-", "_", " "):
        cle = cle.replace(sep, "")
    return cle in MODES_RECONNUS


def decouper_titre(titre):
    """(code en majuscules, texte du mode tel qu'écrit) d'un titre « CODE - mode » dont le mode est reconnu ; sinon None."""
    if titre is None:
        return None
    texte = str(titre)
    norm = _normaliser_tirets(texte)
    i = norm.find("-")
    if i < 0:
        return None
    code = norm[:i].strip().upper()
    mode = texte[i + 1:].strip()
    if not code or not mode_reconnu(_normaliser_tirets(mode)):
        return None
    return code, mode


def nouveau_titre(titre, ancien, nouveau):
    """Nouveau titre si `titre` est exactement « ANCIEN - <mode reconnu> » (casse du code indifférente, comme le
    moteur) ; None pour tout autre événement (il n'est jamais touché)."""
    coupe = decouper_titre(titre)
    if coupe is None or coupe[0] != str(ancien).upper():
        return None
    return "%s - %s" % (nouveau, coupe[1])


def fusionner_renommage(en_attente, ancien, nouveau):
    """Liste [{"ancien", "nouveau"}] mise à jour après un changement de repère calendrier `ancien` -> `nouveau`.

    Un renommage déjà en attente qui aboutissait à `ancien` est prolongé (A->B puis B->C devient A->C) ; s'il boucle
    (A->B puis B->A), il disparaît."""
    res = []
    prolonge = False
    for r in en_attente or []:
        if str(r["nouveau"]).upper() == str(ancien).upper():
            prolonge = True
            if str(r["ancien"]).upper() != str(nouveau).upper():
                res.append({"ancien": r["ancien"], "nouveau": nouveau})
        else:
            res.append({"ancien": r["ancien"], "nouveau": r["nouveau"]})
    if not prolonge and str(ancien).upper() != str(nouveau).upper():
        res.append({"ancien": ancien, "nouveau": nouveau})
    return res


def phrase_renommage(ancien, nouveau, nombre):
    """Phrase affichée (notification et carte du tableau)."""
    if nombre is None:           # calendrier pas encore lisible : on ne devine pas le nombre
        suite = "Des événements du calendrier peuvent commencer par « %s - »." % ancien
    elif nombre == 0:
        suite = "Aucun événement du calendrier ne commence par « %s - »." % ancien
    elif nombre == 1:
        suite = "1 événement du calendrier commence par « %s - »." % ancien
    else:
        suite = "%d événements du calendrier commencent par « %s - »." % (nombre, ancien)
    return "Le repère calendrier %s est devenu %s. %s" % (ancien, nouveau, suite)


def phrase_resultat(nombre):
    return "1 événement renommé." if nombre == 1 else "%d événements renommés." % nombre


# ------------------------------------------------------------------ validation des noms de zone

def valider_nom_court(valeur, zones, code_actuel):
    """(code normalisé, message d'erreur ou None). `zones` : [{"code", "nom", "pieces"}]. Les minuscules sont mises en
    majuscules ; tout autre caractère que A-Z, 0-9 et _ est refusé."""
    code = str(valeur or "").strip().upper()
    if not code:
        return code, "Le repère calendrier ne peut pas être vide."
    autres = [z["code"] for z in zones if z["code"] != code_actuel]
    err = flux_pur.valider_zone({"nom": "", "code": code, "pieces": ["x"]}, autres, code_actuel)
    if err.get("code") == "code_invalide":
        return code, ("Ce repère calendrier ne convient pas : majuscules, chiffres et _ seulement, %d caractères au plus."
                      % config_modele.CODE_ZONE_MAX)
    if err.get("code") == "code_en_double":
        return code, "Ce repère calendrier est déjà pris par une autre zone : choisissez-en un autre."
    return code, None


def valider_nom_zone(valeur):
    """(nom nettoyé, message d'erreur ou None)."""
    nom = " ".join(str(valeur or "").split())
    if not nom:
        return nom, "Le nom de la zone ne peut pas être vide."
    if len(nom) > NOM_ZONE_MAX:
        return nom, "Le nom de la zone est trop long : %d caractères au plus." % NOM_ZONE_MAX
    return nom, None


def libelles_zones(zones):
    """{libellé: code} des choix d'une liste de zones ; deux zones de même nom : le repère calendrier est ajouté."""
    noms = {}
    for z in zones:
        noms[z["nom"]] = noms.get(z["nom"], 0) + 1
    res = {}
    for z in zones:
        libelle = z["nom"] if noms[z["nom"]] == 1 else "%s (%s)" % (z["nom"], z["code"])
        res[libelle] = z["code"]
    return res


def zone_de_piece(zones, cle):
    """Code de la zone qui contient la pièce `cle`, ou None."""
    for z in zones:
        if cle in (z.get("pieces") or []):
            return z["code"]
    return None


def zones_apres_deplacement(zones, cle, code_dest):
    """[(code, nouvelle liste de pièces)] à enregistrer pour ranger `cle` dans `code_dest` (une pièce n'est que dans
    une zone : elle est retirée de l'autre). Même logique que l'écran de reconfiguration d'une zone."""
    destination = None
    for z in zones:
        if z["code"] == code_dest:
            destination = z
    if destination is None:
        return []
    choisies = list(destination.get("pieces") or [])
    if cle not in choisies:
        choisies.append(cle)
    changes = []
    if choisies != list(destination.get("pieces") or []):
        changes.append((code_dest, choisies))
    changes.extend(flux_pur.autres_zones_apres_deplacement(zones, code_dest, choisies))
    return changes


# ------------------------------------------------------------------ prix du kWh

PRIX_MIN = 0.01      # mêmes bornes que le champ de l'assistant (`flux_pur.f_options`)
PRIX_MAX = 2.0


def prix_valide(valeur):
    """(prix arrondi au millième, message d'erreur ou None)."""
    try:
        prix = round(float(valeur), 3)
    except (TypeError, ValueError):
        return None, "Le prix du kWh doit être un nombre."
    if not PRIX_MIN <= prix <= PRIX_MAX:
        return None, "Le prix du kWh doit être compris entre %s et %s €." % (PRIX_MIN, PRIX_MAX)
    return prix, None
