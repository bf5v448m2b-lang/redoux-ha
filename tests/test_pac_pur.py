"""Banc du cœur de la pompe à chaleur (pac_pur.py) : décisions, ordres lents ou perdus, gestes, coupures, et journées
entières simulées minute par minute avec un modèle simple de maison. Sans Home Assistant.
Aucun essai sur un vrai appareil : les unités simulées suivent les notices, un appareil réel peut se comporter autrement."""
import importlib.util
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.environ.get("PAC_PUR") or os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "pac_pur.py")
spec = importlib.util.spec_from_file_location("pac_pur", CHEMIN)
pac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pac)
PARIS = ZoneInfo("Europe/Paris")
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


# ------------------------------------------------------------------ maison et unités simulées
class Unite:
    """Unité murale : garde son vrai état, en montre un avec retard, peut perdre des ordres ou arrondir."""

    def __init__(self, retard=0, pas=0.5, ecart=1.5):
        self.mode, self.consigne, self.retard, self.pas, self.ecart = "off", 20.0, retard, pas, ecart
        self.allumee = None
        self.affiche, self.file, self.perdre, self.joignable, self.recus = ("off", 20.0), [], 0, True, 0

    def regler(self, mode, consigne, t):
        self.mode = mode
        if consigne is not None:
            self.consigne = math.floor(consigne / self.pas + 0.5) * self.pas
        self.file.append((t + timedelta(minutes=self.retard), (self.mode, self.consigne)))

    def recevoir(self, ordre, t):
        self.recus += 1
        if self.perdre:
            self.perdre -= 1
            return
        self.regler(ordre["mode"], ordre["consigne"], t)

    def etat(self, t, piece):
        while self.file and self.file[0][0] <= t:
            self.affiche = self.file.pop(0)[1]
        ecart = 0.0 if self.mode == "off" else (self.ecart if self.mode == "heat" else self.ecart * 0.6)
        return {"mode": self.affiche[0] if self.joignable else "unavailable", "consigne": self.affiche[1],
                "temperature": round(piece + ecart), "disponible": self.joignable}


class Maison:
    def __init__(self, unites, dehors, groupes=None, pieces=None, nuage=False, clim=False, depart=19.0, soleil=None,
                 debut=datetime(2055, 1, 11, tzinfo=PARIS), reel=True, consignes=(20.0, 18.0)):
        """unites : {nom: Unite} ; pieces : {unité: pièce} ; dehors, soleil : fonctions de l'heure décimale (soleil en °C/h)."""
        self.u, self.dehors, self.soleil = unites, dehors, soleil or (lambda h, p: 0.0)
        self.piece_de = pieces or {n: "p_" + n for n in unites}
        self.t = {p: depart for p in self.piece_de.values()}
        self.cfg = {"splits": {n: {"piece": self.piece_de[n], "nom": "Unité " + n, "groupe": (groupes or {}).get(n, "1"),
                                   "nuage": nuage, "chaud": (10.0, 30.0), "froid": (18.0, 32.0), "pas": 0.5} for n in unites},
                    "clim": {"active": clim, "confort": 26.0, "eco": 28.0}}
        self.now, self.mem, self.reel, self.consignes = debut, {}, reel, consignes
        self.ordres, self.minutes_opposees, self.fenetres, self.muets, self.pub, self.modes = [], 0, set(), set(), {}, []
        self.trace, self.bruit, self.appels, self.veilles = [], 0, {}, 0

    def heure(self):
        return self.now.hour + self.now.minute / 60.0

    def programme(self):
        h = self.heure()
        confort = 6.5 <= h < 9 or 17 <= h < 22.5
        dans = 0.0 if confort else (6.5 - h if h < 6.5 else 17 - h if h < 17 else 30.5 - h)
        return ("CONFORT" if confort else "ECO"), dans

    def moteur(self, piece):
        """Demande de chauffage, comme le moteur : Confort anticipé d'une heure et demie, tenue ailleurs."""
        mode, dans = self.programme()
        return self.consignes[0] if mode == "CONFORT" or dans < 1.5 else self.consignes[1]

    def passage(self, moteur=True):
        h = self.heure()
        self.bruit = (self.bruit * 1103515245 + 12345) % 2147483648          # bruit reproductible du thermomètre
        bruit = ((self.bruit >> 16) % 3 - 1) * 0.1
        mode, dans = self.programme()
        moyen = sum(self.dehors(x) for x in range(24)) / 24.0
        ent = {"maintenant": self.now, "reel": self.reel, "dehors": self.dehors(h), "dehors_moyen": moyen,
               "pieces": {p: {"temperature": None if p in self.muets else round(t + bruit, 1),
                              "chaud": None if p in self.fenetres else self.moteur(p), "confort_chaud": self.consignes[0], "mode": mode,
                              "confort_dans_h": dans, "fenetre": p in self.fenetres} for p, t in self.t.items()},
               "splits": {n: u.etat(self.now, self.t[self.piece_de[n]]) for n, u in self.u.items()}}
        commandes, self.pub = pac.cycle(self.cfg, ent, self.mem)
        if self.now.minute % 20 == 0:
            self.mem = json.loads(json.dumps(self.mem))                        # la mémoire doit survivre à un enregistrement
        for n, ordre in commandes:
            appels = 2 if ordre["mode"] not in ("off", ent["splits"][n]["mode"]) else 1      # mode puis température
            self.mem["ordres_jour"] += appels - 1                              # comme la colle
            self.appels[self.now.date()] = self.appels.get(self.now.date(), 0) + appels
            self.ordres.append((self.now, n, ordre["mode"], ordre["consigne"]))
            self.u[n].recevoir(ordre, self.now)
        return commandes

    def meneur(self, g):
        """La première unité allumée impose son mode ; les suivantes, dans un autre mode, sont en veille."""
        actifs = [u for n, u in self.u.items() if self.cfg["splits"][n]["groupe"] == g and u.mode in ("heat", "cool")]
        return min(actifs, key=lambda u: u.allumee).mode if actifs else None

    def physique(self):
        h, pertes = self.heure(), {}
        for u in self.u.values():
            if u.mode == "off":
                u.allumee = None
            elif u.allumee is None:
                u.allumee = self.now
        for p in self.t:
            pertes[p] = (self.dehors(h) - self.t[p]) / 40.0 + self.soleil(h, p) - (1.5 if p in self.fenetres else 0.0)
        for n, u in self.u.items():
            p = self.piece_de[n]
            if u.mode in ("heat", "cool") and self.meneur(self.cfg["splits"][n]["groupe"]) != u.mode:
                self.veilles += 1
                continue
            mesure = self.t[p] + (0.0 if u.mode == "off" else u.ecart if u.mode == "heat" else u.ecart * 0.6)
            if u.mode == "heat":
                pertes[p] += max(0.0, min(2.5, 2.5 * (u.consigne - mesure + 0.4)))
            elif u.mode == "cool":
                pertes[p] -= max(0.0, min(2.5, 2.5 * (mesure - u.consigne + 0.4)))
        for p in self.t:
            self.t[p] += pertes[p] / 60.0
        for g in {s["groupe"] for s in self.cfg["splits"].values()}:
            vus = {u.mode for n, u in self.u.items() if self.cfg["splits"][n]["groupe"] == g}
            self.minutes_opposees += "heat" in vus and "cool" in vus

    def tourner(self, heures, action=None):
        for k in range(int(heures * 60)):
            if action:
                action(self, k)
            self.passage()
            self.physique()
            self.modes.append({g: v["mode"] for g, v in self.pub["groupes"].items()})
            self.trace.append(dict(self.t))
            self.now = (self.now.astimezone(timezone.utc) + timedelta(minutes=1)).astimezone(PARIS)
        return self

    def par_jour(self):
        jours = {}
        for o in self.ordres:
            jours[o[0].date()] = jours.get(o[0].date(), 0) + 1
        return max(jours.values()) if jours else 0

    def gestes(self):
        return [j["t"] for j in self.mem.get("journal", []) if "à la main" in j["t"]]


def quatre(**k):
    return {n: Unite(**k) for n in "ABCD"}


def hiver(h):
    return 4.0 + 4.0 * math.sin((h - 9) / 24 * 2 * math.pi)


def ete(h):
    return 26.0 + 7.0 * math.sin((h - 9) / 24 * 2 * math.pi)


def mi_saison(h):
    return 15.0 + 7.0 * math.sin((h - 9) / 24 * 2 * math.pi)


def soleil(h, p):
    return 1.0 * max(0.0, math.sin((h - 8) / 12 * math.pi)) if 8 < h < 20 else 0.0


print("--- Semaines ordinaires ---")
m = Maison(quatre(), hiver).tourner(24 * 3)
soir = [t for k, t in enumerate(m.trace) if 18 * 60 <= k % 1440 < 22 * 60 and k > 1440]
check(all(19.3 <= v <= 20.7 for t in soir for v in t.values()), "hiver : 20 °C tenus le soir (%.1f à %.1f)" % (
    min(v for t in soir for v in t.values()), max(v for t in soir for v in t.values())))
check(0 < m.par_jour() < 40, "hiver : %d ordres au plus par jour pour 4 unités" % m.par_jour())
check(not m.gestes() and all(o[2] != "cool" for o in m.ordres), "hiver : ni faux geste ni climatisation")

m = Maison(quatre(), ete, clim=True, depart=25.0, soleil=soleil, debut=datetime(2055, 7, 12, tzinfo=PARIS)).tourner(24 * 3)
soir = [v for k, t in enumerate(m.trace) if 18 * 60 <= k % 1440 < 22 * 60 and k > 1440 for v in t.values()]
check(max(soir) <= 26.8, "été : 26 °C tenus le soir (%.1f au plus)" % max(soir))
check(0 < m.par_jour() < 40, "été : %d ordres au plus par jour" % m.par_jour())
check(all(o[2] != "heat" for o in m.ordres) and not m.gestes(), "été : ni chauffage ni faux geste")
arrivee = [v for k, t in enumerate(m.trace) if k % 1440 == 17 * 60 and k > 1440 for v in t.values()]
check(max(arrivee) <= 27.0, "été : pièces déjà fraîches à l'heure du Confort (%.1f)" % max(arrivee))

m = Maison(quatre(), ete, clim=False, depart=27.0, soleil=soleil, debut=datetime(2055, 7, 12, tzinfo=PARIS)).tourner(48)
check(not m.ordres, "été, climatisation éteinte : aucun ordre")


def soleil_ab(h, p):
    return 2.2 * soleil(h, p) if p in ("p_A", "p_B") else 0.0


m = Maison(quatre(), mi_saison, clim=True, depart=18.5, soleil=soleil_ab, debut=datetime(2055, 4, 19, tzinfo=PARIS)).tourner(24 * 3)
modes = [x["1"] for x in m.modes]
check(m.minutes_opposees == 0, "mi-saison : jamais deux modes en même temps dans un groupe")
check("heat" in modes and "cool" in modes, "mi-saison : chauffage le matin et fraîcheur l'après-midi")
dernier, delai = {}, []
for k, x in enumerate(modes):
    oppose = {"heat": "cool", "cool": "heat"}.get(x)
    if oppose in dernier and modes[k - 1] != x:
        delai.append((k - dernier[oppose]) / 60.0)
    dernier[x] = k
check(delai and min(delai) >= 5.9, "mi-saison : %.1f h au moins entre deux modes opposés" % min(delai or [0]))
check(m.par_jour() < 40, "mi-saison : %d ordres au plus par jour" % m.par_jour())

print("--- Un seul mode par groupe, la première unité impose le sien ---")


def etat(mode, consigne=22.0):
    return {"mode": mode, "consigne": consigne, "temperature": None, "disponible": True}


def decor(modes, temperature=17.0, nuage=False):
    """Unités dans ces modes, toutes les pièces demandent 20 °C."""
    cfg = {"splits": {n: {"piece": n, "nom": n, "groupe": "1", "nuage": nuage, "chaud": (10, 30), "froid": (18, 32), "pas": 0.5} for n in modes},
           "clim": {"active": False}}
    return cfg, {"maintenant": datetime(2055, 1, 11, 8, tzinfo=PARIS), "reel": True, "dehors": 3, "dehors_moyen": 4,
                 "pieces": {n: {"temperature": temperature, "chaud": 20.0, "confort_chaud": 20.0, "mode": "CONFORT", "confort_dans_h": 0,
                                "fenetre": False} for n in modes}, "splits": {n: etat(m) for n, m in modes.items()}}


def bref(commandes):
    return sorted((n, o["mode"]) for n, o in commandes)


cfg, ent = decor({"A": "cool", "B": "cool", "C": "off", "D": "off"})
mem = {}
c, pub = pac.cycle(cfg, ent, mem)
check(bref(c) == [("A", "off"), ("B", "off")], "deux unités en froid, chauffage voulu : d'abord deux arrêts, aucun allumage %s" % bref(c))
check("attend l'arrêt" in pub["unites"]["C"]["raison"], "les autres disent ce qu'elles attendent")
ent["maintenant"] += timedelta(minutes=2)
ent["splits"]["A"] = etat("off")
check(not pac.cycle(cfg, ent, mem)[0], "une unité encore en froid : rien ne s'allume")
ent["maintenant"] += timedelta(minutes=1)
ent["splits"]["B"] = etat("off")
c = pac.cycle(cfg, ent, mem)[0]
check(bref(c) == [("C", "heat"), ("D", "heat")], "tout l'ancien mode arrêté : le chauffage démarre %s" % bref(c))
for k in range(20):
    for n, o in c:
        ent["splits"][n] = etat(o["mode"], o["consigne"])
    ent["maintenant"] += timedelta(minutes=1)
    c = pac.cycle(cfg, ent, mem)[0]
check(all(u["mode"] == "heat" for u in ent["splits"].values()), "les deux unités arrêtées repartent ensuite en chauffage")
cfg, ent = decor({"A": "cool"})
check(bref(pac.cycle(cfg, ent, {})[0]) == [("A", "heat")], "unité seule dans l'ancien mode : elle bascule directement")
cfg, ent = decor({"A": "dry", "B": "off"})
check(bref(pac.cycle(cfg, ent, {})[0]) == [("A", "heat")], "déshumidification : ancien mode, basculée avant d'allumer l'autre")
cfg, ent = decor({"A": "fan_only", "B": "off"})
mem = {"unites": {"A": {"vu": ["fan_only", 22.0], "main": {"h": "2055-01-11T07:30:00+01:00", "mode": "fan_only"}}}}
check(bref(pac.cycle(cfg, ent, mem)[0]) == [("B", "heat")], "ventilation réglée à la main : laissée, le chauffage passe devant")
cfg, ent = decor({"A": "cool", "B": "off"})
mem = {}
for k in range(30):
    c, pub = pac.cycle(cfg, ent, mem)
    ent["maintenant"] += timedelta(minutes=1)
check(pub["unites"]["A"]["ne_suit_pas"] and any("B : chauffage" in j["t"] for j in mem["journal"]), "ancienne unité sourde : signalée, l'attente a une fin")
check(not pub["unites"]["B"]["ne_suit_pas"], "unité mise en veille par l'autre : pas déclarée en défaut")
cfg, ent = decor({"A": "off", "B": "off"}, nuage=True)
mem = {}
pac.cycle(cfg, ent, mem)
for vu in ("heat", "off", "heat"):                      # montré aussitôt, relu trop tôt une demi-minute après l'ordre, puis juste
    ent["maintenant"] += timedelta(minutes=0.9)
    ent["splits"] = {n: etat(vu, 20.0) for n in "AB"}
    c, pub = pac.cycle(cfg, ent, mem)
    check(not c and not pub["unites"]["A"]["main"], "nuage qui relit un état en retard (%s) : ni geste ni nouvel ordre" % vu)

cfg, ent = decor({"A": "off"}, nuage=True)
mem, envois = {}, 0
for k in range(40):                                      # montré aussitôt, puis démenti par la lecture suivante : ordre perdu
    envois += len(pac.cycle(cfg, ent, mem)[0])
    ent["maintenant"] += timedelta(minutes=1)
    ent["splits"]["A"] = etat("heat" if k == 0 else "off", 20.0)
check(envois == 2 and not mem["unites"]["A"].get("main"), "ordre montré puis perdu par le nuage : renvoyé une fois, pas pris pour un geste")

print("--- Appels réels ---")
cfg, ent = decor({"U%d" % k: "off" for k in range(9)}, nuage=True)
mem = {}
check(len(pac.cycle(cfg, ent, mem)[0]) == 6, "neuf unités par le nuage : 12 appels au plus dans la minute")
ent["maintenant"] += timedelta(minutes=1)
check(len(pac.cycle(cfg, ent, mem)[0]) == 3, "les autres à la minute suivante")
cfg, ent = decor({n: "off" for n in "ABCD"}, nuage=True)
check(len(pac.cycle(cfg, ent, {"jour": "2055-01-11", "ordres_jour": 46})[0]) == 2, "46 appels déjà faits : deux allumages de deux appels, la réserve reste")
cfg, ent = decor({n: "off" for n in "ABCD"}, temperature=6.0, nuage=True)
check(len(pac.cycle(cfg, ent, {"jour": "2055-01-11", "ordres_jour": 57})[0]) == 1, "hors-gel à 57 appels : un allumage, jamais plus de 60 appels")

print("--- Soleil d'hiver, moyenne près de 16 °C ---")
m = Maison(quatre(), hiver, clim=True, depart=20, soleil=lambda h, p: 5 * soleil(h, p) if p == "p_A" else 0.0).tourner(72)
check(max(t["p_A"] for t in m.trace) > 27 and all(o[2] != "cool" for o in m.ordres), "pièce à plus de 27 °C au soleil en janvier : pas de climatisation")
mem, choix, h0 = {"mode": "heat"}, [], datetime(2055, 4, 1, 12, tzinfo=PARIS)
for k, moyen in enumerate((15.9, 16.1, 15.9, 16.2, 15.8)):
    choix.append(pac.choisir_mode(mem, ["a"], ["b"], False, {"dehors": 18, "dehors_moyen": moyen}, h0)[0])
check(set(choix) == {"heat"}, "moyenne autour de 16 °C : le mode en place est gardé")
r = pac.choisir_mode({}, ["a"], [], False, {"dehors": 25, "dehors_moyen": 20}, h0)
check(r[0] is None and "trop chaud dehors" in r[1], "25 °C dehors : pas de chauffage, raison dite")

print("--- Liaison lente, ordre perdu ---")
m = Maison(quatre(retard=10), hiver, nuage=True).tourner(24 * 3)
check(max(m.appels.values()) <= 50, "nuage : %d appels réels au plus par jour, limite de 60" % max(m.appels.values()))
check(m.par_jour() < 40, "nuage, état affiché 10 min après : %d ordres au plus par jour" % m.par_jour())
check(not m.gestes(), "nuage : aucun faux geste %s" % m.gestes()[:1])
check(not any(u["alerte"] for u in m.mem["unites"].values() if "alerte" in u), "nuage : aucune fausse alerte")

m = Maison({"A": Unite(retard=10)}, hiver, nuage=True).tourner(7)
n = len(m.ordres)
m.fenetres.add("p_A")
m.tourner(0.5)
check(len(m.ordres) == n + 1, "fenêtre ouverte par le nuage : un seul arrêt envoyé (%d)" % (len(m.ordres) - n))
m = Maison({"A": Unite(retard=10)}, hiver, nuage=True, depart=5.0).tourner(0.4)
check(len(m.ordres) == 1, "hors-gel par le nuage : un seul ordre en 24 min (%d)" % len(m.ordres))


def ouvrir(m, k):
    if k == 3:
        m.fenetres.add("p_A")


m = Maison({"A": Unite(retard=10)}, hiver, nuage=True, depart=17.0).tourner(1, ouvrir)
check([o[2] for o in m.ordres] == ["heat", "off"] and not m.gestes(), "fenêtre ouverte pendant qu'un ordre est en route : arrêt aussitôt, pas de faux geste")
check(m.u["A"].mode == "off", "l'unité finit bien arrêtée")

u = Unite()
u.perdre = 1
m = Maison({"A": u}, hiver, depart=17.0).tourner(0.5)
check(len(m.ordres) == 2 and u.mode == "heat" and not m.pub["unites"]["A"]["ne_suit_pas"], "ordre perdu une fois : renvoyé, puis suivi")
u = Unite()
u.perdre = 99
m = Maison({"A": u}, hiver, depart=17.0).tourner(6)
check(m.pub["unites"]["A"]["ne_suit_pas"] and len(m.ordres) <= 8, "unité sourde : alerte et %d ordres en 6 h" % len(m.ordres))
u.perdre = 0
m.tourner(1.2)
check(not m.pub["unites"]["A"]["ne_suit_pas"] and u.mode == "heat", "unité revenue : l'alerte tombe")


class Partielle(Unite):
    """Le mode passe, la température se perd une fois."""

    def recevoir(self, ordre, t):
        self.recus += 1
        self.regler(ordre["mode"], ordre["consigne"] if self.recus > 1 else None, t)


u = Partielle()
u.consigne = 25.0
m = Maison({"A": u}, hiver, depart=17.0).tourner(0.5)
check(not m.gestes() and u.consigne < 23, "mode passé mais température perdue : renvoyée, pas prise pour un geste")

print("--- Pas de 1 °C, demi-degré refusé ---")
for consignes in ((20.5, 18.5), (20.0, 18.0)):
    m = Maison(quatre(pas=1.0), hiver, consignes=consignes).tourner(24 * 3)
    check(m.par_jour() < 40 and not m.gestes(), "pas de 1 °C, %s : %d ordres par jour au plus, aucun faux geste" % (consignes, m.par_jour()))
    check(not any(u["ne_suit_pas"] for u in m.pub["unites"].values()), "pas de 1 °C : aucune alerte")
u = Unite(pas=1.0, ecart=0.0)
u.regler("cool", 27.0, datetime(2055, 7, 12, tzinfo=PARIS))
m = Maison({"A": u}, ete, clim=True, depart=28.0, debut=datetime(2055, 7, 12, 18, tzinfo=PARIS))
m.cfg["clim"]["confort"] = 26.5
m.tourner(4)
check(len(m.ordres) <= 4 and not m.pub["unites"]["A"]["ne_suit_pas"], "unité qui refuse 26,5 et reste à 27 : %d ordres, aucune alerte" % len(m.ordres))

print("--- Télécommande : température ---")
JANVIER, JUILLET = datetime(2055, 1, 11, 18, tzinfo=PARIS), datetime(2055, 7, 12, 18, tzinfo=PARIS)


def soir_d_hiver(**k):
    """Une unité qui tient 20 °C, à 19 h, en Confort jusqu'à 22 h 30."""
    return Maison({"A": Unite(**k)}, hiver, depart=20.0, debut=JANVIER).tourner(1)


for delta, attendu in ((1.0, True), (-1.0, True), (1.5, False), (-3.0, False)):
    m = soir_d_hiver()
    avant = m.u["A"].consigne
    m.u["A"].regler("heat", avant + delta, m.now)
    m.tourner(2.5 / 60)
    check(m.u["A"].consigne == avant + delta, "%+g °C à la télécommande : rien n'est repris avant 3 min" % delta)
    m.tourner(4 / 60)
    check((m.u["A"].consigne == avant + delta) == attendu, "%+g °C : %s" % (delta, "gardé" if attendu else "consigne remise au bout de 3 min"))
    check(m.u["A"].consigne == avant + delta if attendu else m.u["A"].consigne == avant, "%+g °C : la bonne consigne est affichée" % delta)
    m.tourner(2)
    check(abs(m.t["p_A"] - 20 - (delta if attendu else 0)) < 0.7, "%+g °C : deux heures après, %.1f °C dans la pièce" % (delta, m.t["p_A"]))
    if attendu:
        m.tourner(2)                                     # 23 h : le programme est passé en Éco
        check(m.pub["unites"]["A"]["ecart"] == 0 and (m.u["A"].mode == "off" or m.u["A"].consigne < 20.5), "au changement de programme, la consigne de Redoux revient")
m = soir_d_hiver()
avant = m.u["A"].consigne
for k in range(4):                                       # la personne appuie plusieurs fois : le délai part du dernier appui
    m.u["A"].regler("heat", avant + 1.5 + k / 2, m.now)
    m.tourner(2 / 60)
check(m.u["A"].consigne == avant + 3, "appuis successifs : 3 min à partir du dernier")
m.tourner(3 / 60)
check(m.u["A"].consigne == avant, "puis retour")
m = Maison({"A": Unite(retard=10)}, hiver, nuage=True, depart=20.0, debut=JANVIER).tourner(1.5)
avant, n = m.u["A"].consigne, len(m.ordres)
m.u["A"].regler("heat", avant + 3, m.now)
m.tourner(12 / 60)
check(m.u["A"].consigne == avant + 3, "nuage, vu 10 min après : encore 3 min à la personne")
m.tourner(4 / 60)
check(m.u["A"].consigne == avant and len(m.ordres) == n + 1, "nuage : un seul ordre pour revenir")
m = Maison({"A": Unite()}, ete, clim=True, depart=27.5, debut=JUILLET).tourner(1)
avant = m.u["A"].consigne
m.u["A"].regler("cool", avant - 1, m.now)
m.tourner(1.5)
check(m.u["A"].consigne == avant - 1 and m.t["p_A"] < 25.8, "climatisation : 1 °C plus frais accepté (%.1f °C)" % m.t["p_A"])
m.u["A"].regler("cool", 18.0, m.now)
m.tourner(5 / 60)
check(m.u["A"].consigne >= avant - 0.5, "climatisation à 18 °C : la consigne revient")

print("--- Télécommande : arrêt ---")
m = soir_d_hiver()
m.u["A"].regler("off", None, m.now)
m.tourner(24 * 2)
check(m.u["A"].mode == "off" and "arrêtée à la main avant" not in str(m.pub) and "Redoux attend que vous la rallumiez" in m.pub["unites"]["A"]["raison"],
      "unité arrêtée à la main : elle le reste deux jours")
check(JANVIER.strftime("le %d/%m à 19:00") in m.pub["unites"]["A"]["raison"], "l'heure de l'arrêt est dite : %s" % m.pub["unites"]["A"]["raison"])
check(m.pub["unites"]["A"]["oubliee"], "la pièce a besoin de chauffage depuis plus de 24 h : rappel")
m.u["A"].regler("heat", 20.0, m.now)
m.tourner(0.2)
check(not m.pub["unites"]["A"]["main"] and not m.pub["unites"]["A"]["oubliee"] and m.u["A"].mode == "heat", "rallumée à la main : Redoux reprend le chauffage")
m = soir_d_hiver()
m.cfg["reprise_confort"] = True
m.u["A"].regler("off", None, m.now)
m.tourner(11)
check(m.u["A"].mode == "off", "reprise au Confort : arrêtée toute la soirée et la nuit")
m.tourner(1)
check(m.u["A"].mode == "heat", "reprise au Confort : elle repart à 6 h 30")
m = soir_d_hiver()
m.u["A"].regler("off", None, m.now)
m.tourner(0.5)
pac.rendre_tout(m.cfg, m.mem, m.now)
m.tourner(0.1)
check(m.u["A"].mode == "heat", "bouton « Rendre la main » : le chauffage repart")
m = Maison({"A": Unite(retard=0)}, hiver, nuage=True, depart=17.0, debut=JANVIER).tourner(12 / 60)
m.u["A"].regler("off", None, m.now)                      # Redoux l'a allumée il y a 12 min, elle affichait bien le chauffage
m.tourner(2)
check(m.u["A"].mode == "off", "nuage : unité arrêtée juste après que Redoux l'a allumée, respecté")


def geste_en_route(m, k):
    if k == 2:
        m.u["A"].regler("off", None, m.now)


m = Maison({"A": Unite()}, hiver, depart=17.0).tourner(1, geste_en_route)
check(m.pub["unites"]["A"]["main"] == "off" and m.u["A"].mode == "off", "arrêt à la main juste après un ordre : respecté")
m = Maison({"A": Unite(), "B": Unite()}, hiver, depart=17).tourner(2)
m.u["A"].regler("off", None, m.now)
m.tourner(0.1)
m.t["p_B"] = 6.0
m.tourner(0.1)
check(m.u["A"].mode == "off", "6 °C dans une autre pièce : l'arrêt à la main tient")
m.t["p_A"] = 6.0
m.tourner(0.1)
check(m.u["A"].mode == "heat", "6 °C dans la pièce : le hors-gel passe avant un arrêt à la main")
m = Maison(quatre(), hiver, depart=20, debut=JANVIER).tourner(1)
m.u["A"].regler("off", None, m.now)
m.tourner(3)
check(m.u["A"].mode == "off" and all(m.u[n].mode == "heat" for n in "BCD"), "une unité arrêtée à la main : les trois autres continuent")

print("--- Unité dont le pilotage est éteint ---")
m = Maison(quatre(), hiver, clim=True, depart=20, debut=JANVIER)
m.cfg["splits"]["A"]["pilote"] = False
m.u["A"].regler("heat", 25.0, m.now)
m.tourner(1)
m.t["p_A"] = 6.0
m.tourner(1)
m.u["A"].regler("off", None, m.now)
m.tourner(24)
check(not [o for o in m.ordres if o[1] == "A"] and m.u["A"].mode == "off" and [o for o in m.ordres if o[1] == "B"], "aucun ordre pour elle, même par grand froid ; les autres suivent le programme")
check("entièrement à vous" in m.pub["unites"]["A"]["raison"] and not m.pub["unites"]["A"]["oubliee"], "c'est dit, sans rappel")
m.cfg["splits"]["A"]["pilote"] = True
m.tourner(0.2)
check(m.u["A"].mode == "heat" and not m.gestes(), "pilotage rallumé : Redoux la reprend aussitôt")

print("--- Télécommande : mode ---")
for mode_main in ("dry", "fan_only"):
    m = Maison({"A": Unite(), "B": Unite()}, ete, clim=True, depart=27.0, soleil=soleil, debut=datetime(2055, 7, 12, 9, tzinfo=PARIS)).tourner(1)
    m.u["A"].regler(mode_main, 24.0, m.now)
    m.tourner(24)
    check(m.u["A"].mode == mode_main and m.pub["unites"]["A"]["main"] == mode_main, "%s à la main : respectée le lendemain encore" % pac.NOM_MODE[mode_main])
    check(m.veilles == 0 and any(o[1] == "B" for o in m.ordres), "l'autre unité garde sa climatisation")
m = Maison({"A": Unite(), "B": Unite()}, ete, clim=True, depart=25.0, debut=datetime(2055, 7, 12, 9, tzinfo=PARIS)).tourner(1)
m.u["A"].regler("cool", 20.0, m.now)
m.tourner(0.5)
check(m.u["A"].mode == "cool" and 27 <= m.u["A"].consigne <= 30, "froid à 20 °C lancé en Éco : le froid reste, à la consigne Éco (%g °C)" % m.u["A"].consigne)
m.tourner(8)
check(m.u["A"].mode == "cool", "Redoux n'arrête pas une climatisation lancée à la main")
m = Maison({"A": Unite(), "B": Unite()}, ete, clim=True, depart=28.0, debut=JUILLET)
m.cfg["clim"]["auto"] = False
m.tourner(2)
check(not m.ordres, "départ automatique éteint : Redoux ne lance pas la climatisation")
m.u["A"].regler("cool", 21.0, m.now)
m.tourner(2)
check(m.u["A"].mode == "cool" and 26 <= m.u["A"].consigne <= 28.5 and m.t["p_A"] < 26.8, "lancée à la télécommande : Redoux tient la température (%.1f °C)" % m.t["p_A"])
check(m.u["B"].mode == "off", "et ne lance pas les autres")
m.t["p_A"] = 24.0
m.tourner(1)
check(m.u["A"].mode == "cool", "pièce fraîche : elle n'est pas arrêtée, sinon personne ne la relancerait")


class Mode(Maison):
    """Programme choisi par le test."""
    fixe = "CONFORT"

    def moteur(self, piece):
        return {"CONFORT": self.consignes[0], "ECO": self.consignes[1]}.get(self.fixe, 14.0)

    def programme(self):
        return self.fixe, 0.0 if self.fixe == "CONFORT" else None


m = Mode({"A": Unite(), "B": Unite()}, ete, clim=True, depart=27.0, debut=JUILLET).tourner(0.5)
m.u["A"].regler("dry", 24.0, m.now)
m.tourner(1)
m.fixe = "ABSENT"
m.tourner(0.5)
check(all(u.mode == "off" for u in m.u.values()), "une absence commence : le mode choisi à la main prend fin, tout s'arrête")
m.u["A"].regler("cool", 26.0, m.now)
m.tourner(3)
check(m.u["A"].mode == "cool", "lancée pendant l'absence : quelqu'un est là, elle continue")

for retard, nuage in ((0, False), (10, True)):
    m = Maison(quatre(retard=retard), hiver, nuage=nuage, clim=True, depart=20.0, debut=JANVIER).tourner(1.5)
    m.u["A"].regler("heat_cool", 25.0, m.now)
    m.tourner(retard / 60 + 2 / 60)
    check(m.u["A"].mode == "heat_cool" and "mode automatique : Redoux choisit" in m.pub["unites"]["A"]["raison"], "automatique : 3 min d'attente, raison dite")
    m.tourner(3 / 60)
    check(m.u["A"].mode == "heat" and m.u["A"].consigne < 23, "automatique l'hiver : Redoux met le chauffage à sa consigne (%g °C)" % m.u["A"].consigne)
    check(m.minutes_opposees == 0 and m.veilles == 0, "jamais de froid imposé aux autres")
m = Maison({"A": Unite()}, ete, clim=True, depart=25.0, debut=JUILLET).tourner(0.2)
m.u["A"].regler("heat_cool", 25.0, m.now)
m.tourner(0.2)
check(m.u["A"].mode == "cool", "bouton de l'unité l'été (automatique à 25 °C) : Redoux met la climatisation")
m = Maison({"A": Unite()}, ete, clim=False, depart=27.0, debut=JUILLET).tourner(0.2)
m.u["A"].regler("heat_cool", 25.0, m.now)
m.tourner(5)
check(m.u["A"].mode == "heat_cool" and not m.ordres, "automatique l'été, fonction Climatisation éteinte : l'unité reste à la personne")

print("--- Fonction Climatisation éteinte : la climatisation reste à la personne ---")
for mode_main in ("cool", "dry", "fan_only"):
    m = Maison({"A": Unite(), "B": Unite()}, ete, depart=27.0, debut=datetime(2055, 7, 12, 9, tzinfo=PARIS)).tourner(1)
    m.u["A"].regler(mode_main, 19.0, m.now)                # une pièce à 19 °C ne fait pas démarrer le chauffage en juillet
    m.tourner(20)
    check(not m.ordres and m.u["A"].mode == mode_main and "à la main" in m.pub["unites"]["A"]["raison"],
          "%s allumée à la main, aucun chauffage demandé : 20 h plus tard, Redoux ne l'a pas touchée" % pac.NOM_MODE[mode_main])

print("--- Mode choisi à la main et autres pièces ---")
m = Maison(quatre(), hiver, clim=True, depart=20.0, debut=JANVIER).tourner(1)
m.u["A"].regler("cool", 24.0, m.now)
m.tourner(1)
check(all(m.u[n].mode == "heat" for n in "BCD") and m.pub["groupes"]["1"]["mode"] == "heat", "bouton « froid » en hiver : les autres pièces gardent leur chauffage")
check("en veille" in m.pub["unites"]["A"]["raison"], "l'unité dit qu'elle attend : %s" % m.pub["unites"]["A"]["raison"])
m = Maison({"A": Unite(), "B": Unite()}, hiver, depart=21.5, debut=datetime(2055, 1, 11, 9, tzinfo=PARIS))
m.u["B"].regler("off", None, m.now)
m.tourner(0.5)
m.u["A"].regler("cool", 20.0, m.now)
m.tourner(8)
check(m.u["A"].mode == "heat" and m.u["B"].mode == "heat", "climatisation oubliée l'hiver : à 17 h 30 toutes les unités chauffent")
check(any("des pièces attendent le chauffage" in j["t"] for j in m.mem["journal"]), "la reprise est expliquée dans le journal")
m = Maison({"A": Unite()}, hiver, depart=19.0, debut=JANVIER).tourner(1)
m.u["A"].regler("cool", 22.0, m.now)
m.tourner(1.5)
check(m.u["A"].mode == "cool", "unité seule mise au froid en hiver : respecté d'abord")
m.tourner(1)
check(m.u["A"].mode == "heat", "sa propre pièce a besoin de chauffage depuis 2 h : Redoux reprend")
m = Maison(quatre(), ete, clim=True, depart=28, soleil=soleil, debut=datetime(2055, 7, 12, 17, tzinfo=PARIS)).tourner(1)
m.u["A"].regler("heat", 24.0, m.now)
m.tourner(0.2)
check(all(m.u[n].mode == "cool" for n in "BCD"), "une unité mise en chaud l'été : les autres gardent le froid")
m = Mode({"A": Unite(), "B": Unite()}, lambda h: 20.0, clim=True, depart=24.0, debut=datetime(2055, 5, 12, 12, tzinfo=PARIS)).tourner(0.2)
m.u["A"].regler("heat", 24.0, m.now)
m.tourner(0.2)
m.u["B"].regler("cool", 24.0, m.now)
m.tourner(0.2)
check(m.pub["groupes"]["1"]["conflit"], "deux modes opposés réglés à la main : conflit signalé")


def trois(m, k):
    if k == 60 * 18:
        m.u["A"].regler("cool", 24.0, m.now)
    if k == 60 * 18 + 3:
        m.u["A"].regler("heat", 21.0, m.now)


m = Maison(quatre(), hiver).tourner(22, trois)
check(all(x["1"] == "heat" for x in m.modes[18 * 60 + 10:]) and all(19.3 < v for v in m.trace[-1].values()), "bouton « froid » pressé 3 min par erreur en hiver : le chauffage n'est pas bloqué 6 h")

print("--- Fenêtre ouverte et réglage à la main ---")
m = Mode({"A": Unite()}, ete, clim=True, depart=26.2, debut=JUILLET)
m.cfg["clim"]["auto"] = False
m.u["A"].regler("off", None, m.now)
m.tourner(0.1)
m.u["A"].regler("cool", 26.0, m.now)
m.tourner(0.5)
m.fenetres.add("p_A")
m.tourner(0.1)
check(m.u["A"].mode == "off", "climatisation lancée à la main, fenêtre ouverte : arrêtée, on n'aère pas avec la climatisation")
m.fenetres.clear()
m.tourner(0.5)
check(m.u["A"].mode == "cool", "fenêtre refermée : elle repart")
m.fenetres.add("p_A")
m.tourner(0.1)
m.u["A"].regler("cool", 26.0, m.now)
m.tourner(0.5)
check(m.u["A"].mode == "cool", "rallumée malgré la fenêtre : la personne a le dernier mot")

print("--- Ventilation, puissance maximale, vacances du fabricant ---")


class Souffle(Unite):
    """Unité dont la ventilation se règle."""
    vitesse, prereglage = "auto", "none"

    def etat(self, t, piece):
        return dict(super().etat(t, piece), ventilation=self.vitesse, ventilations=["auto", "quiet", "1", "3", "5"], prereglage=self.prereglage)


class Soufflerie(Maison):
    def passage(self, moteur=True):
        commandes = super().passage(moteur)
        for n, v in self.pub["ventilations"]:
            self.u[n].vitesse = v
            self.souffles.append((self.now.hour, n, v))
        return commandes


Soufflerie.souffles = []
m = Soufflerie({"A": Souffle(), "B": Souffle()}, hiver, depart=20, debut=JANVIER).tourner(24)
check(not m.souffles, "réglage de nuit éteint : Redoux ne touche jamais à la ventilation")
Soufflerie.souffles = []
m = Soufflerie({"A": Souffle(), "B": Souffle()}, hiver, depart=20, debut=JANVIER)
m.cfg["nuit_discrete"] = True
m.tourner(3.5)
m.u["B"].vitesse = "1"
m.tourner(2)
m.u["A"].vitesse = "3"                                     # la personne change la ventilation en pleine nuit
m.tourner(5)
check(m.u["A"].vitesse == "3", "ventilation changée la nuit par la personne : gardée")
m.tourner(24)
check(m.u["B"].vitesse == "1" and not [x for x in m.souffles if x[1] == "B"], "ventilation baissée à la main : jamais remontée")
check(m.souffles == [(22, "A", "quiet")], "une seule demande de discrétion, le soir %s" % m.souffles)
Soufflerie.souffles = []
m = Soufflerie({"A": Souffle()}, hiver, depart=20, debut=JANVIER)
m.cfg["nuit_discrete"] = True
m.tourner(16)
check([x[2] for x in m.souffles] == ["quiet", "auto"] and m.souffles[1][0] in (5, 6, 7), "discrète la nuit, automatique avant le Confort ou au matin %s" % m.souffles)
check(m.u["A"].vitesse == "auto" and not m.gestes(), "Redoux rend ce qu'il a changé")

m = Soufflerie({"A": Souffle()}, hiver, depart=20.0, debut=JANVIER).tourner(1)
m.u["A"].prereglage, avant = "boost", m.u["A"].consigne
m.u["A"].regler("heat", avant + 4, m.now)
m.tourner(15 / 60)
check(m.u["A"].consigne == avant + 4 and "puissance maximale" in m.pub["unites"]["A"]["raison"], "« Powerful » : Redoux attend la fin")
m.u["A"].prereglage = "none"
m.tourner(5 / 60)
check(abs(m.u["A"].consigne - avant) <= 0.5, "puis la consigne revient")
m.u["A"].prereglage = "away"
m.t["p_A"], n = 15.0, len(m.ordres)
m.tourner(1)
check(m.pub["unites"]["A"]["vacances"] and len(m.ordres) == n, "mode vacances du fabricant : Redoux n'envoie rien et le signale")

print("--- Climatisation sans effet ---")
m = Mode({"A": Unite()}, ete, clim=True, depart=28.0, debut=JUILLET, soleil=lambda h, p: 2.6)
m.tourner(1.4)
check(not m.pub["unites"]["A"]["sans_effet"], "1 h 24 sans fraîcheur : on attend")
m.tourner(0.7)
check(m.pub["unites"]["A"]["sans_effet"], "la pièce ne descend pas depuis 1 h 30 : signalé (%.1f °C)" % m.t["p_A"])
m = Mode({"A": Unite()}, ete, clim=True, depart=29.0, debut=JUILLET).tourner(6)
check(not m.pub["unites"]["A"]["sans_effet"], "pièce qui fraîchit puis tenue : rien à signaler")

print("--- Dégivrage, coupure, redémarrage, thermomètre muet ---")


def degivrer(m, k):
    for n, u in m.u.items():
        u.ecart = -6.0 if k % 90 < 8 and k > 120 else 1.5


m = Maison(quatre(), lambda h: 0.0).tourner(48, degivrer)
check(m.par_jour() <= 44 and not m.gestes(), "dégivrage toutes les 90 min : %d ordres par jour au plus" % m.par_jour())
check(not [o for o in m.ordres if o[2] == "off" and (6.5 <= o[0].hour + o[0].minute / 60 < 9 or 17 <= o[0].hour < 22)], "dégivrage : aucune unité arrêtée pendant le Confort")


def coupure(m, k):
    for u in m.u.values():
        if k == 1080:
            u.joignable = False
        if k == 1100:
            u.joignable = True
            u.regler("off", None, m.now)


m = Maison(quatre(), hiver).tourner(19, coupure)
check(not m.gestes() and all(u.mode == "heat" for u in m.u.values()), "coupure de courant, unités revenues éteintes : rallumées, pas prises pour un geste")
m = Maison(quatre(), hiver).tourner(18)
m.now += timedelta(minutes=12)
for u in m.u.values():
    u.regler("off", None, m.now)
m.tourner(1)
check(not m.gestes() and all(u.mode == "heat" for u in m.u.values()), "coupure générale, Home Assistant compris : même résultat")
m = Maison(quatre(), hiver).tourner(10)
n = len(m.ordres)
for u in m.u.values():
    u.joignable = False
m.now += timedelta(minutes=2)
m.tourner(0.05)
for u in m.u.values():
    u.joignable = True
m.tourner(0.5)
check(len(m.ordres) == n, "redémarrage de Home Assistant : aucun ordre de plus")
ent = {"maintenant": m.now, "reel": True, "dehors": 3, "dehors_moyen": 4, "pieces": {}, "splits": {n: u.etat(m.now, 20) for n, u in m.u.items()}}
check(pac.cycle(m.cfg, ent, m.mem)[0] == [], "moteur pas encore prêt (aucune pièce) : les unités restent en marche")
check(pac.cycle(m.cfg, dict(ent, splits={}), {})[0] == [], "ni pièce ni unité, mémoire vide : ni ordre ni erreur")
m = Maison({"A": Unite()}, hiver)
m.muets.add("p_A")
m.tourner(24)
check(m.u["A"].mode == "heat" and m.par_jour() < 10, "thermomètre muet : l'unité règle seule, %d ordres" % len(m.ordres))
m = Maison({"A": Unite()}, ete, clim=True, depart=29)
m.muets.add("p_A")
check(not m.tourner(24).ordres, "thermomètre muet en été : ni climatisation, ni chauffage qui la bloquerait ailleurs")

print("--- Quota, deux groupes, deux unités dans une pièce ---")
m = Maison(quatre(), hiver, nuage=True, depart=17.0)
m.mem = {"jour": m.now.date().isoformat(), "ordres_jour": 50}
m.tourner(0.5)
check(not m.ordres and "nombre d'ordres du jour atteint" in m.pub["unites"]["A"]["raison"], "limite du jour atteinte : aucun ordre, raison dite")
for u in m.u.values():
    u.regler("heat", 20.0, m.now)
m.mem["unites"] = {}
m.fenetres.add("p_A")
m.tourner(0.3)
check([o[1:3] for o in m.ordres] == [("A", "off")], "limite atteinte : la réserve sert à la fenêtre ouverte")
m.tourner(24)
check(max(m.appels.values()) <= 60 and any(o[0].day == 12 for o in m.ordres), "le compteur repart le lendemain")

m = Maison(quatre(), mi_saison, groupes={"A": "1", "B": "1", "C": "2", "D": "2"}, clim=True, depart=22.0, soleil=soleil_ab,
           debut=datetime(2055, 6, 1, tzinfo=PARIS), consignes=(22.0, 19.0)).tourner(48)
check(any(x["1"] == "cool" and x["2"] == "heat" for x in m.modes), "deux groupes : chacun son mode")
check(m.minutes_opposees == 0, "deux groupes : un seul mode dans chacun")
m = Maison({"A": Unite(), "B": Unite(ecart=2.5)}, hiver, pieces={"A": "sejour", "B": "sejour"}).tourner(72)
check(m.par_jour() < 20 and all(19 <= t["sejour"] <= 21.3 for t in m.trace[-300:-120]), "deux unités dans une pièce : %d ordres par jour au plus" % m.par_jour())

print("--- Horloge ---")
for nom, jour in (("printemps", datetime(2055, 3, 27, 20, tzinfo=PARIS)), ("automne", datetime(2055, 10, 30, 20, tzinfo=PARIS))):
    m = Maison(quatre(), hiver, debut=jour).tourner(16)
    check(len(m.ordres) < 40 and not m.gestes(), "changement d'heure de %s : %d ordres en 16 h" % (nom, len(m.ordres)))
m = Maison({"A": Unite()}, hiver, depart=17).tourner(1)
m.now -= timedelta(days=300)
m.t["p_A"], n = 23.0, len(m.ordres)
m.tourner(1)
check(m.u["A"].mode == "off", "horloge reculée de 300 jours : rien ne reste bloqué")

print("--- Simulation ---")
m = Maison(quatre(), hiver, reel=False).tourner(5)
m.u["A"].regler("heat", 23.0, m.now)
m.tourner(1)
check(not m.ordres and not m.gestes(), "simulation : aucun ordre envoyé, vos propres réglages ne sont pas des gestes")
check([j for j in m.mem["journal"] if "Aurait réglé" in j["t"]] and m.mem["ordres_jour"] < 40, "simulation : %d ordres notés" % m.mem["ordres_jour"])
m.reel = True
m.tourner(1)
check(all(u.mode == "heat" for u in m.u.values()) and not m.gestes(), "passage au pilotage réel : les unités sont réglées")

print("--- Correction, vitesse, arrondi, consignes ---")
check(pac.arrondir(20.25, (10, 30), 0.5, "heat") == 20.0 and pac.arrondir(26.25, (18, 32), 0.5, "cool") == 26.5, "à égalité : l'arrondi économise")
check(pac.arrondir(35, (10, 30), 0.5, "heat") == 30 and pac.arrondir(16, (18, 32), None, "cool") == 18, "plages de l'unité respectées")
check(pac.consigne_stable(21.3, 21.0, (10, 30), 0.5, "heat") == 21.0 and pac.consigne_stable(21.5, 21.0, (10, 30), 0.5, "heat") == 21.5,
      "consigne gardée à 0,3 °C près, changée à 0,5 °C")
check(pac.consignes_clim({"clim": {}}, 24.0) == (27.0, 28.0), "climatisation 3 °C au-dessus du chauffage")
m = Maison(quatre(), ete, clim=True, depart=29, soleil=soleil, debut=datetime(2055, 7, 12, tzinfo=PARIS)).tourner(24 * 3)
v = [f.get("vitesse") for f in m.mem["froid"].values()]
check(all(x and x > 0.5 for x in v), "vitesse de rafraîchissement : la tenue à 26 °C ne la fausse pas %s" % v)
c = [u["correction"].get("cool", 0) for u in m.mem["unites"].values()]
check(all(0 <= x <= 1.6 for x in c), "correction apprise en froid %s" % c)

print("--- Hasard : 16 journées avec pannes et gestes ---")
import random
pires, opposees, veilles, erreurs = 0, 0, 0, []
for graine in range(16):
    rnd = random.Random(graine)
    nuage = rnd.random() < 0.5
    dehors = rnd.choice((hiver, ete, mi_saison))
    m = Maison(quatre(retard=rnd.choice((0, 1, 3)) if not nuage else rnd.choice((2, 10, 20)), pas=rnd.choice((0.5, 1.0)), ecart=rnd.uniform(-1, 4)),
               dehors, nuage=nuage, clim=True, depart=rnd.uniform(15, 29), soleil=rnd.choice((soleil, soleil_ab)),
               debut=datetime(2055, 5, 3, tzinfo=PARIS))

    def alea(m, k, rnd=rnd):
        for n, u in m.u.items():
            if rnd.random() < 0.0005:
                u.perdre = rnd.randint(1, 3)
            if rnd.random() < 0.001:
                u.joignable = not u.joignable
            elif not u.joignable and rnd.random() < 0.1:
                u.joignable = True
        if rnd.random() < 0.002:
            m.fenetres ^= {rnd.choice(sorted(m.t))}
        if rnd.random() < 0.002:
            m.muets ^= {rnd.choice(sorted(m.t))}

    try:
        m.tourner(24, alea)
    except Exception as e:                                                       # noqa: BLE001
        erreurs.append("%d : %r" % (graine, e))
        continue
    limite = 60 if nuage else 240
    pires = max(pires, max(m.appels.values() or [0]) / limite)
    veilles = max(veilles, m.veilles)
    opposees = max(opposees, m.minutes_opposees)
    if m.gestes():
        erreurs.append("%d : faux geste %s" % (graine, m.gestes()[0]))
check(not erreurs, "aucune erreur ni faux geste %s" % erreurs[:3])
check(veilles == 0, "aucune unité mise en veille par une autre (%d min)" % veilles)
check(pires <= 1, "jamais plus d'appels que la limite (%d %%)" % (100 * pires))
check(opposees == 0, "jamais deux modes opposés (%d min)" % opposees)

print("--- Hasard : 24 journées avec de vrais gestes ---")
fautes, pires, compte = [], 0, {"off": 0, "temperature": 0, "mode": 0}
for graine in range(24):
    rnd = random.Random(1000 + graine)
    nuage = graine % 3 == 0
    retard = rnd.choice((2, 10)) if nuage else 0
    m = Maison(quatre(retard=retard, pas=rnd.choice((0.5, 1.0)), ecart=rnd.uniform(-0.5, 2.5)), rnd.choice((hiver, ete, mi_saison)), nuage=nuage,
               clim=True, depart=rnd.uniform(18, 27), soleil=rnd.choice((soleil, soleil_ab)), debut=datetime(2055, 5, 3, tzinfo=PARIS))
    m.cfg["clim"]["auto"] = rnd.random() < 0.7
    arrets, paix = {}, {}

    def main(m, k, rnd=rnd, retard=retard, arrets=arrets, paix=paix):
        for n, u in m.u.items():
            if n in arrets and u.mode != "off" and m.t["p_" + n] > 8.2:
                fautes.append("%d : %s rallumée après un arrêt à la main, %s" % (graine, n, m.now.strftime("%H:%M")))
                arrets.pop(n)
            if n in paix and k - paix[n][0] < 3 and (u.mode, u.consigne) != paix[n][1] and not m.fenetres:
                fautes.append("%d : %s reprise avant 3 min, %s" % (graine, n, m.now.strftime("%H:%M")))
                paix.pop(n)
            if k < 60 or rnd.random() > 0.0035:
                continue
            tirage = rnd.random()
            if tirage < 0.35 and u.mode != "off":
                u.regler("off", None, m.now)
                arrets[n] = k
                compte["off"] += 1
            elif tirage < 0.75 and u.mode in ("heat", "cool"):
                u.regler(u.mode, u.consigne + rnd.choice((-3, -1, 1, 3)), m.now)
                compte["temperature"] += 1
            else:
                u.regler(rnd.choice(("heat", "cool", "dry", "fan_only", "heat_cool")), float(rnd.randint(19, 27)), m.now)
                arrets.pop(n, None)
                compte["mode"] += 1
            if not nuage:                                # par le nuage, un ordre peut croiser un réglage pas encore visible
                paix[n] = (k, (u.mode, u.consigne))

    m.tourner(36, main)
    pires = max(pires, max(m.appels.values() or [0]) / (60 if nuage else 240))
check(not fautes, "%(off)d arrêts, %(temperature)d températures, %(mode)d modes à la main" % compte + " : aucun arrêt annulé, rien de repris avant 3 min %s" % fautes[:4])
check(pires <= 1, "même avec des gestes toute la journée : jamais plus d'appels que la limite (%d %%)" % (100 * pires))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
