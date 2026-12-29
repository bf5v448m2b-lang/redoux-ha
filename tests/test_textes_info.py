"""Banc des pages d'information : un seul texte pour l'assistant (`fr.json`), la vue Aide du tableau de bord et
le README ; style (aucun tiret long ni moyen), ICU, schémas, écrans dans l'ordre. Sans Home Assistant."""
import importlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
INTEGRATION = os.path.join(RACINE, "custom_components", "chauffage_predictif")
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
ti = importlib.import_module(P + ".textes_info")
tableau = importlib.import_module(P + ".tableau")
schemas = importlib.import_module(P + ".schemas")
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


fr = json.load(open(os.path.join(INTEGRATION, "translations", "fr.json"), encoding="utf-8"))
pas = fr["config"]["step"]
check(pas["presentation"]["description"] == "{schema}\n" + ti.PRESENTATION and pas["presentation"]["title"] == ti.TITRE_PRESENTATION, "fr.json : présentation")
check(pas["donnees"]["description"] == "{schema}\n{donnees}" and pas["donnees"]["title"] == ti.TITRE_DONNEES, "fr.json : données (texte selon le type de chauffage)")
check(pas["securite"]["description"] == "{schema}\n{securite}{erreurs}" and pas["securite"]["title"] == ti.TITRE_SECURITE, "fr.json : sécurité (texte selon le type de chauffage)")
check(pas["besoins"]["title"] == ti.TITRE_BESOINS and pas["besoins"]["description"] == "{schema}\n" + ti.BESOINS + "{erreurs}", "fr.json : besoins")
check(pas["prerequis"]["title"] == ti.TITRE_PREREQUIS and pas["prerequis"]["description"] == "{schema}\n{prerequis}", "fr.json : ce qu'il vous faut")
check("emetteur" not in pas, "plus d'écran « émetteur » dans l'assistant")
check(pas["besoins"]["data"]["volets_pilotes"] == "Ouvrir et fermer les volets automatiquement"
      and pas["besoins"]["data_description"]["volets_pilotes"].startswith("Matin, soir, et en période chaude contre le soleil."), "fr.json : case des volets")
check(pas["securite"]["data"]["securite_lue"] == ti.CASE_SECURITE and fr["config"]["error"]["securite_non_cochee"] == ti.ERREUR_SECURITE, "fr.json : case et erreur")
check(all("{schema}" in pas[e]["description"] for e in ("presentation", "besoins", "prerequis", "donnees", "securite")), "un schéma par page")
check(schemas.SCHEMA_ECRAN["presentation"] == "presentation" and schemas.SCHEMA_ECRAN["donnees"] == "principe"
      and schemas.SCHEMA_ECRAN["securite"] == "securite" and schemas.SCHEMA_ECRAN["prerequis"] == "prerequis"
      and schemas.SCHEMA_ECRAN["besoins"] == "emetteurs", "table des schémas des pages")

def lire(*chemin):
    """Texte d'un fichier du dépôt, sans le préfixe « > » des encadrés."""
    brut = open(os.path.join(RACINE, *chemin), encoding="utf-8").read()
    return "\n".join(l[2:] if l.startswith("> ") else ("" if l == ">" else l) for l in brut.split("\n"))
readme = lire("README.fr.md")
check(ti.PRESENTATION in readme and "GUIDE_EAU.md#sécurité" in readme and "GUIDE_ELECTRIQUE.md#sécurité" in readme
      and "sous votre responsabilité, sans garantie" in readme, "README : présentation, sécurité en bref et renvoi vers celle de chaque guide")
guide_eau = lire("docs", "GUIDE_EAU.md")
guide_elec = lire("docs", "GUIDE_ELECTRIQUE.md")
check(ti.SECURITE_ESSAIS in guide_eau and ti.SECURITE_ESSAIS_SUITE in guide_eau and ti.SECURITE_TEXTE in guide_eau and ti.SECURITE_REGLAGES in guide_eau,
      "GUIDE_EAU : sécurité et essais numérotés")
check(ti.SECURITE_ESSAIS_ELEC in guide_elec and ti.SECURITE_ESSAIS_SUITE_ELEC in guide_elec and ti.SECURITE_TEXTE_ELEC in guide_elec
      and ti.SECURITE_REGLAGES_ELEC in guide_elec, "GUIDE_ELECTRIQUE : sécurité et essais numérotés")

aide = tableau.configuration_tableau({"options": {}}, [], [])["views"][-1]["cards"][:3]
check(ti.PRESENTATION in aide[0]["content"] and ti.prerequis(pied=False) in aide[1]["content"] and ti.securite() in aide[2]["content"]
      and ti.PIED_PREREQUIS not in aide[1]["content"] and not [c for c in aide if c.get("title") == ti.TITRE_DONNEES],
      "Aide : trois cartes avec les mêmes textes, sans « Ce qui vous sera demandé » ni le pied « Vous pouvez arrêter ici » (installation encore inconnue : eau et électrique)")
check(schemas.image("presentation") in aide[0]["content"] and schemas.image("prerequis") in aide[1]["content"]
      and schemas.image("securite") in aide[2]["content"], "Aide : schémas des cartes")
elec = tableau.configuration_tableau({"options": {"emetteur": "radiateurs", "type_chauffage": "electrique", "volets_pilotage": {"actif": True}}}, [], [])["views"][-1]["cards"][:3]
check(ti.prerequis("electrique", True, False, pied=False) in elec[1]["content"]
      and ti.securite(False, "electrique") in elec[2]["content"], "Aide : cartes adaptées à l'installation électrique avec volets")
eau = tableau.configuration_tableau({"options": {"emetteur": "plancher"}}, [], [])["views"][-1]["cards"][:3]
check("Radiateurs électriques" not in eau[1]["content"] and "Chauffage à eau" in eau[1]["content"] and ti.LIGNE_PLANCHER in eau[1]["content"],
      "Aide : installation à eau sans le bloc électrique")

PREREQUIS_TOUT = [ti.prerequis(t, v, d, replier=False) for t in (None, "plancher", "radiateurs", "electrique") for v in (False, True) for d in (False, True)]
tout = "\n".join([ti.PRESENTATION, ti.DONNEES, ti.donnees("electrique"), ti.SECURITE_TEXTE, ti.SECURITE_REGLAGES, ti.SECURITE_ESSAIS,
                  ti.SECURITE_ESSAIS_SUITE, ti.CASE_SECURITE, ti.ERREUR_SECURITE, ti.BESOINS, ti.SECURITE_TEXTE_ELEC,
                  ti.SECURITE_REGLAGES_ELEC, ti.SECURITE_ESSAIS_ELEC] + PREREQUIS_TOUT)
check("—" not in tout and "–" not in tout and " - " not in tout, "style : aucun tiret long ni moyen")
check(not re.search(r"\b(switch|sensor|climate|binary_sensor|input_\w+)\.\w+", tout), "aucun identifiant d'entité")
check(not re.search(r"\*\*[^*]+\*\*[^\n]*\*\*", "\n".join(l for l in tout.split("\n") if not l.startswith("- **"))), "gras : libellés des listes seulement")
check(all(l.startswith("- **") for l in tout.split("\n") if "**" in l), "gras : jamais hors des puces des listes")
check("<details>" in ti.securite() and ti.securite(True).count("'<details><summary>'") == 2, "blocs repliés, protégés pour ICU")
check(ti.securite(False, "electrique").count("<details>") == 2 and "Réglages conseillés des radiateurs" in ti.securite(False, "electrique")
      and "chaudière" not in ti.securite(False, "electrique").lower(), "sécurité électrique : deux blocs, rien sur la chaudière")
check(ti.securite().count("<details>") == 2, "deux blocs repliés")
for nom in ("presentation", "securite", "prerequis"):
    check(os.path.exists(os.path.join(INTEGRATION, "schemas", nom + ".svg")), "schéma " + nom)
for libelle in ("Type de chauffage", "Têtes thermostatiques", "Relais de la chaudière", "Météo", "Zones", "Calendrier",
                "Fenêtres et volets", "Pièces qui se suivent"):
    check("**" + libelle + ".**" in ti.DONNEES, "page données : " + libelle)
print("--- Ce qu'il vous faut ---")
eau_ = ti.prerequis("plancher", False, False)
elec_ = ti.prerequis("electrique", False, False)
check("Pour tous" in eau_ and "Chauffage à eau" in eau_ and "Radiateurs électriques" not in eau_ and "Volets" not in eau_.replace("Vos volets", ""),
      "eau : bloc commun et bloc eau")
check("Radiateurs électriques" in elec_ and "Chauffage à eau" not in elec_ and "chaudière" not in elec_.lower(), "électrique : bloc électrique seul")
check(ti.LIGNE_PLANCHER in ti.prerequis("plancher") and ti.LIGNE_PLANCHER not in ti.prerequis("radiateurs"), "plancher : ligne de la limite de départ et du thermostat")
check("Volets" in ti.prerequis("electrique", True) and "type « Volet »" in ti.prerequis("electrique", True)
      and "TaHoma" in ti.prerequis("electrique", True) and "type « Volet »" not in elec_, "volets : bloc ajouté seulement si le pilotage est voulu")
check(ti.LIGNE_VOLETS_LUS in ti.prerequis("electrique", False, True) and ti.LIGNE_VOLETS_LUS not in ti.prerequis("electrique", True, True)
      and ti.LIGNE_VOLETS_LUS not in elec_, "volets seulement lus : une ligne, sinon rien")
check(elec_.endswith(ti.PIED_PREREQUIS) and ti.PIED_PREREQUIS == "Il vous manque quelque chose ? Vous pouvez arrêter ici et reprendre l'installation plus tard.",
      "pied de page : arrêter et reprendre plus tard")
check(ti.prerequis("electrique", False, False, protege=True).count("'<details><summary>'") == 2 and elec_.count("<details>") == 2,
      "détails repliés, protégés pour ICU quand il le faut")
check(all(m in ti.prerequis(None, True, False, replier=False) for m in ("ZBDongle-E", "SNZB-02B", "SNZB-02DR2", "TRVZB", "MINI-ZBD", "ZBMINIR2",
                                                                       "MINI-ZB1GS", "S60ZBTPF", "TaHoma", "iDiamant")), "modèles cités")
check("8,7 A" in ti.prerequis("electrique") and "80 %" in ti.prerequis("electrique") and "NF C 15-100" in ti.prerequis("electrique")
      and "23 °C" not in ti.prerequis("electrique") and "23 °C" in ti.securite(False, "electrique")
      and "Thermostat" not in open(schemas.DOSSIER / "prerequis_electrique.svg", encoding="utf-8").read(),
      "électrique : courant, marge, norme ; le réglage du thermostat (température fixe) est sur la page sécurité")
check(schemas.nom_prerequis("radiateurs") == "prerequis_radiateurs" and schemas.nom_prerequis("electrique", True) == "prerequis_electrique_volets"
      and schemas.nom_prerequis(None, True) == "prerequis" and all((schemas.DOSSIER / (schemas.nom_prerequis(t, v) + ".svg")).exists()
      for t in ("plancher", "radiateurs", "electrique") for v in (False, True)), "prérequis : une image par type de chauffage")
check("Tête Zigbee" not in "".join(open(schemas.DOSSIER / (n + ".svg"), encoding="utf-8").read() for n in schemas.SCHEMAS if n.startswith("prerequis")),
      "prérequis : « tête thermostatique »")
materiel_eau = lire("docs", "MATERIEL_EAU.md")
volets_doc = lire("docs", "VOLETS.md")
def texte_bloc(bloc):
    return ti.bloc_texte(bloc, False, False, True).split("\n\n", 1)[1]
for bloc in (ti.BLOC_COMMUN, ti.BLOC_EAU, ti.BLOC_GAZ):
    check(texte_bloc(bloc) in materiel_eau, "MATERIEL_EAU : mêmes textes que l'écran (%s)" % bloc[0])
# Les guides résument le matériel : tout modèle et tout seuil cités doivent être ceux de l'écran du même type.
import re as _re
for nom, guide, blocs in (("GUIDE_EAU", guide_eau, (ti.BLOC_COMMUN, ti.BLOC_EAU)), ("GUIDE_ELECTRIQUE", guide_elec, (ti.BLOC_COMMUN, ti.BLOC_ELECTRIQUE))):
    ecran = " ".join(texte_bloc(b) for b in blocs)
    cites = set(_re.findall(r"\b(?:SNZB|ZBMINI|MINI-ZB|TRVZB|S60ZB|ZBDongle)[A-Z0-9-]*", guide))
    prevus = set(_re.findall(r"\b(?:SNZB|ZBMINI|MINI-ZB|TRVZB|S60ZB|ZBDongle)[A-Z0-9-]*", ecran))
    check(cites == prevus and len(cites) >= 5, "%s : mêmes modèles que l'écran (%s)" % (nom, sorted(cites ^ prevus)))
check("8,7 A" in guide_elec and "1500 W" in guide_elec and "2500 W" in guide_elec and "détruit la carte de la chaudière" in guide_eau, "guides : puissances et mise en garde")
check(texte_bloc(ti.BLOC_VOLETS) in volets_doc, "VOLETS : mêmes textes que l'écran (volets)")
check("docs/GUIDE_EAU.md" in readme and "docs/GUIDE_ELECTRIQUE.md" in readme and "Radiateurs électriques" in readme, "README : tableau « quel guide lire »")
check("GrDF Gazpar" in ti.prerequis("plancher") and "Marketplace" in ti.prerequis("radiateurs") and "Suivi du gaz (facultatif)" in ti.prerequis()
      and "Gazpar" not in ti.prerequis("electrique", True, True) and "gaz" not in ti.donnees("electrique").lower()
      and "GrDF Gazpar" in ti.donnees() and "hors abonnement" in ti.prerequis("plancher"), "gaz : bloc facultatif pour le chauffage à eau, jamais en électrique")
print("--- Pages d'information : adaptation au type de chauffage ---")
check("Relais de la chaudière" in ti.donnees() and "Têtes thermostatiques" in ti.donnees()
      and "Relais de la chaudière" not in ti.donnees("electrique") and "Têtes thermostatiques" not in ti.donnees("electrique")
      and "Relais des radiateurs" in ti.donnees("electrique"), "données : lignes de la chaudière et des têtes remplacées en électrique")
check(ti.donnees() == ti.DONNEES, "données : version à eau inchangée")
check("sécurité de surchauffe du radiateur" in ti.SECURITE_TEXTE_ELEC and "thermostat de sécurité du plancher" not in ti.SECURITE_TEXTE_ELEC,
      "sécurité électrique : surchauffe du radiateur")
check("Essai des têtes" in ti.SECURITE_ESSAIS_SUITE and "coupure de secours" in ti.SECURITE_ESSAIS, "noms d'écran réels")
check(fr["options"]["step"]["chaudiere"]["sections"]["minuterie_section"]["data"]["minuterie"] == "Activer la coupure de secours"
      and "essai_tetes" in fr["options"]["step"]["init"]["menu_options"], "noms vérifiés dans fr.json")
check("Essai des radiateurs" in ti.SECURITE_ESSAIS_SUITE_ELEC and ti.SECURITE_ESSAIS_SUITE_ELEC in ti.securite(False, "electrique")
      and "têtes" not in ti.securite(False, "electrique") and "essai_radiateurs" in fr["options"]["step"]["init"]["menu_options"],
      "sécurité électrique : l'essai des radiateurs, sans tête")
check("plancher" not in ti.donnees("electrique").lower() and "grille" in ti.donnees("electrique") and "Programme" in ti.DONNEES,
      "données : calendrier et grille, rien sur le plancher en électrique")
check(all(os.path.exists(os.path.join(INTEGRATION, "schemas", n + ".svg")) for n in
          ("principe_electrique", "securite_electrique", "decouverte_simple", "mise_en_service_electrique",
           "essai_radiateurs", "piles_electrique")), "schémas électriques présents")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
