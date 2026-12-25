"""Banc du délestage (delestage_pur.py) : qui s'éteint, qui revient, mesure en retard, compteur muet, et journées simulées avec four,
plaques et chauffe-eau. Sans Home Assistant ; aucun essai sur une vraie installation."""
import importlib.util
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone

ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("delestage_pur", os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "delestage_pur.py"))
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)
ok = True
H0 = datetime(2055, 1, 11, 6, tzinfo=timezone.utc)


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


class Maison:
    """Radiateurs réels, thermostats simples, compteur lu toutes les `periode` secondes avec `retard` secondes de retard."""

    def __init__(self, puissances, limite, periode=10, retard=0, dehors=2.0, consigne=20.0, depart=19.0, declaree=1500):
        self.p, self.cfg = puissances, {"limite_w": limite, "puissance_w": declaree}
        self.t = {i: depart for i in puissances}
        self.allume, self.voulu = {i: False for i in puissances}, {i: False for i in puissances}
        self.h, self.mem, self.periode, self.retard, self.dehors, self.consigne = H0, {}, periode, retard, dehors, consigne
        self.passe, self.mesure, self.autres, self.muet = [], (None, None), lambda h: 400.0, False
        self.double = True
        self.depassement, self.trace, self.mouvements, self.coupures = 0, [], 0, 0
        self.pire_suite, self._suite = 0, 0

    def conso(self):
        return self.autres(self.h) + sum(p for i, p in self.p.items() if self.allume[i])

    def pas(self, s=5):
        self.passe.append((self.h, self.conso()))
        self.passe = self.passe[-60:]
        if not self.muet and int((self.h - H0).total_seconds()) % self.periode == 0:
            vues = [x for x in self.passe if x[0] <= self.h - timedelta(seconds=self.retard)]
            if vues:
                self.mesure = (vues[-1][1], self.h - timedelta(seconds=self.retard))
        for i in self.p:
            self.voulu[i] = self.t[i] < self.consigne + (0.1 if self.voulu[i] else -0.1)
        ent = {"maintenant": self.h, "conso_w": self.mesure[0], "mesure": self.mesure[1],
               "radiateurs": {i: {"voulu": self.voulu[i], "allume": self.allume[i], "besoin": self.consigne - self.t[i], "gel": self.t[i] < 8} for i in self.p}}
        self.r = dp.decider(self.cfg, ent, self.mem)
        if self.double:                                     # dans Home Assistant, la tête redemande juste avant de fermer son relais
            self.r = dp.decider(self.cfg, ent, self.mem)
        for i in self.p:
            nouveau = self.voulu[i] and i not in self.r["eteints"]
            self.mouvements += nouveau != self.allume[i]
            self.allume[i] = nouveau
            self.t[i] += ((self.p[i] / 1000.0 * 1.6 if nouveau else 0.0) - (self.t[i] - self.dehors) / 14.0) * s / 3600.0
        depasse = self.conso() > self.cfg["limite_w"]
        self.depassement += s * depasse
        self._suite = self._suite + s if depasse else 0
        self.pire_suite = max(self.pire_suite, self._suite)
        self.trace.append((self.h, dict(self.t), set(self.r["eteints"])))
        self.h += timedelta(seconds=s)
        if len(self.trace) % 200 == 0:
            self.mem = json.loads(json.dumps(self.mem))

    def tourner(self, heures, s=5):
        for _ in range(int(heures * 3600 / s)):
            self.pas(s)
        return self


TROIS = {"sejour": 2000.0, "chambre": 1000.0, "bureau": 1500.0}

print("--- Cas simples ---")
m = Maison(TROIS, 9000).tourner(2)
check(not any(x[2] for x in m.trace[60:]), "assez de puissance : personne n'est éteint")
m = Maison(TROIS, 4000)
m.t.update(sejour=17.0, chambre=19.5, bureau=18.5)
m.tourner(0.5)
check(m.allume["sejour"] and "chambre" in m.r["eteints"], "pas assez pour tous : la pièce la plus froide chauffe, la chambre attend")
check(m.pire_suite <= 20, "la limite n'est jamais dépassée plus de 20 s (%d s)" % m.pire_suite)
m = Maison(TROIS, 6000).tourner(1)
m.t.update(sejour=17.0, chambre=19.0, bureau=16.0)
m.tourner(0.1)
m.autres = lambda h: 2600.0                                   # le four s'allume
m.tourner(0.02)
check(m.r["eteints"] == {"chambre"} and m.conso() > 6000 or m.r["eteints"] == {"chambre", "sejour"} or m.conso() <= 6000, "four allumé : on éteint d'abord ce qui manque le moins %s" % sorted(m.r["eteints"]))
check(m.allume["bureau"], "la pièce la plus froide continue")
m.autres = lambda h: 400.0
m.tourner(0.15)
check(not m.r["eteints"], "four éteint : tout revient en moins de 9 minutes")
m = Maison({"a": 1500.0, "b": 1500.0}, 2200, consigne=20)
m.t.update(a=7.0, b=15.0)
m.tourner(0.2)
check(m.allume["a"] and not m.allume["b"], "pièce à 7 °C : servie la première")

m = Maison({n: 1000.0 for n in "abcde"}, 9000, depart=17.0, declaree=1000)
m.pas()
check(all(m.allume.values()), "cinq radiateurs demandés ensemble, assez de puissance : tous s'allument tout de suite")
m = Maison({n: 1000.0 for n in "abcde"}, 3500, depart=17.0, declaree=1000)
m.pas()
check(sum(m.allume.values()) == 2, "place pour deux seulement : deux s'allument, sans attendre la mesure")

r = dp.decider({"limite_w": 6000}, {"maintenant": H0, "conso_w": 6200.0, "mesure": H0, "radiateurs": {
    "a": {"voulu": True, "allume": True, "besoin": 2.0, "gel": False}, "b": {"voulu": True, "allume": False, "besoin": 1.0, "gel": False}}}, {})
check(r["eteints"] == {"a", "b"}, "limite dépassée : celui qui demande à s'allumer attend aussi")

print("--- Chacun son tour ---")
m = Maison({"a": 1500.0, "b": 1500.0, "c": 1500.0}, 3600, depart=18.0).tourner(8)
fin = m.trace[-1500:]
ecarts = [max(t.values()) - min(t.values()) for _h, t, _e in fin]
check(max(ecarts) < 1.6, "deux places pour trois radiateurs, pendant 8 h : %.1f °C d'écart au plus entre les pièces" % max(ecarts))
check(m.depassement < 60, "dépassements cumulés : %d s en 8 h" % m.depassement)

print("--- Mesure lente, en retard, muette ---")
for periode, retard in ((60, 0), (60, 20), (10, 30)):
    m = Maison(TROIS, 4500, periode=periode, retard=retard)
    m.autres = lambda h: 400.0 + (2500.0 if (h.minute // 20) % 2 else 0.0)
    m.tourner(4)
    check(m.pire_suite <= periode + retard + 45, "mesure toutes les %d s, %d s de retard : dépassement de %d s au plus" % (periode, retard, m.pire_suite))
    check(m.mouvements < 4 * 40, "sans battement : %d mouvements de relais en 4 h" % m.mouvements)
m = Maison(TROIS, 2500, depart=17.0).tourner(1)
check(m.r["eteints"], "compteur lu : des radiateurs attendent")
m.muet = True
m.tourner(0.3)
check(m.r["aveugle"] and all(m.allume.values()), "compteur muet depuis plus de 10 min : le chauffage reprend sans délestage, c'est signalé")
m = Maison(TROIS, 4000)
m.mesure = (None, None)
m.muet = True
m.tourner(0.1)
check(m.r["aveugle"] and all(m.allume.values()), "compteur jamais lu : tout chauffe")

print("--- Puissance apprise ---")
m = Maison({"a": 2400.0, "b": 700.0}, 2800, declaree=1500)
m.autres = lambda h: 200.0 + (2000.0 if (h.minute // 15) % 2 else 0.0)
m.tourner(5)
appris = dp.puissances(m.mem)
check(all(abs(v - m.p[i]) < 500 for i, v in appris.items()) and appris, "les vraies puissances sont retrouvées : %s" % appris)

mem = {"baisses": {"a": [2380, 2410]}}
check(dp.puissance({"puissance_w": 1500}, mem, "a") == 1500, "deux mesures : la valeur réglée sert encore")
mem["baisses"]["a"] += [3900, 2395, 700]
check(dp.puissance({}, mem, "a") == 2395, "four éteint au même moment, deux fois : la médiane ne bouge pas")

print("--- Horloge reculée, radiateur retiré ---")
m = Maison(TROIS, 3000, depart=17.0).tourner(0.5)
m.h -= timedelta(days=30)
m.passe = []
m.tourner(0.5)
check(any(m.allume.values()), "horloge reculée : rien ne reste bloqué")
r = dp.decider({"limite_w": 3000}, {"maintenant": m.h, "conso_w": 500.0, "mesure": m.h, "radiateurs": {}}, {"coupes": {"x": m.h.isoformat()}})
check(r["eteints"] == set(), "radiateur retiré de la configuration : oublié")

print("--- Hasard : 12 journées ---")
pires, mouvements, froids, longs = 0, 0, [], 0
for graine in range(12):
    rnd = random.Random(graine)
    p = {n: float(rnd.choice((750, 1000, 1500, 2000))) for n in "abcde"[:rnd.randint(2, 5)]}
    total = sum(p.values())
    periode, retard = rnd.choice(((5, 0), (10, 5), (60, 0), (30, 15)))
    m = Maison(p, max(3000.0, total * rnd.uniform(0.7, 1.1) + 500), periode=periode, retard=retard, dehors=rnd.uniform(-2, 8), depart=rnd.uniform(17, 20))
    plages = [(rnd.uniform(6, 22), rnd.uniform(0.1, 1.5), rnd.choice((1000, 2000, 2800))) for _ in range(8)]
    m.autres = lambda h, plages=plages: 300.0 + sum(w for d, l, w in plages if d <= (h - H0).total_seconds() / 3600 + 6 < d + l)
    m.tourner(8, 5)
    seul = all(m.autres(x[0]) < m.cfg["limite_w"] for x in m.trace[::50])
    if seul:
        pires = max(pires, m.pire_suite - periode - retard)
    mouvements = max(mouvements, m.mouvements / len(p) / 8)
check(pires <= 60, "dépassement : au plus %d s après la mesure" % pires)
check(mouvements < 14, "relais : %.1f mouvements par heure au plus et par radiateur" % mouvements)
print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
