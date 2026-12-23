"""Banc : fonctions de calcul de suivi/bilan_quotidien.py (sans réseau)."""
import datetime as dt
import importlib.util
import os

chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "suivi", "bilan_quotidien.py")
spec = importlib.util.spec_from_file_location("bilan", chemin)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
ok = True


def check(cond, msg):
    global ok
    print(("  OK  " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


UTC = dt.timezone.utc


def h(heure, minute=0):
    return dt.datetime(2054, 11, 13, heure, minute, tzinfo=UTC)


# Gaz attendu : base hors chauffage + coût horaire mesuré × heures de marche ; rien si une valeur n'est pas mesurée
att = b.gaz_attendu(3.0, 4.0, 5.0)
check(abs(att - 23.0) < 1e-9, "gaz attendu 23,0 (3,0 + 4,0 × 5,0) : %s" % att)
check(b.gaz_attendu(None, 4.0, 5.0) is None and b.gaz_attendu(3.0, None, 5.0) is None and b.gaz_attendu(3.0, 4.0, None) is None,
      "une valeur non mesurée : pas d'attendu (aucune valeur supposée)")
check(b.anomalies_gaz([(0.1, 20.0)]) == [], "écart + 0,1 : pas d'anomalie")
check(b.anomalies_gaz([(2.5, 5.0)]) == [], "écart + 2,5 (50 %) mais sous le plancher de 3 kWh : bruit")
check(len(b.anomalies_gaz([(1, 20.0), (7.0, 20.0)])) == 1, "écart + 7 sur 20 (35 %) : anomalie")
check(b.anomalies_gaz([(5.0, 40.0)]) == [], "écart + 5 sur 40 (12 %) : rien")
check(len(b.anomalies_gaz([(5, 20.0), (5, 20.0), (5, 20.0)])) == 1, "trois jours à + 5 sur 20 (25 % de 60) : anomalie sur 3 jours")
check(b.anomalies_gaz([(5, 20.0), (5, 20.0)]) == [], "deux jours seulement : pas d'anomalie sur 3 jours")
relais = [(h(10), h(12))]
tetes = {"annexe": [(h(10), h(12))], "salon": [(h(11), h(12))]}
heures, demarrages, seules = b.heures_marche(relais, tetes, h(8), h(14), 1, ["annexe"])
check(abs(heures - 2.0) < 1e-6 and demarrages == 1 and abs(seules - 1.0) < 1e-6, "petites pièces seules : 1,0 h sur 2,0 h de relais (%.2f, %d, %.2f)" % (heures, demarrages, seules))
check(b.anomalies_chaudiere(2.0, 1.0) == [] and len(b.anomalies_chaudiere(2.0, 1.2)) == 1 and len(b.anomalies_chaudiere(14.5, 0.0)) == 1,
      "alertes chaudière : 1,0 h seules non, 1,2 h oui, 14,5 h oui")
check(b.anomalie_confort("salon", 19.9, 20.5) is not None, "Confort : 19,9 pour 20,5 → anomalie (repère 20,0 : tolérance 0,3 + 0,2)")
check(b.anomalie_confort("salon", 20.1, 20.5) is None and b.anomalie_confort("chambre", None, 20.5) is None, "20,1 : non ; mesure absente : non")
check(b.anomalie_confort("salon", 19.4, 20.5, 0.8) is not None and b.anomalie_confort("salon", 19.6, 20.5, 0.8) is None,
      "tolérance réglée 0,8 : repère 19,5 (19,4 signalé, 19,6 non)")
check(b.tolerance_reglee({"reglages": {"TOLERANCE_ARRIVEE": 0.8}}) == 0.8 and b.tolerance_reglee({"reglages": {}}) == 0.3
      and b.tolerance_reglee(None) == 0.3, "tolérance réglée lue dans la fiche, 0,3 par défaut")
check(b.anomalie_silence("annexe", 3.5) is not None and b.anomalie_silence("annexe", 2.5) is None,
      "silences : 3,5 h signalé, 2,5 h non (même repère pour toutes les pièces)")
sil = b.plus_long_silence_h([h(2), h(3), h(8)], h(0), h(10))
check(abs(sil - 5.0) < 1e-6, "plus long silence : 5 h entre 03:00 et 08:00")
check(b.texte_heures(3.1667) == "3 h 10", "texte d'heures")
# Verrou et pause de la sécurité
verrou = {"verrou_chauffe": True, "defauts_chauffe": 3, "pause_chauffe_depuis": "2054-12-11T11:00:00+00:00"}
m = b.anomalie_securite(verrou, dt.datetime(2054, 12, 12, 20, 5, tzinfo=UTC))
check(m is not None and "OFF puis ON" in m and "3 échecs" in m and dt.datetime(2054, 12, 11, 11, tzinfo=UTC).astimezone().strftime("%d/%m à %H:%M") in m, "verrou signalé : %s" % m)
pause = {"verrou_chauffe": False, "defauts_chauffe": 1, "pause_chauffe_depuis": "2054-12-12T19:30:00+00:00"}
m = b.anomalie_securite(pause, dt.datetime(2054, 12, 12, 20, 5, tzinfo=UTC))
check(m is not None and "pause de sécurité en cours" in m, "pause de moins d'une heure signalée")
check(b.anomalie_securite(pause, dt.datetime(2054, 12, 12, 21, 0, tzinfo=UTC)) is None, "pause finie : rien")
check(b.anomalie_securite({"verrou_chauffe": False, "pause_chauffe_depuis": None}, h(20)) is None, "aucun défaut : rien")
# Pièces issues de la fiche de test
fiche = b.contexte.charger_fiche(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fiches", "plancher_5_pieces.yaml"))
check(b.chauffage_fiche_petites(fiche) == ["cuisine", "chambre_2"], "petites pièces lues dans la fiche : %s" % b.chauffage_fiche_petites(fiche))
print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
