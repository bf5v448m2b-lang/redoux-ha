"""Banc de l'automate d'essai des têtes (essai_tetes.py, lot 8) : tête qui suit, muette, sans hvac_action, rôle consigne,
sonde déportée, refus en observation, état d'avant toujours rétabli (y compris sur abandon), jamais le relais."""
import asyncio
import copy
import importlib
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable
moteur_importable.moteur()
et = importlib.import_module("custom_components.chauffage_predictif.essai_tetes")
fv = importlib.import_module("custom_components.chauffage_predictif.flux_pur")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


RELAIS = "switch.test_chaudiere"


class Monde:
    """Monde simulé : horloge, états, têtes qui réagissent 20 s après une commande."""

    def __init__(self, comportement="suit", role="vanne", action_initiale="idle", avec_hvac=True, piece_t="21.0",
                 injoignable_apres=None, echec_commande=None):
        self.t = 0.0
        self.appels = []
        self.comportement = comportement
        self.avec_hvac = avec_hvac
        self.derniere = 0.0
        self.mode = "auto"
        self.consigne = 18.5
        self.action = action_initiale
        self.sonde = "19.0"
        self.choix = "off"
        self.piece_t = piece_t
        self.hook = None
        self.echec_commande = echec_commande
        self.injoignable = False

    def etat(self, entite):
        if entite == "sensor.test_piece":
            return (self.piece_t, {}) if self.piece_t is not None else None
        if entite == "climate.test_tete":
            if self.injoignable:
                return ("unavailable", {})
            attrs = {"temperature": self.consigne, "min_temp": 5, "max_temp": 35, "current_temperature": 18.0}
            if self.avec_hvac:
                attrs["hvac_action"] = self.action
            return (self.mode, attrs)
        if entite == "number.test_sonde":
            return (self.sonde, {"min": 0, "max": 50})
        if entite == "switch.test_choix":
            return (self.choix, {})
        return None

    async def appeler(self, domaine, service, donnees):
        self.appels.append((domaine, service, dict(donnees)))
        if self.echec_commande == (domaine, service):
            raise RuntimeError("refus")
        if service == "set_temperature":
            self.consigne = donnees["temperature"]
            self.derniere = self.t
        elif service == "set_hvac_mode":
            self.mode = donnees["hvac_mode"]
        elif service == "set_value":
            self.sonde = str(donnees["value"])
        elif service == "turn_on":
            self.choix = "on"
        elif service == "turn_off":
            self.choix = "off"

    async def dormir(self, s):
        await asyncio.sleep(0)       # point de suspension réel (annulation possible)
        self.t += s
        if self.hook:
            self.hook(self)
        if self.comportement == "muette" or self.t - self.derniere < 20:
            return
        if self.comportement == "ignore_sonde":
            ref = 22.0
        elif self.choix == "on":
            ref = float(self.sonde)
        else:
            ref = 20.0
        self.action = "heating" if self.consigne > ref else "idle"

    def maintenant(self):
        return self.t

    def horodatage(self):
        return "2054-01-01T00:00:00+00:00"


def tete(role="vanne", sonde_deportee=True, confirmation="hvac_action"):
    return {"entite": "climate.test_tete", "nom": "radiateur salon", "piece": "salon", "role": role,
            "sonde_piece": "sensor.test_piece", "sonde_deportee": "number.test_sonde" if sonde_deportee else None,
            "choix": "switch.test_choix" if sonde_deportee else None, "externe": None, "interne": None,
            "ouverture": 30.0, "fermeture": 5.0, "confirmation": confirmation}


def jouer(monde, t, actif=True):
    essai = et.Essai(monde, [t], actif)
    res = asyncio.run(essai.lancer())
    return res[t["entite"]], essai


def etat_initial(m):
    return (m.mode, m.consigne, m.sonde, m.choix)


print("--- Vanne : tête qui suit ---")
m = Monde()
avant = etat_initial(m)
r, essai = jouer(m, tete("vanne", False))
check(r["etat"] == "reussi", "tête qui suit : réussi (%s)" % r["raison"])
check(etat_initial(m) == avant, "état d'avant rétabli (mode, consigne)")
check(any(a[1] == "set_temperature" and a[2]["temperature"] == 30.0 for a in m.appels), "consigne d'ouverture envoyée")
check(any(a[1] == "set_temperature" and a[2]["temperature"] == 5.0 for a in m.appels), "consigne de fermeture envoyée")
check(all(a[2]["entity_id"] != RELAIS for a in m.appels), "jamais le relais de la chaudière")
check(all(a[2]["entity_id"] == "climate.test_tete" for a in m.appels), "seule la tête est commandée")
check("climate." not in r["raison"] and "test_tete" not in r["raison"], "raison sans identifiant")

print("--- Vanne : tête muette ---")
m = Monde("muette")
avant = etat_initial(m)
r, _ = jouer(m, tete("vanne", False))
check(r["etat"] == "echoue" and "ne s'est pas mise à chauffer" in r["raison"], "tête muette : échec expliqué (%s)" % r["raison"])
check(m.t >= et.ATTENTE_MAX_S, "attente de 3 minutes respectée")
check(etat_initial(m) == avant, "état d'avant rétabli après échec")

print("--- Vanne : tête sans hvac_action ---")
m = Monde(avec_hvac=False)
r, _ = jouer(m, tete("vanne", False))
check(r["etat"] == "echoue" and "ne dit pas si elle chauffe" in r["raison"], "sans hvac_action : échec expliqué")
check(etat_initial(m)[:2] == (m.mode, 18.5) and m.mode == "auto" and m.consigne == 18.5, "état d'avant rétabli")

print("--- Vanne : tête déjà en chauffe, tête injoignable, commande refusée ---")
m = Monde(action_initiale="heating")
r, _ = jouer(m, tete("vanne", False))
check(r["etat"] == "reussi", "tête qui chauffait déjà : mise au repos puis essai réussi")
m = Monde()
m.injoignable = True
r, _ = jouer(m, tete("vanne", False))
check(r["etat"] == "echoue" and "ne répond pas" in r["raison"] and not m.appels, "injoignable : échec sans commande")
m = Monde(echec_commande=("climate", "set_hvac_mode"))
r, _ = jouer(m, tete("vanne", False))
check(r["etat"] == "echoue" and "pas été acceptée" in r["raison"], "commande refusée : échec en clair")

print("--- Rôle consigne ---")
m = Monde()
avant = etat_initial(m)
r, _ = jouer(m, tete("consigne", False))
check(r["etat"] == "reussi", "consigne +2 / -2 : réussi (%s)" % r["raison"])
check(any(a[1] == "set_temperature" and a[2]["temperature"] == 23.0 for a in m.appels), "consigne +2 °C envoyée")
check(any(a[1] == "set_temperature" and a[2]["temperature"] == 19.0 for a in m.appels), "consigne -2 °C envoyée")
check(etat_initial(m) == avant, "état d'avant rétabli")
m = Monde(piece_t=None)
r, _ = jouer(m, tete("consigne", False))
check(r["etat"] == "echoue" and "illisible" in r["raison"] and not m.appels, "température de la pièce illisible : rien envoyé")
m = Monde("muette")
r, _ = jouer(m, tete("consigne", False))
check(r["etat"] == "echoue", "tête muette en rôle consigne : échec")

print("--- Sonde déportée ---")
m = Monde()
avant = etat_initial(m)
r, _ = jouer(m, tete("consigne", True))
check(r["etat"] == "reussi" and "sonde déportée est prise en compte" in r["raison"], "sonde déportée prise en compte (%s)" % r["raison"])
check(any(a[1] == "set_value" and a[2]["value"] == 18.0 for a in m.appels), "valeur 3 °C sous la pièce envoyée")
check(etat_initial(m) == avant, "sonde, choix de sonde, mode et consigne rétablis")
check(all(a[2]["entity_id"] != RELAIS for a in m.appels), "jamais le relais (sonde déportée)")
m = Monde("ignore_sonde")
avant = etat_initial(m)
r, _ = jouer(m, tete("consigne", True))
check(r["etat"] == "echoue" and "sonde déportée" in r["raison"], "tête qui ignore la sonde : échec expliqué")
check(etat_initial(m) == avant, "état d'avant rétabli après échec de la sonde")

print("--- Observation : refus ---")
m = Monde()
try:
    jouer(m, tete("vanne", False), actif=False)
    check(False, "refus en observation")
except et.RefusObservation:
    check(not m.appels, "observation : refusé, aucune commande")

print("--- Abandon : état d'avant rétabli ---")
m = Monde()
avant = etat_initial(m)
e1 = et.Essai(m, [tete("vanne", False), dict(tete("vanne", False), entite="climate.test_tete")], True)
m.hook = lambda monde: e1.abandonner() if monde.t >= 25 else None
res = asyncio.run(e1.lancer())
check(res == {} or all(v["etat"] for v in res.values()), "abandon : l'essai s'arrête")
check(etat_initial(m) == avant, "abandon en cours d'essai : état d'avant rétabli")

print("--- Annulation de la tâche : état d'avant rétabli ---")
m = Monde()
avant = etat_initial(m)


async def annuler():
    e = et.Essai(m, [tete("vanne", False)], True)
    tache = asyncio.ensure_future(e.lancer())
    await asyncio.sleep(0)
    for _ in range(200):
        await asyncio.sleep(0)
        if m.consigne == 30.0 and m.t >= 10:
            break
    check(m.consigne == 30.0 and not tache.done(), "annulation en pleine ouverture (tête commandée, essai en cours)")
    tache.cancel()
    try:
        await tache
    except asyncio.CancelledError:
        pass


m.t = 0
asyncio.run(annuler())
check(etat_initial(m) == avant, "tâche annulée : état d'avant rétabli (%s)" % (etat_initial(m),))

print("--- Fiche : liste des têtes, résultat global, rapport ---")
fiche = {"tetes": {"role": "vanne", "consigne_ouverture": 30, "consigne_fermeture": 5},
         "pieces": {"salon": {"nom": "salon", "sonde": "sensor.a", "tetes": [{"entite": "climate.a"}, "climate.b"]},
                    "chambre": {"nom": "chambre", "role_tetes": "consigne",
                                "tetes": [{"entite": "climate.c", "sonde_deportee": "number.c"}]}}}
ts = et.tetes_de_fiche(fiche)
check([t["entite"] for t in ts] == ["climate.a", "climate.b", "climate.c"], "trois têtes listées")
check(ts[0]["nom"] == "radiateur salon (tête 1)" and ts[2]["nom"] == "radiateur chambre", "noms sans identifiant")
check(ts[2]["role"] == "consigne" and ts[0]["role"] == "vanne", "rôle par pièce pris en compte")
ok1 = {"etat": "reussi", "raison": "bien."}
ko = {"etat": "echoue", "raison": "muette."}
check(et.tout_reussi(ts, {"climate.a": ok1, "climate.b": ok1, "climate.c": ok1}), "toutes réussies : vrai")
check(not et.tout_reussi(ts, {"climate.a": ok1, "climate.b": ok1}), "une tête non essayée : faux")
check(not et.tout_reussi(ts, {"climate.a": ok1, "climate.b": ko, "climate.c": ok1}), "une tête échouée : faux")
txt = et.rapport_texte(ts, {"climate.a": ok1, "climate.b": ko})
check("Réussi : radiateur salon (tête 1)" in txt and "Échoué : radiateur salon (tête 2)" in txt and "climate" not in txt,
      "rapport en clair sans identifiant")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
