"""Descriptions des entités de l'intégration (module PUR : aucune importation de Home Assistant).

Chaque entité est décrite par un dictionnaire (plateforme, suffixe, clé de traduction, unité, catégorie, icône…) et,
pour les capteurs, par une fonction de valeur pure `f(source)` où `source` offre `valeur(nom)` et `attributs(nom)`
(c'est l'interface publique de `MoteurHA`). Les fonctions reprennent exactement les chemins d'attributs des anciens
gabarits (capteurs de visualisation) ; les plateformes de HA ne font que les appeler.

Les identifiants sont tous `<plateforme>.chauffage_predictif_<suffixe>` (jamais déduits du nom affiché) :
un nom de pièce « Chauffage séjour » ne produit donc jamais `sensor.chauffage_sejour_*`.
"""
from collections.abc import Mapping
from datetime import date

from .const import DOMAIN, PREFIXE_ENTITE
from .moteur import correspondance
from . import conso_gaz, mise_en_service

# --- Catégories (valeurs de EntityCategory) et groupes d'options ---------------------------------------------------
CONFIG = "config"
DIAGNOSTIC = "diagnostic"

OPTION_PILES = "piles"
OPTION_GAZ = "gaz"
OPTION_ESSAIS = "essais"

# Valeurs possibles du capteur d'état du régulateur et du mode d'une zone de programmation.
ETATS_REGULATEUR = ["simulation", "reel", "suspendu", "fiche_invalide"]
MODES_ZONE = ["confort", "eco", "absent", "hors_gel"]
# Mode du moteur (majuscules) -> énumération publiée ; « OFF » = aucun événement : hors-gel appliqué.
MODES_MOTEUR = {"CONFORT": "confort", "ECO": "eco", "ABSENT": "absent", "HORS_GEL": "hors_gel", "OFF": "hors_gel"}

# Réglages : bornes reprises de l'ancien fichier d'aides. Valeur par défaut = minimum (comme une aide
# sans `initial`).
NOMBRES = [
    # suffixe, nom du réglage du moteur, minimum, maximum, pas, unité, icône, catégorie
    ("confort", "input_number.chauffage_confort", 15, 25, 0.5, "°C", "mdi:sofa", None),
    ("eco", "input_number.chauffage_eco", 12, 22, 0.5, "°C", "mdi:leaf", None),
    ("absent", "input_number.chauffage_absent", 10, 18, 0.5, "°C", "mdi:home-export-outline", None),
    ("hors_gel", "input_number.chauffage_hors_gel", 10, 15, 0.5, "°C", "mdi:snowflake-alert", None),
    ("cycle_min", "input_number.chauffage_cycle_min", 5, 60, 1, "min", "mdi:timer-outline", CONFIG),
    ("fenetre_delta", "input_number.chauffage_fenetre_delta", 0.3, 3, 0.1, "°C", "mdi:window-open-variant", CONFIG),
    ("fenetre_duree", "input_number.chauffage_fenetre_duree", 2, 30, 1, "min", "mdi:timer-sand", CONFIG),
    ("attente_solaire", "input_number.chauffage_attente_solaire", 30, 180, 15, "min", "mdi:weather-sunny-alert", CONFIG),
    ("essais_budget_h", "input_number.chauffage_essais_budget_h", 0, 150, 1, "h", "mdi:gas-burner", CONFIG),
]
OPTION_DU_NOMBRE = {"essais_budget_h": OPTION_ESSAIS}

INTERRUPTEURS = [
    # suffixe, nom du réglage du moteur, icône, catégorie
    ("general", "input_boolean.chauffage_general", "mdi:radiator", None),
    ("pilotage_reel", "input_boolean.chauffage_pilotage_reel", "mdi:fire-circle", None),
    ("apprentissage", "input_boolean.chauffage_learning_enable", "mdi:brain", CONFIG),
    ("mesures_perturbees", "input_boolean.chauffage_apprentissage_perturbe", "mdi:weather-windy", CONFIG),
    ("essais", "input_boolean.chauffage_essais", "mdi:flask-outline", None),
]
OPTION_DE_L_INTERRUPTEUR = {"essais": OPTION_ESSAIS}


def interne(suffixe):
    """Nom interne du moteur `<préfixe>chauffage_<suffixe>` (jamais écrit en clair dans la colle)."""
    return correspondance.PREFIXE_INTERNE + suffixe


def entity_id(plateforme, suffixe):
    return plateforme + "." + PREFIXE_ENTITE + suffixe


def unique_id(id_entree, suffixe):
    return "%s_%s" % (id_entree, suffixe)


# ============================================================
# LECTURES (tolérantes : une donnée absente donne None, jamais d'exception)
# ============================================================

def _dict(x):
    """Dictionnaire de `x` ; les options d'une entrée de HA sont un `MappingProxyType` (lecture seule), pas un `dict` :
    sans cette conversion, « pilotage réel » et toutes les options (piles, gaz…) restaient indisponibles (lot 7)."""
    if isinstance(x, dict):
        return x
    if isinstance(x, Mapping):
        return dict(x)
    return {}


def _regulateur(src):
    return _dict(src.attributs(interne("regulateur")))


def _zone_regulateur(src, cle):
    return _dict(_dict(_regulateur(src).get("zones")).get(cle))


def _zone_modele(src, cle):
    return _dict(_dict(_dict(src.attributs(interne("modele"))).get("zones")).get(cle))


def _etat_texte(src, nom):
    valeur = src.valeur(nom)
    return None if valeur is None else str(valeur)


def _attribut(attributs, cle):
    return _dict(attributs).get(cle)


# ============================================================
# VALEURS DE L'APPAREIL PRINCIPAL
# ============================================================

def valeur_etat(src):
    valeur = _etat_texte(src, interne("regulateur"))
    return valeur if valeur in ETATS_REGULATEUR else None


def valeur_zones_en_chauffe(src):
    zones = _regulateur(src).get("zones")
    if not isinstance(zones, dict):
        return 0
    n = 0
    for cle in zones:
        if _dict(zones[cle]).get("chauffe"):
            n += 1
    return n


def valeur_temps_chauffe_jour(src):
    return _regulateur(src).get("temps_relais_aujourdhui_min")


def valeur_source_planning(src):
    return _regulateur(src).get("planning_source")


def valeur_source_exterieure(src):
    return _regulateur(src).get("source_temperature_exterieure")


def valeur_defauts(src):
    return _regulateur(src).get("defauts_chauffe")


def valeur_verrou(src):
    valeur = _regulateur(src).get("verrou_chauffe")
    if valeur is None:
        return None
    return "verrouillee" if valeur else "libre"


def valeur_configuration(src):
    valeur = _etat_texte(src, interne("fiche"))
    return valeur if valeur in ("ok", "erreur") else None


def valeur_modele(src):
    """Nombre de pièces dont le modèle appris a une confiance non nulle."""
    zones = _dict(src.attributs(interne("modele"))).get("zones")
    if not isinstance(zones, dict):
        return None
    n = 0
    for cle in zones:
        confiance = _dict(zones[cle]).get("confiance")
        if isinstance(confiance, (int, float)) and confiance > 0:
            n += 1
    return n


def valeur_modele_dalle(src):
    return _attribut(src.attributs(interne("modele_dalle")), "jours_apprentissage")


def valeur_mise_en_service(src):
    """Étape de la mise en service (`observation`, `simulation`, `a_completer`, `pret`, `reel`) ; inconnue si l'entrée
    n'est pas lisible. Mêmes règles que l'écran « Mise en service » (`mise_en_service.etat`)."""
    etat = _etat_mise_en_service(src)
    return etat["etape"] if etat else None


def attributs_mise_en_service(src):
    """Attribut `reste_a_faire` : liste de phrases (lue par la carte « Où en êtes-vous ? » du tableau de bord)."""
    etat = _etat_mise_en_service(src)
    return {"reste_a_faire": list(etat["reste_a_faire"])} if etat else None


def _etat_mise_en_service(src):
    entree = getattr(src, "entry", None)
    if entree is None:
        return None
    try:
        tetes = mise_en_service.tetes_de_entree(entree)
        pilotage = str(src.valeur("input_boolean.chauffage_pilotage_reel")) == "on"
        sans_grille = getattr(src, "zones_sans_grille", None)
        return mise_en_service.etat(_dict(entree.options), None, tetes, pilotage,
                                    sans_grille() if callable(sans_grille) else None,
                                    autre_moteur_recent(getattr(src, "hass", None)))
    except Exception:           # une entrée illisible ne doit jamais casser le capteur : valeur inconnue
        return None


def attributs_configuration(src):
    """Attributs du capteur « Configuration » : version de l'intégration, empreinte du moteur, redémarrage nécessaire."""
    infos = getattr(src, "infos_code", None)
    return dict(infos()) if callable(infos) else None


def valeur_garde_fou(src):
    return _etat_texte(src, interne("garde_fou"))


def valeur_essais(src):
    return _etat_texte(src, interne("essais"))


def valeur_commandes_retenues(src):
    anneau = getattr(src, "commandes_retenues", None)
    return getattr(anneau, "total", None)


def valeur_dernier_calcul(src):
    return getattr(src, "dernier_calcul", None)


def _dernier_jour_gaz(src):
    jours = _dict(src.attributs(interne("gaz"))).get("jours")
    if isinstance(jours, list) and jours:
        return _dict(jours[-1])
    return {}


def valeur_gaz_jour_kwh(src):
    return _dernier_jour_gaz(src).get("kwh")


def valeur_gaz_jour_euros(src):
    return _dernier_jour_gaz(src).get("euros")


def _aujourdhui():
    """Date du jour (heure du système, comme les journées de gaz) ; remplaçable dans les tests."""
    return date.today()


def releves_gaz(src):
    """Relevés de GRDF gardés par le moteur : {"AAAA-MM-JJ": {"kwh": ...}} (journées de 6 h à 6 h)."""
    releves = _dict(src.attributs(interne("gaz_memoire"))).get("grdf")
    return releves if isinstance(releves, dict) else {}


def prix_gaz(src):
    """Prix du kWh des options de l'entrée (hors abonnement) ; None s'il manque ou vaut zéro."""
    entree = getattr(src, "entry", None)
    options = _dict(_dict(_dict(getattr(entree, "options", None)).get("options")).get("gaz"))
    return conso_gaz.prix_valide(options.get("prix_kwh"))


def totaux_gaz(src):
    return conso_gaz.totaux(releves_gaz(src), prix_gaz(src), _aujourdhui())


def _valeur_periode(src, periode, champ):
    return _dict(totaux_gaz(src).get(periode)).get(champ)


def _attributs_periode(src, periode, precedente, avec_mois=False):
    t = totaux_gaz(src)
    p, q = _dict(t.get(periode)), _dict(t.get(precedente))
    attributs = {"debut": p.get("debut"), "fin": p.get("fin"), "jours_connus": p.get("jours"), "jours_total": p.get("jours_total"),
                 "complete": p.get("complete"), "dernier_jour_connu": p.get("dernier_jour"),
                 "kwh_periode_precedente": q.get("kwh"), "euros_periode_precedente": q.get("euros"),
                 "jours_connus_periode_precedente": q.get("jours"), "prix_kwh": t.get("prix")}
    if avec_mois:
        attributs["mois_par_mois"] = [
            {"mois": m["mois"], "libelle": m["libelle"], "kwh": m["kwh"], "euros": m["euros"], "jours": m["jours"],
             "jours_total": m["jours_total"]}
            for m in conso_gaz.par_mois(releves_gaz(src), prix_gaz(src), 12, _aujourdhui())]
    return attributs


def valeur_gaz_semaine_kwh(src):
    return _valeur_periode(src, "semaine", "kwh")


def valeur_gaz_semaine_euros(src):
    return _valeur_periode(src, "semaine", "euros")


def valeur_gaz_mois_kwh(src):
    return _valeur_periode(src, "mois", "kwh")


def valeur_gaz_mois_euros(src):
    return _valeur_periode(src, "mois", "euros")


def valeur_gaz_annee_kwh(src):
    return _valeur_periode(src, "annee", "kwh")


def valeur_gaz_annee_euros(src):
    return _valeur_periode(src, "annee", "euros")


def attributs_gaz_semaine(src):
    return _attributs_periode(src, "semaine", "semaine_precedente")


def attributs_gaz_mois(src):
    return _attributs_periode(src, "mois", "mois_precedent", avec_mois=True)


def attributs_gaz_annee(src):
    return _attributs_periode(src, "annee", "annee_precedente")


def valeur_piles_prochaine(src):
    a = _dict(src.attributs(interne("piles")))
    appareil = a.get("prochaine_intervention")
    date = a.get("prochaine_date")
    if appareil and date:
        return "%s — %s" % (appareil, date)
    return appareil or "rien à prévoir"


def valeur_piles_minimum(src):
    return _dict(src.attributs(interne("piles"))).get("niveau_minimum")


def valeur_piles_appareil_bas(src):
    return _dict(src.attributs(interne("piles"))).get("appareil_le_plus_bas") or "inconnu"


def valeur_relais_souhaite(src):
    valeur = _regulateur(src).get("relais_souhaite")
    return None if valeur is None else bool(valeur)


def valeur_fenetre_detectee(src):
    zones = _regulateur(src).get("zones")
    if not isinstance(zones, dict):
        return False
    for cle in zones:
        if _dict(zones[cle]).get("fenetre") == "ouverte":
            return True
    return False


def valeur_pile_a_remplacer(src):
    appareils = _dict(_dict(src.attributs(interne("piles"))).get("appareils"))
    for cle in appareils:
        if _dict(appareils[cle]).get("statut") in ("a_remplacer", "critique"):
            return True
    return False


def valeur_observation(src):
    return bool(getattr(src, "observation", False))


def valeur_mode_zone(src, code):
    zones = _dict(_dict(src.attributs(interne("calendar_state"))).get("zones"))
    courant = _dict(zones.get(code)).get("current")
    return MODES_MOTEUR.get(courant)


# ============================================================
# VALEURS D'UNE PIÈCE (mêmes chemins que les anciens gabarits)
# ============================================================

def valeur_consigne(src, cle):
    return _zone_regulateur(src, cle).get("cible_optimisee")


def valeur_etat_piece(src, cle):
    """Code en minuscules : son nom affiché est dans `translations/`."""
    z = _zone_regulateur(src, cle)
    return str(z.get("etat") or "inconnu").lower() if z else "inconnu"


def texte_source_temperature(source, nom_sonde):
    """Texte en clair de la provenance de la température d'une pièce."""
    if source == "sonde":
        return nom_sonde
    if source == "derniere_mesure":
        return "Dernière mesure connue (le thermomètre ne répond plus)"
    if source == "estimation_autres_zones":
        return "Estimée d'après les autres pièces"
    return "Aucune mesure"


def valeur_source_temperature(src, cle, nom_sonde):
    return texte_source_temperature(_zone_regulateur(src, cle).get("source_temperature"), nom_sonde)


def valeur_apport_solaire(src, cle):
    return _zone_regulateur(src, cle).get("apport_solaire_actuel")


def valeur_vitesse_montee(src, cle):
    return _zone_regulateur(src, cle).get("vitesse_montee")


def valeur_retard(src, cle):
    return _zone_regulateur(src, cle).get("retard_plancher_h")


def valeur_arret_avant_cible(src, cle):
    return _zone_regulateur(src, cle).get("arret_avant_cible")


def valeur_k(src, cle):
    return _zone_modele(src, cle).get("k")


def valeur_tau(src, cle):
    return _zone_modele(src, cle).get("constante_temps_h")


def valeur_gain_solaire(src, cle):
    return _zone_modele(src, cle).get("g_solaire")


def valeur_confiance(src, cle):
    return _zone_modele(src, cle).get("confiance", 0)


def valeur_erreur_1h(src, cle):
    return _zone_modele(src, cle).get("erreur_1h")


def valeur_chauffe(src, cle):
    z = _zone_regulateur(src, cle)
    return bool(z.get("chauffe")) if z else None


# ============================================================
# TABLES DE DESCRIPTIONS
# ============================================================

def _d(plateforme, suffixe, cle_trad, valeur, unite=None, classe=None, categorie=None, icone=None, option=None,
       mesure=False, options=None, attributs=False, disponible_observation=True, attributs_de=None, code_etat=False):
    """`code_etat` : l'état est un code, dont Home Assistant affiche le nom (`translations/`, clé `state`)."""
    return {"plateforme": plateforme, "suffixe": suffixe, "cle_trad": cle_trad, "valeur": valeur, "unite": unite,
            "classe": classe, "categorie": categorie, "icone": icone, "option": option, "mesure": mesure,
            "options": options, "attributs": attributs, "attributs_de": attributs_de, "code_etat": code_etat}


def descriptions_principales():
    """Capteurs et capteurs binaires de l'appareil principal (sans les zones de programmation)."""
    S, B = "sensor", "binary_sensor"
    return [
        _d(S, "etat", "etat", valeur_etat, classe="enum", options=ETATS_REGULATEUR, icone="mdi:state-machine",
           attributs=True),
        _d(S, "zones_en_chauffe", "zones_en_chauffe", valeur_zones_en_chauffe, mesure=True, icone="mdi:radiator"),
        _d(S, "temps_chauffe_jour", "temps_chauffe_jour", valeur_temps_chauffe_jour, unite="min", mesure=True,
           icone="mdi:timer-outline"),
        _d(S, "source_planning", "source_planning", valeur_source_planning, icone="mdi:calendar-clock", code_etat=True),
        _d(S, "source_exterieure", "source_exterieure", valeur_source_exterieure, icone="mdi:thermometer-lines",
           code_etat=True),
        _d(S, "defauts", "defauts", valeur_defauts, mesure=True, icone="mdi:alert-circle-outline"),
        _d(S, "verrou", "verrou", valeur_verrou, classe="enum", options=["libre", "verrouillee"],
           icone="mdi:lock-alert-outline"),
        _d(S, "configuration", "configuration", valeur_configuration, classe="enum", options=["ok", "erreur"],
           categorie=DIAGNOSTIC, icone="mdi:file-check-outline", attributs_de=attributs_configuration),
        _d(S, "mise_en_service", "mise_en_service", valeur_mise_en_service, classe="enum", options=mise_en_service.ETAPES,
           icone="mdi:stairs", attributs_de=attributs_mise_en_service),
        _d(S, "modele", "modele", valeur_modele, categorie=DIAGNOSTIC, icone="mdi:brain"),
        _d(S, "modele_dalle", "modele_dalle", valeur_modele_dalle, unite="j", categorie=DIAGNOSTIC,
           icone="mdi:layers-outline"),
        _d(S, "garde_fou", "garde_fou", valeur_garde_fou, categorie=DIAGNOSTIC, icone="mdi:shield-check-outline",
           code_etat=True),
        _d(S, "essais_etat", "essais_etat", valeur_essais, categorie=DIAGNOSTIC, icone="mdi:flask-outline",
           option=OPTION_ESSAIS, code_etat=True),
        _d(S, "commandes_retenues", "commandes_retenues", valeur_commandes_retenues, categorie=DIAGNOSTIC,
           icone="mdi:tray-full"),
        _d(S, "dernier_calcul", "dernier_calcul", valeur_dernier_calcul, classe="timestamp", categorie=DIAGNOSTIC,
           icone="mdi:clock-check-outline"),
        _d(S, "gaz_jour_kwh", "gaz_jour_kwh", valeur_gaz_jour_kwh, unite="kWh", icone="mdi:gas-burner",
           option=OPTION_GAZ),
        _d(S, "gaz_jour_euros", "gaz_jour_euros", valeur_gaz_jour_euros, unite="€", icone="mdi:currency-eur",
           option=OPTION_GAZ),
        _d(S, "gaz_semaine_kwh", "gaz_semaine_kwh", valeur_gaz_semaine_kwh, unite="kWh", icone="mdi:calendar-week",
           option=OPTION_GAZ, attributs_de=attributs_gaz_semaine),
        _d(S, "gaz_semaine_euros", "gaz_semaine_euros", valeur_gaz_semaine_euros, unite="€", icone="mdi:currency-eur",
           option=OPTION_GAZ, attributs_de=attributs_gaz_semaine),
        _d(S, "gaz_mois_kwh", "gaz_mois_kwh", valeur_gaz_mois_kwh, unite="kWh", icone="mdi:calendar-month",
           option=OPTION_GAZ, attributs_de=attributs_gaz_mois),
        _d(S, "gaz_mois_euros", "gaz_mois_euros", valeur_gaz_mois_euros, unite="€", icone="mdi:currency-eur",
           option=OPTION_GAZ, attributs_de=attributs_gaz_mois),
        _d(S, "gaz_annee_kwh", "gaz_annee_kwh", valeur_gaz_annee_kwh, unite="kWh", icone="mdi:calendar-blank",
           option=OPTION_GAZ, attributs_de=attributs_gaz_annee),
        _d(S, "gaz_annee_euros", "gaz_annee_euros", valeur_gaz_annee_euros, unite="€", icone="mdi:currency-eur",
           option=OPTION_GAZ, attributs_de=attributs_gaz_annee),
        _d(S, "piles_prochaine", "piles_prochaine", valeur_piles_prochaine, icone="mdi:battery-sync",
           option=OPTION_PILES),
        _d(S, "piles_minimum", "piles_minimum", valeur_piles_minimum, unite="%", mesure=True, icone="mdi:battery-low",
           option=OPTION_PILES),
        _d(S, "piles_appareil_bas", "piles_appareil_bas", valeur_piles_appareil_bas, icone="mdi:battery-alert-variant-outline",
           option=OPTION_PILES),
        _d(B, "relais_souhaite", "relais_souhaite", valeur_relais_souhaite, icone="mdi:fire"),
        _d(B, "fenetre_detectee", "fenetre_detectee", valeur_fenetre_detectee, classe="window"),
        _d(B, "pile_a_remplacer", "pile_a_remplacer", valeur_pile_a_remplacer, classe="battery", option=OPTION_PILES),
        _d(B, "observation", "observation", valeur_observation, categorie=DIAGNOSTIC, icone="mdi:eye-outline"),
    ]


def descriptions_zone(code):
    """Capteur du mode courant d'une zone de programmation (code du calendrier)."""
    suffixe = "%s_mode" % code.lower()

    def valeur(src, _code=code):
        return valeur_mode_zone(src, _code)
    d = _d("sensor", suffixe, "mode_zone", valeur, classe="enum", options=MODES_ZONE, icone="mdi:calendar-check")
    d["code"] = code
    return d


def descriptions_piece(cle, nom_sonde):
    """Entités d'une pièce. `valeur` est une fonction `f(source)` (la clé de la pièce est déjà liée)."""
    def lie(fonction):
        def valeur(src):
            return fonction(src, cle)
        return valeur

    def source(src):
        return valeur_source_temperature(src, cle, nom_sonde)
    S = "sensor"
    p = cle + "_"
    return [
        _d(S, p + "consigne", "consigne", lie(valeur_consigne), unite="°C", classe="temperature", mesure=True),
        _d(S, p + "etat", "etat_piece", lie(valeur_etat_piece), icone="mdi:radiator", code_etat=True),
        _d(S, p + "source_temperature", "source_temperature", source, icone="mdi:thermometer-check"),
        _d(S, p + "apport_solaire", "apport_solaire", lie(valeur_apport_solaire), unite="°C/h", mesure=True,
           icone="mdi:weather-sunny"),
        _d(S, p + "k", "k", lie(valeur_k), unite="1/h", mesure=True, categorie=DIAGNOSTIC, icone="mdi:home-thermometer-outline"),
        _d(S, p + "tau", "tau", lie(valeur_tau), unite="h", mesure=True, categorie=DIAGNOSTIC, icone="mdi:timer-sand"),
        _d(S, p + "gain_solaire", "gain_solaire", lie(valeur_gain_solaire), unite="°C/h/kW", mesure=True,
           categorie=DIAGNOSTIC, icone="mdi:white-balance-sunny"),
        _d(S, p + "confiance", "confiance", lie(valeur_confiance), unite="%", mesure=True, categorie=DIAGNOSTIC,
           icone="mdi:check-decagram-outline"),
        _d(S, p + "erreur_1h", "erreur_1h", lie(valeur_erreur_1h), unite="°C", mesure=True, categorie=DIAGNOSTIC,
           icone="mdi:chart-bell-curve"),
        _d(S, p + "vitesse_montee", "vitesse_montee", lie(valeur_vitesse_montee), unite="°C/h", mesure=True,
           categorie=DIAGNOSTIC, icone="mdi:trending-up"),
        _d(S, p + "retard", "retard", lie(valeur_retard), unite="h", mesure=True, categorie=DIAGNOSTIC,
           icone="mdi:clock-alert-outline"),
        _d(S, p + "arret_avant_cible", "arret_avant_cible", lie(valeur_arret_avant_cible), unite="°C", mesure=True,
           categorie=DIAGNOSTIC, icone="mdi:stop-circle-outline"),
        _d("binary_sensor", p + "chauffe", "chauffe", lie(valeur_chauffe), classe="heat"),
    ]


def option_active(option, options_entree):
    """Vrai si l'option (piles, gaz, essais) est activée dans les options de l'entrée."""
    if option is None:
        return True
    opts = _dict(_dict(options_entree).get("options"))
    valeur = opts.get(option)
    return bool(valeur)


def autre_moteur_recent(hass):
    """Vrai si un autre moteur de chauffage (l'ancien, sous pyscript) pilote pour de vrai : il a publié depuis moins
    d'une heure et son état est « reel » (ou son attribut `mode` « REEL »). En simulation ou absent, il ne bloque
    rien ; il interdit seulement le pilotage réel quand il commande."""
    if hass is None:
        return False
    from homeassistant.util import dt as dt_util
    from . import flux_pur
    etat = hass.states.get(flux_pur.NOM_ETAT_PYSCRIPT)
    age = (dt_util.utcnow() - etat.last_updated).total_seconds() if etat is not None else None
    mode = (etat.attributes.get("mode") if etat is not None else None)
    return flux_pur.moteur_pyscript_reel(etat is not None, age, etat.state if etat is not None else None, mode)


def pilotage_reel_disponible(options_entree, mode_actif, tetes=None, maintenant=None, autre_moteur=False):
    """Le pilotage réel n'est proposé qu'en mode actif, une fois la mise en service en ordre, et sans autre moteur de
    chauffage en service (`autre_moteur`) : deux moteurs commanderaient en même temps.

    La validation est celle de l'écran « Mise en service » (`mise_en_service.liste_validee`) : têtes essayées (ou
    confirmées une à une), simulation de 3 jours mesurée, cases déclarées. `tetes` : têtes actuelles de la
    configuration (`mise_en_service.tetes_de_entree`)."""
    if not mode_actif or autre_moteur:
        return False
    return mise_en_service.liste_validee(_dict(options_entree), maintenant, tetes)


def boutons_piles(appareils):
    """Boutons « Pile changée » : [(suffixe, nom du réglage du moteur, libellé)] pour chaque appareil suivi."""
    sortie = []
    for cle in appareils:
        sortie.append(("piles_" + cle, correspondance.PREFIXE_BOUTON_PILE + cle, str(_dict(appareils[cle]).get("libelle") or cle)))
    return sortie


def nom_appareil_principal():
    return "Redoux"


def identifiants_appareil(id_entree, cle=None):
    return (DOMAIN, id_entree if cle is None else "%s_%s" % (id_entree, cle))
