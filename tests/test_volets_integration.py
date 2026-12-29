"""Banc du pilotage des volets (module pur `volets_pur`) : matin, véto, action manuelle, été, hiver, nuage, absence, soir,
limites de mouvements. Horloge et monde simulés ; aucune importation de Home Assistant."""
import datetime as dt
import importlib.util
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "volets_pur.py")
spec = importlib.util.spec_from_file_location("volets_pur_teste", CHEMIN)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

TZ = dt.timezone(dt.timedelta(hours=2))
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


LAT, LON = 47.0, -1.5


def configuration(**extra):
    cfg = {"latitude": LAT, "longitude": LON, "heure_vie": "07:30", "heure_chambres": "09:00", "soir_avant_min": 30,
           "plafond_chaud": 24.0, "presence_choisie": False,
           "volets": {
               "cover.est": {"piece": "vie", "libelle": "Baie est", "vitrages": [[2.8, 100.0, 0.15]], "chambre": False,
                             "pilote": True, "ouvert_absence": True},
               "cover.ouest": {"piece": "vie", "libelle": "Baie ouest", "vitrages": [[4.6, 280.0, 0.15]], "chambre": False,
                               "pilote": True, "ouvert_absence": False},
               "cover.nuit": {"piece": "nuit", "libelle": "Fenêtre de la chambre", "vitrages": [[0.7, 100.0, 0.15]],
                              "chambre": True, "pilote": True, "ouvert_absence": False}}}
    cfg.update(extra)
    return cfg


class Monde:
    """Volets simulés : un ordre change l'état physique tout de suite."""

    def __init__(self, etat="open"):
        self.etats = {e: (etat, 100 if etat == "open" else 0) for e in configuration()["volets"]}
        self.memoire = {}
        self.ordres = []

    def poser(self, entite, etat):
        self.etats[entite] = (etat, 100 if etat == "open" else 0)

    def passe(self, cfg, maintenant, temperature, exterieur, maxi, mini, reel=True, nuages=10.0, absence=None,
              presence=False, confort=20.0, k=0.025, g=0.28):
        previsions = [(1.0, exterieur + 1), (3.0, maxi), (6.0, maxi), (12.0, mini), (24.0, maxi), (72.0, mini)]
        ent = {"maintenant": maintenant, "reel": reel, "etats": dict(self.etats), "confort": confort,
               "exterieur": exterieur, "previsions": previsions, "serie_nuages": [], "nuages": nuages,
               "presence": presence, "absence": absence or [],
               "pieces": {p: {"temperature": temperature, "k": k, "g_solaire": g, "apports_internes": 0.1, "cible": 20.0}
                          for p in ("vie", "nuit")}}
        cfg = dict(cfg)
        if "periode" not in cfg:
            cfg["periode"] = "chaude" if 6 <= maintenant.month <= 9 else "froide"      # période imposée : le choix automatique a son banc
        commandes, pub = vp.cycle(cfg, ent, self.memoire)
        for entite, service in commandes:
            self.ordres.append((maintenant, entite, service))
            self.poser(entite, "closed" if service == "close_cover" else "open")
        return commandes, pub


def t(mois, jour, h, m=0):
    return dt.datetime(2043, mois, jour, h, m, tzinfo=TZ)


print("--- Géométrie : soleil à midi en été, plein sud ---")
h, az = vp.position_soleil(t(6, 21, 14, 0), LAT, LON)
check(60 < h < 70 and 150 < az < 215, "hauteur %.0f° azimut %.0f°" % (h, az))
check(vp.exposition_geometrique([[1, 100.0, .15]], t(7, 15, 8, 0), LAT, LON), "fenêtre est exposée le matin")
check(not vp.exposition_geometrique([[1, 100.0, .15]], t(7, 15, 17, 0), LAT, LON), "fenêtre est plus exposée l'après-midi")
check(not vp.exposition_geometrique([[1, 280.0, .15]], t(1, 10, 6, 0), LAT, LON), "soleil sous 8° : rien")
check(vp.exposition([[2, 100.0, .15]], t(7, 15, 8, 0), 0.0, LAT, LON) > vp.exposition([[2, 100.0, .15]], t(7, 15, 8, 0), 100.0, LAT, LON),
      "les nuages réduisent l'apport")

print("--- Été : fermeture de la baie exposée, réouverture quand le soleil est passé ---")
cfg = configuration()
mo = Monde()
mo.passe(cfg, t(7, 15, 6, 0), 23.0, 24.0, 34.0, 22.0)
mo.memoire["volets"] = {}
cmd, pub = mo.passe(cfg, t(7, 15, 9, 0), 22.0, 30.0, 34.0, 22.0)
check(pub["periode"] == "chaude" and pub["plafond_confort"] == 23.0, "période chaude, plafond durci par la nuit chaude (23)")
check(("cover.est", "close_cover") in cmd and ("cover.nuit", "close_cover") in cmd, "matin : façade est fermée")
check(("cover.ouest", "close_cover") not in cmd, "façade ouest laissée ouverte le matin")
check(any("Fermeture de Baie est" in j["t"] and "°C prévus" in j["t"] for j in mo.memoire["journal"]), "journal en langage courant")
for e in mo.memoire["volets"].values():
    e["derniere_commande"] = None
cmd, _ = mo.passe(cfg, t(7, 15, 17, 0), 24.0, 31.0, 34.0, 22.0)
check(("cover.ouest", "close_cover") in cmd, "après-midi : façade ouest fermée")
check(("cover.est", "open_cover") in cmd, "façade est rouverte : le soleil est passé")

print("--- Nuage qui passe : pas de réouverture tant que le soleil est en face ---")
mo = Monde()
mo.passe(cfg, t(7, 15, 8, 0), 24.0, 30.0, 34.0, 22.0)
check(mo.etats["cover.est"][0] == "closed", "fermée au soleil")
for e in mo.memoire["volets"].values():
    e["derniere_commande"] = None
cmd, pub = mo.passe(cfg, t(7, 15, 8, 40), 24.0, 30.0, 34.0, 22.0, nuages=100.0)
check(("cover.est", "open_cover") not in cmd and mo.etats["cover.est"][0] == "closed", "ciel couvert : on reste fermé")

print("--- Période froide : le soleil entre, aucune fermeture pour lui ---")
mo = Monde()
cmd, pub = mo.passe(cfg, t(1, 10, 11, 0), 19.0, 4.0, 7.0, 2.0)
check(pub["periode"] == "froide" and pub["plafond_confort"] is None, "période froide, pas de plafond")
check(not [c for c in cmd if c[1] == "close_cover"], "aucun volet fermé")
cmd, _ = mo.passe(cfg, t(1, 10, 11, 5), 25.5, 4.0, 7.0, 2.0)
check(not [c for c in cmd if c[1] == "close_cover"], "même à 25,5 °C en période froide, aucun volet fermé pour le soleil")

print("--- Période réglée à la main ---")
mo = Monde()
cmd, pub = mo.passe(configuration(periode="chaude"), t(1, 10, 11, 0), 19.0, 4.0, 7.0, 2.0)
check(pub["periode"] == "chaude", "période réglée sur chaude")

print("--- Ouverture du matin : jamais avant l'heure réglée ---")
mo = Monde("closed")
cmd, _ = mo.passe(cfg, t(1, 12, 7, 30), 19.0, 4.0, 8.0, 1.0)
check(not cmd, "07:30 en janvier : rien avant le lever du soleil")
cmd, pub = mo.passe(cfg, t(1, 12, 10, 45), 19.0, 4.0, 8.0, 1.0)
ouverts = sorted(c[0] for c in cmd if c[1] == "open_cover")
check(ouverts == ["cover.est", "cover.nuit", "cover.ouest"], "pièces de vie et chambre ouvertes à 10:45")
mo = Monde("closed")
cmd, pub = mo.passe(configuration(heure_chambres="11:30"), t(1, 12, 10, 45), 19.0, 4.0, 8.0, 1.0)
check("cover.nuit" not in [c[0] for c in cmd] and "pas avant 11:30" in pub["volets"]["cover.nuit"]["motif"],
      "chambres : pas avant l'heure réglée")
cmd, _ = mo.passe(configuration(heure_chambres="11:30"), t(1, 12, 11, 40), 19.0, 4.0, 8.0, 1.0)
check(("cover.nuit", "open_cover") in cmd, "chambre ouverte après l'heure réglée")
mo.poser("cover.est", "closed")
mo.passe(cfg, t(1, 12, 13, 0), 19.0, 4.0, 8.0, 1.0)
mo.passe(cfg, t(1, 12, 16, 0), 19.0, 4.0, 8.0, 1.0)
check(mo.etats["cover.est"][0] == "closed", "volet refermé à la main : pas rouvert le même jour")

print("--- Matin d'été : la baie exposée reste fermée ---")
mo = Monde("closed")
cmd, pub = mo.passe(cfg, t(7, 16, 8, 0), 22.0, 24.0, 33.0, 21.0)
check(("cover.ouest", "open_cover") in cmd and "cover.est" not in [c[0] for c in cmd], "ouest ouvert, est reste fermé")

print("--- Action manuelle respectée 2 h ---")
mo = Monde()
mo.passe(cfg, t(7, 16, 10, 0), 24.0, 31.0, 34.0, 23.0)
check(mo.etats["cover.est"][0] == "closed", "fermé pour protection")
mo.poser("cover.est", "open")
cmd, pub = mo.passe(cfg, t(7, 16, 10, 30), 24.0, 31.0, 34.0, 23.0)
check("cover.est" not in [c[0] for c in cmd] and "bougé à la main" in pub["volets"]["cover.est"]["motif"], "geste détecté et respecté")
cmd, _ = mo.passe(cfg, t(7, 16, 12, 35), 24.0, 31.0, 34.0, 23.0)
check(("cover.est", "close_cover") in cmd, "après 2 h on reprend")
check(mo.memoire["volets"]["cover.est"].get("manuel_depuis") is not None, "geste noté")

print("--- Sans pilotage réel : aucun ordre, journal « aurait » ---")
mo = Monde()
cmd, pub = mo.passe(cfg, t(7, 17, 10, 0), 24.0, 31.0, 34.0, 23.0, reel=False)
check(cmd == [], "aucune commande")
check(any(j["t"].split(" ", 1)[1].startswith("Aurait fermé") for j in mo.memoire["journal"]), "journal « aurait fermé »")
mo.memoire["volets"]["cover.est"]["derniere_commande"] = None
cmd, _ = mo.passe(cfg, t(7, 17, 10, 5), 24.0, 31.0, 34.0, 23.0, reel=False)
check(cmd == [], "toujours rien un peu plus tard")

print("--- Véto du matin ---")
mo = Monde("closed")
mo.passe(cfg, t(7, 18, 8, 30), 21.0, 26.0, 33.0, 21.0)
mo.poser("cover.est", "open")
cmd, pub = mo.passe(cfg, t(7, 18, 8, 31), 21.0, 26.0, 33.0, 21.0)
check(("cover.est", "close_cover") in cmd, "première ouverture : refermée (véto)")
check("refermée" in pub["volets"]["cover.est"]["motif"], "motif explicite")
mo.poser("cover.est", "open")
cmd, pub = mo.passe(cfg, t(7, 18, 8, 32), 21.0, 26.0, 33.0, 21.0)
check(not cmd and "bougé à la main" in pub["volets"]["cover.est"]["motif"], "insistance : la main est rendue")
check(pub["volets"]["cover.est"]["veto_disponible"] is False, "véto consommé")
cmd, _ = mo.passe(cfg, t(7, 18, 10, 40), 21.0, 26.0, 33.0, 21.0)
check(("cover.est", "close_cover") in cmd, "reprise après 2 h")

print("--- Absence ---")
mo = Monde()
cmd, pub = mo.passe(cfg, t(1, 12, 11, 0), 19.0, 4.0, 8.0, 1.0, absence=["Zone A"])
fermes = sorted(c[0] for c in cmd)
check(fermes == ["cover.nuit", "cover.ouest"], "seul le volet coché reste ouvert : %s" % fermes)
cmd, _ = mo.passe(cfg, t(1, 12, 11, 30), 19.0, 4.0, 8.0, 1.0, absence=["Zone A"])
check(not cmd, "stable")
mo.poser("cover.ouest", "open")
mo.passe(cfg, t(1, 12, 11, 40), 19.0, 4.0, 8.0, 1.0, absence=["Zone A"])
mo.passe(cfg, t(1, 12, 14, 0), 19.0, 4.0, 8.0, 1.0, absence=["Zone A"])
check(mo.etats["cover.ouest"][0] == "closed", "action manuelle respectée puis volet refermé")
check(any("Absence" in j["t"] for j in mo.memoire["journal"]), "absence journalisée")

print("--- Soir ---")
cfg = configuration()
mo = Monde()
coucher = vp.coucher_soleil(t(1, 12, 12, 0), LAT, LON)
check(t(1, 12, 16, 0) < coucher < t(1, 12, 20, 0), "coucher en janvier vers %s" % coucher.strftime("%H:%M"))
cmd, pub = mo.passe(cfg, coucher - dt.timedelta(minutes=60), 21.0, 5.0, 8.0, 1.0)
check(not [c for c in cmd if c[1] == "close_cover"], "avant l'heure : rien")
cmd, pub = mo.passe(cfg, coucher - dt.timedelta(minutes=25), 21.0, 5.0, 8.0, 1.0)
check(len([c for c in cmd if c[1] == "close_cover"]) == 3, "coucher moins 30 min : tout est fermé")
cmd, _ = mo.passe(cfg, coucher - dt.timedelta(minutes=10), 21.0, 5.0, 8.0, 1.0)
check(not cmd, "une seule fois par soir")
mo.poser("cover.est", "open")
cmd, pub = mo.passe(cfg, coucher - dt.timedelta(minutes=5), 21.0, 5.0, 8.0, 1.0)
check("cover.est" not in [c[0] for c in cmd], "aucune ouverture automatique après la fermeture du soir")
mo = Monde()
mo.memoire["derniere_presence"] = vp.iso(coucher - dt.timedelta(hours=3))
cmd, _ = mo.passe(cfg, coucher - dt.timedelta(minutes=25), 21.0, 5.0, 8.0, 1.0)
check(not cmd and any("annulée" in j["t"] for j in mo.memoire["journal"]), "présence détectée : fermeture annulée")

print("--- Limites de mouvements ---")
mo = Monde()
mo.passe(cfg, t(7, 19, 9, 0), 24.0, 31.0, 34.0, 23.0)
mo.memoire["volets"]["cover.est"]["mouvements_jour"] = vp.MOUVEMENTS_MAX_JOUR
mo.memoire["volets"]["cover.est"]["derniere_commande"] = None
cmd, pub = mo.passe(cfg, t(7, 19, 19, 0), 24.0, 31.0, 34.0, 23.0)
check("cover.est" not in [c[0] for c in cmd] and "mouvements du jour" in pub["volets"]["cover.est"]["motif"], "12 mouvements au plus")
mo = Monde()
mo.passe(cfg, t(7, 19, 9, 0), 24.0, 31.0, 34.0, 23.0)
cmd, pub = mo.passe(cfg, t(7, 19, 9, 10), 24.0, 31.0, 34.0, 23.0)
check("délai entre mouvements" in pub["volets"]["cover.est"]["motif"] or not cmd, "20 min entre deux mouvements")

print("--- Volet indisponible ---")
mo = Monde()
mo.etats["cover.est"] = ("unavailable", None)
cmd, pub = mo.passe(cfg, t(7, 19, 9, 0), 24.0, 31.0, 34.0, 23.0)
check("cover.est" not in [c[0] for c in cmd] and any("indisponible" in j["t"] for j in mo.memoire["journal"]), "ignoré et noté")

print("--- Commande en cours ---")
mem = {"derniere_commande_volets": vp.iso(t(7, 19, 9, 0))}
check(vp.commande_en_cours(mem, t(7, 19, 9, 1)) and not vp.commande_en_cours(mem, t(7, 19, 9, 2)), "vrai 90 s")

print("--- Volets déclarés ---")
decl = vp.volets_declares([("p", "Pièce", {"fenetres": [{"surface": 2, "orientation": 90, "volet": "cover.a"},
                                                         {"surface": 1, "orientation": 90},
                                                         {"surface": 1, "orientation": 100, "volet": "cover.a",
                                                          "transmission_volet_ferme": 0.3}]})])
check(list(decl) == ["cover.a"] and len(decl["cover.a"]["vitrages"]) == 2, "volet regroupé, fenêtre sans volet ignorée")

print("--- Journal borné ---")
m = {}
for i in range(60):
    vp.journaliser(m, t(7, 19, 9, 0), "ligne %d" % i)
check(len(m["journal"]) == 40, "40 lignes au plus")

# Noms des interrupteurs de l'onglet Volets : 26 caractères au plus (téléphone tenu droit, aucune coupure), noms complets des chaînes.
check(all(len(vp.NOMS_COURTS[c]) <= 26 for c in vp.CLES_FONCTIONS), "onglet Volets : noms d'interrupteur de 26 caractères au plus")
noms = {c: n for c, n, _p in vp.FONCTIONS}
check(all(noms[c] == vp.NOMS_COURTS[c] for c in vp.CLES_FONCTIONS), "un seul nom par fonction")
for ligne in ("Fermer avant coucher (min)", "Ouverture pièces de vie", "Ouverture chambres", "Température maximale (°C)",
              "Pilotage réel des volets", "Volet en mouvement", "Mode du pilotage", "Piloter les volets"):
    check(len(ligne) <= 26, "onglet Volets : « %s » tient en 26 caractères" % ligne)
src = open(os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "tableau.py"), encoding="utf-8").read()
bloc = src[src.index("def _vue_volets"):]
check(all(len(m) <= 26 for m in __import__('re').findall(r'_ligne\([^\n]*?, "([^"]+)"\)', bloc.split('return {"title": "Volets"')[0])), "onglet Volets : tous les noms de ligne de 26 caractères au plus")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
