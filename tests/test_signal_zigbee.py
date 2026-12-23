"""Banc du suivi du signal Zigbee (module pur `signal_zigbee`) : bandes RSSI et LQI, textes, âge, tendance sur 7 jours."""
import importlib.util
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
spec = importlib.util.spec_from_file_location("signal_zigbee_teste", os.path.join(DOSSIER, "signal_zigbee.py"))
sz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sz)

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


print("--- Bandes RSSI (dBm) : celles du moteur des piles ---")
source = open(os.path.join(DOSSIER, "moteur", "piles.py"), encoding="utf-8").read()
bandes = [float(x) for x in re.search(r"^BANDES_RSSI = \[([^\]]*)\]", source, re.M).group(1).split(",")]
check(list(sz.BANDES_RSSI) == bandes, "mêmes seuils que moteur/piles.py : %s" % bandes)
libelles = re.search(r"^LIBELLES_SIGNAL = \[([^\]]*)\]", source, re.M).group(1)
check([x.strip().strip('"').lower() for x in libelles.split(",")] == [x.lower() for x in sz.LIBELLES], "mêmes libellés que le moteur")
for valeur, attendu in ((-30, 0), (-65, 0), (-65.1, 1), (-70, 1), (-75, 1), (-75.1, 2), (-85, 2), (-85.1, 3), (-100, 3)):
    check(sz.niveau_rssi(valeur) == attendu, "RSSI %s dBm : %s" % (valeur, sz.LIBELLES[attendu]))
check(sz.niveau_rssi(None) is None and sz.niveau_rssi("abc") is None and sz.niveau_rssi(True) is None, "RSSI illisible : aucun niveau")
check(sz.niveau_rssi("-72") == 1, "RSSI en texte lu")

print("--- Bandes LQI (0 à 255) ---")
for valeur, attendu in ((255, 0), (150, 0), (149, 1), (100, 1), (99, 2), (50, 2), (49, 3), (0, 3)):
    check(sz.niveau_lqi(valeur) == attendu, "LQI %s : %s" % (valeur, sz.LIBELLES[attendu]))
check(sz.niveau_lqi(None) is None, "LQI absent : aucun niveau")

print("--- Choix de la mesure et textes ---")
e = sz.evaluer(-72, 40)
check(e["libelle"] == "Correct" and e["valeur"] == "−72 dBm" and e["mesure"] == "rssi", "le RSSI passe avant le LQI : %s" % e["valeur"])
e = sz.evaluer(None, 120)
check(e["libelle"] == "Correct" and e["mesure"] == "lqi" and e["valeur"] == "qualité 120 sur 255", "sans RSSI : le LQI (%s)" % e["valeur"])
check(sz.evaluer(None, None) is None and sz.evaluer("x", "y") is None, "aucune mesure : None")
check(sz.evaluer(-90, None)["pastille"] == "🔴" and sz.evaluer(-50, None)["pastille"] == "🟢" and sz.evaluer(-80, None)["pastille"] == "🟠", "pastilles")
check(sz.texte_age(0) == "à l'instant" and sz.texte_age(12) == "il y a 12 min" and sz.texte_age(180) == "il y a 3 h"
      and sz.texte_age(3 * 1440) == "il y a 3 jours" and sz.texte_age(None) == "âge inconnu", "âge de la mesure")

print("--- Tendance sur 7 jours ---")
jours = {}
for jour, valeur in (("2043-03-01", -60), ("2043-03-01", -62), ("2043-03-02", -61)):
    sz.noter(jours, jour, valeur)
check(jours == {"2043-03-01": [-122.0, 2], "2043-03-02": [-61.0, 1]}, "moyenne du jour : somme et nombre")
check(sz.tendance(jours, "rssi")["etat"] is None and "pas encore assez" in sz.tendance(jours, "rssi")["texte"], "deux jours : aucun avis")
stable = {}
for rang, valeur in enumerate((-70, -71, -70, -69, -70, -71)):
    sz.noter(stable, "2043-03-%02d" % (rang + 1), valeur)
check(sz.tendance(stable, "rssi")["etat"] == "stable" and "stable" in sz.tendance(stable, "rssi")["texte"], "signal régulier : stable")
baisse = {}
for rang, valeur in enumerate((-60, -61, -65, -68, -70, -72, -74)):
    sz.noter(baisse, "2043-03-%02d" % (rang + 1), valeur)
t = sz.tendance(baisse, "rssi")
check(t["etat"] == "baisse" and "en baisse" in t["texte"] and "−12 dB" in t["texte"], "signal qui baisse : %s" % t["texte"])
hausse = {}
for rang, valeur in enumerate((-80, -79, -75, -72, -70, -68)):
    sz.noter(hausse, "2043-03-%02d" % (rang + 1), valeur)
check(sz.tendance(hausse, "rssi")["etat"] == "hausse", "signal qui monte : hausse")
lqi = {}
for rang, valeur in enumerate((200, 198, 190, 170, 150, 140)):
    sz.noter(lqi, "2043-03-%02d" % (rang + 1), valeur)
check(sz.tendance(lqi, "lqi")["etat"] == "baisse" and "dB" not in sz.tendance(lqi, "lqi")["texte"], "LQI en baisse, sans unité de dB")
long = {}
for rang in range(12):
    sz.noter(long, "2043-03-%02d" % (rang + 1), -70)
check(len(long) == sz.HISTORIQUE_JOURS + 1, "seuls les derniers jours sont gardés (%d)" % len(long))
check(sz.noter({}, "2043-03-01", None) == {}, "mesure illisible : rien noté")

print("--- Lignes lisibles ---")
ligne = sz.ligne_appareil("Tête du salon", sz.evaluer(-72, None), 5, sz.tendance(stable, "rssi"))
check(ligne == "🟡 Correct : Tête du salon (−72 dBm), mesure il y a 5 min, tendance : stable sur 7 jours.", ligne)
ligne = sz.ligne_appareil("Thermomètre du bureau", sz.evaluer(-88, None), 3 * 1440, None)
check(ligne.startswith("🔴 Très faible : Thermomètre du bureau") and "mesure ancienne, il y a 3 jours" in ligne, ligne)
check(sz.ligne_appareil("Volet du séjour", None, None, None) == "", "appareil sans mesure : pas de ligne")
check(sz.resume([]) == sz.TEXTE_AUCUN_SIGNAL, "résumé sans appareil")
check(sz.resume([{"nom": "A", "niveau": 0}, {"nom": "B", "niveau": 1}]) == "Le signal de vos appareils est bon ou correct.", "résumé : tout va bien")
check(sz.resume([{"nom": "A", "niveau": 0}, {"nom": "B", "niveau": 3}]) == "Un appareil a un signal faible : B.", "résumé : un appareil faible")
check(sz.resume([{"nom": "A", "niveau": 2}, {"nom": "B", "niveau": 3}]) == "2 appareils ont un signal faible : A, B.", "résumé : deux appareils faibles")
check(sz.resume([{"nom": "A", "niveau": None}]) == sz.TEXTE_AUCUN_SIGNAL, "résumé : rien de suivi")
check("activez les capteurs de signal dans Home Assistant" in sz.TEXTE_AUCUN_SIGNAL and "diagnostic" in sz.TEXTE_AUCUN_SIGNAL,
      "sans signal suivi : une phrase dit comment activer les capteurs")

print("--- Règles d'écriture ---")
textes = [sz.EXPLICATION, sz.TEXTE_AUCUN_SIGNAL, ligne, sz.resume([{"nom": "A", "niveau": 3}])]
check(not any("—" in t or "–" in t for t in textes), "aucun tiret cadratin")
check(not any(re.search(r"\b(sensor|switch|cover|climate|binary_sensor)\.\w+", t) for t in textes), "aucun identifiant d'entité")
check(all(m in sz.EXPLICATION for m in ("Bon", "Correct", "Faible", "Très faible", "pile", "prise ou un relais", "USB 3", "Wi-Fi")),
      "l'explication dit les niveaux, l'effet sur la pile, que faire")
check(len(sz.EXPLICATION) < 700, "explication courte (%d caractères)" % len(sz.EXPLICATION))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
