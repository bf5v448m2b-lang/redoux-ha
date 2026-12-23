"""Version et empreinte du code chargé (module PUR : aucune importation de Home Assistant).

Au démarrage de HA, l'intégration relève les octets de tous ses fichiers `.py` (instantané). À chaque (re)chargement
de l'entrée, on relit le disque et on compare : une mise à jour posée sur le disque pendant que HA tourne est ainsi
détectée.

Classement du disque par rapport à l'instantané du démarrage :
- `identique` : rien n'a changé ;
- `moteur_seul` : seuls les 11 modules du moteur ont changé ; ils sont relus du disque à chaque rechargement de
  l'entrée, la mise à jour s'applique donc sans redémarrer HA ;
- `colle_ou_fiche` : un autre fichier a changé (colle de l'intégration, runtime, `chauffage_fiche`) : Python garde
  l'ancienne version en mémoire jusqu'au redémarrage de HA ; les modules du moteur sont alors chargés depuis
  l'instantané pour rester cohérents avec elle (P13), et la réparation « redémarrage nécessaire » est levée.
"""
import hashlib
import os
import pathlib

# Dossier du paquet de l'intégration (celui dont on relève les fichiers).
DOSSIER_PAQUET = os.path.dirname(os.path.abspath(__file__))

IDENTIQUE = "identique"
MOTEUR_SEUL = "moteur_seul"
COLLE_OU_FICHE = "colle_ou_fiche"

# Les 11 modules du moteur chargés depuis le disque à chaque instance (même liste et même ordre que `runtime.ORDRE`,
# vérifié par `tests/test_version_code.py`). `chauffage_fiche` n'en fait pas partie : il est importé une fois par
# processus.
MODULES_MOTEUR = ("fiche", "calendrier", "collecte", "garde_apprentissage", "regulateur", "apprentissage",
                  "modele_dalle", "garde_fou", "gaz", "piles", "essais")

# Longueur de l'empreinte du moteur publiée (début du SHA-256 en hexadécimal).
LONGUEUR_EMPREINTE_PUBLIEE = 16


def chemin_module(nom):
    """Chemin relatif (séparateur « / ») du fichier d'un module du moteur."""
    return "moteur/%s.py" % nom


def _chemins_moteur():
    res = []
    for nom in MODULES_MOTEUR:
        res.append(chemin_module(nom))
    return res


def _global(par_fichier, chemins):
    h = hashlib.sha256()
    for chemin in sorted(chemins):
        if chemin in par_fichier:
            h.update(("%s\0%s\n" % (chemin, par_fichier[chemin])).encode("utf-8"))
    return h.hexdigest()


def empreintes(fichiers):
    """Empreintes SHA-256 de `fichiers` {chemin relatif: octets} : `fichiers` (par fichier), `globale` (tous les
    fichiers) et `moteur` (les 11 modules du moteur seulement)."""
    par_fichier = {}
    for chemin in fichiers:
        par_fichier[chemin] = hashlib.sha256(fichiers[chemin]).hexdigest()
    return {"fichiers": par_fichier, "globale": _global(par_fichier, list(par_fichier)),
            "moteur": _global(par_fichier, _chemins_moteur())}


def classer(demarrage, disque):
    """Classe le disque par rapport au démarrage ; les deux arguments sont des résultats de `empreintes`."""
    a = demarrage["fichiers"]
    b = disque["fichiers"]
    moteur = _chemins_moteur()
    seulement_moteur = True
    different = False
    for chemin in set(a) | set(b):
        if a.get(chemin) != b.get(chemin):
            different = True
            if chemin not in moteur:
                seulement_moteur = False
    if not different:
        return IDENTIQUE
    return MOTEUR_SEUL if seulement_moteur else COLLE_OU_FICHE


def lire_fichiers(dossier):
    """Octets de tous les `.py` sous `dossier` {chemin relatif: octets}. Lit le disque : à appeler dans l'exécuteur."""
    res = {}
    for racine, sous_dossiers, noms in os.walk(dossier):
        sous_dossiers[:] = [d for d in sous_dossiers if d != "__pycache__"]
        for nom in noms:
            if nom.endswith(".py"):
                complet = os.path.join(racine, nom)
                res[os.path.relpath(complet, dossier).replace(os.sep, "/")] = pathlib.Path(complet).read_bytes()
    return res


def sources_moteur(fichiers):
    """Sous-ensemble de `fichiers` limité aux 11 modules du moteur (octets à passer à `charger_instance`)."""
    res = {}
    for chemin in _chemins_moteur():
        if chemin in fichiers:
            res[chemin] = fichiers[chemin]
    return res


def infos(version_integration, classement, empreinte_moteur):
    """Informations publiées (diagnostics, `lire_etat`) : version, empreinte du moteur chargé, redémarrage nécessaire."""
    return {"version_integration": version_integration,
            "empreinte_moteur": empreinte_moteur[:LONGUEUR_EMPREINTE_PUBLIEE],
            "redemarrage_necessaire": classement == COLLE_OU_FICHE}
