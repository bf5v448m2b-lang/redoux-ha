"""Rend le moteur importable par les bancs, sans exécuter `custom_components/chauffage_predictif/__init__.py`.

Ce fichier d'initialisation de l'intégration importera Home Assistant ; les bancs autonomes (sans Home Assistant)
ne doivent pas en dépendre. On déclare donc les paquets parents comme des paquets vides qui pointent vers les vrais
dossiers (le moteur, lui, est importé normalement). Sous Home Assistant (bancs `tests_ha`), les vrais paquets sont
déjà dans `sys.modules` et ne sont pas touchés.
"""
import importlib
import os
import sys
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DOSSIER_INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")
DOSSIER_MOTEUR = os.path.join(DOSSIER_INTEGRATION, "moteur")
PAQUET = "custom_components.chauffage_predictif.moteur"


def _paquet_vide(nom, dossier):
    if nom not in sys.modules:
        module = types.ModuleType(nom)
        module.__path__ = [dossier]
        sys.modules[nom] = module


def moteur():
    """Renvoie le paquet `moteur` (importe `runtime`, `correspondance`, `chauffage_fiche`… comme sous-modules)."""
    _paquet_vide("custom_components", os.path.join(RACINE, "custom_components"))
    _paquet_vide("custom_components.chauffage_predictif", DOSSIER_INTEGRATION)
    return importlib.import_module(PAQUET)


def runtime():
    moteur()
    return importlib.import_module(PAQUET + ".runtime")


def correspondance():
    moteur()
    return importlib.import_module(PAQUET + ".correspondance")


def chauffage_fiche():
    moteur()
    return importlib.import_module(PAQUET + ".chauffage_fiche")


def charger_module(nom, espace):
    """Charge un module du moteur par le runtime (import standard, sans exec) ; renvoie ses globales.

    `espace` : objets d'environnement du banc (`state`, `service`, `log`, `pyscript`, décorateurs…), éventuellement
    `datetime` (horloge simulée, posée dans le module après chargement), `timedelta` et `math`."""
    r = runtime()
    objets = {}
    for cle in ("state", "service", "log", "task", "pyscript", "time_trigger", "state_trigger", "pyscript_compile"):
        if cle in espace:
            objets[cle] = espace[cle]
    fiche = {}
    if "pyscript" in espace:
        fiche = espace["pyscript"].config.get("chauffage")
    contexte = r.Contexte(fiche, objets=objets)
    module = r.charger_instance(contexte, [nom])[nom]
    globales = module.__dict__
    for cle in espace:
        if cle not in objets and cle != "__name__":
            globales[cle] = espace[cle]      # horloge simulée (`datetime`) et noms d'observation propres au banc
    return globales
