"""Banc de parité du pilotage des volets : les scénarios du banc du moteur privé, rejoués sur le module pur `volets_pur`,
puis les scénarios des fonctions des volets (régimes, horaires, fonctions activables, chaînes). Horloge et monde simulés ; aucune
importation de Home Assistant ; dates en 2043, heure de Paris (été et hiver)."""
import datetime as dt
import importlib.util
import math
import os
import sys
import zoneinfo

ICI = os.path.dirname(os.path.abspath(__file__))
CHEMIN = os.path.join(ICI, "..", "custom_components", "chauffage_predictif", "volets_pur.py")
spec = importlib.util.spec_from_file_location("volets_pur_parite", CHEMIN)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

PARIS = zoneinfo.ZoneInfo("Europe/Paris")
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and bool(cond)


LAT, LON = 47.0, -1.5

# Une maison de cinq pièces et sept volets (sud-est, nord-ouest, sud-ouest, ouest…), comme la maison de référence.
#   entité : (pièce, libellé, surface, azimut, chambre)
VOLETS = {
    "cover.vie_est": ("vie", "Baie du séjour", 2.8, 117.0, False),
    "cover.vie_ouest": ("vie", "Baie de la salle à manger", 4.6, 304.0, False),
    "cover.cuisine_baie": ("cuisine", "Baie de la cuisine", 1.33, 208.0, False),
    "cover.cuisine_fenetre": ("cuisine", "Fenêtre de la cuisine", 0.84, 293.0, False),
    "cover.chambre_a": ("chambre_a", "Chambre A", 0.66, 310.0, True),
    "cover.chambre_b": ("chambre_b", "Chambre B", 0.66, 120.0, True),
    "cover.bain": ("bain", "Salle de bain", 0.44, 310.0, False),
}
PIECES = ("vie", "cuisine", "chambre_a", "chambre_b", "bain")
NOMS = {"vie": "Séjour", "cuisine": "Cuisine", "chambre_a": "Chambre A", "chambre_b": "Chambre B", "bain": "Salle de bain"}
OUVERTS_ABSENCE = ("cover.vie_est", "cover.chambre_b")
TOUS = list(VOLETS)


def t(mois, jour, h, m=0, s=0):
    return dt.datetime(2043, mois, jour, h, m, s, tzinfo=PARIS)


def configuration(non_pilotes=(), **extra):
    volets = {}
    for entite, (piece, libelle, surface, azimut, chambre) in VOLETS.items():
        volets[entite] = {"piece": piece, "nom_piece": NOMS[piece], "libelle": libelle,
                          "vitrages": [[surface, azimut, 0.15]], "chambre": chambre,
                          "pilote": entite not in non_pilotes, "ouvert_absence": entite in OUVERTS_ABSENCE}
    cfg = {"latitude": LAT, "longitude": LON, "heure_vie": "07:30", "heure_chambres": "09:00", "soir_avant_min": 30,
           "plafond_chaud": 20.0, "presence_choisie": True, "volets": volets}
    cfg.update(extra)
    return cfg


class Monde:
    """Volets simulés : un ordre change l'état physique tout de suite (sauf demande contraire)."""

    def __init__(self, etat="open", **config):
        self.config = config
        self.etats = {e: (etat, 100 if etat == "open" else 0) for e in VOLETS}
        self.memoire = {}
        self.ordres = []
        self.cfg = configuration(**config)

    def poser(self, entite, etat):
        self.etats[entite] = (etat, 100 if etat == "open" else 0)

    def tous(self, etat):
        for e in VOLETS:
            self.poser(e, etat)

    def passe(self, maintenant, temperature=21.0, exterieur=10.0, maxi=14.0, mini=4.0, reel=True, nuages=10.0,
              absence=None, presence=False, confort=20.0, k=0.025, g=0.28, apports=0.1, cible=20.0, par_piece=None,
              cfg=None, previsions=None, secours=True, appliquer=True, jours=None, periode=None):
        """Un passage. Les prévisions viennent du secours à six échéances (comme le banc privé) sauf si `previsions`.
        `jours` : prévisions journalières ; `periode` : « auto », « chaude » ou « froide » ; sans réglage de période dans la
        configuration, les mois de juin à septembre sont en période chaude et les autres en période froide (réglage
        imposé : ces scénarios ne testent pas le choix automatique)."""
        par_piece = par_piece or {}
        pieces = {}
        for p in PIECES:
            infos = {"temperature": temperature, "k": k, "g_solaire": g, "apports_internes": apports, "cible": cible}
            infos.update(par_piece.get(p, {}))
            pieces[p] = infos
        snapshot = {}
        for h, v in ((1, exterieur + 1), (2, exterieur + 2), (3, maxi), (6, maxi), (12, mini), (24, maxi)):
            snapshot["meteo_prevision_%dh_temperature" % h] = v
        liste = previsions if previsions is not None else vp.previsions_horaires([], maintenant, secours=snapshot if secours else None)
        ent = {"maintenant": maintenant, "reel": reel, "etats": dict(self.etats), "confort": confort, "exterieur": exterieur,
               "previsions": liste, "serie_nuages": [], "nuages": nuages, "presence": presence, "absence": absence or [],
               "pieces": pieces, "previsions_jour": jours}
        cfg = dict(cfg or self.cfg)
        if periode is not None:
            cfg["periode"] = periode
        elif "periode" not in cfg and "saison" not in cfg:
            cfg["periode"] = "chaude" if 6 <= maintenant.month <= 9 else "froide"
        commandes, pub = vp.cycle(cfg, ent, self.memoire)
        if appliquer:
            for entite, service in commandes:
                self.ordres.append((maintenant, entite, service))
                self.poser(entite, "closed" if service == "close_cover" else "open")
        return commandes, pub

    def oublier_delais(self):
        for mv in self.memoire.get("volets", {}).values():
            mv["derniere_commande"] = None


def fermes(commandes):
    return sorted([c[0] for c in commandes if c[1] == "close_cover"])


def ouverts(commandes):
    return sorted([c[0] for c in commandes if c[1] == "open_cover"])


def journal(mo):
    return [j["t"] for j in mo.memoire.get("journal", [])]


# ============================================================================================ 1. soleil et horaires
print("--- Soleil : lever, coucher, heure locale ---")
h, az = vp.position_soleil(t(6, 21, 14, 0), LAT, LON)
check(60 < h < 70 and 150 < az < 215, "hauteur %.0f° azimut %.0f° à 14 h en été" % (h, az))
l_hiver, c_hiver = vp.lever_soleil(t(1, 12, 12), LAT, LON), vp.coucher_soleil(t(1, 12, 12), LAT, LON)
l_ete, c_ete = vp.lever_soleil(t(7, 15, 12), LAT, LON), vp.coucher_soleil(t(7, 15, 12), LAT, LON)
check(t(1, 12, 7, 45) < l_hiver < t(1, 12, 9, 30) and t(1, 12, 16, 45) < c_hiver < t(1, 12, 18, 30),
      "janvier : lever %s coucher %s (heure de Paris)" % (l_hiver.strftime("%H:%M"), c_hiver.strftime("%H:%M")))
check(t(7, 15, 5, 45) < l_ete < t(7, 15, 7, 30) and t(7, 15, 21, 0) < c_ete < t(7, 15, 22, 30),
      "juillet : lever %s coucher %s (heure d'été)" % (l_ete.strftime("%H:%M"), c_ete.strftime("%H:%M")))
check(vp.position_soleil(l_hiver, LAT, LON)[0] >= 0 > vp.position_soleil(l_hiver - dt.timedelta(minutes=5), LAT, LON)[0],
      "le lever est le premier instant où le soleil passe l'horizon")
check(vp.lever_soleil(t(6, 21, 12), 80.0, 0.0) == t(6, 21, 0), "soleil de minuit : levé dès minuit")
check(vp.lever_soleil(t(12, 21, 12), 80.0, 0.0) is None, "nuit polaire : pas de lever")

print("--- Série extérieure en un parcours = calcul pas à pas ---")


def temperature_prevue(previsions, exterieur_actuel, heures):
    """Calcul de référence du banc privé (interpolation par recherche)."""
    if not previsions:
        return exterieur_actuel
    precedent_h, precedent_t = 0.0, exterieur_actuel if exterieur_actuel is not None else previsions[0][1]
    for h_, t_ in previsions:
        if heures <= h_:
            if h_ == precedent_h:
                return t_
            part = (heures - precedent_h) / (h_ - precedent_h)
            return precedent_t + part * (t_ - precedent_t)
        precedent_h, precedent_t = h_, t_
    return previsions[-1][1]


prev = [(1.0, 10.0), (3.0, 14.0), (24.0, 8.0), (48.0, 2.0)]
serie = vp.serie_exterieure(prev, 6.0, 0.5, 144)
reference = [temperature_prevue(prev, 6.0, 0.5 * (e + 0.5)) for e in range(144)]
check(max(abs(a - b) for a, b in zip(serie, reference)) < 1e-9, "144 pas identiques")

print("--- Prévisions horaires lues jusqu'à 72 h, secours à six échéances ---")
debut = t(10, 12, 9)
liste = [{"datetime": (debut + dt.timedelta(hours=x)).astimezone(dt.timezone.utc).isoformat(), "temperature": 10.0 + x % 24 / 4}
         for x in range(0, 100)]
horaires = vp.previsions_horaires(liste, debut)
check(len(horaires) >= 70 and horaires[-1][0] <= 72.0, "%d points, dernier à %.1f h" % (len(horaires), horaires[-1][0]))
snap = {"meteo_prevision_%dh_temperature" % h_: 10.0 + h_ for h_ in (1, 2, 3, 6, 12, 24)}
secours = vp.previsions_horaires([], debut, secours=snap)
check([h_ for h_, _v in secours] == [1.0, 2.0, 3.0, 6.0, 12.0, 24.0] and secours[0][1] == 11.0, "météo horaire vide : six échéances de la collecte")
check(vp.previsions_horaires(None, debut, secours={}) == [] and vp.previsions_horaires([], debut) == [], "rien du tout : aucune prévision, sans erreur")
check(vp.previsions_horaires(liste, debut, secours=snap) == horaires, "la météo horaire a la priorité sur le secours")
mo = Monde()
_c, pub = mo.passe(t(10, 12, 11), temperature=21.0, exterieur=13.0, maxi=17.0, mini=6.7, par_piece={}, previsions=[], secours=False)
check(pub["periode"] in ("chaude", "froide") and pub["periode_raison"], "sans aucune prévision, une période est tout de même publiée (repli)")

# ============================================================================================ 2. protection solaire
print("--- ÉTÉ canicule : 30 °C dehors, nuit à 22 °C ---")
mo = Monde()
cmd, pub = mo.passe(t(7, 15, 9, 0), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0)
check(pub["periode"] == "chaude", "période chaude")
check(pub["plafond_confort"] == 19.0 and pub["plafond_durci_nuit_chaude"], "plafond durci à 19 °C (nuit à 22 °C : pas de purge)")
check("cover.vie_est" in fermes(cmd) and "cover.chambre_b" in fermes(cmd), "matin : baie du séjour et chambre B (est) fermées")
check("cover.vie_ouest" not in fermes(cmd), "salle à manger (nord-ouest) laissée ouverte le matin")
check(all(c[1] in ("close_cover", "open_cover") for c in cmd), "seuls des ordres de volets")
mo.oublier_delais()
cmd, pub = mo.passe(t(7, 15, 17, 0), temperature=24.0, exterieur=31.0, maxi=34.0, mini=22.0)
check("cover.vie_ouest" in fermes(cmd), "après-midi : salle à manger fermée")
check(pub["volets"]["cover.vie_est"]["expose"] is False, "le séjour n'est plus exposé l'après-midi")
check("cover.vie_est" in ouverts(cmd), "séjour rouvert : le soleil est passé")

print("--- PÉRIODE FROIDE et ensoleillée : aucune fermeture pour le soleil ---")
mo = Monde()
cmd, pub = mo.passe(t(1, 10, 11, 0), temperature=19.0, exterieur=4.0, maxi=7.0, mini=2.0)
check(pub["periode"] == "froide" and pub["plafond_confort"] is None, "période froide, aucun plafond")
check(fermes(cmd) == [], "aucun volet fermé")
check(pub["volets"]["cover.vie_est"]["gains_souhaites"] is True, "apport solaire souhaité")
mo = Monde()
fermetures_jour = []
for pas in range(0, 10 * 6):
    maintenant = t(1, 20, 7, 0) + dt.timedelta(minutes=10 * pas)
    cmd, pub = mo.passe(maintenant, temperature=19.0 + pas * 0.02, exterieur=-2.0, maxi=3.0, mini=-4.0, nuages=0.0, g=0.28)
    fermetures_jour += fermes(cmd)
check(fermetures_jour == [], "journée d'hiver ensoleillée à -2 °C : aucun volet fermé de 7 h à 17 h")
check(mo.etats["cover.vie_est"][0] == "open" and mo.etats["cover.vie_ouest"][0] == "open", "les baies restent ouvertes")

print("--- PÉRIODE FROIDE : pièce à 24 °C et consigne à 20 °C, le soleil entre quand même (écart voulu avec le moteur privé) ---")
mo = Monde()
cmd, pub = mo.passe(t(1, 10, 11, 0), temperature=24.0, exterieur=4.0, maxi=7.0, mini=2.0, cible=20.0, confort=20.0)
check(fermes(cmd) == [] and pub["protections_actives"] == [] and pub["nombre_protections"] == 0,
      "hiver ensoleillé, pièce à 24 °C, consigne 20 °C : aucune fermeture (le moteur privé fermerait près de son plafond d'hiver)")
mo = Monde()
cmd, pub = mo.passe(t(1, 10, 11, 0), temperature=27.0, exterieur=4.0, maxi=7.0, mini=2.0, cible=20.0)
check(fermes(cmd) == [], "même à 27 °C en période froide : aucune fermeture pour le soleil")

print("--- ÉTÉ chaud : fermeture avant l'arrivée du soleil, réouverture après ---")
mo = Monde()
fermeture_est = reouverture_est = None
expose_debut = expose_fin = None
for pas in range(0, 15 * 12):
    maintenant = t(7, 14, 6, 0) + dt.timedelta(minutes=5 * pas)
    exposee = vp.exposition_geometrique([[2.8, 117.0, 0.15]], maintenant, LAT, LON)
    if exposee and expose_debut is None:
        expose_debut = maintenant
    if not exposee and expose_debut is not None and expose_fin is None:
        expose_fin = maintenant
    cmd, _p = mo.passe(maintenant, temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, nuages=5.0)
    if "cover.vie_est" in fermes(cmd) and fermeture_est is None:
        fermeture_est = maintenant
    if "cover.vie_est" in ouverts(cmd) and fermeture_est is not None and reouverture_est is None:
        reouverture_est = maintenant
print("   exposé de %s à %s ; fermé à %s ; rouvert à %s" % (expose_debut.strftime("%H:%M"), expose_fin.strftime("%H:%M"),
      fermeture_est.strftime("%H:%M") if fermeture_est else "-", reouverture_est.strftime("%H:%M") if reouverture_est else "-"))
check(fermeture_est is not None and fermeture_est <= expose_debut, "fermé avant (ou à) l'arrivée du soleil sur la façade")
check(fermeture_est >= expose_debut - dt.timedelta(minutes=40), "pas plus de 40 min avant")
check(reouverture_est is not None and reouverture_est >= expose_fin and reouverture_est <= expose_fin + dt.timedelta(minutes=30),
      "rouvert une fois le soleil passé")

print("--- Réglages de la période : nouveau nom, ancien nom ---")
check(vp.periode_choisie({}) == "auto" and vp.periode_choisie({"periode": "chaude"}) == "chaude" and vp.periode_choisie({"periode": "froide"}) == "froide",
      "période : auto par défaut, chaude, froide")
check(vp.periode_choisie({"saison": "ete"}) == "chaude" and vp.periode_choisie({"saison": "hiver"}) == "froide"
      and vp.periode_choisie({"saison": "auto"}) == "auto" and vp.periode_choisie({"periode": "n'importe quoi"}) == "auto",
      "ancienne option saison encore lue, valeur inconnue : automatique")
check(vp.plafond_chaud({}) == 20.0 and vp.plafond_chaud({"plafond_ete": 24.0}) == 24.0 and vp.plafond_chaud({"plafond_chaud": 22.0, "plafond_ete": 24.0}) == 22.0
      and vp.plafond_chaud({"plafond_hiver": 25.0}) == 20.0, "plafond de période chaude : 20 °C par défaut, ancien nom lu, plafond d'hiver ignoré")
check(vp.ECART_MIN_PROTECTION_C == 2.0 and vp.plafond_chaud({}, 20.5) == 22.5 and vp.plafond_chaud({"plafond_chaud": 24.0}, 20.5) == 24.0
      and vp.plafond_chaud({"plafond_chaud": 22.5}, 21.5) == 23.5 and vp.plafond_chaud({"plafond_chaud": 23.5}, 19.0) == 23.5
      and vp.plafond_chaud({"plafond_chaud": 21.0, "confort": 20.5}) == 22.5 and vp.plafond_chaud({}, 17.0) == 20.0
      and vp.plafond_minimum(None) is None and vp.plafond_minimum_arrondi(20.3) == 22.5 and vp.plafond_minimum_arrondi(21.5) == 23.5,
      "température d'activation : au moins Confort + 2 °C, départ max(20, Confort + 2), arrondi au pas de 0,5")

print("--- Choix automatique de la période : prévisions journalières ---")


def jours_chauds(debut, maxis, minis):
    """Prévisions journalières à partir de `debut` (heure de Paris, minuit) : un jour par maximum donné."""
    liste = []
    for rang, (maxi, mini) in enumerate(zip(maxis, minis)):
        jour = (debut + dt.timedelta(days=rang)).replace(hour=0, minute=0)
        liste.append({"datetime": jour.isoformat(), "temperature": maxi, "templow": mini})
    return liste


def periode_auto(jours, quand=None, mo=None, **kw):
    mo = mo or Monde()
    _c, pub = mo.passe(quand or t(5, 18, 11, 0), periode="auto", jours=jours, **kw)
    return pub, mo


CTX_NEUTRE = dict(temperature=21.0, exterieur=15.0, maxi=18.0, mini=9.0)
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 27, 22], [18, 18, 12]), **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "2 jours à plus de 25 °C" in pub["periode_raison"] and "nuits à 18 °C" in pub["periode_raison"],
      "2 jours à 27 °C, nuits à 18 °C : période chaude (« %s »)" % pub["periode_raison"])
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [22, 27, 28, 27], [12, 18, 19, 18]), **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "3 jours" in pub["periode_raison"] and "à partir de demain" in pub["periode_raison"],
      "jours chauds à partir de demain : « %s »" % pub["periode_raison"])
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 27, 22], [12, 12, 10]), **CTX_NEUTRE)
check(pub["periode"] == "froide", "2 jours à 27 °C mais nuits à 12 °C : période froide (la maison redescend la nuit)")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 22, 27], [18, 12, 18]), **CTX_NEUTRE)
check(pub["periode"] == "chaude", "deux jours chauds non consécutifs : période chaude")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 22, 21], [18, 12, 12]), **CTX_NEUTRE)
check(pub["periode"] == "froide", "un seul jour à 27 °C, nuit chaude : période froide")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [20, 22, 31], [10, 14, 10]), **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "31 °C" in pub["periode_raison"] and "mercredi" in pub["periode_raison"],
      "un jour à 31 °C : période chaude (« %s »)" % pub["periode_raison"])
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [20, 29, 22], [10, 14, 10]), **CTX_NEUTRE)
check(pub["periode"] == "froide", "un jour à 29 °C : période froide")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [20] * 10 + [27, 28], [10] * 10 + [18, 18]), **CTX_NEUTRE)
check(pub["periode"] == "chaude", "la chaleur annoncée dans dix jours est vue")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [20] * 14 + [31], [10] * 15), **CTX_NEUTRE)
check(pub["periode"] == "froide", "au-delà de 14 jours : ignoré")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 27], [18, 18]), quand=t(5, 18, 11, 0), **CTX_NEUTRE)
restants = vp.jours_prevus(jours_chauds(t(5, 18, 0) - dt.timedelta(days=3), [31, 30, 20, 27, 27], [20, 20, 10, 18, 18]), t(5, 18, 11, 0))
check(len(restants) == 2 and restants[0]["maxi"] == 27.0, "les jours déjà passés des prévisions sont écartés")
pub, _m = periode_auto(jours_chauds(t(5, 18, 0), [27, 27, 22], [18, 18, 12]), **CTX_NEUTRE)
check(pub["periode"] == "chaude", "le minimum de la nuit se lit sur le jour ou sur le lendemain : le plus doux compte")
pub, _m = periode_auto(None, **CTX_NEUTRE)
check(pub["periode"] == "froide" and "indisponible" in pub["periode_raison"], "sans prévisions journalières ni mesures : période froide, dit pourquoi")
check(pub["periode_choisie"] == "auto", "choix publié")

print("--- Choix automatique : mesures ---")
mo = Monde()
for jour in (16, 17):
    mo.passe(t(5, jour, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
_c, pub = mo.passe(t(5, 18, 15, 0), periode="auto", temperature=24.0, exterieur=26.0, maxi=18.0, mini=9.0)
check(pub["periode"] == "chaude" and "mesurés" in pub["periode_raison"], "extérieur au-dessus de 25 °C trois jours de suite et pièce à 24 °C > 20 : chaude (« %s »)" % pub["periode_raison"])
mo = Monde()
for jour in (16, 17):
    mo.passe(t(5, jour, 15, 0), periode="auto", temperature=19.0, exterieur=27.0, maxi=18.0, mini=9.0)
_c, pub = mo.passe(t(5, 18, 15, 0), periode="auto", temperature=19.0, exterieur=26.0, maxi=18.0, mini=9.0)
check(pub["periode"] == "froide", "extérieur chaud mais pièce sous le plafond de 20 °C : froide")
mo = Monde()
mo.passe(t(5, 17, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
_c, pub = mo.passe(t(5, 18, 15, 0), periode="auto", temperature=24.0, exterieur=20.0, maxi=18.0, mini=9.0)
check(pub["periode"] == "froide", "un seul jour sur trois au-dessus de 25 °C : froide")
mo = Monde()
mo.passe(t(5, 16, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
_c, pub = mo.passe(t(5, 18, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
check(pub["periode"] == "chaude", "deux jours sur les trois derniers (l'un d'eux sans mesure) : chaude")
mo = Monde()
mo.passe(t(5, 14, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
_c, pub = mo.passe(t(5, 18, 15, 0), periode="auto", temperature=24.0, exterieur=27.0, maxi=18.0, mini=9.0)
check(pub["periode"] == "froide", "un jour chaud il y a quatre jours : trop ancien")

print("--- Sortie de la période chaude : hystérésis ---")
chaud = jours_chauds(t(5, 18, 0), [27, 27], [18, 18])
mo = Monde()
_c, pub = mo.passe(t(5, 18, 11, 0), periode="auto", jours=chaud, **CTX_NEUTRE)
check(pub["periode"] == "chaude", "départ : période chaude")
frais = jours_chauds(t(5, 19, 0), [20, 19, 18, 18, 18, 18], [10, 10, 10, 10, 10, 10])
_c, pub = mo.passe(t(5, 19, 11, 0), periode="auto", jours=frais, **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "maintenue" in pub["periode_raison"], "critères faux depuis 24 h seulement : on reste en chaude (« %s »)" % pub["periode_raison"])
frais = jours_chauds(t(5, 20, 0), [20, 19, 18, 18, 18, 18], [10, 10, 10, 10, 10, 10])
_c, pub = mo.passe(t(5, 20, 10, 59), periode="auto", jours=frais, **CTX_NEUTRE)
check(pub["periode"] == "chaude", "juste avant 48 h : toujours chaude")
_c, pub = mo.passe(t(5, 20, 11, 1), periode="auto", jours=frais, **CTX_NEUTRE)
check(pub["periode"] == "froide", "48 h sans critère et aucun jour à 25 °C dans les 5 jours : retour en froide (« %s »)" % pub["periode_raison"])
mo2 = Monde()
mo2.passe(t(5, 18, 11, 0), periode="auto", jours=chaud, **CTX_NEUTRE)
mo2.memoire["periode"]["dernier_critere"] = vp.iso(t(5, 18, 11, 0))
tiede = jours_chauds(t(5, 20, 0), [20, 19, 18, 26, 18, 18], [10, 10, 10, 10, 10, 10])
_c, pub = mo2.passe(t(5, 20, 11, 1), periode="auto", jours=tiede, **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "encore prévu" in pub["periode_raison"], "un jour à 26 °C est prévu dans les 5 jours : on reste en chaude (« %s »)" % pub["periode_raison"])
lointain = jours_chauds(t(5, 20, 0), [20, 19, 18, 18, 18, 18, 18, 26], [10] * 8)
_c, pub = mo2.passe(t(5, 20, 11, 2), periode="auto", jours=lointain, **CTX_NEUTRE)
check(pub["periode"] == "froide", "un jour à 26 °C dans sept jours : au-delà des 5 jours, retour en froide")
check(any("Période chaude" in x for x in journal(mo)) and any("Période froide" in x for x in journal(mo)), "les deux changements sont au journal")
mo = Monde()
mo.passe(t(5, 18, 11, 0), periode="auto", jours=chaud, **CTX_NEUTRE)
for _ in range(3):
    mo.passe(t(5, 18, 11, 10), periode="auto", jours=None, **CTX_NEUTRE)
check(mo.memoire["periode"]["valeur"] == "chaude", "prévisions devenues indisponibles : pas de retour au froid sans mesures de 48 h")
mo = Monde()
_c, pub = mo.passe(t(5, 18, 11, 0), periode="froide", jours=chaud, **CTX_NEUTRE)
check(pub["periode"] == "froide" and "réglée" in pub["periode_raison"], "période réglée sur froide : imposée malgré la chaleur annoncée")
_c, pub = mo.passe(t(5, 18, 11, 5), periode="chaude", jours=None, **CTX_NEUTRE)
check(pub["periode"] == "chaude", "période réglée sur chaude : imposée")
_c, pub = mo.passe(t(5, 18, 11, 10), periode="auto", jours=None, **CTX_NEUTRE)
check(pub["periode"] == "chaude" and "maintenue" in pub["periode_raison"], "retour en automatique : l'hystérésis de 48 h s'applique depuis le réglage")

print("--- Nuit chaude : plafond de période chaude durci ---")
mo = Monde()
_c, pub = mo.passe(t(7, 20, 10, 0), temperature=22.0, exterieur=28.0, maxi=33.0, mini=21.0)
check(pub["plafond_confort"] == 19.0 and pub["plafond_durci_nuit_chaude"], "nuit à 21 °C : plafond 20 - 1 = 19")
mo = Monde()
_c, pub = mo.passe(t(7, 20, 10, 0), temperature=22.0, exterieur=28.0, maxi=33.0, mini=17.0)
check(pub["plafond_confort"] == 20.0 and not pub["plafond_durci_nuit_chaude"], "nuit à 17 °C : plafond normal")
mo = Monde()
_c, pub = mo.passe(t(7, 20, 10, 0), temperature=22.0, exterieur=28.0, maxi=33.0, mini=21.0, periode="froide")
check(pub["plafond_confort"] is None and not pub["plafond_durci_nuit_chaude"], "période froide : pas de plafond, la nuit chaude ne durcit rien")
mo = Monde()
ancien = configuration()
ancien.pop("plafond_chaud")
ancien["plafond_ete"] = 24.0
_c, pub = mo.passe(t(7, 20, 10, 0), temperature=22.0, exterieur=28.0, maxi=33.0, mini=17.0, cfg=ancien)
check(pub["plafond_confort"] == 24.0, "ancien réglage « plafond d'été » encore lu")

print("--- Une période Éco ne change rien à la période ---")
mo = Monde()
cmd, pub = mo.passe(t(10, 9, 9, 3), temperature=19.24, exterieur=13.0, maxi=17.0, mini=10.0, k=0.0226, apports=0.06, cible=15.5)
check(pub["periode"] == "froide" and fermes(cmd) == [], "octobre, Éco en cours : période froide, baies du séjour ouvertes à 19,2 °C")
mo2 = Monde()
_c, pub2 = mo2.passe(t(10, 9, 9, 3), temperature=19.24, exterieur=13.0, maxi=17.0, mini=10.0, k=0.0226, apports=0.06, cible=20.0)
check(pub2["periode"] == pub["periode"], "la consigne du moment est sans effet sur la période")
mo = Monde()
cmd, pub = mo.passe(t(10, 9, 9, 3), temperature=24.1, exterieur=13.0, maxi=17.0, mini=10.0, k=0.0226, apports=0.06, cible=15.5)
check(fermes(cmd) == [], "période froide, 24,1 °C : aucun volet fermé (plus de plafond d'hiver)")
mo = Monde()
cmd, pub = mo.passe(t(10, 9, 9, 3), temperature=24.0, exterieur=26.0, maxi=30.0, mini=19.0, k=0.0226, apports=0.06, periode="chaude")
check(pub["periode"] == "chaude" and "cover.vie_est" in fermes(cmd), "période chaude réglée : le séjour exposé est protégé")

print("--- Horizon de la prévision : 12 h en période chaude ---")
previsions_ciel = [{"datetime": (t(1, 12, 10, 0) + dt.timedelta(hours=x)).isoformat(), "cloud_coverage": 0} for x in range(0, 26)]
serie_ciel = vp.nebulosite_horaire(previsions_ciel, t(1, 12, 10, 0))
vitrages = [[2.8, 117.0, 0.15], [4.6, 304.0, 0.15]]
piece = {"temperature": 19.0, "k": 0.025, "g_solaire": 0.6, "apports_internes": 0.06}
m3 = vp.maximum_prevu(piece, vitrages, [1.0, 1.0], t(1, 12, 10, 0), [(1.0, 9.0), (3.0, 9.0), (12.0, 2.0)], 5.0, 0.0,
                      3.0, serie_ciel, LAT, LON)
m12 = vp.maximum_prevu(piece, vitrages, [1.0, 1.0], t(1, 12, 10, 0), [(1.0, 9.0), (3.0, 9.0), (12.0, 2.0)], 5.0, 0.0,
                       vp.HORIZON_PREVISION_H, serie_ciel, LAT, LON)
check(m3[1] <= t(1, 12, 13, 0) and m12[1] > t(1, 12, 13, 0), "un horizon de 3 h voit moins loin que celui de 12 h de la période chaude")
sans = vp.maximum_prevu(piece, vitrages, [1.0, 1.0], t(1, 12, 10, 0), [(1.0, 9.0), (3.0, 9.0), (12.0, 2.0)], 5.0, 0.0,
                        vp.HORIZON_PREVISION_H, [], LAT, LON)
check(sans[1] <= t(1, 12, 11, 15), "sans nébulosité prévue, aucun soleil supposé au-delà de l'heure qui vient")

# ============================================================================================ 3. période de toutes les pièces
print("--- Une seule période pour toute la maison, pièces pilotées ou non ---")
mo = Monde(non_pilotes=[e for e in VOLETS if VOLETS[e][0] != "vie"])
_c, pub = mo.passe(t(1, 10, 11, 0), temperature=19.0, exterieur=4.0, maxi=7.0, mini=2.0)
check("regimes_par_piece" not in pub and "saison" not in pub and pub["periode"] == "froide", "plus de régime par pièce ni de saison publiés")
check(sorted(pub["volets"]) == ["cover.vie_est", "cover.vie_ouest"], "seuls les volets pilotés ont une décision")
mo = Monde()
_c, pub = mo.passe(t(7, 20, 12, 0), temperature=22.7, exterieur=27.6, maxi=26.0, mini=16.0, cfg=configuration(suivent_maison=["bain"]))
check(all(d["periode"] == "chaude" for d in pub["volets"].values()), "la salle de bain n'a plus de période à elle")

# ============================================================================================ 4. ouverture du matin
print("--- Ouverture du matin : jamais avant le lever du soleil, jamais avant l'heure réglée ---")
lever = vp.lever_soleil(t(1, 12, 12), LAT, LON)
mo = Monde("closed")
cfg_matin = configuration(heure_chambres="10:30")
cmd, pub = mo.passe(lever - dt.timedelta(minutes=10), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, cfg=cfg_matin)
check(cmd == [] and "nuit" in pub["volets"]["cover.vie_est"]["motif"], "10 min avant le lever : rien (%s)" % pub["volets"]["cover.vie_est"]["motif"])
cmd, pub = mo.passe(lever + dt.timedelta(minutes=5), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, cfg=cfg_matin)
check(ouverts(cmd) == sorted(["cover.vie_est", "cover.vie_ouest", "cover.cuisine_baie", "cover.cuisine_fenetre", "cover.bain"]),
      "lever après l'heure minimale (7 h 30) : les pièces de vie s'ouvrent au lever, pas les chambres (10 h 30)")
cmd, pub = mo.passe(t(1, 12, 10, 35), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, cfg=cfg_matin)
check(ouverts(cmd) == ["cover.chambre_a", "cover.chambre_b"], "les chambres s'ouvrent à l'heure des chambres")

mo = Monde("closed")
lever_ete = vp.lever_soleil(t(7, 15, 12), LAT, LON)
cfg_hiver = configuration(periode="froide")
cmd, pub = mo.passe(t(7, 15, 7, 0), temperature=19.0, exterieur=15.0, maxi=22.0, mini=12.0, cfg=cfg_hiver)
check(lever_ete < t(7, 15, 7, 0) and cmd == [] and "pas avant 07:30" in pub["volets"]["cover.vie_est"]["motif"],
      "soleil levé avant l'heure minimale : rien avant 7 h 30")
cmd, _p = mo.passe(t(7, 15, 7, 31), temperature=19.0, exterieur=15.0, maxi=22.0, mini=12.0, cfg=cfg_hiver)
check("cover.vie_est" in ouverts(cmd), "ouverture à l'heure minimale quand le soleil est déjà levé")

print("--- Matin d'été : la baie exposée reste fermée ---")
mo = Monde("closed")
cmd, pub = mo.passe(t(7, 16, 8, 0), temperature=22.0, exterieur=24.0, maxi=33.0, mini=21.0)
check("cover.vie_ouest" in ouverts(cmd) and "cover.vie_est" not in ouverts(cmd), "séjour (sud-est) reste fermé, salle à manger ouverte")

print("--- Lever du soleil en régime été : pas d'aller-retour sur la baie sud-est ---")
mo = Monde("closed", heure_vie="06:00")
cmd, pub = mo.passe(lever_ete + dt.timedelta(minutes=40), temperature=22.0, exterieur=20.0, maxi=31.0, mini=19.0,
                    cfg=configuration(heure_vie="06:00"))
check("cover.vie_est" not in ouverts(cmd) and "2 h" in pub["volets"]["cover.vie_est"]["motif"], "baie sud-est non ouverte : le soleil y arrive bientôt")
check("cover.vie_ouest" in ouverts(cmd), "la salle à manger s'ouvre normalement")

print("--- Volet refermé à la main : pas rouvert le même jour ---")
mo = Monde("closed")
mo.passe(t(1, 12, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
mo.passe(t(1, 12, 11, 40), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
mo.poser("cover.vie_est", "closed")
mo.passe(t(1, 12, 13, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
mo.passe(t(1, 12, 16, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
check(mo.etats["cover.vie_est"][0] == "closed", "refermé à 13 h, toujours fermé à 16 h")

print("--- Volet non piloté : le module n'y touche pas ---")
mo = Monde("closed", non_pilotes=["cover.chambre_b"])
cmd, pub = mo.passe(t(1, 13, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
check("cover.chambre_b" not in [c[0] for c in cmd] and "cover.chambre_b" not in pub["volets"] and "cover.chambre_a" in ouverts(cmd),
      "chambre B non pilotée ignorée, les autres gérées")

# ============================================================================================ 5. gestes de la main, véto
print("--- Action manuelle respectée 2 h ---")
mo = Monde()
mo.passe(t(7, 16, 10, 0), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0)
check(mo.etats["cover.vie_est"][0] == "closed", "séjour fermé pour protection")
mo.poser("cover.vie_est", "open")
cmd, pub = mo.passe(t(7, 16, 10, 30), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0)
check("manuelle" in pub["volets"]["cover.vie_est"]["motif"] and "cover.vie_est" not in [c[0] for c in cmd], "geste détecté et respecté")
cmd, _p = mo.passe(t(7, 16, 12, 35), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0)
check("cover.vie_est" in fermes(cmd), "reprise de la main après 2 h")

print("--- Sans pilotage réel : aucun ordre, journal « aurait » ---")
mo = Monde()
cmd, _p = mo.passe(t(7, 17, 10, 0), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0, reel=False)
check(cmd == [] and any(x.split(" ", 1)[1].startswith("Aurait fermé") for x in journal(mo)), "journal « aurait fermé », aucun ordre")
mo.oublier_delais()
cmd, _p = mo.passe(t(7, 17, 10, 5), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0, reel=False)
check(cmd == [], "toujours rien un peu plus tard")

print("--- Véto du matin ---")
mo = Monde("closed")
mo.passe(t(7, 18, 8, 30), temperature=21.0, exterieur=26.0, maxi=33.0, mini=21.0)
mo.poser("cover.vie_est", "open")
cmd, pub = mo.passe(t(7, 18, 8, 31), temperature=21.0, exterieur=26.0, maxi=33.0, mini=21.0)
check("cover.vie_est" in fermes(cmd) and "refermée" in pub["volets"]["cover.vie_est"]["motif"], "première ouverture : refermée (véto)")
mo.poser("cover.vie_est", "open")
cmd, pub = mo.passe(t(7, 18, 8, 32), temperature=21.0, exterieur=26.0, maxi=33.0, mini=21.0)
check("cover.vie_est" not in [c[0] for c in cmd] and "action manuelle" in pub["volets"]["cover.vie_est"]["motif"],
      "insistance : la main est rendue")
check(pub["volets"]["cover.vie_est"]["veto_disponible"] is False and pub["volets"]["cover.vie_est"]["ouvertures_externes_du_jour"] == 2,
      "véto consommé, deux ouvertures comptées")
cmd, _p = mo.passe(t(7, 18, 10, 40), temperature=21.0, exterieur=26.0, maxi=33.0, mini=21.0)
check("cover.vie_est" in fermes(cmd), "reprise après 2 h")

print("--- Hors du matin : aucun véto ---")
mo = Monde("closed")
mo.passe(t(7, 18, 17, 0), temperature=24.0, exterieur=30.0, maxi=34.0, mini=22.0)
mo.poser("cover.vie_ouest", "open")
mo.memoire["jour_ouverture"] = "2043-07-18"
mo.memoire["ouverture_matin"] = vp.iso(t(7, 18, 8, 0))
cmd, pub = mo.passe(t(7, 18, 17, 1), temperature=24.0, exterieur=30.0, maxi=34.0, mini=22.0)
check("cover.vie_ouest" not in [c[0] for c in cmd] and "action manuelle" in pub["volets"]["cover.vie_ouest"]["motif"],
      "ouverture à la main en pleine chaleur l'après-midi : respectée tout de suite")

print("--- Fermeture manuelle respectée ---")
mo = Monde()
mo.passe(t(7, 19, 12, 0), temperature=21.0, exterieur=24.0, maxi=26.0, mini=15.0)
mo.poser("cover.chambre_a", "closed")
mo.passe(t(7, 19, 12, 5), temperature=21.0, exterieur=24.0, maxi=26.0, mini=15.0)
check(any("fermé à la main" in x for x in journal(mo)), "fermeture à la main notée")

print("--- Course du volet (opening) : aucune fausse action ---")
mo = Monde("closed")
cfg_sans_matin = configuration(fonctions={"matin": False})
mo.passe(t(7, 19, 10, 0), temperature=22.0, exterieur=28.0, maxi=33.0, mini=21.0, cfg=cfg_sans_matin)
mo.etats["cover.vie_ouest"] = ("opening", 50)
cmd, pub = mo.passe(t(7, 19, 10, 1), temperature=22.0, exterieur=28.0, maxi=33.0, mini=21.0, cfg=cfg_sans_matin)
check(pub["volets"]["cover.vie_ouest"]["etat"] == "mouvement" and not any("fermé à la main" in x for x in journal(mo)),
      "état transitoire reconnu, rien conclu")
mo.poser("cover.vie_ouest", "open")
mo.passe(t(7, 19, 10, 2), temperature=22.0, exterieur=28.0, maxi=33.0, mini=21.0, cfg=cfg_sans_matin)
check(any("ouvert pour la montée du matin" in x or "ouvert à la main" in x for x in journal(mo)), "ouverture détectée à la fin de la course")

print("--- Simulation sur une journée : aucune fausse action manuelle ---")
mo = Monde()
for pas in range(40):
    mo.passe(t(7, 20, 9, 0) + dt.timedelta(minutes=15 * pas), temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, reel=False)
check(not any("à la main" in x for x in journal(mo)), "aucune fausse action manuelle")
check(len([x for x in journal(mo) if "Aurait fermé" in x]) >= 3, "les volets exposés sont fermés (simulés) au fil de la journée")
check(len([x for x in journal(mo) if "Aurait ouvert" in x]) >= 1, "et rouverts quand le soleil est passé")
check(all(e[0] == "open" for e in mo.etats.values()), "l'état physique n'est jamais modifié")

print("--- Nuage de passage ---")
mo = Monde()
mo.passe(t(7, 21, 9, 0), temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, nuages=10.0)
check(mo.etats["cover.vie_est"][0] == "closed", "ciel clair : séjour fermé")
mo.oublier_delais()
cmd, pub = mo.passe(t(7, 21, 9, 25), temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, nuages=95.0)
check(mo.etats["cover.vie_est"][0] == "closed" and pub["volets"]["cover.vie_est"]["expose"] is True, "le volet ne rouvre pas pour un nuage")
mo.oublier_delais()
cmd, _p = mo.passe(t(7, 21, 17, 0), temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, nuages=10.0)
check("cover.vie_est" in ouverts(cmd), "réouverture quand le soleil a quitté la façade")

print("--- Température de pièce inconnue ---")
mo = Monde()
cmd, pub = mo.passe(t(7, 22, 9, 0), temperature=23.0, exterieur=29.0, maxi=34.0, mini=22.0, par_piece={"chambre_b": {"temperature": None}})
check(mo.etats["cover.chambre_b"][0] == "open" and "inconnue" in pub["volets"]["cover.chambre_b"]["motif"], "sonde muette : pas de fermeture par précaution")
check(mo.etats["cover.vie_est"][0] == "closed", "les autres pièces restent protégées")

# ============================================================================================ 6. soir
print("--- Fermeture du soir : coucher du soleil moins le décalage ---")
coucher = vp.coucher_soleil(t(10, 14, 12), LAT, LON)
mo = Monde()
cmd, pub = mo.passe(t(10, 14, 12, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=configuration(plafond_chaud=24.0))
check(pub["fermeture_soir_prevue"] == (coucher - dt.timedelta(minutes=30)).strftime("%H:%M"), "fermeture prévue 30 min avant le coucher")
cmd, _p = mo.passe(coucher - dt.timedelta(minutes=40), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check(fermes(cmd) == [], "40 min avant le coucher : rien")
cmd, pub = mo.passe(coucher - dt.timedelta(minutes=25), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check(fermes(cmd) == sorted(TOUS), "personne de la journée : tous les volets sont fermés")
check(pub["personne_aujourdhui"] is True, "absence de personne affichée")
cmd, _p = mo.passe(coucher - dt.timedelta(minutes=10), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check(cmd == [], "une seule fois par soir")
mo.poser("cover.vie_est", "open")
cmd, pub = mo.passe(coucher - dt.timedelta(minutes=5), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check("cover.vie_est" not in ouverts(cmd), "aucune ouverture automatique après la fermeture du soir")

print("--- Décalage du soir : avant, au coucher, après ---")
for avant, attendu in ((30, -30), (0, 0), (-30, 30), (60, -60)):
    mo = Monde()
    cfg_s = configuration(soir_avant_min=avant)
    _c, pub = mo.passe(t(10, 14, 12, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_s)
    voulue = (coucher + dt.timedelta(minutes=attendu))
    check(pub["fermeture_soir_prevue"] == voulue.strftime("%H:%M"), "décalage %+d min : fermeture prévue à %s (coucher %s)"
          % (avant, voulue.strftime("%H:%M"), coucher.strftime("%H:%M")))
    cmd, _p = mo.passe(voulue - dt.timedelta(minutes=6), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_s)
    check(fermes(cmd) == [], "   6 min avant l'heure prévue : rien")
    cmd, _p = mo.passe(voulue + dt.timedelta(minutes=1), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_s)
    check(len(fermes(cmd)) == 7, "   à l'heure prévue : les sept volets se ferment")

print("--- Présence détectée dans la journée : pas de fermeture ---")
mo = Monde()
mo.passe(t(10, 15, 12, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
mo.passe(t(10, 15, 15, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, presence=True)
coucher15 = vp.coucher_soleil(t(10, 15, 12), LAT, LON)
cmd, _p = mo.passe(coucher15 + dt.timedelta(minutes=65), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check(cmd == [] and any("annulée" in x and "présence détectée" in x for x in journal(mo)), "présence à 15 h : fermeture annulée, raison au journal")

print("--- Volet non piloté bougé à la main : pas de fermeture ---")
mo = Monde(non_pilotes=["cover.chambre_b"])
mo.passe(t(10, 16, 13, 55), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
mo.poser("cover.chambre_b", "closed")
mo.passe(t(10, 16, 14, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
coucher16 = vp.coucher_soleil(t(10, 16, 12), LAT, LON)
cmd, _p = mo.passe(coucher16 + dt.timedelta(minutes=65), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0)
check(cmd == [] and any("volet bougé" in x for x in journal(mo)), "geste sur un volet non piloté : quelqu'un est passé")

print("--- Horaires prévus du jour (heures locales) ---")
mo = Monde()
_c, pub = mo.passe(t(1, 12, 9, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
lv, cc = vp.lever_soleil(t(1, 12, 12), LAT, LON), vp.coucher_soleil(t(1, 12, 12), LAT, LON)
vie_ligne = [x for x in pub["ouverture_prevue"] if x.startswith("Pièces de vie")][0]
chambre_ligne = [x for x in pub["ouverture_prevue"] if x.startswith("Chambres")][0]
check("au plus tôt 7 h 30" in vie_ligne and "lever du soleil %s" % vp.heure_longue(lv) in vie_ligne and ("à partir de %s" % vp.heure_longue(lv)) in vie_ligne,
      "lever après l'heure minimale : « %s »" % vie_ligne)
check("à partir de 9 h 00 (au plus tôt 9 h 00, lever du soleil %s)" % vp.heure_longue(lv) in chambre_ligne, "chambres : « %s »" % chambre_ligne)
check(pub["fermeture_prevue"] == "%s : coucher du soleil %s moins 30 min." % (vp.heure_longue(cc - dt.timedelta(minutes=30)), vp.heure_longue(cc)),
      "fermeture : « %s »" % pub["fermeture_prevue"])
check(pub["lever_soleil"] == lv.strftime("%H:%M") and pub["coucher_soleil"] == cc.strftime("%H:%M"), "lever et coucher publiés")
mo = Monde()
_c, pub = mo.passe(t(7, 15, 9, 0), temperature=19.0, exterieur=14.0, maxi=18.0, mini=10.0, cfg=configuration(soir_avant_min=-20, heure_vie="06:00"))
check("%s : coucher du soleil %s plus 20 min." % (vp.heure_longue(c_ete + dt.timedelta(minutes=20)), vp.heure_longue(c_ete)) == pub["fermeture_prevue"],
      "décalage négatif : « %s »" % pub["fermeture_prevue"])
check("au plus tôt 6 h 00" in pub["ouverture_prevue"][0] and ("à partir de %s" % vp.heure_longue(vp.lever_soleil(t(7, 15, 12), LAT, LON))) in pub["ouverture_prevue"][0],
      "été, heure minimale avant le lever : ouverture au lever (« %s »)" % pub["ouverture_prevue"][0])
mo = Monde()
_c, pub = mo.passe(t(7, 15, 9, 0), cfg=configuration(fonctions={"matin": False, "soir": False}))
check(pub["fermeture_prevue"] == "Fermeture du soir désactivée." and all("désactivée" in x for x in pub["ouverture_prevue"]),
      "fonctions éteintes : les horaires le disent")

# ============================================================================================ 7. absence
print("--- Absence au calendrier : seuls les volets cochés s'ouvrent ---")
AUTRES = [e for e in VOLETS if e not in OUVERTS_ABSENCE]
mo = Monde("closed")
cmd, pub = mo.passe(t(1, 12, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check(sorted(ouverts(cmd)) == sorted(OUVERTS_ABSENCE) or sorted(ouverts(cmd)) == ["cover.vie_est"], "matin : seuls les volets cochés s'ouvrent (%s)" % ouverts(cmd))
cmd, _p = mo.passe(t(1, 12, 11, 30), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check(not [c for c in cmd if c[0] in AUTRES], "aucun ordre sur les volets maintenus fermés")
check(pub["absence_calendrier"] == ["Zone A"] and pub["volets"]["cover.cuisine_baie"]["maintien_absence"] is True, "absence publiée")
check(pub["protections_actives"] == [] and pub["nombre_protections"] == 0 and "Baie de la cuisine" in pub["maintenus_fermes"]
      and pub["volets"]["cover.cuisine_baie"]["ferme_pour"] == "absence",
      "absence en période froide : volets maintenus fermés, aucun compté comme protection solaire")
mo_ete = Monde()
_c, pub_ete = mo_ete.passe(t(7, 15, 9, 0), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0, absence=["Zone A"])
check(pub_ete["volets"]["cover.cuisine_baie"]["ferme_pour"] == "absence" and "Baie de la cuisine" not in pub_ete["protections_actives"],
      "absence en période chaude : le motif d'absence l'emporte, ce n'est pas une protection")
mo_ete = Monde()
_c, pub_ete = mo_ete.passe(t(7, 15, 9, 0), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0)
check("Baie du séjour" in pub_ete["protections_actives"] and pub_ete["nombre_protections"] == len(pub_ete["protections_actives"]) > 0
      and pub_ete["volets"]["cover.vie_est"]["ferme_pour"] == "soleil", "fermeture pour le soleil : comptée et listée")
mo_soir = Monde()
coucher_s = vp.coucher_soleil(t(1, 12, 12), LAT, LON)
mo_soir.passe(t(1, 12, 12, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
_c, pub_soir = mo_soir.passe(coucher_s - dt.timedelta(minutes=20), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
_c, pub_soir = mo_soir.passe(coucher_s + dt.timedelta(minutes=10), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
check(pub_soir["protections_actives"] == [] and len(pub_soir["maintenus_fermes"]) == 7,
      "volets fermés pour le soir : maintenus fermés, aucune protection")
mo = Monde()
cmd, _p = mo.passe(t(1, 12, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check(fermes(cmd) == sorted(AUTRES), "volets ouverts : les non cochés sont fermés aussitôt")
mo.poser("cover.bain", "open")
mo.passe(t(1, 12, 11, 40), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
mo.passe(t(1, 12, 13, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check(mo.etats["cover.bain"][0] == "open", "ouverture à la main pendant l'absence : respectée")
cmd, _p = mo.passe(t(1, 12, 14, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check("cover.bain" in fermes(cmd), "2 h après : refermée")
check(any("Absence au calendrier" in x for x in journal(mo)), "début d'absence noté")
coucher_a = vp.coucher_soleil(t(1, 12, 12), LAT, LON)
mo.memoire["derniere_presence"] = vp.iso(t(1, 12, 15, 0))
cmd, _p = mo.passe(coucher_a + dt.timedelta(minutes=5), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"])
check("cover.vie_est" in fermes(cmd) and "cover.chambre_b" in fermes(cmd), "soir en absence : fermeture malgré une présence détectée")
mo.passe(t(1, 13, 8, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)
check(any("Fin de l'absence" in x for x in journal(mo)), "fin d'absence notée")

# ============================================================================================ 8. fonctions activables
print("--- Fonctions activables : valeurs par défaut ---")
fct = vp.fonctions_effectives(None)
check(all(fct[c] for c in vp.CLES_FONCTIONS if c not in ("chaine_matin", "chaine_soir")) and not fct["chaine_matin"] and not fct["chaine_soir"],
      "toutes actives sauf les deux chaînes")
check(vp.fonctions_effectives({"matin": False, "inconnue": True})["matin"] is False and vp.fonctions_effectives({"matin": None})["matin"] is True,
      "une valeur réglée gagne, une valeur vide laisse le défaut")

print("--- Fonction « ouverture du matin » éteinte ---")
mo = Monde("closed")
cmd, pub = mo.passe(t(1, 12, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, cfg=configuration(fonctions={"matin": False}))
check(cmd == [] and "désactivée" in pub["volets"]["cover.vie_est"]["motif"], "aucune ouverture automatique (%s)" % pub["volets"]["cover.vie_est"]["motif"])

print("--- Fonction « fermeture du soir » éteinte ---")
mo = Monde()
cfg_nosoir = configuration(fonctions={"soir": False})
mo.passe(t(10, 14, 12, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_nosoir)
cmd, pub = mo.passe(coucher + dt.timedelta(minutes=30), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_nosoir)
check(cmd == [] and pub["fermeture_soir_prevue"] is None, "aucune fermeture du soir")

print("--- Fonction « protection solaire » éteinte ---")
mo = Monde()
cfg_nosol = configuration(fonctions={"solaire": False})
cmd, pub = mo.passe(t(7, 15, 9, 0), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0, cfg=cfg_nosol)
check(fermes(cmd) == [], "canicule : aucun volet fermé pour le soleil")
mo = Monde()
mo.passe(t(7, 15, 9, 0), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0)
check(mo.etats["cover.vie_est"][0] == "closed", "protection active : séjour fermé")
mo.oublier_delais()
cmd, pub = mo.passe(t(7, 15, 9, 30), temperature=23.0, exterieur=30.0, maxi=34.0, mini=22.0, cfg=cfg_nosol)
check("cover.vie_est" in ouverts(cmd) and "désactivée" in pub["volets"]["cover.vie_est"]["motif"], "protection éteinte en cours de route : le volet fermé par nous est rouvert")
mo = Monde("closed")
cmd, _p = mo.passe(t(7, 16, 8, 0), temperature=22.0, exterieur=24.0, maxi=33.0, mini=21.0, cfg=cfg_nosol)
check("cover.vie_est" in ouverts(cmd), "sans protection, la baie exposée s'ouvre le matin")

print("--- Fonction « respect de l'action humaine » éteinte ---")
cfg_nohum = configuration(fonctions={"humain": False})
mo = Monde()
mo.passe(t(7, 16, 10, 0), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0, cfg=cfg_nohum)
mo.poser("cover.vie_est", "open")
mo.passe(t(7, 16, 10, 25), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0, cfg=cfg_nohum)
cmd, pub = mo.passe(t(7, 16, 10, 31), temperature=24.0, exterieur=31.0, maxi=34.0, mini=23.0, cfg=cfg_nohum)
check("cover.vie_est" in fermes(cmd) or mo.etats["cover.vie_est"][0] == "closed", "geste à la main annulé par l'intégration (délai de 20 min passé)")

print("--- Fonction « mode absence » éteinte ---")
mo = Monde("closed")
cmd, pub = mo.passe(t(1, 12, 11, 0), temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0, absence=["Zone A"], cfg=configuration(fonctions={"absence": False}))
check(len(ouverts(cmd)) >= 5 and pub["absence_calendrier"] == [], "absence ignorée : ouverture habituelle de tous les volets")

print("--- Fonction « présence » éteinte ---")
cfg_nopres = configuration(fonctions={"presence": False})
mo = Monde()
mo.passe(t(10, 15, 12, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_nopres)
mo.passe(t(10, 15, 15, 0), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, presence=True, cfg=cfg_nopres)
cmd, _p = mo.passe(coucher15 + dt.timedelta(minutes=65), temperature=21.0, exterieur=14.0, maxi=17.0, mini=8.0, cfg=cfg_nopres)
check(len(fermes(cmd)) == 7, "présence ignorée : fermeture du soir malgré le capteur")

# ============================================================================================ 9. chaînes
print("--- Chaînes : une personne ouvre un volet le matin ---")
LUNDI = (1, 5)       # premier lundi de janvier (mois, jour)
assert t(LUNDI[0], LUNDI[1], 8).weekday() == 0


def cfg_chaine(**extra):
    regles = [{"declencheurs": ["cover.chambre_a", "cover.chambre_b"],
               "cibles": ["cover.vie_est", "cover.vie_ouest", "cover.cuisine_baie", "cover.cuisine_fenetre", "cover.bain"],
               "debut": "07:00", "fin": "10:00", "jours": ["mon", "tue", "wed", "thu", "fri"]},
              {"declencheurs": ["cover.bain"], "cibles": ["cover.cuisine_baie"], "debut": "07:00", "fin": "10:00",
               "jours": ["mon", "tue", "wed", "thu", "fri"]}]
    soir = {"surveilles": [e for e in VOLETS if e != "cover.chambre_b"], "dernier": "cover.chambre_b", "debut": "19:00",
            "fin": "05:00", "verif_debut": "21:00", "verif_fin": "01:00", "verif_pas_min": 30}
    fonctions = {"chaine_matin": True, "chaine_soir": True, "matin": False, "soir": False, "solaire": False}
    fonctions.update(extra.pop("fonctions", {}))
    return configuration(chaine_matin=regles, chaine_soir=soir, fonctions=fonctions, periode="froide", **extra)


CIBLES_MATIN = sorted(["cover.vie_est", "cover.vie_ouest", "cover.cuisine_baie", "cover.cuisine_fenetre", "cover.bain"])
CTX = dict(temperature=19.0, exterieur=4.0, maxi=8.0, mini=1.0)

mo = Monde("closed")
mo.passe(t(1, 5, 7, 59), cfg=cfg_chaine(), **CTX)
mo.poser("cover.chambre_a", "open")
cmd, pub = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), **CTX)
check(ouverts(cmd) == CIBLES_MATIN, "une personne ouvre une chambre : les pièces de vie et la salle de bain s'ouvrent (%s)" % ouverts(cmd))
check(any("Ouverture de" in x and "chaîne du matin" in x for x in journal(mo)), "journal : chaîne du matin")
cmd, _p = mo.passe(t(1, 5, 8, 1), cfg=cfg_chaine(), **CTX)
check(cmd == [], "les ouvertures de l'intégration ne relancent aucune chaîne (la salle de bain n'ouvre pas la baie de la cuisine)")

mo = Monde("closed")
mo.passe(t(1, 5, 7, 59), cfg=cfg_chaine(), **CTX)
mo.poser("cover.bain", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), **CTX)
check(ouverts(cmd) == ["cover.cuisine_baie"], "une personne ouvre la salle de bain : la baie de la cuisine s'ouvre")

print("--- Chaînes : hors plage, jour non coché, fonction éteinte, simulation ---")
for libelle, quand, extra in (("hors plage horaire (10 h 30)", t(1, 5, 10, 30), {}),
                              ("avant la plage (6 h 30)", t(1, 5, 6, 30), {}),
                              ("jour non coché (samedi)", t(1, 10, 8, 0), {}),
                              ("fonction éteinte", t(1, 5, 8, 0), {"fonctions": {"chaine_matin": False}})):
    mo = Monde("closed")
    mo.passe(quand - dt.timedelta(minutes=1), cfg=cfg_chaine(**extra), **CTX)
    mo.poser("cover.chambre_a", "open")
    cmd, _p = mo.passe(quand, cfg=cfg_chaine(**extra), **CTX)
    check(cmd == [], libelle + " : aucune chaîne")
mo = Monde("closed")
mo.passe(t(1, 5, 7, 59), cfg=cfg_chaine(), reel=False, **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), reel=False, **CTX)
check(cmd == [] and len([x for x in journal(mo) if "Aurait ouvert" in x and "chaîne du matin" in x]) == 5,
      "pilotage réel éteint : aucun ordre, cinq lignes « aurait ouvert » au journal")
mo.passe(t(1, 5, 8, 5), cfg=cfg_chaine(), reel=False, **CTX)
check(len([x for x in journal(mo) if "Aurait ouvert" in x]) == 5, "la simulation ne se répète pas")

print("--- Chaînes : volet touché à la main il y a moins de 2 h ---")
mo = Monde("open")
mo.passe(t(1, 5, 7, 20), cfg=cfg_chaine(), **CTX)
mo.poser("cover.vie_est", "closed")
mo.poser("cover.chambre_a", "closed")
for minute in (30, 40, 50, 59):
    mo.passe(t(1, 5, 7, minute), cfg=cfg_chaine(), **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), **CTX)
check("cover.vie_est" not in ouverts(cmd) and any("laissé tel quel" in x for x in journal(mo)), "le volet fermé à la main à 7 h 30 n'est pas rouvert")
mo = Monde("open")
mo.passe(t(1, 5, 7, 20), cfg=cfg_chaine(fonctions={"humain": False}), **CTX)
mo.poser("cover.vie_est", "closed")
mo.poser("cover.chambre_a", "closed")
for minute in (30, 40, 50, 59):
    mo.passe(t(1, 5, 7, minute), cfg=cfg_chaine(fonctions={"humain": False}), **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(fonctions={"humain": False}), **CTX)
check("cover.vie_est" in ouverts(cmd), "respect de l'action humaine éteint : il est rouvert")

print("--- Chaînes : limites de mouvements ---")
mo = Monde("closed")
mo.passe(t(1, 5, 7, 59), cfg=cfg_chaine(), **CTX)
mo.memoire.setdefault("volets", {}).setdefault("cover.bain", {})["mouvements_jour"] = vp.MOUVEMENTS_MAX_JOUR
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), **CTX)
check("cover.bain" not in ouverts(cmd) and "cover.vie_est" in ouverts(cmd), "12 mouvements atteints : ce volet seul est laissé")

print("--- Chaînes : un ordre de l'intégration ne déclenche jamais la chaîne ---")
mo = Monde("closed", non_pilotes=["cover.bain"])
cfg_k = configuration(non_pilotes=["cover.bain"], chaine_matin=[{"declencheurs": ["cover.chambre_a"], "cibles": ["cover.bain"], "debut": "07:00", "fin": "10:00", "jours": []}],
                      fonctions={"chaine_matin": True, "solaire": False}, periode="froide", heure_chambres="09:30")
mo.passe(t(1, 5, 9, 29), cfg=cfg_k, **CTX)
cmd, _p = mo.passe(t(1, 5, 9, 31), cfg=cfg_k, **CTX)
check("cover.chambre_a" in ouverts(cmd), "l'intégration ouvre la chambre A (ouverture du matin)")
cmd, _p = mo.passe(t(1, 5, 9, 32), cfg=cfg_k, **CTX)
check(cmd == [] and mo.etats["cover.bain"][0] == "closed", "son propre ordre ne déclenche pas la chaîne")
mo.poser("cover.chambre_a", "closed")
mo.passe(t(1, 5, 9, 40), cfg=cfg_k, **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 9, 41), cfg=cfg_k, **CTX)
check(ouverts(cmd) == ["cover.bain"], "la personne ouvre ensuite la chambre A à la main : la chaîne ouvre la salle de bain")

print("--- Chaînes : fermeture du dernier volet le soir ---")


def etat_soir(ouvert):
    mo = Monde("closed")
    mo.poser("cover.chambre_b", "open")
    for e in ouvert:
        mo.poser(e, "open")
    return mo


MARDI = (1, 6)
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 20, 55), cfg=cfg_chaine(), **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 20, 58), cfg=cfg_chaine(), **CTX)
check(fermes(cmd) == ["cover.chambre_b"], "une personne ferme le dernier volet surveillé : la chambre B se ferme")
check(any("Fermeture de Chambre B" in x and "chaîne du soir" in x for x in journal(mo)), "journal : chaîne du soir")
mo = etat_soir(["cover.bain", "cover.vie_est"])
mo.passe(t(1, 6, 20, 55), cfg=cfg_chaine(), **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 20, 58), cfg=cfg_chaine(), **CTX)
check(cmd == [], "un volet surveillé encore ouvert : rien")
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 14, 55), cfg=cfg_chaine(), **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 14, 58), cfg=cfg_chaine(), **CTX)
check(cmd == [], "hors de la plage du soir (14 h 58) : rien")
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 3, 55), cfg=cfg_chaine(), **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 3, 58), cfg=cfg_chaine(), **CTX)
check(fermes(cmd) == ["cover.chambre_b"], "la plage passe minuit : 3 h 58 est dans la plage")
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 20, 55), cfg=cfg_chaine(fonctions={"chaine_soir": False}), **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 20, 58), cfg=cfg_chaine(fonctions={"chaine_soir": False}), **CTX)
check(cmd == [], "fonction éteinte : rien")
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 20, 55), cfg=cfg_chaine(), reel=False, **CTX)
mo.poser("cover.bain", "closed")
cmd, _p = mo.passe(t(1, 6, 20, 58), cfg=cfg_chaine(), reel=False, **CTX)
check(cmd == [] and any("Aurait fermé Chambre B" in x for x in journal(mo)), "pilotage réel éteint : journal seulement")

print("--- Chaînes : vérification périodique (filet si un état n'est pas remonté) ---")
mo = etat_soir([])
cmd, _p = mo.passe(t(1, 6, 20, 40), cfg=cfg_chaine(), **CTX)
check(cmd == [], "20 h 40 : avant la plage de vérification")
cmd, _p = mo.passe(t(1, 6, 21, 2), cfg=cfg_chaine(), **CTX)
check(fermes(cmd) == ["cover.chambre_b"], "21 h 02 : tous les autres volets fermés, la chambre B encore ouverte : fermée")
mo = etat_soir([])
mo.passe(t(1, 6, 21, 2), cfg=cfg_chaine(), appliquer=False, **CTX)
cmd, _p = mo.passe(t(1, 6, 21, 7), cfg=cfg_chaine(), appliquer=False, **CTX)
check(cmd == [], "un créneau n'est évalué qu'une fois")
mo = etat_soir(["cover.bain"])
mo.passe(t(1, 6, 22, 3), cfg=cfg_chaine(), **CTX)
check(mo.etats["cover.chambre_b"][0] == "open", "un volet surveillé encore ouvert : la vérification ne ferme rien")
mo = etat_soir([])
cmd, _p = mo.passe(t(1, 7, 0, 33), cfg=cfg_chaine(), **CTX)
check(fermes(cmd) == ["cover.chambre_b"], "0 h 33 (après minuit) : vérification dans la plage")
mo = etat_soir([])
cmd, _p = mo.passe(t(1, 7, 1, 10), cfg=cfg_chaine(), **CTX)
check(cmd == [], "1 h 10 : la plage de vérification est finie")
mo = etat_soir([])
cmd, _p = mo.passe(t(1, 7, 1, 2), cfg=cfg_chaine(), **CTX)
check(fermes(cmd) == ["cover.chambre_b"], "1 h 02 : le dernier créneau (1 h) est compté")
cfg_sans_verif = cfg_chaine()
cfg_sans_verif["chaine_soir"] = dict(cfg_sans_verif["chaine_soir"], verif_pas_min=0)
mo = etat_soir([])
cmd, _p = mo.passe(t(1, 6, 21, 2), cfg=cfg_sans_verif, **CTX)
check(cmd == [], "pas de vérification : rien sans geste")
mo = etat_soir([])
mo.memoire["derniere_commande_volets"] = vp.iso(t(1, 6, 21, 1, 30))
cmd, _p = mo.passe(t(1, 6, 21, 2), cfg=cfg_chaine(), **CTX)
check(cmd == [], "pas pendant une commande de volets en cours")
mo = etat_soir([])
mo.passe(t(1, 6, 21, 2), cfg=cfg_chaine(), reel=False, **CTX)
check(len([x for x in journal(mo) if "Aurait fermé Chambre B" in x]) == 1, "vérification en simulation : une ligne « aurait fermé »")
mo.passe(t(1, 6, 21, 32), cfg=cfg_chaine(), reel=False, **CTX)
check(len([x for x in journal(mo) if "Aurait fermé Chambre B" in x]) == 1, "puis plus rien tant que l'état simulé est fermé")

print("--- Chaînes : volet non déclaré ou règle vide ignorés ---")
mo = Monde("closed")
cfg_v = configuration(chaine_matin=[{"declencheurs": ["cover.inconnu"], "cibles": ["cover.bain"]}, {}], chaine_soir={},
                      fonctions={"chaine_matin": True, "chaine_soir": True})
mo.passe(t(1, 5, 7, 59), cfg=cfg_v, **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_v, **CTX)
check(cmd == [], "règle sans volet connu : sans effet")
print("--- Gestes périmés : aucune chaîne après une longue coupure ---")
mo = Monde("closed")
mo.passe(t(1, 5, 7, 0), cfg=cfg_chaine(), **CTX)
mo.poser("cover.chambre_a", "open")
cmd, _p = mo.passe(t(1, 5, 8, 0), cfg=cfg_chaine(), **CTX)
check(cmd == [], "passage précédent vieux d'une heure : l'ouverture n'est pas rejouée comme un geste")

print("--- Reconnaissance des ordres de l'intégration ---")
check(vp.RECONNAISSANCE_COMMANDE_MIN == 3.0, "délai de reconnaissance aligné sur le moteur privé (3 min)")
mem = {"derniere_commande_volets": vp.iso(t(7, 19, 9, 0))}
check(vp.commande_en_cours(mem, t(7, 19, 9, 1)) and not vp.commande_en_cours(mem, t(7, 19, 9, 2)), "commande en cours : vrai 90 s")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
