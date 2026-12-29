"""Banc des messages du téléphone : importance, plages, attente. Sans Home Assistant."""
import glob
import os
import sys

RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")
sys.path.insert(0, INTEGRATION)
import messages_pur as m  # noqa: E402

echecs = []


def check(ok, nom):
    print(("  OK    " if ok else "  ÉCHEC ") + nom)
    if not ok:
        echecs.append(nom)


PANNE, BILAN = "Chauffage - relais chaudière", "Chauffage - résumé du jour"
source = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(INTEGRATION, "moteur", "*.py")))
check(all('"%s"' % t in source for t in m.TITRES_INFOS + (PANNE,)), "les titres classés existent toujours dans le moteur")
check(m.famille(PANNE) == m.famille("titre inconnu") == m.ALERTES and m.famille(BILAN) == m.INFOS, "titre inconnu : traité comme une alerte")
A, I = m.ALERTES, m.INFOS
check(m.decider({}, A, "12:00") == "urgente" and m.decider(None, I, "12:00") == "normale", "au départ : panne urgente, bilan standard")
check([m.decider({}, A, h) for h in ("22:59", "23:00", "06:59", "07:00")] == ["urgente", "normale", "normale", "urgente"], "panne la nuit : envoyée, en standard")
check([m.decider({}, I, h) for h in ("22:59", "23:00", "06:59", "07:00")] == ["normale", "attendre", "attendre", "normale"], "information la nuit : elle attend")
check(m.decider({I: "non"}, I, "02:00") == "non", "désactivée : rien n'attend non plus")
check(m.decider({"discret": False}, A, "02:00") == "attendre" and m.decider({"discret": False}, A, "12:00") == "urgente", "urgentes désactivées à certaines heures, sans remplacement")
check(m.decider({"calme": False}, I, "02:00") == "normale" and m.decider({"sourdine": False, "jour": True}, A, "02:00") == "urgente" == m.decider({"sourdine": False, "jour": True}, A, "10:00"), "plages éteintes")
check(m.decider({}, A, "10:00") == "urgente" and m.decider({"jour": True}, A, "10:00") == "normale"
      and m.decider({"jour": True, "discret": False}, A, "10:00") == "attendre", "seconde plage : seulement si on l'ajoute")
check(not m.dans_la_plage({"calme_debut": "07:00"}, "calme", "07:00"), "deux heures égales : pas de plage")
N = ("23:00", "07:00")
check(m.plages_muettes({}, m.OUVRIR) == [] and m.plages_muettes({m.OUVRIR: "normale"}, m.OUVRIR) == [N] == m.plages_muettes({}, "creneau")
      and m.plages_muettes({"discret": False, "jour": True}, m.OUVRIR) == [N, ("09:00", "17:00")], "heures sans message selon le genre")
D = {"title": PANNE, "message": "x"}
check(m.habiller("mobile_app_exemple", D, "urgente")["data"]["push"] == {"interruption-level": "time-sensitive"} and "data" not in D, "urgente : niveau pour le téléphone")
check(m.habiller("courriel", D, "urgente") == D and m.habiller("mobile_app_exemple", D, "normale") == D, "autre destinataire ou message normal : inchangé")
a = m.mettre_en_attente([], "s", D, "relais")
a = m.mettre_en_attente(a, "s", dict(D, message="y"), "relais")
a = m.mettre_en_attente(a, "s", D, None)
check([x["donnees"]["message"] for x in a] == ["y", "x"], "même sujet : seul le dernier message attend")
check(len(m.oublier(a, "relais")) == 1, "problème réglé : son message n'attend plus")
for i in range(50):
    a = m.mettre_en_attente(a, "s", D, None)
check(len(a) == m.ATTENTE_MAX, "attente bornée")
print("RESULTAT:", "ÉCHEC" if echecs else "OK")
sys.exit(1 if echecs else 0)
