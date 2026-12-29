"""Banc pur du lot 6 : import / export de la mémoire, diagnostics (masquage), liste de mise en service, recherche de
suppression de mémoire. Aucune importation de Home Assistant."""
import copy
import importlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

runtime = moteur_importable.runtime()
P = "custom_components.chauffage_predictif"
tm = importlib.import_module(P + ".transfert_memoire")
diag = importlib.import_module(P + ".diagnostics")
mes = importlib.import_module(P + ".mise_en_service")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def refuse(fonction, *a):
    try:
        fonction(*a)
    except tm.ErreurImport as e:
        return str(e)
    return None


def memoire_exemple():
    bus = runtime.Bus()
    bus.persister("pyscript.chauffage_modele", "apprentissage", {"version": 4, "zones": {"sejour": {"k": 1.5}}})
    bus.persister("pyscript.chauffage_gaz", "ok", {})
    bus.poser_reglage("input_number.chauffage_confort", "20.0")
    m = bus.exporter()
    m["enregistre_le"] = "2054-12-14T23:50:00+01:00"
    return m


print("--- Aller-retour export -> import ---")
m = memoire_exemple()
d = diag.construire({"titre": "t", "mode": "observation", "data": {}, "options": {}}, [], [], m, [], [], {}, {}, [])
texte = json.dumps(d, ensure_ascii=False)
m2 = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(texte)))
check(m2 == m, "mémoire identique après export puis import")
enveloppe = json.dumps({"home_assistant": {}, "integration_manifest": {}, "data": d})
check(tm.extraire_memoire(tm.lire_texte(enveloppe)) == m, "enveloppe de HA acceptée")
bus = runtime.Bus()
bus.restaurer(m2)
check(bus.exporter()["cles"] == m["cles"] and bus.exporter()["reglages"] == m["reglages"], "le runtime recharge la mémoire à l'identique")

print("--- Refus ---")
check("tronqué" in (refuse(tm.lire_texte, texte[:len(texte) // 2]) or ""), "fichier tronqué refusé avec message")
check(refuse(tm.lire_texte, "") is not None, "fichier vide refusé")
check(refuse(tm.extraire_memoire, {"format": "autre"}) is not None, "autre format refusé")
autre = copy.deepcopy(d)
autre["version_diagnostic"] = 99
check("autre version" in (refuse(tm.extraire_memoire, autre) or ""), "autre version de diagnostic refusée")
mauvais = copy.deepcopy(m)
mauvais["version_moteur"] = 99
check(refuse(tm.valider_memoire, mauvais) is not None, "mémoire d'une autre version du moteur refusée")
mauvais = copy.deepcopy(m)
mauvais["cles"]["pyscript.chauffage_inconnu"] = {"v": "x", "a": {}, "maj": "2054-01-01T00:00:00+00:00"}
check(refuse(tm.valider_memoire, mauvais) is not None, "nom inconnu refusé")
mauvais = copy.deepcopy(m)
mauvais["cles"]["pyscript.chauffage_gaz"]["maj"] = "hier"
check(refuse(tm.valider_memoire, mauvais) is not None, "date illisible refusée")
vide = copy.deepcopy(d)
vide["memoire"] = {"version_moteur": 1, "cles": {}, "reglages": {}}
check(refuse(tm.extraire_memoire, vide) is not None, "mémoire vide refusée")

print("--- Résumé et pièces ---")
r = tm.resume(m, {"sejour": "Séjour", "chambre": "Chambre"})
check(r["bloquant"] is None and "Séjour" in r["texte"] and "2054-12-14" in r["texte"], "résumé : pièces reconnues et date")
r = tm.resume(m, {"salon": "Salon"})
check(r["bloquant"] is not None, "aucune pièce en commun : bloqué")
m_sans = {"version_moteur": 1, "cles": {"pyscript.chauffage_gaz": m["cles"]["pyscript.chauffage_gaz"]}, "reglages": {}}
check(tm.resume(m_sans, {"a": "A"})["bloquant"] is None, "mémoire sans pièces : non bloquée")

print("--- Reprise depuis un moteur pyscript (lecture seule) ---")
etats = {"pyscript.chauffage_modele": {"etat": "apprentissage", "attributs": {"zones": {"sejour": {}}}, "maj": "2054-12-15T10:00:00+01:00"},
         "pyscript.chauffage_gaz": {"etat": "unavailable", "attributs": {}, "maj": None},
         "pyscript.chauffage_regulateur": {"etat": "reel", "attributs": {}, "maj": None},
         "input_number.chauffage_confort": {"etat": "20.5", "attributs": {"min": 5}, "maj": "2054-12-15T09:00:00+01:00"}}
rep = tm.memoire_depuis_etats(etats, ["pyscript.chauffage_modele", "pyscript.chauffage_gaz"], "2054-12-15T12:00:00+01:00")
check(list(rep["cles"]) == ["pyscript.chauffage_modele"], "seuls les états persistés disponibles sont repris")
check(list(rep["reglages"]) == ["input_number.chauffage_confort"], "réglages repris")
check(tm.valider_memoire(rep) is rep, "mémoire reprise valide pour le runtime")

print("--- Diagnostics : masquage ---")
# Valeurs fictives construites ici pour ne pas figurer en clair dans le dépôt.
IEEE = ":".join(["00", "11", "22", "33", "44", "55", "66", "77"])
IP1 = ".".join(["10", "0", "0", "20"])
IP2 = ".".join(["10", "0", "0", "5"])
MAC = ":".join(["a0", "b1", "c2", "d3", "e4", "f5"])
conf = {"titre": "Chauffage", "mode": "actif", "data": {},
        "options": {"notifications": {"services": ["notify.mobile_app_telephone_de_marie"]},
                    "chaudiere": {"minuterie_interne": {"ieee": IEEE, "actif": True}}}}
cmd = [{"heure": "x", "domaine": "notify", "service": "mobile_app_telephone_de_marie", "donnees": {"message": "ok"}},
       {"heure": "x", "domaine": "climate", "service": "set_temperature", "donnees": {"entity_id": "climate.test_tete", "ip": IP1}}]
dd = diag.construire(conf, [], [], m, cmd, [{"erreur": "echec vers " + IP2 + " " + MAC + ""}], {}, {}, [])
sortie = json.dumps(dd, ensure_ascii=False)
for secret in ["telephone_de_marie", IEEE, IP1, IP2, MAC]:
    check(secret not in sortie, "masqué : " + secret)
check("climate.test_tete" in sortie and dd["memoire"] == m, "entités utiles et mémoire conservées")

print("--- Mise en service ---")
avec_relais = {"chaudiere": {"relais": "switch.test_relais"}}
seule = {"chaudiere": {"relais": None}}
check(mes.cases_requises(avec_relais) == ["relais_pose"], "avec relais (radiateurs) : une case déclarée")
check(mes.cases_requises(seule) == [], "relais sans objet : aucune case déclarée (têtes et simulation sont mesurées)")
import datetime as _dt
depuis = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=30)
apres = depuis + _dt.timedelta(hours=73)
avec_relais = dict(avec_relais, actif_depuis=depuis.isoformat())
seule = dict(seule, actif_depuis=depuis.isoformat())
check(not mes.liste_validee(avec_relais, apres), "non validée au départ")
o = mes.appliquer(avec_relais, {}, apres)
check(not mes.liste_validee(o, apres) and "valide_le" not in o["mise_en_service"], "incomplète : non validée")
o = mes.appliquer(avec_relais, {"relais_pose": True}, apres)
check(mes.liste_validee(o, apres) and "valide_le" in o["mise_en_service"], "complète : validée et datée")
check(mes.liste_validee(seule, apres), "chaudière seule : validée sans relais")
check("mise_en_service" not in avec_relais, "options d'origine non modifiées")

print("--- Pièces à faire correspondre (clés de pièce différentes) ---")
etat_pv = {"v": "ok", "a": {}, "maj": "2054-01-01T00:00:00+00:00"}
mem = {"version_moteur": runtime.VERSION_PERSISTANCE, "enregistre_le": "2054-12-14T23:50:00+01:00", "reglages": {
    "input_button.piles_ancienne_piece": copy.deepcopy(etat_pv), "input_button.piles_cuisine": copy.deepcopy(etat_pv)},
    "cles": {
    "pyscript.chauffage_modele": {"v": "ok", "maj": "2054-01-01T00:00:00+00:00", "a": {
        "zones": {"ancienne_piece": {"k": 1.5}, "cuisine": {"k": 2}}, "maj": "2054-01-01T00:00:00+00:00"}},
    "pyscript.chauffage_regulateur": {"v": "ok", "maj": "2054-01-01T00:00:00+00:00", "a": {
        "zones": {"cuisine": {"tolerance_ancienne_piece": 1, "tolerance_cuisine": 2}}}},
    "pyscript.chauffage_garde_fou": {"v": "ok", "maj": "2054-01-01T00:00:00+00:00", "a": {
        "alertes": {"avance_ancienne_piece_2054-12-14T05:10:00+01:00": 1}}},
    "pyscript.chauffage_regulateur_memoire": {"v": "ok", "maj": "2054-01-01T00:00:00+00:00", "a": {
        "journal": [{"zone": "ancienne_piece", "note": "ancienne_piece : cycle appris"}, {"zone": "cuisine"}]}},
    "pyscript.chauffage_volets": {"v": "ok", "maj": "2054-01-01T00:00:00+00:00", "a": {
        "volets": {"cover.exemple": {"zone": "ancienne_piece", "entite": "sensor.temperature_ancienne_piece"}}}}}}
connues = {"salon": "Salon", "cuisine": "Cuisine", "chambre": "Chambre"}
inc, lib = tm.pieces_a_rapprocher(mem, connues)
check(inc == ["ancienne_piece"] and lib == ["chambre", "salon"], "pièce inconnue et pièces libres repérées (clés identiques seules)")
r = tm.renommer_pieces(mem, {"ancienne_piece": "salon"})
a = r["cles"]
check("salon" in a["pyscript.chauffage_modele"]["a"]["zones"] and "ancienne_piece" not in json.dumps(a["pyscript.chauffage_modele"]),
      "zones du modèle renommées")
check(a["pyscript.chauffage_modele"]["a"]["zones"]["salon"] == {"k": 1.5} and a["pyscript.chauffage_modele"]["a"]["zones"]["cuisine"] == {"k": 2},
      "la mémoire de salon est celle de ancienne_piece ; cuisine intacte")
check(a["pyscript.chauffage_regulateur"]["a"]["zones"]["cuisine"] == {"tolerance_salon": 1, "tolerance_cuisine": 2}, "clé composée tolerance_<clé>")
check(list(a["pyscript.chauffage_garde_fou"]["a"]["alertes"]) == ["avance_salon_2054-12-14T05:10:00+01:00"], "clé composée avance_<clé>_<date>")
check(a["pyscript.chauffage_regulateur_memoire"]["a"]["journal"][0] == {"zone": "salon", "note": "salon : cycle appris"}, "valeurs et journal")
check(a["pyscript.chauffage_volets"]["a"]["volets"] == {"cover.exemple": {"zone": "salon", "entite": "sensor.temperature_ancienne_piece"}},
      "noms d'entités jamais touchés")
check("input_button.piles_salon" in r["reglages"] and "input_button.piles_ancienne_piece" not in r["reglages"], "bouton de piles renommé")
check(set(r["cles"]) == set(mem["cles"]), "noms d'états du moteur intacts")
check("ancienne_piece" in json.dumps(mem), "mémoire d'origine non modifiée")
check(tm.pieces_de_la_memoire(r) == ["cuisine", "salon"], "pièces de la mémoire après renommage")
check(tm.renommer_pieces(mem, {"ancienne_piece": None}) == mem and tm.renommer_pieces(mem, {}) == mem, "ne pas reprendre : rien ne change")
check(refuse(tm.renommer_pieces, mem, {"ancienne_piece": "cuisine"}) is not None, "pièce qui a déjà sa mémoire refusée")
mem2 = copy.deepcopy(mem)
mem2["cles"]["pyscript.chauffage_modele"]["a"]["zones"]["autre"] = {}
check(refuse(tm.renommer_pieces, mem2, {"ancienne_piece": "salon", "autre": "salon"}) is not None, "une pièce ne reçoit qu'une mémoire")
# clé qui en contient une autre : chambre_1 n'est pas touchée par le renommage de chambre
mem3 = copy.deepcopy(mem)
mem3["cles"]["pyscript.chauffage_modele"]["a"]["zones"] = {"chambre": {"k": 1}, "chambre_1": {"k": 2}}
r3 = tm.renommer_pieces(mem3, {"chambre": "parents"})
check(r3["cles"]["pyscript.chauffage_modele"]["a"]["zones"] == {"parents": {"k": 1}, "chambre_1": {"k": 2}}, "chambre_1 distincte de chambre")
res = tm.resume(r, connues, {"ancienne_piece": "salon"})
check("Mémoire de « ancienne_piece » reprise pour : Salon" in res["texte"] and res["bloquant"] is None, "résumé listant la correspondance")
res = tm.resume(mem, connues, {"ancienne_piece": None})
check("non reprise" in res["texte"], "résumé : pièce non reprise")

print("--- Aucune suppression de mémoire par le code ---")
dossier = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
trouve = []
for nom in sorted(os.listdir(dossier)):
    if nom.endswith(".py"):
        t = open(os.path.join(dossier, nom), encoding="utf-8").read()
        if nom == "memoire.py":
            # Seule exception : « repartir de zéro », qui archive d'abord (vérifié plus bas) puis retire.
            t = re.sub(r"    async def async_repartir_de_zero\(self\):.*?(?=\n    async def |\Z)", "", t, flags=re.S)
        # Un `async_remove` d'entité (plateformes) est permis ; sur un Store ou un fichier, jamais.
        if re.search(r"(store|archive|veille)\w*\.async_remove\(|\.unlink\(|os\.remove\(|rmtree", t, re.I):
            trouve.append(nom)
check(trouve == [], "aucun async_remove / suppression de fichier dans la colle %s" % trouve)
memo = open(os.path.join(dossier, "memoire.py"), encoding="utf-8").read()
zero = re.search(r"    async def async_repartir_de_zero\(self\):.*?(?=\n    async def |\Z)", memo, re.S).group(0)
check(zero.index("async_archiver()") < zero.index("async_remove()") and "raise ArchivageImpossible" in zero
      and zero.index("raise ArchivageImpossible") < zero.index("async_remove()"),
      "repartir de zéro : archive d'abord, et rien n'est retiré si l'archivage échoue")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
