"""Banc : totaux de consommation de gaz (jour, semaine, mois, année) : module pur `conso_gaz`."""
import importlib
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
from datetime import date
cg = importlib.import_module("custom_components.chauffage_predictif.conso_gaz")
ECHECS = []


def check(cond, nom):
    print(("OK   " if cond else "ECHEC"), nom)
    if not cond:
        ECHECS.append(nom)



# 2043-01-01 est un jeudi : la semaine ISO du 2043-01-01 commence le lundi 2042-12-29.
RELEVES = {"2042-12-28": {"kwh": 5.0}, "2042-12-29": {"kwh": 10.0}, "2042-12-31": {"kwh": 20.0}, "2043-01-01": {"kwh": 30.0},
           "2043-01-02": {"kwh": 40.04}, "2043-02-03": {"kwh": 7.0}}
t = cg.totaux(RELEVES, 0.1, date(2043, 1, 3))
check(t["dernier_jour"] == {"date": "2043-02-03", "kwh": 7.0, "euros": 0.7}, "dernier jour connu")
check(t["semaine"]["debut"] == "2042-12-29" and t["semaine"]["fin"] == "2043-01-04", "semaine ISO à cheval sur deux années")
check(t["semaine"]["kwh"] == 100.0 and t["semaine"]["euros"] == 10.0 and t["semaine"]["jours"] == 4, "semaine : somme, euros, jours connus")
check(t["semaine"]["complete"] is False and t["semaine"]["dernier_jour"] == "2043-01-02" and t["semaine"]["jours_total"] == 7,
      "semaine en cours incomplète, dernier jour connu")
check(t["semaine_precedente"]["debut"] == "2042-12-22" and t["semaine_precedente"]["kwh"] == 5.0, "semaine précédente : un seul jour")
check(t["mois"]["kwh"] == 70.0 and t["mois"]["jours"] == 2 and t["mois"]["fin"] == "2043-01-31", "mois en cours")
check(t["mois_precedent"]["debut"] == "2042-12-01" and t["mois_precedent"]["kwh"] == 35.0, "mois précédent à cheval sur l'année")
check(t["annee"]["kwh"] == 77.0 and t["annee_precedente"]["kwh"] == 35.0, "année en cours et précédente")
check(cg.totaux(RELEVES, 0.1, date(2043, 2, 10))["annee"]["kwh"] == 77.0, "année : somme des deux mois")
check(cg.totaux(RELEVES, 0.1, date(2043, 3, 1))["mois_precedent"]["kwh"] == 7.0, "mois précédent : février")

sans = cg.totaux(RELEVES, None, date(2043, 1, 3))
check(sans["semaine"]["kwh"] == 100.0 and sans["semaine"]["euros"] is None and sans["dernier_jour"]["euros"] is None
      and sans["prix"] is None, "sans prix : pas d'euros")
for mauvais in (0, -1, "abc", float("nan")):
    check(cg.totaux(RELEVES, mauvais, date(2043, 1, 3))["mois"]["euros"] is None, "prix refusé : %r" % (mauvais,))
check(cg.totaux(RELEVES, "0,12", date(2043, 1, 3))["mois"]["euros"] is None, "prix avec virgule illisible : pas d'euros")

vide = cg.totaux({}, 0.1, date(2043, 1, 3))
check(vide["dernier_jour"] is None and vide["semaine"]["kwh"] is None and vide["semaine"]["jours"] == 0
      and vide["annee"]["complete"] is False, "relevés vides")
check(cg.totaux(None, 0.1, date(2043, 1, 3))["mois"]["kwh"] is None, "relevés absents")
sale = {"n'importe quoi": {"kwh": 3}, "2043-01-05": {"kwh": "x"}, "2043-01-06": "oups", "2043-01-07": {"kwh": 2.0}, "2043-01-08": 4.0}
check(cg.jours_releves(sale) == [(date(2043, 1, 7), 2.0), (date(2043, 1, 8), 4.0)], "entrées illisibles ignorées")

complet = {("2043-03-%02d" % j): {"kwh": 1.0} for j in range(1, 32)}
check(cg.totaux(complet, 0.5, date(2043, 3, 15))["mois"]["complete"] is True
      and cg.totaux(complet, 0.5, date(2043, 3, 15))["mois"]["euros"] == 15.5, "mois complet")
manquant = dict(complet)
del manquant["2043-03-10"]
check(cg.totaux(manquant, 0.5, date(2043, 3, 15))["mois"]["jours"] == 30
      and cg.totaux(manquant, 0.5, date(2043, 3, 15))["mois"]["complete"] is False, "jour manquant : mois incomplet")
check(cg.totaux({"2043-02-28": {"kwh": 1}}, 1, date(2044, 2, 10))["mois_precedent"]["jours_total"] == 31, "mois précédent de janvier")
check(cg.totaux({}, 1, date(2044, 3, 10))["mois_precedent"]["jours_total"] == 29, "février d'une année bissextile")

mois = cg.par_mois(RELEVES, 0.1, 12, date(2043, 2, 10))
check(len(mois) == 12 and mois[0]["mois"] == "2042-03" and mois[-1]["mois"] == "2043-02", "12 mois, du plus ancien au plus récent")
check(mois[-1]["kwh"] == 7.0 and mois[-2]["kwh"] == 70.0 and mois[-3]["kwh"] == 35.0 and mois[-4]["kwh"] is None,
      "mois : totaux, mois sans relevé à vide")
check(mois[-1]["libelle"] == "février 2043" and mois[-3]["libelle"] == "décembre 2042", "libellés français")
check(cg.par_mois(RELEVES, 0.1, 2)[-1]["mois"] == "2043-02" and len(cg.par_mois(RELEVES, 0.1, 2)) == 2, "fin par défaut : dernier jour connu")
check(cg.par_mois({}, 0.1) == [] and cg.par_mois({}, 0.1, 3, date(2043, 5, 1))[-1]["kwh"] is None, "par mois sans relevé")

sem = cg.par_semaine(RELEVES, 0.1, 3, date(2043, 1, 3))
check([s["debut"] for s in sem] == ["2042-12-15", "2042-12-22", "2042-12-29"] and sem[-1]["kwh"] == 100.0, "semaines ISO")
check(len(cg.par_semaine(RELEVES, 0.1)) == 8 and cg.par_semaine({}, 0.1) == [], "8 semaines par défaut ; vide")
check(cg.par_semaine(RELEVES, None, 1, date(2043, 1, 3))[0]["euros"] is None, "semaines sans prix")

if ECHECS:
    print("\n%d ECHEC(S)" % len(ECHECS))
    sys.exit(1)
print("\nTOUT OK")
