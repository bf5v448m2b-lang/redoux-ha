"""Banc de l'ergonomie (lot S2) : textes de `fr.json` (longueurs, aucun identifiant, aucune URL, un schéma par écran),
tables de schémas, résumé des zones (P12), capteurs « mise en service » et « jours d'apprentissage », tableau de bord
(carte « Où en êtes-vous ? », ligne « Pourquoi ? », vue Aide). Aucune importation de Home Assistant."""
import importlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
descriptions = importlib.import_module(P + ".descriptions")
tableau = importlib.import_module(P + ".tableau")
schemas = importlib.import_module(P + ".schemas")
decisions = importlib.import_module(P + ".decisions")
mise_en_service = importlib.import_module(P + ".mise_en_service")
INTEGRATION = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


fr = json.load(open(os.path.join(INTEGRATION, "translations", "fr.json"), encoding="utf-8"))
MARQUEUR = re.compile(r"\{[a-z_]+\}")


def textes(noeud, chemin=""):
    if isinstance(noeud, dict):
        for k, v in noeud.items():
            for t in textes(v, chemin + "." + k):
                yield t
    elif isinstance(noeud, str):
        yield chemin, noeud


print("--- Textes : aucun identifiant, aucune URL, aucun jargon de la maison ---")
bruit = re.compile(r"\b(switch|sensor|climate|automation|script|input_boolean|input_number|pyscript|binary_sensor)\.\w+|https?://|<[a-z]|\.py\b|/config|pyscript|dalle", re.I)
REPLIE = re.compile(r"<details>.*?</details>", re.S)      # mode d'emploi replié en fin d'écran  : balises permises


def sans_replie(t):
    return REPLIE.sub("", t)


fautes = [c for c, t in textes(fr) if bruit.search(sans_replie(t)) and ".services." not in c]
check(not fautes, "aucun identifiant, chemin, URL ni « pyscript » %s" % fautes[:3])
check("_note" not in fr, "plus de note de travail dans fr.json")
en = json.load(open(os.path.join(INTEGRATION, "translations", "en.json"), encoding="utf-8"))
check(en == {"exceptions": fr["exceptions"], "selector": fr["selector"]}, "en.json : les messages d'erreur de fr.json, à l'identique (HA les lit en anglais)")

print("--- Longueurs : une idée par écran ---")
trop = []
# Pages d'information de l'assistant : textes voulus complets, sans champ à remplir.
ECRANS_INFO = (".config.step.presentation.", ".config.step.prerequis.", ".config.step.donnees.", ".config.step.securite.")
for c, t in textes(fr):
    if c.endswith(".description") and ".step." in c and ".sections." not in c and not c.startswith(".issues") \
            and not c.startswith(ECRANS_INFO):
        sans = MARQUEUR.sub("", sans_replie(t))
        if len(sans) > 220:
            trop.append((c, len(sans)))
check(not trop, "descriptions d'écran de 220 caractères au plus hors marqueurs %s" % trop[:3])
long_dd = []
for c, t in textes(fr):
    if ".data_description." in c and len(t) > 190:
        long_dd.append((c, len(t)))
check(not long_dd, "aides de champ courtes (190 caractères au plus) %s" % long_dd[:3])
sections_longues = []
for c, t in textes(fr):
    if ".sections." in c and c.endswith(".description") and (t.count(".") > 2 or len(t) > 180):
        sections_longues.append(c)
check(not sections_longues, "descriptions de section : une phrase %s" % sections_longues[:3])
lignes_trop = []
for cle, bloc in fr["issues"].items():
    corps = bloc.get("description") or bloc["fix_flow"]["step"]["confirmer"]["description"]
    lignes = [x for x in MARQUEUR.sub("", corps).replace("{schema}", "").split("\n") if x.strip()]
    if len(lignes) > 4 and cle not in ("configuration_invalide", "commande_concurrente"):
        lignes_trop.append(cle)
check(not lignes_trop, "réparations : 3 lignes (4 avec le titre en gras) au plus %s" % lignes_trop)

print("--- Un schéma par écran ---")
manque = []
vus = 0
for flux, bloc in (("config", fr["config"]), ("options", fr["options"]),
                   ("sous-entrée pièce", fr["config_subentries"]["piece"]), ("sous-entrée zone", fr["config_subentries"]["zone"])):
    for etape, d in bloc["step"].items():
        voulu = etape in schemas.SCHEMA_ECRAN or (flux == "options" and etape in ("mode", "mise_en_service", "memoire", "essai_tetes_rapport"))
        if flux == "sous-entrée pièce" and etape == "user":
            voulu = True
        if voulu and etape in ("user",) and flux == "options":
            voulu = False
        if voulu:
            vus += 1
            if "{schema}" not in d.get("description", ""):
                manque.append(flux + "/" + etape)
check(vus >= 20 and not manque, "%d écrans portent {schema} : manque %s" % (vus, manque))
check("{schema}" in fr["config"]["create_entry"]["default"], "fin de l'assistant : {schema}")
for cle in schemas.SCHEMA_REPARATION:
    d = fr["issues"][cle].get("description") or fr["issues"][cle]["fix_flow"]["step"]["confirmer"]["description"]
    check("{schema}" in d, "réparation avec schéma : {schema} dans " + cle)

print("--- Tables de schémas ---")
tout = list(schemas.SCHEMA_ECRAN.values()) + list(schemas.SCHEMA_REPARATION.values()) + list(schemas.FRISE_ETAPE.values())
check(all(n in schemas.SCHEMAS for n in tout), "toutes les tables désignent des schémas existants")
check(schemas.pour_ecran("user") == schemas.image("decouverte_simple") and schemas.pour_ecran("consignes") == "", "écran avec ou sans image")
check(schemas.pour_ecran("user", {"user": "decouverte"}) == schemas.image("decouverte"), "table propre à un flux")
check(schemas.pour_reparation("verrou_securite") == schemas.image("chauffe_sans_effet") and schemas.pour_reparation("moteur_muet") == "",
      "réparation avec ou sans image")
check(schemas.pour_etape("reel") == schemas.image("trois_temps_reel") and schemas.pour_etape("?") == "", "frise de l'étape")
check(all(e in schemas.FRISE_ETAPE for e in mise_en_service.ETAPES), "chaque étape de mise en service a sa frise")

print("--- P12 : résumé des zones ---")
zones = {"sejour": {"temperature": 19.5, "cible_optimisee": 20, "cible_demandee": 20, "chauffe": True, "vanne_ouverte": True,
                    "mode_demande": "CONFORT", "etat": "CHAUFFE", "gros": ["x"] * 500,
                    "prochaine_relance": {"debut_evenement": "2055-01-01T07:00", "cible": 20, "demarrage_calcule": "2055-01-01T05:00", "autre": 1}},
         "nuit": {"temperature": 17, "etat": "HORS_GEL"}, "casse": 3}
r = decisions.resume_zones(zones)
check(set(r) == {"sejour", "nuit"} and "gros" not in r["sejour"] and r["sejour"]["prochaine_relance"] == {
    "debut_evenement": "2055-01-01T07:00", "cible": 20, "demarrage_calcule": "2055-01-01T05:00"}, "clés utiles seulement")
check(r["nuit"] == {"temperature": 17, "etat": "HORS_GEL"}, "une clé absente reste absente (rien d'inventé)")
check(decisions.resume_zones(None) == {} and len(json.dumps(r)) < len(json.dumps(zones)), "entrée invalide : vide ; résumé plus court")
source = open(os.path.join(INTEGRATION, "sensor.py"), encoding="utf-8").read()
check('_unrecorded_attributes = frozenset({"zones"})' in source, "le capteur d'état exclut `zones` de l'historique")
suivi = open(os.path.join(ICI, "..", "suivi", "suivi_chauffe.py"), encoding="utf-8").read()
check('a.get("zones_resume") or a.get("zones")' in suivi, "le suivi relit le résumé dans l'historique")


class Source:
    def __init__(self, etats=None, attrs=None, entry=None):
        self.etats, self.attrs, self.entry = etats or {}, attrs or {}, entry

    def valeur(self, nom):
        return self.etats.get(nom)

    def attributs(self, nom):
        return self.attrs.get(nom, {})


print("--- Capteurs : jours d'apprentissage, mise en service, configuration ---")
src = Source(attrs={descriptions.interne("modele_dalle"): {"jours_apprentissage": 5, "jours_absence_appris": 1}})
check(descriptions.valeur_modele_dalle(src) == 5, "jours d'apprentissage (et non jours d'absence appris)")
check(descriptions.valeur_mise_en_service(Source()) is None and descriptions.attributs_mise_en_service(Source()) is None,
      "sans entrée : inconnue, sans exception")


class Entree:
    options = {"mode": "observation"}
    subentries = {}


etat = descriptions.valeur_mise_en_service(Source(entry=Entree()))
check(etat == "observation", "mode observation : étape observation (%s)" % etat)
attrs = descriptions.attributs_mise_en_service(Source(entry=Entree()))
check(isinstance(attrs["reste_a_faire"], list) and attrs["reste_a_faire"], "reste à faire : liste de phrases")
check(descriptions.attributs_configuration(Source()) is None, "configuration sans moteur : pas d'attributs")


class Moteur(Source):
    def infos_code(self):
        return {"version_integration": "0.2.0", "empreinte_moteur": "abc", "redemarrage_necessaire": False}


check(descriptions.attributs_configuration(Moteur())["version_integration"] == "0.2.0", "configuration : infos du code")
suffixes = [d["suffixe"] for d in descriptions.descriptions_principales()]
check("mise_en_service" in suffixes, "capteur « mise en service » décrit")
check(set(fr["entity"]["sensor"]["mise_en_service"]["state"]) == set(mise_en_service.ETAPES), "états du capteur traduits")
check("Jours d'apprentissage" in fr["entity"]["sensor"]["modele_dalle"]["name"], "libellé du capteur d'apprentissage")

print("--- Tableau de bord ---")
conf = tableau.configuration_tableau({"options": {"options": {"essais": True, "piles": True}}}, [{"cle": "sejour", "nom": "Séjour", "sonde": "sensor.x"}], ["JOUR"])
titres = [v["title"] for v in conf["views"]]
check(titres[0] == "Maison" and titres[-1] == "Aide", "vues : Maison en tête, Aide en dernier %s" % titres)
maison = conf["views"][0]["cards"][0]
check(maison["title"] == "Où en êtes-vous ?" and "mise_en_service" in maison["content"] and "reste_a_faire" in maison["content"],
      "carte « Où en êtes-vous ? » en tête de la vue Maison")
for code, schema, _p in tableau.ETAPES_CARTE:
    check(schemas.image(schema) in maison["content"], "carte : frise de l'étape " + code)
aide = conf["views"][-1]["cards"]
reprise = aide[-1]                       # dernière carte : reprise de la mémoire (lien vers la page de l'intégration)
check(tableau.LIEN_INTEGRATION in reprise["content"], "Aide : lien vers la page de l'intégration pour la reprise")
aide = aide[:-1]
info = aide[:3]                          # trois cartes d'information en tête
aide = aide[3:]
check([c["title"] for c in info] == ["Ce que fait Redoux", "Ce qu'il vous faut",
                                      "Sécurité : à lire avant de continuer"], "Aide : trois cartes d'information en tête")
check(len(aide) == len(tableau.AIDE) and all(schemas.image(n) in c["content"] for (n, _t, _x), c in zip(tableau.AIDE, aide)), "Aide : une carte par schéma")
sans = tableau.configuration_tableau({"options": {}}, [], [])
check(len(sans["views"][-1]["cards"]) == len(tableau.AIDE) - len(tableau.AIDE_FACULTATIVES) + 4,
      "Aide : cartes des essais et des piles seulement si l'option est active")
check(all(len(c["content"].split("\n\n", 1)[1]) < 260 for c in aide), "Aide : deux lignes par carte")
piece = [v for v in conf["views"] if v["title"] == "Pièces"][0]["cards"][0]["cards"]
pourquoi = [c for c in piece if c["type"] == "markdown"]
check(len(pourquoi) == 2 and "Dernières 24 heures" in pourquoi[1]["content"] and "Pourquoi ?" in pourquoi[0]["content"] and "sensor.chauffage_predictif_sejour_etat" in pourquoi[0]["content"],
      "ligne « Pourquoi ? » par pièce, puis le bilan des dernières 24 heures")
check("Jours d'apprentissage" in json.dumps(conf, ensure_ascii=False), "libellé du tableau : jours d'apprentissage")
try:
    import jinja2
    env = jinja2.Environment()
    rendu = env.from_string(maison["content"].replace("states('sensor.chauffage_predictif_mise_en_service')", "'a_completer'")
                            .replace("state_attr('sensor.chauffage_predictif_mise_en_service', 'reste_a_faire')", "['Essayez les têtes.']")).render()
    check("Étape 2 sur 3" in rendu and "Essayez les têtes." in rendu and "trois_temps_simulation" in rendu, "carte « Où en êtes-vous ? » : gabarit rendu")
    rendu = env.from_string(pourquoi[0]["content"].replace("states('sensor.chauffage_predictif_sejour_etat')", "'PRECHAUFFE'")
                            .replace("state_attr('sensor.chauffage_predictif_etat', 'zones')", "{'sejour': {'raison': 'T=19 °C'}}")).render()
    check("Préchauffe" in rendu and "T=19 °C" in rendu, "ligne « Pourquoi ? » : gabarit rendu")
except ImportError:
    print("  (jinja2 absent : rendu des gabarits vérifié dans tests_ha)")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
