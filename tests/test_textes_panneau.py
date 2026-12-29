"""Textes (pur) : textes et panneau. Aucun libellé de ligne du panneau au-delà de 26 caractères (toutes les vues, eau et
électrique, une ou plusieurs zones, noms de zone très longs compris), aucun mot de technicien dans le panneau, mêmes noms
des réglages fins dans la ligne, la carte d'avertissement et la réparation. Aucune importation de Home Assistant."""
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
tableau = importlib.import_module(P + ".tableau")
reglages_conseilles = importlib.import_module(P + ".reglages_conseilles")
textes_info = importlib.import_module(P + ".textes_info")
FR = json.load(open(os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "translations", "fr.json"), encoding="utf-8"))

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


TOUT = {"options": {"gaz": {"gazpar": "sensor.gaz", "prix_kwh": 0.1}, "piles": True, "essais": True, "humidite": True, "volets": True},
        "volets_pilotage": {"actif": True, "volets": ["cover.a"]}, "calendrier": {"entite": "calendar.x"}}
EAU = dict(TOUT, emetteur="plancher")
ELEC = dict(TOUT, emetteur="radiateurs", type_chauffage="electrique")
LONG = "Zone très très longue pour tester le texte"
PIECES = [{"cle": "sejour", "nom": "Séjour", "sonde": "sensor.t"},
          {"cle": "chambre", "nom": "Chambre des parents au premier étage", "sonde": None}]
UNE = (["Z1"], {"pieces": [("sejour", "Séjour"), ("chambre", PIECES[1]["nom"])], "zones": [("AB", LONG)], "noms_zones": {"Z1": LONG},
                "volets": ["cover.a"]})
DEUX = (["Z1", "Z2"], {"pieces": [("sejour", "Séjour")], "zones": [("AB", "Jour"), ("CD", LONG)],
                       "noms_zones": {"Z1": "Jour", "Z2": LONG}, "volets": ["cover.a"]})


def lignes_et_textes(noeud, lignes, textes):
    if isinstance(noeud, dict):
        if noeud.get("type") == "entities":
            lignes.extend(noeud["entities"])
        for cle in ("title", "heading", "content", "name"):
            if isinstance(noeud.get(cle), str):
                textes.append(noeud[cle])
        for v in noeud.values():
            lignes_et_textes(v, lignes, textes)
    elif isinstance(noeud, list):
        for v in noeud:
            lignes_et_textes(v, lignes, textes)


def valeurs_texte(n):
    """Valeurs texte d'une traduction (jamais ses clés)."""
    if isinstance(n, dict):
        return [t for v in n.values() for t in valeurs_texte(v)]
    return [n] if isinstance(n, str) else []


INTERDITS = re.compile(r"\bmoteur\b|régulateur|tableau de bord|\bvue\b|rôle|source du planning|cycle du|→|\bNone\b", re.I)
for type_, options in (("eau", EAU), ("électrique", ELEC)):
    for nb, (zones, reg) in (("une zone", UNE), ("plusieurs zones", DEUX)):
        conf = tableau.configuration_tableau({"options": options}, PIECES, zones, {}, reg)
        lignes, textes = [], []
        lignes_et_textes(conf, lignes, textes)
        longues = [l["name"] for l in lignes if l.get("name") and len(l["name"]) > 26]
        check(not longues, "%s, %s : aucun libellé de ligne de plus de 26 caractères %s" % (type_, nb, longues))
        check(len(conf["views"]) >= 6, "%s, %s : au moins 6 onglets" % (type_, nb))
        modeles = [t for t in textes if "{%" not in t and "{{" not in t]
        mauvais = [t[max(0, INTERDITS.search(t).start() - 40):INTERDITS.search(t).end() + 20] for t in modeles if INTERDITS.search(t)]
        check(not mauvais, "%s, %s : aucun mot de technicien dans le panneau %s" % (type_, nb, mauvais))
        accolades = [t[:60] for t in modeles if re.search(r"[{}]", t)]
        check(not accolades, "%s, %s : aucune accolade restante %s" % (type_, nb, accolades))
        noms = [l.get("name") for l in lignes]
        for _s, libelle, _u, _a in reglages_conseilles.SURVEILLES:
            check(libelle in noms and len(libelle) <= 26, "%s, %s : réglage fin « %s » dans le panneau" % (type_, nb, libelle))
        check("Nom" in noms and ("Repère calendrier" in noms) == (len(zones) > 1),
              "%s, %s : lignes « Nom » et « Repère calendrier » (repère masqué avec une seule zone)" % (type_, nb))
        cartes_zone = [c for v in conf["views"] if v["title"] == "Réglages" for c in v["cards"] if c.get("title") in (LONG, "Jour")]
        check(len(cartes_zone) >= 1, "%s, %s : une carte titrée par le nom de la zone" % (type_, nb))
        modele = [v for v in conf["views"] if v["title"] == "Modèle"][0]
        check(not any(l.get("name") == "Pertes k" for c in modele["cards"] for l in c.get("entities", []) if isinstance(l, dict)), "Modèle : « Pertes k » n'existe plus")
        aide = [v for v in conf["views"] if v["title"] == "Aide"][0]
        check(not [c for c in aide["cards"] if c.get("title") == textes_info.TITRE_DONNEES]
              and not any(textes_info.PIED_PREREQUIS in c["content"] for c in aide["cards"]), "Aide : ni carte « Ce qui vous sera demandé » ni pied « Vous pouvez arrêter ici »")

# Mêmes noms des réglages fins : ligne du panneau, carte d'avertissement, réparation.
carte = json.dumps(tableau.carte_reglages_bas(), ensure_ascii=False)
rep = reglages_conseilles.probleme({"cycle_min": 1, "fenetre_delta": 0.1, "fenetre_duree": 1, "attente_solaire": 1})[0]["marqueurs"]["liste"]
for _s, libelle, _u, _a in reglages_conseilles.SURVEILLES:
    check(libelle in carte and libelle in rep, "réglage fin « %s » : même nom dans la carte et la réparation" % libelle)
check("Cycle du régulateur" not in carte, "plus de « Cycle du régulateur »")

# Programme : une seule phrase sous le calendrier.
for plateforme, attendu in (("caldav", tableau.TEXTE_CALENDRIER_DISTANT), ("local_calendar", tableau.TEXTE_CALENDRIER)):
    v = [x for x in tableau.configuration_tableau({"options": TOUT, "calendrier_plateforme": plateforme}, [], ["Z1"])["views"] if x["title"] == "Programme"][0]
    check(any(c.get("content") == attendu for c in v["cards"]), "Programme (%s) : seulement la phrase prévue" % plateforme)
check(tableau.TEXTE_CALENDRIER == "Touchez un événement pour le modifier ou le supprimer.", "phrase du calendrier de l'application")

# Textes validés.
check(FR["config"]["error"]["securite_non_cochee"] == "Cochez la case pour continuer.", "securite_non_cochee")
check("journées de gaz" not in FR["issues"]["fuseau_different"]["description"], "fuseau_different sans « journées de gaz »")
check(FR["config"]["step"]["zones_choix"]["data_description"]["mode"] == "Chaque zone a sa propre semaine dans la grille.", "zones_choix : aide")
check(FR["options"]["step"]["mode"]["data_description"]["actif"] == "Cochée : l'intégration calcule sans rien commander. Un autre système peut continuer à piloter.", "mode de marche : aide")
check(FR["issues"]["moteur_pyscript_actif"]["title"] == "Deux systèmes commandent le chauffage en même temps", "titre de la réparation à deux chauffages")
check(textes_info.INTRO_DONNEES == "Des réponses exactes donnent des heures d'allumage justes."
      and "Toutes les décisions partent de cette mesure." in textes_info.LIGNE_THERMOMETRE, "textes des données demandées")
check("calendrier" not in FR["config"]["step"] and "{regle}" in FR["config"]["step"]["calendrier_choix"]["description"],
      "calendrier : une seule page (choix), plus de page d'explication")
check(FR["config"]["step"]["calendrier_choix"] == FR["options"]["step"]["calendrier_choix"], "calendrier_choix : assistant = Configurer")
check("{incompletes}" in FR["config"]["step"]["pieces_trouvees"]["description"] and
      "non proposées" not in FR["config"]["step"]["pieces_trouvees"]["description"], "pièces trouvées : bloc « non proposées » seulement s'il y en a")

# Réparations : ni mot de technicien ni flèche.
for cle, rep_ in FR["issues"].items():
    textes_rep = " ".join(valeurs_texte(rep_))
    check(not INTERDITS.search(textes_rep), "réparation %s : sans mot de technicien ni flèche" % cle)

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
