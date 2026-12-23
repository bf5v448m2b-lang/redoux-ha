"""Banc de non-régression : le rejeu de 48 h (tests/rejouer.py) du code courant doit redonner les références.

Appels de service : identiques (même ordre). Attributs publiés : toutes les clés de la référence doivent être
présentes avec la même valeur ; les clés nouvelles sont ignorées (une évolution peut en ajouter, jamais en changer).
Les références ne contiennent que des empreintes de valeurs (voir `rejouer.masquer`) : en cas d'écart, le chemin
indique où chercher ; relancer le rejeu à la main pour voir les valeurs.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rejouer

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def ecarts(ref, cou, chemin, sortie):
    """Ajoute à `sortie` les différences (clés de `ref` seulement) ; s'arrête à 10 écarts."""
    if len(sortie) >= 10:
        return
    if isinstance(ref, dict):
        if not isinstance(cou, dict):
            sortie.append(chemin + " : dictionnaire attendu")
            return
        for cle in ref:
            if cle not in cou:
                sortie.append(chemin + "/" + cle + " : clé disparue")
            else:
                ecarts(ref[cle], cou[cle], chemin + "/" + cle, sortie)
    elif isinstance(ref, list):
        if not isinstance(cou, list) or len(ref) != len(cou):
            sortie.append(chemin + " : liste différente (longueur)")
            return
        for i in range(len(ref)):
            ecarts(ref[i], cou[i], chemin + "[" + str(i) + "]", sortie)
    elif ref != cou:
        sortie.append(chemin + " : " + repr(ref)[:60] + " devient " + repr(cou)[:60])


for nom in rejouer.FICHES:
    with open(rejouer.chemin_reference(nom), encoding="utf-8") as f:
        reference = json.load(f)
    courant = rejouer.masquer(rejouer.enregistrer(nom))
    check(len(reference["appels"]) > 50, nom + " : référence non vide (%d appels)" % len(reference["appels"]))
    diff = []
    ecarts(reference["appels"], courant["appels"], "appels", diff)
    check(not diff, nom + " : appels de service identiques (%d)%s" % (len(reference["appels"]), " " + str(diff) if diff else ""))
    diff = []
    ecarts(reference["attributs"], courant["attributs"], "attributs", diff)
    check(not diff, nom + " : attributs publiés identiques (%d passages relevés)%s" % (len(reference["attributs"]), " " + str(diff) if diff else ""))

print("RÉSULTAT : " + ("TOUT OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)
