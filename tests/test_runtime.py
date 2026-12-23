"""Banc du runtime du moteur (bus, persistance, déclencheurs, correspondance, chargeur, isolation des instances)."""
import ast
import copy
import datetime as dt
import json
import os
import re
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

runtime = moteur_importable.runtime()
corr = moteur_importable.correspondance()
import importlib
env = importlib.import_module(moteur_importable.PAQUET + "._env")

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def leve(exception, fonction, *a, **k):
    try:
        fonction(*a, **k)
    except exception:
        return True
    except Exception as e:
        print("      exception inattendue : %r" % (e,))
        return False
    return False


def fiche(nom):
    with open(os.path.join(ICI, "fiches", nom + ".yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


T0 = dt.datetime(2054, 12, 10, 8, 0, tzinfo=dt.timezone.utc)


class Horloge:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class MondeSimule(runtime.Monde):
    def __init__(self):
        self.appels = []
        self.etats = {}

    def lire(self, nom):
        if nom in self.etats:
            valeur, attributs = self.etats[nom]
            return runtime.Valeur(valeur, attributs, nom, T0, T0, T0)
        return None

    def appeler(self, domaine, service, donnees, reponse):
        self.appels.append((domaine, service, donnees, reponse))
        return {"reponse": True} if reponse else None


print("--- Bus : sémantique de l'état (pyscript 3.0.1) ---")
h = Horloge()
bus = runtime.Bus(h)
evenements = []
bus.abonner(lambda nom, a, n: evenements.append((nom, None if a is None else str(a), None if n is None else str(n))))
N1 = "pyscript.chauffage_modele"
bus.ecrire(N1, 12, {"a": 1})
v = bus.lire(N1)
check(v == "12" and type(v) is runtime.Valeur and isinstance(v, str), "state.set convertit la valeur en texte")
check(v.a == 1 and v.last_changed == T0 and v.last_updated == T0, "attributs lus comme attributs de la valeur ; dates posées")
h.t = T0 + dt.timedelta(minutes=5)
bus.ecrire(N1, "12", {"a": 2})
v = bus.lire(N1)
check(v.last_changed == T0 and v.last_updated == h.t, "attributs seuls changés : last_updated bouge, last_changed non")
h.t = T0 + dt.timedelta(minutes=10)
bus.ecrire(N1, "12", {"a": 2})
v = bus.lire(N1)
check(v.last_updated == T0 + dt.timedelta(minutes=5) and v.last_reported == h.t, "écriture identique : seul last_reported bouge")
check(len(evenements) == 2, "écriture identique : aucun événement (%d événements)" % len(evenements))
h.t = T0 + dt.timedelta(minutes=15)
bus.ecrire(N1, "13")
v = bus.lire(N1)
check(v.a == 2 and v.last_changed == h.t, "valeur changée sans attributs : attributs conservés, last_changed bouge")
bus.ecrire(N1, None, None, b=5)
check(bus.attributs(N1) == {"a": 2, "b": 5} and str(bus.lire(N1)) == "13", "sans valeur : valeur gardée ; arguments nommés ajoutés aux attributs")
copie = bus.attributs(N1)
copie["a"] = 99
check(bus.attributs(N1)["a"] == 2, "getattr renvoie une copie")
check(bus.attributs("pyscript.chauffage_gaz") is None and bus.lire("pyscript.chauffage_gaz") is None, "nom jamais écrit : None")
check(leve(ValueError, bus.ecrire, N1, "x" * 256), "valeur de plus de 255 caractères refusée (règle de HA)")

print("--- Objet state des modules ---")
monde = MondeSimule()
monde.etats["sensor.exemple_sonde"] = ("19.5", {"unit_of_measurement": "°C"})
ctx = runtime.Contexte(fiche("plancher_5_pieces"), monde=monde, horloge=h)
st = ctx._etat
check(leve(NameError, st.get, "pyscript.chauffage_gaz"), "state.get d'un nom interne inexistant : NameError")
check(leve(NameError, st.get, "sensor.inconnu"), "state.get d'un nom HA inexistant : NameError")
check(leve(NameError, st.get, "mauvais"), "state.get d'un nom mal formé : NameError")
check(st.get("sensor.exemple_sonde") == "19.5" and st.get("sensor.exemple_sonde.unit_of_measurement") == "°C",
      "state.get : valeur HA et attribut par nom à trois parties")
check(st.get("sensor.exemple_sonde.last_updated") == T0, "state.get : date virtuelle lue comme un attribut")
check(leve(AttributeError, st.get, "sensor.exemple_sonde.absent"), "attribut inexistant : AttributeError")
check(st.getattr("sensor.exemple_sonde") == {"unit_of_measurement": "°C"} and st.getattr("sensor.inconnu") is None,
      "state.getattr : dictionnaire des attributs sans attributs virtuels, None si inexistant")
st.set("pyscript.chauffage_gaz", 3, new_attributes={"x": 1})
check(st.get("pyscript.chauffage_gaz") == "3" and st.getattr("pyscript.chauffage_gaz") == {"x": 1}, "state.set / state.get internes")
check(leve(NameError, st.set, "sensor.exemple_sonde", "1"), "state.set sur un nom HA refusé (le moteur n'écrit que ses états internes)")
check(leve(corr.NomInconnu, st.set, "pyscript.chauffage_inconnu", "1"),
      "state.set sur un nom pyscript non listé refusé")
check(leve(NameError, st.persist, "sensor.exemple_sonde", "1"), "state.persist hors domaine pyscript refusé")
st.persist("pyscript.chauffage_essais", default_value="aucun", default_attributes={"essais": []})
check(st.get("pyscript.chauffage_essais") == "aucun", "state.persist : valeur par défaut créée")
st.set("pyscript.chauffage_essais", "actif", new_attributes={"essais": [1]})
st.persist("pyscript.chauffage_essais", default_value="aucun", default_attributes={"essais": [], "historique": []})
check(st.get("pyscript.chauffage_essais") == "actif" and st.getattr("pyscript.chauffage_essais") == {"essais": [1], "historique": []},
      "state.persist sur un nom existant : valeur gardée, attributs manquants ajoutés")
check(st.exist("sensor.exemple_sonde") and not st.exist("sensor.inconnu"), "state.exist")
# Lecture d'un réglage de l'utilisateur : jamais dans HA, seulement dans le bus.
monde.etats["input_number.chauffage_confort"] = ("99", {})
check(leve(NameError, st.get, "input_number.chauffage_confort"), "réglage jamais posé : NameError (l'état HA réel n'est pas lu)")
ctx.bus.poser_reglage("input_number.chauffage_confort", 20.5)
check(st.get("input_number.chauffage_confort") == "20.5", "réglage posé : lu depuis le bus, au format texte, et non depuis HA")

print("--- Persistance (aller-retour JSON) ---")
b1 = runtime.Bus(h)
b1.persister("pyscript.chauffage_modele", "apprentissage", {"version": 4, "zones": {}})
b1.ecrire("pyscript.chauffage_modele", None, {"version": 4, "zones": {"z": {"k": 0.05, "n": [1, 2]}}})
b1.ecrire("pyscript.chauffage_regulateur", "simulation", {"etat": "x"})        # non persisté
b1.poser_reglage("input_boolean.chauffage_general", "on")
b1.poser_reglage("input_button.piles_tete_exemple", "2054-12-10T08:00:00+00:00")
donnees = b1.exporter()
texte = json.dumps(donnees, allow_nan=False)
check(donnees["version_moteur"] == runtime.VERSION_PERSISTANCE and list(donnees["cles"]) == ["pyscript.chauffage_modele"],
      "export : seules les clés persistées")
check(set(donnees["reglages"]) == {"input_boolean.chauffage_general", "input_button.piles_tete_exemple"}, "export : réglages")
b2 = runtime.Bus(h)
b2.restaurer(json.loads(texte))
check(json.dumps(b2.exporter(), sort_keys=True) == json.dumps(donnees, sort_keys=True), "aller-retour JSON identique")
check(b2.lire("pyscript.chauffage_regulateur") is None, "clé non persistée : remise à zéro")
check(b2.lire_reglage("input_boolean.chauffage_general") == "on", "réglage restauré")
b2.persister("pyscript.chauffage_modele", "apprentissage", {"version": 4, "zones": {}, "nouveau": 1})
check(b2.attributs("pyscript.chauffage_modele")["zones"]["z"]["n"] == [1, 2] and b2.attributs("pyscript.chauffage_modele")["nouveau"] == 1,
      "après restauration, persist garde les valeurs apprises et ajoute les attributs manquants")
mauvaise = dict(donnees)
mauvaise["version_moteur"] = 99
check(leve(ValueError, runtime.Bus(h).restaurer, mauvaise), "version inconnue refusée")
check(leve(ValueError, runtime.Bus(h).restaurer, {"cles": {}}), "format sans version refusé")
ctx2 = runtime.Contexte(fiche("plancher_5_pieces"), persistance=runtime.Persistance(json.loads(texte)), horloge=h)
check(str(ctx2.bus.lire("pyscript.chauffage_modele")) == "apprentissage", "Contexte : mémoire appliquée avant le chargement")

print("--- Correspondance des noms ---")
check(corr.cible("pyscript.chauffage_modele")[0] == corr.INTERNE, "nom interne")
check(corr.cible("input_number.chauffage_confort") == (corr.PROPRE, ("number", "confort")), "réglage numérique")
check(corr.cible("input_boolean.chauffage_learning_enable") == (corr.PROPRE, ("switch", "apprentissage")), "interrupteur d'apprentissage")
check(corr.cible("input_button.piles_tete_exemple")[0] == corr.PROPRE, "bouton « pile changée » par clé")
check(corr.cible("switch.exemple_relais")[0] == corr.HA and corr.cible("zone.home")[0] == corr.HA, "reste : HA")
check(corr.cible("sensor.exemple_sonde.last_updated")[0] == corr.HA, "nom à trois parties : racine seule")
check(leve(corr.NomInconnu, corr.cible, "pyscript.chauffage_inconnu"), "pyscript.* non listé : erreur")
check(leve(corr.NomInconnu, corr.cible, "input_boolean.chauffage_inconnu"), "input_*.chauffage_* non listé : erreur")
check(len(corr.INTERNES) == 20 and len(set(corr.INTERNES)) == 20, "20 états internes")

RACINE = os.path.join(ICI, "..")
DOSSIER = moteur_importable.DOSSIER_MOTEUR
SOURCES = sorted(f for f in os.listdir(DOSSIER) if f.endswith(".py") and f not in ("__init__.py", "_env.py", "runtime.py", "correspondance.py"))
litteraux = {}
for f in SOURCES:
    with open(os.path.join(DOSSIER, f), encoding="utf-8") as fichier:
        arbre = ast.parse(fichier.read())
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
            if re.match(r"^(pyscript|input_[a-z]+)\.[a-z_]+$", noeud.value):
                litteraux.setdefault(noeud.value, []).append(f)
inconnus = []
for nom in litteraux:
    try:
        corr.cible(nom + "x" if nom.endswith("_") else nom)
    except corr.NomInconnu:
        inconnus.append(nom)
check(len(litteraux) >= 30, "inventaire : %d noms littéraux `pyscript.*` / `input_*` dans les sources" % len(litteraux))
check(inconnus == [], "chaque nom littéral des sources est couvert par la correspondance %s" % inconnus)
utilises = set()
for nom in litteraux:
    if corr.cible(nom + "x" if nom.endswith("_") else nom)[0] == corr.INTERNE:
        utilises.add(nom)
check(set(utilises) <= set(corr.INTERNES),
      "états internes cités par les sources : %d sur %d de la table ; non cités : %s"
      % (len(utilises), len(corr.INTERNES), sorted(set(corr.INTERNES) - set(utilises))))

print("--- Déclencheurs : formes reconnues et refusées ---")
d = runtime.Declencheurs()
d.module_courant = "regulateur"


def f1():
    pass


def f2(var_name=None, value=None, **kw):
    pass


def f3(value=None):
    pass


d.time_trigger("startup", "period(now, 5min)")(f1)
d.time_trigger("period(now, 1hour)")(f1)
d.time_trigger("cron(0 20 * * *)")(f1)
d.state_trigger("pyscript.chauffage_calendar_state", "input_number.chauffage_confort")(f2)
d.state_trigger(["switch.exemple_relais", "sensor.exemple_gaz"])(f2)
d.state_trigger("switch.exemple_relais == 'off'", state_hold=125)(f3)
d.enregistrer_service(f1)
check(len(d.demarrage) == 1 and len(d.periodes) == 2 and d.periodes[1][1] == dt.timedelta(hours=1) and d.crons[0][1:] == (0, 20),
      "startup, period(now, Nmin|Nhour), cron reconnus")
check(len(d.etats) == 3 and "f1" in d.services, "state_trigger (noms, liste, expression + state_hold) et @service reconnus")
for forme, essai in [
    ("time_trigger sans argument", lambda: d.time_trigger()),
    ("time_trigger period(now, 5sec)", lambda: d.time_trigger("period(now, 5sec)")),
    ("time_trigger cron avec jour", lambda: d.time_trigger("cron(0 20 1 * *)")),
    ("time_trigger cron heure 25", lambda: d.time_trigger("cron(0 25 * * *)")),
    ("time_trigger sans parenthèses", lambda: d.time_trigger(f1)),
    ("time_trigger argument nommé", lambda: d.time_trigger("startup", kw=1)),
    ("state_trigger vide", lambda: d.state_trigger()),
    ("state_trigger expression ordre", lambda: d.state_trigger("switch.a > 3")),
    ("state_trigger attribut", lambda: d.state_trigger("switch.exemple_relais.attr")),
    ("state_trigger nom + expression", lambda: d.state_trigger("switch.a", "switch.b == 'on'")),
    ("state_trigger state_hold sans expression", lambda: d.state_trigger("switch.a", state_hold=3)),
    ("state_trigger argument nommé inconnu", lambda: d.state_trigger("switch.a == 'on'", state_hold_false=3)),
    ("state_trigger nom réservé non listé", lambda: d.state_trigger("pyscript.chauffage_inconnu")),
]:
    check(leve((runtime.FormeNonPriseEnCharge, corr.NomInconnu), essai), "forme refusée : " + forme)
check(leve(runtime.FormeNonPriseEnCharge, d.enregistrer_service, f1), "service enregistré deux fois : refusé")

print("--- Déclencheurs : appels produits ---")
a, n = None, runtime.Valeur("on", {}, "switch.exemple_relais")
appels = d.notifier("switch.exemple_relais", a, n, T0)
check(len(appels) == 1 and appels[0].fonction is f2 and appels[0].arguments["var_name"] == "switch.exemple_relais"
      and appels[0].arguments["value"] == "on" and appels[0].arguments["old_value"] is None, "changement de valeur : appel avec var_name, value, old_value")
off = runtime.Valeur("off", {}, "switch.exemple_relais")
appels = d.notifier("switch.exemple_relais", n, off, T0)
check(len(appels) == 1, "passage à off : l'appel sans maintien part, celui à maintien attend")
check(d.prochaine_echeance() == T0 + dt.timedelta(seconds=125), "prochaine échéance = fin du maintien")
check(d.echeances(T0 + dt.timedelta(seconds=124)) == [], "maintien non terminé : rien")
dus = d.echeances(T0 + dt.timedelta(seconds=125))
check(len(dus) == 1 and dus[0].fonction is f3 and dus[0].arguments["value"] == "off", "maintien terminé : appel rendu une fois")
check(d.echeances(T0 + dt.timedelta(seconds=300)) == [] and d.prochaine_echeance() is None, "appel rendu une seule fois")
d.notifier("switch.exemple_relais", n, off, T0)
d.notifier("switch.exemple_relais", off, n, T0 + dt.timedelta(seconds=60))
check(d.echeances(T0 + dt.timedelta(seconds=500)) == [], "condition cessée pendant le maintien : minuterie annulée")
memes_attributs = d.notifier("pyscript.chauffage_calendar_state", runtime.Valeur("a", {"x": 1}), runtime.Valeur("a", {"x": 2}), T0)
check(memes_attributs == [], "nom seul : un changement d'attributs sans changement de valeur ne déclenche pas")
check(len(d.notifier("pyscript.chauffage_calendar_state", runtime.Valeur("a"), runtime.Valeur("b"), T0)) == 1, "nom seul : changement de valeur")
recu = []
d.state_trigger("input_boolean.chauffage_general")(f3)
appel = d.notifier("input_boolean.chauffage_general", None, runtime.Valeur("on"), T0)[0]
check(appel.lancer() is None, "Appel.lancer filtre les arguments selon la signature (f3 n'accepte que `value`)")
ordre = d.trier([runtime.Appel(f1, "essais", {}), runtime.Appel(f1, "regulateur", {}), runtime.Appel(f1, "calendrier", {}),
                 runtime.Appel(f1, "regulateur", {"n": 2})])
check([x.module for x in ordre] == ["calendrier", "regulateur", "regulateur", "essais"] and ordre[2].arguments == {"n": 2},
      "échéances simultanées : ordre fixe ORDRE, puis ordre d'enregistrement")
check(runtime.ORDRE == ["fiche", "calendrier", "collecte", "garde_apprentissage", "regulateur", "apprentissage",
                        "modele_dalle", "garde_fou", "gaz", "piles", "essais"], "ORDRE conforme à la spécification")

print("--- Contexte relié : le bus déclenche les fonctions ---")
c3 = runtime.Contexte(fiche("plancher_5_pieces"), horloge=h)
recus = []
c3.relier_declencheurs(lambda apps: recus.extend(apps))
c3.declencheurs.module_courant = "regulateur"
c3.declencheurs.state_trigger("pyscript.chauffage_calendar_state")(f2)
c3.bus.ecrire("pyscript.chauffage_calendar_state", "x", {})
c3.bus.ecrire("pyscript.chauffage_calendar_state", "x", {"a": 1})
c3.bus.ecrire("pyscript.chauffage_calendar_state", "y")
check(len(recus) == 2, "écritures du bus : un appel par changement de valeur (%d)" % len(recus))

print("--- Chargement des 11 modules par fiche ---")
modules_sys_avant = set(sys.modules)
FICHES = ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais", "radiateurs_consigne_autonome"]
charges = {}
for nom_fiche in FICHES:
    c = runtime.Contexte(fiche(nom_fiche), monde=MondeSimule(), horloge=h)
    try:
        mods = runtime.charger_instance(c)
        charges[nom_fiche] = (c, mods)
        check(list(mods) == runtime.ORDRE, nom_fiche + " : 11 modules chargés dans l'ordre")
    except Exception as e:
        check(False, "%s : chargement : %r" % (nom_fiche, e))
        continue
    check(len(c.declencheurs.etats) >= 6 and len(c.declencheurs.periodes) >= 8 and len(c.declencheurs.services) >= 8,
          "%s : déclencheurs enregistrés (%d états, %d périodes, %d services)"
          % (nom_fiche, len(c.declencheurs.etats), len(c.declencheurs.periodes), len(c.declencheurs.services)))
    try:
        json.dumps(c.bus.exporter(), allow_nan=False)
        check(True, nom_fiche + " : mémoire exportable en JSON après chargement")
    except Exception as e:
        check(False, "%s : mémoire non sérialisable : %r" % (nom_fiche, e))

if len(charges) == len(FICHES):
    print("--- Isolation des instances ---")
    ca, ma = charges["plancher_5_pieces"]
    cb, mb = charges["radiateurs_3_pieces"]
    check(ma["regulateur"].FICHE is not mb["regulateur"].FICHE, "FICHE distinctes")
    check(sorted(ma["regulateur"].ZONES) != sorted(mb["regulateur"].ZONES), "ZONES distinctes : %s / %s"
          % (sorted(ma["regulateur"].ZONES), sorted(mb["regulateur"].ZONES)))
    check(ma["regulateur"] is not mb["regulateur"] and ma["regulateur"].__name__ != mb["regulateur"].__name__,
          "modules distincts, noms uniques par instance (%s)" % ma["regulateur"].__name__)
    check(ma["regulateur"].state is not mb["regulateur"].state and ma["regulateur"].log is not None,
          "objet `state` propre à chaque instance")
    avant_b = cb.bus.exporter()
    ca.bus.ecrire("pyscript.chauffage_suivi_claude", "en_cours", {"x": 1})
    check(cb.bus.lire("pyscript.chauffage_suivi_claude") is None and cb.bus.exporter() == avant_b,
          "une écriture dans le bus de A n'apparaît pas dans le bus de B")
    ma["regulateur"].datetime = "horloge de A"
    check(mb["regulateur"].datetime is not ma["regulateur"].datetime, "remplacer `datetime` dans A ne touche pas B")
    check(ma["regulateur"].chauffage_fiche is mb["regulateur"].chauffage_fiche, "module pur chauffage_fiche partagé (sans état)")
    check(ca.declencheurs is not cb.declencheurs and ca.declencheurs.services.keys() == cb.declencheurs.services.keys(),
          "déclencheurs propres à chaque instance, mêmes services")
    restes = []
    for nom_mod in sys.modules:
        if re.search(r"_i\d+$", nom_mod) or nom_mod == "chauffage_fiche":
            restes.append(nom_mod)
    check(restes == [], "après chargement : ni module d'instance ni `chauffage_fiche` dans sys.modules %s" % restes)
    check(leve(RuntimeError, getattr, env, "state"), "_env inaccessible hors chargement (RuntimeError)")
    check(env.CHARGEMENT is None, "_env.CHARGEMENT remis à None")
    check(leve(RuntimeError, lambda: getattr(env, "service")) and leve(AttributeError, getattr, env, "__path__"),
          "_env : noms d'environnement refusés hors chargement, protocole d'import intact")

print("--- Restauration de sys.modules, même en cas d'erreur ---")
sentinelle = type(sys)("chauffage_fiche")
sys.modules["chauffage_fiche"] = sentinelle
c = runtime.Contexte(fiche("plancher_5_pieces"), monde=MondeSimule(), horloge=h)
runtime.charger_instance(c, ["gaz"])
check(sys.modules.get("chauffage_fiche") is sentinelle, "ancienne valeur de sys.modules['chauffage_fiche'] rétablie")


def explose(*a, **k):
    raise RuntimeError("panne simulée")


c = runtime.Contexte(fiche("plancher_5_pieces"), monde=MondeSimule(), horloge=h, objets={"time_trigger": explose})
check(leve(RuntimeError, runtime.charger_instance, c, ["gaz"]), "erreur pendant le chargement propagée")
check(sys.modules.get("chauffage_fiche") is sentinelle and env.CHARGEMENT is None, "après erreur : sys.modules et _env rétablis")
check(not [n for n in sys.modules if re.search(r"_i\d+$", n)], "après erreur : aucun module d'instance laissé")
del sys.modules["chauffage_fiche"]
c = runtime.Contexte(fiche("plancher_5_pieces"), monde=MondeSimule(), horloge=h, objets={"time_trigger": explose})
leve(RuntimeError, runtime.charger_instance, c, ["gaz"])
check("chauffage_fiche" not in sys.modules, "après erreur : `chauffage_fiche` absent s'il l'était avant")
check(leve(ValueError, runtime.charger_instance, c, ["inconnu"]), "module inconnu refusé")

print("--- service.call ---")
m = MondeSimule()
c = runtime.Contexte(fiche("plancher_5_pieces"), monde=m, horloge=h)
c._service.call("weather", "get_forecasts", entity_id="weather.exemple", type="hourly", blocking=True, return_response=True)
c._service.call("climate", "set_temperature", entity_id="climate.test_tete", temperature=21.0)
check(m.appels[0] == ("weather", "get_forecasts", {"entity_id": "weather.exemple", "type": "hourly"}, True),
      "service.call : blocking retiré, return_response transmis à part")
check(m.appels[1] == ("climate", "set_temperature", {"entity_id": "climate.test_tete", "temperature": 21.0}, False),
      "service.call sans réponse demandée")
check(leve(runtime.FormeNonPriseEnCharge, c._service, "domaine.service"), "@service avec argument refusé")
check(leve(NotImplementedError, getattr, c._tache, "sleep"), "task.* refusé explicitement")

print()
print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
