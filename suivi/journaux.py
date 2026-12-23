"""Lit le journal système de HA (erreurs et avertissements) par l'API websocket (lecture seule).

Usage : python3 suivi/journaux.py [filtre]
L'API REST /api/error_log n'existe plus dans les versions récentes de HA.
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contexte  # noqa: E402  (met aussi `outils/` dans le chemin)


def entrees(client, filtre=""):
    """Entrées du journal de HA dont le nom ou le texte contient `filtre` (insensible à la casse)."""
    filtre = (filtre or "").lower()
    res = []
    for entree in client.ws({"type": "system_log/list"}) or []:
        texte = " | ".join(entree.get("message", []))
        origine = entree.get("name", "")
        if filtre and filtre not in (texte + origine).lower():
            continue
        res.append(entree)
    return res


def main():
    filtre = sys.argv[1] if len(sys.argv) > 1 else ""
    for entree in entrees(contexte.client_ha(), filtre):
        texte = " | ".join(entree.get("message", []))
        quand = datetime.fromtimestamp(entree.get("timestamp", 0)).strftime("%d/%m %H:%M:%S")
        print("%s %-7s x%-3s %s" % (quand, entree.get("level"), entree.get("count"), entree.get("name", "")))
        print("    " + texte[:400])
        if entree.get("exception"):
            print("    " + entree["exception"].strip().splitlines()[-1][:300])


if __name__ == "__main__":
    main()
