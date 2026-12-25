"""Banc de la présence et du Confort temporaire (presence_pur.py) : fenêtres de la journée, preuves, annulation, et journées entières
minute par minute. Sans Home Assistant. Le lecteur de titres est comparé à celui du moteur."""
import importlib.util
import json
import os
import random
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
spec = importlib.util.spec_from_file_location("presence_pur", os.path.join(RACINE, "presence_pur.py"))
pp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pp)
PARIS = ZoneInfo("Europe/Paris")
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


JOUR = datetime(2055, 1, 13, tzinfo=PARIS)                  # un mercredi
BASE = [(6.5, 8, "Confort"), (17, 22.5, "Confort")]


def ev(code, mode, debut, fin):
    return {"summary": "%s - %s" % (code, mode), "start": debut.isoformat(), "end": fin.isoformat()}


def semaine(plages=BASE, code="Z1", jours=3, jour=JOUR):
    """Éco partout, Confort aux heures données, chaque jour."""
    res = [ev(code, "Éco", jour, jour + timedelta(days=jours))]
    for j in range(jours):
        for d, f, mode in plages:
            res.append(ev(code, mode, jour + timedelta(days=j, hours=d), jour + timedelta(days=j, hours=f)))
    return res


def a(heure, jour=JOUR):
    return jour + timedelta(hours=heure)


REG = {"active": True, "pivot": 14.0, "marge_min": 30.0, "meme_absent": False}


class Maison:
    def __init__(self, evenements=None, reglages=None, codes=("Z1",), debut=a(5)):
        self.ev, self.reg, self.codes, self.h, self.mem = evenements or semaine(), dict(REG, **(reglages or {})), list(codes), debut, {}
        self.capteurs, self.personnes, self.modes, self.vus = {}, None, [], {}

    def programme(self):
        # Le calendrier ne rend que ce qui n'est pas encore fini.
        if getattr(self, "lu", None) is None or self.lu[0] is not self.ev:
            self.lu = (self.ev, pp.periodes(self.ev, self.codes, PARIS))
        return {c: [x for x in p if x[1] > self.h] for c, p in self.lu[1].items()}

    def jusqu(self, heure, jour=JOUR):
        while self.h < a(heure, jour):
            pp.passer(self.mem, self.h, self.programme(), {"Z1": "Séjour", "Z2": "Chambres"}, self.reg, self.capteurs, self.personnes)
            cle = repr(pp.demandes(self.mem, self.h))          # ce que voit le moteur ne change qu'avec les demandes
            if cle not in self.vus:
                self.vus[cle] = pp.periodes(pp.appliquer(self.ev, self.codes, self.mem, self.h), self.codes, PARIS)
            vus = self.vus[cle]
            self.modes.append((self.h, {c: pp.mode_a(v, self.h) for c, v in vus.items()}))
            self.h += timedelta(minutes=1)
            if self.h.minute % 30 == 0:
                self.mem = json.loads(json.dumps(self.mem))
        return self

    def geste(self, code="Z1", entite="volet"):
        return pp.action(self.mem, code, "Séjour", self.h, self.programme()[code], self.reg, entite, "volet manœuvré")

    def fin(self, code="Z1"):
        d = pp.demandes(self.mem, self.h).get(code)
        return None if d is None else d[1].astimezone(PARIS).strftime("%d %H:%M")

    def confort(self, code="Z1"):
        """Heures de Confort vues par le moteur."""
        return sum(1 for _h, m in self.modes if m[code] == "CONFORT") / 60.0


print("--- Titres : comme le moteur ---")
source = open(os.path.join(RACINE, "moteur", "calendrier.py"), encoding="utf-8").read()
bloc = "\n".join(re.search(motif, source, re.S).group(0) for motif in (r"MODE_TITRES = \{.*?\n\}", r"def parse_message\(message\):.*?\n(?=\n\ndef )"))
moteur = {"VALID_ZONES": ["Z1", "JOUR"], "VALID_MODES": ["CONFORT", "ECO", "ABSENT", "HORS_GEL"]}
exec(bloc, moteur)                                          # noqa: S102  (code du dépôt, lu dans le moteur)
titres = ["Z1 - Confort", "z1 - éco", "Z1–Absent", "Z1 — Hors gel", "Z1 - Hors-gel", "Z1 - hors_gel", "Z2 - Confort", "Confort", "Z1", "", None,
          "JOUR - Éco ", "Z1 - Dentiste", " JOUR -CONFORT"]
check(all(pp.mode_du_titre(t, ["Z1", "JOUR"]) == moteur["parse_message"](t) for t in titres), "même lecture que le moteur pour %d titres" % len(titres))

print("--- Une action sur place ---")
for heure, attendu, quoi in ((5.5, None, "5 h 30, la nuit"), (6.2, None, "6 h 12, le Confort est déjà préparé"), (7, None, "7 h, déjà en Confort"),
                             (8.2, None, "8 h 12, départ du matin"), (8.6, "13 14:00", "8 h 36"), (11, "13 14:00", "11 h"),
                             (13.2, "13 22:30", "13 h 12, compte pour l'après-midi"), (15, "13 22:30", "15 h, rejoint le Confort du soir"),
                             (16.5, None, "16 h 30, le Confort du soir est déjà préparé"), (22.7, None, "22 h 42, la soirée est finie"),
                             (23.8, None, "23 h 48")):
    m = Maison().jusqu(heure)
    m.geste()
    check(m.fin() == attendu, "%s : %s" % (quoi, attendu or "rien (%s)" % m.mem["zones"]["Z1"]["pourquoi"]))
m = Maison().jusqu(9)
m.geste()
m.jusqu(16)
check(abs(m.confort() - 1.5 - 5) < 0.05, "action à 9 h : Confort jusqu'à 14 h, puis retour à l'Éco (%.1f h en plus)" % (m.confort() - 1.5))
m.geste()
check(m.fin() is None, "à 16 h : le Confort de 17 h est déjà préparé")
m = Maison().jusqu(9)
m.geste()
m.jusqu(13.5)
check(not m.geste() and m.fin() == "13 14:00", "déjà là le matin : une action à 13 h 30 ne prolonge pas")
m.jusqu(14.5)
check(m.geste() and m.fin() == "13 22:30", "une action à 14 h 30 : jusqu'au bout du Confort du soir")
m.jusqu(23)
trous = [h for h, x in m.modes if a(14.6) < h < a(22.4) and x["Z1"] != "CONFORT"]
check(not trous, "d'un seul tenant avec le Confort du soir : le chauffage ne s'arrête pas à 17 h")

print("--- Programmes particuliers ---")
m = Maison(semaine([])).jusqu(10)
m.geste()
check(m.fin() == "13 14:00", "aucun Confort prévu : le matin va jusqu'à 14 h")
m.jusqu(15)
m.geste()
check(m.fin() == "13 22:00", "aucun Confort le soir : jusqu'à 22 h")
m = Maison(semaine([])).jusqu(20.5)
m.geste()
check(m.fin() is None, "et plus rien après 20 h")
m = Maison(semaine([(10, 12, "Confort"), (17, 22, "Confort")])).jusqu(8)
m.geste()
check(m.fin() == "13 14:00", "Confort de 10 h à 12 h : une seule période de 8 h à 14 h")
m = Maison(semaine([(8, 23, "Confort")])).jusqu(12)
m.geste()
check(m.fin() is None and pp.appliquer(m.ev, ["Z1"], m.mem, m.h) is m.ev, "journée entière en Confort : rien à ajouter")
m = Maison([ev("Z2", "Confort", a(0), a(48))], codes=("Z1", "Z2")).jusqu(10)
m.geste()
check(m.fin() is None, "zone sans programme : rien ne se déclenche")
absent = semaine() + [ev("Z1", "Absent", a(0), a(48))]
m = Maison(absent).jusqu(10)
m.geste()
check(m.fin() is None, "absence au programme : un voisin qui passe ne lance pas le chauffage")
m = Maison(absent, {"meme_absent": True}).jusqu(10)
m.geste()
m.jusqu(15)
check(m.modes[-10][1]["Z1"] == "ABSENT" and dict((h, x["Z1"]) for h, x in m.modes)[a(12)] == "CONFORT", "réglage « même absent » : Confort jusqu'à 14 h, puis Absent")

print("--- Zones ---")
m = Maison(semaine() + semaine(code="Z2"), codes=("Z1", "Z2")).jusqu(10)
m.geste("Z2", "volet chambre")
check(m.fin("Z2") == "13 14:00" and m.fin("Z1") is None, "action dans une chambre : seule sa zone chauffe")

print("--- Capteurs ---")
m = Maison().jusqu(10)
m.capteurs = {"Z1": ["c"]}
m.jusqu(10 + 3 / 60)
m.capteurs = {}
m.jusqu(12)
check(m.fin() is None, "détection de 3 minutes : un passage ne suffit pas")
m = Maison().jusqu(10)
m.capteurs = {"Z1": ["c"]}
m.jusqu(10.2)
check(m.fin() == "13 14:00", "présence continue de plus de 5 minutes : Confort")
m.jusqu(14.2)
check(m.fin() == "13 22:30", "encore là à 14 h : l'après-midi suit")
m = Maison().jusqu(10)
for debut in (10, 10.25):
    m.jusqu(debut)
    m.capteurs = {"Z1": ["c"]}
    m.jusqu(debut + 2 / 60)
    m.capteurs = {}
m.jusqu(11)
check(m.fin() == "13 14:00", "deux détections espacées d'un quart d'heure : Confort")
m = Maison()
m.capteurs = {"Z1": ["c"]}
m.jusqu(8.45)
m.capteurs = {}
m.jusqu(12)
check(m.fin() is None, "capteur actif jusqu'au départ, à 8 h 27 : pas de chauffage dans une maison vide")
m = Maison()
m.capteurs = {"Z1": ["c"]}
m.jusqu(9)
check(m.fin() == "13 14:00" and m.mem["journal"][0].startswith(JOUR.strftime("%d/%m 08:35")), "resté après 8 h 30 : 5 minutes de plus, puis Confort (%s)" % m.mem["journal"][0][:11])

print("--- Personnes sorties, horloge, refus ---")
m = Maison().jusqu(10)
m.geste()
m.personnes = False
m.jusqu(10.2)
check(m.fin() == "13 14:00", "sortie de 12 minutes : rien ne change")
m.jusqu(10.4)
check(m.fin() is None, "tout le monde sorti depuis un quart d'heure : retour au programme")
m.geste()
check(m.fin() is None, "et aucune présence tant que la maison est vide")
m.personnes = True
m.jusqu(11)
m.geste()
check(m.fin() == "13 14:00", "quelqu'un rentre : la présence compte de nouveau")
m = Maison(semaine(jours=8), debut=a(5))
vues = []
for j in range(6):
    m.jusqu(24 * j + 9)
    vues.append(m.geste())
check(vues == [True, True, True, False, False, False], "volet qui bouge à 9 h pile chaque jour : reconnu comme une horloge le quatrième jour %s" % vues)
m = Maison(semaine(jours=8), debut=a(5))
vues = []
for j, minute in enumerate((0, 25, 8, 41, 13, 33)):
    m.jusqu(24 * j + 9 + minute / 60)
    vues.append(m.geste())
check(all(vues), "une personne n'agit jamais à la même minute : toujours reconnue")
m = Maison().jusqu(10)
m.geste()
pp.annuler(m.mem, "Z1", "Séjour", m.h)
m.jusqu(11)
check(not m.geste() and m.fin() is None, "arrêté par la personne : rien ne le relance le matin")
m.jusqu(14.5)
check(m.geste(), "l'après-midi, de nouveau")

m = Maison().jusqu(10)
pp.annuler(m.mem, "Z1", "Séjour", m.h)
check(m.geste(), "« tout éteindre » alors que rien n'était en cours : la présence compte encore")

print("--- Confort demandé ---")
m = Maison(absent).jusqu(10)
pp.demander_confort(m.mem, "Z1", "Séjour", m.h, 4, m.programme()["Z1"])
m.jusqu(15)
vu = dict((h, x["Z1"]) for h, x in m.modes)
check(vu[a(9.9)] == "ABSENT" and vu[a(10.1)] == vu[a(13.9)] == "CONFORT" and vu[a(14.1)] == "ABSENT", "pendant une absence : Confort 4 h, puis Absent")
check(m.ev == absent, "le calendrier de la personne n'est pas modifié")
m = Maison(reglages={"active": False}).jusqu(15)
pp.demander_confort(m.mem, "Z1", "Séjour", m.h, 2, m.programme()["Z1"])
check(m.fin() == "13 22:30", "2 h demandées à 15 h : rejoint le Confort de 17 h")
m.personnes = False
m.jusqu(16)
check(m.fin() == "13 22:30", "détection éteinte, personne à la maison : une demande explicite reste")
check(not m.geste() or m.fin() == "13 22:30", "une action ne l'écourte pas")
m = Maison([{"summary": "Z1 - Absent", "start": "2055-01-13", "end": "2055-01-15"}]).jusqu(10)
pp.demander_confort(m.mem, "Z1", "Séjour", m.h, 3, m.programme()["Z1"])
vus = pp.periodes(pp.appliquer(m.ev, ["Z1"], m.mem, m.h), ["Z1"], PARIS)["Z1"]
check([x[2] for x in vus] == ["ABSENT", "CONFORT", "ABSENT"] and pp.texte_zone(m.mem, "Z1", m.h) == "Confort jusqu'à 13 h (à votre demande)", "absence sur des jours entiers : coupée proprement")

print("--- Changement d'heure ---")
for jour in (datetime(2055, 3, 28, tzinfo=PARIS), datetime(2055, 10, 31, tzinfo=PARIS)):
    m = Maison(semaine(jour=jour), debut=jour + timedelta(hours=5)).jusqu(9, jour)
    m.geste()
    check(m.fin().endswith("14:00"), "%s : 14 h reste 14 h" % jour.strftime("%d/%m"))

print("--- Hasard : 60 journées ---")
fautes = []
for graine in range(60):
    rnd = random.Random(graine)
    plages = sorted(rnd.sample([(6, 8), (6.5, 8.5), (9, 11), (12, 13.5), (16, 21), (17, 22.5), (18, 23)], rnd.randint(0, 4)))
    m = Maison(semaine([(d, f, "Confort") for d, f in plages]) + ([ev("Z1", "Absent", a(rnd.randint(8, 20)), a(40))] if rnd.random() < 0.3 else []))
    base = {h: pp.mode_a(pp.periodes(m.ev, ["Z1"], PARIS)["Z1"], h) for h in (a(5) + timedelta(minutes=k) for k in range(20 * 60))}
    while m.h < a(24.9):
        m.jusqu((m.h - JOUR).total_seconds() / 3600 + rnd.uniform(0.1, 2))
        if rnd.random() < 0.6:
            m.geste(entite="v%d" % rnd.randint(0, 9))
        m.capteurs = {"Z1": ["c"]} if rnd.random() < 0.3 else {}
    for h, x in m.modes:
        ajoute = x["Z1"] == "CONFORT" and base.get(h) not in ("CONFORT", None)
        if ajoute and (base[h] == "ABSENT" or h.hour < 6 or h >= a(22)):
            fautes.append("%d %s %s" % (graine, h.strftime("%H:%M"), base[h]))
        if base.get(h) == "CONFORT" and x["Z1"] != "CONFORT":
            fautes.append("%d %s Confort perdu" % (graine, h.strftime("%H:%M")))
check(not fautes, "jamais de Confort ajouté la nuit ni pendant une absence, jamais de Confort retiré %s" % fautes[:4])

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
