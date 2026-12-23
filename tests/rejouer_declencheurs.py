"""Rejeu « piloté par l'horloge » : 48 h simulées où le RUNTIME déclenche lui-même les fonctions du moteur.

Contrairement à `rejouer.py` (qui appelle les fonctions à la main, passage par passage, sur 5 modules), ici les 11
modules sont chargés ensemble dans une seule instance et une horloge simulée avance par pas de 5 s : le runtime
(`runtime.Declencheurs`) dit quelles fonctions appeler (« startup », périodes, horaires, changements d'états, maintien
`state_hold`), dans l'ordre fixe `runtime.ORDRE`, avec une file unique comme dans l'adaptateur de Home Assistant.
Le monde simulé (thermique, têtes, relais, calendrier, météo) répond aux appels de service ; les lectures
(`calendar.get_events`, `weather.get_forecasts`) sont servies depuis le scénario.

Sert de filet de sécurité : `tests/test_reference_declencheurs.py` compare ce rejeu aux références figées dans
`tests/references_declencheurs/<fiche>.json` (appels de service identiques, attributs publiés identiques ; les clés
nouvelles sont tolérées) et vérifie des comportements ciblés (fermeture des vannes, reprise du relais forcé à la main,
observation sans commande).

Régénérer les références (seulement après avoir vérifié qu'un écart est voulu) :
    python3 -B tests/rejouer_declencheurs.py --ecrire [fiche ...]
"""
import collections
import copy
import datetime as real_dt
import hashlib
import json
import math
import os
import sys
import time

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable

runtime = moteur_importable.runtime()
CORRESPONDANCE = moteur_importable.correspondance()
decisions = None        # chargé à la demande (mode observation) : importe le paquet de l'intégration

# Fuseau du système figé : les modules appellent `.astimezone()` ; sans cela le rejeu dépendrait de la machine.
os.environ["TZ"] = "UTC"
time.tzset()

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DOSSIER_FICHES = os.path.join(RACINE, "tests", "fiches")
DOSSIER_REFERENCES = os.path.join(RACINE, "tests", "references_declencheurs")
FICHES = ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais", "radiateurs_consigne_autonome"]

TZ = real_dt.timezone(real_dt.timedelta(hours=1))
DEBUT = real_dt.datetime(2054, 12, 10, 0, 0, tzinfo=TZ)
PAS_S = 5                                   # pas de l'horloge simulée (les maintiens `state_hold` sont des multiples de 5 s)
PAS_MONDE_S = 300                           # le monde (thermique, scénario) évolue par passages de 5 min
HEURES = 48
PAS_ATTRIBUTS_TOUS = 48                     # relevé de tous les états internes : un passage de 5 min sur 48 (4 h)
PAS_ATTRIBUTS_REGULATEUR = 12               # relevé du régulateur : un passage sur 12 (1 h)

# Scénario (numéros de passage de 5 min ; 0 = minuit du premier jour), identique à `rejouer.py`.
PASSAGE_PILOTAGE_REEL = 48            # 04:00 : simulation avant, pilotage réel après
PASSAGE_RELAIS_MAIN = (150, 166)      # 12:30-13:50 : relais fermé à la main puis rouvert à la main
PASSAGE_FENETRE = (200, 207)          # 16:40-17:10 : fenêtre ouverte (refroidissement rapide) dans la 3e pièce
PASSAGE_TETE_NE_SUIT_PAS = (250, 280) # 20:50-23:20 : une tête de la 1re pièce ignore les commandes
PASSAGE_PILE_TETE = 300               # 01:00 jour 2 : bouton « pile changée » d'une tête
PASSAGE_PILE_THERMOMETRE = 360        # 06:00 jour 2 : bouton « pile changée » d'un thermomètre
PASSAGE_GENERAL_OFF = (500, 512)      # 17:40-18:40 jour 2 : chauffage général coupé
FERMETURE_SEUIL_C = 20.0              # une tête dont la consigne dépasse ce seuil est « ouverte » (maison simulée)
LONGUEUR_CLE_MAX = 36                 # clés plus longues remplacées par une empreinte dans les références
NB_COMMANDES_MAX_BOUCLE = 10000       # garde-fou : une file qui ne se vide pas est une boucle de déclenchements

TITRES_MODES = {"CONFORT": "Confort", "ECO": "Éco", "ABSENT": "Absent"}


class Horloge:
    t = DEBUT


class FauxDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return Horloge.t
        return Horloge.t.astimezone(tz)


class Log:
    def info(self, *a):
        pass

    warning = error = info


def iso(t):
    return t.isoformat()


def cloche(heure, debut=10.0, fin=16.0):
    """Courbe de soleil 0..1 (sinus entre `debut` et `fin`)."""
    if heure <= debut or heure >= fin:
        return 0.0
    return math.sin(math.pi * (heure - debut) / (fin - debut))


def evenements_calendrier(zones_cal):
    """Planning du scénario par zone : [(mode, début, fin)] (Confort matin et soir, une plage Absent ; 2e zone Confort un soir)."""
    jours = [DEBUT + real_dt.timedelta(days=j) for j in range(-1, 4)]
    zones = {}
    for i, nom in enumerate(zones_cal):
        evenements = []
        if i == 0:
            for j in jours:
                evenements.append(("ECO", j, j + real_dt.timedelta(days=1)))
                evenements.append(("CONFORT", j + real_dt.timedelta(hours=6, minutes=30), j + real_dt.timedelta(hours=8, minutes=30)))
                evenements.append(("CONFORT", j + real_dt.timedelta(hours=18), j + real_dt.timedelta(hours=22, minutes=30)))
            evenements.append(("ABSENT", DEBUT + real_dt.timedelta(hours=11), DEBUT + real_dt.timedelta(hours=13)))
        elif i == 1:
            for j in jours:
                evenements.append(("ECO", j, j + real_dt.timedelta(days=1)))
            j = DEBUT + real_dt.timedelta(days=1)
            evenements.append(("CONFORT", j + real_dt.timedelta(hours=20), j + real_dt.timedelta(hours=22)))
        zones[nom] = evenements
    return zones


class Rejeu(runtime.Monde):
    """Un rejeu : le monde simulé (qui est aussi le `Monde` du runtime), l'instance du moteur et l'horloge."""

    def __init__(self, nom_fiche, mode="actif", heures=HEURES, extras=None, defauts_colle=False):
        global decisions
        if decisions is None:
            import importlib
            decisions = importlib.import_module("custom_components.chauffage_predictif.decisions")
        self.nom_fiche = nom_fiche
        self.mode = mode
        self.heures = heures
        self.extras = extras or {}       # {secondes: [fonction(rejeu)]} : événements ajoutés au scénario (bancs ciblés)
        with open(os.path.join(DOSSIER_FICHES, nom_fiche + ".yaml"), encoding="utf-8") as f:
            self.brut = yaml.safe_load(f)
        if defauts_colle:
            # Même fiche que celle que l'intégration donne au moteur dans HA : valeurs par défaut de la colle comprises
            # (tolérance d'arrivée 0,5 °C, pièce de sécurité = pièce de vie quand rien n'est saisi).
            import importlib
            cm = importlib.import_module("custom_components.chauffage_predictif.config_modele")
            self.brut = cm.entree_vers_fiche(*cm.fiche_vers_entree(self.brut))
        self.valeurs, self.attrs, self.maj = {}, {}, {}      # entités du monde (noms de HA)
        self.appels = []             # [secondes depuis le début, domaine, action, données] : commandes qui atteignent le monde
        self.retenues = []           # observation : commandes retenues
        self.lectures = collections.Counter()
        self.exceptions = []         # fonctions du moteur sorties en erreur
        self.relais_changements = []     # [secondes, valeur] à chaque changement d'état du relais dans le monde
        self.executions = []         # [secondes, module, fonction] : tout ce que le runtime a déclenché
        self.sourdes = []
        self.file = collections.deque()
        self.maintenant_s = 0
        Horloge.t = DEBUT
        self.contexte = runtime.Contexte(self.brut, monde=self, horloge=lambda: Horloge.t, objets={"log": Log()})
        self.modules = runtime.charger_instance(self.contexte)
        for nom in self.modules:
            self.modules[nom].datetime = FauxDatetime
        self.bus = self.contexte.bus
        self.reg = self.modules["regulateur"].__dict__
        self.calendrier = evenements_calendrier(self.brut["calendrier"]["zones"])

    # ------------------------------------------------------------------ monde : états et appels de service
    def lire(self, nom):
        if nom not in self.valeurs and nom not in self.attrs:
            return None
        valeur = self.valeurs.get(nom)
        maj = self.maj.get(nom, Horloge.t)
        return runtime.Valeur("unknown" if valeur is None else valeur, self.attrs.get(nom, {}), nom, maj, maj, maj)

    def poser(self, nom, valeur):
        """Écriture du monde extérieur : un nom de HA qui change de valeur déclenche, comme dans HA, les fonctions abonnées."""
        genre = CORRESPONDANCE.HA if nom is None else CORRESPONDANCE.cible(nom)[0]
        if genre == CORRESPONDANCE.INTERNE:
            self.bus.ecrire(nom, valeur)
        elif genre == CORRESPONDANCE.PROPRE:
            self.bus.poser_reglage(nom, valeur)
        else:
            ancienne = self.valeurs.get(nom)
            if ancienne != valeur:
                self.maj[nom] = Horloge.t
            self.valeurs[nom] = valeur
            if nom == self.reg["RELAIS"] and ancienne != valeur:
                self.relais_changements.append([self.maintenant_s, valeur])
            if ancienne != valeur:
                self.contexte.signaler_changement(nom, ancienne, valeur)

    def appeler(self, domaine, service, donnees, reponse):
        if domaine == "calendar" and service == "get_events":
            self.lectures["calendar.get_events"] += 1
            return self._evenements(donnees)
        if domaine == "weather" and service == "get_forecasts":
            self.lectures["weather.get_forecasts"] += 1
            return self._previsions(donnees)
        if self.mode == "observation":
            action, domaine, service, donnees = decisions.decider("observation", domaine, service, donnees)
            if action == decisions.RETENIR:
                self.retenues.append([self.maintenant_s, domaine, service, copy.deepcopy(donnees)])
                return None
        self.appels.append([self.maintenant_s, domaine, service, copy.deepcopy(donnees)])
        e = donnees.get("entity_id")
        if domaine == "switch":
            self.poser(e, "on" if service == "turn_on" else "off")
        elif domaine == "number" and service == "set_value":
            self.poser(e, str(donnees["value"]))
        elif domaine == "climate" and e not in self.sourdes:
            if service == "set_hvac_mode":
                self.poser(e, donnees["hvac_mode"])
            elif service == "set_temperature":
                self.attrs.setdefault(e, {})["temperature"] = donnees["temperature"]
        return None

    def _evenements(self, donnees):
        debut = real_dt.datetime.fromisoformat(donnees["start_date_time"])
        fin = real_dt.datetime.fromisoformat(donnees["end_date_time"])
        evenements = []
        for zone in self.calendrier:
            for mode, d, f in self.calendrier[zone]:
                if f > debut and d < fin:
                    evenements.append({"summary": "%s - %s" % (zone, TITRES_MODES[mode]), "start": iso(d), "end": iso(f)})
        return {donnees["entity_id"]: {"events": evenements}}

    def _previsions(self, donnees):
        """Prévision horaire sur 48 h (température du scénario, nébulosité fixe) : mêmes lois que le monde."""
        maintenant = Horloge.t.replace(minute=0, second=0, microsecond=0)
        heures = []
        for k in range(48):
            t = maintenant + real_dt.timedelta(hours=k)
            jour = (t - DEBUT).days
            heure = t.hour
            ext = 4.0 + 3.0 * math.sin(2 * math.pi * (heure - 9.0) / 24.0) - 1.0 * jour
            heures.append({"datetime": iso(t.astimezone(real_dt.timezone.utc)), "temperature": round(ext, 1),
                           "cloud_coverage": 50, "condition": "cloudy"})
        return {donnees["entity_id"]: {"forecast": heures}}

    # ------------------------------------------------------------------ initialisation du monde
    def initialiser(self):
        reg = self.reg
        self.zones = list(reg["ZONES"].keys())
        self.relais = reg["RELAIS"]
        emetteur = self.brut["emetteur"]
        self.tau_dalle_h = 1.5 if emetteur == "plancher" else 0.3
        self.sonde_ext = (self.brut.get("exterieur") or {}).get("sonde")
        for nom, valeur in {
            "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
            "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
            "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
            "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
            "input_boolean.chauffage_general": "on", "input_boolean.chauffage_learning_enable": "on",
            "input_boolean.chauffage_apprentissage_perturbe": "off", "input_boolean.chauffage_essais": "off",
        }.items():
            self.bus.poser_reglage(nom, valeur)
        self.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
        if self.relais is not None:
            self.valeurs[self.relais] = "off"
        self.tetes_zone = {}
        for nom in self.zones:
            self.tetes_zone[nom] = list(reg["ZONES"][nom]["tetes"])
            for tete in self.tetes_zone[nom]:
                self.valeurs[tete] = "heat"
                self.attrs[tete] = {"temperature": 5.0, "hvac_action": "idle"}
                decalage = reg["DECALAGES"].get(tete)
                if decalage:
                    self.valeurs[decalage] = "0"
        self.temp = {}
        self.dalle = {}
        for i, nom in enumerate(self.zones):
            self.temp[nom] = 17.5 + 0.2 * i
            self.dalle[nom] = 0.0

    def passage_monde(self, p):
        """Un passage de 5 min du monde : météo, scénario, thermique des pièces, capteurs (avant les fonctions du moteur)."""
        reg = self.reg
        t = Horloge.t
        heure = t.hour + t.minute / 60.0
        jour = (t - DEBUT).days
        ext = 4.0 + 3.0 * math.sin(2 * math.pi * (heure - 9.0) / 24.0) - 1.0 * jour
        self.attrs[reg["METEO"]] = {"temperature": round(ext, 1)}
        if self.sonde_ext:
            self.poser(self.sonde_ext, str(round(ext, 1)))
        serie = []
        for k in range(48):
            h = (heure + 0.5 * k) % 24.0
            serie.append(round(6.0 * cloche(h) * (0.5 if jour == 0 else 1.0), 2))
        solaire = {"pas_minutes": 30, "zones": {}}
        for nom in self.zones:
            solaire["zones"][nom] = serie
        self.bus.ecrire("pyscript.chauffage_solaire_prevision", "ok", solaire)    # fournie par un module extérieur au moteur
        if p == PASSAGE_PILOTAGE_REEL:
            self.poser("input_boolean.chauffage_pilotage_reel", "on")
        if p == PASSAGE_GENERAL_OFF[0]:
            self.poser("input_boolean.chauffage_general", "off")
        if p == PASSAGE_GENERAL_OFF[1]:
            self.poser("input_boolean.chauffage_general", "on")
        if self.relais is not None and p == PASSAGE_RELAIS_MAIN[0]:
            self.poser(self.relais, "on")
        if self.relais is not None and p == PASSAGE_RELAIS_MAIN[1]:
            self.poser(self.relais, "off")
        premiere = self.zones[0]
        if p == PASSAGE_TETE_NE_SUIT_PAS[0]:
            self.sourdes = [self.tetes_zone[premiere][0]]
        if p == PASSAGE_TETE_NE_SUIT_PAS[1]:
            self.sourdes = []
        eau_on = self.relais is not None and self.valeurs.get(self.relais) == "on"
        for i, nom in enumerate(self.zones):
            ouverte = False
            for tete in self.tetes_zone[nom]:
                consigne = self.attrs[tete].get("temperature")
                if self.valeurs.get(tete) == "heat" and consigne is not None and consigne > FERMETURE_SEUIL_C:
                    ouverte = True
            cible_dalle = 1.0 if (eau_on and ouverte) else 0.0
            self.dalle[nom] += (cible_dalle - self.dalle[nom]) * (PAS_MONDE_S / 3600.0) / self.tau_dalle_h
            k = 0.035 + 0.005 * i
            puissance = 0.55 + 0.1 * (i % 3)
            interne = 0.1 if (18.0 <= heure <= 23.0) else 0.0
            soleil = 0.4 * cloche(heure) * (0.5 if jour == 0 else 1.0)
            fuite = 0.0
            if i == 2 and PASSAGE_FENETRE[0] <= p < PASSAGE_FENETRE[1]:
                fuite = 6.0
            dT = (k * (ext - self.temp[nom]) + interne + soleil + puissance * self.dalle[nom] - fuite) * (PAS_MONDE_S / 3600.0)
            self.temp[nom] += dT
            for tete in self.tetes_zone[nom]:
                action = "heating" if (ouverte and self.valeurs.get(tete) == "heat") else "idle"
                if self.attrs[tete].get("hvac_action") != action:
                    self.maj[tete] = t
                self.attrs[tete]["hvac_action"] = action
                self.attrs[tete]["current_temperature"] = round(self.temp[nom], 1)
            self.poser(reg["ZONES"][nom]["sonde"], str(round(self.temp[nom], 1)))
        if p == PASSAGE_PILE_TETE:
            bouton = reg["TETES"][self.tetes_zone[premiere][0]]["bouton"]
            self.poser(bouton, iso(t))
        if p == PASSAGE_PILE_THERMOMETRE:
            for bouton in reg["PILES_BOUTONS_THERMOMETRES"]:
                if reg["PILES_BOUTONS_THERMOMETRES"][bouton] == self.zones[1 % len(self.zones)]:
                    self.poser(bouton, iso(t))

    # ------------------------------------------------------------------ déclenchement par le runtime
    def _empiler(self, appels):
        for appel in appels:
            self.file.append(appel)

    def _vider(self):
        executes = 0
        while self.file:
            appel = self.file.popleft()
            executes += 1
            if executes > NB_COMMANDES_MAX_BOUCLE:
                raise RuntimeError("file de déclenchements qui ne se vide pas (boucle ?)")
            nom = getattr(appel.fonction, "__name__", "?")
            self.executions.append([self.maintenant_s, appel.module, nom])
            try:
                appel.lancer()
            except Exception as erreur:
                self.exceptions.append([self.maintenant_s, appel.module, nom, repr(erreur)])

    def echeances_du_pas(self, k, s):
        """Appels dus à l'instant `s` (secondes depuis le début), dans l'ordre fixe : fin de maintien, périodes, horaires."""
        d = self.contexte.declencheurs
        t = Horloge.t
        dus = []
        for appel, delai in d.periodes:
            if s % int(delai.total_seconds()) == 0:
                dus.append(appel)
        if s % 60 == 0:
            for appel, minute, heure in d.crons:
                if t.hour == heure and t.minute == minute:
                    dus.append(appel)
        for appel in d.echeances(t):
            dus.append(appel)
        return d.trier(dus)

    def rejouer(self, observateur=None):
        """Avance l'horloge de 5 s en 5 s ; `observateur(p, rejeu)` est appelé à chaque passage de 5 min."""
        self.initialiser()
        d = self.contexte.declencheurs
        # État du monde à l'instant du démarrage : posé AVANT de relier les déclencheurs (au démarrage de HA, les états
        # existent déjà ; ils ne déclenchent rien).
        self.passage_monde(0)
        self.contexte.relier_declencheurs(self._empiler)
        nb_pas = self.heures * 3600 // PAS_S
        for k in range(nb_pas):
            s = k * PAS_S
            self.maintenant_s = s
            Horloge.t = DEBUT + real_dt.timedelta(seconds=s)
            if s % PAS_MONDE_S == 0 and k > 0:
                self.passage_monde(s // PAS_MONDE_S)
            for evenement in self.extras.get(s, []):
                evenement(self)
            if k == 0:
                self._empiler(d.appels_demarrage())
            self._empiler(self.echeances_du_pas(k, s))
            self._vider()
            if s % PAS_MONDE_S == 0 and observateur is not None:
                observateur(s // PAS_MONDE_S, self)


# ---------------------------------------------------------------------------------------------------------------
# Enregistrement et références
# ---------------------------------------------------------------------------------------------------------------

def instantane(bus, noms):
    sortie = {}
    for nom in noms:
        valeur = bus.lire(nom)
        sortie[nom] = {"v": None if valeur is None else str(valeur), "a": copy.deepcopy(bus.attributs(nom) or {})}
    return sortie


def normaliser(x):
    """Rend la structure comparable en JSON (dates en texte, clés triées par le dump)."""
    return json.loads(json.dumps(x, sort_keys=True, default=str))


def enregistrer(nom_fiche, mode="actif", heures=HEURES):
    """Rejeu complet : {"appels", "attributs", "exceptions", "retenues", "lectures", "executions"}."""
    rejeu = Rejeu(nom_fiche, mode, heures)
    attributs = {}

    def observer(p, r):
        if p % PAS_ATTRIBUTS_TOUS == 0 or p == heures * 12 - 1:
            attributs[str(p)] = instantane(r.bus, r.bus.noms())
        elif p % PAS_ATTRIBUTS_REGULATEUR == 0:
            attributs[str(p)] = instantane(r.bus, ["pyscript.chauffage_regulateur"])
    rejeu.rejouer(observer)
    compte = collections.Counter()
    for _s, module, fonction in rejeu.executions:
        compte[module + "." + fonction] += 1
    return normaliser({"fiche": nom_fiche, "heures": heures, "appels": rejeu.appels, "attributs": attributs,
                       "exceptions": rejeu.exceptions, "retenues": rejeu.retenues, "lectures": dict(rejeu.lectures),
                       "executions": dict(compte), "relais": rejeu.relais_changements}), rejeu


def masquer(x):
    """Remplace chaque valeur terminale par une empreinte courte (« h » + 8 caractères hexadécimaux) en gardant la structure :
    les références ne contiennent aucune valeur apprise ni date, détectent tout changement de valeur et tolèrent les
    clés nouvelles."""
    if isinstance(x, dict):
        sortie = {}
        for cle in x:
            nom = cle
            if len(nom) >= LONGUEUR_CLE_MAX:       # clé très longue : empreinte (le vérificateur de confidentialité y voit un jeton)
                nom = "k" + hashlib.sha1(nom.encode("utf-8")).hexdigest()[:8]
            sortie[nom] = masquer(x[cle])
        return sortie
    if isinstance(x, list):
        sortie = []
        for element in x:
            sortie.append(masquer(element))
        return sortie
    return "h" + hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


def chemin_reference(nom_fiche):
    return os.path.join(DOSSIER_REFERENCES, nom_fiche + ".json")


if __name__ == "__main__":
    if "--ecrire" in sys.argv:
        os.makedirs(DOSSIER_REFERENCES, exist_ok=True)
        cibles = [a for a in sys.argv[1:] if a != "--ecrire"] or FICHES
        for nom in cibles:
            resultat, rejeu = enregistrer(nom)
            if resultat["exceptions"]:
                print("ATTENTION : %d exceptions dans %s, référence non écrite : %s" % (len(resultat["exceptions"]), nom, resultat["exceptions"][:3]))
                continue
            donnees = masquer(resultat)
            with open(chemin_reference(nom), "w", encoding="utf-8") as f:
                json.dump(donnees, f, sort_keys=True, indent=0, separators=(",", ":"), ensure_ascii=False)
            print("écrit", chemin_reference(nom), len(donnees["appels"]), "appels,", os.path.getsize(chemin_reference(nom)), "octets")
    else:
        print("Usage : python3 -B tests/rejouer_declencheurs.py --ecrire [fiche ...]")
