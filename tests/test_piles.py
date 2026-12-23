"""Banc d'essai du suivi des piles v2 : messages comptés, signal, mouvements, boutons, extinctions,
apprentissage de la capacité et du facteur de signal (durées de vie comparées au signal), type de pile reconnu
à la tension (alcalines : date tirée de la pente du %), planification (au plus une tête et un thermomètre par jour),
alertes, reprise d'une mémoire de l'ancien calcul."""
import datetime as real_dt
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "piles.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=2))


class Clock:
    t = real_dt.datetime(2054, 10, 19, 18, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class State:
    def __init__(self):
        self.values, self.attrs, self.reported = {}, {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        if e.endswith(".last_reported"):
            base = e[: -len(".last_reported")]
            if base not in self.values:
                raise NameError(base)
            return self.reported.get(base)
        if e not in self.values:
            raise NameError(e)
        return self.values[e]

    def getattr(self, e):
        return self.attrs.get(e, {})

    def set(self, e, v, new_attributes=None):
        self.values[e] = v
        if new_attributes is not None:
            self.attrs[e] = new_attributes


appels = []


class Service:
    def call(self, domaine, action, **kw):
        appels.append((domaine, action, kw))

    def __call__(self, f):
        return f


class Log:
    def info(self, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    """Variable globale « pyscript » des modules : seule la configuration est utilisée."""

    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute):
    """Exécute piles.py avec la fiche donnée ; renvoie (état simulé, espace de noms du module)."""
    etat = State()
    vus = []

    def declencheur(*a, **k):
        vus.append(a)
        return lambda f: f

    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": declencheur,
              "DECLENCHEURS_VUS": vus, "datetime": FakeDatetime, "timedelta": real_dt.timedelta,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("piles", espace)
    return etat, espace


st, g = charger_module(FICHE_BRUTE)
APP = g["APPAREILS"]

ok = True


def check(cond, msg):
    global ok
    print(("OK  " if cond else "ÉCHEC ") + msg)
    if not cond:
        ok = False


def iso(t):
    return t.isoformat(timespec="seconds")


def message(cle, entite=None, decalage_s=0):
    """L'appareil envoie un message : last_reported de l'entité avancé."""
    entite = entite or APP[cle]["principale"]
    st.reported[entite] = Clock.t + real_dt.timedelta(seconds=decalage_s)


def minute(n=1):
    for _ in range(n):
        Clock.t += real_dt.timedelta(minutes=1)
        g["piles_minute"]()


def pub():
    return st.attrs[g["PILES"]]


def mem():
    return g["MEM"]


def telephone():
    return [a for a in appels if a[0] == "notify"]


# Installation : toutes les entités présentes et disponibles, capteurs de signal désactivés (absents).
for cle, config in APP.items():
    for entite in config["entites"]:
        st.values[entite] = "20.0"
        st.reported[entite] = Clock.t - real_dt.timedelta(hours=1)
    if config["famille"] == "tete":
        st.values[config["principale"]] = "heat"
        st.attrs[config["principale"]] = {"hvac_action": "idle"}
        st.values[config["defaut"]] = "off"
    if config["batterie"]:
        st.values[config["batterie"]] = "50.0"

# 1. Démarrage : mémoire v2 créée, publication, rien n'est compté pendant 15 min.
g["piles_demarrage"]()
check(mem().get("version") == 2 and len(mem()["appareils"]) == 12, "mémoire v2 créée pour les 12 appareils")
check(pub()["version"] == 2 and "appareils" in pub(), "état publié (version 2)")
message("thermometre_piece_de_vie")
minute(5)
check(mem()["appareils"]["thermometre_piece_de_vie"]["bandes"] == [0, 0, 0, 0], "aucun message compté juste après le démarrage")
check(not telephone(), "aucune notification au démarrage")

# 2. Reprise de l'historique : 2 têtes éteintes (44 et 47,5 j), 4 têtes en service depuis 53 j.
debut = Clock.t
pose_vieille = iso(Clock.t - real_dt.timedelta(days=53))
vies = [
    {"id": "tete_piece_de_vie_2_x", "appareil": "tete_piece_de_vie_2", "libelle": "Tête séjour", "famille": "tete",
     "pose": iso(Clock.t - real_dt.timedelta(days=53)), "fin": iso(Clock.t - real_dt.timedelta(days=5.5)),
     "jours": 47.5, "bandes": [700, 0, 0, 0], "mouvements": 15, "cause": "silence", "complete": True},
    {"id": "tete_chambre_2_1_x", "appareil": "tete_chambre_2_1", "libelle": "Tête chambre 2", "famille": "tete",
     "pose": iso(Clock.t - real_dt.timedelta(days=49)), "fin": iso(Clock.t - real_dt.timedelta(days=5)),
     "jours": 44.0, "bandes": [600, 0, 0, 0], "mouvements": 23, "cause": "silence", "complete": True},
]
appareils = {}
for cle in ["tete_piece_de_vie_1", "tete_cuisine_1", "tete_chambre_1_1", "tete_salle_de_bain_1"]:
    appareils[cle] = {"pose": pose_vieille, "bandes": [800, 0, 0, 0], "mouvements": 20, "etat": "en_service"}
for cle in ["tete_piece_de_vie_2", "tete_chambre_2_1"]:
    appareils[cle] = {"pose": iso(Clock.t - real_dt.timedelta(days=53)), "bandes": [700, 0, 0, 0], "etat": "eteint",
                      "fin": iso(Clock.t - real_dt.timedelta(days=5)), "indispo_depuis": iso(Clock.t - real_dt.timedelta(days=5)),
                      "dernier_message": iso(Clock.t - real_dt.timedelta(days=5.3))}
    st.values[APP[cle]["principale"]] = "unavailable"
del appels[:]
g["chauffage_piles_importer"](donnees={"appareils": appareils, "vies": vies})
p = pub()["appareils"]
fam = pub()["familles"]["tete"]
check(fam["vies"] == 2 and fam["fiabilite"] == "mesurée", "têtes : 2 vies complètes, capacité mesurée")
check(44 < fam["capacite"] < 52, "capacité des têtes ≈ 46 jours + messages (%.1f points)" % fam["capacite"])
check(p["tete_piece_de_vie_2"]["statut"] == "critique" and p["tete_chambre_2_1"]["statut"] == "critique", "têtes éteintes : critique")
check(p["tete_piece_de_vie_1"]["statut"] == "critique" and p["tete_piece_de_vie_1"]["usure_pct"] >= 100,
      "tête en service au-delà des vies mesurées : critique (usure %s %%)" % p["tete_piece_de_vie_1"]["usure_pct"])
check(p["tete_piece_de_vie_1"].get("depasse") and "au-delà" in p["tete_piece_de_vie_1"]["texte"] and p["tete_piece_de_vie_1"]["fin_estimee"] is None,
      "durée mesurée dépassée : dit clairement, sans fin estimée dans le passé")
import json
taille = len(json.dumps(pub(), ensure_ascii=False))
check(taille < 12000, "état publié sous la limite du recorder (16 Ko) : %d octets" % taille)
dates = [p[c]["date_conseillee"] for c in p if c.startswith("tete_")]
check(len(dates) == 6 and len(set(dates)) == 6, "6 têtes à changer : 6 jours différents (%s)" % sorted(dates))
premiers = sorted([(p[c]["date_conseillee"], c) for c in p if c.startswith("tete_")])[:2]
check(set([c for d, c in premiers]) == set(["tete_piece_de_vie_2", "tete_chambre_2_1"]), "les têtes éteintes passent en premier")
check(not telephone(), "reprise de l'historique : rien envoyé au téléphone (pannes déjà connues)")
check(pub()["prochaine_intervention"] in ["Tête séjour", "Tête chambre 2"] and pub()["prochaine_date"], "compatibilité : prochaine intervention")
check(pub()["familles"]["thermometre"]["fiabilite"] == "inconnue" and p["thermometre_piece_de_vie"]["usure_pct"] is None,
      "thermomètres : aucune vie mesurée, pas de date inventée")
g["chauffage_piles_importer"](donnees={"appareils": {}, "vies": []})
check(len(mem()["vies"]) == 2, "seconde reprise refusée sans forcer=True")

# 3. Messages : secondes distinctes, signal de référence ou mesuré, mouvements de vanne.
minute(15)
avant = list(mem()["appareils"]["thermometre_cuisine"]["bandes"])
message("thermometre_cuisine", "sensor.test_cuisine_temperature")
message("thermometre_cuisine", "sensor.test_cuisine_humidite")          # même seconde : un seul message
message("thermometre_cuisine", "sensor.test_cuisine_temperature", 7)
minute()
apres = mem()["appareils"]["thermometre_cuisine"]["bandes"]
check(sum(apres) - sum(avant) == 2, "2 messages comptés (3 relevés, 2 secondes distinctes)")
check(apres[0] - avant[0] == 2, "signal de référence −65 dBm : bande « bon »")
minute()
check(sum(mem()["appareils"]["thermometre_cuisine"]["bandes"]) - sum(avant) == 2, "rien de nouveau : rien compté")
st.values["sensor.test_exterieur_rssi"] = "-91"          # capteur de signal déclaré dans la fiche (extérieur)
st.values["sensor.test_exterieur_lqi"] = "30"
message("thermometre_exterieur", "sensor.test_exterieur_temperature")
minute()
e = mem()["appareils"]["thermometre_exterieur"]
check(e["bandes"][3] == 1 and e["rssi_moyen"] == -91.0 and e["signal_mesure"], "signal mesuré −91 dBm : bande « très faible »")
avant_deficit = e["deficit_jours"]
minute(60)
check(abs((e["deficit_jours"] - avant_deficit) - 2.6 / 24) < 1e-6, "1 h à −91 dBm : 2,6 dizaines de dB sous −65 cumulées sur 1/24 de jour")
check(g["rssi_pile"](APP["thermometre_exterieur"], e) < -65, "signal moyen de la pile cumulé dans le temps")
coef = dict(g["COEF_DEFAUT"])
coef["a_signal"] = 0.4
check(abs(g["points_de"](1.0, 500, 0, 2.6, coef, True) - (1.0 + 0.4 * 2.6)) < 1e-9,
      "thermomètre (même rythme d'envoi) : messages reçus ignorés, jour x facteur de signal (×%.2f)" % (1 + 0.4 * 2.6))
check(abs(g["points_de"](1.0, 100, 2, 0.0, coef, False) - (1.0 + 0.5 + 0.1)) < 1e-9, "tête : jour + messages + mouvements")
check(g["COEF_DEFAUT"]["a_signal"] == 0.0, "aucun effet du signal supposé au départ")
action = APP["tete_piece_de_vie_1"]["principale"]
st.attrs[action] = {"hvac_action": "heating"}
minute()
st.attrs[action] = {"hvac_action": "idle"}
minute()
check(mem()["appareils"]["tete_piece_de_vie_1"]["mouvements"] == 22, "2 mouvements de vanne comptés (ouverture puis fermeture)")

# 4. Bouton : remise à zéro, vie interrompue gardée, affichage, annulation.
del appels[:]
cuisine_avant = dict(mem()["appareils"]["tete_cuisine_1"])
g["piles_bouton"](var_name="input_button.piles_tete_cuisine_1", value=iso(Clock.t))
s = mem()["appareils"]["tete_cuisine_1"]
check(s["pose_source"] == "bouton" and s["bandes"] == [0, 0, 0, 0] and s["mouvements"] == 0, "bouton : compteurs à zéro")
check(pub()["derniere_reinitialisation"]["libelle"] == "Tête cuisine" and pub()["annulation_possible"], "remise à zéro affichée, annulable")
check(pub()["appareils"]["tete_cuisine_1"]["pose_affichage"] == Clock.t.strftime("%d/%m à %H:%M"), "date de pose affichée")
interrompues = [v for v in mem()["vies"] if v["appareil"] == "tete_cuisine_1"]
check(len(interrompues) == 1 and not interrompues[0]["complete"], "pile retirée en service : vie gardée comme interrompue (non apprise)")
check(pub()["familles"]["tete"]["vies"] == 2, "une vie interrompue ne change pas la capacité")
check(not telephone(), "appui sur le bouton : pas de notification au téléphone")
check(pub()["appareils"]["tete_cuisine_1"]["statut"] == "ok", "tête aux piles neuves : ok")
g["piles_bouton"](var_name="input_button.piles_annuler", value=iso(Clock.t))
s = mem()["appareils"]["tete_cuisine_1"]
check(s["pose"] == cuisine_avant["pose"] and s["mouvements"] == 20, "annulation : compteurs d'avant rétablis")
check(len([v for v in mem()["vies"] if v["appareil"] == "tete_cuisine_1"]) == 0, "annulation : vie interrompue retirée")
g["piles_bouton"](var_name="input_button.piles_tete_cuisine_1", value=iso(Clock.t - real_dt.timedelta(days=2)))
check(mem()["appareils"]["tete_cuisine_1"]["pose"] == cuisine_avant["pose"], "état du bouton restauré au démarrage : ignoré")
g["piles_bouton"](var_name="input_button.piles_tete_cuisine_1", value=iso(Clock.t))
Clock.t += real_dt.timedelta(hours=25)
del appels[:]
g["piles_bouton"](var_name="input_button.piles_annuler", value=iso(Clock.t))
check(mem()["appareils"]["tete_cuisine_1"]["pose_source"] == "bouton", "annulation refusée après 24 h")
check(any("Rien à annuler" in a[2].get("message", "") for a in appels), "message « rien à annuler »")

# 5. Coupure radio d'un thermomètre (nuit) : pas une extinction.
del appels[:]
ext = APP["thermometre_exterieur"]["principale"]
st.values[ext] = "unavailable"
minute(9 * 60)
check(mem()["appareils"]["thermometre_exterieur"]["etat"] == "silence", "thermomètre muet depuis 9 h : silence")
check(pub()["appareils"]["thermometre_exterieur"]["statut"] == "surveiller", "thermomètre en coupure : à surveiller, pas critique")
check(not telephone(), "coupure d'un thermomètre : pas de notification")
st.values[ext] = "14.0"
message("thermometre_exterieur", ext)
minute()
e = mem()["appareils"]["thermometre_exterieur"]
check(e["etat"] == "en_service" and len(e["coupures"]) == 1, "retour : coupure comptée, même pile")
check(len([v for v in mem()["vies"] if v["appareil"] == "thermometre_exterieur"]) == 0, "aucune vie enregistrée pour une coupure")

# 6. Tête qui s'éteint : alerte à 1 h, extinction à 24 h, vie complète apprise, retour = piles changées.
del appels[:]
salle = APP["tete_salle_de_bain_1"]["principale"]
message("tete_salle_de_bain_1", salle)
minute()
dernier = mem()["appareils"]["tete_salle_de_bain_1"]["dernier_message"]
st.values[salle] = "unavailable"
minute(61)
check(mem()["appareils"]["tete_salle_de_bain_1"]["etat"] == "silence" and len(telephone()) == 1, "tête muette depuis 1 h : une notification")
check("plus aucun message" in telephone()[0][2]["message"], "message : tête qui ne répond plus")
minute(23 * 60)
s = mem()["appareils"]["tete_salle_de_bain_1"]
check(s["etat"] == "eteint" and s["fin"] == dernier, "24 h : extinction confirmée, datée du dernier message")
vie = [v for v in mem()["vies"] if v["appareil"] == "tete_salle_de_bain_1"]
check(len(vie) == 1 and vie[0]["complete"] and vie[0]["cause"] == "silence", "vie complète enregistrée")
check(pub()["familles"]["tete"]["vies"] == 3, "capacité des têtes recalculée avec 3 vies")
check(len(telephone()) == 2, "extinction : une seconde notification, pas plus")
minute(60)
check(len(telephone()) == 2, "pas de répétition")
del appels[:]
st.values[salle] = "heat"
message("tete_salle_de_bain_1", salle)
minute()
s = mem()["appareils"]["tete_salle_de_bain_1"]
check(s["etat"] == "en_service" and "retour après extinction" in s["pose_source"], "retour sans bouton : piles neuves supposées")
check(len(telephone()) == 1 and "Annuler" in telephone()[0][2]["message"], "notification : possibilité d'annuler")

# 7. Pile neuve détectée par le pourcentage ; pas de double remise à zéro après un bouton.
cuisine = APP["thermometre_cuisine"]["batterie"]
st.values[cuisine] = "100.0"
minute()
check("pile neuve détectée" in mem()["appareils"]["thermometre_cuisine"]["pose_source"], "saut 50 → 100 % : pile neuve détectée")
g["piles_bouton"](var_name="input_button.piles_thermometre_piece_de_vie", value=iso(Clock.t))
st.values[APP["thermometre_piece_de_vie"]["batterie"]] = "100.0"
minute()
check(mem()["appareils"]["thermometre_piece_de_vie"]["pose_source"] == "bouton", "saut juste après un appui : pas de seconde remise à zéro")

# 8. Planification : deux têtes qui finiraient le même jour → la plus urgente avancée d'un jour.
for cle in ["tete_piece_de_vie_2", "tete_chambre_2_1", "tete_piece_de_vie_1", "tete_chambre_1_1"]:
    st.values[APP[cle]["principale"]] = "heat"
    g["piles_bouton"](var_name="input_button.piles_" + cle, value=iso(Clock.t))
minute()
for cle in APP:
    if cle.startswith("tete_"):
        s = mem()["appareils"][cle]
        s["pose"] = iso(Clock.t - real_dt.timedelta(days=38))
        s["bandes"] = [600, 0, 0, 0]
        s["jours_recents"] = {}
mem()["appareils"]["tete_piece_de_vie_1"]["pose"] = iso(Clock.t - real_dt.timedelta(days=30))
mem()["appareils"]["tete_cuisine_1"]["pose"] = iso(Clock.t - real_dt.timedelta(days=30))
g["chauffage_piles_test"]()
p = pub()["appareils"]
tetes = sorted([(p[c]["date_conseillee"], c) for c in p if c.startswith("tete_") and p[c].get("date_conseillee")])
check(len(tetes) == len(set([d for d, c in tetes])), "jamais deux têtes le même jour : %s" % tetes)
check(p["tete_piece_de_vie_1"]["date_conseillee"] != p["tete_cuisine_1"]["date_conseillee"], "salon et cuisine (même âge) : deux jours différents")
ecart = abs((real_dt.date.fromisoformat(p["tete_piece_de_vie_1"]["date_conseillee"]) - real_dt.date.fromisoformat(p["tete_cuisine_1"]["date_conseillee"])).days)
check(ecart == 1, "écart d'un seul jour entre les deux (%d)" % ecart)
for c in ["tete_piece_de_vie_1", "tete_cuisine_1"]:
    limite = real_dt.date.fromisoformat(p[c]["fin_estimee"])
    check(real_dt.date.fromisoformat(p[c]["date_conseillee"]) < limite, "%s : changement conseillé avant la fin estimée" % c)

# 9. Une tête et un thermomètre peuvent tomber le même jour ; deux thermomètres jamais.
st.values[APP["thermometre_chambre_1"]["batterie"]] = "9.0"
st.values[APP["thermometre_salle_de_bain"]["batterie"]] = "8.0"
minute()
p = pub()["appareils"]
check(p["thermometre_chambre_1"]["statut"] == "critique", "thermomètre à 9 % : critique")
check(p["thermometre_chambre_1"]["date_conseillee"] != p["thermometre_salle_de_bain"]["date_conseillee"],
      "deux thermomètres critiques : deux jours différents")

# 10. Alerte au téléphone une seule fois quand un changement entre dans les 5 jours.
del appels[:]
for cle in APP:
    if cle.startswith("tete_"):
        mem()["appareils"][cle]["annonces"] = {}
mem()["plan_affiche"] = None
g["chauffage_piles_test"]()
n = len(telephone())
check(n == 1, "une seule notification groupée (%d)" % n)
g["chauffage_piles_test"]()
minute(3)
check(len(telephone()) == n, "pas de répétition de l'alerte")

# 11. Apprentissage du signal : durées de vie comparées au signal moyen (même rythme d'envoi).
def vie_test(i, appareil, famille, jours, rssi, messages=0, mouvements=0):
    return {"id": "t%d" % i, "appareil": appareil, "famille": famille, "jours": jours, "rssi_moyen": rssi,
            "bandes": [messages, 0, 0, 0], "mouvements": mouvements, "complete": True}


sauve_vies = mem()["vies"]
mem()["vies"] = [vie_test(1, "thermometre_piece_de_vie", "thermometre", 60, -64), vie_test(2, "thermometre_chambre_1", "thermometre", 40, -84)]
f = g["apprendre"]()["thermometre"]
a = f["coef"]["a_signal"]
check(f["signal"] == "deduit" and 0.2 <= a <= 0.35,
      "2 vies (60 j à −64 dBm, 40 j à −84 dBm) : facteur déduit, a = %.2f (×%.2f à −84 dBm)" % (a, 1 + a * 1.9))
check(f["dispersion"] < 0.05 and f["coef"]["c_msg"] == 0.0, "les deux vies concordent une fois le signal pris en compte")
mem()["vies"] = [vie_test(1, "thermometre_piece_de_vie", "thermometre", 60, -64), vie_test(2, "thermometre_cuisine", "thermometre", 52, -66)]
f = g["apprendre"]()["thermometre"]
check(f["signal"] == "pas_assez" and f["coef"]["a_signal"] == 0.0, "signaux trop proches (2 dB) : rien de déduit, a = 0")
mem()["vies"] = [vie_test(1, "thermometre_piece_de_vie", "thermometre", 50, -64), vie_test(2, "thermometre_chambre_1", "thermometre", 55, -80)]
f = g["apprendre"]()["thermometre"]
check(f["signal"] == "sans_effet" and f["coef"]["a_signal"] == 0.0, "signal faible mais vie plus longue : aucun effet retenu")
mem()["vies"] = [vie_test(1, "thermometre_piece_de_vie", "thermometre", 50, -64, 9000), vie_test(2, "thermometre_cuisine", "thermometre", 50, -64, 3000)]
f = g["apprendre"]()["thermometre"]
check(f["dispersion"] == 0.0, "thermomètres : messages perdus sans effet sur la capacité (même rythme d'envoi)")
mem()["vies"] = []
for i, (jours, mvts) in enumerate([(50, 0), (40, 100), (30, 200), (45, 50)]):
    mem()["vies"].append(vie_test(i, "tete_piece_de_vie_1", "tete", jours, -58, 0, mvts))
mem()["vies"].append(vie_test(9, "tete_piece_de_vie_1", "tete", 0.2, -58))
f = g["apprendre"]()["tete"]
check(f["vies"] == 4, "vie aberrante (0,2 j) écartée")
check(f["ajuste"] and f["coef"]["c_mvt"] == 0.1 and f["dispersion"] < 0.01,
      "têtes, 4 vies : coût d'un mouvement ajusté (%s, dispersion %.3f)" % (f["coef"], f["dispersion"]))
mem()["vies"] = sauve_vies
mem()["apprendre"] = True

# 12. Type de pile reconnu à la tension ; alcalines : date tirée de la pente du %.
del appels[:]
sdb = APP["thermometre_salle_de_bain"]["batterie"]
st.attrs[sdb] = {"battery_voltage": 2.5}
minute()
check(mem()["appareils"]["thermometre_salle_de_bain"]["chimie"] == "nimh", "2,5 V : piles NiMH reconnues")
ext_batt = APP["thermometre_exterieur"]["batterie"]
g["piles_bouton"](var_name=g["PREFIXE_BOUTON"] + "thermometre_exterieur", value=iso(Clock.t))
st.values[ext_batt] = "100.0"
st.attrs[ext_batt] = {"battery_voltage": 3.1}
minute(11 * 60)
check(mem()["appareils"]["thermometre_exterieur"]["chimie"] is None, "pile posée depuis 11 h : type pas encore décidé")
minute(60)
e = mem()["appareils"]["thermometre_exterieur"]
check(e["chimie"] == "alcaline" and "3.1 V" in e["chimie_info"], "3,1 V 12 h après la pose : piles alcalines reconnues")
check(any(["alcalines reconnues" in a[2].get("message", "") for a in appels if a[1] == "create"]) and not telephone(),
      "notification dans HA (pas au téléphone)")
check(pub()["appareils"]["thermometre_exterieur"].get("methode") is None, "pente pas encore mesurable : pas de date inventée")
for jour in range(1, 9):
    Clock.t += real_dt.timedelta(days=1)
    st.values[ext_batt] = str(100.0 - 1.5 * jour)
    message("thermometre_exterieur", ext)
    minute()
r = pub()["appareils"]["thermometre_exterieur"]
check(r["methode"] == "pente" and abs(r["baisse_par_jour"] - 1.5) < 0.05,
      "pente du %% mesurée : %s points par jour" % r.get("baisse_par_jour"))
attendu = (88.0 - 10.0) / 1.5
check(abs(r["jours_restants"] - attendu) < 1.0 and r["fin_estimee"], "fin estimée à 10 %% : dans %.0f jours (%s)" % (r["jours_restants"], r["fin_estimee_affichage"]))
check(r.get("date_conseillee") and r["date_conseillee"] < r["fin_estimee"], "changement conseillé avant la fin estimée (%s)" % r.get("a_changer_le"))
check(pub()["familles"].get("exterieur_alcaline", {}).get("chimie") == "alcaline", "famille « extérieur - alcalines » apprise à part")
mem()["appareils"]["thermometre_exterieur"]["niveau"] = 11.0
st.values[ext_batt] = "11.0"
minute()
vie_avant = len(mem()["vies"])
st.values[ext] = "unavailable"
minute(25 * 60)
vie = mem()["vies"][-1]
check(len(mem()["vies"]) == vie_avant + 1 and vie["chimie"] == "alcaline" and vie["niveau_fin"] == 11.0,
      "vie d'alcalines enregistrée avec son niveau de fin (11 %)")
check(pub()["familles"]["exterieur_alcaline"]["fin_alcaline"] == 11.0, "niveau de fin des alcalines appris (11 %)")
check(pub()["familles"]["exterieur"]["vies"] == 0, "les NiMH de l'extérieur n'apprennent pas des alcalines")
st.values[ext] = "14.0"
message("thermometre_exterieur", ext)
minute()

# 13. Reprise d'une mémoire de l'ancien calcul (bandes, k_signal) : rien de perdu, familles recalculées.
nb_vies = len(mem()["vies"])
mem()["familles"] = {"tete": {"nom": "Têtes (AA)", "vies": 2, "coef": {"c_msg": 0.005, "c_mvt": 0.05, "k_signal": 2.0},
                              "capacite": 49.2, "fiabilite": "mesurée", "dispersion": 0.03, "ajuste": False, "durees_jours": [47.3, 44.0]}}
mem().pop("modele", None)
for cle in ["tete_piece_de_vie_1", "thermometre_cuisine"]:
    for champ in ["signal_jours", "signal_somme", "deficit_jours", "cumul_maj", "chimie", "chimie_info", "tension"]:
        mem()["appareils"][cle].pop(champ, None)
pose_salon = mem()["appareils"]["tete_piece_de_vie_1"]["pose"]
g["chauffage_piles_test"]()
check(mem().get("modele") == 3 and "a_signal" in pub()["familles"]["tete"]["coef"], "ancien calcul : familles recalculées")
check(len(mem()["vies"]) == nb_vies and mem()["appareils"]["tete_piece_de_vie_1"]["pose"] == pose_salon, "aucune vie ni pose perdue")
minute(2)
check(mem()["appareils"]["tete_piece_de_vie_1"]["signal_jours"] > 0, "cumul du signal repris")

# 14. Robustesse : entités absentes, valeurs illisibles.
for entite in APP["thermometre_cuisine"]["entites"]:
    del st.values[entite]
st.values[APP["thermometre_piece_de_vie"]["batterie"]] = "??"
minute(2)
check(pub()["version"] == 2, "entités absentes ou illisibles : pas de plantage")
check(all([a[0] in ["persistent_notification", "notify"] for a in appels]), "aucun autre service appelé")

# 15. Tableau de bord : les cartes markdown sont rendues en mode strict, une clé absente les met en erreur.
#     Toutes les clés lues par les cartes doivent exister pour chaque appareil et chaque famille, même inconnues.
g["chauffage_piles_test"]()
CLES_APPAREIL = ["libelle", "texte", "pose_affichage", "age_jours", "usure_pct", "niveau", "chimie", "tension",
                 "fin_estimee_affichage", "methode", "signal", "rssi", "lqi", "facteur_signal", "messages_par_jour",
                 "famille", "mouvements", "coupures_7j"]
CLES_FAMILLE = ["nom", "famille", "vies", "durees_jours", "capacite", "fiabilite", "ajuste", "constant", "coef", "signal",
                "rssi_vies", "chimie", "fin_alcaline"]
manquantes = []
for cle, r in pub()["appareils"].items():
    for champ in CLES_APPAREIL:
        if champ not in r:
            manquantes.append(cle + "." + champ)
for cle, f in pub()["familles"].items():
    for champ in CLES_FAMILLE:
        if champ not in f:
            manquantes.append(cle + "." + champ)
check(not manquantes, "tableau de bord : toutes les clés lues par les cartes sont publiées " + str(manquantes[:5]))

# 16. Appareils dérivés de la fiche : boutons générés, capteurs de signal facultatifs, option désactivée.
import copy
declenches = [a for a in g["DECLENCHEURS_VUS"] if "input_button.piles_annuler" in str(a)]
check(len(declenches) == 1 and "input_button.piles_tete_cuisine_1" in str(declenches[0])
      and g["PREFIXE_BOUTON"] + "thermometre_exterieur" in str(declenches[0]), "déclencheurs : un bouton par appareil de la fiche + annuler")
fiche_sans_signal = copy.deepcopy(FICHE_BRUTE)
for p in fiche_sans_signal["pieces"].values():
    for k in ["sonde_batterie", "sonde_rssi", "sonde_lqi"]:
        p.pop(k, None)
    for t in p["tetes"]:
        for k in ["rssi", "lqi", "defaut"]:
            t.pop(k, None)
for k in ["batterie", "rssi", "lqi"]:
    fiche_sans_signal["exterieur"].pop(k, None)
st2, g2 = charger_module(fiche_sans_signal)
app2 = g2["APPAREILS"]
check(len(app2) == 12 and app2["tete_cuisine_1"]["rssi"] is None and app2["thermometre_cuisine"]["batterie"] is None
      and app2["tete_cuisine_1"]["defaut"] is None, "capteurs de batterie, de signal et de défaut facultatifs (None)")
for cle2, c2 in app2.items():
    for entite in c2["entites"]:
        st2.values[entite] = "20.0"
        st2.reported[entite] = Clock.t
    if c2["famille"] == "tete":
        st2.values[c2["principale"]] = "heat"
g2["piles_demarrage"]()
for _ in range(20):
    Clock.t += real_dt.timedelta(minutes=1)
    g2["piles_minute"]()
r2 = st2.attrs[g2["PILES"]]["appareils"]["thermometre_cuisine"]
check(r2["facteur_signal"] == 1.0 and not st2.attrs[g2["PILES"]]["signal_mesure"],
      "signal absent de la fiche : facteur de signal neutre (aucun effet inventé)")
del appels[:]
fiche_sans_notif = copy.deepcopy(FICHE_BRUTE)
fiche_sans_notif["notifications"] = {"services": []}
st3, g3 = charger_module(fiche_sans_notif)
g3["notifier"]("Titre", "Message", True)
check(not telephone() and any(a[0] == "persistent_notification" for a in appels),
      "aucun service de notification : seule la notification persistante de HA")
del appels[:]
g["notifier"]("Titre", "Message", True)
check(len(telephone()) == 1 and telephone()[0][1] == "mobile_app_test", "notification envoyée au service de la fiche")
fiche_off = copy.deepcopy(FICHE_BRUTE)
fiche_off["options"]["piles"] = False
st4, g4 = charger_module(fiche_off)
check(st4.values[g4["PILES"]] == "desactive" and st4.attrs[g4["PILES"]]["raison"], "options.piles faux : module publié « desactive »")
del appels[:]
g4["piles_demarrage"]()
g4["piles_minute"]()
g4["piles_bouton"](var_name="input_button.piles_tete_cuisine_1", value=iso(Clock.t))
g4["chauffage_piles_test"]()
check(st4.values[g4["PILES"]] == "desactive" and not appels and not st4.attrs.get(g4["MEMOIRE"], {}).get("appareils"),
      "option désactivée : aucune lecture, aucune mémoire, aucun appel")
check(g4["DECLENCHEURS_VUS"] and "input_button.piles_annuler" not in str(g4["DECLENCHEURS_VUS"]),
      "option désactivée : aucun déclencheur sur les boutons de piles")
fiche_defaut = copy.deepcopy(FICHE_BRUTE)
del fiche_defaut["options"]["piles"]
st5, g5 = charger_module(fiche_defaut)
check(st5.values[g5["PILES"]] == "desactive", "option piles absente de la fiche : désactivée par défaut")
fiche_ko = copy.deepcopy(FICHE_BRUTE)
fiche_ko["emetteur"] = "chaudiere"
st6, g6 = charger_module(fiche_ko)
g6["piles_demarrage"]()
check(g6["ERREURS_FICHE"] and not g6["APPAREILS"] and st6.values.get(g6["PILES"]) in [None, "ok"],
      "fiche invalide : aucun appareil, rien n'est publié")

print("RÉSULTAT :", "TOUT OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
