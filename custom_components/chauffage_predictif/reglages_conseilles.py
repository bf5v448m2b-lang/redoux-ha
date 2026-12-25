"""Valeurs de départ et valeurs conseillées des réglages chiffrés (module PUR : aucune importation de Home Assistant).

Un réglage naît à sa valeur conseillée (celle validée dans la maison de référence) et non plus à son minimum. Les bornes ne
changent pas : la personne peut régler plus haut ou plus bas. Un réglage qui existe déjà n'est jamais modifié.
Une valeur INFÉRIEURE à la valeur conseillée est signalée (carte du tableau, réparation non bloquante) ; ce n'est jamais
une erreur. Le moteur reste figé : ces valeurs sont posées par la colle (entités `number`)."""

# Valeur de départ à la première création d'un réglage : suffixe de l'entité -> valeur.
DEPART = {
    "confort": 20.5, "eco": 17.0, "absent": 10.5, "hors_gel": 10.0,
    "cycle_min": 15.0, "fenetre_delta": 0.8, "fenetre_duree": 10.0, "attente_solaire": 45.0, "essais_budget_h": 6.0,
}

# Réglages surveillés : (suffixe, libellé d'usage, unité écrite, avertissement). Les consignes et le budget des essais
# ne sont pas surveillés : les régler plus bas est un choix de la personne.
SURVEILLES = (
    ("cycle_min", "Durée minimale d'un cycle", "min",
     "Un cycle court fait démarrer la chaudière plus souvent."),
    ("fenetre_delta", "Baisse fenêtre ouverte", "°C",
     "Une baisse normale de température peut être prise pour une fenêtre ouverte : la chauffe s'arrête à tort."),
    ("fenetre_duree", "Durée fenêtre ouverte", "min",
     "Une baisse normale de température peut être prise pour une fenêtre ouverte : la chauffe s'arrête à tort."),
    ("attente_solaire", "Attente du soleil", "min",
     "Le chauffage peut démarrer alors que le soleil allait suffire."),
)

# Avertissements propres aux radiateurs électriques (ni chaudière ni têtes) : suffixe -> phrase.
AVERTISSEMENT_ELECTRIQUE = {"cycle_min": "Un cycle court fait commuter les relais des radiateurs plus souvent."}


# Réglages sans effet pour une pompe à chaleur : elle module, et le pilote de ses unités a ses propres durées.
SANS_PAC = ("cycle_min",)


def utiles(valeurs, type_chauffage=None):
    """Les réglages qui ont un effet pour ce type de chauffage."""
    return {s: v for s, v in (valeurs or {}).items() if not (type_chauffage == "pac" and s in SANS_PAC)}


def valeur_depart(suffixe, minimum):
    """Valeur d'un réglage à sa première création : la valeur conseillée si elle existe, sinon le minimum."""
    return float(DEPART.get(suffixe, minimum))


def conseillee(suffixe):
    """Valeur conseillée d'un réglage surveillé (None pour les autres)."""
    for s, _l, _u, _a in SURVEILLES:
        if s == suffixe:
            return DEPART[s]
    return None


def texte_nombre(valeur):
    """Nombre écrit à la française : 0,8 ; 15 ; 45."""
    v = float(valeur)
    texte = str(int(v)) if v == int(v) else ("%g" % v)
    return texte.replace(".", ",")


def ecarts(valeurs, electrique=False):
    """Réglages sous leur valeur conseillée. `valeurs` : {suffixe: valeur numérique ou texte} ; `electrique` : phrases des
    radiateurs électriques (qui n'ont pas de chaudière).

    Une valeur absente ou illisible n'est jamais signalée. Renvoie une liste de dictionnaires
    `{"suffixe", "libelle", "valeur", "conseillee", "unite", "avertissement", "texte"}` dans l'ordre de `SURVEILLES`."""
    res = []
    for suffixe, libelle, unite, avertissement in SURVEILLES:
        try:
            v = float((valeurs or {}).get(suffixe))
        except (TypeError, ValueError):
            continue
        c = DEPART[suffixe]
        if electrique:
            avertissement = AVERTISSEMENT_ELECTRIQUE.get(suffixe, avertissement)
        if v < c:
            texte = "%s : %s %s (valeur conseillée : %s %s). %s" % (libelle, texte_nombre(v), unite, texte_nombre(c), unite,
                                                                  avertissement)
            res.append({"suffixe": suffixe, "libelle": libelle, "valeur": v, "conseillee": c, "unite": unite,
                        "avertissement": avertissement, "texte": texte})
    return res


def liste_texte(valeurs, electrique=False):
    """Liste à puces des réglages sous leur valeur conseillée ('' s'il n'y en a aucun)."""
    return "\n".join("- " + e["texte"] for e in ecarts(valeurs, electrique))


def probleme(valeurs, electrique=False):
    """Réparation « réglage plus bas que conseillé » (liste vide s'il n'y a rien à signaler), au format de `controles`."""
    liste = liste_texte(valeurs, electrique)
    if liste == "":
        return []
    return [{"id": "reglage_sous_conseil", "cle": "reglage_sous_conseil", "corrigeable": False, "gravite": "avertissement",
             "marqueurs": {"liste": liste}, "data": {}}]
