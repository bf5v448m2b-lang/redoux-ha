"""Logique PURE des formulaires (assistant, options, sous-entrées « pièce » et « zone ») : aucune importation de HA.

Chaque formulaire est décrit par une liste de champs neutres (dictionnaires) ; `config_flow.py` et `flux_sous_entrees.py`
les transforment en schémas de HA (`schemas_flux.py`). Ici : valeurs proposées, descriptions de formulaires, conversion
formulaire <-> fiche, brouillon de l'assistant, validation par `chauffage_fiche.charger` et erreurs rattachées aux champs.

Champ : {"nom", "genre" (entite|choix|nombre|texte|booleen|fichier), "obligatoire", "valeur" (valeur proposée),
"section" (nom de la section repliée ou None), + paramètres du genre : "domaines", "classes", "inclure", "exclure",
"multiple", "options" [(valeur, libellé)], "min", "max", "pas", "unite"}.
"""
import copy
import math
import unicodedata

from . import capacites, config_modele, pac, radiateurs_electriques
from .moteur import chauffage_fiche

# Âge (secondes) en dessous duquel un moteur pyscript du chauffage est jugé encore en service (spécification, § 2 D).
SEUIL_PYSCRIPT_RECENT_S = 3600
DOMAINE_PYSCRIPT = "pyscript"
NOM_ETAT_PYSCRIPT = DOMAINE_PYSCRIPT + ".chauffage_regulateur"

ORIENTATIONS = [("N", 0, "Nord"), ("NE", 45, "Nord-est"), ("E", 90, "Est"), ("SE", 135, "Sud-est"),
                ("S", 180, "Sud"), ("SO", 225, "Sud-ouest"), ("O", 270, "Ouest"), ("NO", 315, "Nord-ouest")]
# Écran « Ce que vous voulez » : le type de chauffage décide de l'émetteur du moteur, de la commande de la chaudière et du
# suivi du gaz (l'électrique n'en a ni l'un ni l'autre).
TYPES_CHAUFFAGE = [("plancher", "Plancher chauffant à eau, avec chaudière gaz (sol tiède, chaleur lente)"),
                   ("radiateurs", "Radiateurs à eau, avec chaudière gaz (chaleur rapide)"),
                   ("electrique", "Radiateurs électriques (un relais par radiateur)"),
                   ("pac", "Pompe à chaleur air/air (splits)")]
EMETTEUR_DU_TYPE = {"plancher": "plancher", "radiateurs": "radiateurs", "electrique": "radiateurs"}
EMETTEUR_SANS_EAU = "radiateurs"        # tout autre type (pompe à chaleur) : chaleur rapide, comme un radiateur
# Section « têtes » d'une pompe à chaleur : ses têtes virtuelles reçoivent une température cible et disent si l'unité chauffe.
TETES_PAC = {"role": "consigne", "confirmation": "hvac_action"}
COMMANDES = [("relais", "Un relais commande la chaudière"), ("aucune", "La chaudière fonctionne seule")]
ROLES = [("vanne", "Vanne : la tête s'ouvre ou se ferme"), ("consigne", "Consigne : la tête reçoit une température cible")]
CONFIRMATIONS = [("hvac_action", "La tête indique si elle chauffe"), ("aucune", "Aucune confirmation")]
MODES_ZONES = [("toutes", "Une zone pour toutes les pièces"), ("par_piece", "Une zone par pièce"),
               ("personnalise", "Personnalisé : je regroupe moi-même")]
CODE_ZONE_DEFAUT = "JOUR"
CLE_AUTRE_PIECE = "__autre__"
CLE_IGNORER = "__ignorer__"       # choix « Ignorer » d'une zone de têtes sans thermomètre
# Valeur technique de l'option « Aucune » en tête d'une liste facultative : un sélecteur de liste de HA ne peut pas être
# vidé une fois une valeur choisie. Elle est enregistrée comme « rien » (voir `nettoyer`).
AUCUNE = "aucune"
# Champs facultatifs à liste qui portent l'option « Aucune » ; `commande` et `confirmation` ont leur propre valeur
# « aucune » (un vrai choix) : ils n'en font pas partie.
CHAMPS_AVEC_AUCUNE = ("ouverte_sur", "piece_securite", "choix_externe", "choix_interne")
CHOIX_MEMOIRE_REPRENDRE = "reprendre"
CHOIX_MEMOIRE_ZERO = "zero"

# Consignes de départ (°C) proposées à l'assistant (spécification, § 2 B6) : bornes des consignes du moteur.
CONSIGNES_DEFAUT = {"confort": 20.0, "eco": 17.0, "absent": 14.0, "hors_gel": 10.0}
CONSIGNE_MIN = 5.0
CONSIGNE_MAX = 30.0


# ============================================================
# CHAMPS (constructeur et utilitaires)
# ============================================================

def champ(nom, genre, obligatoire=False, valeur=None, section=None, **params):
    c = {"nom": nom, "genre": genre, "obligatoire": obligatoire, "valeur": valeur, "section": section}
    c.update(params)
    return c


def avec_valeurs(champs, valeurs):
    """Copie des champs dont la valeur proposée est remplacée par `valeurs[nom]` quand elle existe (et n'est pas None)."""
    res = []
    for c in champs:
        c = dict(c)
        if valeurs.get(c["nom"]) is not None:
            c["valeur"] = valeurs[c["nom"]]
        res.append(c)
    return res


def _permis(champ_, valeur):
    """Valeur saisie encore possible dans ce champ (liste de choix, volet d'une fenêtre), ou None si elle ne l'est plus."""
    if champ_["genre"] == "choix":
        codes = [code for code, _libelle in champ_["options"]]
        if champ_.get("multiple"):
            return [v for v in valeur if v in codes]
        return valeur if valeur in codes else None
    if champ_["genre"] == "fenetres" and not champ_.get("volets"):
        return [{k: v for k, v in f.items() if k != "volet"} for f in valeur]
    return valeur


def reprendre_saisie(champs, saisie, proposes):
    """Copie des champs où revient ce que la personne avait saisi sur cet écran. `proposes` : {nom: valeur proposée quand
    elle l'a rempli}. Un champ qu'elle a changé garde son choix, un champ qu'elle a vidé reste vide, et un champ qu'elle
    n'a pas touché suit la nouvelle proposition. Un fichier déjà lu n'est jamais repris."""
    plat = aplatir(saisie)
    res = []
    for c in champs:
        c = dict(c)
        res.append(c)
        nom = c["nom"]
        if nom not in proposes or c["genre"] == "fichier":
            continue
        voulu, avant = plat.get(nom), proposes[nom]
        if _vide(voulu):
            if c["genre"] != "booleen" and not _vide(avant):
                c["valeur"] = None
        elif voulu != avant:
            permis = _permis(c, voulu)
            if permis is not None and (permis or not isinstance(permis, list)):
                c["valeur"] = permis
    return res


def valeurs_proposees(champs):
    return {c["nom"]: c["valeur"] for c in champs}


def avec_saisie(champs, saisie):
    """Champs réaffichés après une erreur : exactement ce que la personne a saisi, un champ vidé reste vide."""
    return reprendre_saisie(champs, saisie, valeurs_proposees(champs))


def noms_champs(champs):
    return [c["nom"] for c in champs]


def aplatir(saisie):
    """Saisie d'un formulaire à sections repliées -> dictionnaire plat (les sections sont dépliées)."""
    plat = {}
    for k, v in (saisie or {}).items():
        if isinstance(v, dict):
            plat.update(v)
        else:
            plat[k] = v
    return plat


def _vide(v):
    return v is None or v == "" or v == []


def nettoyer(saisie):
    """Saisie plate sans valeur vide ni option « Aucune » d'une liste facultative (enregistrée comme « rien »)."""
    return {k: v for k, v in aplatir(saisie).items()
            if not _vide(v) and not (k in CHAMPS_AVEC_AUCUNE and v == AUCUNE)}


def avec_aucune(options, libelle="Aucune"):
    """Options d'une liste facultative précédées de « Aucune » (valeur `AUCUNE`). Pur."""
    return [(AUCUNE, libelle)] + list(options)


# ============================================================
# ORIENTATION
# ============================================================

def orientation_vers_degres(code):
    """`SO` -> 225 ; un nombre en texte (`117`) reste ce nombre ; inconnu -> None."""
    for c, deg, _nom in ORIENTATIONS:
        if c == code:
            return deg
    try:
        return float(code) if str(code).replace(".", "", 1).isdigit() else None
    except (TypeError, ValueError):
        return None


def degres_vers_orientation(deg):
    """Degrés -> code de la liste si exact (360 = N), sinon le nombre en texte (valeur conservée telle quelle)."""
    if not isinstance(deg, (int, float)) or isinstance(deg, bool):
        return None
    d = 0 if deg == 360 else deg
    for c, v, _nom in ORIENTATIONS:
        if v == d:
            return c
    return str(int(deg)) if float(deg).is_integer() else str(deg)


def options_orientation(actuel=None):
    """Options de la liste d'orientation ; une valeur existante hors liste (ou plusieurs, si `actuel` est une liste)
    est ajoutée pour ne pas être perdue."""
    res = []
    for c, deg, nom in ORIENTATIONS:
        res.append((c, "%s (%d°)" % (nom, deg)))
    connus = [c for c, _d, _n in ORIENTATIONS]
    for valeur in (actuel if isinstance(actuel, (list, tuple)) else [actuel]):
        if valeur is not None and valeur not in connus:
            connus.append(valeur)
            res.append((valeur, "%s° (valeur actuelle)" % valeur))
    return res


# ============================================================
# PROPOSITIONS DE DÉPART
# ============================================================

def seule(liste):
    """Le seul élément d'une liste, sinon None (on ne devine pas entre plusieurs)."""
    return liste[0] if len(liste) == 1 else None


def suggerer_meteo(meteo, avec_nuages=(), recommandees=()):
    """(prévisions, nébulosité) suggérés parmi les entités météo, sans jamais juger sur le nom  : les
    prévisions viennent de la première entité de la plateforme recommandée (`recommandees`, prévisions à l'heure) si
    elle existe, sinon de la première entité trouvée ; la même entité sert de source de nébulosité si elle fournit la
    couverture nuageuse (`avec_nuages`), sinon la nébulosité reste vide. Simples suggestions modifiables."""
    if not meteo:
        return None, None
    previsions = meteo[0]
    for e in recommandees or ():
        if e in meteo:
            previsions = e
            break
    nebulosite = previsions if previsions in (avec_nuages or ()) else None
    return previsions, nebulosite


def services_notification(services):
    """Services `notify.xxx` présents (hors envoi générique) pour la liste de choix."""
    res = []
    for bloc in services or []:
        if bloc.get("domain") == "notify":
            for nom in sorted((bloc.get("services") or {}).keys()):
                if nom not in ("send_message", "persistent_notification"):
                    res.append("notify." + nom)
    return res


def moteur_pyscript_recent(existe, age_s):
    """Vrai si un moteur pyscript du chauffage existe et a publié depuis moins d'une heure."""
    return bool(existe) and age_s is not None and age_s < SEUIL_PYSCRIPT_RECENT_S


def etat_reel(etat, mode=None):
    """Vrai si l'état publié par l'autre moteur (« reel », sans tenir compte de la casse) ou son attribut `mode`
    (« REEL ») dit qu'il pilote pour de vrai ; « simulation », vide ou inconnu : faux."""
    for valeur in (etat, mode):
        if str(valeur or "").strip().lower() == "reel":
            return True
    return False


def moteur_pyscript_reel(existe, age_s, etat=None, mode=None):
    """Vrai si l'autre moteur a publié depuis moins d'une heure ET pilote pour de vrai (pas en simulation)."""
    return moteur_pyscript_recent(existe, age_s) and etat_reel(etat, mode)


def valeurs_initiales(prop):
    """Valeurs proposées par l'assistant, tirées de `decouverte.proposer`."""
    previsions, nebulosite = suggerer_meteo(prop.get("meteo") or [], prop.get("meteo_nuages") or [],
                                            prop.get("meteo_france") or [])
    humidite = False
    for p in prop.get("pieces") or []:
        if p.get("humidite"):
            humidite = True
    # Plusieurs interrupteurs : le seul dont le nom parle de la chaudière est proposé, la personne le confirme.
    relais = seule(prop.get("relais") or []) or seule(prop.get("relais_chaudiere") or [])
    return {"relais": relais, "marche": seule(prop.get("marches") or []),
            "calendrier": seule(prop.get("calendriers") or []), "previsions": previsions, "nebulosite": nebulosite,
            "humidite": humidite, "volets": bool(prop.get("volets"))}


def proposition_vide():
    return {"pieces": [], "incompletes": [], "relais": [], "marches": [], "meteo": [], "meteo_nuages": [], "meteo_france": [],
            "calendriers": [], "volets": [], "notifications": [], "zone_home": False, "ecartes_tetes": []}


def incompletes_texte(prop):
    """Bloc « Pièces de Home Assistant non proposées » de l'écran « Pièces trouvées » ; vide s'il n'y en a pas."""
    lignes = [i["libelle"] for i in prop.get("incompletes") or []]
    if not lignes:
        return ""
    return "\n\nPièces de Home Assistant non proposées :\n" + "\n".join(lignes)


# ============================================================
# DESCRIPTIONS DE FORMULAIRES
# ============================================================

def f_bienvenue(pyscript_present):
    return [champ("observation", "booleen", valeur=True)]


# Consignes de sécurité (écran « securite » de l'assistant) : case obligatoire, date d'acceptation gardée dans les
# données de l'entrée (jamais redemandée à une reconfiguration).
CHAMP_SECURITE = "securite_lue"
CLE_SECURITE_ACCEPTEE = "securite_acceptee_le"


def f_securite():
    """Écran « Sécurité » : une seule case, à cocher pour continuer."""
    return [champ(CHAMP_SECURITE, "booleen", True, False)]


def f_besoins():
    """Écran « Ce que vous voulez » : le type de chauffage (AUCUNE préselection) et le pilotage des volets (décoché)."""
    return [champ("type_chauffage", "choix", True, None, options=TYPES_CHAUFFAGE),
            champ("volets_pilotes", "booleen", valeur=False)]


def f_prerequis():
    """Écran « Ce qu'il vous faut » : aucun champ, le texte vient de `textes_info.prerequis`."""
    return []


def f_chaudiere(prop=None, valeurs=None, ieee=None, cles_pieces=None, piece_defaut=None):
    """Chaudière : relais ou chaudière seule ; minuterie de secours seulement si l'adresse ZHA est connue ; pièce de
    sécurité seulement quand les pièces existent (options), présélectionnée sur `piece_defaut` (pièce de vie) tant que la
    personne n'en a pas choisi une."""
    prop = prop or proposition_vide()
    relais, actuel = list(prop.get("relais") or []), (valeurs or {}).get("relais")
    if relais and actuel and actuel not in relais:
        relais.append(actuel)            # le relais déjà choisi reste toujours possible
    c = [champ("commande", "choix", True, "relais", options=COMMANDES),
         champ("relais", "entite", domaines=["switch"], inclure=relais or None),
         champ("marche", "entite", domaines=["binary_sensor"], classes=["running", "power", "heat"])]
    if cles_pieces:
        c.append(champ("piece_securite", "choix", valeur=piece_defaut or AUCUNE,
                       options=avec_aucune(cles_pieces, "Automatique (la pièce de vie, sinon la première pièce)")))
    if ieee:
        c.append(champ("minuterie", "booleen", valeur=False, section="minuterie_section"))
        c.append(champ("minuterie_minutes", "nombre", valeur=10, section="minuterie_section", min=6, max=109, pas=1,
                       unite="min"))
    return avec_valeurs(c, valeurs or {})


def f_tetes(valeurs=None, avec_decalage=True, apprendre=None):
    """Réglages communs des têtes : seules les valeurs proposées par la détection sont à vérifier ; le rôle et la
    confirmation (constat affiché dans le texte de l'écran) se modifient dans « Avancé ». Le décalage n'est proposé que
    si une tête a une entité de décalage. `apprendre` (vrai ou faux) ajoute la case « Apprendre le décalage des têtes » avec cette
    valeur proposée ; None : pas de case (assistant, ou aucune tête n'a d'entité de décalage)."""
    c = [champ("consigne_ouverture", "nombre", True, 30, min=15, max=40, pas=0.5, unite="°C"),
         champ("consigne_fermeture", "nombre", True, 5, min=5, max=20, pas=0.5, unite="°C")]
    if avec_decalage:
        c.append(champ("decalage", "nombre", min=-10, max=10, pas=0.5, unite="°C"))
    if apprendre is not None:
        c.append(champ("apprendre_decalage", "booleen", valeur=bool(apprendre)))
    c += [champ("role", "choix", True, "vanne", section="avance", options=ROLES),
          champ("confirmation", "choix", True, "hvac_action", section="avance", options=CONFIRMATIONS)]
    return avec_valeurs(c, valeurs or {})


def f_meteo(prop=None, valeurs=None):
    """Météo : prévisions, nébulosité, thermomètre extérieur (expliqué dans le texte de l'écran, avant les champs) et
    capteurs facultatifs repliés."""
    prop = prop or proposition_vide()
    c = [champ("previsions", "entite", True, domaines=["weather"]),
         champ("nebulosite", "entite", domaines=["weather"]),
         champ("sonde_exterieure", "entite", domaines=["sensor"], classes=["temperature"],
               exclure=prop.get("ecartes_tetes") or None),
         champ("nuages", "entite", section="avance", domaines=["sensor"]),
         champ("uv", "entite", section="avance", domaines=["sensor"])]
    return avec_valeurs(c, valeurs or {})


def f_calendrier(prop=None, valeurs=None):
    """Calendrier existant à lire (repli de l'assistant et réglage des options)."""
    return avec_valeurs([champ("calendrier", "entite", True, domaines=["calendar"])], valeurs or {})


def f_consignes(valeurs=None):
    c = []
    for nom in ("confort", "eco", "absent", "hors_gel"):
        c.append(champ(nom, "nombre", True, CONSIGNES_DEFAUT[nom], min=CONSIGNE_MIN, max=CONSIGNE_MAX, pas=0.5,
                       unite="°C"))
    return avec_valeurs(c, valeurs or {})


def f_options(services=None, valeurs=None, humidite_defaut=False, volets_defaut=False, electrique=False):
    """Options. `electrique` : pas de chaudière à gaz, donc pas de suivi du gaz."""
    c = [champ("humidite", "booleen", valeur=humidite_defaut),
         champ("volets", "booleen", valeur=volets_defaut),
         champ("essais", "booleen", valeur=True),
         champ("piles", "booleen", valeur=False)]
    if not electrique:
        c += [champ("gazpar", "entite", section="gaz_section", domaines=["sensor"], classes=["gas", "energy"]),
              champ("prix_kwh", "nombre", section="gaz_section", min=0.01, max=2, pas=0.001, unite="€/kWh"),
              champ("debut_journee_h", "nombre", section="gaz_section", valeur=chauffage_fiche.GAZ_DEBUT_JOURNEE_DEFAUT_H,
                    min=0, max=23, pas=1, unite="h")]
    c.append(champ("notifications", "choix", multiple=True, options=[(s, s.split(".", 1)[1]) for s in services or []]))
    return avec_valeurs(c, valeurs or {})


def f_pieces_trouvees(prop):
    opts = [(p["cle"], p["libelle"]) for p in prop.get("pieces") or []]
    return [champ("pieces", "choix", valeur=[o[0] for o in opts], multiple=True, options=opts)]


def f_choix_piece(prop, deja):
    """Pièces proposées pas encore ajoutées + saisie manuelle (ajout d'une pièce depuis la page de l'intégration)."""
    opts = []
    for p in prop.get("pieces") or []:
        if p["cle"] not in deja:
            opts.append((p["cle"], p["libelle"]))
    opts.append((CLE_AUTRE_PIECE, "Une autre pièce (je choisis moi-même)"))
    return [champ("choix", "choix", True, opts[0][0], options=opts)]


def f_constat():
    """Écran « Ce que l'intégration a trouvé » : aucun champ, le texte vient du constat."""
    return []


# Section des fenêtres dans la page d'une pièce : toujours dépliée (voir `schemas_flux.construire_schema`).
SECTION_FENETRES = "fenetres_section"


def f_piece(prop=None, valeurs=None, autres_pieces=None, zones=None, volets=None, electrique=False, unites=None):
    """Formulaire d'une pièce : un nom, puis la zone de Home Assistant OU les appareils (jamais une entité). Les
    surcharges par entités filtrées sont dans la section repliée « Avancé ».
    `autres_pieces` : [(clé, nom)] pour « ouverte sur » ; `zones` : [(code, nom)] ; `volets` : proposer le volet de
    chaque fenêtre (par défaut : des volets ont été détectés). Les fenêtres sont une liste dans cet écran .
    `electrique` : le champ des têtes est remplacé par les relais des radiateurs de la pièce. `unites` (pompe à chaleur) :
    unités possibles ; le champ des têtes est remplacé par les unités de la pièce."""
    prop = prop or proposition_vide()
    if volets is None:
        volets = bool(prop.get("volets"))
    c = [champ("nom", "texte", True),
         champ("zone_ha", "zone_ha"),
         champ("appareil_sonde", "appareil", domaine="sensor", classe="temperature"),
         champ("appareils_tetes", "appareil", domaine="climate", multiple=True)]
    if electrique:
        c = [champ("nom", "texte", True), champ("zone_ha", "zone_ha"),
             champ("appareil_sonde", "appareil", domaine="sensor", classe="temperature"),
             champ("relais", "entite", True, domaines=["switch"], multiple=True)]
    if unites is not None:               # une unité déjà choisie reste proposée, même si elle ne répond pas en ce moment
        electrique = True                # mêmes champs que l'électrique : ni têtes, ni petite pièce à regrouper
        possibles = list(dict.fromkeys(list(unites) + list((valeurs or {}).get("unites") or [])))
        c[-1] = champ("unites", "entite", True, domaines=["climate"], multiple=True, inclure=possibles or None)
        c.append(champ("contacts", "entite", domaines=["binary_sensor"], classes=["window", "door", "opening"], multiple=True))
    if zones:
        c.append(champ("zone", "choix", True, zones[0][0], options=zones))
    existantes = [w.get("orientation") for w in (valeurs or {}).get("fenetres") or []]
    c.append(champ("fenetres", "fenetres", section=SECTION_FENETRES, volets=volets, options=options_orientation(existantes)))
    c += [champ("douche", "booleen", valeur=False, section="options_piece"),
          champ("occupation_nuit", "booleen", valeur=False, section="options_piece"),
          champ("chaudiere_seule_limitee", "booleen", valeur=False, section="options_piece")]
    if electrique:                       # pas de chaudière à ne pas allumer pour une petite pièce
        c = [x for x in c if x["nom"] != "chaudiere_seule_limitee"]
    if autres_pieces:
        c.append(champ("ouverte_sur", "choix", valeur=AUCUNE, section="options_piece",
                       options=avec_aucune(autres_pieces, "Aucune (pièce indépendante)")))
        c.append(champ("tolerance_ouverte", "nombre", valeur=chauffage_fiche.TOLERANCE_OUVERTE_DEFAUT,
                       section="options_piece", min=0, max=5, pas=0.5, unite="°C"))
    c += [champ("sonde", "entite", section="avance_piece", domaines=["sensor"], classes=["temperature"],
                exclure=prop.get("ecartes_tetes") or None)]
    if not electrique:
        c.append(champ("tetes", "entite", section="avance_piece", domaines=["climate"], multiple=True))
    c.append(champ("humidite", "entite", section="avance_piece", domaines=["sensor"], classes=["humidity"]))
    return avec_valeurs(c, valeurs or {})


def f_tete(role_consigne, valeurs=None, options_choix=None, entites_appareil=None):
    """Détail d'une tête (reconfiguration) : le nom, puis « Avancé » : entités de l'appareil (sélecteurs filtrés sur
    l'appareil) ; les deux options du choix de sonde sont des listes lues sur l'appareil, jamais du texte libre."""
    valeurs = valeurs or {}
    inclure = list(entites_appareil) if entites_appareil else None
    c = [champ("nom", "texte", True)]
    if role_consigne:
        c += [champ("sonde_deportee", "entite", section="avance", domaines=["number"], inclure=inclure),
              champ("sonde_deportee_choix", "entite", section="avance", domaines=["switch", "select"], inclure=inclure)]
        options = list(options_choix or [])
        for k in ("choix_externe", "choix_interne"):
            if valeurs.get(k) and valeurs[k] not in options:
                options.append(valeurs[k])
        if options:
            liste = [(o, o) for o in options]
            liste = avec_aucune(liste, "Aucun")
            c += [champ("choix_externe", "choix", valeur=AUCUNE, section="avance", options=liste),
                  champ("choix_interne", "choix", valeur=AUCUNE, section="avance", options=liste)]
    c.append(champ("decalage_entite", "entite", section="avance", domaines=["number"], inclure=inclure))
    return avec_valeurs(c, valeurs)


def f_pac_groupes(plusieurs=False):
    """Pompe à chaleur : les unités dépendent-elles de plusieurs groupes extérieurs ? (un seul par défaut)"""
    return [champ("plusieurs_groupes", "booleen", valeur=bool(plusieurs))]


def f_pac_regroupement(unites, groupes=None):
    """Pompe à chaleur : unités branchées sur le 2e groupe extérieur et les suivants ; les autres sont sur le premier.
    `unites` : [(entité, nom d'usage)] ; `groupes` : {"2": [entités]}."""
    connues = [u for u, _n in unites]
    return [champ("groupe_" + g, "choix", g == "2", [u for u in (groupes or {}).get(g) or [] if u in connues], multiple=True,
                  options=list(unites)) for g in pac.GROUPES_CHOIX]


def texte_trouve(electrique, unites=False):
    """Phrase de l'écran d'une pièce : ce que l'intégration retrouve seule."""
    if unites:
        return "son thermomètre est trouvé automatiquement. Vérifiez les unités de la pièce."
    if electrique:
        return "son thermomètre est trouvé automatiquement. Indiquez les relais de ses radiateurs."
    return "son thermomètre et ses têtes sont trouvés automatiquement."


def f_zones_choix():
    return [champ("mode", "choix", True, "toutes", options=MODES_ZONES)]


def f_zone(valeurs=None, pieces=None, code_suggere=""):
    """Zone : nom, code du calendrier (suggéré), pièces à cocher (`pieces` : [(clé, nom)] disponibles)."""
    pieces = pieces or []
    c = [champ("nom", "texte", True), champ("code", "texte", False, valeur=code_suggere or None),
         champ("pieces", "choix", True, valeur=[p[0] for p in pieces], multiple=True, options=pieces)]
    return avec_valeurs(c, valeurs or {})


def f_zone_nom(pieces, valeurs=None):
    """Assistant, 1re moitié d'une zone : son nom et ses pièces (`pieces` : [(clé, nom)] restantes)."""
    c = [champ("nom", "texte", True),
         champ("pieces", "choix", True, valeur=[p[0] for p in pieces], multiple=True, options=pieces)]
    return avec_valeurs(c, valeurs or {})


def f_zone_code(code_suggere=""):
    """Assistant, 2e moitié d'une zone : son repère calendrier, proposé d'après le nom et toujours modifiable."""
    return [champ("code", "texte", True, valeur=code_suggere or None)]


def f_avance(valeurs=None, emetteur="plancher"):
    """Réglages avancés : un champ par constante connue ; vide = valeur de l'émetteur."""
    base = chauffage_fiche.CONSTANTES_RADIATEURS if emetteur == "radiateurs" else chauffage_fiche.CONSTANTES_PLANCHER
    c = []
    for nom in chauffage_fiche.CONSTANTES_PLANCHER:
        if nom in chauffage_fiche.GRILLES:
            c.append(champ(nom, "texte", defaut=texte_grille(base[nom])))
        else:
            c.append(champ(nom, "nombre", defaut=base[nom], mode_libre=True))
    res = []
    for x in c:
        v = (valeurs or {}).get(x["nom"])
        x["valeur"] = texte_grille(v) if isinstance(v, list) else v
        res.append(x)
    return res


def f_mode(actif):
    return [champ("actif", "booleen", valeur=bool(actif))]


def f_import():
    return [champ("fichier", "fichier", True)]


def f_confirmer():
    return [champ("confirmer", "booleen", valeur=False)]


# ------------------------------------------------------------ têtes rangées dans une zone de HA sans thermomètre

def zones_sans_thermometre(prop):
    """Zones de Home Assistant qui ont des têtes mais aucun thermomètre (`decouverte.proposer`, clé `incompletes`)."""
    return [i for i in (prop or {}).get("incompletes") or [] if i.get("manque") == "thermometre" and i.get("tetes")]


def question_tetes_sans_thermometre(zone):
    """Question de l'écran de rattachement : « Séjour : 1 tête sans thermomètre. À quelle pièce appartient-elle ? »."""
    n = len(zone["tetes"])
    if n == 1:
        return "%s : 1 tête sans thermomètre. À quelle pièce appartient-elle ?" % zone["zone_ha"]
    return "%s : %d têtes sans thermomètre. À quelle pièce appartiennent-elles ?" % (zone["zone_ha"], n)


def noms_tetes_zone(zone):
    """Noms d'usage des têtes de la zone (jamais un identifiant d'entité)."""
    return ", ".join([t.get("nom") or "tête" for t in zone["tetes"]])


def f_tete_sans_thermometre(pieces):
    """Choix de la pièce (`pieces` : [(clé, nom)]) ou « Ignorer » ; aucune préselection (une tête mal rangée fausserait la pièce)."""
    options = list(pieces) + [(CLE_IGNORER, "Ignorer : ne pas rattacher cette tête")]
    return [champ("piece", "choix", True, None, options=options)]


def pieces_avec_tetes_rattachees(base, zones, rattaches):
    """Copie des pièces proposées `base` où les têtes des zones rattachées sont ajoutées à la pièce choisie.
    `zones` : zones sans thermomètre ; `rattaches` : {indice de zone: clé de pièce ou CLE_IGNORER}. Une tête déjà
    présente n'est jamais ajoutée deux fois ; `base` n'est pas modifiée."""
    res = copy.deepcopy(base)
    for i, cle in rattaches.items():
        if cle == CLE_IGNORER or i >= len(zones):
            continue
        for p in res:
            if p["cle"] == cle:
                deja = [t["entite"] for t in p.get("tetes") or []]
                for t in zones[i]["tetes"]:
                    if t["entite"] not in deja:
                        p.setdefault("tetes", []).append(copy.deepcopy(t))
                        deja.append(t["entite"])
    return res


# ------------------------------------------------------------ mémoire d'une installation précédente

MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
           "décembre"]
PHRASE_REPRISE_PYSCRIPT = (("Vous pourrez aussi reprendre la mémoire de votre ancien système de chauffage après l'installation (Configurer, "
                            "Mémoire apprise)."))


def date_lisible(instant):
    """Jour, mois en lettres, année et heure d'un `datetime` déjà à l'heure locale ; « inconnue » si None."""
    if instant is None:
        return "inconnue"
    return "%d %s %d à %d h %02d" % (instant.day, MOIS_FR[instant.month - 1], instant.year, instant.hour, instant.minute)


def f_memoire_trouvee():
    """Reprendre la mémoire trouvée (choix sans risque, proposé d'office) ou repartir de zéro (archivée)."""
    return [champ("choix", "choix", True, CHOIX_MEMOIRE_REPRENDRE,
                  options=[(CHOIX_MEMOIRE_REPRENDRE, "La reprendre"),
                           (CHOIX_MEMOIRE_ZERO, "Repartir de zéro (elle est gardée en archive)")])]


def texte_pieces_memoire(cles):
    """Pièces de la mémoire en clair (« sejour, chambre_2 » -> « sejour, chambre 2 ») ; « aucune » si la liste est vide."""
    return ", ".join([c.replace("_", " ") for c in cles]) if cles else "aucune"


# ------------------------------------------------------------ « ouverte sur » : une seule pièce suit l'autre

def pieces_qui_suivent(cle, pieces):
    """[(clé, nom)] des pièces qui suivent déjà la pièce `cle` (leur `ouverte_sur` est `cle`). `pieces` :
    {clé: {"nom", "ouverte_sur"}} des pièces connues. Elles n'ont pas à être proposées dans « ouverte_sur » de `cle`
    (un seul sens est possible). Pur."""
    res = []
    if cle is None:                      # pièce pas encore nommée : personne ne peut la suivre
        return res
    for autre, p in (pieces or {}).items():
        if autre != cle and (p or {}).get("ouverte_sur") == cle:
            res.append((autre, (p or {}).get("nom") or autre))
    return res


def texte_suivie_par(suivantes):
    """Ligne affichée sur la page d'une pièce suivie par d'autres (vide s'il n'y en a pas) : `suivantes` = [(clé, nom)]. Pur."""
    noms = ["« %s »" % nom for _cle, nom in suivantes]
    if not noms:
        return ""
    if len(noms) == 1:
        return "\n\n%s suit cette pièce : rien à régler ici." % noms[0]
    return "\n\n%s et %s suivent cette pièce : rien à régler ici." % (", ".join(noms[:-1]), noms[-1])


def texte_fenetres_enregistrees(nombre):
    """Nombre de fenêtres déjà enregistrées pour la description d'une pièce (vide s'il n'y en a aucune). Pur."""
    if not nombre:
        return ""
    return "\n\n%d fenêtre%s enregistrée%s." % (nombre, "s" if nombre > 1 else "", "s" if nombre > 1 else "")


def erreur_suivi_reciproque(cle, ouverte_sur, pieces):
    """{"ouverte_sur": phrase} si la pièce voisine choisie suit déjà la pièce `cle` (A suit B et B suit A), sinon {}.
    `pieces` : {clé: {"nom", "ouverte_sur"}} des autres pièces déjà connues."""
    if not ouverte_sur or ouverte_sur == cle:
        return {}
    autre = (pieces or {}).get(ouverte_sur) or {}
    if autre.get("ouverte_sur") == cle:
        nom = autre.get("nom") or ouverte_sur
        return {"ouverte_sur": "La pièce « %s » suit déjà cette pièce : une seule des deux peut suivre l'autre." % nom}
    return {}


def texte_grille(liste):
    return ", ".join([str(x) for x in liste])


def lire_grille(texte):
    """« 0.3, 0.45 » -> [0.3, 0.45] ; None si le texte n'est pas une liste de nombres."""
    morceaux = [m.strip() for m in str(texte).replace(";", ",").split(",") if m.strip() != ""]
    res = []
    for m in morceaux:
        try:
            res.append(float(m))
        except ValueError:
            return None
    return res if res else None


# ============================================================
# FORMULAIRE -> SECTIONS DE LA FICHE
# ============================================================

def section_chaudiere(saisie, actuelle=None, ieee=None):
    s = nettoyer(saisie)
    sec = {}
    if s.get("commande") == "aucune":
        sec["commande"] = "aucune"
        if s.get("marche"):
            sec["marche"] = s["marche"]
    elif s.get("relais"):
        sec["relais"] = s["relais"]
    if s.get("piece_securite"):
        sec["piece_securite"] = s["piece_securite"]
    elif aplatir(saisie).get("piece_securite") == AUCUNE:
        pass                                   # « Aucune » choisie : la première pièce sert de référence
    elif actuelle and actuelle.get("piece_securite"):
        sec["piece_securite"] = actuelle["piece_securite"]
    if s.get("minuterie"):
        sec["minuterie_interne"] = {"actif": True, "minutes": s.get("minuterie_minutes", 10), "ieee": ieee}
    elif actuelle and (actuelle.get("minuterie_interne") or {}).get("ieee") and ieee is None:
        sec["minuterie_interne"] = copy.deepcopy(actuelle["minuterie_interne"])
    return sec


def saisie_chaudiere(sec):
    """Valeurs proposées d'un formulaire « chaudière » depuis une section de fiche."""
    sec = sec or {}
    mini = sec.get("minuterie_interne") or {}
    return {"commande": sec.get("commande", "relais"), "relais": sec.get("relais"), "marche": sec.get("marche"),
            "piece_securite": sec.get("piece_securite"), "minuterie": bool(mini.get("actif")),
            "minuterie_minutes": mini.get("minutes")}


def section_tetes(saisie):
    s = nettoyer(saisie)
    sec = {"role": s.get("role", "vanne"), "consigne_ouverture": s.get("consigne_ouverture", 30),
           "consigne_fermeture": s.get("consigne_fermeture", 5), "confirmation": s.get("confirmation", "hvac_action")}
    if "decalage" in s:
        sec["decalage"] = s["decalage"]
    return sec


def sections_meteo(saisie, options=None):
    """(météo, extérieur) : sections de fiche depuis le formulaire « météo »."""
    s = nettoyer(saisie)
    options = options or {}
    meteo = {}
    for cle in ("previsions", "nebulosite", "nuages", "uv"):
        if s.get(cle):
            meteo[cle] = s[cle]
    ext = {}
    ancien = options.get("exterieur") or {}
    if s.get("sonde_exterieure"):
        ext["sonde"] = s["sonde_exterieure"]
        if ancien.get("sonde") == s["sonde_exterieure"]:
            for k in ("batterie", "rssi", "lqi"):
                if ancien.get(k):
                    ext[k] = ancien[k]
    return meteo, ext


def section_calendrier(saisie, options=None):
    """Section `calendrier` de la fiche avec l'entité choisie ; les zones et les clés étrangères sont gardées."""
    s = nettoyer(saisie)
    cal = dict((options or {}).get("calendrier") or {})
    cal.pop("entite", None)
    return dict({"entite": s.get("calendrier")}, **cal) if s.get("calendrier") else cal


def saisie_meteo(options):
    o = options or {}
    m = o.get("meteo") or {}
    return {"previsions": m.get("previsions"), "nebulosite": m.get("nebulosite"), "nuages": m.get("nuages"),
            "uv": m.get("uv"), "sonde_exterieure": (o.get("exterieur") or {}).get("sonde")}


def saisie_calendrier(options):
    return {"calendrier": ((options or {}).get("calendrier") or {}).get("entite")}


def sections_options(saisie, actuelles=None):
    """(options, notifications) de la fiche depuis le formulaire « options »."""
    s = nettoyer(saisie)
    opt = dict(actuelles or {})
    for k in ("humidite", "volets", "essais", "piles"):
        opt[k] = bool(aplatir(saisie).get(k, False))
    opt.pop("gaz", None)
    if s.get("gazpar"):
        gaz = {"gazpar": s["gazpar"], "debut_journee_h": s.get("debut_journee_h", chauffage_fiche.GAZ_DEBUT_JOURNEE_DEFAUT_H)}
        if "prix_kwh" in s:
            gaz["prix_kwh"] = s["prix_kwh"]
        opt["gaz"] = gaz
    elif s.get("prix_kwh") is not None:
        opt["gaz"] = {"prix_kwh": s["prix_kwh"]}        # capteur manquant : la fiche le signale sur le bon champ
    return opt, {"services": list(s.get("notifications") or [])}


def saisie_options(options, notifications):
    o = options or {}
    g = o.get("gaz") or {}
    return {"humidite": o.get("humidite"), "volets": o.get("volets"), "essais": o.get("essais"),
            "piles": o.get("piles"), "gazpar": g.get("gazpar"), "prix_kwh": g.get("prix_kwh"),
            "debut_journee_h": g.get("debut_journee_h"),
            "notifications": list((notifications or {}).get("services") or [])}


def section_reglages(saisie):
    """(réglages, erreurs {champ: clé d'erreur}) ; une grille illisible est signalée sur son champ."""
    reg = {}
    erreurs = {}
    for nom, v in nettoyer(saisie).items():
        if nom in chauffage_fiche.GRILLES:
            g = lire_grille(v)
            if g is None:
                erreurs[nom] = "liste_invalide"
            else:
                reg[nom] = g
        else:
            reg[nom] = v
    return reg, erreurs


# ============================================================
# PIÈCES
# ============================================================

def role_effectif(piece, section_tetes_):
    return piece.get("role_tetes") or (section_tetes_ or {}).get("role") or "vanne"


def detail_tete(climate, nom, proposee=None, associees=None, existante=None):
    """Dictionnaire d'une tête : entités détectées (batterie, signal, décalage, sonde déportée) sans rien demander."""
    t = {"entite": climate}
    if nom:
        t["nom"] = nom
    if existante and existante.get("entite") == climate:
        for k, v in existante.items():
            if v is not None:
                t[k] = v
        return t
    sources = []
    if proposee:
        bloc = proposee.get("sonde_deportee") or {}
        sources.append({"sonde_deportee": bloc.get("valeur"), "sonde_deportee_choix": bloc.get("choix"),
                        "choix_externe": bloc.get("externe"), "choix_interne": bloc.get("interne"),
                        "batterie": proposee.get("batterie"), "rssi": proposee.get("rssi"),
                        "lqi": proposee.get("lqi"), "defaut": proposee.get("defaut")})
    if associees:
        sources.append({k: associees.get(k) for k in ("sonde_deportee", "sonde_deportee_choix", "choix_externe",
                                                      "choix_interne", "decalage_entite", "batterie", "rssi", "lqi",
                                                      "defaut")})
    for src in sources:
        for k, v in src.items():
            if v and k not in t:
                t[k] = v
    return t


def piece_depuis_saisie(saisie, role, cle=None, proposee=None, existante=None, associees=None):
    """Dictionnaire d'une pièce au format fiche (sans `calendrier`, ajouté par la zone), avec `cle`."""
    s = nettoyer(saisie)
    p = {"nom": s["nom"].strip() if s.get("nom") else None, "sonde": s.get("sonde")}
    ancienne = existante or {}
    garde = ancienne.get("sonde") == s.get("sonde")
    prop_sonde = proposee if proposee and proposee.get("sonde") == s.get("sonde") else None
    for k, kp in (("sonde_nom", "sonde_nom"), ("sonde_batterie", "sonde_batterie"), ("sonde_rssi", "sonde_rssi"),
                  ("sonde_lqi", "sonde_lqi")):
        v = ancienne.get(k) if garde else (prop_sonde or {}).get(kp)
        if v:
            p[k] = v
    if s.get("humidite"):
        p["humidite"] = s["humidite"]
    tetes = []
    anciennes = {}
    for t in ancienne.get("tetes") or []:
        anciennes[t.get("entite")] = t
    propo_tetes = {}
    for t in (proposee or {}).get("tetes") or []:
        propo_tetes[t["entite"]] = t
    for e in s.get("tetes") or []:
        nom_t = (anciennes.get(e) or {}).get("nom") or (propo_tetes.get(e) or {}).get("nom")
        tete = detail_tete(e, nom_t, propo_tetes.get(e), (associees or {}).get(e), anciennes.get(e))
        if role != "consigne":
            for k in ("sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne"):
                tete.pop(k, None)
        tetes.append(tete)
    p["tetes"] = tetes
    for k in ("douche", "occupation_nuit", "chaudiere_seule_limitee"):
        if s.get(k):
            p[k] = True
    if s.get("ouverte_sur"):
        p["ouverte_sur"] = s["ouverte_sur"]
        if s.get("tolerance_ouverte") is not None and s["tolerance_ouverte"] != chauffage_fiche.TOLERANCE_OUVERTE_DEFAUT:
            p["tolerance_ouverte"] = s["tolerance_ouverte"]
    for k in ("g_transmis", "role_tetes"):
        if ancienne.get(k) is not None:
            p[k] = copy.deepcopy(ancienne[k])
    # Les fenêtres viennent de la liste du formulaire ; une saisie sans fenêtre n'en laisse aucune.
    fenetres, _erreur = fenetres_depuis_saisie(s.get("fenetres"), ancienne.get("fenetres"))
    if fenetres:
        p["fenetres"] = fenetres
    p["cle"] = cle
    return p


def saisie_piece(piece, zone=None, registres=None):
    """Valeurs proposées d'un formulaire de pièce depuis ses données : les appareils de la sonde et des têtes quand ils
    sont connus des registres, sinon (appareil inconnu) les entités dans « Avancé »."""
    entites_tetes = []
    for t in piece.get("tetes") or []:
        entites_tetes.append(t.get("entite"))
    res = {"nom": piece.get("nom"), "zone": zone, "douche": piece.get("douche"),
           "occupation_nuit": piece.get("occupation_nuit"),
           "chaudiere_seule_limitee": piece.get("chaudiere_seule_limitee"), "ouverte_sur": piece.get("ouverte_sur"),
           "tolerance_ouverte": piece.get("tolerance_ouverte"), "fenetres": saisie_fenetres(piece.get("fenetres"))}
    dev_sonde = capacites.appareil_de(piece.get("sonde"), registres) if registres and piece.get("sonde") else None
    if radiateurs_electriques.CLE_RELAIS in piece or pac.CLE_UNITES in piece:   # des relais ou des unités, jamais de têtes à choisir
        if pac.CLE_UNITES in piece:
            res["unites"] = pac.unites_de_piece(piece)
            if pac.contacts_de_piece(piece):
                res["contacts"] = pac.contacts_de_piece(piece)
        else:
            res["relais"] = radiateurs_electriques.relais_de_piece(piece)
        if dev_sonde:
            res["appareil_sonde"] = dev_sonde
            if piece.get("humidite"):
                res["humidite"] = piece["humidite"]
        else:
            res["sonde"] = piece.get("sonde")
            res["humidite"] = piece.get("humidite")
        return res
    devs = []
    for e in entites_tetes:
        d = capacites.appareil_de(e, registres) if registres else None
        if d:
            devs.append(d)
    if dev_sonde and len(devs) == len(entites_tetes):
        res["appareil_sonde"] = dev_sonde
        res["appareils_tetes"] = devs
        if piece.get("humidite"):
            res["humidite"] = piece["humidite"]
    else:
        res["sonde"] = piece.get("sonde")
        res["tetes"] = entites_tetes
        res["humidite"] = piece.get("humidite")
    return res


def saisie_piece_proposee(proposee):
    """Pièce proposée par la détection : sa zone de Home Assistant et ses appareils, aucune entité."""
    return {"nom": proposee.get("nom"), "zone_ha": proposee.get("zone_ha_id"),
            "appareil_sonde": proposee.get("appareil_sonde"),
            "appareils_tetes": [t["appareil"] for t in proposee.get("tetes") or [] if t.get("appareil")]}


def saisie_resolue(saisie, registres, historique=None, electrique=False):
    """(saisie plate avec `sonde`, `tetes`, `humidite` déduites, pièce détectée, erreurs {champ: clé}) : la zone ou les
    appareils choisis sont résolus en entités ; « Avancé » l'emporte sur les appareils, qui l'emportent sur la zone."""
    s = nettoyer(saisie)
    sur = {}
    for k in ("sonde", "tetes", "humidite"):
        if s.get(k):
            sur[k] = s[k]
    r = capacites.resoudre_piece(registres, s.get("zone_ha"), s.get("appareil_sonde"), s.get("appareils_tetes"), sur,
                                 historique)
    plat = dict(s)
    for k in ("sonde", "tetes", "humidite"):
        plat.pop(k, None)
    if r["sonde"]:
        plat["sonde"] = r["sonde"]
    if r["tetes"] and not electrique:
        plat["tetes"] = [t["entite"] for t in r["tetes"]]
    if r["humidite"]:
        plat["humidite"] = r["humidite"]
    erreurs = dict(r["erreurs"])
    if electrique:
        erreurs.pop("appareils_tetes", None)         # radiateurs électriques : aucune tête à trouver
    return plat, r, erreurs


def erreurs_relais(relais, pieces, cle):
    """Erreur du champ `relais` d'une pièce électrique : aucun relais, ou un relais déjà utilisé par une autre pièce
    (`pieces` : {clé: données de pièce}). {champ: clé de traduction}."""
    if not relais:
        return {"relais": "relais_manquants"}
    if radiateurs_electriques.relais_pris_ailleurs(relais, pieces, cle):
        return {"relais": "relais_deja_utilise"}
    return {}


OPTIONS_AVEC_HUMIDITE = ("douche", "occupation_nuit")


def erreurs_humidite(plat, option_active=True):
    """Douche ou nuit cochée sans capteur d'humidité, ou alors que l'option « Humidité » est éteinte : {case: clé de traduction}."""
    cle = "humidite_manquante" if not plat.get("humidite") else None if option_active else "humidite_eteinte"
    return {k: cle for k in OPTIONS_AVEC_HUMIDITE if plat.get(k)} if cle else {}


def erreur_option_humidite(options, pieces):
    """Option « Humidité » décochée alors qu'une pièce en a besoin : {champ: clé de traduction}. `pieces` : données des pièces."""
    if options.get("humidite") or not any(p.get(k) for p in pieces for k in OPTIONS_AVEC_HUMIDITE):
        return {}
    return {"humidite": "humidite_necessaire"}


def erreurs_unites(unites, pieces, cle, registres):
    """Erreur du champ `unites` d'une pièce : aucune unité, une unité d'une autre pièce, ou un appareil qui ne sait pas chauffer. Le
    choix de la personne est respecté : une unité qui n'annonce que l'arrêt et le chauffage convient, comme un appareil dont Home
    Assistant ne connaît pas les modes en ce moment."""
    if not unites:
        return {"unites": "unites_manquantes"}
    if pac.unites_prises_ailleurs(unites, pieces, cle):
        return {"unites": "unite_deja_utilisee"}
    attributs = {e["entity_id"]: e.get("attributes") or {} for e in (registres or {}).get("etats") or []}
    if any(attributs.get(u, {}).get("hvac_modes") and not pac.sait_chauffer(attributs[u]) for u in unites):
        return {"unites": "unite_sans_chauffage"}
    return {}


def erreurs_vers_appareils(erreurs):
    """Erreurs de la fiche rattachées à `sonde`, `tetes`, `humidite` (dans « Avancé ») -> champs visibles du formulaire."""
    res = {}
    for champ_, message in (erreurs or {}).items():
        if champ_ in ("sonde", "humidite"):
            res.setdefault("appareil_sonde", message)
        elif champ_ == "tetes":
            res["appareils_tetes"] = message
        else:
            res[champ_] = message
    return res


# ------------------------------------------------------------ constat de la détection

def reglages_proposes(emetteur, pieces, registres):
    """Réglages proposés par la détection pour des pièces proposées (`decouverte.proposer`) : réglages communs, rôle par
    pièce (seulement ceux qui diffèrent). `{"commun", "role_tetes"}`."""
    par_piece = {}
    for p in pieces or []:
        liste = []
        for t in p.get("tetes") or []:
            cap = capacites.tete(t.get("appareil"), registres) if t.get("appareil") else None
            if cap:
                liste.append(cap)
        par_piece[p["cle"]] = liste
    return capacites.proposer_pour_pieces(emetteur, par_piece)


def valeurs_tetes(commun):
    """Valeurs proposées de l'écran « Têtes » depuis les réglages communs détectés."""
    return {"role": commun["role"], "confirmation": commun["confirmation"],
            "consigne_ouverture": commun["consigne_ouverture"], "consigne_fermeture": commun["consigne_fermeture"]}


def constat_tetes(commun):
    """Constat affiché sur l'écran « Têtes » (une phrase)."""
    role = "la tête reçoit une température cible" if commun["role"] == "consigne" else "la tête s'ouvre ou se ferme"
    conf = ("les têtes indiquent si elles chauffent" if commun["confirmation"] == "hvac_action"
            else "les têtes ne disent pas si elles chauffent (sécurité réduite)")
    return "Trouvé : %s ; %s." % (role, conf)


def role_piece(reglages, cle, role_choisi):
    """Rôle d'une pièce : celui que la détection lui propose, tant que la personne n'a pas changé le rôle commun proposé."""
    if reglages and role_choisi == reglages["commun"]["role"] and cle in reglages["role_tetes"]:
        return reglages["role_tetes"][cle]
    return role_choisi


def constat_pieces(registres, entrees, emetteur, historique=None):
    """Texte de l'écran « Ce que l'intégration a trouvé ». `entrees` : [(nom, saisie de formulaire de pièce)]."""
    resolues = []
    par_piece = {}
    for nom, saisie in entrees:
        _plat, r, _err = saisie_resolue(saisie, registres, historique)
        resolues.append((nom, r))
        par_piece[nom] = r["details"]
    roles = capacites.proposer_pour_pieces(emetteur, par_piece)
    resumes = []
    for nom, r in resolues:
        lignes = capacites.bilan_piece(nom, r["thermometre"], r["details"])
        role = None
        if r["details"]:
            role = capacites.proposer_reglages(emetteur, r["details"])["role"]
            if roles["commun"]["confirmation"] != "hvac_action":
                role = "vanne"
        resumes.append(capacites.resume_piece(nom, lignes, r["thermometre"], r["details"], role))
    return capacites.texte_constat(resumes)


# Dimensions d'une fenêtre saisies en cm ; la fiche ne garde que la surface (m²) = largeur × hauteur / 10000.
FENETRE_COTE_MIN_CM = 10
FENETRE_COTE_MAX_CM = 1000


def surface_fenetre(largeur_cm, hauteur_cm):
    """Surface en m² (arrondie au centième) d'une fenêtre de `largeur_cm` × `hauteur_cm`."""
    return round(float(largeur_cm) * float(hauteur_cm) / 10000.0, 2)


def dimensions_carrees(surface):
    """(largeur, hauteur) en cm d'une fenêtre carrée de `surface` m² : sert à reproposer une fenêtre connue seulement par
    sa surface (fiches antérieures) ; la fiche ne stocke pas les dimensions."""
    cote = int(round(100.0 * math.sqrt(float(surface))))
    return cote, cote


def _nombre_cm(v):
    try:
        return float(v) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def fenetres_depuis_saisie(liste, existantes=None):
    """(fenêtres au format fiche, erreur) depuis la liste du formulaire [{orientation, largeur, hauteur, volet}].

    Une fenêtre déjà connue (même orientation et même volet) garde sa transmission « volet fermé » ; si ses dimensions
    sont celles de la fenêtre carrée reproposée, sa surface exacte est conservée (aucune dérive de l'arrondi).
    `erreur` : None, ou la clé d'erreur du champ `fenetres`."""
    res = []
    libres = list(existantes or [])
    for w in liste or []:
        if not isinstance(w, dict):
            return [], "fenetre_invalide"
        largeur = _nombre_cm(w.get("largeur"))
        hauteur = _nombre_cm(w.get("hauteur"))
        deg = orientation_vers_degres(w.get("orientation"))
        if deg is None or deg > 360 or largeur is None or hauteur is None or largeur < FENETRE_COTE_MIN_CM \
                or hauteur < FENETRE_COTE_MIN_CM or largeur > FENETRE_COTE_MAX_CM or hauteur > FENETRE_COTE_MAX_CM:
            return [], "fenetre_invalide"
        volet = w.get("volet") or None
        ancienne = None
        for e in libres:
            if e.get("orientation") == deg and (e.get("volet") or None) == volet:
                ancienne = e
                break
        if ancienne is not None:
            libres.remove(ancienne)
        surface = surface_fenetre(largeur, hauteur)
        if ancienne is not None and isinstance(ancienne.get("surface"), (int, float)) \
                and (largeur, hauteur) == tuple(float(x) for x in dimensions_carrees(ancienne["surface"])):
            surface = ancienne["surface"]
        f = {"surface": surface, "orientation": deg}
        if volet:
            f["volet"] = volet
        if ancienne is not None and ancienne.get("transmission_volet_ferme") is not None:
            f["transmission_volet_ferme"] = ancienne["transmission_volet_ferme"]
        res.append(f)
    return res, None


def saisie_fenetres(fenetres):
    """Liste proposée au formulaire depuis les fenêtres de la fiche (dimensions : fenêtre carrée équivalente)."""
    res = []
    for w in fenetres or []:
        if not isinstance(w.get("surface"), (int, float)) or w["surface"] <= 0:
            continue
        largeur, hauteur = dimensions_carrees(w["surface"])
        x = {"orientation": degres_vers_orientation(w.get("orientation")), "largeur": largeur, "hauteur": hauteur}
        if w.get("volet"):
            x["volet"] = w["volet"]
        res.append(x)
    return res


def tete_depuis_saisie(saisie, existante, noms=None):
    """Tête modifiée par le formulaire ; `noms` : champs réellement affichés (les autres gardent leur valeur)."""
    t = copy.deepcopy(existante)
    s = nettoyer(saisie)
    for k in ("nom", "sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne", "decalage_entite"):
        if noms is not None and k not in noms:
            continue
        if k in s:
            t[k] = s[k]
        else:
            t.pop(k, None)
    return t


def saisie_tete(t):
    return {k: t.get(k) for k in ("nom", "sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne",
                                  "decalage_entite")}


# ============================================================
# ZONES
# ============================================================

CODE_ZONE_LONGUEUR_MIN = 2
CODE_ZONE_LONGUEUR_MAX = 4


def initiales_zone(nom, existants=()):
    """Repère calendrier d'une zone proposé d'après son nom  : les initiales des mots, en majuscules sans accent
    (« Zone jour » -> ZJ, « Étage nord » -> EN), 2 à 4 caractères ; un seul mot : ses 2 premières lettres. Si le code
    existe déjà dans `existants`, un chiffre est ajouté (ZJ2, ZJ3…). Vide si le nom n'a aucun caractère utilisable."""
    decompose = unicodedata.normalize("NFKD", str(nom or ""))
    sans_accent = "".join([c for c in decompose if not unicodedata.combining(c)])
    mots = []
    mot = ""
    for c in sans_accent:
        if c.isascii() and c.isalnum():
            mot += c
        elif mot:
            mots.append(mot)
            mot = ""
    if mot:
        mots.append(mot)
    if not mots:
        return ""
    if len(mots) == 1:
        base = mots[0][:CODE_ZONE_LONGUEUR_MIN]
    else:
        base = "".join([m[0] for m in mots])[:CODE_ZONE_LONGUEUR_MAX]
    base = base.upper()
    code = base
    n = 2
    while code in (existants or ()):
        code = "%s%d" % (base, n)
        n += 1
    return code


def zones_automatiques(mode, pieces):
    """Zones proposées : `pieces` = [(clé, nom)]. Codes uniques (initiales du nom), majuscules ASCII."""
    if mode == "toutes":
        return [{"nom": "Toute la maison", "code": CODE_ZONE_DEFAUT, "pieces": [c for c, _n in pieces]}]
    res = []
    codes = []
    for cle, nom in pieces:
        code = initiales_zone(nom, codes) or initiales_zone(cle, codes) or initiales_zone("zone", codes)
        codes.append(code)
        res.append({"nom": nom.capitalize(), "code": code, "pieces": [cle]})
    return res


def repartition_zone(zones, cle, code):
    """Déplace la pièce `cle` vers la zone `code` : liste de (code de zone, nouvelle liste de pièces) à enregistrer.
    `zones` : [{"code", "pieces"}]."""
    changes = []
    for z in zones:
        membres = list(z.get("pieces") or [])
        nouveau = list(membres)
        if z["code"] == code and cle not in nouveau:
            nouveau.append(cle)
        if z["code"] != code and cle in nouveau:
            nouveau.remove(cle)
        if nouveau != membres:
            changes.append((z["code"], nouveau))
    return changes


def pieces_deplacees(zones, code_actuel, choisies):
    """Pièces `choisies` qui sont aujourd'hui dans une autre zone que `code_actuel` : [(clé, code de la zone quittée)].
    `zones` : [{"code", "pieces"}]. Une pièce n'est que dans une zone : l'ajouter ici la retire de l'autre."""
    res = []
    for z in zones:
        if z["code"] == code_actuel:
            continue
        for cle in z.get("pieces") or []:
            if cle in (choisies or []):
                res.append((cle, z["code"]))
    return res


def autres_zones_apres_deplacement(zones, code_actuel, choisies):
    """Nouvelle liste de pièces des autres zones une fois `choisies` rangées dans `code_actuel` :
    [(code, pièces)] limité aux zones qui changent."""
    changes = []
    for z in zones:
        if z["code"] == code_actuel:
            continue
        membres = list(z.get("pieces") or [])
        reste = [c for c in membres if c not in (choisies or [])]
        if reste != membres:
            changes.append((z["code"], reste))
    return changes


def code_zone_effectif(saisie, existants=()):
    """Code saisi, sinon les initiales du nom (« Pièces de vie » -> PDV, ou PDV2 si PDV existe) : rien à taper."""
    s = nettoyer(saisie)
    code = (s.get("code") or "").strip()
    return code if code else initiales_zone(s.get("nom"), existants)


def valider_zone(saisie, codes_existants, code_actuel=None):
    """Erreurs du formulaire de zone : {champ: clé d'erreur}."""
    s = nettoyer(saisie)
    err = {}
    code = code_zone_effectif(saisie, codes_existants)
    if not config_modele.code_zone_valide(code):
        err["code"] = "code_invalide"
    elif code in codes_existants and code != code_actuel:
        err["code"] = "code_en_double"
    if not s.get("pieces"):
        err["pieces"] = "zone_sans_piece"
    return err


# ============================================================
# BROUILLON DE L'ASSISTANT ET VALIDATION
# ============================================================

class Brouillon:
    """Réponses accumulées par l'assistant ; produit la fiche brute, la validation et l'entrée complète."""

    def __init__(self):
        self.mode = "observation"
        self.consignes = dict(CONSIGNES_DEFAUT)
        self.sections = {}          # emetteur, chaudiere, tetes, calendrier, meteo, exterieur, notifications, options
        self.pieces = {}            # clé -> dictionnaire de la pièce (sans calendrier)
        self.zones = []             # [{"nom", "code", "pieces"}]
        self.type_chauffage = None  # plancher | radiateurs | electrique | pac (écran « Ce que vous voulez »)

    def brut(self):
        b = {"version_fiche": chauffage_fiche.VERSION_FICHE}
        for k, v in self.sections.items():
            b[k] = copy.deepcopy(v)
        cal = b.setdefault("calendrier", {})
        cal["zones"] = [z["code"] for z in self.zones]
        pieces = {}
        for cle, p in self.pieces.items():
            d = copy.deepcopy(p)
            d.pop("cle", None)
            for hors_fiche in config_modele.CLES_HORS_FICHE:
                d.pop(hors_fiche, None)
            for z in self.zones:
                if cle in z["pieces"]:
                    d["calendrier"] = z["code"]
                    break
            pieces[cle] = d
        b["pieces"] = pieces
        return b

    def brut_provisoire(self, piece=None, cles_prevues=()):
        """Fiche complète pour valider UNE étape : sections non encore saisies remplacées par des valeurs fictives,
        pièces prévues remplacées par des pièces fictives. Seules les erreurs de l'étape testée sont utilisées."""
        b = self.brut()
        defauts = {"emetteur": "plancher", "chaudiere": {"relais": "switch.provisoire"},
                   "calendrier": {"entite": "calendar.provisoire"}, "meteo": {"previsions": "weather.provisoire"}}
        for k, v in defauts.items():
            if k not in self.sections or (k == "calendrier" and not self.sections[k].get("entite")):
                if k == "calendrier":
                    b["calendrier"]["entite"] = v["entite"]
                else:
                    b[k] = copy.deepcopy(v)
        zone = b["calendrier"]["zones"][0] if b["calendrier"]["zones"] else "Z1"
        b["calendrier"]["zones"] = b["calendrier"]["zones"] or ["Z1"]
        if piece is not None:
            d = copy.deepcopy(piece)
            cle = d.pop("cle")
            for hors_fiche in config_modele.CLES_HORS_FICHE:
                d.pop(hors_fiche, None)
            d.setdefault("calendrier", zone)
            b["pieces"][cle] = d
        for cle in cles_prevues:
            if cle not in b["pieces"]:
                b["pieces"][cle] = {"nom": cle, "calendrier": zone, "sonde": "sensor.provisoire_" + cle,
                                    "tetes": [{"entite": "climate.provisoire_" + cle}]}
        for cle, p in b["pieces"].items():
            p.setdefault("calendrier", zone)
        opt = b.setdefault("options", {})
        if piece is not None and piece.get("humidite"):
            opt["humidite"] = True
        return b

    def valider(self):
        return chauffage_fiche.charger(self.brut())

    def entree(self):
        """(data, options, sous_entrees) de l'entrée complète, avec mode, consignes et noms de zones saisis."""
        data, options, sous = config_modele.fiche_vers_entree(self.brut())
        options["mode"] = self.mode
        options["consignes"] = dict(self.consignes)
        if self.type_chauffage:
            options[radiateurs_electriques.CLE_TYPE] = self.type_chauffage
        noms = {}
        for z in self.zones:
            noms[z["code"]] = z["nom"]
        for s in sous:
            if s["subentry_type"] == config_modele.TYPE_ZONE and s["unique_id"] in noms:
                s["title"] = noms[s["unique_id"]]
                s["data"]["nom"] = noms[s["unique_id"]]
            elif s["subentry_type"] == config_modele.TYPE_PIECE:      # relais ou unités : hors fiche, gardés dans la pièce
                for hors_fiche in config_modele.CLES_HORS_FICHE:
                    liste = (self.pieces.get(s["unique_id"]) or {}).get(hors_fiche)
                    if liste:
                        s["data"][hors_fiche] = list(liste)
        return data, options, sous


def erreurs_etape(brut, etape, piece=None):
    """Erreurs de validation d'une fiche rattachées aux champs de l'étape : {champ: message}."""
    fiche, erreurs = chauffage_fiche.charger(brut)
    return config_modele.champs_de_etape(config_modele.erreurs_par_champ(erreurs), etape, piece)


def erreurs_fenetres(brut, piece):
    """Erreurs de la fiche sur les fenêtres de `piece`, rattachées au champ `fenetres` de l'écran de la pièce."""
    err = erreurs_etape(brut, "fenetre", piece)
    return {"fenetres": list(err.values())[0]} if err else {}


def erreurs_base(brut):
    """Phrases d'erreur de la fiche qui ne se rattachent à aucun champ (affichées en erreur générale)."""
    _f, erreurs = chauffage_fiche.charger(brut)
    return [e["message"] for e in config_modele.erreurs_par_champ(erreurs) if e["etape"] == "base"]


def sous_entrees_liste(sous_entrees):
    """Sous-entrées d'une entrée HA (mapping) -> liste de dictionnaires copiés (modifiables)."""
    res = []
    for s in (sous_entrees.values() if isinstance(sous_entrees, dict) else sous_entrees):
        res.append({"subentry_type": config_modele._champ(s, "subentry_type"), "title": config_modele._champ(s, "title"),
                    "unique_id": config_modele._champ(s, "unique_id"), "data": copy.deepcopy(config_modele._donnees(s))})
    return res


def brut_avec_piece(options, sous_entrees, piece, zone=None):
    """Fiche brute de l'entrée avec la pièce `piece` (clé dans `cle`) ajoutée ou remplacée, rangée dans la zone `zone`."""
    liste = sous_entrees_liste(sous_entrees)
    trouve = False
    for s in liste:
        if s["subentry_type"] == config_modele.TYPE_PIECE and s["data"].get("cle") == piece["cle"]:
            s["data"] = copy.deepcopy(piece)
            trouve = True
    if not trouve:
        liste.append({"subentry_type": config_modele.TYPE_PIECE, "title": piece.get("nom"), "unique_id": piece["cle"],
                      "data": copy.deepcopy(piece)})
    if zone is not None:
        for s in liste:
            if s["subentry_type"] == config_modele.TYPE_ZONE:
                membres = [c for c in s["data"].get("pieces") or [] if c != piece["cle"]]
                if s["data"].get("code") == zone:
                    membres.append(piece["cle"])
                s["data"]["pieces"] = membres
    return config_modele.entree_vers_fiche({}, options, liste)


def brut_avec_zone(options, sous_entrees, zone, code_actuel=None):
    """Fiche brute de l'entrée avec la zone `zone` ({nom, code, pieces}) ajoutée ou remplaçant `code_actuel` ; les
    pièces de la zone sont retirées des autres zones."""
    liste = sous_entrees_liste(sous_entrees)
    res = []
    for s in liste:
        if s["subentry_type"] == config_modele.TYPE_ZONE:
            if s["data"].get("code") == code_actuel:
                continue
            s["data"]["pieces"] = [c for c in s["data"].get("pieces") or [] if c not in zone["pieces"]]
        res.append(s)
    res.append({"subentry_type": config_modele.TYPE_ZONE, "title": zone["nom"], "unique_id": zone["code"],
                "data": copy.deepcopy(zone)})
    return config_modele.entree_vers_fiche({}, options, res)


def cle_piece_libre(nom, existantes):
    """Clé de pièce valide et inexistante à partir d'un nom."""
    from . import decouverte
    base = decouverte.slug(nom)
    cle = base
    n = 2
    while cle in existantes:
        suffixe = "_%d" % n
        cle = base[:31 - len(suffixe)] + suffixe
        n += 1
    return cle


def apercu_import(brut):
    """Résumé d'une fiche à importer : (nb pièces, nb zones, erreurs de validation)."""
    fiche, erreurs = chauffage_fiche.charger(brut)
    return len(fiche["pieces"]), len(fiche["calendrier"]["zones"]), erreurs
