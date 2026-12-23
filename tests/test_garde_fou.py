"""Banc d'essai du garde-fou de consommation (alertes seulement, aucune commande)."""
import datetime as real_dt
import copy
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "garde_fou.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    FICHE_RADIATEURS = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=2))


class Clock:
    t = real_dt.datetime(2054, 10, 12, 6, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class State:
    def __init__(self):
        self.values, self.attrs = {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        return self.values.get(e)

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
    """Exécute garde_fou.py avec la fiche donnée ; renvoie (état simulé, espace de noms du module)."""
    etat = State()
    espace = {"state": etat, "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "datetime": FakeDatetime, "timedelta": real_dt.timedelta,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("garde_fou", espace)
    return etat, espace


st, g = charger_module(FICHE_BRUTE)

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def T(h, m=0, jour=12):
    return real_dt.datetime(2054, 10, jour, h, m, tzinfo=TZ)


def zone(t, cible, chauffe=False, vanne=False, etat="CIBLE_ATTEINTE", mode="ECO", demandee=None, relance=None):
    return {"temperature": t, "cible_optimisee": cible, "cible_demandee": demandee if demandee is not None else cible,
            "chauffe": chauffe, "vanne_ouverte": vanne, "etat": etat, "mode_demande": mode, "prochaine_relance": relance}


def regulateur(zones, mode="REEL"):
    st.attrs[g["REGULATEUR"]] = {"mode": mode, "zones": zones}


def relais(etat, t):
    precedent = st.values.get(g["RELAIS"])
    st.values[g["RELAIS"]] = etat
    Clock.t = t
    g["garde_fou_relais"](value=etat, old_value=precedent)


def passage(t):
    Clock.t = t
    g["garde_fou_periodique"]()


def envois():
    return [c for c in appels if c[0] == "notify"]


memoire = lambda: st.attrs[g["MEMOIRE"]]

# --- Comptage de la marche
st.values[g["RELAIS"]] = "off"
Clock.t = T(6)
g["garde_fou_demarrage"]()
regulateur({"piece_de_vie": zone(18.0, 20.5, chauffe=True, vanne=True, etat="PRECHAUFFE", mode="ECO")})
relais("on", T(6, 0))
for minute in range(5, 65, 5):
    passage(T(6, minute) if minute < 60 else T(7, 0))
relais("off", T(7, 0))
print("marche : %s min, %s démarrage(s)" % (memoire()["marche_min_jour"], memoire()["demarrages_jour"]))
check(abs(memoire()["marche_min_jour"] - 60) < 0.5, "60 min de marche comptées")
check(memoire()["demarrages_jour"] == 1, "1 démarrage compté")
check(not envois(), "chauffe normale : aucune alerte")

# --- Marche continue au-delà de 6 h : une seule alerte
relais("on", T(8))
for quart in range(1, 30):
    passage(T(8) + real_dt.timedelta(minutes=15 * quart))
continus = [c for c in envois() if "continue" in c[2]["title"]]
check(len(continus) == 1 and "6 h" in continus[0][2]["message"], "marche continue de 6 h : une alerte, une seule")
relais("off", T(15, 30))

# --- Chauffe d'une zone déjà à sa cible (erreur de logique) : après 15 min
del appels[:]
relais("on", T(16))
regulateur({"cuisine": zone(20.6, 20.5, chauffe=True, vanne=True, mode="CONFORT")})
passage(T(16, 5))
passage(T(16, 15))
check(not [c for c in envois() if "inutile" in c[2]["title"]], "à la cible depuis 10 min : pas encore d'alerte")
passage(T(16, 25))
check(len([c for c in envois() if "inutile" in c[2]["title"]]) == 1, "chauffe à la cible depuis 20 min : alerte")
relais("off", T(16, 30))

# --- Dépassement : seulement après une chauffe (le soleil n'est pas du gaz)
del appels[:]
regulateur({"salle_de_bain": zone(22.0, 20.5, mode="CONFORT")})
passage(T(17))
check(not envois(), "pièce à 22 °C par le soleil (pas de chauffe récente) : aucune alerte")
regulateur({"cuisine": zone(21.8, 20.5, mode="CONFORT")})
passage(T(17, 5))
check(len([c for c in envois() if "Dépassement" in c[2]["title"]]) == 1, "cuisine à +1,3 °C après sa chauffe de 16 h : alerte dépassement")
# Fin d'un Confort juste après une chauffe : la consigne tombe à 10 °C (hors-gel), la pièce
# est à 20,3 °C. Ce n'est pas un dépassement (fausse alerte évitée).
del appels[:]
relais("on", T(17, 10))
regulateur({"salle_de_bain": zone(20.2, 20.5, chauffe=True, vanne=True, mode="CONFORT")})
passage(T(17, 15))
relais("off", T(17, 20))
regulateur({"salle_de_bain": zone(20.3, 10.0, etat="HORS_GEL", mode="AUCUN")})
passage(T(17, 25))
check(not [c for c in envois() if "Dépassement" in c[2]["title"]], "consigne passée de 20,5 à 10 °C après la chauffe : pas de dépassement")
regulateur({"salle_de_bain": zone(21.7, 10.0, etat="HORS_GEL", mode="AUCUN")})
passage(T(17, 30))
check(len([c for c in envois() if "Dépassement" in c[2]["title"]]) == 1, "21,7 °C : dépassement de la cible de la chauffe (20,5) : alerte")

# --- Préchauffe atteinte trop tôt par la chaudière
del appels[:]
relance = {"mode": "CONFORT", "cible": 20.5, "debut_evenement": T(21).isoformat()}
relais("on", T(18))
regulateur({"chambre_1": zone(19.5, 20.5, chauffe=True, vanne=True, etat="PRECHAUFFE", relance=relance)})
passage(T(18, 5))
relais("off", T(18, 50))
regulateur({"chambre_1": zone(20.5, 20.5, etat="PRECHAUFFE_ATTEINTE", relance=relance)})
passage(T(18, 55))
avances = [c for c in envois() if "trop tôt" in c[2]["title"]]
print("   ", avances[0][2]["message"] if avances else "aucune")
check(len(avances) == 1 and "125 min" in avances[0][2]["message"], "cible atteinte 2 h 05 avant le Confort de 21:00 : alerte")
passage(T(19))
check(len([c for c in envois() if "trop tôt" in c[2]["title"]]) == 1, "pas de répétition pour le même événement")

# --- Simulation : rien n'est compté comme gaspillage
del appels[:]
regulateur({"cuisine": zone(22.0, 18.0, chauffe=True, vanne=True)}, mode="SIMULATION_AUCUNE_COMMANDE")
passage(T(19, 30))
check(not envois(), "simulation : aucune alerte de chauffe")

# --- Suivi Claude arrêté
del appels[:]
# Le suivi ne tourne qu'une fois par jour : alerte à 25 h de silence.
st.attrs[g["SUIVI_CLAUDE"]] = {"derniere_execution": T(18, 0, jour=11).isoformat()}
passage(T(18, 30, jour=12) + real_dt.timedelta(minutes=20))
check(not [c for c in envois() if "Suivi" in c[2]["title"]], "suivi Claude vu il y a 24 h 50 : pas d'alerte")
passage(T(19, 10))
check(len([c for c in envois() if "Suivi" in c[2]["title"]]) == 1, "suivi Claude muet depuis 25 h 10 : alerte avec la commande de relance")
del appels[:]
st.values[g["SUIVI_CLAUDE"]] = "termine"
st.attrs[g["SUIVI_CLAUDE"]] = {"derniere_execution": T(13).isoformat()}
passage(T(19, 15))
check(not [c for c in envois() if "Suivi" in c[2]["title"]], "suivi terminé normalement (après la date de fin) : pas d'alerte de silence")
st.values[g["SUIVI_CLAUDE"]] = None
st.attrs[g["SUIVI_CLAUDE"]] = {"derniere_execution": T(18, 0, jour=11).isoformat()}

# --- Résumé de 20 h : seulement si le suivi Claude ne l'envoie pas
del appels[:]
Clock.t = T(20)
g["garde_fou_resume"]()
resume = [c for c in envois() if "résumé" in c[2]["title"]]
print("   ", resume[0][2]["message"] if resume else "aucun")
check(len(resume) == 1 and "démarrage" in resume[0][2]["message"], "suivi Claude arrêté : le garde-fou envoie le résumé")
check(abs(memoire()["marche_min_jour"] - (60 + 450 + 30 + 10 + 50)) < 1, "marche du jour exacte (1 h + 7 h 30 + 30 min + 10 min + 50 min), passages espacés de 15 min compris")
del appels[:]
st.attrs[g["SUIVI_CLAUDE"]] = {"derniere_execution": T(19, 50).isoformat()}
g["garde_fou_resume"]()
check(not envois(), "suivi Claude actif : pas de doublon de résumé")

# --- Changement de jour : historique
Clock.t = T(0, 5, jour=13)
g["garde_fou_periodique"]()
check(memoire()["historique"][-1]["jour"] == "2054-10-12" and memoire()["marche_min_jour"] == 0.0, "minuit : journée archivée, compteur remis à zéro")
check(all(c[0] in ("notify", "persistent_notification") for c in appels), "aucune commande envoyée (alertes seulement)")

# --- Oscillation du relais : 5 démarrages en 2 h
del appels[:]
regulateur({"piece_de_vie": zone(20.0, 20.5, chauffe=True, vanne=True, mode="CONFORT")})
for h, m in [(8, 0), (8, 20), (8, 40), (9, 0)]:
    relais("on", T(h, m, jour=13))
    relais("off", T(h, m + 10, jour=13))
passage(T(9, 15, jour=13))
oscillations = lambda: [c for c in envois() if "répétés" in c[2]["title"]]
check(not oscillations(), "4 démarrages en 1 h 10 : pas d'alerte")
relais("on", T(9, 20, jour=13))
passage(T(9, 25, jour=13))
check(len(oscillations()) == 1, "5e démarrage en 1 h 20 : alerte « marche/arrêt répétés »")
passage(T(9, 30, jour=13))
check(len(oscillations()) == 1, "pas de répétition de l'alerte")
relais("off", T(9, 35, jour=13))
passage(T(12, 0, jour=13))
check(memoire()["demarrages_recents"] == [], "démarrages de plus de 2 h oubliés")
memoire()["demarrages_jour"] = 21
passage(T(12, 5, jour=13))
check(len([c for c in envois() if "nombreux" in c[2]["title"]]) == 1, "plus de 20 démarrages dans la journée : alerte")

# --- Vanne ouverte/fermée 6 fois en 2 h (piles des têtes)
del appels[:]
journal = []
for minute in range(0, 50, 10):
    journal.append({"heure": T(14, minute, jour=13).isoformat(), "zone": "chambre_1",
                    "evenement": "VANNE_OUVERTURE" if minute % 20 == 0 else "VANNE_FERMETURE", "detail": ""})
journal.append({"heure": T(14, 5, jour=13).isoformat(), "zone": "cuisine", "evenement": "VANNE_OUVERTURE", "detail": ""})
journal.append({"heure": T(14, 6, jour=13).isoformat(), "zone": "chambre_1", "evenement": "CIBLE_ATTEINTE", "detail": ""})
st.attrs[g["REGULATEUR_MEMOIRE"]] = {"journal": journal}
passage(T(14, 55, jour=13))
tetes = lambda: [c for c in envois() if "Têtes" in c[2]["title"]]
check(not tetes(), "5 commutations en 1 h : pas d'alerte")
journal.append({"heure": T(14, 50, jour=13).isoformat(), "zone": "chambre_1", "evenement": "VANNE_FERMETURE", "detail": ""})
passage(T(15, 0, jour=13))
check(len(tetes()) == 1 and "chambre 1" in tetes()[0][2]["message"] and "chambre_1" not in tetes()[0][2]["message"],
      "6e commutation : alerte pour la chambre 1 seulement, par son nom d'usage")
passage(T(15, 5, jour=13))
check(len(tetes()) == 1, "une seule alerte par zone et par jour")

# --- Verrou et pause de la sécurité signalés
del appels[:]
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "zones": {}, "verrou_chauffe": True, "defauts_chauffe": 3,
                             "pause_chauffe_depuis": T(11, 0, jour=11).isoformat()}
passage(T(16, 0, jour=13))
verrous = [c for c in envois() if "bloqu" in c[2]["title"]]
check(len(verrous) == 1 and "OFF puis ON" in verrous[0][2]["message"] and "3 échecs" in verrous[0][2]["message"],
      "verrou : alerte « chauffage général OFF puis ON pour réarmer »")
passage(T(16, 5, jour=13))
check(len([c for c in envois() if "bloqu" in c[2]["title"]]) == 1, "verrou : une seule alerte")
del appels[:]
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "zones": {}, "verrou_chauffe": False, "defauts_chauffe": 1,
                             "pause_chauffe_depuis": T(17, 30, jour=13).isoformat()}
passage(T(17, 50, jour=13))
check(len([c for c in envois() if "ause de sécurité" in c[2]["message"]]) == 1, "pause de moins d'une heure : alerte")
del appels[:]
st.attrs[g["REGULATEUR"]] = {"mode": "REEL", "zones": {}, "verrou_chauffe": False, "defauts_chauffe": 1,
                             "pause_chauffe_depuis": T(8, 0, jour=13).isoformat()}
passage(T(18, 50, jour=13))
check(not [c for c in envois() if "sécurité" in c[2]["message"]], "pause finie, pas de verrou : rien")

# ============================================================
# BRANCHEMENT SUR LA FICHE
# ============================================================
print("\nFICHE : RELAIS, NOTIFICATIONS, CONSTANTES, FICHE INVALIDE")
check(g["RELAIS"] == "switch.test_chaudiere", "relais lu dans la fiche")
check(g["MARCHE_CONTINUE_ALERTE_H"] == 6.0 and g["OSCILLATION_DEMARRAGES"] == 5 and g["DEMARRAGES_JOUR_ALERTE"] == 20,
      "plancher : seuils d'origine")
check(memoire().get("empreinte_fiche") == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "la mémoire publiée porte l'empreinte de la fiche")
del appels[:]
g["alerter"](g["memoire_lue"](), "essai_fiche", "Titre", "Message", T(10))
check([c[1] for c in envois()] == ["mobile_app_test"], "notification envoyée au service de la fiche")


# Aucun service de notification dans la fiche : la notification persistante reste, aucun envoi « notify »
brut_sans = copy.deepcopy(FICHE_BRUTE)
brut_sans["notifications"] = {"services": []}
st_ns, g_ns = charger_module(brut_sans)
del appels[:]
g_ns["alerter"](g_ns["memoire_lue"](), "essai", "Titre", "Message", T(10))
check(len([c for c in appels if c[0] == "persistent_notification"]) == 1 and not envois(),
      "liste de services vide : notification persistante seule, aucun appel « notify »")

# Plusieurs services : un envoi par service
brut_deux = copy.deepcopy(FICHE_BRUTE)
brut_deux["notifications"] = {"services": ["notify.mobile_app_un", "notify.mobile_app_deux"]}
st_2, g_2 = charger_module(brut_deux)
del appels[:]
g_2["alerter"](g_2["memoire_lue"](), "essai", "Titre", "Message", T(10))
check(sorted([c[1] for c in envois()]) == ["mobile_app_deux", "mobile_app_un"], "deux services : une notification chacun")

# Émetteur radiateurs : seuils propres
st_r, g_r = charger_module(FICHE_RADIATEURS)
check(g_r["MARCHE_CONTINUE_ALERTE_H"] == 4.0 and g_r["OSCILLATION_DEMARRAGES"] == 8 and g_r["DEMARRAGES_JOUR_ALERTE"] == 40,
      "radiateurs : seuils de l'émetteur")
check(g_r["libelle_piece"]("sejour") != "" and g_r["libelle_piece"]("inconnue") == "inconnue", "nom d'usage : pièce de la fiche, sinon la clé")

# Fiche invalide : aucune écriture, aucune notification
st_i, g_i = charger_module(None)
del appels[:]
g_i["garde_fou_demarrage"]()
g_i["garde_fou_periodique"]()
g_i["garde_fou_relais"](value="on", old_value="off")
g_i["garde_fou_resume"]()
check(bool(g_i["ERREURS_FICHE"]) and not appels and st_i.attrs[g_i["MEMOIRE"]] == {}, "fiche invalide : aucune alerte, rien d'écrit")


# --- Chaudière autonome (commande « aucune ») : marche lue sur le capteur de marche, ou contrôles de marche sans objet
print("\nCHAUDIÈRE AUTONOME")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_consigne_autonome.yaml"), encoding="utf-8") as f:
    FICHE_AUTONOME = yaml.safe_load(f)
titres = lambda: [c[2].get("title") for c in appels if c[0] == "persistent_notification"]

st_m, g_m = charger_module(copy.deepcopy(FICHE_AUTONOME))
check(g_m["COMMANDE"] == "aucune" and g_m["SOURCE_MARCHE"] == "binary_sensor.test_chaudiere_marche" and not g_m["SANS_OBJET"],
      "aucune avec capteur de marche : la marche est lue sur le capteur")
del appels[:]
st_m.values[g_m["SOURCE_MARCHE"]] = "off"
Clock.t = T(6)
g_m["garde_fou_demarrage"]()
st_m.values[g_m["SOURCE_MARCHE"]] = "on"
Clock.t = T(6)
g_m["garde_fou_relais"](value="on", old_value="off")
for minute in range(5, 5 * 12 * 5, 5):          # 5 h de marche continue
    Clock.t = T(6) + real_dt.timedelta(minutes=minute)
    st_m.attrs[g_m["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True, "zones": {}}
    g_m["garde_fou_periodique"]()
mem_m = st_m.attrs[g_m["MEMOIRE"]]
check("Chaudière : marche continue" in titres(), "capteur de marche allumé 4 h : alerte de marche continue")
check(mem_m.get("source_marche") == "marche" and mem_m.get("sans_objet") is False and mem_m.get("commande_chaudiere") == "aucune",
      "publication : source « marche », sans_objet faux")

brut_sans_marche = copy.deepcopy(FICHE_AUTONOME)
brut_sans_marche["chaudiere"].pop("marche")
st_n, g_n = charger_module(brut_sans_marche)
check(g_n["SANS_OBJET"] is True and g_n["SOURCE_MARCHE"] is None, "aucune sans capteur de marche : contrôles de marche sans objet")
del appels[:]
Clock.t = T(6)
g_n["garde_fou_demarrage"]()
g_n["garde_fou_relais"](value="on", old_value="off")
zones_n = {"sejour": {"temperature": 20.4, "cible_optimisee": 20.0, "cible_demandee": 20.0, "chauffe": True, "vanne_ouverte": True,
                      "etat": "CHAUFFE", "mode_demande": "CONFORT", "prochaine_relance": None}}
for minute in range(0, 6 * 60, 5):
    Clock.t = T(6) + real_dt.timedelta(minutes=minute)
    st_n.attrs[g_n["REGULATEUR"]] = {"mode": "REEL", "relais_souhaite": True, "zones": zones_n}
    g_n["garde_fou_periodique"]()
mem_n = st_n.attrs[g_n["MEMOIRE"]]
check(mem_n.get("sans_objet") is True and mem_n.get("source_marche") == "sans_objet", "publication : sans_objet vrai")
check(not mem_n.get("marche_min_jour") and mem_n.get("demarrages_jour", 0) == 0 and not mem_n.get("demarrages_recents"),
      "sans capteur : aucun temps de marche, aucun démarrage, aucune oscillation comptés")
check("Chaudière : marche continue" not in titres() and "Chaudière : marche/arrêt répétés" not in titres(),
      "sans capteur : aucune alerte de marche continue ni d'oscillation")
check(any(str(t).startswith("Chauffe inutile") for t in titres()), "contrôles par zone gardés : chauffe à la cible signalée (demande de chaleur)")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
