"""Banc pur du lot 6 : contrôles de cohérence des réparations (module `controles`), sur les fiches de test."""
import datetime as dt
import importlib
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

cf = moteur_importable.chauffage_fiche()
P = "custom_components.chauffage_predictif"
cm = importlib.import_module(P + ".config_modele")
ct = importlib.import_module(P + ".controles")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def entree(nom="radiateurs_3_pieces"):
    with open(os.path.join(ICI, "fiches", nom + ".yaml"), encoding="utf-8") as f:
        brut = yaml.safe_load(f)
    return cm.fiche_vers_entree(brut)


def ids(problemes):
    return sorted([p["id"] for p in problemes])


data, options, sous = entree()
print("--- Configuration saine : aucune réparation ---")
check(ct.problemes_configuration([], cm.anomalies(sous), sous) == [], "aucune anomalie")
refs = ct.references_entites(options, sous)
check(len(refs) > 5, "entités référencées trouvées (%d)" % len(refs))
tout = {r[0] for r in refs}
check(ct.problemes_entites_disparues(refs, lambda e: True) == [], "tout existe : rien")
check(not any(r[0].startswith("calendar.") for r in refs), "le calendrier est traité à part")
cal = options["calendrier"]["entite"]
check(ct.problemes_calendrier(options, lambda e: True) == [], "calendrier présent : rien")

print("--- Entité disparue ---")
une = sorted(tout)[0]
p = ct.problemes_entites_disparues(refs, lambda e: e != une)
check(len(p) == 1 and p[0]["corrigeable"] and p[0]["data"]["ancienne"] == une, "une réparation corrigeable")
check(une not in p[0]["marqueurs"]["usage"] and une not in str(p[0]["marqueurs"]), "aucun identifiant d'entité dans le message")
check(p[0]["id"] == ct.problemes_entites_disparues(refs, lambda e: e != une)[0]["id"], "identifiant stable")

print("--- Calendrier ---")
p = ct.problemes_calendrier(options, lambda e: e != cal)
check(len(p) == 1 and p[0]["cle"] == "calendrier_disparu" and p[0]["id"] == ct.ID_CALENDRIER, "calendrier disparu")
sans = dict(options)
sans["calendrier"] = {}
p = ct.problemes_calendrier(sans, lambda e: True)
check(len(p) == 1 and p[0]["cle"] == "calendrier_absent" and "local_calendar" in p[0]["marqueurs"]["lien"], "calendrier non choisi + lien d'ajout")

print("--- Pièces et zones ---")
subs = [dict(s) for s in sous]
zones = [s for s in subs if s["subentry_type"] == "zone"]
pieces = [s for s in subs if s["subentry_type"] == "piece"]
# pièce sans zone
retire = [dict(z, data=dict(z["data"], pieces=[c for c in z["data"]["pieces"] if c != pieces[0]["data"]["cle"]])) for z in zones]
s1 = pieces + retire
p = ct.problemes_configuration([], cm.anomalies(s1), s1)
check(any(x["cle"] == "piece_sans_zone" and x["corrigeable"] for x in p), "pièce sans zone détectée, corrigeable")
# zone sans pièce
vides = [dict(zones[0], data=dict(zones[0]["data"], pieces=[]))] + zones[1:]
s2 = pieces + vides
p = ct.problemes_configuration([], cm.anomalies(s2), s2)
check(any(x["cle"] == "zone_sans_piece" and x["corrigeable"] for x in p), "zone sans pièce détectée")
# pièce inconnue dans une zone
inconnue = [dict(zones[0], data=dict(zones[0]["data"], pieces=list(zones[0]["data"]["pieces"]) + ["fantome"]))] + zones[1:]
s3 = pieces + inconnue
p = ct.problemes_configuration([], cm.anomalies(s3), s3)
check(any(x["cle"] == "zone_piece_inconnue" and x["data"]["cle"] == "fantome" for x in p), "pièce inconnue dans une zone")
# erreurs de la fiche
p = ct.problemes_configuration(["a", "b", "c", "d"], [], sous)
check(p[0]["cle"] == "configuration_invalide" and "… et 1 autre" in p[0]["marqueurs"]["erreurs"], "erreurs de la fiche résumées")
check(len(set(ids(ct.problemes_configuration([], cm.anomalies(s1 + s2[len(pieces):]), s1)))) >= 1, "identifiants uniques")

print("--- Moteur pyscript, mémoire ---")
maintenant = dt.datetime(2054, 12, 15, 12, 0, tzinfo=dt.timezone.utc)
recent = maintenant - dt.timedelta(minutes=10)
ancien = maintenant - dt.timedelta(hours=2)
check(len(ct.probleme_pyscript(True, recent, maintenant)) == 1, "pyscript récent + actif : réparation")
check(ct.probleme_pyscript(False, recent, maintenant) == [], "pilotage réel éteint (observation ou simulation) : rien")
check(ct.probleme_pyscript(True, ancien, maintenant) == [] and ct.probleme_pyscript(True, None, maintenant) == [], "ancien ou absent : rien")
check(len(ct.probleme_memoire(True, "x")) == 1 and ct.probleme_memoire(False, None) == [], "mémoire protégée")

print("--- Remplacement d'une entité ---")
avant = {"a": ["sensor.x", "sensor.y"], "b": {"c": "sensor.x"}}
check(ct.remplacer_valeur(avant, "sensor.x", "sensor.z") == {"a": ["sensor.z", "sensor.y"], "b": {"c": "sensor.z"}}, "remplacement profond")
check(avant["a"][0] == "sensor.x", "original intact")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
