"""Pompe à chaleur air/air dans Redoux : raccordement du moteur à `pac_pur.py` (module PUR : aucune importation de Home Assistant).

Le moteur ne connaît que des têtes `climate`. Comme pour les radiateurs électriques, chaque unité intérieure a donc une tête
virtuelle (`climate.py`) de rôle « consigne » : elle garde la consigne du moteur, montre la température de la pièce, dit si
l'unité chauffe, et ne commande rien. Le pilote (`pac_ha.py`) lit ce que le moteur publie, construit l'entrée de
`pac_pur.cycle` avec les fonctions d'ici et envoie les ordres aux vraies unités.

Données : la sous-entrée d'une pièce garde `unites_pac` (liste d'entités `climate`), `contacts_fenetre` (facultatif) et, dans
`tetes`, une tête virtuelle par unité. `options["pac"]` garde {"groupes": {"2": [unités], ...}, "clim": {"active", "confort", "eco",
"auto"}, "reprise_confort", "nuit_discrete", "sans_pilotage": [unités]} : une unité qui n'est dans aucune liste appartient au groupe extérieur 1.

États publiés par le moteur pour une pièce (`decider_zone` de `moteur/regulateur.py`) et demande qui en sort :
- CHAUFFE, PRECHAUFFE : la pièce chauffe -> consigne du moteur ;
- CIBLE_ATTEINTE, PRECHAUFFE_ATTEINTE, HORS_GEL : la pièce est tenue -> même consigne (l'unité module, elle n'est pas arrêtée) ;
- TOLERANCE_PIECE_OUVERTE : pièce ouverte sur une voisine satisfaite -> consigne abaissée de l'écart accepté ;
- SONDE_INDISPONIBLE : pas de mesure -> consigne du calendrier, l'unité règle seule sur sa propre mesure ;
- ATTENTE_SOLAIRE (le soleil va suffire), FIN_ANTICIPEE (la chaleur en place finit la période) : pas de chauffage ;
- FENETRE_OUVERTE : ni chauffage ni climatisation.
Un état inconnu ne demande rien. L'écart accepté d'une pièce ouverte vaut pour tous les états, sinon l'unité hésiterait entre
deux consignes au passage de CIBLE_ATTEINTE à TOLERANCE_PIECE_OUVERTE."""
from datetime import datetime, timedelta

from . import pac_pur
from .config_modele import CLE_CONTACTS_PAC
from .const import PREFIXE_ENTITE
from .radiateurs_electriques import TYPE_PAC, _de_la_piece, type_chauffage

CLE_UNITES = "unites_pac"
CLE_OPTIONS = "pac"
GROUPE_DEFAUT = "1"
GROUPES_CHOIX = ("2", "3", "4")           # groupes extérieurs proposés en plus du premier

ETATS_CHAUDS = ("CHAUFFE", "PRECHAUFFE", "CIBLE_ATTEINTE", "PRECHAUFFE_ATTEINTE", "HORS_GEL", "TOLERANCE_PIECE_OUVERTE",
                "SONDE_INDISPONIBLE")
ETATS_SANS_CHAUFFAGE = ("ATTENTE_SOLAIRE", "FIN_ANTICIPEE", "FENETRE_OUVERTE")
ETAT_FENETRE = "FENETRE_OUVERTE"
# Sources de température du moteur qui sont une vraie mesure de la pièce (les autres sont des estimations).
SOURCES_MESUREES = ("sonde", "derniere_valeur_validee")
MODES_CALENDRIER = ("CONFORT", "ECO", "ABSENT", "HORS_GEL")
HORIZON_CONFORT_H = 24.0
HORIZON_PREVISIONS_H = 24.0
PREVISIONS_MIN = 6                        # heures de prévision nécessaires pour une moyenne

CLIM_MIN_C, CLIM_MAX_C, CLIM_PAS_C = 20.0, 32.0, 0.5
MARGE_VOLETS_C = 1.0                      # les volets agissent 1 °C avant la climatisation

# Modes qui rafraîchissent ou qui peuvent rafraîchir : opposés au chauffage dans un même groupe extérieur.
MODES_FROIDS = ("cool", "dry")
MODES_AUTO = ("auto", "heat_cool")
MODES_OPPOSES = MODES_FROIDS + MODES_AUTO
ACTIONS_CHAUFFE = ("heating", "preheating", "defrosting")       # le dégivrage fait partie d'une marche normale
ACTIONS_FROID = ("cooling", "drying")
ETATS_ILLISIBLES = (None, "unavailable", "unknown")
# Intégrations dont `climate.set_temperature` applique aussi le mode (vérifié dans leur code) : un seul appel par ordre.
MODE_AVEC_CONSIGNE = ("daikin",)
PLATEFORMES_NUAGE = ("daikin_onecta",)

CONTACT_OUVERT_MIN = 2.0                  # fenêtre ouverte depuis ce temps, d'après son contact : l'unité s'arrête
REGLAGES_MAIN = {"clim_auto": True, "reprise_confort": True, "nuit_discrete": False}      # interrupteurs de l'onglet, valeurs de départ

APRES_CLIM_FENETRE_MIN = 60.0             # une baisse rapide due à la climatisation n'est pas une fenêtre ouverte
INJOIGNABLE_MIN = 60.0
RETENUE_LIMITE = "nombre d'ordres du jour atteint"           # texte de `pac_pur.cycle`

nombre = pac_pur.nombre
degres = pac_pur.degres


def est_pac(options):
    return type_chauffage(options) == TYPE_PAC


# ------------------------------------------------------------------ unités et têtes virtuelles
def nom_unite(nom_piece, rang):
    """« Unité du séjour », « Unité 2 du séjour » (rang à partir de 1)."""
    return "Unité %s" % _de_la_piece(nom_piece) if rang <= 1 else "Unité %d %s" % (rang, _de_la_piece(nom_piece))


def suffixe_tete(cle, rang):
    return "unite_%s_%d" % (cle, rang)


def entite_tete(cle, rang):
    return "climate." + PREFIXE_ENTITE + suffixe_tete(cle, rang)


def unites_de_piece(piece):
    liste = (piece or {}).get(CLE_UNITES)
    return [u for u in liste if isinstance(u, str) and u] if isinstance(liste, (list, tuple)) else []


def contacts_de_piece(piece):
    liste = (piece or {}).get(CLE_CONTACTS_PAC)
    return [c for c in liste if isinstance(c, str) and c] if isinstance(liste, (list, tuple)) else []


def piece_pac(piece, unites, cle, nom_piece=None, contacts=None):
    """Copie de la pièce avec ses unités, une tête virtuelle par unité et les contacts de ses fenêtres ; doublons écartés."""
    p = dict(piece)
    p.pop(CLE_CONTACTS_PAC, None)
    if contacts:
        p[CLE_CONTACTS_PAC] = list(dict.fromkeys(contacts))
    p[CLE_UNITES] = list(dict.fromkeys(u for u in unites or [] if isinstance(u, str) and u))
    nom = nom_piece or p.get("nom") or cle
    p["tetes"] = [{"entite": entite_tete(cle, i), "nom": nom_unite(nom, i)} for i in range(1, len(p[CLE_UNITES]) + 1)]
    return p


def unites_prises_ailleurs(unites, pieces, cle):
    """Unités déjà utilisées par une autre pièce que `cle` (`pieces` : {clé: données})."""
    prises = {u for autre, p in pieces.items() if autre != cle for u in unites_de_piece(p)}
    return [u for u in unites or [] if u in prises]


def sait_chauffer(attributs):
    return "heat" in [str(m) for m in (attributs or {}).get("hvac_modes") or []]


def sait_refroidir(attributs):
    return "cool" in [str(m) for m in (attributs or {}).get("hvac_modes") or []]


def est_unite(attributs):
    """Une entité `climate` qui chauffe et qui souffle de l'air : elle refroidit, déshumidifie, ventile ou règle son
    ventilateur. Une tête thermostatique n'a rien de tout cela."""
    modes = [str(m) for m in (attributs or {}).get("hvac_modes") or []]
    return "heat" in modes and (any(m in modes for m in ("cool", "dry", "fan_only")) or bool((attributs or {}).get("fan_modes")))


def unites_detectees(registres):
    """Unités reconnues sans hésiter : [(entité, pièce de Home Assistant ou None)]. `registres` : voir
    `flux_outils.collecter_registres`."""
    entites = {e.get("entity_id"): e for e in registres.get("entites") or []}
    appareils = {a.get("id"): a for a in registres.get("appareils") or []}
    res = []
    for etat in sorted(registres.get("etats") or [], key=lambda e: e["entity_id"]):
        if etat["entity_id"].startswith("climate.") and est_unite(etat.get("attributes")):
            ligne = entites.get(etat["entity_id"]) or {}
            res.append((etat["entity_id"], ligne.get("area_id") or (appareils.get(ligne.get("device_id")) or {}).get("area_id")))
    return res


def unites_possibles(registres):
    """Entités `climate` que la personne peut choisir elle-même : tout ce qui sait chauffer, ou dont Home Assistant ignore les modes
    en ce moment. Les appareils à pile sont écartés : ce sont des têtes thermostatiques."""
    appareil = {e.get("entity_id"): e.get("device_id") for e in registres.get("entites") or []}
    etats = sorted(registres.get("etats") or [], key=lambda e: e["entity_id"])
    a_pile = {appareil.get(e["entity_id"]) for e in etats
              if e["entity_id"].startswith("sensor.") and (e.get("attributes") or {}).get("device_class") == "battery"} - {None}
    return [e["entity_id"] for e in etats if e["entity_id"].startswith("climate.") and appareil.get(e["entity_id"]) not in a_pile
            and (sait_chauffer(e.get("attributes")) or not (e.get("attributes") or {}).get("hvac_modes"))]


def unites_proposees(registres, zone_ha_id, pieces, cle):
    """Unités déjà cochées à l'écran d'une pièce : celles de la même pièce de Home Assistant, sauf si une autre pièce les a prises.
    Seules les unités reconnues (`est_unite`) sont proposées ; les autres restent à choisir à la main."""
    detectees = [u for u, zone in unites_detectees(registres) if zone and zone == zone_ha_id]
    prises = unites_prises_ailleurs(detectees, pieces, cle)
    return [u for u in detectees if u not in prises]


# ------------------------------------------------------------------ options
def reglages(options):
    valeur = (options or {}).get(CLE_OPTIONS)
    return valeur if hasattr(valeur, "get") else {}


def groupes_saisis(options):
    """{"2": [unités], ...} : seulement les groupes extérieurs remplis."""
    brut = reglages(options).get("groupes")
    return {g: [u for u in brut.get(g) or []] for g in GROUPES_CHOIX if brut.get(g)} if hasattr(brut, "get") else {}


def groupe_de(options, unite):
    for groupe, unites in groupes_saisis(options).items():
        if unite in unites:
            return groupe
    return GROUPE_DEFAUT


def erreurs_groupes(saisie):
    """Erreur de l'écran de regroupement : la même unité dans deux groupes. {champ: clé de traduction}."""
    vues = set()
    for g in GROUPES_CHOIX:
        for u in saisie.get("groupe_" + g) or []:
            if u in vues:
                return {"groupe_" + g: "unite_deux_groupes"}
            vues.add(u)
    return {}


def clim(options):
    """Réglages de la climatisation, valeurs par défaut comprises : {"active", "confort", "eco"}."""
    brut = reglages(options).get("clim")
    brut = brut if hasattr(brut, "get") else {}
    confort = nombre(brut.get("confort"))
    eco = nombre(brut.get("eco"))
    return {"active": brut.get("active") is True, "confort": pac_pur.CLIM_CONFORT_DEFAUT if confort is None else confort,
            "eco": pac_pur.CLIM_ECO_DEFAUT if eco is None else eco, "auto": brut.get("auto") is not False}


def reglage_main(options, cle):
    """Interrupteur de l'onglet « Pompe à chaleur » (`REGLAGES_MAIN`)."""
    if cle == "clim_auto":
        return clim(options)["auto"]
    valeur = reglages(options).get(cle)
    return REGLAGES_MAIN[cle] if valeur is None else bool(valeur)


def unite_pilotee(options, unite):
    """Redoux commande cette unité (interrupteur de l'unité, allumé au départ)."""
    return unite not in (reglages(options).get("sans_pilotage") or [])


def options_avec(options, cle, valeur):
    """Section `pac` des options avec ce réglage changé : « clim_confort », « clim_eco », « clim_auto », ou un autre interrupteur."""
    res = dict(reglages(options))
    if cle.startswith("clim_"):
        res["clim"] = dict(res.get("clim") or {}, **{cle[len("clim_"):]: valeur})
    else:
        res[cle] = valeur
    return res


def limite_volets(options, confort_chaud=None):
    """Température d'une pièce (°C) que le soleil ne doit pas dépasser : 1 °C sous le Confort de la climatisation, pour fermer
    les volets avant de refroidir. None quand la climatisation n'est pas active."""
    reglage = clim(options)
    if not est_pac(options) or not reglage["active"]:
        return None
    return pac_pur.consignes_clim({"clim": reglage}, confort_chaud)[0] - MARGE_VOLETS_C


# ------------------------------------------------------------------ entrée de `pac_pur.cycle`
def par_nuage(plateforme, iot_class):
    """Vrai si les ordres passent par le nuage du fabricant. Dans le doute, vrai : moins d'ordres, attente plus longue."""
    if plateforme in PLATEFORMES_NUAGE:
        return True
    return not str(iot_class or "").startswith("local")


def plage(attributs, limites):
    """Consignes permises : celles du constructeur, resserrées par ce que l'unité annonce."""
    bas, haut = nombre((attributs or {}).get("min_temp")), nombre((attributs or {}).get("max_temp"))
    mini = limites[0] if bas is None else max(limites[0], bas)
    maxi = limites[1] if haut is None else min(limites[1], haut)
    return (mini, maxi) if mini < maxi else limites


def pas(attributs):
    valeur = nombre((attributs or {}).get("target_temp_step"))
    return valeur if valeur is not None and 0 < valeur <= 2 else pac_pur.PAS_DEFAUT


def _instant(valeur):
    try:
        d = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo is not None else None


def mode_a(evenements, instant):
    """Mode du calendrier à cet instant, avec les priorités du moteur (Absent et Hors-gel d'abord) ; None sans événement."""
    actifs = [mode for debut, fin, mode in evenements if debut <= instant < fin]
    for mode in ("HORS_GEL", "ABSENT", "CONFORT", "ECO"):
        if mode in actifs:
            return mode
    return None


def _periodes(evenements):
    """[(début, fin, mode)] lisibles des événements publiés par le moteur."""
    lus = []
    for e in evenements or []:
        if isinstance(e, dict) and e.get("mode") in MODES_CALENDRIER:
            debut, fin = _instant(e.get("start")), _instant(e.get("end"))
            if debut is not None and fin is not None:
                lus.append((debut, fin, e["mode"]))
    return lus


def mode_du_moment(zone, evenements, maintenant):
    """Mode du calendrier à l'instant, lu dans les événements comme `confort_dans_h`. Le mode publié par le moteur peut avoir
    5 minutes de retard : au début d'un Confort, il ferait croire que le prochain n'est que le lendemain. Il ne sert que sans
    événement lisible."""
    lus = _periodes(evenements)
    mode = mode_a(lus, maintenant) if lus else zone.get("mode_calendrier")
    return mode if mode in MODES_CALENDRIER else None


def confort_dans_h(evenements, maintenant):
    """Heures avant le prochain Confort réel (une absence le masque), None s'il n'y en a pas d'ici 24 h."""
    lus = _periodes(evenements)
    limite = maintenant + timedelta(hours=HORIZON_CONFORT_H)
    for instant in sorted({x for debut, fin, _m in lus for x in (debut, fin) if maintenant < x <= limite}):
        if mode_a(lus, instant) == "CONFORT":
            return (instant - maintenant).total_seconds() / 3600.0
    return None


def dehors_moyen(previsions, maintenant):
    """Moyenne des températures prévues pour les 24 h à venir, None si elles manquent."""
    fin = maintenant + timedelta(hours=HORIZON_PREVISIONS_H)
    valeurs = []
    for heure in previsions or []:
        if not isinstance(heure, dict):
            continue
        instant, t = _instant(heure.get("datetime")), nombre(heure.get("temperature"))
        if instant is not None and t is not None and maintenant - timedelta(hours=1) < instant <= fin:
            valeurs.append(t)
    return round(sum(valeurs) / len(valeurs), 2) if len(valeurs) >= PREVISIONS_MIN else None


def demande_piece(zone, evenements, maintenant, chauffage_general, confort_chaud, clim_recente=False, contact_ouvert=False):
    """Pièce au format de `pac_pur` depuis la zone publiée par le moteur. `clim_recente` : la climatisation tourne ou vient de
    tourner dans la pièce ; la baisse rapide qu'elle provoque n'est alors pas prise pour une fenêtre ouverte. `contact_ouvert` : le
    contact d'une fenêtre le dit, sans aucun doute."""
    zone = zone if isinstance(zone, dict) else {}
    etat = zone.get("etat")
    fenetre = contact_ouvert or (etat == ETAT_FENETRE and not clim_recente)
    cible, chaud = nombre(zone.get("cible_optimisee")), None
    if chauffage_general and cible is not None and etat in ETATS_CHAUDS:
        chaud = cible - (nombre(zone.get("tolerance_piece_ouverte")) or 0.0)
    return {"temperature": nombre(zone.get("temperature")) if zone.get("source_temperature") in SOURCES_MESUREES else None,
            "chaud": chaud, "consigne_chaud": cible if chauffage_general else None, "confort_chaud": confort_chaud, "mode": mode_du_moment(zone, evenements, maintenant),
            "confort_dans_h": confort_dans_h(evenements, maintenant), "fenetre": fenetre}


def piece_vue(cle, piece, chauffe, refroidit):
    """(clé, pièce) vues par une unité : la même pièce, sans la demande que l'unité ne sait pas satisfaire. Elle n'en recevra donc
    jamais l'ordre."""
    if chauffe and refroidit:
        return cle, piece
    vue = dict(piece)
    if not chauffe:
        vue["chaud"] = vue["consigne_chaud"] = None
    if not refroidit:
        vue.update(mode=None, confort_dans_h=None)
    return "%s#%d%d" % (cle, chauffe, refroidit), vue


def cle_piece(cle):
    return cle.split("#")[0]


def etat_unite(etat, attributs):
    """Unité au format de `pac_pur` depuis son état dans Home Assistant (`etat` None : entité absente)."""
    attributs = attributs or {}
    return {"mode": None if etat in ETATS_ILLISIBLES else str(etat), "consigne": nombre(attributs.get("temperature")),
            "temperature": nombre(attributs.get("current_temperature")), "disponible": etat not in ETATS_ILLISIBLES,
            "ventilation": attributs.get("fan_mode"), "ventilations": list(attributs.get("fan_modes") or []),
            "prereglage": attributs.get("preset_mode")}


def chauffe_reelle(etat, attributs):
    """L'unité chauffe : son action le dit, même en mode automatique ; sans action publiée, son mode de chauffage suffit."""
    action = (attributs or {}).get("hvac_action")
    if etat in MODES_AUTO:
        return str(action) in ACTIONS_CHAUFFE
    return etat == "heat" and (action is None or str(action) in ACTIONS_CHAUFFE)


def rafraichit(etat, attributs):
    """L'unité rafraîchit la pièce : climatisation, déshumidification, ou mode automatique qui le fait en ce moment."""
    return etat in MODES_FROIDS or (etat in MODES_AUTO and str((attributs or {}).get("hvac_action")) in ACTIONS_FROID)


def en_veille(mode, modes_voisines, mode_groupe=None):
    """Une autre unité du même groupe extérieur tourne dans le mode opposé : la première allumée impose son mode, celle-ci
    attend, voyant clignotant, sans panne et sans chauffer ni refroidir. (La ventilation seule cède devant le chauffage.)
    `mode_groupe` : mode que suit le groupe ; une unité déjà dans ce mode est servie, c'est l'autre qui attend."""
    if mode_groupe in (pac_pur.CHAUD, pac_pur.FROID) and pac_pur.FAMILLE.get(mode) == mode_groupe:
        return False
    if mode == "heat":
        return any(m in MODES_FROIDS for m in modes_voisines)
    return mode in MODES_FROIDS and "heat" in modes_voisines


def mesures_faussees(etat, attributs, zone, reel):
    """La chaleur ou le froid de l'unité échappe au moteur : ses mesures de pertes et de soleil seraient fausses. C'est le cas en
    climatisation, et quand l'unité chauffe sans demande du moteur (elle tient sa consigne, ou elle est réglée à la main)."""
    if rafraichit(etat, attributs):
        return True
    return chauffe_reelle(etat, attributs) and not (reel and bool((zone or {}).get("chauffe")))


# ------------------------------------------------------------------ ordres
def appels(entite, ordre, mode_actuel, plateforme):
    """Appels de service d'un ordre : [(service, données)]. Mode puis température, sauf si l'unité est déjà dans ce mode (la
    température suffit) ou si son intégration applique les deux d'un coup."""
    mode, consigne = ordre["mode"], ordre["consigne"]
    if mode not in (pac_pur.ARRET, pac_pur.CHAUD, pac_pur.FROID):       # jamais « auto » ni « heat_cool »
        return []
    changer = ("set_hvac_mode", {"entity_id": entite, "hvac_mode": mode})
    if mode == pac_pur.ARRET or consigne is None:
        return [changer]
    regler = ("set_temperature", {"entity_id": entite, "temperature": consigne})
    if mode == mode_actuel:
        return [regler]
    if plateforme in MODE_AVEC_CONSIGNE:
        return [("set_temperature", dict(regler[1], hvac_mode=mode))]
    return [changer, regler]


# ------------------------------------------------------------------ ce que voit la personne
def texte_etat(mode, consigne):
    if mode in (None, "unknown", "unavailable"):
        return "injoignable"
    if mode == pac_pur.ARRET:
        return "à l'arrêt"
    nom = {"heat": "chauffage", "cool": "climatisation", "dry": "déshumidification", "fan_only": "ventilation"}.get(mode, "mode automatique")
    return nom if nombre(consigne) is None or mode in ("dry", "fan_only") else "%s à %s °C" % (nom, degres(nombre(consigne)))


# Avertissements du moteur : il ne connaît que des têtes, des vannes et une chaudière (pour elle, voir aussi
# `decisions.adapter_avertissement`). Un banc vérifie que ces titres et ces débuts de phrase existent toujours dans le moteur.
TITRES_SANS_OBJET = ("Têtes : ouvertures répétées",)
TITRE_SANS_EFFET = "Chauffage - chauffe sans effet"
TITRE_FENETRE, DEBUT_FENETRE = "Chauffage - fenêtre", "Fenêtre probablement ouverte : "
TITRE_SONDE, FIN_SONDE = "Chauffage - sonde", " indisponible : pas de chauffe en "
TITRE_PILES, DEBUT_PILES = "Chauffage - piles", "Tête "
ECART_SANS_EFFET_C = 1.0                  # à moins de 1 °C de sa cible, une pièce qui ne monte plus est tenue, pas en défaut


def avertissement(titre, message, zones, pieces_rafraichies, noms_unites, pieces_a_la_main=()):
    """Avertissement du moteur adapté à une pompe à chaleur, ou None s'il n'a pas d'objet ici. `zones` : zones publiées par le
    moteur ; `pieces_rafraichies` : noms des pièces climatisées depuis moins d'une heure ; `noms_unites` : noms d'usage ;
    `pieces_a_la_main` : clés des pièces dont aucune unité ne chauffe parce que la personne l'a voulu."""
    titre, message = str(titre or ""), str(message)
    if titre in TITRES_SANS_OBJET:
        return None
    if titre == TITRE_SANS_EFFET:
        # Une unité module : quand elle tient sa température à quelques dixièmes près, la pièce ne monte plus et tout va bien.
        ecarts = [(nombre(z.get("cible_optimisee")) or 0.0) - nombre(z.get("temperature")) for cle, z in (zones or {}).items()
                  if cle not in pieces_a_la_main and isinstance(z, dict) and z.get("chauffe") and nombre(z.get("temperature")) is not None]
        if not ecarts or max(ecarts) <= ECART_SANS_EFFET_C:
            return None
        return message.split(". ")[0] + (". Vérifiez que les unités soufflent de l'air chaud, qu'aucune fenêtre n'est ouverte, et que l'œil "
                                         "intelligent et Econo sont éteints.")
    if titre == TITRE_FENETRE and any(message.startswith("%s%s (" % (DEBUT_FENETRE, nom)) for nom in pieces_rafraichies):
        return None                       # la baisse vient de la climatisation
    if titre == TITRE_SONDE and FIN_SONDE in message:
        return message.split(FIN_SONDE)[0] + (" indisponible. En attendant, l'unité de la pièce règle seule le chauffage, et la "
                                              "climatisation reste éteinte.")
    if titre == TITRE_PILES and any(message.startswith(DEBUT_PILES + nom) for nom in noms_unites):
        return None                       # une unité est branchée sur le secteur
    return message


def modes_voisines(publication, etats, entite):
    """Modes réels des autres unités du même groupe extérieur."""
    unites = publication.get("unites") or {}
    groupe = (unites.get(entite) or {}).get("groupe")
    return [(etats.get(e) or {}).get("mode") for e, u in unites.items() if e != entite and u["groupe"] == groupe]


def mode_groupe(publication, entite):
    """Mode que suit le groupe extérieur de l'unité, d'après le dernier passage."""
    groupe = ((publication.get("unites") or {}).get(entite) or {}).get("groupe")
    return ((publication.get("groupes") or {}).get(groupe) or {}).get("mode")


def lignes_unites(publication, etats, piece=None):
    """Une ligne par unité (d'une pièce si `piece` est donnée) : ce qu'elle fait vraiment, puis pourquoi. `etats` : {entité: unité
    au format de `pac_pur`}."""
    res = []
    for entite, u in (publication.get("unites") or {}).items():
        if piece is not None and cle_piece(u["piece"]) != piece:
            continue
        etat = etats.get(entite) or {}
        raison = u["raison"]
        if en_veille(etat.get("mode"), modes_voisines(publication, etats, entite), mode_groupe(publication, entite)):
            raison = "en veille : une autre unité tourne dans le mode opposé"
        res.append("**%s** : %s. %s." % (u["nom"], texte_etat(etat.get("mode"), etat.get("consigne")), raison[:1].upper() + raison[1:]))
    return res


def lignes_groupes(publication):
    groupes = publication.get("groupes") or {}
    res = []
    for g, info in groupes.items():
        debut = "**%s**" % pac_pur.NOM_MODE.get(info["mode"], info["mode"]).capitalize()
        res.append("%s%s : %s." % ("Groupe extérieur %s, " % g if len(groupes) > 1 else "", debut, info["raison"]))
    return res


def mode_affiche(publication):
    modes = {g["mode"] for g in (publication.get("groupes") or {}).values()} - {pac_pur.ARRET}
    if not modes:
        return "arret"
    return {pac_pur.CHAUD: "chauffage", pac_pur.FROID: "climatisation"}[modes.pop()] if len(modes) == 1 else "mixte"


def problemes(publication, absentes, maintenant, etats, programmees=()):
    """Réparations : [(identifiant, clé de traduction, marqueurs)]. `absentes` : {entité: début ISO de l'absence}. Une unité
    dont une voisine impose un autre mode est en veille : elle n'est pas signalée comme une unité qui ne suit pas. `programmees` :
    noms des unités dont une programmation du fabricant est allumée."""
    res = []
    unites = publication.get("unites") or {}
    suivent_pas = [u["nom"] for e, u in unites.items() if u["ne_suit_pas"] and u["disponible"]
                   and not en_veille(u["voulu"], modes_voisines(publication, etats, e))
                   and not en_veille((etats.get(e) or {}).get("mode"), modes_voisines(publication, etats, e))]
    if suivent_pas:
        res.append(("pac_ne_suit_pas", "pac_ne_suit_pas", {"unites": ", ".join(suivent_pas)}))
    perdues = [u["nom"] for e, u in unites.items() if e in absentes and (pac_pur.minutes_depuis(absentes[e], maintenant) or 0) >= INJOIGNABLE_MIN]
    if perdues:
        res.append(("pac_injoignable", "pac_injoignable", {"unites": ", ".join(perdues)}))
    if any(g["conflit"] for g in (publication.get("groupes") or {}).values()):
        res.append(("pac_modes_opposes", "pac_modes_opposes", {}))
    for champ, cle in (("oubliee", "pac_arret_oublie"), ("vacances", "pac_vacances"), ("sans_effet", "pac_froid_sans_effet")):
        noms = [u["nom"] for u in unites.values() if u.get(champ)]
        if noms:
            res.append((cle, cle, {"unites": ", ".join(noms)}))
    if programmees:
        res.append(("pac_programmation", "pac_programmation", {"unites": ", ".join(programmees)}))
    if publication.get("reel") and any(u["raison"] == RETENUE_LIMITE for u in unites.values()):
        res.append(("pac_limite_ordres", "pac_limite_ordres", {"nombre": str(publication.get("ordres_jour"))}))
    return res


IDS_REPARATIONS = ("pac_ne_suit_pas", "pac_injoignable", "pac_modes_opposes", "pac_limite_ordres", "pac_arret_oublie", "pac_vacances",
                   "pac_froid_sans_effet", "pac_programmation")
