"""Banc de l'aération et de la saison affichée : cœur identique à « À la fraîche », calcul d'une maison d'été, textes. Sans Home Assistant."""
import datetime as dt
import hashlib
import importlib
import os
import sys
import types
from zoneinfo import ZoneInfo

RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DOSSIER = os.path.join(RACINE, "custom_components", "chauffage_predictif")
paquet = types.ModuleType("redoux_pur")
paquet.__path__ = [DOSSIER]
sys.modules["redoux_pur"] = paquet
aeration, ap, saison = [importlib.import_module("redoux_pur." + n) for n in ("aeration", "aeration_pur", "saison")]
echecs = []


def check(ok, nom):
    print(("  OK    " if ok else "  ÉCHEC ") + nom)
    if not ok:
        echecs.append(nom)


print("--- Copie de « À la fraîche » ---")
# Les corrections se font dans « À la fraîche », puis se recopient (seule la ligne d'importation du cœur change).
EMPREINTES = {"aeration.py": "c3127fc8fff33965", "aeration_meteo.py": "a8b7fbaf00639753"}
for nom, attendue in EMPREINTES.items():
    texte = open(os.path.join(DOSSIER, nom), encoding="utf-8").read().replace("from . import protection_coeur as coeur", "from . import coeur")
    check(hashlib.sha256(texte.encode()).hexdigest()[:16] == attendue, "%s : copie exacte" % nom)

print("--- Saison affichée ---")
J = 86400.0
m = {}
check(saison.suivre(m, 0, False, False) == "chauffage", "au départ : chauffage")
check(saison.suivre({}, 0, False, True) == "protection", "installée en été : protection tout de suite")
saison.suivre(m, 0, True, False)
check(saison.suivre(m, 4.9 * J, False, True) == "chauffage" and saison.suivre(m, 5 * J, False, True) == "protection", "protection après 5 jours sans chauffe")
check(saison.suivre(m, 9 * J, False, False) == "protection", "un jour frais ne change rien")
check(saison.suivre(m, 9 * J, True, True) == "chauffage" and saison.suivre(m, 10 * J, False, True) == "chauffage", "une chauffe ramène le chauffage, sans va-et-vient")

print("--- Une maison en été ---")
TZ = ZoneInfo("Europe/Paris")
MAINTENANT = dt.datetime(2043, 7, 15, 12, 0, tzinfo=TZ)


def maison(dehors, mesure=26.0, pilote=True, loin=None):
    points = [(float(i), dehors(MAINTENANT + dt.timedelta(hours=i)), 10.0) for i in range(48)]
    cfg = {"latitude": 47.0, "longitude": 0.0, "plafond_chaud": 25.0, "confort": 20.0, "vitrages_sans_volet": {"bureau": [(1.0, 0.0)]},
           "volets": {"cover.sud": {"piece": "sejour", "nom_piece": "Séjour", "vitrages": [[4.0, 180.0, 0.1]], "pilote": pilote}}}
    ent = {"maintenant": MAINTENANT, "points_meteo": points, "dehors_sur": None, "nuages": None, "reel": True, "pieces": {}, "loin": loin,
           "etats": {"cover.sud": ("open", 100)}}
    h = MAINTENANT.timestamp()
    pieces = {c: {"mesure": (mesure, h), "k": 0.05, "ouverte": False, "aeree": True} for c in ("sejour", "bureau")}
    calcul = ap.calculer(cfg, ent, {}, pieces, 10.0, 19.0)
    mem = aeration.memoire_vide()
    vue = {"h": h, "maison": calcul["maison"], "dehors": None, "meteo": dehors(MAINTENANT), "au_soleil": False, "temps": "sunny", "heure_annonce": 21.0,
           "clim": None, "points": [[h + p[0] * 3600, p[1], p[2], "sunny", None, None] for p in points], "chaud": True, "forte_chaleur": True,
           "muets": {f: ("23:00", "07:00") for f in ("creneau", "ouvrir", "fermer")}, "prevenir_ouvrir": True, "dedans": {}, "dehors_affiche": dehors(MAINTENANT)}
    noms = {"sejour": "séjour", "bureau": "Bureau"}
    messages = aeration.passer(mem, vue, noms, TZ)
    return calcul, messages, ap.publier(mem, vue, calcul["pieces"], noms, TZ, MAINTENANT, False)


calcul, messages, p = maison(lambda t: 32.0 if 9 <= t.hour < 22 else 18.0)
check(p["etat"] == "prevue" and p["debut"].startswith("2") and p["piece"] in ("séjour", "Bureau") and p["gain"] > 0, "nuit fraîche : une plage, de %s à %s" % (p["debut"], p["fin"]))
sejour, bureau = p["pieces"]
check(sejour["volets"].startswith("Fermés de") and sejour["aerer"].startswith("de ") and sejour["temperature"] == 26.0 and sejour["maximum"] > 26, "séjour : %s" % sejour)
check(bureau["volets"] == "Non pilotés", "pièce sans volet piloté")
check(calcul["pieces"]["sejour"]["avec"] < calcul["pieces"]["sejour"]["sans"], "fermer les volets sert à quelque chose")
_c, _m, p = maison(lambda t: 30.0)
check(p["etat"] == "rien" and "pas assez frais" in p["explication"] and p["pieces"][0]["aerer"] == "pas assez frais dehors", "nuit chaude : rien, et la raison")
_c, _m, p = maison(lambda t: 4.0, mesure=20.0, pilote=False)
check(p["etat"] == "rien" and p["pieces"][0]["volets"] == "Non pilotés", "hiver : rien à ouvrir")
semaine = [(float(i), 17.0 + (12.0 if i > 90 else 0.0) + (5.0 if 8 <= (MAINTENANT + dt.timedelta(hours=i)).hour < 20 else -5.0), 10.0) for i in range(36, 168)]
doux = lambda t: 17.0 + (5.0 if 8 <= t.hour < 20 else -5.0)
_c, _m, p = maison(doux, mesure=22.5)
check(p["etat"] == "rien" and "Chaleur en vue" not in p["explication"], "semaine douce, ou anticipation éteinte : rien à faire")
calcul, _m, p = maison(doux, mesure=22.5, loin=semaine)
vue_loin = calcul["maison"]["anticipe"] or calcul["maison"]["attente"]
check(vue_loin and 90 < vue_loin["h"] < 168 and "la maison dépasserait 25 °C" in p["explication"] + p["anticipation"], "canicule dans quatre jours : vue, et dite")
check(ap.calculer({"latitude": 47.0, "longitude": 0.0}, {"maintenant": MAINTENANT, "points_meteo": []}, {}, {}, None, 19.0)["maison"] is None, "sans prévisions : aucun calcul")
print("RESULTAT:", "ÉCHEC" if echecs else "OK")
sys.exit(1 if echecs else 0)
