"""Banc du modèle de configuration (config_modele.py) : aller-retour fiche <-> entrée, erreurs par champ, codes de zone."""
import copy
import datetime as real_dt
import glob
import importlib
import json
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
sys.path.insert(0, ICI)
import moteur_importable

cf = moteur_importable.chauffage_fiche()
moteur_importable.moteur()
cm = importlib.import_module("custom_components.chauffage_predictif.config_modele")

ok = True
nb = 0


def check(cond, msg):
    global ok, nb
    nb += 1
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def avec_defauts(brut):
    """Fiche attendue après l'aller-retour : celle d'origine plus les valeurs par défaut de la colle (tolérance d'arrivée 0,5 °C
    quand rien n'est saisi ; pièce de sécurité = pièce de vie quand aucune n'est choisie)."""
    attendu = copy.deepcopy(brut)
    reglages = dict(attendu.get("reglages") or {})
    if reglages.get("TOLERANCE_ARRIVEE") is None:
        reglages["TOLERANCE_ARRIVEE"] = 0.5
    attendu["reglages"] = reglages
    chaudiere = attendu.get("chaudiere")
    if isinstance(chaudiere, dict) and chaudiere.get("piece_securite") is None and attendu.get("pieces"):
        chaudiere["piece_securite"] = cm.piece_securite_par_defaut(attendu["pieces"])
    return attendu


FICHES = sorted(glob.glob(os.path.join(RACINE, "tests", "fiches", "*.yaml")))
check(len(FICHES) == 6, "6 fiches de test (dont exemple.yaml et dix_pieces.yaml) : %d" % len(FICHES))
check(cm.VERSION_FICHE == cf.VERSION_FICHE, "version de fiche identique à celle du moteur")

# --- Aller-retour exact sur les 5 fiches ---------------------------------------------------------------------------
for chemin in FICHES:
    nom = os.path.basename(chemin)
    brut = lire(chemin)
    copie = copy.deepcopy(brut)
    data, options, sous = cm.fiche_vers_entree(brut)
    check(brut == copie, "%s : la fiche brute n'est pas modifiée" % nom)
    json.dumps([data, options, sous])
    check(True, "%s : entrée sérialisable en JSON" % nom)
    retour = cm.entree_vers_fiche(data, options, sous)
    attendu = avec_defauts(brut)
    check(retour == attendu, "%s : fiche brute identique après l'aller-retour (aux valeurs par défaut de la colle près)" % nom)
    f1, e1 = cf.charger(attendu)
    f2, e2 = cf.charger(retour)
    check(e1 == [] and e2 == [], "%s : fiche valide avant et après" % nom)
    check(f1 == f2 and cf.empreinte(f1) == cf.empreinte(f2), "%s : fiche chargée et empreinte identiques" % nom)
    if brut.get("reglages", {}).get("TOLERANCE_ARRIVEE") is None:
        check(f2["reglages"]["TOLERANCE_ARRIVEE"] == 0.5, "%s : tolérance d'arrivée 0,5 °C quand rien n'est saisi" % nom)
    else:
        check(f2["reglages"]["TOLERANCE_ARRIVEE"] == brut["reglages"]["TOLERANCE_ARRIVEE"],
              "%s : tolérance d'arrivée saisie conservée" % nom)
    check(list(f1["pieces"]) == list(f2["pieces"]), "%s : ordre des pièces conservé" % nom)
    check(cm.anomalies(sous) == [], "%s : aucune anomalie pièces/zones" % nom)
    pieces = [s for s in sous if s["subentry_type"] == "piece"]
    zones = [s for s in sous if s["subentry_type"] == "zone"]
    check(len(pieces) == len(brut["pieces"]) and len(zones) == len(brut["calendrier"]["zones"]),
          "%s : une sous-entrée par pièce et par zone" % nom)
    check("zones" not in options["calendrier"] and "pieces" not in options, "%s : pièces et zones hors des options" % nom)
    check(all("calendrier" not in p["data"] and p["data"]["cle"] for p in pieces), "%s : pièce sans calendrier, avec sa clé" % nom)
    check(data == {"version_schema": 1}, "%s : data de l'entrée" % nom)
    # Clés d'options étrangères (mode de marche…) ignorées ; sous-entrées sous forme de mapping ; objets HA.
    options2 = dict(options)
    options2["mode"] = "observation"
    mapping = {}
    for i, s in enumerate(sous):
        mapping["id%d" % i] = s
    check(cm.entree_vers_fiche(data, options2, mapping) == attendu, "%s : options étrangères ignorées, mapping accepté" % nom)

    class Sub:
        def __init__(self, s):
            self.subentry_type, self.data, self.title, self.unique_id = s["subentry_type"], s["data"], s["title"], s["unique_id"]
    check(cm.entree_vers_fiche(data, options, [Sub(s) for s in sous]) == attendu, "%s : objets de sous-entrée acceptés" % nom)

# --- Cohérence pièces/zones ----------------------------------------------------------------------------------------
brut = lire(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"))
data, options, sous = cm.fiche_vers_entree(brut)
zones = [s for s in sous if s["subentry_type"] == "zone"]
pieces = [s for s in sous if s["subentry_type"] == "piece"]
types = lambda l: sorted(a["type"] for a in l)
s2 = [s for s in sous if not (s["subentry_type"] == "zone" and s["data"]["code"] == zones[0]["data"]["code"])]
check("piece_sans_zone" in types(cm.anomalies(s2)), "zone supprimée : pièces sans zone détectées")
s3 = copy.deepcopy(sous)
for s in s3:
    if s["subentry_type"] == "zone":
        s["data"]["pieces"] = []
check("zone_sans_piece" in types(cm.anomalies(s3)), "zone vide détectée")
s4 = copy.deepcopy(sous)
for s in s4:
    if s["subentry_type"] == "zone":
        s["data"]["pieces"].append("inconnue")
a4 = types(cm.anomalies(s4))
check("zone_piece_inconnue" in a4 and "piece_dans_plusieurs_zones" in a4, "pièce inconnue et pièce en double zone détectées")
check("code_zone_invalide" in types(cm.anomalies([{"subentry_type": "zone", "data": {"code": "bad code", "pieces": ["a"]}}])),
      "code de zone invalide détecté")
# Pièce sans zone : calendrier d'origine conservé, la validation le signale comme avant.
s5 = [s for s in sous if s["subentry_type"] == "piece"]
retour = cm.entree_vers_fiche(data, options, s5)
check(retour["calendrier"]["zones"] == [], "sans zone : liste de zones vide")
f, e = cf.charger(retour)
check(len(e) > 0, "sans zone : la validation signale l'erreur")
# Donnée invalide : jamais d'exception.
check(cm.entree_vers_fiche(None, None, None)["pieces"] == {}, "entrée vide : pas d'exception")
check(cm.fiche_vers_entree(None)[2] == [], "fiche absente : pas d'exception")
bad = copy.deepcopy(brut)
bad["pieces"][list(bad["pieces"])[0]]["calendrier"] = "Z9"
b2 = cm.entree_vers_fiche(*cm.fiche_vers_entree(bad))
check(b2 == avec_defauts(bad), "pièce d'une zone inconnue : fiche invalide conservée à l'identique (valeurs par défaut près)")

# --- Codes de zone libres ------------------------------------------------------------------------------------------
check(cm.normaliser_code_zone("Pièces de vie") == "PIECES_DE_VIE", "code proposé : accents et espaces")
check(cm.normaliser_code_zone("  ") == "" and cm.normaliser_code_zone(None) == "", "code proposé : rien d'utilisable")
check(len(cm.normaliser_code_zone("a" * 50)) == 20, "code proposé : 20 caractères au plus")
check(cm.code_zone_valide("CHAMBRES") and cm.code_zone_valide("Z1") and cm.code_zone_valide("MES_PIECES"), "codes valides")
check(not cm.code_zone_valide("chambres") and not cm.code_zone_valide("A-B") and not cm.code_zone_valide("")
      and not cm.code_zone_valide("É") and not cm.code_zone_valide("A" * 21), "codes refusés")
check(cm.titres_evenements("CHAMBRES")[0] == "Chambres - Confort" and len(cm.titres_evenements("JOUR")) == 4,
      "titres d'événements rappelés")
check(cm.titres_evenements("JOUR", 1) == ["Confort", "Éco", "Absent", "Hors-gel"], "une seule zone : titres sans repère")
check(cm.titres_evenements("JOUR", 2)[0] == "Jour - Confort", "plusieurs zones : titres avec repère")
for brut, mode in [("confort", "Confort"), ("Eco", "Éco"), ("éco", "Éco"), (" ABSENT ", "Absent"), ("hors gel", "Hors-gel"),
                   ("Hors-gel", "Hors-gel"), ("horsgel", "Hors-gel"), ("hors_gel", "Hors-gel")]:
    check(cm.titre_complet_une_zone(brut, "Z1") == "Z1 - " + mode, "titre seul %r -> %s" % (brut, mode))
for brut in ["Z1 - Confort", "Dentiste", "", "Confort demain", None]:
    check(cm.titre_complet_une_zone(brut, "Z1") == brut, "titre inchangé %r" % (brut,))
rep = {"calendar.x": {"events": [{"summary": "Absent", "start": "a"}, {"summary": "Z1 - Éco"}]}}
res = cm.reecrire_titres_reponse(rep, "Z1")
check([e["summary"] for e in res["calendar.x"]["events"]] == ["Z1 - Absent", "Z1 - Éco"] and rep["calendar.x"]["events"][0]["summary"] == "Absent",
      "réponse réécrite sans modifier l'original")
check(cm.reecrire_titres_reponse(rep, None) is rep and cm.reecrire_titres_reponse(None, "Z1") is None, "sans zone unique : rien")

# Le moteur (calendrier.py, chargé par le runtime) reconnaît ces titres pour des codes libres.
TZ = real_dt.timezone(real_dt.timedelta(hours=1))


class Clock:
    t = real_dt.datetime(2054, 9, 26, 18, 0, tzinfo=TZ)


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Etat:
    def __init__(self):
        self.v, self.a = {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.v.setdefault(e, default_value)
        self.a.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        return self.v.get(e)

    def getattr(self, e):
        return self.a.get(e, {})

    def set(self, e, v, new_attributes=None):
        self.v[e] = v
        if new_attributes is not None:
            self.a[e] = new_attributes


class Service:
    def call(self, *a, **k):
        return {}

    def __call__(self, f=None, *a, **k):
        return f if f is not None else (lambda g: g)


class Log:
    def info(self, *a):
        pass
    warning = error = info


class Pyscript:
    def __init__(self, config):
        self.config = config


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


base = lire(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"))
data, options, sous = cm.fiche_vers_entree(base)
cles = [s["data"]["cle"] for s in sous if s["subentry_type"] == "piece"]
sous2 = [s for s in sous if s["subentry_type"] == "piece"]
sous2.append({"subentry_type": "zone", "title": "Jour", "unique_id": "JOUR", "data": {"nom": "Jour", "code": "JOUR", "pieces": cles[:1]}})
sous2.append({"subentry_type": "zone", "title": "Chambres", "unique_id": "CHAMBRES", "data": {"nom": "Chambres", "code": "CHAMBRES", "pieces": cles[1:]}})
libre = cm.entree_vers_fiche(data, options, sous2)
fl, el = cf.charger(libre)
check(el == [] and fl["calendrier"]["zones"] == ["JOUR", "CHAMBRES"], "fiche à codes libres valide")
espace = {"state": Etat(), "service": Service(), "log": Log(), "time_trigger": deco, "state_trigger": deco,
          "datetime": FakeDatetime, "timedelta": real_dt.timedelta, "pyscript": Pyscript({"chauffage": libre})}
g = moteur_importable.charger_module("calendrier", espace)
for titre, attendu in [("Chambres - Confort", ("CHAMBRES", "CONFORT")), ("CHAMBRES - Éco", ("CHAMBRES", "ECO")),
                       ("Jour - Absent", ("JOUR", "ABSENT")), ("Chambres - Hors-gel", ("CHAMBRES", "HORS_GEL")),
                       ("Jour – Confort", ("JOUR", "CONFORT")), ("Salon - Confort", None), ("Chambres Confort", None)]:
    check(g["parse_message"](titre) == attendu, "titre « %s » -> %s" % (titre, attendu))
for t in cm.titres_evenements("CHAMBRES") + cm.titres_evenements("JOUR"):
    check(g["parse_message"](t) is not None, "titre proposé reconnu : %s" % t)

# --- Erreurs de validation -> champs de formulaire -----------------------------------------------------------------
base = lire(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"))
p1 = list(base["pieces"])[0]


def rattachees(modif):
    b = copy.deepcopy(base)
    modif(b)
    f, e = cf.charger(b)
    return cm.erreurs_par_champ(e)


def un(modif, etape, champ, piece=None, index=None):
    r = rattachees(modif)
    return any(x["etape"] == etape and x["champ"] == champ and x["piece"] == piece and x["index"] == index for x in r), r


def cas(libelle, modif, etape, champ, piece=None, index=None):
    trouve, r = un(modif, etape, champ, piece, index)
    check(trouve, "erreur -> %s/%s : %s" % (etape, champ, libelle))
    if not trouve:
        print("      obtenu : %s" % [(x["etape"], x["champ"], x["piece"], x["index"]) for x in r])


def poser(chemin, valeur):
    def f(b):
        d = b
        for c in chemin[:-1]:
            d = d[c]
        d[chemin[-1]] = valeur
    return f


cas("émetteur", poser(["emetteur"], "x"), "emetteur", "emetteur")
cas("calendrier absent", poser(["calendrier", "entite"], None), "calendrier_meteo", "calendrier")
cas("calendrier invalide", poser(["calendrier", "entite"], "sensor.x"), "calendrier_meteo", "calendrier")
cas("zone invalide", poser(["calendrier", "zones"], ["a b"]), "zone", "code")
cas("zone en double", poser(["calendrier", "zones"], ["Z1", "Z1", "Z2", "Z3", "Z4", "Z5"]), "zone", "code")
cas("relais invalide", poser(["chaudiere", "relais"], "light.x"), "chaudiere", "relais")
cas("pièce de sécurité", poser(["chaudiere", "piece_securite"], "nulle_part"), "chaudiere", "piece_securite")
cas("minuterie", poser(["chaudiere", "minuterie_interne"], {"actif": True}), "chaudiere", "minuterie")
cas("minutes de minuterie", poser(["chaudiere", "minuterie_interne"], {"minutes": 2}), "chaudiere", "minuterie_minutes")
cas("consignes de têtes", poser(["tetes", "consigne_ouverture"], 3), "tetes", "consigne_ouverture")
cas("confirmation", poser(["tetes", "confirmation"], "x"), "tetes", "confirmation")
cas("prévisions météo", poser(["meteo", "previsions"], None), "calendrier_meteo", "previsions")
cas("sonde extérieure", poser(["exterieur", "sonde"], "climate.x"), "calendrier_meteo", "sonde_exterieure")
cas("notifications", poser(["notifications", "services"], ["sensor.x"]), "options", "notifications")
cas("humidité (option)", poser(["options", "humidite"], "peut-être"), "options", "humidite")
cas("prix du gaz", poser(["options", "gaz"], {"gazpar": "sensor.g"}), "options", "prix_kwh")
cas("pièce de référence", poser(["options", "piece_reference_humidite"], "nulle"), "options", "piece_reference_humidite")
cas("réglage inconnu", poser(["reglages"], {"NOM_FAUX": 1}), "avance", "NOM_FAUX")
cas("réglage non numérique", poser(["reglages"], {"VITESSE_MAX": "x"}), "avance", "VITESSE_MAX")
cas("sonde de pièce", poser(["pieces", p1, "sonde"], "climate.x"), "piece", "sonde", p1)
cas("zone de la pièce", poser(["pieces", p1, "calendrier"], "ZZZ"), "piece", "calendrier", p1)
cas("tolérance de la pièce", poser(["pieces", p1, "tolerance_ouverte"], "x"), "piece", "tolerance_ouverte", p1)
cas("tête de la pièce", poser(["pieces", p1, "tetes", 0, "entite"], "sensor.x"), "piece", "tetes", p1, 1)
cas("fenêtre : surface", poser(["pieces", p1, "fenetres"], [{"surface": -1, "orientation": 10}]), "fenetre", "surface", p1, 1)
cas("fenêtre : orientation", poser(["pieces", p1, "fenetres"], [{"surface": 1, "orientation": 400}]), "fenetre", "orientation", p1, 1)


def tete_double(b):
    autre = list(b["pieces"])[1]
    b["pieces"][autre]["tetes"][0]["entite"] = b["pieces"][p1]["tetes"][0]["entite"]


cas("tête dans deux pièces", tete_double, "piece", "tetes", list(base["pieces"])[1])
cas("clé inconnue -> général", poser(["inconnue"], 1), "base", "base")
cas("version -> général", poser(["version_fiche"], 2), "base", "base")
r = cm.erreurs_par_champ(["Fiche illisible : boum."])
check(r[0]["etape"] == "base" and r[0]["message"] == "Fiche illisible : boum.", "phrase inconnue -> général")
check(cm.erreurs_par_champ(None) == [], "aucune erreur -> liste vide")
rat = rattachees(poser(["pieces", p1, "sonde"], "climate.x"))
check(cm.champs_de_etape(rat, "piece", p1).get("sonde", "").startswith("« pieces.%s.sonde »" % p1),
      "champs_de_etape : message du champ")
check(cm.champs_de_etape(rat, "piece", "autre") == {}, "champs_de_etape : filtre par pièce")

# Toutes les phrases produites par un lot de fiches abîmées se rattachent : aucune ne lève d'exception.
n = 0
for chemin in FICHES:
    b = lire(chemin)
    b["pieces"][list(b["pieces"])[0]]["tetes"] = []
    b["chaudiere"]["relais"] = 5
    f, e = cf.charger(b)
    for x in cm.erreurs_par_champ(e):
        n += 1
        check(x["message"] != "" and x["etape"] in ("base", "chaudiere", "piece"), "phrase rattachée : %s/%s" % (x["etape"], x["champ"]))
check(n > 0, "fiches abîmées : %d phrases rattachées sans exception" % n)

print()
print("RESULTAT : %s (%d vérifications)" % ("TOUT OK" if ok else "ÉCHEC", nb))
sys.exit(0 if ok else 1)
