#!/usr/bin/env python3
"""Vérifie qu'aucune donnée propre à une installation n'est présente dans le dépôt.

Parcourt tous les fichiers (contenus, noms de fichiers et de dossiers), hors `.git/`, `local/`, `maison.yaml`
et `__pycache__/`. Deux familles de contrôles :
- motifs génériques publiés (adresses IP, courriels, identifiants radio, dates, chemins, jetons, téléphones, récit) ;
- liste noire privée (fichier de termes, un par ligne), absente chez un utilisateur : option `--motifs-seuls`.

Sortie : `fichier:ligne : règle : extrait`. Code de sortie : 0 rien, 1 au moins un résultat, 2 liste noire absente.
Aucune exception en ligne : seules les entrées de `outils/liste_blanche.txt` sont tolérées.
"""
import argparse
import os
import re
import subprocess
import sys
import unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIERS_IGNORES = {".git", "local", "__pycache__"}
FICHIERS_IGNORES = {"maison.yaml"}
MOIS = "janvier|janv|février|fevrier|mars|avril|mai|juin|juillet|juil|août|aout|septembre|sept|octobre|novembre|décembre|decembre"
# Ce fichier contient des noms de variables d'environnement : l'assemblage évite de se détecter lui-même.
JETON_ENV = "(SUPERVISOR" + "_TOKEN|HA" + "_TOKEN)"

# (nom de la règle, expression, drapeaux). Les règles de casse (lots, numéros) restent sensibles à la casse.
# Les motifs de date ne visent que la période courante (années 15 à 39 de ce siècle) : les bancs décalent leurs horloges bien au-delà.
MOTIFS = [
    ("ipv4", r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.]*\d)", 0),
    ("ipv6", r"\b(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}\b", re.I),
    ("courriel", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", 0),
    ("identifiant radio", r"(?:[0-9a-f]{2}[:-]){5,7}[0-9a-f]{2}|0x[0-9a-f]{16}", re.I),
    ("latitude", r"\b(4[1-9]|5[01])[.,]\d{3,}", 0),
    ("date iso", r"20(1[5-9]|[23]\d)-\d\d-\d\d", 0),
    ("date jj/mm/aa", r"\d{1,2}/\d{1,2}/(20)?(1[5-9]|[23]\d)\b", 0),
    ("date jj/mm", r"\b[0-3]?\d/[01]\d\b(?!/\d)", 0),
    ("date premier du mois", r"\ble 1er\b", re.I),
    ("date jour mois", r"\b\d{1,2} (" + MOIS + r")\b", re.I),
    ("année", r"\b20(1[5-9]|[23]\d)\b(?!\.\d)", 0),  # pas un numéro de version (ex. HA 20xx.12.0)
    ("chemin windows", r"(?<![^\W\d_])[A-Za-z]:\\", 0),
    ("chemin réseau", r"\\\\[\w.-]+\\", 0),
    ("chemin utilisateur", r"/Users/\w+|/home/\w+", 0),
    ("jeton jwt", r"eyJ[\w-]{10,}\.", 0),
    ("jeton long", r"[A-Za-z0-9+/_-]{40,}", 0),
    ("jeton d'environnement", JETON_ENV + r"=\s*[A-Za-z0-9._-]{12,}", 0),
    ("téléphone", r"(\+33|\b0[1-9])([ .]?\d\d){4}", 0),
    ("récit", r"(demande|décision|règle|choix|accord|valeur|souhait)s? (de|par) l['’]utilisateur", re.I),
    ("récit", r"l['’]utilisateur (a|veut|préfère|demande)", re.I),
    ("récit", r"\b[Ll]ots? [A-Z]\b", 0),
    ("récit", r"\bn° ?\d+\b", 0),
]
MOTIFS_COMPILES = [(n, re.compile(p, f)) for n, p, f in MOTIFS]
ENTITE = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")


def plat(t):
    """Minuscules et accents retirés (les séparateurs restent)."""
    t = unicodedata.normalize("NFKD", str(t).lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def normaliser(t):
    """Minuscules, accents retirés, « - », « _ » et espaces équivalents."""
    return re.sub(r"[-_\s]+", " ", plat(t)).strip()


def lire_termes(chemin):
    termes = []
    if chemin and os.path.isfile(chemin):
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                l = l.strip()
                if l and not l.startswith("#"):
                    termes.append(l)
    return termes


def fichiers_a_verifier(racine):
    """Liste des chemins relatifs (fichiers et dossiers) à contrôler."""
    sortie = []
    for dossier, sous, noms in os.walk(racine):
        sous[:] = sorted(d for d in sous if d not in DOSSIERS_IGNORES)
        for d in sous:
            sortie.append((os.path.relpath(os.path.join(dossier, d), racine), True))
        for n in sorted(noms):
            if n in FICHIERS_IGNORES:
                continue
            sortie.append((os.path.relpath(os.path.join(dossier, n), racine), False))
    return sortie


class Verificateur:
    def __init__(self, racine, termes, blancs, avec_liste_noire):
        self.racine = racine
        self.blancs = [plat(b) for b in blancs]
        self.resultats = []
        self.vus = set()
        self.entites = {}
        self.noms = {}
        self.permis = []                             # « =mot » dans la liste privée : mot courant d'une autre langue, à ne pas confondre
        if avec_liste_noire:
            for t in termes:
                if t.startswith("="):
                    self.permis.append(normaliser(t[1:]))
                elif ENTITE.fullmatch(plat(t)):
                    self.entites[plat(t)] = t
                else:
                    n = normaliser(t)
                    if n:
                        self.noms[n] = t

    def tolere(self, texte):
        t = plat(texte)
        for b in self.blancs:
            if b in t:
                return True
        return False

    def signaler(self, fichier, ligne, regle, extrait):
        cle = (fichier, ligne, regle)
        if cle in self.vus:
            return
        self.vus.add(cle)
        self.resultats.append("%s:%d : %s : %s" % (fichier, ligne, regle, extrait.strip()[:100]))

    def verifier_texte(self, fichier, lignes, decalage=1):
        """Applique motifs génériques et liste noire à une liste de lignes."""
        for i, ligne in enumerate(lignes):
            for nom, motif in MOTIFS_COMPILES:
                for m in motif.finditer(ligne):
                    trouve = m.group(0)
                    if nom == "jeton long" and not (re.search(r"[A-Za-z]", trouve) and re.search(r"\d", trouve)):
                        continue  # ligne de séparation ou identifiant sans chiffre : pas un jeton
                    if self.tolere(trouve):
                        continue
                    self.signaler(fichier, i + decalage, nom, ligne)
                    break
        if not (self.entites or self.noms):
            return
        planes = [plat(l) for l in lignes]
        tout_plat = "\n".join(planes)
        for t, original in self.entites.items():
            if t not in tout_plat or self.tolere(t):
                continue
            motif = re.compile(r"(?<![\w.])" + re.escape(t) + r"(?![\w])")
            for i, l in enumerate(planes):
                if t in l and motif.search(l):
                    self.signaler(fichier, i + decalage, "liste noire (entité)", lignes[i])
        normes = [normaliser(l) for l in lignes]
        if self.permis:
            courants = re.compile(r"\b(?:%s)\b" % "|".join([re.escape(m) for m in self.permis]))
            normes = [courants.sub(" ", l) for l in normes]
        tout_norme = "\n".join(normes)
        for n in self.noms:
            if n not in tout_norme or self.tolere(n):
                continue
            for i, l in enumerate(normes):
                if n in l:
                    self.signaler(fichier, i + decalage, "liste noire", lignes[i])

    def icone_png_sobre(self, rel, est_dossier):
        """Vrai pour une icône PNG de dossier `brand/` qui ne contient que les blocs d'image (IHDR, IDAT, IEND) : aucun bloc
        de texte ni de métadonnées ne peut y cacher un nom ou un chemin. Seule exception aux fichiers binaires."""
        if est_dossier or not re.search(r"(^|/)brand/[\w@.-]+\.png$", rel):
            return False
        try:
            with open(os.path.join(self.racine, rel), "rb") as f:
                brut = f.read()
        except OSError:
            return False
        if not brut.startswith(b"\x89PNG\r\n\x1a\n"):
            return False
        position = 8
        while position + 8 <= len(brut):
            taille = int.from_bytes(brut[position:position + 4], "big")
            if brut[position + 4:position + 8] not in (b"IHDR", b"IDAT", b"IEND"):
                return False
            position += 12 + taille
        return position == len(brut)

    def parcourir(self):
        for rel, est_dossier in fichiers_a_verifier(self.racine):
            if self.icone_png_sobre(rel, est_dossier):
                continue
            # Nom du fichier ou du dossier (ligne 0).
            self.verifier_texte(rel, [os.path.basename(rel)], decalage=0)
            if est_dossier:
                continue
            chemin = os.path.join(self.racine, rel)
            try:
                with open(chemin, "rb") as f:
                    brut = f.read()
            except OSError:
                self.signaler(rel, 0, "illisible", rel)
                continue
            try:
                if b"\x00" in brut:
                    raise UnicodeDecodeError("utf-8", b"", 0, 1, "binaire")
                texte = brut.decode("utf-8")
            except UnicodeDecodeError:
                self.signaler(rel, 0, "fichier binaire", rel)
                continue
            self.verifier_texte(rel, texte.split("\n"))

    def verifier_git(self):
        """Auteurs, courriels et messages de tous les commits."""
        try:
            sortie = subprocess.run(
                ["git", "-C", self.racine, "log", "--all", "--format=%H%n%an%n%ae%n%cn%n%ce%n%B%n=====FIN"],
                capture_output=True, text=True, check=True).stdout
        except Exception as exc:
            self.signaler("git", 0, "git illisible", type(exc).__name__)
            return
        for bloc in sortie.split("=====FIN"):
            lignes = bloc.strip("\n").split("\n")
            if lignes and lignes[0].strip():
                self.verifier_texte("git:" + lignes[0][:8], lignes[1:], decalage=1)


def verifier(racine, liste_noire=None, liste_manuelle=None, motifs_seuls=False, git=False):
    """Retourne (code, résultats)."""
    blancs = lire_termes(os.path.join(ICI, "liste_blanche.txt"))
    termes = []
    if not motifs_seuls:
        principale = liste_noire
        if not principale or not os.path.isfile(principale):
            return 2, ["liste noire absente : %s" % (principale or "(non définie)")]
        termes = lire_termes(principale)
        if liste_manuelle is None:
            liste_manuelle = os.path.join(os.path.dirname(principale), "liste_noire_manuelle.txt")
        termes += lire_termes(liste_manuelle)
    v = Verificateur(racine, termes, blancs, not motifs_seuls)
    v.parcourir()
    if git:
        v.verifier_git()
    return (1 if v.resultats else 0), v.resultats


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--racine", default=os.path.dirname(ICI))
    p.add_argument("--liste-noire", default=None)
    p.add_argument("--motifs-seuls", action="store_true", help="sans liste noire (pour qui n'en a pas)")
    p.add_argument("--git", action="store_true", help="vérifie aussi les auteurs, courriels et messages des commits")
    a = p.parse_args(argv)
    racine = os.path.abspath(a.racine)
    liste = a.liste_noire or os.environ.get("LISTE_NOIRE") or os.path.join(racine, "..", "partage_prive", "liste_noire.txt")
    code, resultats = verifier(racine, os.path.abspath(liste), None, a.motifs_seuls, a.git)
    for r in resultats:
        print(r)
    if code == 0:
        print("Confidentialité : 0 résultat")
    elif code == 1:
        print("Confidentialité : %d résultat(s)" % len(resultats))
    return code


if __name__ == "__main__":
    sys.exit(main())
