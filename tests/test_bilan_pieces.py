"""Banc du bilan des pièces sur 24 heures (bilan_pieces.py)."""
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone

spec = importlib.util.spec_from_file_location("bilan_pieces", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom_components",
                                                                         "chauffage_predictif", "bilan_pieces.py"))
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)
ok = True
H0 = datetime(2055, 1, 11, tzinfo=timezone.utc)


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


def journee(temperature, heures=24, mode=lambda h: "CONFORT" if 7 <= h < 22 else "ECO"):
    mem = {}
    for k in range(heures * 60):
        h = k / 60.0
        bp.noter(mem, H0 + timedelta(minutes=k), {"s": {"temperature": temperature(h), "cible_optimisee": 20.0 if mode(h) == "CONFORT" else 17.0,
                                                        "mode_calendrier": mode(h), "source_temperature": "sonde"}})
    return mem


m = journee(lambda h: 20.0)
check(280 <= len(m["pieces"]["s"]) <= 290, "un relevé toutes les 5 minutes")
b = bp.bilan(m["pieces"]["s"])
check(b == {"ecart": 0.0, "depassement": 0.0, "sous_h": 0.0, "confort_h": 14.0}, "pièce parfaite, première heure mise de côté %s" % b)
b = bp.bilan(journee(lambda h: 18.5 if h < 10 else 21.5 if h < 12 else 19.6)["pieces"]["s"])
check(b["depassement"] == 1.5 and b["sous_h"] == 2.0 and b["ecart"] == 0.4, "montée lente, dépassement, puis tenue : %s" % b)
check(bp.phrase(b) == "Sur 14 h de Confort : écart habituel 0,4 °C, au plus 1,5 °C au-dessus de la consigne, et 2 h à plus de 1 °C en dessous.", bp.phrase(b))
check(bp.bilan(journee(lambda h: 19.0, 8)["pieces"]["s"]) is None, "trop peu de Confort : rien n'est affirmé")
m = journee(lambda h: 20.0)
bp.noter(m, H0 + timedelta(hours=60), {"s": {"temperature": None, "cible_optimisee": 20.0, "mode_calendrier": "CONFORT"}, "n": {}})
check(m["pieces"]["s"] == [] and "n" in m["pieces"], "relevés de plus de 24 heures oubliés, thermomètre muet ignoré")
bp.noter(m, H0 + timedelta(hours=61), {})
check(m["pieces"] == {}, "pièce supprimée : oubliée")
m = journee(lambda h: 20.0, 16)
b = bp.bilan([r for r in m["pieces"]["s"] if not "T10" <= r[0][10:13] < "T13"] )
check(b["confort_h"] < 5.1, "trois heures d'arrêt : une nouvelle heure de montée est mise de côté (%s h)" % b["confort_h"])
print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
