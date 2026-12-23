"""Environnement d'exécution des modules du moteur (noms que pyscript fournissait sans les importer).

Ce module n'a aucun état propre. Les modules du moteur font `from ._env import state, service, ...` : pendant le
chargement d'une instance, `runtime.charger_instance` pose dans `CHARGEMENT` le contexte en cours, et `__getattr__`
renvoie l'objet de CETTE instance (bus, déclencheurs, journal, fiche). Les noms importés sont ainsi liés, dans les
globales de chaque module, aux objets de son instance. Hors chargement, tout accès à ces noms est une erreur.
"""

# Noms fournis par l'environnement (les autres sont refusés).
NOMS = ("state", "service", "log", "task", "pyscript", "time_trigger", "state_trigger", "pyscript_compile")

# Posé par le chargeur (sous son verrou de chargement), remis à None ensuite.
CHARGEMENT = None


def __getattr__(nom):
    if nom.startswith("__"):
        # Protocole d'import (`__path__`, `__spec__`…) : ce ne sont pas des noms d'environnement.
        raise AttributeError(nom)
    if nom not in NOMS:
        raise AttributeError("nom d'environnement inconnu : " + nom)
    if CHARGEMENT is None:
        raise RuntimeError("l'environnement du moteur n'est accessible que pendant le chargement d'une instance")
    return CHARGEMENT.objet(nom)
