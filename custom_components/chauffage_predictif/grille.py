"""Grille horaire de la semaine par zone (logique pure, sans Home Assistant).

Une grille donne, pour chaque jour, 48 cases de 30 minutes : '1' = Confort, '0' = Éco. Le lundi sert de référence à
mardi-vendredi, le samedi au dimanche : un jour qui suit sa référence la recopie à chaque modification ; dès qu'il est
modifié à la main, il ne suit plus (jusqu'à `resuivre`). `periodes` convertit la grille en périodes Confort et Éco qui
couvrent les 24 h de chaque jour (le moteur met une zone sans événement en hors-gel avec alerte : l'Éco est donc écrit)."""
import copy

from . import calendrier_modele as cm

NB_CASES = 48                       # cases par jour (une case = 30 minutes)
MINUTES_PAR_CASE = 24 * 60 // NB_CASES

# Jour qui suit -> son jour de référence (le lundi pour mardi à vendredi, le samedi pour le dimanche).
REFERENCE = {"mardi": "lundi", "mercredi": "lundi", "jeudi": "lundi", "vendredi": "lundi", "dimanche": "samedi"}
JOURS_SUIVANTS = list(REFERENCE)


def _vide_jour():
    return "0" * NB_CASES


def grille_vide():
    """Grille sans case cochée ; tous les jours suivent leur référence."""
    return {"jours": {jour: _vide_jour() for jour in cm.JOURS}, "suit": {jour: True for jour in JOURS_SUIVANTS},
            "modele_de": None}


def _copie(grille):
    return copy.deepcopy(grille)


def appliquer(grille, jour, cases):
    """Nouvelle grille où `jour` vaut `cases` (48 caractères '0'/'1'). Fonction pure : `grille` n'est pas modifiée.

    Lundi : mardi à vendredi qui suivent sont mis à jour ; samedi : le dimanche s'il suit. Un jour qui suit et dont
    les cases diffèrent de sa référence ne suit plus."""
    if jour not in cm.JOURS:
        raise ValueError("jour inconnu : %r" % (jour,))
    if not isinstance(cases, str) or len(cases) != NB_CASES or set(cases) - {"0", "1"}:
        raise ValueError("un jour compte %d cases '0' ou '1'" % NB_CASES)
    res = _copie(grille)
    res["jours"][jour] = cases
    if jour in REFERENCE:
        if cases != res["jours"][REFERENCE[jour]]:
            res["suit"][jour] = False
    else:
        for suivant, reference in REFERENCE.items():
            if reference == jour and res["suit"].get(suivant):
                res["jours"][suivant] = cases
    return res


def resuivre(grille, jour):
    """Le jour suit de nouveau sa référence et en reçoit les cases. Sans effet pour un jour qui n'a pas de référence."""
    res = _copie(grille)
    if jour in REFERENCE:
        res["suit"][jour] = True
        res["jours"][jour] = res["jours"][REFERENCE[jour]]
    return res


def depuis_heures(semaine):
    """Grille depuis `{jour: [heures entières de Confort]}` (forme de `calendrier_modele.semaines_type`) : une heure h
    coche les deux demi-heures 2h et 2h+1. Lundi et samedi sont posés en premier : mardi à vendredi et dimanche qui
    leur ressemblent continuent de les suivre."""
    res = grille_vide()
    for jour in ["lundi", "samedi"] + [j for j in cm.JOURS if j not in ("lundi", "samedi")]:
        heures = cm.heures_valides((semaine or {}).get(jour))
        cases = "".join("1" if (i // 2) in heures else "0" for i in range(NB_CASES))
        res = appliquer(res, jour, cases)
    return res


def proposee():
    """Semaine proposée tant qu'aucune grille n'est enregistrée : la « semaine de travail » de `calendrier_modele`
    (lundi-vendredi 6-8 h et 17-22 h, samedi-dimanche 8-22 h)."""
    return depuis_heures(cm.semaines_type(cm.MODELE_SEMAINE_TRAVAIL))


def copie_modele(grille_source, code_source):
    """Copie indépendante de `grille_source`, marquée comme modèle venant de la zone `code_source`."""
    res = _copie(grille_source)
    res["modele_de"] = code_source
    return res


def _heure(case):
    minutes = (case * MINUTES_PAR_CASE) % (24 * 60)          # la case 48 (minuit de fin) s'écrit 00:00
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def periodes(grille):
    """{jour: [(mode, début « HH:MM », fin « HH:MM »)]} : périodes Confort et Éco qui couvrent les 24 h sans trou.

    Les cases contiguës de même mode sont fusionnées ; la fin 24:00 est notée « 00:00 » (le lendemain), comme dans
    `calendrier_modele`. Une période ne passe pas minuit."""
    res = {}
    for jour in cm.JOURS:
        cases = grille["jours"][jour]
        liste = []
        debut = 0
        for i in range(1, NB_CASES + 1):
            if i == NB_CASES or cases[i] != cases[debut]:
                mode = cm.MODE_CONFORT if cases[debut] == "1" else cm.MODE_ECO
                liste.append((mode, _heure(debut), _heure(i)))
                debut = i
        res[jour] = liste
    return res


def nombre_periodes(grille):
    """Nombre total de périodes (donc d'événements écrits dans le calendrier) de la grille."""
    return sum(len(p) for p in periodes(grille).values())


def valider(grille):
    """Liste de phrases lisibles décrivant ce qui ne va pas dans la grille ; vide si elle est correcte."""
    if not isinstance(grille, dict) or not isinstance(grille.get("jours"), dict):
        return ["Le programme est illisible : rouvrez-le et recommencez."]
    erreurs = []
    for jour in cm.JOURS:
        cases = grille["jours"].get(jour)
        if cases is None:
            erreurs.append("Il manque le jour : %s." % jour)
        elif not isinstance(cases, str) or len(cases) != NB_CASES:
            erreurs.append("Le %s doit avoir %d cases (demi-heures)." % (jour, NB_CASES))
        elif set(cases) - {"0", "1"}:
            erreurs.append("Le %s contient autre chose que des cases cochées ou vides." % jour)
    suit = grille.get("suit")
    if not isinstance(suit, dict):
        erreurs.append("Le programme ne dit pas quels jours suivent lundi et samedi.")
    else:
        for jour in JOURS_SUIVANTS:
            if not isinstance(suit.get(jour), bool):
                erreurs.append("Le programme ne dit pas si %s suit un autre jour." % jour)
    return erreurs


def normaliser(grille):
    """Grille propre (copie) : champs complétés ; lève ValueError (phrases de `valider`) si elle est inutilisable."""
    erreurs = valider(grille)
    if erreurs:
        raise ValueError(" ".join(erreurs))
    res = _copie(grille)
    res["modele_de"] = grille.get("modele_de") if isinstance(grille.get("modele_de"), str) else None
    res["jours"] = {jour: grille["jours"][jour] for jour in cm.JOURS}
    res["suit"] = {jour: grille["suit"][jour] for jour in JOURS_SUIVANTS}
    return res
