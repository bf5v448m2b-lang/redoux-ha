"""Banc : suivi automatique (contexte, contrôle, collecte, bilan) contre un faux serveur HA local, sans Claude réel."""
import datetime as dt
import http.server
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SUIVI = os.path.join(RACINE, "suivi")
FICHES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fiches")
ok = True


def check(cond, msg):
    global ok
    print(("  OK  " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


TMP = tempfile.mkdtemp(prefix="banc_suivi_")
os.environ["SUIVI_LOCAL"] = os.path.join(TMP, "local")
sys.path.insert(0, SUIVI)
import contexte  # noqa: E402
import controle  # noqa: E402
import yaml  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable  # noqa: E402

moteur_importable.moteur()
correspondance = importlib.import_module(moteur_importable.PAQUET + ".correspondance")
PREF = correspondance.PREFIXE_INTERNE      # préfixe des états internes du moteur (le moteur les nomme ainsi)

# ---------------------------------------------------------------- dates et échéances
check(contexte.lire_date("20541231") == dt.date(2054, 12, 31) and contexte.lire_date("2054-12-31") == dt.date(2054, 12, 31),
      "date AAAAMMJJ lue (avec ou sans tirets)")
check(contexte.lire_date("abc") is None and contexte.lire_date("20541341") is None and contexte.lire_date(None) is None,
      "date invalide : None")
t = dt.datetime(2054, 11, 13, 18, 0)
check(contexte.secondes_avant_prochain(t, 20) == 2 * 3600, "18:00 -> prochain contrôle à 20:00 dans 2 h")
check(contexte.secondes_avant_prochain(dt.datetime(2054, 11, 13, 20, 0), 20) == 24 * 3600, "20:00 pile -> demain")
check(contexte.secondes_avant_prochain(dt.datetime(2054, 11, 13, 21, 30), 20) == int(22.5 * 3600), "21:30 -> demain 20:00")
fin = dt.date(2054, 12, 13)
check(not contexte.est_dernier_controle(dt.datetime(2054, 12, 12, 20), fin) and contexte.est_dernier_controle(dt.datetime(2054, 12, 13, 20), fin),
      "dernier contrôle le jour de fin")
check(contexte.est_dernier_controle(dt.datetime(2054, 12, 14, 20), fin) and not contexte.est_dernier_controle(dt.datetime(2054, 12, 14), None),
      "après la fin : encore « dernier » (rattrapage) ; fin inconnue : jamais")
check(contexte.suivi_termine(dt.datetime(2054, 12, 13, 20, 5), fin, True) and not contexte.suivi_termine(dt.datetime(2054, 12, 13, 20, 5), fin, False)
      and not contexte.suivi_termine(dt.datetime(2054, 12, 12, 20, 5), fin, True) and not contexte.suivi_termine(dt.datetime(2054, 12, 14), None, True),
      "suivi terminé = jour de fin atteint ET diagnostic écrit")

# ---------------------------------------------------------------- paramètres
dossier = os.path.join(TMP, "params")
p = contexte.parametres(dossier)
check(p["heure"] == 20 and p["fin"] is None and p["installation"] is None, "sans fichier : 20 h, fin inconnue")
ecrits = contexte.initialiser(dt.date(2054, 11, 1), 19, dossier)
p = contexte.parametres(dossier)
check(len(ecrits) == 2 and p["heure"] == 19 and p["installation"] == dt.date(2054, 11, 1) and p["fin"] == dt.date(2054, 12, 1),
      "initialiser : installation + 30 jours, heure 19 : %s" % p)
check(contexte.initialiser(dt.date(2060, 1, 1), 5, dossier) == [] and contexte.parametres(dossier)["heure"] == 19,
      "initialiser n'écrase rien")
with open(os.path.join(dossier, "suivi.json"), "w") as f:
    json.dump({"heure": 99, "fin": "20541215"}, f)
p = contexte.parametres(dossier)
check(p["heure"] == 20 and p["fin"] == dt.date(2054, 12, 15), "heure hors limites : défaut ; fin du fichier prioritaire")

# ---------------------------------------------------------------- contrôle : commande, contexte, échecs
cmd = controle.commande_claude("invite", {})
check("--model" in cmd and cmd[cmd.index("--model") + 1] == "sonnet" and "default" in cmd, "modèle sonnet, mode d'autorisation default")
check("Bash(curl:*)" not in cmd and "Bash(cp:*)" not in cmd and "Read" in cmd, "outils permis : ni curl ni cp")
cmd2 = controle.commande_claude("x", {"CLAUDE_COMMANDE": "python3 /x/faux.py"})
check("/x/faux.py" in cmd2 and "claude" not in cmd2 and "-p" in cmd2, "CLAUDE_COMMANDE remplace la commande par défaut")
jour = controle.contexte_du_jour(dt.datetime(2054, 12, 13, 20), dt.date(2054, 12, 13))
check("DERNIER CONTRÔLE" in jour and "DIAGNOSTIC" in jour, "dernier jour : demande du diagnostic")
check("n'écris pas" in controle.contexte_du_jour(dt.datetime(2054, 12, 1, 20), dt.date(2054, 12, 13)), "autre jour : pas de diagnostic")
check("setup-token" in controle.raison_echec("401 auth", 1), "connexion expirée : le message cite claude setup-token")
check("limite" in controle.raison_echec("usage limit reached", 1) and "connexion" in controle.raison_echec("401 auth", 1)
      and "45 min" in controle.raison_echec("", 124) and "modèle" in controle.raison_echec("unrecognized model", 1),
      "causes d'échec en clair")

# ---------------------------------------------------------------- faux HA
ETATS = {      # états internes du moteur, tels que les rend le service `lire_etat`
    "regulateur": {"etat": "ok", "attributs": {"mode": "REEL", "zones": {}}},
    "calendar_state": {"etat": "ok", "attributs": {"zones": {}}},
    "gaz": {"etat": "0.3", "attributs": {"jours": []}},
}
REGLAGES = {"input_number.chauffage_confort": "20", "input_boolean.chauffage_apprentissage_perturbe": "off"}
LIRE_ETAT = {"mode": "observation", "cles": {PREF + "chauffage_" + k: v for k, v in ETATS.items()}, "reglages": REGLAGES}
DIAGNOSTIC = {}      # diagnostic servi par l'API (rempli plus bas)
RECUS = []
SIGNE = "/api/services/chauffage_predictif/signaler_suivi"


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _rep(self, code, corps):
        brut = json.dumps(corps).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(brut)))
        self.end_headers()
        self.wfile.write(brut)

    def do_GET(self):
        if self.path.startswith("/api/config/config_entries/entry"):
            return self._rep(200, [{"entry_id": "abc123", "domain": "chauffage_predictif"}] if DIAGNOSTIC else [])
        if self.path == "/api/diagnostics/config_entry/abc123":
            return self._rep(200, {"home_assistant": {}, "data": DIAGNOSTIC})
        if self.path.startswith("/api/history/"):
            return self._rep(200, [])
        return self._rep(200, [])

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        RECUS.append((self.path, json.loads(self.rfile.read(n) or b"{}"), self.headers.get("Authorization")))
        if self.path.startswith("/api/services/chauffage_predictif/lire_etat"):
            return self._rep(200, {"changed_states": [], "service_response": LIRE_ETAT})
        self._rep(200, {})


serveur = http.server.HTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
ENV = dict(os.environ, HA_URL="http://127.0.0.1:%d" % serveur.server_port, HA_TOKEN="jeton-de-banc")
ENV.pop("SUPERVISOR_TOKEN", None)


def lancer(script, *args, fiche="radiateurs_3_pieces.yaml", extra=None):
    env = dict(ENV, SUIVI_FICHE=os.path.join(FICHES, fiche))
    env.update(extra or {})
    return subprocess.run([sys.executable, os.path.join(SUIVI, script)] + list(args), env=env, capture_output=True,
                          text=True, timeout=120, cwd=TMP)


# collecte : va au bout sans rien commander, écrit les données brutes dans le dossier de substitution
avant = len(RECUS)
r = lancer("suivi_chauffe.py", "24", fiche="plancher_5_pieces.yaml")
donnees = os.path.join(TMP, "local", "donnees")
check(r.returncode == 0 and "# Suivi de chauffe" in r.stdout, "suivi_chauffe va au bout sur un HA presque vide : %s" % r.stderr[-300:])
check(os.path.isdir(donnees) and len(os.listdir(donnees)) == 1, "données brutes écrites dans le dossier local")
ecritures = [c for c, _, _ in RECUS[avant:] if "lire_etat" not in c]
check(not ecritures and any("lire_etat" in c for c, _, _ in RECUS[avant:]),
      "la collecte lit l'état du moteur (lire_etat) et n'envoie aucune écriture à HA : %s" % ecritures)
check("jeton-de-banc" not in r.stdout + r.stderr, "le jeton n'est jamais affiché")
r = lancer("suivi_chauffe.py", fiche="inexistante.yaml")
check(r.returncode == 1 and "introuvable" in r.stdout, "fichier de configuration absent : message clair")

# bilan : configuration sans gaz, notification persistante (aucun service) puis fiche avec service
avant = len(RECUS)
r = lancer("bilan_quotidien.py")
check(r.returncode == 0 and "# Bilan du" in r.stdout and "option non activée" in r.stdout, "bilan sans option de gaz : %s" % r.stderr[-300:])
envois = [e for e in RECUS[avant:] if "lire_etat" not in e[0]]
check(len(envois) == 1 and envois[0][0] == "/api/services/persistent_notification/create", "sans service de notification : notification persistante")
check(os.path.exists(os.path.join(TMP, "local", "quotidien.csv")), "csv du bilan écrit dans le dossier local")
avant = len(RECUS)
r = lancer("bilan_quotidien.py", fiche="plancher_5_pieces.yaml")
envois = [e for e in RECUS[avant:] if "lire_etat" not in e[0]]
check(r.returncode == 0 and len(envois) == 1 and envois[0][0] == "/api/services/notify/mobile_app_test",
      "fiche avec service : notification vers ce service : %s" % [e[0] for e in envois])
check("test_" not in json.dumps(envois[0][1]), "message de notification sans identifiant d'entité")
r = lancer("bilan_quotidien.py", "--sans-notification")
check(r.returncode == 0 and len([e for e in RECUS[avant:] if "lire_etat" not in e[0]]) == 1, "--sans-notification : aucun envoi")

# configuration lue dans les diagnostics de l'intégration (aucun fichier à éditer) : diagnostic masqué comme par HA
cm = contexte._config_modele()
brut_plancher = yaml.safe_load(open(os.path.join(FICHES, "plancher_5_pieces.yaml"), encoding="utf-8"))
brut_plancher.setdefault("chaudiere", {})["minuterie_interne"] = {"actif": True, "minutes": 10, "ieee": "adresse-fictive"}
d_data, d_options, d_sous = cm.fiche_vers_entree(brut_plancher)
d_options["notifications"]["services"] = contexte.MASQUE
d_options["chaudiere"]["minuterie_interne"]["ieee"] = contexte.MASQUE
sous_diag = [{"type": x["subentry_type"], "titre": x["title"], "data": x["data"]} for x in d_sous]
DIAGNOSTIC.update({"format": "chauffage_predictif.diagnostic", "configuration": {
    "titre": "Chauffage prédictif", "mode": "observation", "data": d_data, "options": d_options,
    "sous_entrees": sous_diag, "erreurs_fiche": []}})
client_test = contexte.ha_api.ClientHA(ENV["HA_URL"], "jeton-de-banc")
fiche_diag = contexte.charger_fiche(client=client_test)
check(sorted(fiche_diag["pieces"]) == sorted(["piece_de_vie", "cuisine", "chambre_1", "chambre_2", "salle_de_bain"])
      and fiche_diag["chaudiere"]["relais"] == "switch.test_chaudiere",
      "configuration : fiche reconstruite depuis les diagnostics (pièces, relais) malgré les champs masqués")
check(contexte.services_notification(fiche_diag) == [], "services de notification masqués par les diagnostics : liste vide")
os.environ["SUIVI_NOTIFY"] = "notify.mobile_app_test, autre"
check(contexte.services_notification(fiche_diag) == ["mobile_app_test", "autre"], "SUIVI_NOTIFY remplace les services masqués")
del os.environ["SUIVI_NOTIFY"]
fichier_diag = os.path.join(TMP, "diag.json")
with open(fichier_diag, "w") as f:
    json.dump({"data": DIAGNOSTIC}, f)
check(sorted(contexte.charger_fiche(fichier_diag)["pieces"]) == sorted(fiche_diag["pieces"]), "diagnostic téléchargé (fichier JSON) accepté")
DIAGNOSTIC["reparations"] = ["verrou_securite", "tete_echouee_chambre"]
avant = len(RECUS)
env_sans_fichier = {k: v for k, v in ENV.items() if k != "SUIVI_FICHE"}
r = subprocess.run([sys.executable, os.path.join(SUIVI, "suivi_chauffe.py"), "24"], env=dict(env_sans_fichier, SUIVI_LOCAL=os.path.join(TMP, "local")),
                   capture_output=True, text=True, timeout=120, cwd=TMP)
check(r.returncode == 0 and "# Suivi de chauffe" in r.stdout, "suivi_chauffe sans fichier : configuration lue dans HA : %s" % r.stderr[-300:])
check("Réparations ouvertes : chauffage bloqué par sécurité" in r.stdout and "tete_echouee" not in r.stdout and "verrou_securite" not in r.stdout,
      "réparations ouvertes lues dans les diagnostics, en noms d'usage")
DIAGNOSTIC.clear()
r = subprocess.run([sys.executable, os.path.join(SUIVI, "suivi_chauffe.py"), "24"], env=dict(env_sans_fichier, SUIVI_LOCAL=os.path.join(TMP, "local")),
                   capture_output=True, text=True, timeout=120, cwd=TMP)
check(r.returncode == 1 and "pas installée" in r.stdout, "intégration absente : message clair : %s" % r.stdout[-200:])

# contrôle complet avec un faux Claude
faux_ok = os.path.join(TMP, "faux_claude_ok.py")
with open(faux_ok, "w") as f:
    f.write("import sys\nprint('contrôle fait')\n")
faux_ko = os.path.join(TMP, "faux_claude_ko.py")
with open(faux_ko, "w") as f:
    f.write("import sys\nprint('usage limit reached')\nsys.exit(1)\n")
os.makedirs(os.path.join(TMP, "local"), exist_ok=True)
avant = len(RECUS)
r = lancer("controle.py", extra={"CLAUDE_COMMANDE": "%s %s" % (sys.executable, faux_ok)})
etats = []
for chemin, corps, _ in RECUS[avant:]:
    if chemin == SIGNE:
        etats.append(corps["etat"])
check(r.returncode == 0 and etats == ["en_cours", "ok"], "contrôle réussi : signe de vie en_cours puis ok : %s %s" % (etats, r.stderr[-200:]))
check(RECUS[avant][2] == "Bearer jeton-de-banc", "jeton transmis à HA en en-tête")
avant = len(RECUS)
r = lancer("controle.py", fiche="plancher_5_pieces.yaml", extra={"CLAUDE_COMMANDE": "%s %s" % (sys.executable, faux_ko)})
chemins = [c for c, _, _ in RECUS[avant:]]
check(r.returncode == 1 and "/api/services/notify/mobile_app_test" in chemins, "contrôle raté : notification d'échec")
msgs = [corps.get("message", "") for c, corps, _ in RECUS[avant:] if c.startswith("/api/services/notify")]
check(msgs and "limite d'utilisation" in msgs[0], "échec expliqué en clair : %s" % msgs[:1])
etats = [corps["etat"] for c, corps, _ in RECUS[avant:] if c == SIGNE]
check(etats == ["en_cours", "erreur"], "signe de vie : en_cours puis erreur")
avant = len(RECUS)
r = lancer("controle.py", fiche="plancher_5_pieces.yaml", extra={"CLAUDE_COMMANDE": "%s %s" % (sys.executable, faux_ko)})
check(not [c for c, _, _ in RECUS[avant:] if c.startswith("/api/services/notify")], "une seule notification d'échec par jour et par cause")
# --planifie : terminé -> rien
with open(os.path.join(TMP, "local", "suivi.json"), "w") as f:
    json.dump({"heure": 20, "fin": "20200101"}, f)
with open(os.path.join(TMP, "local", "DIAGNOSTIC.md"), "w") as f:
    f.write("fait")
avant = len(RECUS)
r = lancer("controle.py", "--planifie", extra={"CLAUDE_COMMANDE": "%s %s" % (sys.executable, faux_ok)})
etats = [corps["etat"] for c, corps, _ in RECUS[avant:] if c == SIGNE]
check(r.returncode == 0 and "terminé" in r.stdout and etats == ["termine"], "--planifie après la fin : état « termine », aucun contrôle")
r = subprocess.run([sys.executable, os.path.join(SUIVI, "controle.py"), "--essai"], env=dict(ENV, SUIVI_LOCAL=os.path.join(TMP, "local")),
                   capture_output=True, text=True, timeout=60)
check(r.returncode == 0 and "claude" in r.stdout and "DERNIER CONTRÔLE" in r.stdout, "--essai : affiche la commande sans lancer Claude")

# scripts shell : syntaxe et prochaine échéance
for script in ["boucle.sh", "controle.sh", "demarrer.sh"]:
    r = subprocess.run(["bash", "-n", os.path.join(SUIVI, script)], capture_output=True, text=True)
    check(r.returncode == 0, "bash -n %s" % script)
os.remove(os.path.join(TMP, "local", "DIAGNOSTIC.md"))
r = subprocess.run(["bash", os.path.join(SUIVI, "boucle.sh"), "--essai"], env=dict(ENV, SUIVI_LOCAL=os.path.join(TMP, "local")),
                   capture_output=True, text=True, timeout=60)
check(r.returncode == 0 and "prochain contrôle dans" in r.stdout, "boucle.sh --essai : calcule l'échéance sans lancer Claude : %s" % r.stdout.strip()[:80])

shutil.rmtree(TMP, ignore_errors=True)
print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
