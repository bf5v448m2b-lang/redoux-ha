"""Mise en service : têtes mesurées (D4), simulation de 72 h mesurée, sécurité du plancher (D5),
réparation « tête échouée ». Aucune importation de Home Assistant."""
import datetime as dt
import importlib
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.runtime()   # prépare le paquet de l'intégration sans exécuter son __init__

P = "custom_components.chauffage_predictif"
mes = importlib.import_module(P + ".mise_en_service")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


T0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
TETES = [{"entite": "climate.a", "nom": "radiateur Séjour", "piece": "Séjour"},
         {"entite": "climate.b", "nom": "radiateur Chambre", "piece": "Chambre"}]
REUSSI = {"etat": "reussi", "raison": "S'est ouverte."}
ECHEC = {"etat": "echoue", "raison": "La tête ne chauffe pas."}


def opts(resultats=None, acceptees=None, relais=False, plancher=False, depuis=T0, mode="actif", declare=None):
    o = {"mode": mode, "emetteur": "plancher" if plancher else "radiateurs",
         "chaudiere": {"relais": "switch.r" if relais else None}}
    if depuis is not None:
        o["actif_depuis"] = depuis.isoformat()
    if resultats is not None:
        o["essai_tetes"] = {"resultats": resultats}
    m = dict(declare or {})
    if acceptees is not None:
        m["tetes_acceptees"] = acceptees
    if m:
        o["mise_en_service"] = m
    return o


APRES = T0 + dt.timedelta(hours=100)
tous_reussis = {"climate.a": REUSSI, "climate.b": REUSSI}

print("--- Têtes ---")
e = mes.etat(opts(tous_reussis), APRES, TETES)
check(e["etape"] == "pret" and e["reste_a_faire"] == [], "têtes réussies, 100 h : prêt")
check(e["tetes"] == {"climate.a": "reussi", "climate.b": "reussi"}, "statuts des têtes")
nouvelle = TETES + [{"entite": "climate.c", "nom": "radiateur Bureau", "piece": "Bureau"}]
e = mes.etat(opts(tous_reussis), APRES, nouvelle)
check(e["tetes"]["climate.c"] == "non_essayee" and e["etape"] == "a_completer", "tête ajoutée = non essayée, pas prêt")
check("Bureau" in " ".join(e["reste_a_faire"]) and "climate" not in " ".join(e["reste_a_faire"]),
      "la phrase nomme la tête sans identifiant")
echec = {"climate.a": REUSSI, "climate.b": ECHEC}
e = mes.etat(opts(echec), APRES, TETES)
check(e["tetes"]["climate.b"] == "echoue" and e["etape"] == "a_completer", "échec sans confirmation : pas prêt")
check("Chambre" in " ".join(e["reste_a_faire"]), "l'échec est nommé")
e = mes.etat(opts(echec, acceptees=["climate.b"]), APRES, TETES)
check(e["tetes"]["climate.b"] == "acceptee" and e["etape"] == "pret", "échec confirmé : prêt")
e = mes.etat(opts({"climate.a": REUSSI, "climate.b": REUSSI}, acceptees=["climate.b"]), APRES, TETES)
check(e["tetes"]["climate.b"] == "reussi", "un essai réussi l'emporte sur une ancienne confirmation")
o = mes.effacer_acceptations(opts(echec, acceptees=["climate.b"]), ["climate.b"])
check(mes.tetes_acceptees(o) == [], "un nouvel essai efface la confirmation")
check(not mes.liste_validee(opts(None), APRES, TETES), "aucun essai : non validée")
check(mes.liste_validee(opts(None), APRES, []), "aucune tête configurée : rien à confirmer")

print("--- Simulation mesurée ---")
o = opts(tous_reussis)
e = mes.etat(o, T0 + dt.timedelta(hours=71), TETES)
check(e["etape"] == "simulation" and not mes.liste_validee(o, T0 + dt.timedelta(hours=71), TETES), "71 h : simulation en cours")
check("1 h" in " ".join(e["reste_a_faire"]), "reste annoncé : 1 h")
e = mes.etat(o, T0 + dt.timedelta(hours=72), TETES)
check(e["etape"] == "pret", "72 h : prêt")
e = mes.etat(o, T0 + dt.timedelta(hours=72), TETES, autre_moteur=True)
check(e["etape"] == "a_completer" and "Arrêtez l'autre système de chauffage avant le pilotage réel." in e["reste_a_faire"],
      "autre moteur : pas de pilotage réel, phrase dans « reste à faire »")
e = mes.etat(o, T0 + dt.timedelta(hours=30), TETES, autre_moteur=True)
check(e["etape"] == "simulation" and "encore 42 h" in " ".join(e["reste_a_faire"]),
      "autre moteur : la simulation est comptée normalement")
e = mes.etat(opts(tous_reussis, depuis=None), APRES, TETES)
check(e["etape"] == "simulation" and not mes.liste_validee(opts(tous_reussis, depuis=None), APRES, TETES),
      "date de départ inconnue : jamais supposée, non validée")
o = opts(tous_reussis, declare={"simulation_3j": True}, depuis=None)
check(not mes.liste_validee(o, APRES, TETES), "la case « simulation_3j » déclarée ne suffit plus")
e = mes.etat(opts(tous_reussis, mode="observation"), APRES, TETES)
check(e["etape"] == "observation", "mode observation : étape observation")
e = mes.etat(opts(tous_reussis), APRES, TETES, pilotage_reel=True)
check(e["etape"] == "reel", "pilotage réel en marche : étape réel")

print("--- Relais et sécurité du plancher (D5) ---")
check(mes.cases_requises(opts(relais=True)) == ["relais_pose"], "radiateurs + relais : relais seul")
check(mes.cases_requises(opts(relais=True, plancher=True)) == ["relais_pose", "securite_plancher"],
      "plancher + relais : case sécurité plancher obligatoire")
check(mes.cases_requises(opts(relais=False, plancher=True)) == [], "plancher, commande « aucune » : pas de case")
check(mes.cases_requises(opts(relais=False)) == [], "radiateurs sans relais : pas de case")
o = opts(tous_reussis, relais=True, plancher=True, declare={"relais_pose": True})
check(not mes.liste_validee(o, APRES, TETES) and "Plancher" in " ".join(mes.etat(o, APRES, TETES)["reste_a_faire"]),
      "plancher sans la case : non validé, et la phrase dit quoi faire")
o = opts(tous_reussis, relais=True, plancher=True, declare={"relais_pose": True, "securite_plancher": True})
check(mes.liste_validee(o, APRES, TETES), "plancher avec les deux cases : validé")

print("--- appliquer ---")
base = opts(echec, relais=True)
n = mes.appliquer(base, {"relais_pose": True}, APRES, TETES)
check(not mes.liste_validee(n, APRES, TETES) and "valide_le" not in n["mise_en_service"], "échec non confirmé : pas de date")
n = mes.appliquer(base, {"relais_pose": True, "tetes_acceptees": ["climate.b"]}, APRES, TETES)
check(mes.liste_validee(n, APRES, TETES) and "valide_le" in n["mise_en_service"], "confirmé + relais : validé et daté")
check("mise_en_service" not in base, "options d'origine non modifiées")

print("--- Réparation « tête échouée » ---")
r = mes.problemes(dict(opts({"climate.a": REUSSI, "climate.b": dict(ECHEC, nom="Chambre")})))
check(len(r) == 1 and r[0]["id"].startswith("tete_echouee_") and r[0]["gravite"] == "avertissement", "une réparation par tête échouée")
check(r[0]["marqueurs"]["tete"] == "Chambre" and "schema" in r[0]["marqueurs"], "marqueurs : nom d'usage et schéma")
check(mes.problemes(opts({"climate.b": ECHEC}, acceptees=["climate.b"]), TETES) == [], "confirmée : plus de réparation")
check(mes.problemes(opts({"climate.b": ECHEC}, mode="observation"), TETES) == [], "observation : aucune réparation")
check(mes.problemes(opts(tous_reussis), TETES) == [], "têtes réussies : aucune réparation")
check(mes.problemes(opts({"climate.zz": ECHEC}), TETES) == [], "tête retirée de la configuration : aucune réparation")

print("--- Traductions de ce lot ---")
chemin = os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "translations", "_fr_C.json")
if os.path.exists(chemin):
    t = json.load(open(chemin, encoding="utf-8"))
    d = t["options"]["step"]["mise_en_service"]
    check("{schema}" in d["description"] and "{reste}" in d["description"], "écran Mise en service : {schema} et {reste}")
    check("tetes_acceptees" in d["data"] and "securite_plancher" in d["data"], "champs traduits")
    check("tete_echouee" in t["issues"] and "{schema}" in t["issues"]["tete_echouee"]["description"],
          "réparation tête échouée traduite avec {schema}")

print("--- Radiateurs électriques ---")
elec = {"mode": "actif", "type_chauffage": "electrique", "emetteur": "radiateurs", "chaudiere": {"commande": "aucune"}}
check(mes.cases_requises(elec) == ["relais_radiateurs"], "électrique : la case des relais des radiateurs")
phrases = " ".join(p for p in mes.etat(elec, tetes=[{"entite": "climate.a", "nom": "radiateur du séjour"}])["reste_a_faire"])
check("Relais des radiateurs" in phrases and "Essai des radiateurs" in phrases and "tête" not in phrases.lower(),
      "électrique : reste à faire sans tête")
elec_ok = mes.appliquer(elec, {"relais_radiateurs": True}, None, [])
check(elec_ok["mise_en_service"]["relais_radiateurs"] is True and "relais_radiateurs" not in
      [c for c, _p in mes._manques(elec_ok, None, [])], "électrique : case enregistrée")
t = json.load(open(os.path.join(os.path.join(ICI, "..", "custom_components", "chauffage_predictif"), "translations", "fr.json"), encoding="utf-8"))
check("relais_radiateurs" in t["options"]["step"]["mise_en_service_electrique"]["data"]
      and "tete_echouee_electrique" in t["issues"], "traductions électriques")

print("--- Semaine non enregistrée ---")
e = mes.etat(opts(tous_reussis), APRES, TETES, False, ["Jour"])
check(e["reste_a_faire"] == ["Enregistrez la semaine de Jour dans la page Programme."], "une zone : ligne « Enregistrez la semaine »")
check(e["etape"] == "pret" and mes.liste_validee(opts(tous_reussis), APRES, TETES), "la ligne ne bloque ni l'étape ni la liste validée")
e = mes.etat(opts(tous_reussis), APRES, TETES, False, ["Jour", "Nuit", "Cuisine"])
check(e["reste_a_faire"] == ["Enregistrez la semaine de Jour, Nuit et Cuisine dans la page Programme."], "plusieurs zones nommées")
e = mes.etat(opts(tous_reussis, mode="observation"), APRES, TETES, False, ["Jour"])
check(e["etape"] == "observation" and len(e["reste_a_faire"]) == 2 and "Programme" in e["reste_a_faire"][1], "ajoutée aussi en observation")
check(mes.etat(opts(tous_reussis), APRES, TETES, False, [])["reste_a_faire"] == [], "toutes enregistrées : rien à dire")

print("RESULTAT : " + ("OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)
