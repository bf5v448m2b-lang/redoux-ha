"""Banc de la grille horaire (grille.py) : recopie lundi et samedi, suivi, périodes, copie de modèle, cas croisés avec
la carte JavaScript. Sans Home Assistant."""
import copy
import importlib
import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
INTEGRATION_DIR = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.chauffage_fiche()      # met la racine du dépôt dans le chemin d'import

gr = importlib.import_module("custom_components.chauffage_predictif.grille")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def cases(plages):
    c = ["0"] * gr.NB_CASES
    for a, b in plages:
        for i in range(a, b):
            c[i] = "1"
    return "".join(c)


VIDE = cases([])
MATIN_SOIR = cases([(14, 18), (36, 45)])           # 07:00-09:00 et 18:00-22:30

print("--- Grille vide ---")
g0 = gr.grille_vide()
check(all(g0["jours"][j] == VIDE for j in gr.cm.JOURS) and all(g0["suit"].values()) and g0["modele_de"] is None,
      "tout vide, tous les jours suivent")
check(gr.valider(g0) == [], "grille vide valide")

print("--- Recopie ---")
g = gr.appliquer(g0, "lundi", MATIN_SOIR)
check(all(g["jours"][j] == MATIN_SOIR for j in ["lundi", "mardi", "mercredi", "jeudi", "vendredi"]), "lundi -> mardi à vendredi")
check(g["jours"]["samedi"] == VIDE and g["jours"]["dimanche"] == VIDE, "le week-end n'est pas touché")
check(g0["jours"]["lundi"] == VIDE, "fonction pure : la grille d'origine est inchangée")
g = gr.appliquer(g, "mercredi", cases([(16, 20)]))
check(g["suit"]["mercredi"] is False and g["suit"]["mardi"] is True, "mercredi modifié ne suit plus")
g = gr.appliquer(g, "lundi", cases([(10, 12)]))
check(g["jours"]["mercredi"] == cases([(16, 20)]) and g["jours"]["mardi"] == cases([(10, 12)])
      and g["jours"]["vendredi"] == cases([(10, 12)]), "lundi remodifié : mercredi inchangé, les autres suivent")
g = gr.resuivre(g, "mercredi")
check(g["suit"]["mercredi"] is True and g["jours"]["mercredi"] == g["jours"]["lundi"], "resuivre : mercredi recopie le lundi")
g = gr.appliquer(g, "lundi", MATIN_SOIR)
check(g["jours"]["mercredi"] == MATIN_SOIR, "après resuivre, mercredi suit de nouveau")

gs = gr.appliquer(g0, "samedi", cases([(16, 44)]))
check(gs["jours"]["dimanche"] == cases([(16, 44)]), "samedi -> dimanche")
gs = gr.appliquer(g0, "dimanche", cases([(20, 30)]))
gs = gr.appliquer(gs, "samedi", cases([(16, 44)]))
check(gs["jours"]["dimanche"] == cases([(20, 30)]) and gs["suit"]["dimanche"] is False,
      "dimanche modifié puis samedi modifié : dimanche inchangé")
gs = gr.resuivre(gs, "dimanche")
check(gs["jours"]["dimanche"] == cases([(16, 44)]) and gs["suit"]["dimanche"], "resuivre le dimanche : recopie le samedi")
gm = gr.appliquer(g0, "lundi", MATIN_SOIR)
gm = gr.appliquer(gm, "mardi", MATIN_SOIR)
check(gm["suit"]["mardi"] is True, "mardi remis à l'identique du lundi : il suit toujours")
check(gr.resuivre(g0, "lundi") == g0, "resuivre sur le lundi : sans effet")

print("--- Refus ---")
for jour, c in [("lundi", "01"), ("lundi", "2" * 48), ("lundi", None), ("jeudi_saint", VIDE)]:
    try:
        gr.appliquer(g0, jour, c)
        check(False, "refus : %r %r" % (jour, c))
    except ValueError:
        check(True, "refus : %r %r" % (jour, (c or "")[:6]))

print("--- Périodes ---")
p = gr.periodes(g0)
check(all(p[j] == [("Éco", "00:00", "00:00")] for j in gr.cm.JOURS), "grille vide : une période Éco 00:00-00:00 par jour")
p = gr.periodes(gr.appliquer(g0, "lundi", cases([(14, 18), (36, 45)])))
check(p["lundi"] == [("Éco", "00:00", "07:00"), ("Confort", "07:00", "09:00"), ("Éco", "09:00", "18:00"),
                     ("Confort", "18:00", "22:30"), ("Éco", "22:30", "00:00")], "07:00-09:00 et 18:00-22:30 : %s" % p["lundi"])
check(p["mardi"] == p["lundi"] and p["samedi"] == [("Éco", "00:00", "00:00")], "mardi comme lundi, samedi Éco")
p = gr.periodes(gr.appliquer(g0, "samedi", cases([(0, 48)])))
check(p["samedi"] == [("Confort", "00:00", "00:00")], "journée entière Confort")
p = gr.periodes(gr.appliquer(g0, "samedi", cases([(0, 3), (47, 48)])))
check(p["samedi"] == [("Confort", "00:00", "01:30"), ("Éco", "01:30", "23:30"), ("Confort", "23:30", "00:00")],
      "Confort aux deux bouts de la journée : %s" % p["samedi"])
# Chaque jour : les périodes se suivent sans trou ni chevauchement et couvrent 24 h.
plein = True
for jour, liste in gr.periodes(gr.appliquer(g0, "lundi", MATIN_SOIR)).items():
    fins = [d for _m, d, _f in liste][1:] + ["00:00"]
    plein = plein and liste[0][1] == "00:00" and all(f == s for (_m, _d, f), s in zip(liste, fins))
    plein = plein and all(liste[i][0] != liste[i + 1][0] for i in range(len(liste) - 1))
check(plein, "périodes contiguës, modes alternés")
check(gr.nombre_periodes(g0) == 7 and gr.nombre_periodes(gr.appliquer(g0, "lundi", MATIN_SOIR)) == 5 * 5 + 2, "nombre de périodes")

print("--- Copie de modèle ---")
src = gr.appliquer(g0, "lundi", MATIN_SOIR)
cp = gr.copie_modele(src, "Z1")
check(cp["modele_de"] == "Z1" and cp["jours"] == src["jours"] and cp["suit"] == src["suit"], "copie fidèle, marquée Z1")
cp = gr.appliquer(cp, "lundi", cases([(0, 2)]))
cp["jours"]["samedi"] = cases([(1, 2)])
check(src["jours"]["lundi"] == MATIN_SOIR and src["jours"]["samedi"] == VIDE and src["modele_de"] is None,
      "modifier la copie ne change pas la source")

print("--- Validation ---")
mauvaise = copy.deepcopy(g0)
del mauvaise["jours"]["jeudi"]
mauvaise["jours"]["lundi"] = "0101"
mauvaise["jours"]["mardi"] = "x" * 48
e = gr.valider(mauvaise)
check(len(e) == 3 and any("jeudi" in x for x in e) and any("lundi" in x for x in e) and any("mardi" in x for x in e),
      "trois erreurs lisibles : %s" % e)
check(gr.valider(None) != [] and gr.valider({}) != [], "grille absente refusée")
check(gr.valider({"jours": g0["jours"]}) != [], "suivi absent refusé")
try:
    gr.normaliser(mauvaise)
    check(False, "normaliser refuse une grille fausse")
except ValueError:
    check(True, "normaliser refuse une grille fausse")
check(gr.normaliser(src) == src, "normaliser rend la même grille")

print("--- Cas croisés avec la carte JavaScript ---")
FICHIER_CAS = os.path.join(ICI, "donnees", "grille_cas.json")
with open(FICHIER_CAS, encoding="utf-8") as f:
    liste_cas = json.load(f)["cas"]
for cas in liste_cas:
    g = gr.grille_vide()
    for op in cas["operations"]:
        if op[0] == "appliquer":
            g = gr.appliquer(g, op[1], cases(op[2]))
        else:
            g = gr.resuivre(g, op[1])
    voulu_jours = {j: cases(cas["attendu"]["jours"].get(j, [])) for j in gr.cm.JOURS}
    voulu_suit = {j: cas["attendu"]["suit"].get(j, True) for j in gr.JOURS_SUIVANTS}
    check(g["jours"] == voulu_jours and g["suit"] == voulu_suit, "Python : " + cas["nom"])

if shutil.which("node"):
    r = subprocess.run(["node", os.path.join(ICI, "grille_cas.js")], capture_output=True, text=True)
    for ligne in r.stdout.splitlines():
        print("  " + ligne)
    check(r.returncode == 0 and r.stdout.count("OK") == len(liste_cas), "JavaScript : les %d cas sont conformes %s" % (len(liste_cas), r.stderr[-300:]))
else:
    print("  node absent : cas JavaScript sautés")

print("--- Tableau de bord et carte ---")
tableau = importlib.import_module("custom_components.chauffage_predictif.tableau")
conf = tableau.configuration_tableau({"options": {}}, [], ["Z1"])
vues = {v["title"]: v for v in conf["views"]}
check("Programme" in vues and "Calendrier" not in vues and [c["type"] for c in vues["Programme"]["cards"]][:3] == ["heading", "markdown", "custom:chauffage-predictif-grille"],
      "vue « Programme » : la semaine habituelle en haut, avec la grille")
check(list(vues).index("Programme") == 1 and list(vues).index("Programme") < list(vues).index("Pièces") and list(vues)[-1] == "Aide",
      "vue Programme juste après Maison, avant l'Aide")
check(tableau.types_de_cartes(conf) <= set(tableau.TYPES_CARTES), "types de cartes connus")
avec_cal = {v["title"]: v for v in tableau.configuration_tableau({"options": {"calendrier": {"entite": "calendar.exemple"}}}, [], ["Z1"])["views"]}
check("calendar" in [c["type"] for c in avec_cal["Programme"]["cards"]] and "Calendrier" not in avec_cal,
      "la vue Programme porte aussi les exceptions")
check("Programme" in [v["title"] for v in tableau.configuration_tableau({"options": {}}, [], [])["views"]]
      and "custom:chauffage-predictif-grille" not in [c["type"] for v in tableau.configuration_tableau({"options": {}}, [], [])["views"] if v["title"] == "Programme" for c in v["cards"]],
      "sans zone : la vue Programme n'a pas de grille")
js = os.path.join(INTEGRATION_DIR, "frontend", "grille.js")
with open(js, encoding="utf-8") as f:
    texte_js = f.read()
check(os.path.exists(js) and "http://" not in texte_js and "https://" not in texte_js and "import " not in texte_js.replace("// ", ""),
      "carte en JavaScript pur : aucune adresse externe, aucun import")
check("chauffage-predictif-grille" in texte_js and "touch-action: pan-y" in texte_js, "carte déclarée, glissement horizontal sans bloquer le défilement")

print("--- Semaine proposée ---")
prop = gr.proposee()
check(gr.valider(prop) == [], "semaine proposée valide")
check(prop["jours"]["lundi"] == cases([(12, 16), (34, 44)]) and prop["jours"]["vendredi"] == prop["jours"]["lundi"],
      "lundi-vendredi : 6-8 h et 17-22 h en demi-heures")
check(prop["jours"]["samedi"] == cases([(16, 44)]) and prop["jours"]["dimanche"] == prop["jours"]["samedi"],
      "samedi-dimanche : 8-22 h")
check(all(prop["suit"].values()) and prop["modele_de"] is None, "mardi-vendredi et dimanche suivent leur référence")
check(gr.normaliser(prop) == prop and gr.nombre_periodes(prop) == 5 * 5 + 2 * 3, "normalisable ; 25 + 6 périodes")
check(gr.depuis_heures({"lundi": [0, 23]})["jours"]["lundi"] == "11" + "0" * 44 + "11", "une heure coche ses deux demi-heures")
check(gr.depuis_heures({})["jours"] == gr.grille_vide()["jours"], "semaine sans heure : grille vide")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
