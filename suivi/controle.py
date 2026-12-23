#!/usr/bin/env python3
"""Un contrôle du suivi de chauffe : lance Claude Code en lecture seule, journalise, notifie en cas d'échec.

Usage :
    python3 suivi/controle.py              un contrôle immédiat
    python3 suivi/controle.py --planifie   idem, mais ne fait rien si le suivi est terminé (pour cron / tâche planifiée)
    python3 suivi/controle.py --essai      affiche la commande et le contexte du jour, sans lancer Claude

Le contrôle est EN LECTURE SEULE : l'invite (`PROMPT.md`) et les consignes (`CONSIGNES.md`) interdisent toute
modification du code et tout déploiement ; les outils autorisés ci-dessous ne contiennent aucun accès réseau direct
(`curl` est exclu). Le seul envoi vers HA est la notification, par `suivi/notifier.py`.
Variable `CLAUDE_COMMANDE` : commande de Claude Code si elle n'est pas `claude` dans le PATH.
Le fichier est relu à chaque contrôle : une modification s'applique au contrôle suivant.
"""
import datetime as dt
import os
import shlex
import shutil
import subprocess
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contexte  # noqa: E402

RACINE = contexte.RACINE
JOURNAL = os.path.join(contexte.LOCAL, "suivi_logs")
MODELE = "sonnet"            # alias du modèle : suit la version courante de la gamme
DUREE_MAX_S = 2700           # un contrôle ne dépasse jamais 45 min : aucun processus ne reste bloqué
# Outils permis (mode d'autorisation « default » : tout le reste est refusé). Pas de `curl`, pas de `cp`.
OUTILS_PERMIS = ["Read", "Write", "Edit", "Glob", "Grep",
                 "Bash(python3:*)", "Bash(mkdir:*)", "Bash(diff:*)", "Bash(ls:*)", "Bash(date:*)",
                 "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(grep:*)"]


def contexte_du_jour(maintenant, fin):
    """Phrases ajoutées à l'invite : date du jour, fin du suivi, et si c'est le dernier contrôle."""
    lignes = ["Date du jour : %s." % maintenant.strftime("%Y-%m-%d")]
    if fin is None:
        lignes.append("Fin du suivi : inconnue (local/suivi.json absent).")
    else:
        lignes.append("Fin du suivi : %s." % fin.isoformat())
    if contexte.est_dernier_controle(maintenant, fin):
        lignes.append("C'EST LE DERNIER CONTRÔLE : après le rapport du jour, écris local/DIAGNOSTIC.md selon "
                      "docs/DIAGNOSTIC_1ER_MOIS.md.")
    else:
        lignes.append("Ce n'est pas le dernier contrôle : n'écris pas local/DIAGNOSTIC.md.")
    return "\n".join(lignes)


def commande_claude(invite, env=None):
    """Liste d'arguments du lancement de Claude Code (non interactif, lecture seule)."""
    env = os.environ if env is None else env
    base = shlex.split(env.get("CLAUDE_COMMANDE") or "claude")
    commande = base + ["-p", invite, "--model", MODELE, "--permission-mode", "default", "--allowedTools"] + OUTILS_PERMIS
    if os.name == "posix" and shutil.which("nice"):
        commande = ["nice", "-n", "10"] + commande     # priorité basse : HA reste prioritaire sur le processeur
    return commande


def raison_echec(cause, code):
    """Message en clair (sans texte technique) pour la notification d'un contrôle raté."""
    c = (cause or "").lower()
    if "model" in c:
        return "Claude n'a pas reconnu le modèle d'IA demandé."
    if "limit" in c or "quota" in c or "usage" in c:
        return "la limite d'utilisation de Claude est atteinte (elle se libère seule en quelques heures)."
    if "login" in c or "auth" in c or "401" in c or "xpired" in c:
        return "la connexion à Claude a expiré. Pour un suivi sans surveillance, créez une connexion durable avec « claude setup-token » dans un terminal (sinon relancez « claude auth login »)."
    if code in (124, -9, -15, 143):
        return "il a duré plus de 45 min et a été arrêté."
    return "une erreur technique de Claude l'a empêché (détail dans le journal du suivi)."


def notifier_echec(horodatage, cause, code, maintenant):
    """Une notification par jour et par cause. Le chauffage n'est jamais touché par le suivi."""
    temoin = os.path.join(JOURNAL, "echec_%s_%d" % (maintenant.strftime("%Y%m%d"), zlib.crc32(cause.encode("utf-8"))))
    if os.path.exists(temoin):
        return False
    with open(temoin, "w", encoding="utf-8"):
        pass
    message = ("Le contrôle de %s n'a pas eu lieu : %s Le chauffage n'est pas touché et continue normalement."
               % (maintenant.strftime("%H:%M"), raison_echec(cause, code)))
    try:
        contexte.notifier("Chauffage : contrôle automatique non fait", message)
    except Exception:
        return False
    return True


def journaliser(texte):
    print(texte)
    with open(os.path.join(JOURNAL, "boucle.log"), "a", encoding="utf-8") as f:
        f.write(texte + "\n")


def main(argv):
    maintenant = dt.datetime.now().astimezone()
    p = contexte.parametres()
    os.makedirs(JOURNAL, exist_ok=True)
    if "--planifie" in argv and contexte.suivi_termine(maintenant, p["fin"], os.path.exists(contexte.FICHIER_DIAGNOSTIC)):
        contexte.battement("termine")
        print("suivi terminé : rien à faire")
        return 0
    chemin_invite = os.path.join(RACINE, "suivi", "PROMPT.md")
    with open(chemin_invite, encoding="utf-8") as f:
        invite = f.read() + "\n\n" + contexte_du_jour(maintenant, p["fin"])
    commande = commande_claude(invite)
    if "--essai" in argv:
        print("commande : " + " ".join(commande[:commande.index("-p") + 1]) + " <invite> " + " ".join(commande[commande.index("--model"):]))
        print(contexte_du_jour(maintenant, p["fin"]))
        return 0
    horodatage = maintenant.strftime("%Y%m%d_%H%M")
    journaliser("=== contrôle %s ===" % horodatage)
    contexte.battement("en_cours")
    fichier = os.path.join(JOURNAL, "controle_%s.txt" % horodatage)
    try:
        with open(fichier, "w", encoding="utf-8") as sortie:
            code = subprocess.run(commande, cwd=RACINE, stdout=sortie, stderr=subprocess.STDOUT,
                                  timeout=DUREE_MAX_S).returncode
    except subprocess.TimeoutExpired:
        code = 124
        journaliser("contrôle interrompu après %d s" % DUREE_MAX_S)
    except OSError as e:
        code = 127
        with open(fichier, "w", encoding="utf-8") as sortie:
            sortie.write("Claude Code introuvable ou non lançable : %s\n" % type(e).__name__)
    journaliser("fin %s, code %s" % (dt.datetime.now().astimezone().isoformat(timespec="seconds"), code))
    if code != 0:
        with open(fichier, encoding="utf-8", errors="replace") as f:
            cause = (f.readline() or "").strip()[:160]
        notifier_echec(horodatage, cause, code, maintenant)
    contexte.battement("ok" if code == 0 else "erreur")
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
