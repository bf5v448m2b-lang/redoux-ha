"""Banc du rôle « consigne » des têtes (régulateur) : table des consignes envoyées, retenue, compensation, demande de chaleur.

Le rôle « vanne » (défaut) est couvert par les autres bancs et par tests/test_reference_defauts.py.
Les cas marqués « M3 » (sonde déportée) sont dans la partie 3 de ce fichier.
"""
import copy
import datetime as real_dt
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rejouer

DOSSIER_FICHES = rejouer.DOSSIER_FICHES
ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def instant(h, m=0, jour=0):
    return rejouer.DEBUT + real_dt.timedelta(days=jour, hours=h, minutes=m)


class MaisonSelect(rejouer.Maison):
    """Service simulé qui connaît aussi select.select_option."""
    def call(self, domaine, action, **kw):
        if domaine == "select":
            self.appels.append([self.passage, domaine, action, dict(kw)])
            self.st.poser(kw["entity_id"], kw["option"])
            return
        return rejouer.Maison.call(self, domaine, action, **kw)


class Monde:
    """Régulateur chargé sur une fiche de test, état HA simulé et appels de service enregistrés."""
    def __init__(self, nom_fiche, reel=True, adapter=None):
        with open(os.path.join(DOSSIER_FICHES, nom_fiche + ".yaml"), encoding="utf-8") as f:
            brut = yaml.safe_load(f)
        if adapter is not None:
            adapter(brut)
        self.st = rejouer.State()
        self.appels = []
        self.maison = MaisonSelect(self.st, self.appels)
        rejouer.Clock.t = rejouer.DEBUT
        self.reg = rejouer.charger("regulateur", {"state": self.st, "service": self.maison}, brut)
        # Scénarios à sauts de température de plusieurs °C entre deux passages : filtre des sauts brusques désactivé
        # (il est testé dans test_regulateur.py).
        self.reg["SAUT_BRUSQUE_C"] = 99.0
        st = self.st
        st.attrs["zone.home"] = {"latitude": 47.0, "longitude": 2.0}
        st.values.update({
            "input_number.chauffage_confort": "20.0", "input_number.chauffage_eco": "17.0",
            "input_number.chauffage_absent": "14.0", "input_number.chauffage_hors_gel": "10.0",
            "input_number.chauffage_cycle_min": "15", "input_number.chauffage_fenetre_delta": "0.8",
            "input_number.chauffage_fenetre_duree": "10",
            "input_boolean.chauffage_pilotage_reel": "on" if reel else "off",
            "input_boolean.chauffage_general": "on", "input_boolean.chauffage_essais": "off",
        })
        st.attrs["pyscript.chauffage_calendar_state"] = rejouer.calendrier(brut["calendrier"]["zones"])
        # Extérieur à 19 °C : la détection de fenêtre (chute de température avec pièce 3 °C au-dessus de l'extérieur) ne se
        # déclenche pas sur les chutes brusques des scénarios.
        st.attrs[self.reg["METEO"]] = {"temperature": 19.0}
        relais = self.reg["RELAIS"]
        if relais:
            st.values[relais] = "off"
        marche = self.reg["MARCHE"]
        if marche:
            st.values[marche] = "off"
        self.zones = list(self.reg["ZONES"].keys())
        for nom in self.zones:
            for tete in self.reg["ZONES"][nom]["tetes"]:
                st.values[tete] = "heat"
                st.attrs[tete] = {"temperature": 15.0, "hvac_action": "idle", "target_temp_step": 0.5,
                                  "min_temp": 5.0, "max_temp": 30.0, "current_temperature": 18.0}
                decalage = self.reg["DECALAGES"].get(tete)
                if decalage:
                    st.values[decalage] = "0"
        self.temps = {}
        # Entités de sonde déportée : nombre (0 à 99,9, pas 0,1), interrupteur ou liste de choix.
        for nom in self.zones:
            for tete in self.reg["ZONES"][nom]["tetes"]:
                info = self.reg["SONDES_DEPORTEES"].get(tete)
                if info:
                    st.values[info["valeur"]] = "0"
                    st.attrs[info["valeur"]] = {"min": 0.0, "max": 99.9, "step": 0.1}
                    if info["choix"]:
                        st.values[info["choix"]] = "on" if info["choix"].startswith("switch.") else info["externe"]

    def tete(self, nom, n=0):
        return self.reg["ZONES"][nom]["tetes"][n]

    def poser_temperatures(self, valeurs):
        """valeurs : {pièce: température}. Les relevés sont frais à chaque passage."""
        for nom in valeurs:
            capteur = self.reg["ZONES"][nom]["sonde"]
            self.temps[nom] = valeurs[nom]
            self.st.poser(capteur, str(valeurs[nom]))
            self.st.maj[capteur] = rejouer.Clock.t

    def passe(self, t, valeurs=None):
        rejouer.Clock.t = t
        self.maison.passage += 1
        if valeurs:
            self.temps.update(valeurs)
        self.poser_temperatures(self.temps)
        self.reg["executer_regulateur"]()
        return self.st.attrs["pyscript.chauffage_regulateur"]

    def memoire(self):
        return self.st.attrs["pyscript.chauffage_regulateur_memoire"]

    def appels_de(self, entite, domaine=None, action=None, depuis=0):
        res = []
        for a in self.appels[depuis:]:
            if a[3].get("entity_id") != entite:
                continue
            if domaine and a[1] != domaine:
                continue
            if action and a[2] != action:
                continue
            res.append(a)
        return res

    def consignes_envoyees(self, tete, depuis=0):
        valeurs = []
        for a in self.appels_de(tete, "climate", "set_temperature", depuis):
            valeurs.append(a[3]["temperature"])
        return valeurs

    def modele(self, nom, tete, applique):
        self.st.attrs["pyscript.chauffage_modele"] = {"zones": {nom: {"ecart_tetes": {tete: {"applique": applique}}}}}


def zone_craquee(etat, chauffe, temperature, cible, cible_demandee=17.0):
    return {"etat": etat, "chauffe": chauffe, "temperature": temperature, "cible_optimisee": cible,
            "cible_demandee": cible_demandee}


FERMEE = {"ouverte": False, "depuis": "2054-12-10T19:00:00+01:00"}
OUVERTE = {"ouverte": True, "depuis": "2054-12-10T19:00:00+01:00"}


def appeler(m, nom, tete, zone, vanne, memoire, journal, now=None):
    return m.reg["consigne_tete"](nom, zone, vanne, tete, m.st.attrs.get("pyscript.chauffage_modele", {}), memoire,
                                  now or instant(19), journal)


# ------------------------------------------------------------
# 1. Table du § 3.1, état par état, sur une pièce « consigne » de chaque fiche (radiateurs et plancher)
# ------------------------------------------------------------
for fiche, piece in [("radiateurs_consigne_autonome", "sejour"), ("mixte_relais", "bureau")]:
    print("1. table des consignes —", fiche)
    m = Monde(fiche)
    tete = m.tete(piece)
    check(m.reg["ROLES_ZONES"][piece] == "consigne", fiche + " : la pièce " + piece + " est en rôle consigne")
    m.st.values["input_number.chauffage_hors_gel"] = "9.0"
    for comp, texte in [(0.0, "sans compensation"), (1.0, "compensation 1,0")]:
        m.modele(piece, tete, comp)
        j = []
        mem = {}
        v, retenue, c = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 20.0), OUVERTE, mem, j)
        check(v == 20.0 + comp and not retenue and c == comp, "CHAUFFE (%s) : cible + compensation = %s" % (texte, v))
        v, retenue, c = appeler(m, piece, tete, zone_craquee("PRECHAUFFE", True, 17.0, 19.2), OUVERTE, {}, j)
        # Correction : la tête doit chauffer, l'arrondi se fait au pas supérieur (19,2 -> 19,5 ; 20,2 -> 20,5)
        attendu = 19.5 if comp == 0.0 else 20.5
        check(v == attendu and not retenue, "PRECHAUFFE (%s) : visée 19,2 arrondie au pas supérieur = %s" % (texte, v))
        v, retenue, c = appeler(m, piece, tete, zone_craquee("SONDE_INDISPONIBLE", False, None, 17.0), FERMEE, {}, j)
        check(v == 17.0 + comp and not retenue, "SONDE_INDISPONIBLE (%s) : consigne du calendrier + compensation = %s" % (texte, v))
        for etat in ["CIBLE_ATTEINTE", "ATTENTE_SOLAIRE", "FIN_ANTICIPEE", "TOLERANCE_PIECE_OUVERTE", "PRECHAUFFE_ATTEINTE"]:
            v, retenue, c = appeler(m, piece, tete, zone_craquee(etat, False, 20.3, 20.0), FERMEE, {}, j)
            check(v == 19.5 and retenue and c == 0.0, "%s (%s) : retenue 19,5, jamais de compensation" % (etat, texte))
        v, retenue, c = appeler(m, piece, tete, zone_craquee("HORS_GEL", False, 12.0, 10.0), FERMEE, {}, j)
        check(v == 10.0 and not retenue and c == 0.0, "HORS_GEL (%s) : consigne hors-gel, sans compensation" % texte)
        v, retenue, c = appeler(m, piece, tete, zone_craquee("FENETRE_OUVERTE", False, 15.0, 20.0), FERMEE, {}, j)
        check(v == 9.0 and not retenue and c == 0.0, "FENETRE_OUVERTE (%s) : consigne hors-gel réglée (9,0)" % texte)
    # Bornes de la tête et plafond de la compensation
    m.modele(piece, tete, 5.0)
    v, _, c = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 20.0), OUVERTE, {}, [])
    check(c == 3.0 and v == 23.0, "compensation plafonnée à 3,0 °C (reçu %s, %s)" % (c, v))
    m.st.attrs[tete]["max_temp"] = 21.0
    v, _, _ = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 20.0), OUVERTE, {}, [])
    check(v == 21.0, "consigne bornée par max_temp de la tête (21,0)")
    m.st.attrs[tete]["max_temp"] = 30.0
    m.modele(piece, tete, -1.0)
    v, _, c = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 20.0), OUVERTE, {}, [])
    check(c == 0.0 and v == 20.0, "compensation négative ignorée (jamais une consigne abaissée)")
    m.st.attrs.pop("pyscript.chauffage_modele")
    m.st.attrs[tete]["target_temp_step"] = 1.0
    v, _, _ = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 19.4), OUVERTE, {}, [])
    check(v == 20.0, "pas de la tête (1,0) : 19,4 arrondi au pas supérieur, 20,0")
    v, _, _ = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 19.0), OUVERTE, {}, [])
    check(v == 19.0, "pas de la tête (1,0) : 19,0 (déjà un multiple du pas) reste 19,0")
    v, _, _ = appeler(m, piece, tete, zone_craquee("SONDE_INDISPONIBLE", False, None, 17.0, 19.4), FERMEE, {}, [])
    check(v == 19.0, "pas de la tête (1,0) : sans chauffe décidée (sonde indisponible), arrondi au plus proche : 19,0")
    v, retenue, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.7, 20.0), FERMEE, {}, [])
    check(retenue and v == 20.0, "pas de la tête (1,0) : la retenue reste au pas inférieur (20,7 - 0,5 = 20,2 -> 20,0)")
    del m.st.attrs[tete]["target_temp_step"]
    v, _, _ = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 18.5, 19.4), OUVERTE, {}, [])
    check(v == 19.5, "pas absent : pas par défaut 0,5 (19,4 -> 19,5)")
    v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), OUVERTE, {}, [])
    check(v == 20.0, "vanne encore commandée ouverte sans chauffe : cible optimisée (passage d'eau), pas de retenue")

# ------------------------------------------------------------
# 2. Retenue : valeur d'entrée, anti-pompage, abaissements (a) (b) (c), journal
# ------------------------------------------------------------
print("2. retenue")
m = Monde("mixte_relais")
piece, tete = "bureau", m.tete("bureau")
m.st.values["input_number.chauffage_hors_gel"] = "10.0"
for temperature, attendu, texte in [(20.3, 19.5, "arrondie vers le bas"), (20.0, 19.5, "T-0,5 = 19,5"), (20.9, 20.0, "bornée par la cible"),
                                    (10.2, 10.0, "bornée par le hors-gel (cible 10,0 : T-0,5 = 9,5)")]:
    cible = 10.0 if temperature < 11 else 20.0
    v, retenue, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, temperature, cible), FERMEE, {}, [])
    check(v == attendu and retenue, "entrée T=%s : retenue %s (%s)" % (temperature, v, texte))
# consigne hors-gel réglée au-dessus de la valeur calculée
m.st.values["input_number.chauffage_hors_gel"] = "19.8"
v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, {}, [])
check(v == 19.8, "retenue jamais sous le hors-gel (19,8)")
m.st.values["input_number.chauffage_hors_gel"] = "10.0"

# jamais relevée
mem, j = {}, []
t0 = instant(19)
v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0)
v2, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 21.5, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=30))
check(v == 19.5 and v2 == 19.5, "la pièce monte à 21,5 : la retenue n'est pas relevée")
check(not j, "aucune ligne de journal tant qu'elle ne bouge pas")
# (b) la période suivante est plus basse : tout de suite, sans attendre 15 min
v3, _, _ = appeler(m, piece, tete, zone_craquee("FIN_ANTICIPEE", False, 21.5, 19.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=35))
check(v3 == 19.0, "(b) cible 19,0 < retenue : abaissée à 19,0 aussitôt (reçu %s)" % v3)
check(len(j) == 1 and j[0]["evenement"] == "RETENUE_ABAISSEE", "(b) journal RETENUE_ABAISSEE")
# (a) la tête va rouvrir : T - R < 0,2, au plus une fois par 15 min
mem, j = {}, []
appeler(m, piece, tete, zone_craquee("ATTENTE_SOLAIRE", False, 20.3, 20.0), FERMEE, mem, j, t0)
v, _, _ = appeler(m, piece, tete, zone_craquee("ATTENTE_SOLAIRE", False, 19.6, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=5))
check(v == 19.5 and not j, "(a) avant 15 min : retenue inchangée (19,5)")
v, _, _ = appeler(m, piece, tete, zone_craquee("ATTENTE_SOLAIRE", False, 19.6, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=16))
check(v == 19.0 and len(j) == 1 and j[0]["evenement"] == "RETENUE_ABAISSEE", "(a) après 15 min : abaissée à 19,0 (reçu %s)" % v)
# (c) une tête chauffe pendant la retenue : un pas plus bas, au plus une fois par 15 min
mem, j = {}, []
appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0)
m.st.attrs[tete]["hvac_action"] = "heating"
v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=5))
check(v == 19.5 and not j, "(c) avant 15 min : pas encore abaissée")
v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=16))
check(v == 19.0 and len(j) == 1, "(c) la tête chauffe encore : un pas plus bas (19,0), reçu %s" % v)
v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=20))
check(v == 19.0 and len(j) == 1, "(c) pas de seconde baisse avant 15 min de plus")
# jusqu'au plancher : RETENUE_INEFFICACE une seule fois
heure = 20
for i in range(40):
    v, _, _ = appeler(m, piece, tete, zone_craquee("CIBLE_ATTEINTE", False, 20.3, 20.0), FERMEE, mem, j, t0 + real_dt.timedelta(minutes=16 * (i + 2)))
check(v == 10.0, "(c) la retenue s'arrête au hors-gel (10,0), reçu %s" % v)
inefficaces = [x for x in j if x["evenement"] == "RETENUE_INEFFICACE"]
check(len(inefficaces) == 1, "RETENUE_INEFFICACE journalisée une seule fois (%d)" % len(inefficaces))
# la retenue est effacée dès que la chauffe reprend
v, retenue, _ = appeler(m, piece, tete, zone_craquee("CHAUFFE", True, 19.7, 20.0), OUVERTE, mem, j, t0 + real_dt.timedelta(minutes=800))
check(v == 20.0 and not retenue and mem["retenues"][tete]["retenue"] is None, "chauffe reprise : consigne = cible, retenue effacée")
m.st.attrs[tete]["hvac_action"] = "idle"

# ------------------------------------------------------------
# 3. Régulateur complet (mixte : plancher en vanne + une pièce « consigne », relais) en pilotage réel
# ------------------------------------------------------------
print("3. régulateur complet, pièce mixte")


def sans_sonde(brut):
    """Tête consigne sans sonde déportée : elle règle sur sa propre mesure, la compensation s'applique."""
    del brut["pieces"]["bureau"]["tetes"][0]["sonde_deportee"]


m = Monde("mixte_relais", adapter=sans_sonde)
bureau, sejour = m.tete("bureau"), m.tete("sejour")
decal_bureau = "number.test_tete_bureau_1_decalage"
# 18:40 : tout est chaud (Confort 20 à partir de 18:00) ; le pilotage réel démarre
r = m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
z = r["zones"]["bureau"]
check(z["role_tetes"] == "consigne" and r["zones"]["sejour"]["role_tetes"] == "vanne", "rôles publiés par zone")
check(z["retenue_active"] is True and z["etat"] == "CIBLE_ATTEINTE", "bureau chaud : retenue active")
check(z["consigne_tete"] == {bureau: 20.0}, "consigne publiée pour la tête (%s)" % z["consigne_tete"])
check(r["zones"]["sejour"]["consigne_tete"] is None and r["zones"]["sejour"]["compensation_tetes"] == {}, "zone vanne : aucune consigne de tête publiée")
envoye = m.consignes_envoyees(bureau)
check(envoye == [20.0], "pièce à 21,0 : retenue 20,0 (T - 0,5 = 20,5, bornée par la cible), reçu %s" % envoye)
check(m.consignes_envoyees(sejour) == [5.0], "la pièce plancher (rôle vanne) reçoit la consigne de fermeture 5")
check(m.appels_de(decal_bureau) == [], "décalage local jamais écrit sur la tête consigne")
check(len(m.appels_de("number.test_tete_sejour_1_decalage", "number", "set_value")) == 1, "décalage écrit sur la tête vanne")

# 19:00 : le bureau passe sous le seuil : chauffe -> consigne = cible + compensation, retenue relâchée le même passage
m.modele("bureau", bureau, 1.5)
avant = len(m.appels)
r = m.passe(instant(19, 0), {"bureau": 18.0})
z = r["zones"]["bureau"]
check(z["etat"] == "CHAUFFE" and z["chauffe"] and not z["retenue_active"], "bureau à 18,0 : CHAUFFE, retenue relâchée")
check(z["consigne_tete"] == {bureau: 21.5} and z["compensation_tetes"] == {bureau: 1.5}, "consigne 20,0 + 1,5 = 21,5 envoyée le même passage")
check(m.consignes_envoyees(bureau, avant) == [21.5], "appel de service : consigne 21,5")
check(m.memoire()["retenues"][bureau]["retenue"] is None, "retenue effacée en mémoire")
check(r["relais_souhaite"] is False and z["vanne_ouverte"] is True, "vanne commandée ouverte, relais en attente de confirmation")

# La tête chauffe à 19:05 : elle confirme, le relais part
m.st.attrs[bureau]["hvac_action"] = "heating"
r = m.passe(instant(19, 5))
check(r["zones"]["bureau"]["eau"] == "confirmee" and r["zones"]["bureau"]["demande_tetes"] is True, "tête qui chauffe : eau confirmée, demande_tetes")
check(r["relais_souhaite"] is True, "relais souhaité fermé")
# 19:10 : la tête se coupe d'elle-même (consigne atteinte pour elle) : satisfaite, pas de renvoi
m.st.attrs[bureau]["hvac_action"] = "idle"
avant = len(m.appels)
r = m.passe(instant(19, 10))
z = r["zones"]["bureau"]
check(z["eau"] == "satisfaite" and z["chauffe"] is True, "tête satisfaite : eau = satisfaite, la décision de chauffe reste")
journal = m.memoire()["journal"]
check([x for x in journal if x["evenement"] == "TETE_SATISFAITE" and x["zone"] == "bureau"], "journal TETE_SATISFAITE")
r = m.passe(instant(19, 15))
check(r["relais_souhaite"] is False and r["relais_raison"] == "Plus aucune tête ne demande de chaleur.",
      "relais arrêté après %d min sans demande : raison '%s'" % (m.reg["TETES_FERMEES_MAX_MIN"], r["relais_raison"]))
check(r["coupures_tetes_fermees"] == 0, "coupures_tetes_fermees non incrémenté")
notifs = [a for a in m.appels if a[2] == "create" and "tetes_fermees" in str(a[3].get("notification_id"))]
check(not notifs, "aucune notification « têtes refermées »")
check(len([x for x in m.memoire()["journal"] if x["evenement"] == "TETE_SATISFAITE"]) == 1, "TETE_SATISFAITE une seule fois par épisode")
check(m.consignes_envoyees(bureau, avant) == [], "aucun renvoi de la consigne à la tête satisfaite")
check(len(m.appels_de(bureau, "climate", "set_hvac_mode")) == 0, "le mode chauffage n'est pas renvoyé (la tête est déjà en chauffage)")

# Pièce mixte : la pièce vanne (séjour) chauffe en même temps, commandes 30 / 5 inchangées
m = Monde("mixte_relais")
sejour, bureau = m.tete("sejour"), m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
r = m.passe(instant(19, 0), {"sejour": 18.0, "bureau": 18.0})
check(m.consignes_envoyees(sejour)[-1] == 30.0 and m.consignes_envoyees(bureau)[-1] == 20.0,
      "pièce mixte : séjour (vanne) 30,0 et bureau (consigne) 20,0")
check(m.appels_de(decal_bureau) == [], "pièce mixte : décalage jamais écrit sur la tête consigne")

# Tête qui chauffe pendant la retenue : jamais comptée comme demande, eau « non_fermee »
m = Monde("mixte_relais")
bureau = m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
m.st.attrs[bureau]["hvac_action"] = "heating"
r = m.passe(instant(19, 0))
z = r["zones"]["bureau"]
r = m.passe(instant(19, 5))
z = r["zones"]["bureau"]
check(z["retenue_active"] and z["eau"] == "non_fermee", "tête qui chauffe pendant la retenue : eau non_fermee")
check(r["relais_souhaite"] is False and z["chauffe"] is False, "tête en retenue non comptée comme demande : relais éteint")
check(z["demande_tetes"] is True, "demande_tetes publiée (diagnostic)")

# Préchauffe : la consigne envoyée est la visée de préchauffe (Confort 20,0 - tolérance d'arrivée 0,8 = 19,2, arrondie au pas)
m = Monde("mixte_relais")
bureau = m.tete("bureau")
r = m.passe(instant(17, 50), {"sejour": 21.0, "chambre": 21.0, "bureau": 17.0})
z = r["zones"]["bureau"]
check(z["etat"] == "PRECHAUFFE" and z["chauffe"], "bureau à 17,0 avant le Confort de 18:00 : PRECHAUFFE (%s)" % z["etat"])
visee = z["prochaine_relance"]["cible_prechauffe"]
check(z["consigne_tete"] == {bureau: m.reg["arrondi_pas"](visee, 0.5, False, True)}, "consigne = visée de préchauffe %s arrondie au pas supérieur (%s)" % (visee, z["consigne_tete"]))
check(m.consignes_envoyees(bureau)[-1] == z["consigne_tete"][bureau], "la visée est envoyée à la tête")

# « ne suit pas » : la consigne relue reste différente de la consigne envoyée
m = Monde("mixte_relais")
bureau = m.tete("bureau")
m.maison.sourdes = [bureau]
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
for minute in range(45, 120, 5):
    m.passe(instant(18, 40) + real_dt.timedelta(minutes=minute - 40))
journal = m.memoire()["journal"]
evenements = []
for x in journal:
    if x["zone"] == "bureau":
        evenements.append(x["evenement"])
check("TETE_COMMANDE_RENVOYEE" in evenements and "TETE_NE_SUIT_PAS" in evenements,
      "consigne relue différente : renvoi puis alerte « ne suit pas » (%s)" % evenements)
check(len(m.consignes_envoyees(bureau)) >= 3, "renvois de la consigne (%d envois)" % len(m.consignes_envoyees(bureau)))
alertes = [a for a in m.appels if a[2] == "create" and "chauffage_tete_" in str(a[3].get("notification_id"))]
check(len(alertes) >= 1 and "climate." not in alertes[0][3]["message"], "notification de la tête sans identifiant d'entité")

# Simulation : aucune commande de tête, mais la consigne est publiée
m = Monde("mixte_relais", reel=False)
r = m.passe(instant(19, 0), {"sejour": 21.0, "chambre": 21.0, "bureau": 18.0})
check(r["zones"]["bureau"]["consigne_tete"] == {m.tete("bureau"): 20.0}, "simulation : consigne publiée")
check(not [a for a in m.appels if a[1] in ("climate", "switch", "number")], "simulation : aucun appel climate / switch / number")

# Relais fermé à la main : les têtes de la pièce de sécurité (séjour, vanne) s'ouvrent ; une pièce de sécurité en rôle consigne
# reçoit consigne_ouverture
with open(os.path.join(DOSSIER_FICHES, "mixte_relais.yaml"), encoding="utf-8") as f:
    brut = yaml.safe_load(f)
brut["chaudiere"]["piece_securite"] = "bureau"
m = Monde("mixte_relais")
m.reg = rejouer.charger("regulateur", {"state": m.st, "service": m.maison}, brut)
bureau = m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
m.st.poser("switch.test_chaudiere", "on")
avant = len(m.appels)
m.passe(instant(18, 45))
check(m.consignes_envoyees(bureau, avant)[-1:] == [30.0], "relais fermé à la main : tête consigne de la pièce de sécurité ouverte (30,0)")

# ------------------------------------------------------------
# 4. Sonde déportée (M3)
# ------------------------------------------------------------
print("4. sonde déportée")
SONDE = "number.test_tete_bureau_1_sonde"
CHOIX_SWITCH = "switch.test_tete_bureau_1_sonde_externe"
CHOIX_SELECT = "select.test_tete_bureau_1_choix_sonde"


def avec_switch(brut):
    brut["pieces"]["bureau"]["tetes"][0]["sonde_deportee_choix"] = CHOIX_SWITCH


def avec_select(brut):
    brut["pieces"]["bureau"]["tetes"][0]["sonde_deportee_choix"] = CHOIX_SELECT
    brut["pieces"]["bureau"]["tetes"][0]["choix_externe"] = "external"
    brut["pieces"]["bureau"]["tetes"][0]["choix_interne"] = "internal"


def valeurs_sonde(m, depuis=0):
    res = []
    for a in m.appels_de(SONDE, "number", "set_value", depuis):
        res.append(a[3]["value"])
    return res


for adapter, nom_variante in [(None, "sans choix"), (avec_switch, "choix par interrupteur"), (avec_select, "choix par liste")]:
    m = Monde("mixte_relais", adapter=adapter)
    bureau = m.tete("bureau")
    check(not m.reg["ERREURS_FICHE"], "fiche valide (%s)" % nom_variante)
    # arrondi à 0,1 ; première valeur toujours envoyée
    m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 20.33})
    check(valeurs_sonde(m) == [20.3], "(%s) 20,33 envoyé arrondi : 20,3 (reçu %s)" % (nom_variante, valeurs_sonde(m)))
    m.passe(instant(18, 45), {"bureau": 20.34})
    check(valeurs_sonde(m) == [20.3], "(%s) écart < 0,1 et âge < 15 min : pas d'envoi" % nom_variante)
    m.passe(instant(18, 50), {"bureau": 20.5})
    check(valeurs_sonde(m) == [20.3, 20.5], "(%s) écart de 0,2 : envoi de 20,5" % nom_variante)
    m.passe(instant(18, 55))
    m.passe(instant(19, 0))
    check(valeurs_sonde(m) == [20.3, 20.5], "(%s) 10 min après : pas de renvoi" % nom_variante)
    m.passe(instant(19, 5))
    check(valeurs_sonde(m) == [20.3, 20.5, 20.5], "(%s) renvoi de la même valeur après 15 min" % nom_variante)
    # borné par l'entité
    m.st.attrs[SONDE]["max"] = 20.0
    m.passe(instant(19, 10), {"bureau": 20.7})
    check(valeurs_sonde(m)[-1] == 20.0, "(%s) bornée par le maximum de l'entité (20,0)" % nom_variante)
    # remise sur « externe »
    if adapter is not None:
        avant = len(m.appels)
        m.st.poser(CHOIX_SWITCH if adapter is avec_switch else CHOIX_SELECT, "off" if adapter is avec_switch else "internal")
        m.passe(instant(19, 15))
        if adapter is avec_switch:
            rem = m.appels_de(CHOIX_SWITCH, "switch", "turn_on", avant)
        else:
            rem = m.appels_de(CHOIX_SELECT, "select", "select_option", avant)
            check(rem and rem[0][3]["option"] == "external", "(liste) option exacte « external » demandée")
        check(len(rem) == 1, "(%s) sonde remise sur « externe » (un essai par passage)" % nom_variante)
        # secours : plus de mesure valide depuis 30 min -> sonde interne, puis retour
        m.st.attrs[bureau]["hvac_action"] = "idle"
        avant = len(m.appels)
        m.passe(instant(19, 20), {"bureau": 20.7})       # dernière mesure valide
        m.st.poser("sensor.test_bureau_temperature", "indisponible")
        m.temps["bureau"] = "indisponible"
        for minute in range(25, 60, 5):
            m.passe(instant(19, 0) + real_dt.timedelta(minutes=minute))
            vu = m.memoire()["sondes_deportees"][bureau]["secours"]
            if minute < 50:
                check(not vu, "(%s) pas encore de secours à %d min sans mesure" % (nom_variante, minute - 20))
        check(vu, "(%s) secours « interne » après 30 min sans mesure valide" % nom_variante)
        if adapter is avec_switch:
            check(m.appels_de(CHOIX_SWITCH, "switch", "turn_off", avant), "(interrupteur) sonde interne demandée (turn_off)")
        else:
            internes = [a for a in m.appels_de(CHOIX_SELECT, "select", "select_option", avant) if a[3]["option"] == "internal"]
            check(internes, "(liste) option exacte « internal » demandée")
        check([x for x in m.memoire()["journal"] if x["evenement"] == "SONDE_DEPORTEE_SECOURS"], "(%s) journal SONDE_DEPORTEE_SECOURS" % nom_variante)
        avant = len(m.appels)
        m.st.attrs[SONDE]["max"] = 99.9
        m.passe(instant(20, 0), {"bureau": 20.6})
        check(not m.memoire()["sondes_deportees"][bureau]["secours"], "(%s) retour de la mesure : secours terminé" % nom_variante)
        check([x for x in m.memoire()["journal"] if x["evenement"] == "SONDE_DEPORTEE_RETOUR"], "(%s) journal SONDE_DEPORTEE_RETOUR" % nom_variante)
        if adapter is avec_switch:
            check(m.appels_de(CHOIX_SWITCH, "switch", "turn_on", avant), "(interrupteur) sonde externe rétablie")
        else:
            check(m.appels_de(CHOIX_SELECT, "select", "select_option", avant), "(liste) sonde externe rétablie")
        check(valeurs_sonde(m, avant)[-1:] == [20.6], "(%s) valeur de la pièce renvoyée au retour" % nom_variante)

# Mesure écartée ou estimée : rien n'est envoyé (appel direct)
m = Monde("mixte_relais")
bureau = m.tete("bureau")
info = m.reg["SONDES_DEPORTEES"][bureau]
mem = {}
for zone, texte in [({"source_temperature": "sonde", "mesure_ecartee": "piles", "temperature": 20.0}, "mesure écartée (piles)"),
                    ({"source_temperature": "sonde", "mesure_ecartee": "variation_brusque", "temperature": 20.0}, "mesure écartée (saut brusque)"),
                    ({"source_temperature": "estimation_autres_zones", "mesure_ecartee": None, "temperature": 20.0}, "température estimée"),
                    ({"source_temperature": "derniere_mesure", "mesure_ecartee": None, "temperature": 20.0}, "dernière mesure conservée"),
                    ({"source_temperature": "aucune", "mesure_ecartee": None, "temperature": None}, "aucune mesure")]:
    avant = len(m.appels)
    envoye = m.reg["envoyer_sonde_deportee"](bureau, info, zone, mem, instant(19))
    check(envoye is False and valeurs_sonde(m, avant) == [], "rien envoyé : " + texte)

# Écart tête/pièce publié (diagnostic) ; aucune action de sonde pour les têtes en rôle vanne
m = Monde("mixte_relais")
bureau = m.tete("bureau")
m.st.attrs[bureau]["current_temperature"] = 21.4
r = m.passe(instant(19, 0), {"sejour": 21.0, "chambre": 21.0, "bureau": 20.0})
check(r["zones"]["bureau"]["ecart_tete_piece"] == {bureau: 1.4}, "ecart_tete_piece publié : %s" % r["zones"]["bureau"]["ecart_tete_piece"])
check(r["zones"]["sejour"]["ecart_tete_piece"] is None, "zone vanne : pas d'écart tête/pièce publié")
numeros = set()
for a in m.appels:
    if a[1] == "number":
        numeros.add(a[3]["entity_id"])
check(numeros == {SONDE, "number.test_tete_sejour_1_decalage", "number.test_tete_chambre_1_decalage"},
      "aucune action de sonde sur les têtes en rôle vanne : %s" % sorted(numeros))
check(set(m.reg["SONDES_DEPORTEES"].keys()) == {bureau}, "seule la tête consigne déclare une sonde")

# Compensation : nulle quand la sonde est active, rétablie en secours « interne »
m = Monde("mixte_relais", adapter=avec_switch)
bureau = m.tete("bureau")
m.modele("bureau", bureau, 1.5)
r = m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
r = m.passe(instant(19, 0), {"bureau": 18.0})
z = r["zones"]["bureau"]
check(z["etat"] == "CHAUFFE" and z["compensation_tetes"] == {bureau: 0.0} and z["consigne_tete"] == {bureau: 20.0},
      "sonde active : compensation nulle, consigne 20,0 (%s)" % z["consigne_tete"])
m.st.poser("sensor.test_bureau_temperature", "indisponible")
m.temps["bureau"] = "indisponible"
r = m.passe(instant(19, 25))
z = r["zones"]["bureau"]
check(z["compensation_tetes"] == {bureau: 0.0}, "25 min sans mesure : sonde encore active, compensation nulle")
r = m.passe(instant(19, 30))
z = r["zones"]["bureau"]
check(z["etat"] == "CHAUFFE" and z["compensation_tetes"] == {bureau: 1.5} and z["consigne_tete"] == {bureau: 21.5},
      "secours « interne » : compensation rétablie, consigne 21,5 (%s %s)" % (z["etat"], z["consigne_tete"]))
r = m.passe(instant(19, 35), {"bureau": 18.0})
z = r["zones"]["bureau"]
check(z["compensation_tetes"] == {bureau: 0.0} and z["consigne_tete"] == {bureau: 20.0}, "mesure revenue : compensation de nouveau nulle")

# ------------------------------------------------------------
# 5. Commande « aucune » (chaudière autonome, M4)
# ------------------------------------------------------------
print("5. commande aucune")
MARCHE = "binary_sensor.test_chaudiere_marche"


def sans_marche(brut):
    del brut["chaudiere"]["marche"]


def role_vanne(brut):
    brut["tetes"]["role"] = "vanne"
    for piece in brut["pieces"].values():
        for t in piece["tetes"]:
            for cle in ["sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"]:
                t.pop(cle, None)


def petite_piece(brut):
    brut["pieces"]["bureau"]["chaudiere_seule_limitee"] = True


def appels_interdits(m):
    res = []
    for a in m.appels:
        if a[1] in ("switch", "zha"):
            res.append(a)
    return res


# Journée simulée : têtes qui chauffent quand leur consigne dépasse la pièce, chaudière en marche si une tête chauffe
for adapter, texte in [(None, "rôle consigne"), (role_vanne, "rôle vanne")]:
    m = Monde("radiateurs_consigne_autonome", adapter=adapter)
    check(not m.reg["ERREURS_FICHE"] and m.reg["AUCUNE"] and m.reg["RELAIS"] is None, "(%s) fiche valide, commande aucune, sans relais" % texte)
    temp = {"sejour": 18.0, "chambre": 18.0, "bureau": 18.0}
    demande_vue = False
    marche_vue = False
    r = None
    for i in range(0, 18 * 12):
        t = instant(6, 0) + real_dt.timedelta(minutes=5 * i)
        chauffe_une = False
        for nom in temp:
            tete = m.tete(nom)
            consigne = safe = m.st.attrs[tete].get("temperature")
            chauffe = consigne is not None and consigne > temp[nom] + 0.05 and m.st.values[tete] == "heat"
            if m.maison.sourdes.count(tete) == 0:
                m.st.attrs[tete]["hvac_action"] = "heating" if chauffe else "idle"
            if chauffe:
                chauffe_une = True
                temp[nom] += 0.06
            else:
                temp[nom] -= 0.015
        m.st.poser(MARCHE, "on" if chauffe_une else "off")
        r = m.passe(t, {"sejour": round(temp["sejour"], 2), "chambre": round(temp["chambre"], 2), "bureau": round(temp["bureau"], 2)})
        if r["relais_souhaite"]:
            demande_vue = True
        if m.st.values[MARCHE] == "on":
            marche_vue = True
    check(not appels_interdits(m), "(%s) aucun appel switch.* ni zha.* sur une journée simulée (%d appels au total)" % (texte, len(m.appels)))
    check(demande_vue and marche_vue, "(%s) la journée contient de la demande de chaleur" % texte)
    check(r["relais_etat_reel"] is None and r["commande_chaudiere"] == "aucune", "(%s) relais_etat_reel None, commande_chaudiere publié" % texte)
    check(r["chaudiere_marche"] in ("on", "off"), "(%s) chaudiere_marche publié (%s)" % (texte, r["chaudiere_marche"]))
    check([a for a in m.appels if a[1] == "climate"], "(%s) les têtes sont commandées" % texte)
    if adapter is role_vanne:
        valeurs = set()
        for a in m.appels:
            if a[1] == "climate" and a[2] == "set_temperature":
                valeurs.add(a[3]["temperature"])
        check(valeurs <= {30.0, 5.0}, "rôle vanne + aucune : têtes ouvertes (30) ou fermées (5) comme avant (%s)" % sorted(valeurs))

# relais_souhaite = demande ; eau confirmée seulement si le brûleur marche
m = Monde("radiateurs_consigne_autonome")
bureau = m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
r = m.passe(instant(19, 0), {"bureau": 18.0})
check(r["zones"]["bureau"]["chauffe"] and r["zones"]["bureau"]["vanne_ouverte"], "bureau à 18,0 : demande de chaleur")
m.st.attrs[bureau]["hvac_action"] = "heating"
r = m.passe(instant(19, 5))
check(r["relais_souhaite"] is True, "relais_souhaite = demande de chaleur (tête qui chauffe)")
check(r["zones"]["bureau"]["eau"] == "en_attente", "tête qui chauffe mais brûleur arrêté : eau non confirmée (%s)" % r["zones"]["bureau"]["eau"])
m.st.poser(MARCHE, "on")
r = m.passe(instant(19, 10))
check(r["zones"]["bureau"]["eau"] == "confirmee" and r["zones"]["bureau"]["eau_depuis"] is not None, "brûleur en marche : eau confirmée")
check(not appels_interdits(m), "aucun appel switch / zha")

# Sans capteur de marche : l'eau est supposée présente quand une tête chauffe
m = Monde("radiateurs_consigne_autonome", adapter=sans_marche)
bureau = m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
m.passe(instant(19, 0), {"bureau": 18.0})
m.st.attrs[bureau]["hvac_action"] = "heating"
r = m.passe(instant(19, 5))
check(r["zones"]["bureau"]["eau"] == "confirmee" and r["chaudiere_marche"] is None, "sans capteur de marche : eau confirmée sur la demande, chaudiere_marche None")

# Petites pièces : règle non appliquée (pas de relais à retenir)
m = Monde("radiateurs_consigne_autonome", adapter=petite_piece)
bureau = m.tete("bureau")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
m.passe(instant(19, 0), {"bureau": 18.0})
m.st.attrs[bureau]["hvac_action"] = "heating"
m.st.poser(MARCHE, "on")
m.passe(instant(19, 5))
r = m.passe(instant(19, 10))
check(r["relais_souhaite"] is True and r["petites_pieces"] == {}, "petite pièce seule : demande non retenue, règle non appliquée")
check(not [x for x in m.memoire()["journal"] if "PETITES" in x["evenement"]], "aucun événement des petites pièces")

# Chauffe sans effet : notification et journal, ni pause ni verrou, demande maintenue
m = Monde("radiateurs_consigne_autonome")
bureau = m.tete("bureau")
m.st.poser(MARCHE, "on")
m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
m.passe(instant(19, 0), {"bureau": 18.0})
m.st.attrs[bureau]["hvac_action"] = "heating"
limite = max(m.reg["CHAUFFE_SANS_PROGRES_H"], 0.0) * 60
r = None
for minute in range(5, int(limite) + 600, 5):
    r = m.passe(instant(19, 0) + real_dt.timedelta(minutes=minute), {"sejour": 21.0, "chambre": 21.0, "bureau": 18.0})
    if m.memoire().get("chauffe_sans_effet_derniere"):
        break
check([x for x in m.memoire()["journal"] if x["evenement"] == "CHAUFFE_SANS_EFFET"], "chauffe sans effet : journal CHAUFFE_SANS_EFFET")
check([a for a in m.appels if a[2] == "create" and a[3].get("notification_id") == "chauffage_defaut"], "chauffe sans effet : notification")
check(r["verrou_chauffe"] is False and r["pause_chauffe_depuis"] is None and r["chauffe_sans_effet_derniere"] is not None,
      "ni pause ni verrou ; cycle marqué (chauffe_sans_effet_derniere)")
r = m.passe(instant(19, 0) + real_dt.timedelta(minutes=minute + 5), {"bureau": 18.0})
check(r["zones"]["bureau"]["chauffe"] and "Chauffe sans effet" not in r["relais_raison"], "la demande de chaleur continue (rien à couper)")
check(not appels_interdits(m), "aucun appel switch / zha")

# Retenue et abaissement (c) identiques : la tête qui chauffe en retenue reçoit de l'eau, l'abaissement est la parade
m = Monde("radiateurs_consigne_autonome")
bureau = m.tete("bureau")
r = m.passe(instant(19, 0), {"sejour": 21.0, "chambre": 21.0, "bureau": 20.3})
check(r["zones"]["bureau"]["consigne_tete"] == {bureau: 19.5} and r["zones"]["bureau"]["retenue_active"], "aucune : retenue 19,5 à l'entrée")
m.st.attrs[bureau]["hvac_action"] = "heating"
for minute in (5, 10, 15, 20):
    r = m.passe(instant(19, minute))
check(r["zones"]["bureau"]["consigne_tete"] == {bureau: 19.0}, "aucune : la tête chauffe en retenue, abaissée d'un pas (%s)" % r["zones"]["bureau"]["consigne_tete"])
check([x for x in m.memoire()["journal"] if x["evenement"] == "RETENUE_ABAISSEE"], "RETENUE_ABAISSEE journalisée")

# Sortie du pilotage : consigne Éco une fois par tête ; chauffage général coupé : pareil
for cas in ["pilotage", "general"]:
    m = Monde("radiateurs_consigne_autonome")
    m.passe(instant(18, 40), {"sejour": 21.0, "chambre": 21.0, "bureau": 21.0})
    avant = len(m.appels)
    if cas == "pilotage":
        m.st.poser("input_boolean.chauffage_pilotage_reel", "off")
    else:
        m.st.poser("input_boolean.chauffage_general", "off")
    m.passe(instant(18, 45))
    m.passe(instant(18, 50))
    m.passe(instant(18, 55))
    envoyees = {}
    for a in m.appels[avant:]:
        if a[1] == "climate" and a[2] == "set_temperature":
            envoyees.setdefault(a[3]["entity_id"], []).append(a[3]["temperature"])
    attendu = {}
    for nom in m.zones:
        attendu[m.tete(nom)] = [17.0]
    check(envoyees == attendu, "sortie du pilotage (%s) : consigne Éco 17,0 une fois par tête (%s)" % (cas, envoyees))
    check(not [a for a in m.appels[avant:] if a[1] in ("switch", "zha", "number")], "sortie du pilotage (%s) : aucun relais, aucun décalage touché" % cas)

# Simulation : aucune commande
m = Monde("radiateurs_consigne_autonome", reel=False)
m.passe(instant(19, 0), {"sejour": 18.0, "chambre": 18.0, "bureau": 18.0})
check(not [a for a in m.appels if a[1] in ("switch", "zha", "climate", "number")], "simulation : aucun appel de commande")

# ------------------------------------------------------------
print("RÉSULTAT : " + ("TOUT OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)
