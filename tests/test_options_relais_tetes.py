"""Banc d'essai des options du lot 9 : confirmation des têtes « aucune » et minuterie interne du relais (ZHA).

Régulateur chargé avec la fiche radiateurs (tests/fiches/radiateurs_3_pieces.yaml), en pilotage réel, passages toutes
les 5 min. Les deux options sont désactivées par défaut et ne sont jamais essayées en service : ce banc fixe
l'appel exact du service, la cadence, les cas où rien ne doit partir et le traitement de l'échéance.
"""
import copy
import datetime as real_dt
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC_REG = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "regulateur.py")
SRC_DALLE = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "modele_dalle.py")
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    FICHE_RADIATEURS = yaml.safe_load(f)
TZ = real_dt.timezone(real_dt.timedelta(hours=1))
IEEE = "adresse_ieee_du_relais"
RELAIS = "switch.test_chaudiere"


class Clock:
    t = real_dt.datetime(2054, 12, 10, 8, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Val(str):
    last_updated = None


class State:
    def __init__(self):
        self.values, self.attrs, self.maj = {}, {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, default_attributes or {})

    def get(self, e):
        v = self.values.get(e)
        if v is None:
            return None
        val = Val(v)
        val.last_updated = self.maj.get(e, Clock.t)
        return val

    def getattr(self, e):
        return self.attrs.get(e, {})

    def set(self, e, v, new_attributes=None):
        self.values[e] = v
        if new_attributes is not None:
            self.attrs[e] = new_attributes


appels = []


class ServiceSimule:
    """Service pyscript : décorateur et objet d'appel. Les têtes acceptent les consignes ; `confirme` dit si elles
    rapportent hvac_action ; `refuse` : têtes qui perdent la commande (HA n'affiche pas la consigne)."""
    confirme = True
    refuse = []
    echec_zha = False

    def __init__(self, etat):
        self.etat = etat

    def __call__(self, f):
        return f

    def call(self, domaine, action, **kw):
        appels.append((domaine, action, kw))
        e = kw.get("entity_id")
        if domaine == "zha" and self.echec_zha:
            raise RuntimeError("appareil injoignable")
        if domaine == "switch":
            self.etat.values[e] = "on" if action == "turn_on" else "off"
        elif domaine == "climate" and action == "set_hvac_mode":
            self.etat.values[e] = kw["hvac_mode"]
        elif domaine == "climate" and action == "set_temperature" and e not in self.refuse:
            self.etat.attrs.setdefault(e, {})["temperature"] = kw["temperature"]
            if self.confirme:
                self.etat.attrs[e]["hvac_action"] = "heating" if kw["temperature"] >= 30 else "idle"


class Log:
    def info(self, fmt, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class Pyscript:
    """Remplace `pyscript.config` (dictionnaire de la configuration YAML de HA)."""

    def __init__(self, config):
        self.config = config


ok = True


def check(cond, msg):
    global ok
    print(("OK  " if cond else "ÉCHEC ") + msg)
    if not cond:
        ok = False


def T(h, m=0):
    return real_dt.datetime(2054, 12, 10, h, m, tzinfo=TZ)


def banc(options_tetes=None, minuterie=None, confirme=True):
    """Nouveau régulateur (état neuf) avec la fiche radiateurs : confirmation des têtes et minuterie au choix."""
    brute = copy.deepcopy(FICHE_RADIATEURS)
    brute["tetes"] = {"confirmation": options_tetes or "hvac_action"}
    if minuterie is not None:
        brute["chaudiere"]["minuterie_interne"] = minuterie
    etat = State()
    service = ServiceSimule(etat)
    service.confirme = confirme
    service.refuse = []
    espace = {"state": etat, "service": service, "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "__name__": "reg",
              "pyscript": Pyscript({"chauffage": brute})}
    espace = moteur_importable.charger_module("regulateur", espace)
    etat.values.update({
        "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
        "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
        "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
        "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "on",
        "input_boolean.chauffage_general": "on", RELAIS: "off"})
    etat.attrs["pyscript.chauffage_calendar_state"] = {"calendar_ok": True, "zones": {"Z1": {"events": [
        {"mode": "CONFORT", "start": T(0).isoformat(), "end": T(23).isoformat()}]}}}
    etat.attrs[espace["METEO"]] = {"temperature": 5.0}
    for nom in espace["ZONES"]:
        etat.values[espace["ZONES"][nom]["sonde"]] = "15.0"
        for tete in espace["ZONES"][nom]["tetes"]:
            etat.values[tete] = "heat"
            etat.attrs[tete] = {"temperature": 5.0, "hvac_action": "idle"}
    return espace, etat


def passe(espace, etat, instant):
    Clock.t = instant
    del appels[:]
    espace["executer_regulateur"]()
    return etat.attrs.get("pyscript.chauffage_regulateur", {})


def zha():
    return [a for a in appels if a[0] == "zha"]


def lancer_marche(espace, etat, debut=None):
    """Passages de 5 min jusqu'à la mise en marche du relais ; renvoie l'instant du passage de la mise en marche."""
    t = debut or T(8, 0)
    for _ in range(12):
        passe(espace, etat, t)
        if etat.values[RELAIS] == "on":
            return t
        t += real_dt.timedelta(minutes=5)
    return None


COMMANDE_ATTENDUE = {"ieee": IEEE, "endpoint_id": 1, "cluster_id": 6, "cluster_type": "in", "command": 66,
                     "command_type": "server", "params": {"on_off_control": 1, "on_time": 6000, "off_wait_time": 0}}

# ---------------------------------------------------------------------------------------------------------------
print("1. Minuterie interne : désactivée par défaut, aucun appel")
esp, et = banc()
check(esp["MINUTERIE_ACTIVE"] is False, "par défaut : minuterie inactive")
t_on = lancer_marche(esp, et)
check(t_on is not None, "témoin : la chauffe démarre (relais fermé)")
for i in range(1, 4):
    r = passe(esp, et, t_on + real_dt.timedelta(minutes=5 * i))
check(not zha(), "option désactivée : aucun appel zha, ni à la mise en marche ni ensuite")
check(r["minuterie_interne"]["active"] is False and r["minuterie_interne"]["echues"] == 0, "état publié : minuterie inactive")
esp, et = banc(minuterie={"actif": False, "minutes": 10, "ieee": IEEE})
t_on = lancer_marche(esp, et)
passe(esp, et, t_on + real_dt.timedelta(minutes=5))
check(not zha(), "actif: false avec une adresse renseignée : aucun appel")

# ---------------------------------------------------------------------------------------------------------------
print("2. Minuterie interne active : appel exact, cadence")
esp, et = banc(minuterie={"actif": True, "minutes": 10, "ieee": IEEE})
check(esp["MINUTERIE_ACTIVE"] is True and esp["MINUTERIE_DIXIEMES_S"] == 6000, "minutes x 600 = 6000 dixièmes de seconde")
t = T(8, 0)
vus_zha = 0
mise_en_marche = None
for _ in range(12):
    passe(esp, et, t)
    if et.values[RELAIS] == "on" and mise_en_marche is None:
        mise_en_marche = t
        ordre = [a[0] + "." + a[1] for a in appels if a[0] in ["switch", "zha"]]
        check(ordre == ["switch.turn_on", "zha.issue_zigbee_cluster_command"],
              "mise en marche : switch.turn_on puis aussitôt la commande ZHA (%s)" % ordre)
        check(zha()[0][2] == COMMANDE_ATTENDUE, "commande exacte : %s" % zha()[0][2])
        break
    check(not zha(), "relais voulu ouvert : aucun appel zha (%s)" % t.strftime("%H:%M"))
    t += real_dt.timedelta(minutes=5)
check(mise_en_marche is not None, "la chauffe démarre")
for i in range(1, 7):
    r = passe(esp, et, mise_en_marche + real_dt.timedelta(minutes=5 * i))
    check(len(zha()) == 1 and zha()[0][2] == COMMANDE_ATTENDUE and not [a for a in appels if a[0] == "switch"],
          "passage %d (relais fermé et voulu fermé) : un seul renvoi de la commande, pas de switch" % i)
check(r["minuterie_interne"]["active"] is True and r["minuterie_interne"]["minutes"] == 10
      and r["minuterie_interne"]["renouvelee"] is not None, "état publié : minuterie active, dernier renvoi")

# Relais voulu ouvert (plus de demande) : aucun renvoi.
for nom in esp["ZONES"]:
    et.values[esp["ZONES"][nom]["sonde"]] = "21.5"
arret = None
t2 = mise_en_marche + real_dt.timedelta(minutes=40)
for _ in range(8):
    passe(esp, et, t2)
    if et.values[RELAIS] == "off":
        arret = t2
        check(not zha(), "relais voulu ouvert : pas de renvoi à l'arrêt")
        break
    t2 += real_dt.timedelta(minutes=5)
check(arret is not None, "le relais s'ouvre quand la demande cesse")
passe(esp, et, arret + real_dt.timedelta(minutes=5))
check(not zha() and et.values[RELAIS] == "off", "relais ouvert et voulu ouvert : aucun appel")

# Échec de la commande : journalisé, compté, le passage suivant réessaie.
esp, et = banc(minuterie={"actif": True, "minutes": 10, "ieee": IEEE})
t_on = lancer_marche(esp, et)
ServiceSimule.echec_zha = True
r = passe(esp, et, t_on + real_dt.timedelta(minutes=5))
check(r["minuterie_interne"]["erreurs_de_suite"] == 1 and et.values[RELAIS] == "on", "commande refusée : erreur comptée, relais inchangé")
ServiceSimule.echec_zha = False
r = passe(esp, et, t_on + real_dt.timedelta(minutes=10))
check(r["minuterie_interne"]["erreurs_de_suite"] == 0 and len(zha()) == 1, "passage suivant : commande renvoyée, compteur remis à zéro")

# Pas de renvoi hors pilotage réel (simulation) : la commande n'est jamais envoyée.
esp, et = banc(minuterie={"actif": True, "minutes": 10, "ieee": IEEE})
et.values["input_boolean.chauffage_pilotage_reel"] = "off"
for i in range(6):
    passe(esp, et, T(8, 5 * i))
check(not zha() and not [a for a in appels if a[0] == "switch"], "simulation : aucune commande (ni relais ni minuterie)")

# ---------------------------------------------------------------------------------------------------------------
print("3. Minuterie échue : remise en marche, pas un défaut de chauffe")
esp, et = banc(minuterie={"actif": True, "minutes": 10, "ieee": IEEE})
t_on = lancer_marche(esp, et)
t_fin = t_on + real_dt.timedelta(minutes=5)
passe(esp, et, t_fin)
check(len(zha()) == 1, "dernier renvoi à %s" % t_fin.strftime("%H:%M"))
# Le relais s'ouvre seul 10 min après le dernier renvoi ; les passages ont été manqués ; le déclencheur d'état relance.
et.values[RELAIS] = "off"
r = passe(esp, et, t_fin + real_dt.timedelta(minutes=10, seconds=20))
journal = et.attrs[esp["MEMOIRE"]]["journal"]
check([e for e in journal if e["evenement"] == "MINUTERIE_ECHUE"] != [], "événement de journal MINUTERIE_ECHUE")
check(et.values[RELAIS] == "on" and [a[1] for a in appels if a[0] == "switch"] == ["turn_on"] and len(zha()) == 1,
      "remise en marche normale : switch.turn_on puis commande ZHA")
check(r["defauts_chauffe"] == 0 and not r["verrou_chauffe"] and not [e for e in journal if e["evenement"] in
      ["CHAUFFE_SANS_EFFET", "RELAIS_SANS_REPONSE", "RELAIS_FERME_HORS_PILOTAGE", "RELAIS_ARRET_SECURITE"]],
      "non compté comme défaut de chauffe (aucun événement de défaut, compteur à zéro)")
check(r["minuterie_interne"]["echues"] == 1, "échéance comptée dans l'état publié")
# Relais ouvert AVANT l'échéance (à la main, ou autre cause) : pas une échéance de minuterie.
esp, et = banc(minuterie={"actif": True, "minutes": 10, "ieee": IEEE})
t_on = lancer_marche(esp, et)
t_fin = t_on + real_dt.timedelta(minutes=5)
passe(esp, et, t_fin)
et.values[RELAIS] = "off"
passe(esp, et, t_fin + real_dt.timedelta(minutes=3))
journal = et.attrs[esp["MEMOIRE"]]["journal"]
check([e for e in journal if e["evenement"] == "MINUTERIE_ECHUE"] == [], "relais ouvert 3 min après le renvoi : pas d'échéance de minuterie")
# Option désactivée : jamais d'événement.
esp, et = banc()
t_on = lancer_marche(esp, et)
passe(esp, et, t_on + real_dt.timedelta(minutes=5))
et.values[RELAIS] = "off"
passe(esp, et, t_on + real_dt.timedelta(minutes=30))
check([e for e in et.attrs[esp["MEMOIRE"]]["journal"] if e["evenement"] == "MINUTERIE_ECHUE"] == [],
      "option désactivée : aucun événement MINUTERIE_ECHUE")

# MINUTERIE_ECHUE n'est dans aucune liste de défauts du modèle air + dalle (cycle appris, pas écarté).
src = open(SRC_DALLE, encoding="utf-8").read()
check("MINUTERIE_ECHUE" not in src.split("EVENEMENTS_DEFAUT =")[1].split("\n")[0], "modele_dalle : MINUTERIE_ECHUE hors de EVENEMENTS_DEFAUT")

# ---------------------------------------------------------------------------------------------------------------
print("4. Confirmation des têtes : « aucune »")
esp, et = banc()
check(esp["CONFIRMATION_TETES"] == "hvac_action", "défaut : hvac_action")
r = passe(esp, et, T(8, 0))
check(r["confirmation_tetes"] == "hvac_action" and not [e for e in et.attrs[esp["MEMOIRE"]]["journal"]
      if e["evenement"] == "CONFIRMATION_TETES_AUCUNE"], "hvac_action : valeur publiée, aucune alerte de sécurité réduite")
check(not [a for a in appels if a[0] == "persistent_notification" and a[2].get("notification_id") == "chauffage_confirmation_tetes"],
      "hvac_action : pas de notification « sécurité réduite »")

# Têtes qui ne rapportent rien (hvac_action toujours « idle »).
esp, et = banc(options_tetes="aucune", confirme=False)
check(esp["CONFIRMATION_TETES"] == "aucune", "fiche : confirmation aucune")
r = passe(esp, et, T(8, 0))
check(r["confirmation_tetes"] == "aucune", "état publié : confirmation_tetes = aucune")
alertes = [a for a in appels if a[0] == "persistent_notification" and a[2].get("notification_id") == "chauffage_confirmation_tetes"]
check(len(alertes) == 1 and "sécurité réduite" in alertes[0][2]["title"], "alerte « sécurité réduite » au premier passage")
ouverte = [a for a in appels if a[0] == "climate" and a[1] == "set_temperature" and a[2]["temperature"] == 30.0]
check(len(ouverte) >= 1, "têtes de la pièce commandées ouvertes (30 °C)")
r = passe(esp, et, T(8, 5))
check(not [a for a in appels if a[2].get("notification_id") == "chauffage_confirmation_tetes"], "l'alerte n'est pas répétée")
check(r["zones"]["sejour"]["tete_confirme_ouverture"] is True,
      "5 min après la commande, consigne relue = 30 : tête réputée ouverte, sans hvac_action")
t_marche = lancer_marche(esp, et, T(8, 10))
check(t_marche is not None and et.values[RELAIS] == "on", "relais fermé sur la base des têtes réputées ouvertes (sans hvac_action)")
n = len([e for e in et.attrs[esp["MEMOIRE"]]["journal"] if e["evenement"] == "CONFIRMATION_TETES_AUCUNE"])
check(n == 1, "journal : une seule trace de l'alerte")
# Avant TETE_CONFIRMATION_MIN : pas encore réputée ouverte.
esp, et = banc(options_tetes="aucune", confirme=False)
passe(esp, et, T(8, 0))
r = passe(esp, et, T(8, 2))
check(r["zones"]["sejour"]["tete_confirme_ouverture"] is False, "2 min après la commande (< 3 min) : pas encore réputée ouverte")
check(et.values[RELAIS] == "off", "relais pas fermé avant la confirmation")
# Consigne non relue : la tête n'est jamais réputée ouverte, la commande est renvoyée.
esp, et = banc(options_tetes="aucune", confirme=False)
esp["service"].refuse = ["climate.test_tete_sejour_1"]
passe(esp, et, T(8, 0))
r = passe(esp, et, T(8, 5))
check(r["zones"]["sejour"]["tete_confirme_ouverture"] is True, "la seconde tête du séjour (consigne relue) suffit à la zone")
check(esp["tete_reputee_ouverte"]("climate.test_tete_sejour_1") is False, "tête qui perd la commande : jamais réputée ouverte")
renvois = [a for a in appels if a[0] == "climate" and a[2].get("entity_id") == "climate.test_tete_sejour_1" and a[1] == "set_temperature"]
check(len(renvois) >= 1, "commande complète renvoyée à la tête dont la consigne n'est pas relue")
# Mêmes têtes avec confirmation hvac_action et têtes muettes : pas confirmées (comportement actuel inchangé).
esp, et = banc(confirme=False)
passe(esp, et, T(8, 0))
r = passe(esp, et, T(8, 5))
check(r["zones"]["sejour"]["tete_confirme_ouverture"] is False and et.values[RELAIS] == "off",
      "hvac_action et têtes muettes : jamais de relais (comportement actuel inchangé)")
# Fiche : retour à hvac_action efface l'alerte.
esp, et = banc(options_tetes="aucune", confirme=False)
passe(esp, et, T(8, 0))
check(et.attrs[esp["MEMOIRE"]].get("confirmation_aucune_signalee") is True, "alerte mémorisée")
esp["CONFIRMATION_TETES"] = "hvac_action"
passe(esp, et, T(8, 5))
check(et.attrs[esp["MEMOIRE"]].get("confirmation_aucune_signalee") is False
      and [a for a in appels if a[1] == "dismiss"], "retour à hvac_action : mémorisation et notification effacées")

print("RÉSULTAT :", "TOUT OK" if ok else "ÉCHECS")
raise SystemExit(0 if ok else 1)
