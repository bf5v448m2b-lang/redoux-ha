"""Banc de outils/verif_confidentialite.py et outils/meme_ast.py (fichiers temporaires, sans réseau)."""
import os
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
OUTILS = os.path.join(ICI, "..", "outils")
sys.path.insert(0, OUTILS)
import verif_confidentialite as vc

ok = True


def check(condition, message):
    global ok
    print(("OK  " if condition else "ÉCHEC ") + message)
    if not condition:
        ok = False


def ecrire(dossier, nom, contenu, mode="w"):
    chemin = os.path.join(dossier, nom)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, mode) as f:
        f.write(contenu)
    return chemin


def regles(dossier, **kw):
    code, res = vc.verifier(dossier, **kw)
    return code, res


# Valeurs sensibles assemblées au vol : ce banc ne doit pas se faire détecter lui-même.
CAS = {
    "ipv4": "adresse " + ".".join(["10", "1", "2", "3"]),
    "ipv6": "a " + ":".join(["2001", "db8", "85a3", "0", "0", "8a2e", "370", "7334"]),
    "courriel": "mail " + "jean" + "@" + "exemple.fr",
    "identifiant radio": "ieee " + ":".join(["00", "12", "4b", "00", "1f", "2a", "3c", "4d"]),
    "latitude": "lat " + "47" + ".123456",
    "date iso": "le " + "-".join(["20" + "31", "04", "05"]),
    "date jj/mm/aa": "vu " + "/".join(["12", "03", "20" + "30"]),
    "date jj/mm": "le " + "/".join(["24", "12"]),
    "date jour mois": "le " + "14 " + "juillet",
    "année": "depuis " + "20" + "26",
    "chemin windows": "C" + ":" + "\\Users",
    "chemin utilisateur": "/" + "home/" + "paul",
    "jeton jwt": "eyJ" + "hbGciOiJIUzI1NiJ9" + ".x",
    "jeton long": "a1" + "B" * 45,
    "jeton d'environnement": "SUPERVISOR" + "_TOKEN=" + "abcdefghij123456",
    "téléphone": "tel " + " ".join(["06", "12", "34", "56", "78"]),
    "récit": "règle de " + "l'utilisateur",
}

with tempfile.TemporaryDirectory() as tmp:
    propre = os.path.join(tmp, "propre")
    ecrire(propre, "a.py", "x = 1  # rien à signaler\n")
    code, res = regles(propre, motifs_seuls=True)
    check(code == 0 and not res, "dépôt propre : code 0, aucun résultat")

    # Chaque motif générique est détecté.
    for nom, texte in CAS.items():
        d = os.path.join(tmp, "m_" + nom.replace(" ", "_").replace("'", "").replace("/", "_"))
        ecrire(d, "f.txt", "avant\n" + texte + "\n")
        code, res = regles(d, motifs_seuls=True)
        check(code == 1 and any(": " + nom + " :" in r and ":2 :" in r for r in res), "motif détecté : %s" % nom)

    # Liste blanche : une IP de documentation est tolérée.
    d = os.path.join(tmp, "blanche")
    ecrire(d, "f.txt", "serveur " + ".".join(["192", "0", "2", "7"]) + "\n")
    code, res = regles(d, motifs_seuls=True)
    check(code == 0, "liste blanche respectée (adresse de documentation)")

    # Fichier binaire : bloquant.
    d = os.path.join(tmp, "binaire")
    ecrire(d, "i.png", b"\x89PNG\x00\x01".decode("latin-1").encode("latin-1"), mode="wb")
    code, res = regles(d, motifs_seuls=True)
    check(code == 1 and any("binaire" in r for r in res), "fichier binaire bloquant")

    # Icône PNG de brand/ : tolérée si elle ne contient que des blocs d'image ; un bloc de texte la rend bloquante.
    import struct
    import zlib

    def bloc(type_, donnees):
        return struct.pack(">I", len(donnees)) + type_ + donnees + struct.pack(">I", zlib.crc32(type_ + donnees))
    entete = b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
    image = entete + bloc(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00")) + bloc(b"IEND", b"")
    d = os.path.join(tmp, "icone")
    ecrire(d, "brand/icon" + "@2x.png", image, mode="wb")
    code, res = regles(d, motifs_seuls=True)
    check(code == 0 and not res, "icône PNG sobre de brand/ tolérée")
    d = os.path.join(tmp, "icone_texte")
    ecrire(d, "brand/icon.png", entete + bloc(b"tEXt", b"Author\x00x") + bloc(b"IEND", b""), mode="wb")
    code, res = regles(d, motifs_seuls=True)
    check(code == 1 and any("binaire" in r for r in res), "PNG avec bloc de texte : bloquant")
    d = os.path.join(tmp, "icone_ailleurs")
    ecrire(d, "docs/icon.png", image, mode="wb")
    code, res = regles(d, motifs_seuls=True)
    check(code == 1 and any("binaire" in r for r in res), "PNG hors de brand/ : bloquant")

    # Exclusions : local/, maison.yaml, __pycache__, .git.
    d = os.path.join(tmp, "exclus")
    secret = CAS["ipv4"] + "\n"
    ecrire(d, "local/x.txt", secret)
    ecrire(d, "maison.yaml", secret)
    ecrire(d, "__pycache__/x.txt", secret)
    ecrire(d, ".git/x.txt", secret)
    code, res = regles(d, motifs_seuls=True)
    check(code == 0, "local/, maison.yaml, __pycache__/ et .git/ ignorés")

    # Noms de fichiers et de dossiers.
    d = os.path.join(tmp, "noms")
    ecrire(d, "rapport_" + "-".join(["20" + "31", "04", "05"]) + ".txt", "rien\n")
    code, res = regles(d, motifs_seuls=True)
    check(code == 1 and any(r.startswith("rapport_") for r in res), "nom de fichier contrôlé")

    # Liste noire : casse, accents, séparateurs ; entités avec bornes.
    ln = os.path.join(tmp, "liste.txt")
    ecrire(tmp, "liste.txt", "Rue des Lilas-Fleuris\nsensor.exemple_prive\nweather.forecast_home\n")
    d = os.path.join(tmp, "noire")
    ecrire(d, "t.txt", "ligne 1\nhabite RUE_des lilas fleuris ici\nentité sensor.exemple_prive ok\n"
                       "pas sensor.exemple_prive_suite\nweather.forecast_home\nrue des lilas fleuris\n")
    code, res = regles(d, liste_noire=ln, liste_manuelle=os.path.join(tmp, "absente.txt"))
    lignes = sorted(int(r.split(":")[1].split(" ")[0]) for r in res)
    check(code == 1 and 2 in lignes and 6 in lignes, "terme de liste noire détecté malgré casse, séparateurs")
    d2 = os.path.join(tmp, "accents")
    ecrire(d2, "t.txt", "RÜE DÉS LÏLAS-FLEURIS\n")
    code, res = regles(d2, liste_noire=ln, liste_manuelle=os.path.join(tmp, "absente.txt"))
    check(code == 1, "terme de liste noire détecté malgré les accents")
    check(3 in lignes, "entité de la liste noire détectée")
    check(4 not in lignes, "entité : bornes respectées (suffixe accolé non détecté)")
    check(5 not in lignes, "liste blanche respectée pour une entité de la liste noire")

    # Sans liste noire : code 2 ; avec --motifs-seuls : pas de code 2.
    code, res = regles(propre, liste_noire=os.path.join(tmp, "inexistante.txt"))
    check(code == 2, "liste noire absente : code 2")
    r = subprocess.run([sys.executable, os.path.join(OUTILS, "verif_confidentialite.py"), "--racine", propre,
                        "--liste-noire", os.path.join(tmp, "inexistante.txt")], capture_output=True, text=True)
    check(r.returncode == 2, "ligne de commande : code 2 sans liste noire")
    r = subprocess.run([sys.executable, os.path.join(OUTILS, "verif_confidentialite.py"), "--racine", propre,
                        "--motifs-seuls"], capture_output=True, text=True)
    check(r.returncode == 0, "ligne de commande : --motifs-seuls sans liste noire, code 0")

    # meme_ast : commentaires et docstrings ignorés, logique prise en compte.
    a = ecrire(tmp, "a.py", '"""Doc."""\n# commentaire\ndef f(x):\n    """Docstring."""\n    return x + 1\n')
    b = ecrire(tmp, "b.py", 'def f(x):\n    return x + 1  # autre commentaire\n')
    c = ecrire(tmp, "c.py", 'def f(x):\n    return x + 2\n')
    meme = os.path.join(OUTILS, "meme_ast.py")
    check(subprocess.run([sys.executable, meme, a, b], capture_output=True).returncode == 0, "meme_ast : identique hors commentaires et docstrings")
    check(subprocess.run([sys.executable, meme, a, c], capture_output=True).returncode == 1, "meme_ast : logique différente détectée")
    # --sans-entete : seul l'en-tête `from ._env import ...` est retiré, tout autre ajout reste détecté.
    d = ecrire(tmp, "d.py", "# env\nfrom ._env import state, log\ndef f(x):\n    return x + 1\n")
    e = ecrire(tmp, "e.py", "def f(x):\n    return x + 1\n")
    f2 = ecrire(tmp, "f2.py", "from ._env import state\nimport math\ndef f(x):\n    return x + 1\n")
    g2 = ecrire(tmp, "g2.py", "import math\nfrom ._env import state\ndef f(x):\n    return x + 1\n")
    h2 = ecrire(tmp, "h2.py", "from .autre import state\ndef f(x):\n    return x + 1\n")
    check(subprocess.run([sys.executable, meme, d, e], capture_output=True).returncode == 1, "meme_ast : en-tête d'import détecté sans l'option")
    check(subprocess.run([sys.executable, meme, "--sans-entete", d, e], capture_output=True).returncode == 0, "meme_ast --sans-entete : en-tête retiré")
    check(subprocess.run([sys.executable, meme, e, "--sans-entete", d], capture_output=True).returncode == 0, "meme_ast --sans-entete : option acceptée avant ou entre les fichiers")
    check(subprocess.run([sys.executable, meme, "--sans-entete", f2, e], capture_output=True).returncode == 1, "meme_ast --sans-entete : autre import ajouté détecté")
    check(subprocess.run([sys.executable, meme, "--sans-entete", g2, e], capture_output=True).returncode == 1, "meme_ast --sans-entete : en-tête qui n'est pas en tête non retiré")
    check(subprocess.run([sys.executable, meme, "--sans-entete", h2, e], capture_output=True).returncode == 1, "meme_ast --sans-entete : seul `from ._env` est retiré")

print()
print("RESULTAT : " + ("TOUS OK" if ok else "ÉCHECS"))
sys.exit(0 if ok else 1)
