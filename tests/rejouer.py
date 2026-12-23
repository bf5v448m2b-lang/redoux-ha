"""Rejeu de référence : 48 h simulées (passages de 5 min) du régulateur, de l'apprentissage, du modèle air + dalle,
du garde-fou et du gaz, sur une maison simulée simple, pour chacune des deux fiches de test.

Sert de filet de sécurité : `tests/test_reference_defauts.py` compare le rejeu du code courant aux références
enregistrées dans `tests/references/<fiche>.json` (appels de service identiques, attributs publiés identiques ;
les clés nouvelles sont tolérées). Une fiche sans les clés de modes (têtes « vanne », chaudière « relais ») doit
donner exactement le même rejeu avant et après chaque évolution du code.

Régénérer les références (seulement après avoir vérifié qu'un écart est voulu) :
    python3 -B tests/rejouer.py --ecrire [fiche ...]
"""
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
import importlib
config_modele = importlib.import_module("custom_components.chauffage_predictif.config_modele")
CORRESPONDANCE = moteur_importable.correspondance()

# Fuseau du système figé : les modules appellent `.astimezone()` ; sans cela le rejeu dépendrait de la machine.
os.environ["TZ"] = "UTC"
time.tzset()

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DOSSIER_FICHES = os.path.join(RACINE, "tests", "fiches")
DOSSIER_REFERENCES = os.path.join(RACINE, "tests", "references")
FICHES = ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais", "radiateurs_consigne_autonome"]

TZ = real_dt.timezone(real_dt.timedelta(hours=1))
DEBUT = real_dt.datetime(2054, 12, 10, 0, 0, tzinfo=TZ)
PAS_MIN = 5
NB_PASSAGES = 48 * 60 // PAS_MIN          # 576 passages = 48 h
PAS_ATTRIBUTS_AUTRES = 24                 # modules autres que le régulateur : un relevé toutes les 2 h simulées
PAS_ATTRIBUTS_REGULATEUR = 4              # régulateur : un relevé tous les 4 passages (les appels de service, eux, sont tous gardés)

# Scénario (numéros de passage ; 0 = minuit du premier jour). Tout est écrit ici, rien n'est tiré au hasard.
PASSAGE_PILOTAGE_REEL = 48            # 04:00 : simulation avant, pilotage réel après
PASSAGE_RELAIS_MAIN = (150, 166)      # 12:30-13:50 : relais fermé à la main (on) puis rouvert à la main
PASSAGE_FENETRE = (200, 207)          # 16:40-17:10 : fenêtre ouverte (refroidissement rapide) dans la 3e pièce
PASSAGE_TETE_NE_SUIT_PAS = (250, 280) # 20:50-23:20 : une tête de la 1re pièce ignore les commandes
PASSAGE_PILE_TETE = 300               # 01:00 jour 2 : bouton « pile changée » d'une tête
PASSAGE_PILE_THERMOMETRE = 360        # 06:00 jour 2 : bouton « pile changée » d'un thermomètre
PASSAGE_GENERAL_OFF = (500, 512)      # 17:40-18:40 jour 2 : chauffage général coupé
FERMETURE_SEUIL_C = 20.0              # une tête dont la consigne dépasse ce seuil est « ouverte » (maison simulée)


class Clock:
    t = DEBUT


class FakeDatetime(real_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t


class Vue:
    """Vue « dictionnaire » sur le monde simulé : `valeurs`, `attributs` ou dates de dernier changement des noms.

    Les noms internes du moteur (`pyscript.chauffage_*`) et les réglages de l'utilisateur (`input_*`) vivent dans
    le bus du runtime (règles de HA : valeur en texte, dates) ; les autres noms (thermomètres, têtes, relais,
    météo…) sont des entités du monde simulé, gardées ici. Les scénarios lisent et écrivent par la même syntaxe."""
    def __init__(self, st, genre):
        self.st = st
        self.genre = genre

    def _cible(self, nom):
        if nom is None:                 # fiche sans relais : le scénario écrit sous la clé None (sans effet)
            return CORRESPONDANCE.HA
        return CORRESPONDANCE.cible(nom)[0]

    def get(self, nom, defaut=None):
        st = self.st
        genre = self._cible(nom)
        if self.genre == "maj":
            return st.ha_maj.get(nom, defaut)
        if genre == CORRESPONDANCE.HA:
            return (st.ha_values if self.genre == "values" else st.ha_attrs).get(nom, defaut)
        if self.genre == "values":
            valeur = st.bus.lire(nom) if genre == CORRESPONDANCE.INTERNE else st.bus.lire_reglage(nom)
            return defaut if valeur is None else str(valeur)
        attributs = st.bus.attributs(nom) if genre == CORRESPONDANCE.INTERNE else st.bus.attributs_reglage(nom)
        return defaut if attributs is None else attributs

    def __getitem__(self, nom):
        valeur = self.get(nom, _ABSENT)
        if valeur is _ABSENT:
            raise KeyError(nom)
        return valeur

    def __contains__(self, nom):
        return self.get(nom, _ABSENT) is not _ABSENT

    def __setitem__(self, nom, valeur):
        st = self.st
        genre = self._cible(nom)
        if self.genre == "maj":
            if genre != CORRESPONDANCE.HA:
                raise KeyError("date non modifiable : " + nom)
            st.ha_maj[nom] = valeur
        elif genre == CORRESPONDANCE.HA:
            (st.ha_values if self.genre == "values" else st.ha_attrs)[nom] = valeur
        elif genre == CORRESPONDANCE.INTERNE:
            if self.genre == "values":
                st.bus.ecrire(nom, valeur)
            else:
                st.bus.ecrire(nom, None, valeur)
        else:
            if self.genre == "values":
                st.bus.poser_reglage(nom, valeur)
            else:
                st.bus.poser_reglage(nom, st.bus.lire_reglage(nom), valeur)

    def update(self, autre):
        for nom in autre:
            self[nom] = autre[nom]

    def setdefault(self, nom, defaut):
        if nom not in self:
            self[nom] = defaut
        return self[nom]

    def pop(self, nom):
        st = self.st
        genre = self._cible(nom)
        if genre == CORRESPONDANCE.HA:
            return (st.ha_values if self.genre == "values" else st.ha_attrs).pop(nom)
        if genre == CORRESPONDANCE.INTERNE and self.genre == "attrs":
            ancien = self.get(nom, _ABSENT)
            if ancien is _ABSENT:
                raise KeyError(nom)
            st.bus.supprimer(nom)
            return ancien
        raise KeyError("suppression non prise en charge : " + nom)

    def keys(self):
        noms = []
        for nom in (self.st.ha_values if self.genre == "values" else self.st.ha_attrs).keys():
            noms.append(nom)
        if self.genre != "maj":
            for nom in self.st.bus.noms():
                noms.append(nom)
        return noms


_ABSENT = object()


class State:
    """Monde simulé partagé par tous les modules : entités du monde (HA) + accès au bus du runtime."""
    def __init__(self):
        self.ha_values, self.ha_attrs, self.ha_maj = {}, {}, {}
        self.bus = runtime.Bus(lambda: Clock.t)
        self.values = Vue(self, "values")
        self.attrs = Vue(self, "attrs")
        self.maj = Vue(self, "maj")

    def poser(self, e, v):
        """Écriture du monde extérieur (appareil, utilisateur) : change l'heure de dernier changement si la valeur change."""
        genre = CORRESPONDANCE.HA if e is None else CORRESPONDANCE.cible(e)[0]
        if genre == CORRESPONDANCE.INTERNE:
            self.bus.ecrire(e, v)
        elif genre == CORRESPONDANCE.PROPRE:
            self.bus.poser_reglage(e, v)
        else:
            if self.ha_values.get(e) != v:
                self.ha_maj[e] = Clock.t
            self.ha_values[e] = v

    def lire_ha(self, nom):
        """État d'une entité du monde, au format d'un état HA (None si le nom est inconnu)."""
        if nom not in self.ha_values and nom not in self.ha_attrs:
            return None
        valeur = self.ha_values.get(nom)
        maj = self.ha_maj.get(nom, Clock.t)
        return runtime.Valeur("unknown" if valeur is None else valeur, self.ha_attrs.get(nom, {}), nom, maj, maj, maj)


class Log:
    def info(self, *a):
        pass

    warning = error = info


class Maison(runtime.Monde):
    """Monde simulé : thermomètres, têtes, relais ; reçoit les appels de service des modules."""
    def __init__(self, st, appels):
        self.st = st
        self.appels = appels
        self.passage = 0
        self.sourdes = []         # têtes qui ignorent les commandes

    def lire(self, nom):
        return self.st.lire_ha(nom)

    def appeler(self, domaine, service, donnees, reponse):
        self.call(domaine, service, **donnees)
        return None

    def call(self, domaine, action, **kw):
        enregistre = {}
        for cle in kw:
            enregistre[cle] = kw[cle]
        self.appels.append([self.passage, domaine, action, enregistre])
        e = kw.get("entity_id")
        if domaine == "switch":
            self.st.poser(e, "on" if action == "turn_on" else "off")
        elif domaine == "number" and action == "set_value":
            self.st.poser(e, str(kw["value"]))
        elif domaine == "climate" and e not in self.sourdes:
            if action == "set_hvac_mode":
                self.st.poser(e, kw["hvac_mode"])
            elif action == "set_temperature":
                self.st.attrs.setdefault(e, {})["temperature"] = kw["temperature"]


def charger(nom_module, espace_commun, brut):
    """Charge un module du moteur par le runtime (bus, correspondance, déclencheurs réels) avec la fiche donnée.

    Renvoie l'espace de noms (les globales) du module. `datetime` du module est remplacé par l'horloge simulée."""
    st = espace_commun["state"]
    contexte = runtime.Contexte(brut, monde=espace_commun["service"], horloge=lambda: Clock.t, bus=st.bus,
                                objets={"log": Log()})
    modules = runtime.charger_instance(contexte, [nom_module])
    espace = modules[nom_module].__dict__
    espace["datetime"] = FakeDatetime
    return espace


def iso(t):
    return t.isoformat()


def cloche(heure, debut=10.0, fin=16.0):
    """Courbe de soleil 0..1 (sinus entre `debut` et `fin`)."""
    if heure <= debut or heure >= fin:
        return 0.0
    return math.sin(math.pi * (heure - debut) / (fin - debut))


def evenement(mode, debut, fin):
    return {"mode": mode, "start": iso(debut), "end": iso(fin)}


def calendrier(zones_cal):
    """Planning du scénario : Confort matin et soir, une plage Absent ; 2e zone Confort un soir ; 3e zone sans événement."""
    jours = [DEBUT + real_dt.timedelta(days=j) for j in range(-1, 4)]
    zones = {}
    for i, nom in enumerate(zones_cal):
        evenements = []
        if i == 0:
            for j in jours:
                evenements.append(evenement("ECO", j, j + real_dt.timedelta(days=1)))
                evenements.append(evenement("CONFORT", j + real_dt.timedelta(hours=6, minutes=30), j + real_dt.timedelta(hours=8, minutes=30)))
                evenements.append(evenement("CONFORT", j + real_dt.timedelta(hours=18), j + real_dt.timedelta(hours=22, minutes=30)))
            evenements.append(evenement("ABSENT", DEBUT + real_dt.timedelta(hours=11), DEBUT + real_dt.timedelta(hours=13)))
        elif i == 1:
            for j in jours:
                evenements.append(evenement("ECO", j, j + real_dt.timedelta(days=1)))
            j = DEBUT + real_dt.timedelta(days=1)
            evenements.append(evenement("CONFORT", j + real_dt.timedelta(hours=20), j + real_dt.timedelta(hours=22)))
        zones[nom] = {"events": evenements}
    return {"calendar_ok": True, "zones": zones}


def rejouer(nom_fiche):
    """Rejoue 48 h pour une fiche ; renvoie {"appels": [...], "attributs": {...}} (structure JSON)."""
    with open(os.path.join(DOSSIER_FICHES, nom_fiche + ".yaml"), encoding="utf-8") as f:
        brut = yaml.safe_load(f)
    # La fiche passe par la configuration de l'intégration (entrée + sous-entrées) avant d'être donnée au moteur.
    origine = brut
    brut = config_modele.entree_vers_fiche(*config_modele.fiche_vers_entree(brut))
    # Le rejeu mesure le moteur seul, avec les valeurs de ses références : les valeurs par défaut que la colle pose quand rien
    # n'est saisi (tolérance d'arrivée 0,5 °C, pièce de sécurité = pièce de vie) sont retirées ; elles ont leurs propres bancs.
    if (origine.get("reglages") or {}).get("TOLERANCE_ARRIVEE") is None:
        brut["reglages"].pop("TOLERANCE_ARRIVEE", None)
        if not brut["reglages"] and "reglages" not in origine:
            brut.pop("reglages")
    if isinstance(origine.get("chaudiere"), dict) and origine["chaudiere"].get("piece_securite") is None:
        brut["chaudiere"].pop("piece_securite", None)
    st = State()
    appels = []
    maison = Maison(st, appels)
    commun = {"state": st, "service": maison}
    Clock.t = DEBUT
    st.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
    reg = charger("regulateur", commun, brut)
    app = charger("apprentissage", commun, brut)
    dal = charger("modele_dalle", commun, brut)
    gar = charger("garde_fou", commun, brut)
    gaz = charger("gaz", commun, brut)

    zones = list(reg["ZONES"].keys())
    relais = reg["RELAIS"]
    emetteur = brut["emetteur"]
    tau_dalle_h = 1.5 if emetteur == "plancher" else 0.3
    sonde_ext = (brut.get("exterieur") or {}).get("sonde")
    cal_zones = brut["calendrier"]["zones"]

    st.values.update({
        "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
        "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
        "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
        "input_number.chauffage_fenetre_duree": "10", "input_boolean.chauffage_pilotage_reel": "off",
        "input_boolean.chauffage_general": "on", "input_boolean.chauffage_learning_enable": "on",
        "input_boolean.chauffage_apprentissage_perturbe": "off", "input_boolean.chauffage_essais": "off",
    })
    st.attrs["pyscript.chauffage_calendar_state"] = calendrier(cal_zones)
    st.values[relais] = "off"
    # Têtes : en mode « heat », consigne de repos, aucune demande.
    tetes_zone = {}
    for nom in zones:
        tetes_zone[nom] = list(reg["ZONES"][nom]["tetes"])
        for tete in tetes_zone[nom]:
            st.values[tete] = "heat"
            st.attrs[tete] = {"temperature": 5.0, "hvac_action": "idle"}
            decalage = reg["DECALAGES"].get(tete)
            if decalage:
                st.values[decalage] = "0"
    # Mondes : températures de départ, filtre de dalle (eau -> pièce) par zone.
    temp = {}
    dalle = {}
    for i, nom in enumerate(zones):
        temp[nom] = 17.5 + 0.2 * i
        dalle[nom] = 0.0
    precedent = {}
    relais_avant = "off"

    for p in range(NB_PASSAGES):
        t = DEBUT + real_dt.timedelta(minutes=PAS_MIN * p)
        Clock.t = t
        maison.passage = p
        heure = t.hour + t.minute / 60.0
        jour = (t - DEBUT).days
        # --- Monde : météo, soleil, planning de pilotage ---
        ext = 4.0 + 3.0 * math.sin(2 * math.pi * (heure - 9.0) / 24.0) - 1.0 * jour
        st.attrs[reg["METEO"]] = {"temperature": round(ext, 1)}
        if sonde_ext:
            st.poser(sonde_ext, str(round(ext, 1)))
        serie = []
        for k in range(48):
            h = (heure + 0.5 * k) % 24.0
            serie.append(round(6.0 * cloche(h) * (0.5 if jour == 0 else 1.0), 2))
        solaire = {"pas_minutes": 30, "zones": {}}
        for nom in zones:
            solaire["zones"][nom] = serie
        st.attrs["pyscript.chauffage_solaire_prevision"] = solaire
        if p == PASSAGE_PILOTAGE_REEL:
            st.poser("input_boolean.chauffage_pilotage_reel", "on")
        if p == PASSAGE_GENERAL_OFF[0]:
            st.poser("input_boolean.chauffage_general", "off")
        if p == PASSAGE_GENERAL_OFF[1]:
            st.poser("input_boolean.chauffage_general", "on")
        if p == PASSAGE_RELAIS_MAIN[0]:
            st.poser(relais, "on")
        if p == PASSAGE_RELAIS_MAIN[1]:
            st.poser(relais, "off")
        premiere = zones[0]
        if p == PASSAGE_TETE_NE_SUIT_PAS[0]:
            maison.sourdes = [tetes_zone[premiere][0]]
        if p == PASSAGE_TETE_NE_SUIT_PAS[1]:
            maison.sourdes = []
        # --- Monde : thermique de chaque pièce (eau seulement si le relais est fermé ET une tête est ouverte) ---
        eau_on = st.values.get(relais) == "on"
        for i, nom in enumerate(zones):
            ouverte = False
            for tete in tetes_zone[nom]:
                consigne = st.attrs[tete].get("temperature")
                if st.values.get(tete) == "heat" and consigne is not None and consigne > FERMETURE_SEUIL_C:
                    ouverte = True
            cible_dalle = 1.0 if (eau_on and ouverte) else 0.0
            dalle[nom] += (cible_dalle - dalle[nom]) * (PAS_MIN / 60.0) / tau_dalle_h
            k = 0.035 + 0.005 * i
            puissance = 0.55 + 0.1 * (i % 3)
            interne = 0.1 if (18.0 <= heure <= 23.0) else 0.0
            soleil = 0.4 * cloche(heure) * (0.5 if jour == 0 else 1.0)
            fuite = 0.0
            if i == 2 and PASSAGE_FENETRE[0] <= p < PASSAGE_FENETRE[1]:
                fuite = 6.0
            dT = (k * (ext - temp[nom]) + interne + soleil + puissance * dalle[nom] - fuite) * (PAS_MIN / 60.0)
            temp[nom] += dT
            for tete in tetes_zone[nom]:
                action = "heating" if (ouverte and st.values.get(tete) == "heat") else "idle"   # la tête ouverte rapporte « heating »
                if st.attrs[tete].get("hvac_action") != action:
                    st.maj[tete] = t
                st.attrs[tete]["hvac_action"] = action
                st.attrs[tete]["current_temperature"] = round(temp[nom], 1)
            capteur = reg["ZONES"][nom]["sonde"]
            st.poser(capteur, str(round(temp[nom], 1)))
        # --- Boutons « pile changée » ---
        if p == PASSAGE_PILE_TETE:
            tete = tetes_zone[premiere][0]
            bouton = reg["TETES"][tete]["bouton"]
            st.poser(bouton, iso(t))
        if p == PASSAGE_PILE_THERMOMETRE:
            for bouton in reg["PILES_BOUTONS_THERMOMETRES"]:
                if reg["PILES_BOUTONS_THERMOMETRES"][bouton] == zones[1 % len(zones)]:
                    st.poser(bouton, iso(t))
        # --- Modules (ordre du système : régulateur, apprentissage, modèle dalle, garde-fou, gaz) ---
        if p == 0:
            reg["regulateur_startup"]()
            dal["modele_dalle_demarrage"]()
            gar["garde_fou_demarrage"]()
            gaz["gaz_demarrage"]()
        if p == PASSAGE_PILE_TETE:
            bouton = reg["TETES"][tetes_zone[premiere][0]]["bouton"]
            reg["regulateur_pile_tete"](var_name=bouton, value=st.values[bouton])
        reg["regulateur_periodique"]()
        for nom in zones:
            capteur = reg["ZONES"][nom]["sonde"]
            valeur = st.values.get(capteur)
            if precedent.get(capteur) != valeur:
                app["nouvelle_mesure"](var_name=capteur, value=valeur)
            precedent[capteur] = valeur
        if p % 3 == 0:
            app["apprentissage_periodique"]()
        if p % 12 == 0:
            app["apprentissage_journal"]()
        dal["modele_dalle_periodique"]()
        relais_apres = st.values.get(relais)
        if relais_apres != relais_avant:
            gar["garde_fou_relais"](value=relais_apres, old_value=relais_avant)
            gaz["gaz_relais"](value=relais_apres)
        relais_avant = relais_apres
        gar["garde_fou_periodique"]()
        if p % 2 == 0:
            gaz["gaz_periodique"]()
        if p == 240:
            gar["garde_fou_resume"]()
        yield p, st, appels


def instantane(st, entites):
    sortie = {}
    for e in entites:
        sortie[e] = {"v": st.values.get(e), "a": copy.deepcopy(st.attrs.get(e, {}))}
    return sortie


def normaliser(x):
    """Rend la structure comparable en JSON (dates en texte, clés triées par le dump)."""
    return json.loads(json.dumps(x, sort_keys=True, default=str))


def enregistrer(nom_fiche):
    """Rejeu complet d'une fiche : {"appels": [...], "attributs": {passage: {entité: {v, a}}}}."""
    attributs = {}
    appels = []
    for p, st, appels in rejouer(nom_fiche):
        publies = []
        for e in sorted(st.attrs.keys()):
            if e.startswith("pyscript.chauffage_"):
                publies.append(e)
        if p % PAS_ATTRIBUTS_AUTRES == 0 or p == NB_PASSAGES - 1:
            attributs[str(p)] = instantane(st, publies)
        elif p % PAS_ATTRIBUTS_REGULATEUR == 0:
            attributs[str(p)] = instantane(st, ["pyscript.chauffage_regulateur"])
    return normaliser({"fiche": nom_fiche, "passages": NB_PASSAGES, "appels": appels, "attributs": attributs})


def masquer(x):
    """Remplace chaque valeur terminale par une empreinte courte (« h » + 8 caractères hexadécimaux ; la lettre évite que des chiffres seuls soient pris pour un numéro de téléphone) en gardant la structure.
    Les références ne contiennent ainsi aucune valeur numérique apprise ni date : elles détectent tout changement
    de valeur (l'empreinte change) et tolèrent les clés nouvelles (absentes de la référence, donc ignorées)."""
    if isinstance(x, dict):
        sortie = {}
        for cle in x:
            sortie[cle] = masquer(x[cle])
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
        # Noms de fiches facultatifs après `--ecrire` : seules ces références sont réécrites (les autres restent figées).
        cibles = [a for a in sys.argv[1:] if a != "--ecrire"] or FICHES
        for nom in cibles:
            donnees = masquer(enregistrer(nom))
            with open(chemin_reference(nom), "w", encoding="utf-8") as f:
                json.dump(donnees, f, sort_keys=True, indent=0, separators=(",", ":"), ensure_ascii=False)
            print("écrit", chemin_reference(nom), len(donnees["appels"]), "appels,", os.path.getsize(chemin_reference(nom)), "octets")
    else:
        print("Usage : python3 -B tests/rejouer.py --ecrire")
