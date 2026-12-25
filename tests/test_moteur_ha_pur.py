"""Banc pur de la colle : décisions (barrière d'observation, notifications, redirection), journaux, plan des
déclencheurs, conversion d'états. Aucune importation de Home Assistant."""
import datetime as dt
import importlib
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

runtime = moteur_importable.runtime()
corr = moteur_importable.correspondance()
PAQUET_INTEGRATION = "custom_components.chauffage_predictif"
decisions = importlib.import_module(PAQUET_INTEGRATION + ".decisions")
const = importlib.import_module(PAQUET_INTEGRATION + ".const")

ok = True


def check(cond, msg):
    global ok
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


print("--- Observation : seules les lectures passent ---")
for domaine, service in [("calendar", "get_events"), ("weather", "get_forecasts")]:
    r = decisions.decider(const.MODE_OBSERVATION, domaine, service, {"entity_id": "calendar.exemple"})
    check(r[0] == decisions.PASSER, "lecture permise : %s.%s" % (domaine, service))
interdits = [("climate", "set_temperature", {"entity_id": "climate.test_tete", "temperature": 21}),
             ("climate", "set_hvac_mode", {"entity_id": "climate.test_tete", "hvac_mode": "heat"}),
             ("switch", "turn_on", {"entity_id": "switch.test_relais"}),
             ("switch", "turn_off", {"entity_id": "switch.test_relais"}),
             ("number", "set_value", {"entity_id": "number.test_decalage", "value": 1}),
             ("persistent_notification", "create", {"notification_id": "x", "title": "t", "message": "m"}),
             ("notify", "notifier_test", {"title": "t", "message": "m"}),
             ("calendar", "create_event", {"entity_id": "calendar.exemple"}),
             ("input_boolean", "turn_on", {"entity_id": "input_boolean.chauffage_general"}),
             ("homeassistant", "restart", {})]
for domaine, service, donnees in interdits:
    r = decisions.decider(const.MODE_OBSERVATION, domaine, service, donnees)
    check(r[0] == decisions.RETENIR, "retenu en observation : %s.%s" % (domaine, service))
check(leve(ValueError, decisions.decider, "autre", "climate", "turn_on", {}), "mode inconnu refusé")
original = {"entity_id": "calendar.exemple", "start_date_time": "x"}
decisions.decider(const.MODE_OBSERVATION, "calendar", "get_events", original)
check(original == {"entity_id": "calendar.exemple", "start_date_time": "x"}, "les données d'entrée ne sont pas modifiées")

print("--- Actif : notifications et redirection ---")
r = decisions.decider(const.MODE_ACTIF, "persistent_notification", "create", {"notification_id": "garde_fou_x", "title": "t"})
check(r[0] == decisions.PASSER and r[3]["notification_id"] == "chauffage_predictif_garde_fou_x", "identifiant de notification préfixé")
r = decisions.decider(const.MODE_ACTIF, "persistent_notification", "dismiss", {"notification_id": "chauffage_predictif_deja"})
check(r[3]["notification_id"] == "chauffage_predictif_deja", "préfixe jamais doublé")
r = decisions.decider(const.MODE_ACTIF, "persistent_notification", "create", {"title": "t", "message": "m"})
check("notification_id" not in r[3], "sans identifiant : HA en attribue un, rien n'est inventé")
r = decisions.decider(const.MODE_ACTIF, "climate", "set_temperature", {"entity_id": "climate.test_tete", "temperature": 21})
check(r == (decisions.PASSER, "climate", "set_temperature", {"entity_id": "climate.test_tete", "temperature": 21}),
      "appel ordinaire inchangé en actif")
r = decisions.decider(const.MODE_ACTIF, "input_boolean", "turn_off", {"entity_id": "input_boolean.chauffage_general"})
check(r == (decisions.PASSER, "switch", "turn_off", {"entity_id": "switch.chauffage_predictif_general"}),
      "réglage booléen redirigé vers l'entité propre")
r = decisions.decider(const.MODE_ACTIF, "input_number", "set_value", {"entity_id": "input_number.chauffage_confort", "value": 20})
check(r == (decisions.PASSER, "number", "set_value", {"entity_id": "number.chauffage_predictif_confort", "value": 20}),
      "réglage numérique redirigé vers l'entité propre")
r = decisions.decider(const.MODE_ACTIF, "input_button", "press", {"entity_id": "input_button.piles_tete_exemple_a"})
check(r[1] == "button" and r[3]["entity_id"] == "button.chauffage_predictif_piles_tete_exemple_a", "bouton de pile redirigé")
check(leve(ValueError, decisions.decider, const.MODE_ACTIF, "input_boolean", "turn_on",
           {"entity_id": ["input_boolean.chauffage_general", "light.exemple"]}), "appel mêlant réglage et autre entité refusé")
check(leve(ValueError, decisions.entity_id_propre, "sensor.exemple"), "entity_id_propre : refus d'un nom qui n'est pas un réglage")
tous = True
for nom in corr.PROPRES:
    tous = tous and decisions.entity_id_propre(nom).startswith(corr.PROPRES[nom][0] + ".chauffage_predictif_")
check(tous, "tous les réglages ont une entité propre au préfixe de l'intégration")

print("--- Journal borné ---")
anneau = decisions.Anneau(5)
for i in range(8):
    anneau.ajouter(decisions.entree_commande(dt.datetime(2054, 12, 10, tzinfo=dt.timezone.utc), "climate", "x",
                                             {"i": i, "t": dt.datetime(2054, 12, 10)}))
check(len(anneau) == 5 and anneau.total == 8, "anneau : 5 entrées gardées sur 8")
check(anneau.liste()[0]["donnees"]["i"] == 3 and isinstance(anneau.liste()[0]["donnees"]["t"], str), "plus anciennes oubliées, dates en texte")
check(const.TAILLE_JOURNAL_COMMANDES == 500 and const.TAILLE_JOURNAL_ERREURS == 100, "tailles 500 et 100 (spécification)")

print("--- Instance chargée : plan des déclencheurs, services ---")


class MondeVide(runtime.Monde):
    def __init__(self):
        self.appels = []

    def lire(self, nom):
        return None

    def appeler(self, domaine, service, donnees, reponse):
        self.appels.append((domaine, service))
        return None


for nom_fiche in ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais", "radiateurs_consigne_autonome", "exemple"]:
    ctx = runtime.Contexte(fiche(nom_fiche), monde=MondeVide())
    runtime.charger_instance(ctx)
    d = ctx.declencheurs
    plan = decisions.plan_declencheurs(d)
    check(len(plan["periodes"]) >= 3, nom_fiche + " : périodes distinctes %s" % [str(p) for p in plan["periodes"]])
    check((20, 0) in plan["horaires"], nom_fiche + " : horaire 20:00 (garde-fou)")
    interne = False
    for n in plan["noms_ha"]:
        if corr.cible(n)[0] != corr.HA:
            interne = True
    check(not interne and len(plan["noms_ha"]) > 0, nom_fiche + " : seuls des noms de HA sont surveillés (%d)" % len(plan["noms_ha"]))
    manque = [f for f in const.SERVICES_MOTEUR.values() if f not in d.services]
    check(not manque, nom_fiche + " : toutes les fonctions de service existent " + str(manque))
    premiers = decisions.appels_premiere_echeance(d)
    rangs = [runtime.ORDRE.index(a.module) for a in premiers]
    check(rangs == sorted(rangs) and len(premiers) == len(d.periodes), nom_fiche + " : premier passage des périodes en ordre fixe")
    un_cinq = decisions.appels_periode(d, dt.timedelta(minutes=5))
    rangs = [runtime.ORDRE.index(a.module) for a in un_cinq]
    check(len(un_cinq) >= 5 and rangs == sorted(rangs), nom_fiche + " : période de 5 min : %d appels en ordre fixe" % len(un_cinq))
    check(len(decisions.appels_horaire(d, 20, 0)) == 1 and decisions.appels_horaire(d, 3, 3) == [], nom_fiche + " : horaires")
    check(len(d.demarrage) >= 8, nom_fiche + " : %d fonctions « startup »" % len(d.demarrage))

print("--- Conversion d'un état de HA ---")


class FauxEtat:
    def __init__(self, **champs):
        self.__dict__.update(champs)


etat = FauxEtat(state="heat", attributes={"temperature": 21.5, "suite": [1]}, entity_id="climate.test_zzz",
                             last_updated=1, last_changed=2, last_reported=3)
v = decisions.valeur_depuis_etat(runtime, etat)
check(v == "heat" and v.temperature == 21.5 and v.last_changed == 2 and v.entity_id == "climate.test_zzz", "état converti en Valeur")
etat.attributes["suite"].append(2)
check(v.suite == [1], "les attributs sont copiés (pas de partage avec HA)")
check(decisions.valeur_depuis_etat(runtime, None) is None, "état absent : None")

print("--- Avertissements écrits pour une chaudière ---")
source = open(os.path.join(moteur_importable.DOSSIER_INTEGRATION, "moteur", "garde_fou.py"), encoding="utf-8").read()
check('"%s"' % decisions.TITRE_RESUME in source and decisions.GAZ_TROP_TOT in source, "ces textes sont toujours dans le moteur")
RESUME = {"title": decisions.TITRE_RESUME, "message": "Chaudière aujourd'hui : 0 h 00 de marche, 0 démarrage(s)."}
AVANCE = {"title": "Préchauffe trop tôt : séjour", "message": "séjour a atteint 21 °C 70 min avant le CONFORT de 07:00 : gaz dépensé trop tôt."}
SANS = {"chaudiere": {"commande": "aucune"}}
for options, garde, texte in ((SANS, False, "chaudière autonome sans capteur de marche"), (dict(SANS, type_chauffage="electrique"), False, "radiateurs électriques"),
                              (dict(SANS, type_chauffage="pac"), False, "pompe à chaleur"),
                              ({"chaudiere": {"commande": "aucune", "marche": "binary_sensor.marche"}}, True, "chaudière autonome suivie"),
                              ({"chaudiere": {"commande": "relais", "relais": "switch.relais"}}, True, "chaudière commandée"), ({}, True, "options vides")):
    check((decisions.adapter_avertissement("notify", RESUME, options) == RESUME) == garde, "résumé du soir, %s : %s" % (texte, "envoyé" if garde else "sans objet"))
check(decisions.adapter_avertissement("notify", AVANCE, dict(SANS, type_chauffage="electrique"))["message"].endswith("énergie dépensée trop tôt.")
      and decisions.adapter_avertissement("notify", AVANCE, SANS) == AVANCE and "gaz" in AVANCE["message"], "préchauffe trop tôt : pas de gaz sans chaudière à gaz")
check(decisions.adapter_avertissement("climate", {"entity_id": "climate.x"}, SANS) == {"entity_id": "climate.x"}
      and decisions.adapter_avertissement("persistent_notification", {"notification_id": "x"}, SANS) == {"notification_id": "x"}, "les autres appels passent tels quels")

print("--- Consignes initiales et dates ---")
check(decisions.reglages_initiaux({"consignes": {"confort": 20, "eco": 17.5, "absent": 14, "hors_gel": 10}}) ==
      {"input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.5",
       "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0"}, "4 consignes saisies")
check(decisions.reglages_initiaux({"consignes": {"confort": "vingt", "eco": True}}) == {}, "valeurs non numériques ignorées")
check(decisions.reglages_initiaux({}) == {} and decisions.reglages_initiaux(None) == {}, "pas de consignes : rien d'inventé")
check(decisions.jour_local("2054-12-10T23:50:00+01:00") == "2054-12-10" and decisions.jour_local("x") is None, "jour_local")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
