#!/usr/bin/env python3
"""Compare deux fichiers Python sans les commentaires ni les docstrings.

Usage : meme_ast.py [--sans-entete] A B. Code de sortie 0 si les arbres syntaxiques sont identiques, 1 sinon.
Option --sans-entete : retire aussi, en tête de chaque fichier, les seules instructions `from ._env import ...`
(l'en-tête d'environnement ajouté aux modules du moteur) ; tout autre ajout ou retrait reste détecté.
Les docstrings (chaîne seule en tête de module, de fonction ou de classe) sont retirées avant la comparaison :
elle prouve qu'un nettoyage de commentaires n'a modifié aucune logique.
"""
import ast
import sys


def sans_docstrings(arbre):
    """Retire les docstrings de tous les modules, fonctions et classes de l'arbre."""
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            corps = noeud.body
            if corps and isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant) \
                    and isinstance(corps[0].value.value, str):
                # Un corps vide serait invalide : on le remplace par `pass` (équivalent d'un corps réduit à sa docstring).
                noeud.body = corps[1:] or [ast.Pass()]
    return arbre


def sans_entete(arbre):
    """Retire les instructions de tête `from ._env import ...` (niveau 1, module `_env`) et rien d'autre."""
    corps = arbre.body
    debut = 0
    if corps and isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant) \
            and isinstance(corps[0].value.value, str):
        debut = 1      # la docstring de module, si elle existe, reste en place
    fin = debut
    while fin < len(corps) and isinstance(corps[fin], ast.ImportFrom) and corps[fin].level == 1 \
            and corps[fin].module == "_env":
        fin += 1
    arbre.body = corps[:debut] + corps[fin:]
    return arbre


def empreinte(chemin, retirer_entete=False):
    with open(chemin, encoding="utf-8-sig") as f:
        arbre = ast.parse(f.read(), chemin)
    if retirer_entete:
        arbre = sans_entete(arbre)
    return ast.dump(sans_docstrings(arbre))


def main(argv):
    args = argv[1:]
    retirer = "--sans-entete" in args
    args = [a for a in args if a != "--sans-entete"]
    if len(args) != 2:
        print("usage : meme_ast.py [--sans-entete] A B")
        return 2
    if empreinte(args[0], retirer) == empreinte(args[1], retirer):
        print("IDENTIQUE (hors commentaires et docstrings)")
        return 0
    print("DIFFÉRENT : la logique n'est pas la même")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
