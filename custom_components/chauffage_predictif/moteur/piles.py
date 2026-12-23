# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger, state_trigger
import chauffage_fiche
from datetime import datetime, timedelta


# ============================================================
# SUIVI DES PILES
#
# Piles NiMH rechargeables (1,2 V) : le pourcentage des appareils (prévu
# pour des alcalines de 1,5 V) ne dit rien d'utile, et les têtes ne
# signalent jamais « pile faible ». On compte donc l'usure depuis le
# changement de pile, en points :
#   points = facteur de signal x (jours + messages radio x coût d'un message)
#          + mouvements de vanne x coût d'un mouvement (têtes)
#   facteur de signal = 1 + a x (dB sous -65 dBm) / 10
# Les thermomètres (même modèle) envoient tous au même rythme : les messages
# reçus ne comptent pas pour eux (un message perdu a pourtant été envoyé),
# leur usure = jours x facteur de signal.
# « a » n'est pas supposé : il est déduit des durées de vie d'appareils au
# signal différent (0 tant que ce n'est pas possible). La capacité d'une
# pile (en points) est apprise à chaque extinction (vie complète), par
# famille d'appareils et par type de pile ; avec assez de vies, les coûts
# d'un message et d'un mouvement sont aussi ajustés.
# Type de pile reconnu à la tension (attribut battery_voltage) 12 h après
# la pose : NiMH <= 2,8 V, alcaline >= 2,9 V (2 piles). Pour une alcaline,
# le % suit vraiment l'usure : la date vient de la pente du %.
# Changement de pile : un bouton par appareil (input_button.piles_*), ou
# détection automatique (saut du pourcentage, retour après extinction).
# Remplacements planifiés : au plus une tête et un thermomètre par jour.
# ============================================================

PILES = "pyscript.chauffage_piles"
MEMOIRE = "pyscript.chauffage_piles_memoire"
PREFIXE_BOUTON = "input_button.piles_"
BOUTON_ANNULER = "input_button.piles_annuler"

# Fiche de la maison (maison.yaml) : appareils suivis (têtes, thermomètres, sonde extérieure), capteurs facultatifs
# de batterie et de signal, services de notification, option `options.piles`.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)
PILES_ACTIF = FICHE["options"]["piles"] and not ERREURS_FICHE   # option désactivée par défaut
SERVICES_NOTIFICATION = chauffage_fiche.services_notification(FICHE)   # sans le domaine « notify » ; liste vide possible
# Sans module actif, les déclencheurs se limitent à l'interrupteur général (liste jamais vide) et les fonctions sortent aussitôt.
DECLENCHEUR_INACTIF = "input_boolean.chauffage_general"

# Le thermomètre extérieur (froid, bout de portée, coupures radio la nuit) use ses piles bien plus vite :
# appris à part.
FAMILLES = {"tete": "Têtes (AA)", "thermometre": "Thermomètres intérieurs (AAA)", "exterieur": "Thermomètre extérieur (AAA)"}
GROUPES = {"tetes": "têtes", "thermometres": "thermomètres"}
# Thermomètres de même modèle, même rythme d'envoi (175 à 185 messages reçus par jour chacun) : les messages reçus ne mesurent pas l'usure, seuls les jours et le signal comptent.
DEBIT_CONSTANT = ["thermometre", "exterieur"]

# Bandes de signal (RSSI, dBm), pour l'affichage : bon >= -65 > correct >= -75 > faible >= -85 > très faible.
BANDES_RSSI = [-65.0, -75.0, -85.0]
LIBELLES_SIGNAL = ["bon", "correct", "faible", "très faible"]
# Facteur de signal = 1 + a x (dB sous RSSI_BON) / 10. « a » est déduit des vies de pile d'une famille dont
# les signaux moyens diffèrent d'au moins ECART_SIGNAL_MIN dB ; 0 (aucun effet supposé) sinon.
RSSI_BON = -65.0
ECART_SIGNAL_MIN = 6.0
GRILLE_A = [0.0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
GRILLE_A_FINE = [x * 0.05 for x in range(61)]

# Coûts de départ, en points (1 point = 1 jour de veille à bon signal). Ajustés par l'apprentissage.
COEF_DEFAUT = {"c_msg": 0.005, "c_mvt": 0.05, "a_signal": 0.0}
GRILLE_C_MSG = [0.0, 0.002, 0.005, 0.01, 0.02, 0.05]
GRILLE_C_MVT = [0.0, 0.02, 0.05, 0.1, 0.2]
VIES_MIN_AJUSTEMENT = 4      # vies complètes d'une famille avant d'ajuster les coûts
GAIN_MIN_AJUSTEMENT = 0.9    # l'ajustement doit réduire la dispersion d'au moins 10 %
ABERRANTE_PART = 0.3         # vie < 30 % de la médiane : écartée (pile mal chargée, faux contact)
VIES_MAX = 40
MODELE = 3                   # version du calcul : les familles apprises avant sont recalculées

SILENCE_TETE_MIN = 60        # tête indisponible depuis 1 h : alerte (pièce sans régulation)
SILENCE_CONFIRME_H = 24      # extinction confirmée ; avant, retour = simple coupure radio
DEMARRAGE_MIN = 15           # rien n'est compté ni détecté juste après un démarrage de HA
SEUIL_CRITIQUE = 10.0        # % (appareils qui le donnent)
SEUIL_REMPLACER = 20.0
SAUT_PILE_NEUVE = 20.0
NIVEAU_PILE_NEUVE = 80.0
ALERTE_JOURS = 5             # on prévient ce nombre de jours avant la date conseillée
SURVEILLER_JOURS = 15
MARGE_MIN_JOURS = 2.0        # changement conseillé avant la fin estimée
MARGE_PART = 0.10
ANNULATION_H = 24
JOURS_RECENTS = 7
PERSISTANCE_MIN = 10
PUBLICATION_MIN = 180
COUPURES_JOURS = 7
URGENCE = -1000.0            # appareil éteint (ou tête muette) : à traiter avant tous les autres
NIVEAUX_JOURS = 30           # minimum du % par jour, gardé pour la pente des alcalines

# Type de pile, d'après la tension de 2 piles (attribut battery_voltage, au dixième de volt), 12 h après
# la pose (juste après la charge, une NiMH affiche encore 2,9 V quelques minutes).
CHIMIE_DELAI_H = 12
TENSION_ALCALINE = 2.9       # >= : alcaline (1,5 V par pile)
TENSION_LITHIUM = 3.3        # >= : lithium (tension plate, comme une NiMH : usure comptée)
NOMS_CHIMIE = {"nimh": "NiMH", "alcaline": "alcalines", "lithium": "lithium"}
# Alcalines : la date vient de la pente du % (au moins PENTE_JOURS_MIN jours et PENTE_BAISSE_MIN points
# de baisse depuis la pose), jusqu'au niveau où les alcalines de la famille se sont éteintes (10 % au départ).
PENTE_JOURS_MIN = 4
PENTE_BAISSE_MIN = 3.0
NIVEAU_FIN_ALCALINE = 10.0

# Appareils suivis, dérivés de la fiche : {clé: {libelle, famille, groupe, principale, entites, batterie, rssi, lqi,
# defaut}} + signal de référence. Les capteurs de batterie, de signal et de défaut sont facultatifs (None si la fiche
# ne les déclare pas). Sans capteur de signal, le signal de référence est RSSI_BON : écart nul, donc aucun effet de
# signal sur le compte des points (facteur de signal 1). Rien n'est supposé : le signal n'est jamais inventé.
APPAREILS = {}
if not ERREURS_FICHE:
    for _cle, _appareil in chauffage_fiche.appareils_piles(FICHE).items():
        _config = dict(_appareil)
        _config["rssi_ref"] = RSSI_BON   # valeur de référence sans mesure
        _config["lqi_ref"] = None
        APPAREILS[_cle] = _config


MEM = {}
VUS = {}
ACTIONS = {}
TACHE = {"charge": False, "demarrage": None, "persiste": None, "publie": None}

state.persist(PILES, default_value="ok", default_attributes={})
state.persist(MEMOIRE, default_value="ok", default_attributes={})


# ------------------------------------------------------------
# Outils
# ------------------------------------------------------------

def safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_state(entity_id):
    if not entity_id:
        return None
    try:
        return state.get(entity_id)
    except Exception:
        return None


def safe_attr(entity_id):
    try:
        valeur = state.getattr(entity_id)
        if isinstance(valeur, dict):
            return valeur
        return {}
    except Exception:
        return {}


def rapport(entity_id):
    """Instant (secondes) du dernier message reçu pour cette entité, même sans changement de valeur."""
    try:
        moment = state.get(entity_id + ".last_reported")
    except Exception:
        return None
    try:
        return moment.timestamp()
    except Exception:
        return None


def as_dict(valeur):
    if isinstance(valeur, dict):
        return valeur
    return {}


def as_list(valeur):
    if isinstance(valeur, list):
        return valeur
    return []


def copie(valeur):
    if isinstance(valeur, dict):
        resultat = {}
        for cle, item in valeur.items():
            resultat[cle] = copie(item)
        return resultat
    if isinstance(valeur, list):
        return [copie(item) for item in valeur]
    return valeur


def now_local():
    return datetime.now().astimezone()


def parse_time(valeur):
    if valeur is None:
        return None
    try:
        resultat = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
        if resultat.tzinfo is None:
            resultat = resultat.replace(tzinfo=now_local().tzinfo)
        return resultat
    except Exception:
        return None


def iso(moment):
    return moment.isoformat(timespec="seconds")


def iso_jour(moment):
    return moment.date().isoformat()


def jj_mm(moment):
    if moment is None:
        return None
    return moment.strftime("%d/%m")


def jj_mm_hh(moment):
    if moment is None:
        return None
    return moment.strftime("%d/%m à %H:%M")


def heures_depuis(texte, maintenant):
    moment = parse_time(texte)
    if moment is None:
        return None
    return (maintenant - moment).total_seconds() / 3600.0


def bandes_de(valeur):
    resultat = [0.0, 0.0, 0.0, 0.0]
    liste = as_list(valeur)
    for index in range(min(4, len(liste))):
        resultat[index] = safe_float(liste[index]) or 0.0
    return resultat


def bande(rssi):
    if rssi is None:
        return 0
    index = 0
    for seuil in BANDES_RSSI:
        if rssi >= seuil:
            return index
        index += 1
    return 3


def ecart_signal(rssi):
    """Dizaines de dB sous RSSI_BON (0 pour un bon signal)."""
    if rssi is None:
        return 0.0
    return max(0.0, RSSI_BON - rssi) / 10.0


def facteur_signal(ecart, a):
    return 1.0 + a * ecart


def points_de(jours, messages, mouvements, ecart, coef, constant):
    """Usure en points : jours (plus messages, si le rythme d'envoi varie) x facteur de signal, plus mouvements."""
    base = max(0.0, jours)
    if not constant:
        base += coef.get("c_msg", 0.0) * (safe_float(messages) or 0.0)
    return (facteur_signal(ecart, coef.get("a_signal", 0.0)) * base
            + coef.get("c_mvt", 0.0) * (safe_float(mouvements) or 0.0))


def chimie_de(tension):
    if tension >= TENSION_LITHIUM:
        return "lithium"
    if tension >= TENSION_ALCALINE:
        return "alcaline"
    return "nimh"


def chimie_modele(chimie):
    """Type de pile servant à l'apprentissage : inconnu (têtes, pile trop récente) = NiMH, seul type en place."""
    if chimie in ["alcaline", "lithium"]:
        return chimie
    return "nimh"


def cle_modele(famille, chimie):
    if chimie == "nimh":
        return famille
    return famille + "_" + chimie


def rssi_connu(config, s):
    """Dernier signal connu : moyenne glissante mesurée, sinon valeur de référence."""
    rssi = safe_float(s.get("rssi_moyen"))
    if rssi is None:
        rssi = safe_float(s.get("rssi_ref")) or config["rssi_ref"]
    return rssi


def rssi_pile(config, s):
    """Signal moyen depuis la pose (pondéré par le temps)."""
    jours = safe_float(s.get("signal_jours")) or 0.0
    if jours >= 0.01:
        return (safe_float(s.get("signal_somme")) or 0.0) / jours
    return rssi_connu(config, s)


def ecart_pile(config, s):
    jours = safe_float(s.get("signal_jours")) or 0.0
    if jours >= 0.01:
        return (safe_float(s.get("deficit_jours")) or 0.0) / jours
    return ecart_signal(rssi_connu(config, s))


def rssi_de_vie(vie):
    rssi = safe_float(vie.get("rssi_moyen"))
    if rssi is None:
        rssi = APPAREILS.get(vie.get("appareil"), {}).get("rssi_ref", RSSI_BON)
    return rssi


def ecart_de_vie(vie):
    ecart = safe_float(vie.get("ecart"))
    if ecart is None:
        ecart = ecart_signal(rssi_de_vie(vie))
    return ecart


# ------------------------------------------------------------
# Mémoire
# ------------------------------------------------------------

def nouveau_suivi(pose, source, niveau=None):
    return {"pose": pose, "pose_source": source, "bandes": [0, 0, 0, 0], "mouvements": 0,
            "jours_recents": {}, "etat": "en_service", "fin": None, "dernier_message": None,
            "indispo_depuis": None, "coupures": [], "niveau": niveau, "niveaux": [],
            "rssi_moyen": None, "lqi_moyen": None, "annonces": {},
            "signal_jours": 0.0, "signal_somme": 0.0, "deficit_jours": 0.0, "cumul_maj": None,
            "chimie": None, "chimie_info": None, "tension": None}


def suivi_de(cle, maintenant):
    appareils = MEM.get("appareils")
    if not isinstance(appareils, dict):
        appareils = {}
        MEM["appareils"] = appareils
    s = appareils.get(cle)
    if not isinstance(s, dict) or not s.get("pose"):
        s = nouveau_suivi(iso(maintenant), "début du suivi (date réelle inconnue)")
        appareils[cle] = s
    modele = nouveau_suivi(None, None)
    for champ, defaut in modele.items():
        if champ not in s:
            s[champ] = defaut
    s["bandes"] = bandes_de(s.get("bandes"))
    if not isinstance(s.get("jours_recents"), dict):
        s["jours_recents"] = {}
    if not isinstance(s.get("annonces"), dict):
        s["annonces"] = {}
    if not isinstance(s.get("coupures"), list):
        s["coupures"] = []
    if not isinstance(s.get("niveaux"), list):
        s["niveaux"] = []
    return s


def charger(maintenant):
    if not TACHE["charge"]:
        MEM.clear()
        MEM.update(copie(safe_attr(MEMOIRE)))
        TACHE["charge"] = True
    if MEM.get("version") != 2:
        # Passage de la version 1 : les relevés de % sont gardés.
        ancien = as_dict(MEM.get("appareils"))
        MEM.clear()
        MEM["version"] = 2
        MEM["appareils"] = {}
        MEM["vies"] = []
        MEM["apprendre"] = True
        for cle in APPAREILS:
            s = suivi_de(cle, maintenant)
            historique = as_list(as_dict(ancien.get(cle)).get("historique"))
            s["niveaux"] = copie(historique[-14:])
            s["niveau"] = safe_float(as_dict(ancien.get(cle)).get("niveau"))
    for cle in APPAREILS:
        suivi_de(cle, maintenant)
    if not isinstance(MEM.get("vies"), list):
        MEM["vies"] = []


def persister(maintenant):
    MEM["maj"] = iso(maintenant)
    state.set(MEMOIRE, "ok", new_attributes=copie(MEM))
    TACHE["persiste"] = maintenant


# ------------------------------------------------------------
# Vies de pile et apprentissage
# ------------------------------------------------------------

def ajouter_vie(cle, s, fin, cause, complete):
    pose = parse_time(s.get("pose"))
    if pose is None or fin is None:
        return None
    jours = (fin - pose).total_seconds() / 86400.0
    if jours < 0.02:
        return None
    config = APPAREILS[cle]
    identifiant = cle + "_" + str(s.get("pose"))[:16]
    vie = {"id": identifiant, "appareil": cle, "libelle": config["libelle"], "famille": config["famille"],
           "pose": s.get("pose"), "pose_source": s.get("pose_source"), "fin": iso(fin), "jours": round(jours, 2),
           "bandes": copie(s.get("bandes")), "mouvements": s.get("mouvements") or 0, "cause": cause,
           "complete": complete, "niveau_fin": s.get("niveau"), "rssi_moyen": round(rssi_pile(config, s), 1),
           "ecart": round(ecart_pile(config, s), 3), "chimie": s.get("chimie")}
    gardees = []
    for autre in as_list(MEM.get("vies")):
        if isinstance(autre, dict) and autre.get("id") != identifiant:
            gardees.append(autre)
    gardees.append(vie)
    MEM["vies"] = gardees[-VIES_MAX:]
    MEM["apprendre"] = True
    return identifiant


def retirer_vie(identifiant):
    gardees = []
    for autre in as_list(MEM.get("vies")):
        if isinstance(autre, dict) and autre.get("id") != identifiant:
            gardees.append(autre)
    MEM["vies"] = gardees
    MEM["apprendre"] = True


def vies_utiles(famille, chimie="nimh"):
    vies = []
    for vie in as_list(MEM.get("vies")):
        if (isinstance(vie, dict) and vie.get("famille") == famille and vie.get("complete")
                and chimie_modele(vie.get("chimie")) == chimie):
            vies.append(vie)
    if not vies:
        return []
    durees = sorted([safe_float(vie.get("jours")) or 0.0 for vie in vies])
    seuil = max(1.0, ABERRANTE_PART * durees[len(durees) // 2])
    gardees = []
    for vie in vies:
        if (safe_float(vie.get("jours")) or 0.0) >= seuil:
            gardees.append(vie)
    return gardees


def dispersion(vies, coef, constant):
    valeurs = []
    for vie in vies:
        valeurs.append(points_de(safe_float(vie.get("jours")) or 0.0, sum(bandes_de(vie.get("bandes"))),
                                 vie.get("mouvements"), ecart_de_vie(vie), coef, constant))
    moyenne = sum(valeurs) / len(valeurs)
    if moyenne <= 0:
        return None, moyenne
    variance = sum([(v - moyenne) ** 2 for v in valeurs]) / len(valeurs)
    return (variance ** 0.5) / moyenne, moyenne


def modeles():
    """(famille, type de pile) à apprendre : NiMH pour chaque famille, plus les autres types vus (vies ou piles en place)."""
    liste = []
    for famille in FAMILLES:
        liste.append([famille, "nimh"])
    autres = []
    for vie in as_list(MEM.get("vies")):
        if isinstance(vie, dict) and vie.get("famille") in FAMILLES:
            autres.append([vie.get("famille"), chimie_modele(vie.get("chimie"))])
    for cle, s in as_dict(MEM.get("appareils")).items():
        if cle in APPAREILS and isinstance(s, dict):
            autres.append([APPAREILS[cle]["famille"], chimie_modele(s.get("chimie"))])
    for item in autres:
        if item not in liste:
            liste.append(item)
    return liste


def apprendre():
    familles = {}
    for famille, chimie in modeles():
        constant = famille in DEBIT_CONSTANT
        vies = vies_utiles(famille, chimie)
        coef = dict(COEF_DEFAUT)
        if constant:
            coef["c_msg"] = 0.0
        nom = FAMILLES[famille]
        if chimie != "nimh":
            nom += " - piles " + NOMS_CHIMIE[chimie]
        rssis = [rssi_de_vie(v) for v in vies]
        ecart_db = round(max(rssis) - min(rssis), 1) if rssis else 0.0
        info = {"nom": nom, "famille": famille, "chimie": chimie, "constant": constant, "vies": len(vies), "coef": coef,
                "capacite": None, "dispersion": None, "ajuste": False, "signal": "pas_assez", "ecart_signal_db": ecart_db,
                "durees_jours": [round(safe_float(v.get("jours")) or 0.0, 1) for v in vies],
                "rssi_vies": [round(r, 0) for r in rssis], "fin_alcaline": None}
        if vies:
            cv, moyenne = dispersion(vies, coef, constant)
            cv_depart = cv
            signal_possible = len(vies) >= 2 and ecart_db >= ECART_SIGNAL_MIN
            meilleur = dict(coef)
            meilleur_cv = cv
            if cv is not None and len(vies) >= VIES_MIN_AJUSTEMENT:
                grille_msg = [0.0] if constant else GRILLE_C_MSG
                grille_mvt = GRILLE_C_MVT if famille == "tete" else [coef["c_mvt"]]
                grille_a = GRILLE_A if signal_possible else [0.0]
                for c_msg in grille_msg:
                    for c_mvt in grille_mvt:
                        for a in grille_a:
                            essai = {"c_msg": c_msg, "c_mvt": c_mvt, "a_signal": a}
                            cv_essai, moyenne_essai = dispersion(vies, essai, constant)
                            if cv_essai is not None and cv_essai < meilleur_cv:
                                meilleur_cv = cv_essai
                                meilleur = essai
            if cv is not None and signal_possible:
                # Le signal : comparer des vies au signal différent (une vie courte à signal faible donne a > 0).
                base = dict(meilleur)
                for a in GRILLE_A_FINE:
                    essai = dict(base)
                    essai["a_signal"] = a
                    cv_essai, moyenne_essai = dispersion(vies, essai, constant)
                    if cv_essai is not None and cv_essai < meilleur_cv:
                        meilleur_cv = cv_essai
                        meilleur = essai
            if cv is not None and meilleur_cv < cv_depart and meilleur_cv <= cv_depart * GAIN_MIN_AJUSTEMENT:
                coef = meilleur
                cv, moyenne = dispersion(vies, coef, constant)
                info["ajuste"] = (coef["c_msg"] != COEF_DEFAUT["c_msg"] and not constant) or coef["c_mvt"] != COEF_DEFAUT["c_mvt"]
            if signal_possible:
                info["signal"] = "deduit" if coef["a_signal"] > 0 else "sans_effet"
            info["coef"] = coef
            info["capacite"] = round(moyenne, 2)
            info["dispersion"] = round(cv, 3) if cv is not None else None
        if chimie == "alcaline":
            fins = []
            for vie in vies:
                if safe_float(vie.get("niveau_fin")) is not None:
                    fins.append(safe_float(vie.get("niveau_fin")))
            info["fin_alcaline"] = round(sum(fins) / len(fins), 0) if fins else NIVEAU_FIN_ALCALINE
        if len(vies) >= 2:
            info["fiabilite"] = "mesurée"
        elif len(vies) == 1:
            info["fiabilite"] = "provisoire"
        else:
            info["fiabilite"] = "inconnue"
        familles[cle_modele(famille, chimie)] = info
    MEM["familles"] = familles
    MEM["modele"] = MODELE
    MEM["apprendre"] = False
    return familles


# ------------------------------------------------------------
# Changement de pile, extinction, annulation
# ------------------------------------------------------------

def reinitialiser(cle, maintenant, source):
    s = suivi_de(cle, maintenant)
    avant = copie(s)
    vie = None
    if s.get("etat") == "silence" and s.get("dernier_message"):
        # Changée pendant un silence : la pile était vide.
        vie = ajouter_vie(cle, s, parse_time(s.get("dernier_message")), "silence, piles changées", True)
    elif s.get("etat") != "eteint":
        vie = ajouter_vie(cle, s, maintenant, "remplacée en service", False)
    config = APPAREILS[cle]
    niveau = safe_float(safe_state(config["batterie"])) if config["batterie"] else None
    nouveau = nouveau_suivi(iso(maintenant), source, niveau)
    nouveau["rssi_moyen"] = s.get("rssi_moyen")
    nouveau["lqi_moyen"] = s.get("lqi_moyen")
    nouveau["niveaux"] = copie(as_list(s.get("niveaux"))[-NIVEAUX_JOURS:])
    nouveau["cumul_maj"] = iso(maintenant)
    MEM["appareils"][cle] = nouveau
    ACTIONS.pop(cle, None)
    MEM["annulation"] = {"appareil": cle, "moment": iso(maintenant), "avant": avant, "vie": vie, "source": source}
    MEM["derniere_reinitialisation"] = {"appareil": cle, "libelle": config["libelle"], "moment": iso(maintenant),
                                        "affichage": jj_mm_hh(maintenant), "source": source}
    log.info("[PILES] remise à zéro : %s (%s)", config["libelle"], source)
    return nouveau


def annuler(maintenant):
    annulation = as_dict(MEM.get("annulation"))
    age = heures_depuis(annulation.get("moment"), maintenant)
    cle = annulation.get("appareil")
    if not annulation or cle not in APPAREILS or age is None or age > ANNULATION_H:
        return None
    restaure = copie(as_dict(annulation.get("avant")))
    if restaure.get("etat") in ["eteint", "silence"] and safe_state(APPAREILS[cle]["principale"]) not in [None, "unavailable"]:
        # Appareil revenu sans changement de pile : la même pile continue.
        restaure["etat"] = "en_service"
        restaure["indispo_depuis"] = None
        restaure["fin"] = None
    MEM["appareils"][cle] = restaure
    if annulation.get("vie"):
        retirer_vie(annulation.get("vie"))
    MEM["annulation"] = None
    libelle = APPAREILS[cle]["libelle"]
    MEM["derniere_reinitialisation"] = {"appareil": cle, "libelle": libelle, "moment": iso(maintenant),
                                        "affichage": jj_mm_hh(maintenant),
                                        "source": "annulation de la remise à zéro du " + str(jj_mm_hh(parse_time(annulation.get("moment"))))}
    log.info("[PILES] remise à zéro annulée : %s", libelle)
    return libelle


def eteindre(cle, s, maintenant):
    fin = parse_time(s.get("dernier_message"))
    s["etat"] = "eteint"
    s["fin"] = iso(fin) if fin is not None else s.get("indispo_depuis")
    if fin is not None:
        ajouter_vie(cle, s, fin, "silence", True)


# ------------------------------------------------------------
# Observation (chaque minute)
# ------------------------------------------------------------

def ligne_du_jour(s, maintenant):
    jour = iso_jour(maintenant)
    recents = s["jours_recents"]
    ligne = recents.get(jour)
    if not isinstance(ligne, list) or len(ligne) != 5:
        ligne = [0, 0, 0, 0, 0]
        recents[jour] = ligne
        limite = (maintenant - timedelta(days=JOURS_RECENTS + 1)).date().isoformat()
        for ancien in list(recents.keys()):
            if ancien < limite:
                del recents[ancien]
    return ligne


def signal_actuel(config, s):
    rssi = safe_float(safe_state(config["rssi"]))
    lqi = safe_float(safe_state(config["lqi"]))
    if rssi is None:
        return safe_float(s.get("rssi_ref")) or config["rssi_ref"], lqi, False
    return rssi, lqi, True


def observer(cle, config, s, maintenant, detection, evenements):
    # 0. Signal de la pile en place, cumulé dans le temps (facteur de signal, signal moyen d'une vie).
    rssi, lqi, mesure = signal_actuel(config, s)
    precedent = parse_time(s.get("cumul_maj"))
    if precedent is not None and s.get("etat") != "eteint":
        duree = (maintenant - precedent).total_seconds() / 86400.0
        if duree > 0:
            s["signal_jours"] = (safe_float(s.get("signal_jours")) or 0.0) + duree
            s["signal_somme"] = (safe_float(s.get("signal_somme")) or 0.0) + duree * rssi
            s["deficit_jours"] = (safe_float(s.get("deficit_jours")) or 0.0) + duree * ecart_signal(rssi)
    s["cumul_maj"] = iso(maintenant)

    # 1. Messages reçus depuis le dernier passage (un message = une seconde distincte).
    secondes = {}
    plus_recent = None
    for entite in config["entites"]:
        ts = rapport(entite)
        if ts is None:
            continue
        ancien = VUS.get(entite)
        VUS[entite] = ts
        valeur = safe_state(entite)
        if ancien is None or ts <= ancien or not detection or valeur in [None, "unavailable", "unknown"]:
            continue
        secondes[int(ts)] = True
        if plus_recent is None or ts > plus_recent:
            plus_recent = ts
    ligne = ligne_du_jour(s, maintenant)
    nombre = len(secondes)
    if nombre > 0:
        index = bande(rssi)
        s["bandes"][index] = s["bandes"][index] + nombre
        ligne[index] = ligne[index] + nombre
        s["dernier_message"] = iso(datetime.fromtimestamp(plus_recent, maintenant.tzinfo))
        s["signal_mesure"] = mesure
        if mesure:
            precedent = safe_float(s.get("rssi_moyen"))
            s["rssi_moyen"] = round(rssi if precedent is None else 0.95 * precedent + 0.05 * rssi, 1)
            if lqi is not None:
                precedent = safe_float(s.get("lqi_moyen"))
                s["lqi_moyen"] = round(lqi if precedent is None else 0.95 * precedent + 0.05 * lqi, 1)

    # 2. Mouvements de vanne (têtes) : passage ouverte <-> fermée.
    if config["famille"] == "tete":
        action = safe_attr(config["principale"]).get("hvac_action")
        if action in ["heating", "idle"]:
            precedente = ACTIONS.get(cle)
            ACTIONS[cle] = action
            if precedente is not None and precedente != action and detection:
                s["mouvements"] = (s.get("mouvements") or 0) + 1
                ligne[4] = ligne[4] + 1

    # 3. Pourcentage (si l'appareil le donne) : pile neuve détectée par un saut.
    if config["batterie"] and detection:
        niveau = safe_float(safe_state(config["batterie"]))
        if niveau is not None:
            precedent = safe_float(s.get("niveau"))
            recente = heures_depuis(s.get("pose"), maintenant)
            if (precedent is not None and niveau >= NIVEAU_PILE_NEUVE and niveau - precedent >= SAUT_PILE_NEUVE
                    and (recente is None or recente > 24)):
                texte = "pile neuve détectée (%d %% → %d %%)" % (int(precedent), int(niveau))
                s = reinitialiser(cle, maintenant, texte)
                evenements.append(["auto", cle, texte])
            if precedent is not None and niveau != precedent:
                for seuil in [SEUIL_CRITIQUE, SEUIL_REMPLACER]:
                    if (niveau <= seuil) != (precedent <= seuil):
                        evenements.append(["niveau", cle, None])
                        break
            s["niveau"] = niveau
            jour = iso_jour(maintenant)
            niveaux = s["niveaux"]
            if niveaux and isinstance(niveaux[-1], list) and len(niveaux[-1]) == 2 and niveaux[-1][0] == jour:
                niveaux[-1][1] = min(safe_float(niveaux[-1][1]) or niveau, niveau)
            else:
                niveaux.append([jour, niveau])
            s["niveaux"] = niveaux[-NIVEAUX_JOURS:]
        # Type de pile, d'après la tension, une fois par pile (12 h après la pose, appareil en ligne).
        tension = safe_float(safe_attr(config["batterie"]).get("battery_voltage"))
        if tension is not None and tension > 0 and safe_state(config["principale"]) not in [None, "unavailable", "unknown"]:
            s["tension"] = tension
            age_pile = heures_depuis(s.get("pose"), maintenant)
            if not s.get("chimie") and s.get("etat") == "en_service" and age_pile is not None and age_pile >= CHIMIE_DELAI_H:
                s["chimie"] = chimie_de(tension)
                s["chimie_info"] = "%.1f V le %s" % (tension, jj_mm(maintenant))
                MEM["apprendre"] = True
                evenements.append(["chimie", cle, s["chimie"]])

    # 4. Disponibilité : silence, coupure radio, extinction, retour.
    principale = safe_state(config["principale"])
    if principale == "unavailable":
        if not s.get("indispo_depuis"):
            s["indispo_depuis"] = iso(maintenant)
        if not detection:
            return s
        duree = heures_depuis(s.get("indispo_depuis"), maintenant) or 0.0
        if s.get("etat") == "en_service":
            s["etat"] = "silence"
        if s.get("etat") == "silence":
            annonces = s["annonces"]
            if not s.get("dernier_message"):
                if duree >= SILENCE_CONFIRME_H and not annonces.get("muet"):
                    annonces["muet"] = iso(maintenant)
                    evenements.append(["muet", cle, None])
            elif duree >= SILENCE_CONFIRME_H:
                eteindre(cle, s, maintenant)
                if not annonces.get("eteint"):
                    annonces["eteint"] = iso(maintenant)
                    evenements.append(["eteint", cle, None])
            elif config["famille"] == "tete" and duree * 60 >= SILENCE_TETE_MIN and not annonces.get("silence"):
                annonces["silence"] = iso(maintenant)
                evenements.append(["silence", cle, None])
    elif principale is not None:
        if s.get("etat") == "eteint":
            if detection:
                texte = "retour après extinction (piles probablement changées)"
                s = reinitialiser(cle, maintenant, texte)
                evenements.append(["auto", cle, texte])
        elif s.get("etat") == "silence":
            if s.get("dernier_message") and s.get("indispo_depuis"):
                s["coupures"].append(s.get("indispo_depuis"))
            if s["annonces"].get("silence"):
                evenements.append(["retour", cle, None])
            s["annonces"].pop("silence", None)
            s["etat"] = "en_service"
            s["indispo_depuis"] = None
        else:
            s["indispo_depuis"] = None
        limite = iso(maintenant - timedelta(days=COUPURES_JOURS))
        gardees = []
        for coupure in s["coupures"]:
            if str(coupure) >= limite:
                gardees.append(coupure)
        s["coupures"] = gardees
    return s


# ------------------------------------------------------------
# Prévision, planification, alertes
# ------------------------------------------------------------

def points_par_jour(s, coef, constant, ecart, maintenant):
    """Moyenne des points par jour sur les derniers jours complets (au moins la veille : 1 point/jour)."""
    pose = parse_time(s.get("pose")) or maintenant
    recents = as_dict(s.get("jours_recents"))
    total = 0.0
    jours = 0
    for decalage in range(1, JOURS_RECENTS + 1):
        jour = (maintenant - timedelta(days=decalage)).date()
        if jour <= pose.date():
            break
        ligne = as_list(recents.get(jour.isoformat()))
        if len(ligne) == 5:
            total += points_de(1.0, sum([safe_float(x) or 0.0 for x in ligne[:4]]), ligne[4], ecart, coef, constant)
        else:
            total += facteur_signal(ecart, coef.get("a_signal", 0.0))
        jours += 1
    if jours > 0:
        return max(1.0, total / jours)
    age = (maintenant - pose).total_seconds() / 86400.0
    if age >= 0.25:
        return max(1.0, points_de(age, sum(bandes_de(s.get("bandes"))), s.get("mouvements"), ecart, coef, constant) / age)
    return max(1.0, facteur_signal(ecart, coef.get("a_signal", 0.0)))


def pente_niveau(s):
    """Baisse du % par jour depuis la pose (droite des moindres carrés sur le minimum de chaque jour), ou None."""
    pose = parse_time(s.get("pose"))
    if pose is None:
        return None
    xs = []
    ys = []
    for item in as_list(s.get("niveaux")):
        if not isinstance(item, list) or len(item) != 2:
            continue
        valeur = safe_float(item[1])
        jour = parse_time(str(item[0]) + "T12:00:00")
        if valeur is None or jour is None or jour.date() <= pose.date():
            continue
        xs.append(float((jour.date() - pose.date()).days))
        ys.append(valeur)
    if len(xs) < PENTE_JOURS_MIN or max(ys) - min(ys) < PENTE_BAISSE_MIN:
        return None
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum([(x - mx) ** 2 for x in xs])
    if sxx <= 0:
        return None
    sxy = sum([(xs[i] - mx) * (ys[i] - my) for i in range(n)])
    pente = sxy / sxx
    if pente >= 0:
        return None
    return -pente


def messages_par_jour(s, maintenant):
    recents = as_dict(s.get("jours_recents"))
    total = 0.0
    jours = 0
    pose = parse_time(s.get("pose")) or maintenant
    for decalage in range(1, JOURS_RECENTS + 1):
        jour = (maintenant - timedelta(days=decalage)).date()
        if jour <= pose.date():
            break
        ligne = as_list(recents.get(jour.isoformat()))
        if len(ligne) == 5:
            total += sum([safe_float(x) or 0.0 for x in ligne[:4]])
        jours += 1
    if jours == 0:
        return None
    return round(total / jours, 1)


def prevoir(cle, s, familles, maintenant):
    config = APPAREILS[cle]
    constant = config["famille"] in DEBIT_CONSTANT
    chimie = chimie_modele(s.get("chimie"))
    info = familles.get(cle_modele(config["famille"], chimie)) or familles[config["famille"]]
    coef = info["coef"]
    pose = parse_time(s.get("pose"))
    fin = parse_time(s.get("fin")) if s.get("etat") == "eteint" else None
    reference = fin or maintenant
    age = max(0.0, (reference - pose).total_seconds() / 86400.0) if pose else 0.0
    ecart = ecart_pile(config, s)
    points = points_de(age, sum(bandes_de(s.get("bandes"))), s.get("mouvements"), ecart, coef, constant)
    rssi = rssi_connu(config, s)
    lqi = safe_float(s.get("lqi_moyen"))
    if lqi is None:
        lqi = safe_float(s.get("lqi_ref")) or config["lqi_ref"]
    index = bande(rssi)
    r = {
        "libelle": config["libelle"],
        "role": "tete" if config["famille"] == "tete" else "sonde",
        "famille": config["famille"],
        "groupe": config["groupe"],
        "etat": s.get("etat"),
        "niveau": s.get("niveau"),
        "pose_affichage": jj_mm_hh(pose),
        "pose_source": s.get("pose_source"),
        "age_jours": round(age, 1),
        "messages": int(sum(bandes_de(s.get("bandes")))),
        "messages_par_jour": messages_par_jour(s, maintenant),
        "mouvements": s.get("mouvements") or 0,
        "rssi": round(rssi, 0),
        "lqi": round(lqi, 0) if lqi is not None else None,
        "signal": LIBELLES_SIGNAL[index],
        "facteur_signal": round(facteur_signal(ecart, coef.get("a_signal", 0.0)), 2),
        "points": round(points, 1),
        "fiabilite": info["fiabilite"],
        "usure_pct": None,
        "fin_estimee": None,
        "fin_estimee_affichage": None,
        "coupures_7j": len(s.get("coupures") or []),
        # Toujours publiés, même inconnus : les cartes du tableau de bord sont rendues en mode strict,
        # une clé absente les met en erreur (pile neuve ou tête sans tension).
        "chimie": s.get("chimie") or None,
        "tension": s.get("tension"),
        "methode": None,
        "_limite": None,
    }
    if s.get("etat") in ["eteint", "silence"]:
        r["eteint_depuis"] = s.get("fin") or s.get("dernier_message") or s.get("indispo_depuis")
        r["eteint_affichage"] = jj_mm_hh(parse_time(r["eteint_depuis"]))
    pente = pente_niveau(s) if chimie == "alcaline" and config["batterie"] else None
    niveau = safe_float(s.get("niveau"))
    if pente and niveau is not None:
        # Alcalines : le % baisse régulièrement, on prolonge la pente jusqu'au niveau où elles s'éteignent.
        fin_niveau = safe_float(info.get("fin_alcaline"))
        if fin_niveau is None:
            fin_niveau = NIVEAU_FIN_ALCALINE
        reste = max(0.0, (niveau - fin_niveau) / pente)
        marge = max(MARGE_MIN_JOURS, MARGE_PART * (age + reste))
        r["methode"] = "pente"
        r["fiabilite"] = "mesurée"
        r["baisse_par_jour"] = round(pente, 2)
        if s.get("etat") == "en_service":
            r["jours_restants"] = round(reste, 1)
            r["fin_estimee"] = iso_jour(maintenant + timedelta(days=reste))
            r["fin_estimee_affichage"] = jj_mm(maintenant + timedelta(days=reste))
            r["_limite"] = reste - marge
    elif info["capacite"]:
        r["methode"] = "comptage"
        vitesse = points_par_jour(s, coef, constant, ecart, maintenant)
        reste = max(0.0, (info["capacite"] - points) / vitesse)
        duree_vie = info["capacite"] / vitesse
        marge = max(MARGE_MIN_JOURS, MARGE_PART * duree_vie)
        r["usure_pct"] = round(100.0 * points / info["capacite"], 0)
        r["points_par_jour"] = round(vitesse, 2)
        if s.get("etat") == "en_service" and points >= info["capacite"]:
            r["depasse"] = True
            if info["fiabilite"] == "mesurée":
                r["_limite"] = -marge
        elif s.get("etat") == "en_service":
            r["jours_restants"] = round(reste, 1)
            r["fin_estimee"] = iso_jour(maintenant + timedelta(days=reste))
            r["fin_estimee_affichage"] = jj_mm(maintenant + timedelta(days=reste))
            if info["fiabilite"] == "mesurée":
                r["_limite"] = reste - marge
    # Urgences connues sans prévision : appareil éteint ou muet, % bas, défaut signalé par la tête.
    if s.get("etat") == "eteint" or (s.get("etat") == "silence" and config["famille"] == "tete"):
        r["_limite"] = URGENCE
    elif s.get("etat") == "silence":
        r["_limite"] = None
    elif niveau is not None and niveau <= SEUIL_CRITIQUE:
        r["_limite"] = min(r["_limite"] if r["_limite"] is not None else 0.0, 0.0)
    elif niveau is not None and niveau <= SEUIL_REMPLACER:
        r["_limite"] = min(r["_limite"] if r["_limite"] is not None else 3.0, 3.0)
    if config["defaut"] and safe_state(config["defaut"]) == "on":
        r["defaut_signale"] = True
        r["_limite"] = min(r["_limite"] if r["_limite"] is not None else 0.0, 0.0)
    return r


def planifier(resultats, maintenant):
    """Au plus un remplacement par jour et par groupe ; en cas de conflit, le plus urgent est avancé."""
    aujourd_hui = maintenant.date()
    for groupe in GROUPES:
        candidats = []
        for cle, r in resultats.items():
            if r["groupe"] == groupe and r["_limite"] is not None:
                candidats.append([r["_limite"], cle])
        candidats.sort()
        dates = {}
        suivante = None
        for index in range(len(candidats) - 1, -1, -1):
            limite, cle = candidats[index]
            jour = int(limite // 1)
            if suivante is not None and jour >= suivante:
                jour = suivante - 1
            dates[cle] = jour
            suivante = jour
        prises = {}
        for limite, cle in candidats:
            jour = max(0, dates[cle])
            while jour in prises:
                jour += 1
            prises[jour] = cle
            r = resultats[cle]
            r["jours_avant_remplacement"] = jour
            r["date_conseillee"] = (aujourd_hui + timedelta(days=jour)).isoformat()
            r["a_changer_le"] = (aujourd_hui + timedelta(days=jour)).strftime("%d/%m")
            if jour < int(limite // 1):
                r["avance_pour_espacement"] = True
            if jour > max(0, int(limite // 1)):
                r["decale_faute_de_place"] = True


def statut_de(r):
    niveau = safe_float(r.get("niveau"))
    jours = r.get("jours_avant_remplacement")
    if r["etat"] == "eteint" or (r["etat"] == "silence" and r["famille"] == "tete"):
        return "critique"
    if r["etat"] == "silence":
        return "surveiller"
    if niveau is not None and niveau <= SEUIL_CRITIQUE:
        return "critique"
    if r["fiabilite"] == "mesurée" and r.get("usure_pct") is not None and r["usure_pct"] >= 100:
        return "critique"
    if jours is not None and jours <= ALERTE_JOURS:
        return "a_remplacer"
    if r.get("defaut_signale") or (niveau is not None and niveau <= SEUIL_REMPLACER):
        return "a_remplacer"
    if jours is not None and jours <= SURVEILLER_JOURS:
        return "surveiller"
    if r.get("usure_pct") is not None and r["usure_pct"] >= 80:
        return "surveiller"
    return "ok"


def texte_etat(r):
    if r["etat"] == "eteint":
        return "hors service depuis le " + str(r.get("eteint_affichage"))
    if r["etat"] == "silence":
        return "ne répond plus depuis le " + str(r.get("eteint_affichage"))
    if r.get("depasse") and r["fiabilite"] == "mesurée":
        return "au-delà de la durée mesurée : à changer au plus vite"
    if r.get("depasse"):
        return "au-delà de la seule durée mesurée : à surveiller"
    textes = {"critique": "à changer au plus vite", "a_remplacer": "à changer bientôt", "surveiller": "à surveiller", "ok": "ok"}
    return textes.get(r["statut"], r["statut"])


def notifier(titre, message, telephone, identifiant="chauffage_piles"):
    try:
        service.call("persistent_notification", "create", notification_id=identifiant, title=titre, message=message)
    except Exception as erreur:
        log.warning("[PILES] notification impossible : %s", erreur)
    if telephone:
        for destinataire in SERVICES_NOTIFICATION:
            try:
                service.call("notify", destinataire, title=titre, message=message)
            except Exception as erreur:
                log.warning("[PILES] envoi au téléphone impossible : %s", erreur)


def signaler(evenements):
    for evenement in evenements:
        nature, cle, texte = evenement[0], evenement[1], evenement[2]
        libelle = APPAREILS[cle]["libelle"]
        if nature == "silence":
            notifier("Chauffage - piles", libelle + " : plus aucun message depuis plus d'une heure, piles probablement "
                     "vides. La pièce n'est plus régulée.", True, "chauffage_piles_" + cle)
        elif nature == "eteint":
            notifier("Chauffage - piles", libelle + " : aucun message depuis 24 h, piles vides. Après le changement, appuyez sur "
                     "« " + libelle + " » dans la page Piles du tableau de bord.", True, "chauffage_piles_" + cle)
        elif nature == "muet":
            notifier("Chauffage - piles", libelle + " : aucun message depuis le changement de piles (24 h). "
                     "Piles chargées ? Bien en place ?", True, "chauffage_piles_" + cle)
        elif nature == "retour":
            try:
                service.call("persistent_notification", "dismiss", notification_id="chauffage_piles_" + cle)
            except Exception:
                pass
            notifier("Chauffage - piles", libelle + " : de nouveau en ligne (coupure radio, la pile continue).", True,
                     "chauffage_piles_" + cle)
        elif nature == "auto":
            notifier("Chauffage - piles", libelle + " : " + str(texte) + ". Compteur remis à zéro. Si les piles n'ont "
                     "pas été changées, appuyez sur « Annuler la dernière remise à zéro » (page Piles).", True,
                     "chauffage_piles_" + cle)
        elif nature == "chimie" and texte in ["alcaline", "lithium"]:
            info = str(MEM["appareils"][cle].get("chimie_info"))
            if texte == "alcaline":
                suite = "la date de changement viendra de la baisse du % (après quelques jours)."
            else:
                suite = "tension plate, usure comptée comme pour les NiMH."
            notifier("Chauffage - piles", libelle + " : piles " + NOMS_CHIMIE[texte] + " reconnues (" + info + ") ; "
                     + suite, False, "chauffage_piles_" + cle)


def alerter(resultats, maintenant, envoyer):
    """Annonce une fois chaque remplacement qui entre dans les ALERTE_JOURS ; tient à jour la notification HA."""
    nouvelles = []
    plan = []
    for cle, r in resultats.items():
        s = MEM["appareils"][cle]
        if r["statut"] not in ["a_remplacer", "critique"] or not r.get("date_conseillee"):
            s["annonces"].pop("prevu", None)
            continue
        plan.append(r)
        deja = s["annonces"].get("prevu")
        if deja is None or r["date_conseillee"] < (parse_time(deja + "T00:00:00") - timedelta(days=1)).date().isoformat():
            s["annonces"]["prevu"] = r["date_conseillee"]
            if r["etat"] == "en_service":
                nouvelles.append(r)
    plan.sort(key=lambda r: (r["date_conseillee"], r["libelle"]))
    if not plan:
        if MEM.get("plan_affiche"):
            try:
                service.call("persistent_notification", "dismiss", notification_id="chauffage_piles")
            except Exception:
                pass
            MEM["plan_affiche"] = None
        return None
    lignes = []
    for r in plan:
        ligne = "- " + r["libelle"] + " : le " + r["a_changer_le"]
        if r.get("fin_estimee_affichage") and r["etat"] == "en_service":
            ligne += " (fin estimée le " + r["fin_estimee_affichage"] + ")"
        elif r.get("depasse") and r["etat"] == "en_service":
            ligne += " (durée mesurée dépassée)"
        elif r["etat"] != "en_service":
            ligne += " (" + texte_etat(r) + ")"
        lignes.append(ligne)
    message = "Piles à changer (au plus une tête et un thermomètre par jour) :\n" + "\n".join(lignes)
    if MEM.get("plan_affiche") != message:
        nouvelles.sort(key=lambda r: r["date_conseillee"])
        notifier("Chauffage - piles", message, envoyer and len(nouvelles) > 0)
        MEM["plan_affiche"] = message
    return plan[0]


def publier(maintenant, envoyer=True):
    familles = MEM.get("familles")
    if MEM.get("apprendre") or not isinstance(familles, dict) or MEM.get("modele") != MODELE:
        familles = apprendre()
    else:
        for famille, chimie in modeles():
            if cle_modele(famille, chimie) not in familles:
                familles = apprendre()
                break
    resultats = {}
    for cle in APPAREILS:
        resultats[cle] = prevoir(cle, suivi_de(cle, maintenant), familles, maintenant)
    planifier(resultats, maintenant)
    for cle, r in resultats.items():
        r["statut"] = statut_de(r)
        r["texte"] = texte_etat(r)
    premier = alerter(resultats, maintenant, envoyer)

    minimum = None
    for r in resultats.values():
        niveau = safe_float(r.get("niveau"))
        if niveau is not None and (minimum is None or niveau < minimum[0]):
            minimum = [niveau, r["libelle"]]
    prochaine = None
    for r in resultats.values():
        if r.get("date_conseillee") and (prochaine is None or r["date_conseillee"] < prochaine["date_conseillee"]):
            prochaine = r
    for r in resultats.values():
        del r["_limite"]
    resume_familles = {}
    for famille, info in familles.items():
        resume = {"nom": info["nom"], "famille": info.get("famille"), "vies": info["vies"], "fiabilite": info["fiabilite"],
                  "capacite": info["capacite"], "durees_jours": info["durees_jours"], "dispersion": info["dispersion"],
                  "ajuste": info["ajuste"], "coef": info["coef"], "constant": info.get("constant"), "signal": info.get("signal")}
        # Clés toujours présentes (cartes du tableau de bord en mode strict).
        resume["rssi_vies"] = info.get("rssi_vies") if info.get("signal") != "pas_assez" else None
        resume["chimie"] = info.get("chimie")
        resume["fin_alcaline"] = info.get("fin_alcaline") if info.get("chimie") != "nimh" else None
        resume_familles[famille] = resume
    vies = []
    for vie in as_list(MEM.get("vies"))[-12:]:
        vies.append({"libelle": vie.get("libelle"), "pose": str(vie.get("pose"))[:10], "fin": str(vie.get("fin"))[:10],
                     "jours": vie.get("jours"), "cause": vie.get("cause"), "complete": vie.get("complete")})
    derniere = as_dict(MEM.get("derniere_reinitialisation"))
    annulable = as_dict(MEM.get("annulation"))
    age_annulation = heures_depuis(annulable.get("moment"), maintenant)
    state.set(PILES, "alerte" if premier else "ok", new_attributes={
        "version": 2,
        "updated_at": iso(maintenant),
        "appareils": resultats,
        "familles": resume_familles,
        "vies": vies,
        "derniere_reinitialisation": derniere if derniere else None,
        "annulation_possible": bool(annulable) and age_annulation is not None and age_annulation <= ANNULATION_H,
        "espacement": "au plus une tête et un thermomètre par jour",
        "signal_mesure": len([s for s in MEM["appareils"].values() if isinstance(s, dict) and s.get("signal_mesure")]) > 0,
        "niveau_minimum": minimum[0] if minimum else None,
        "appareil_le_plus_bas": minimum[1] if minimum else None,
        "prochaine_intervention": prochaine["libelle"] if prochaine else None,
        "prochaine_date": prochaine["date_conseillee"] if prochaine else None,
        "prochaine_dans_jours": prochaine["jours_avant_remplacement"] if prochaine else None,
        "alerte_en_cours": premier["libelle"] if premier else None,
        "note": ("Piles NiMH : usure comptée depuis le changement de pile (jours x facteur de signal, plus messages "
                 "et mouvements de vanne pour les têtes), capacité apprise à chaque extinction. Piles alcalines "
                 "(reconnues à la tension) : date tirée de la baisse du %."),
    })
    TACHE["publie"] = maintenant
    return resultats


# ------------------------------------------------------------
# Déclencheurs
# ------------------------------------------------------------

def publier_desactive():
    """Option `options.piles` absente ou fausse dans la fiche : état « desactive », aucune lecture."""
    state.set(PILES, "desactive", new_attributes={
        "version": 2, "raison": "options.piles désactivée dans la fiche", "empreinte_fiche": EMPREINTE_FICHE,
        "updated_at": now_local().isoformat(timespec="seconds")})


# Publication dès le chargement du script quand le module est désactivé (un rechargement ne rejoue pas « startup »).
if not ERREURS_FICHE and not PILES_ACTIF:
    publier_desactive()


def passage(maintenant, forcer_publication=False):
    charger(maintenant)
    demarrage = TACHE["demarrage"]
    detection = demarrage is not None and (maintenant - demarrage).total_seconds() >= DEMARRAGE_MIN * 60
    evenements = []
    for cle, config in APPAREILS.items():
        observer(cle, config, suivi_de(cle, maintenant), maintenant, detection, evenements)
    if evenements:
        signaler(evenements)
    persiste = TACHE["persiste"]
    if evenements or persiste is None or (maintenant - persiste).total_seconds() >= PERSISTANCE_MIN * 60:
        persister(maintenant)
    publie = TACHE["publie"]
    if (forcer_publication or evenements or MEM.get("apprendre") or publie is None
            or (maintenant - publie).total_seconds() >= PUBLICATION_MIN * 60 or publie.date() != maintenant.date()):
        publier(maintenant)
        persister(maintenant)


@time_trigger("startup")
def piles_demarrage():
    if ERREURS_FICHE:
        return
    if not PILES_ACTIF:
        publier_desactive()
        return
    maintenant = now_local()
    TACHE["demarrage"] = maintenant
    passage(maintenant, True)


@time_trigger("period(now, 1min)")
def piles_minute():
    if not PILES_ACTIF:
        return
    maintenant = now_local()
    if TACHE["demarrage"] is None:
        # Rechargement de pyscript : HA tourne déjà, seul le point de départ des messages est repris.
        TACHE["demarrage"] = maintenant - timedelta(minutes=DEMARRAGE_MIN)
    passage(maintenant)


@state_trigger(([PREFIXE_BOUTON + cle for cle in APPAREILS] + [BOUTON_ANNULER]) if PILES_ACTIF else [DECLENCHEUR_INACTIF])
def piles_bouton(var_name=None, value=None):
    if not PILES_ACTIF:
        return
    maintenant = now_local()
    appui = parse_time(value)
    # Seul un appui récent compte (pas la restauration de l'état au démarrage de HA).
    if appui is None or abs((maintenant - appui).total_seconds()) > 300:
        return
    charger(maintenant)
    if var_name == BOUTON_ANNULER:
        libelle = annuler(maintenant)
        if libelle:
            notifier("Chauffage - piles", "Remise à zéro annulée : " + libelle + ".", False, "chauffage_piles_bouton")
        else:
            notifier("Chauffage - piles", "Rien à annuler (aucune remise à zéro depuis 24 h).", False, "chauffage_piles_bouton")
    else:
        cle = str(var_name)[len(PREFIXE_BOUTON):]
        if cle not in APPAREILS:
            return
        reinitialiser(cle, maintenant, "bouton")
        try:
            service.call("persistent_notification", "dismiss", notification_id="chauffage_piles_" + cle)
        except Exception:
            pass
        notifier("Chauffage - piles", "Piles changées : " + APPAREILS[cle]["libelle"] + ", le " + jj_mm_hh(maintenant)
                 + ". Compteurs remis à zéro.", False, "chauffage_piles_bouton")
    publier(maintenant)
    persister(maintenant)


@service
def chauffage_piles_importer(donnees=None, forcer=False):
    """Reprise unique d'un historique de piles : poses, compteurs, vies passées."""
    if not PILES_ACTIF:
        return
    maintenant = now_local()
    charger(maintenant)
    if MEM.get("reconstitue") and not forcer:
        log.warning("[PILES] historique déjà repris le %s (forcer=True pour recommencer)", MEM.get("reconstitue"))
        return
    donnees = as_dict(donnees)
    for cle, valeurs in as_dict(donnees.get("appareils")).items():
        if cle not in APPAREILS or not isinstance(valeurs, dict) or not parse_time(valeurs.get("pose")):
            continue
        s = nouveau_suivi(valeurs.get("pose"), valeurs.get("pose_source") or "reconstitué (historique de HA)")
        for champ in ["bandes", "mouvements", "dernier_message", "etat", "fin", "indispo_depuis", "jours_recents",
                      "rssi_ref", "lqi_ref", "niveau", "niveaux", "coupures"]:
            if champ in valeurs:
                s[champ] = copie(valeurs[champ])
        if s.get("etat") in ["eteint", "silence"]:
            # Pannes déjà connues : pas de nouvelle alerte.
            s["annonces"] = {"silence": iso(maintenant), "eteint": iso(maintenant)}
        MEM["appareils"][cle] = s
        ACTIONS.pop(cle, None)
    vies = []
    for vie in as_list(donnees.get("vies")):
        if isinstance(vie, dict) and vie.get("appareil") in APPAREILS and vie.get("id"):
            vies.append(copie(vie))
    MEM["vies"] = vies[-VIES_MAX:]
    MEM["reconstitue"] = iso(maintenant)
    MEM["apprendre"] = True
    # Les alertes déjà connues sont notées comme annoncées : rien n'est envoyé au téléphone.
    publier(maintenant, False)
    persister(maintenant)
    log.info("[PILES] historique repris : %d appareils, %d vies", len(as_dict(donnees.get("appareils"))), len(vies))


@service
def chauffage_piles_test():
    if not PILES_ACTIF:
        return
    maintenant = now_local()
    charger(maintenant)
    publier(maintenant)
    persister(maintenant)
