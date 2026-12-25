"""Pompe à chaleur air/air (splits muraux, consoles, gainables) : décisions PURES, chauffage et climatisation.

Partage des rôles : le moteur de Redoux décide QUAND et À COMBIEN chauffer chaque pièce (programme, anticipation, soleil).
Ce module traduit cette demande pour une pompe à chaleur, et décide seul de la climatisation. Il ne lit rien et ne commande
rien : la colle (`pac_ha.py`) lit les états, appelle `cycle` et envoie les ordres.

Ce qui distingue une pompe à chaleur d'une tête ou d'un relais :
- elle module : à la bonne température, on la laisse tenir sa consigne au lieu de l'arrêter et de la relancer ;
- toutes les unités d'un même groupe extérieur (multi-split) travaillent dans le MÊME mode : jamais une pièce en chaud et
  une autre en froid. La première allumée impose le sien, une unité allumée ensuite dans un autre mode se met en veille.
  Redoux choisit donc un mode par groupe, arrête toutes les unités de l'ancien mode avant d'en allumer une dans le nouveau,
  et ne passe pas du chaud au froid dans la même demi-journée ;
- elle mesure la température près du plafond : la consigne envoyée est corrigée de l'écart avec le thermomètre de la pièce ;
- elle peut n'être joignable que par le nuage du fabricant, avec un nombre d'échanges limité par jour.

Une seule grille sert toute l'année : une période « Confort » veut dire « être bien », au chaud l'hiver, au frais l'été.

Qui décide quoi, quand la personne se sert de la télécommande, de l'application ou de Home Assistant (`m` : mémoire de l'unité) :
- arrêt (`m["main"]`, mode « off ») : respecté jusqu'au prochain Confort (`reprise_confort`), ou jusqu'à ce qu'elle rallume l'unité ;
- mode (`m["main"]`) : respecté ; Redoux ne règle plus que la température. Il reprend la main au début d'une absence, ou quand le mode
  choisi prive de chauffage ou de fraîcheur une pièce qui en a besoin depuis CEDE_H. « Automatique » veut dire « choisis pour moi » :
  Redoux met le mode qui convient, car celui du fabricant passe du chaud au froid sans prévenir et l'impose aux autres unités ;
- température (`m["reglage"]`, puis `m["ecart"]`) : gardée à ECART_MAIN_C près jusqu'au prochain changement de programme ; au-delà,
  la consigne revient après ATTENTE_MAIN_MIN ;
- ventilation : jamais contrariée. Redoux ne la touche que la nuit, si on le lui demande et si elle est en automatique, et rend
  ensuite ce qu'il a changé ;
- « Powerful » et mode vacances du fabricant : Redoux n'envoie rien pendant ce temps.
Le gel (pièce sous HORS_GEL_C) passe avant tout, sauf pour une unité dont le pilotage est éteint (`pilote` faux) : Redoux ne lui
envoie jamais rien et ne compte pas sur elle.

cfg : {"splits": {entité: {piece, nom, groupe, nuage (bool), chaud: (min, max), froid: (min, max), pas,
                           pilote (bool, vrai par défaut)}},
       "clim": {"active": bool, "confort": °C, "eco": °C, "auto" (faux : Redoux ne la lance jamais lui-même)},
       "reprise_confort", "nuit_discrete" (bool)}
ent : {"maintenant", "reel", "dehors", "dehors_moyen" (moyenne prévue sur 24 h),
       "pieces": {clé: {temperature, chaud (°C demandé par le moteur, None : ne pas chauffer), consigne_chaud (la même consigne,
                        demandée ou non ; None : chauffage éteint), confort_chaud, mode (CONFORT, ECO, ABSENT, HORS_GEL ou None),
                        confort_dans_h (None si aucun d'ici 24 h), fenetre (bool)}},
       "splits": {entité: {mode (off, heat, cool ou un autre mode de Home Assistant), consigne, temperature, disponible,
                           ventilation, ventilations (vitesses possibles), prereglage (« boost », « away »...)}}}
memoire : dictionnaire sérialisable, conservé d'un passage à l'autre.
`memoire["ordres_jour"]` compte les appels réels : `cycle` en ajoute un par ordre, la colle ajoute les suivants (mode puis
température). La limite du jour tient compte de ces appels supplémentaires dès la décision.
`cycle` rend (commandes, publication) ; commandes : [(entité, {"mode": "off"|"heat"|"cool", "consigne": °C ou None})] ;
publication["ventilations"] : [(entité, vitesse)] à régler ensuite, un appel chacune, déjà compté.
"""
import math
from datetime import datetime

CHAUD, FROID = "heat", "cool"
ARRET = "off"
NOM_MODE = {CHAUD: "chauffage", FROID: "climatisation", ARRET: "arrêt", "dry": "déshumidification", "fan_only": "ventilation"}
FAMILLE = {CHAUD: CHAUD, FROID: FROID, "dry": FROID}         # la déshumidification refroidit : même famille que la clim
VENTILATION = "fan_only"           # ne bloque pas les autres : le chauffage passe devant elle
AUTOMATIQUES = ("auto", "heat_cool")
ABSENCES = ("ABSENT", "HORS_GEL")

PLAGE_CHAUD, PLAGE_FROID, PAS_DEFAUT = (10.0, 30.0), (18.0, 32.0), 0.5
DEHORS_CHAUD_MAX, DEHORS_CHAUD_MIN = 24.0, -15.0       # plages du constructeur (dehors), chauffage
DEHORS_FROID_MIN, DEHORS_FROID_MAX = -10.0, 46.0       # climatisation

CLIM_CONFORT_DEFAUT, CLIM_ECO_DEFAUT = 26.0, 28.0
ECART_CHAUD_FROID_C = 3.0          # la climatisation reste au moins 3 °C au-dessus de la consigne de chauffage Confort
DEPART_FROID_C = 0.5               # clim : départ au-dessus de la cible + 0,5 °C
ARRET_AU_DELA_C = 1.0              # cible dépassée d'autant : l'unité s'arrête au lieu de tenir
REPRISE_CHAUD_C = 0.2              # chauffage : l'unité arrêtée repart sous la cible + 0,2 °C
HORS_GEL_C = 8.0                   # pièce sous cette température : le chauffage passe avant tout

INVERSION_MIN_H = 6.0              # délai entre la fin d'un mode et le début du mode opposé
DEHORS_SAISON_C = 16.0             # deux demandes opposées : sous cette moyenne prévue le chauffage gagne, sinon la clim
HYSTERESIS_SAISON_C = 1.0          # le mode en place garde l'avantage, sinon une moyenne à 16 °C ferait hésiter
CLIM_SAISON_MIN_C = 10.0           # moyenne prévue plus basse : jamais de clim (soleil d'hiver), elle bloquerait le chauffage du soir
MARCHE_MIN_MIN = 15.0              # durée minimale d'une marche ou d'un arrêt
ENTRE_ORDRES_MIN = {True: 10.0, False: 5.0}            # par unité ; clé : pilotée par le nuage
CONFIRMATION_MIN = {True: 25.0, False: 4.0}            # délai laissé à l'unité pour montrer l'ordre reçu
RELECTURE_MIN = 3.0                # un ordre affiché puis démenti avant ce délai : lecture en retard ; après : une personne
ORDRES_JOUR_MAX = {True: 60, False: 240}               # appels réels, pour toute la maison
APPELS_MINUTE_MAX = 12             # par le nuage : le fabricant en accepte 20 par minute, lectures comprises
RESERVE_ORDRES = 10                # gardés pour les arrêts (fenêtre ouverte) et le hors-gel

CORRECTION_MIN_C, CORRECTION_MAX_C = -1.0, 3.0
CORRECTION_LISSAGE = 0.2           # part d'une nouvelle mesure de l'écart plafond/pièce
CORRECTION_PAS_MIN = 10.0          # une mesure de l'écart toutes les 10 min, quel que soit le rythme des passages
CORRECTION_SAUT_C = 0.2            # effet maximal d'une mesure : un dégivrage ne doit pas déplacer la consigne
MARGE_ARRONDI = 0.9                # la consigne en place est gardée tant que l'idéal en est à moins de 0,9 pas
CORRECTION_APRES_MIN = 20.0        # l'écart n'est lu qu'après 20 min de marche
VITESSE_FROID_DEFAUT, VITESSE_FROID_BORNES = 1.5, (0.3, 6.0)        # °C/h de baisse, clim en marche
AVANCE_FROID_MAX_H = 3.0

ECART_MAIN_C = 1.0                 # réglage à la main : écart accepté avec la consigne de Redoux
ATTENTE_MAIN_MIN = 3.0             # au-delà, délai avant de remettre la consigne
ECART_CIBLE_C = 0.3                # la consigne de Redoux a changé d'autant : l'écart accepté n'a plus de sens
CEDE_H = 2.0                       # un mode choisi à la main prive une pièce de chauffage ou de fraîcheur au plus ce temps
RAPPEL_MAIN_H = 24.0               # pièce qui a besoin de chauffage, unité arrêtée à la main : rappel
PUISSANCE_MAX_MIN = 60.0           # « Powerful » dure 20 min ; affiché plus longtemps, c'est une lecture périmée
SANS_EFFET_MIN, SANS_EFFET_C = 90.0, 0.3               # climatisation sans baisse d'autant dans ce délai : fenêtre ouverte ?
NUIT_DEBUT_H, NUIT_FIN_H = 22, 7   # ventilation discrète
NUIT_LOIN_C, NUIT_PROCHE_C = 1.5, 1.0                  # pièce loin de sa cible : la ventilation automatique revient
DISCRETES = ("quiet", "silence", "silent")             # noms de la vitesse la plus discrète selon les intégrations
COUPURE_MIN = 5.0                  # sans passage depuis plus longtemps : un état changé vient de la coupure, pas d'une main
ARRONDI_UNITE_C = 1.0              # consigne montrée à 1 °C au plus de l'ordre : l'unité a arrondi, l'ordre est suivi
NOUVEL_ESSAI_MIN = 60.0            # après deux ordres sans effet
JOURNAL_TAILLE = 40


# ------------------------------------------------------------------ outils
def nombre(valeur):
    if valeur is None or isinstance(valeur, bool):
        return None
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def minutes_depuis(texte, maintenant):
    if not texte:
        return None
    try:
        age = (maintenant - datetime.fromisoformat(texte)).total_seconds() / 60.0
    except (TypeError, ValueError):
        return None
    return age if age >= -1.0 else None      # date dans le futur (horloge corrigée) : inconnue, elle ne doit rien bloquer


def degres(valeur):
    return ("%g" % round(valeur, 1)).replace(".", ",")


def journaliser(memoire, maintenant, texte):
    journal = memoire.setdefault("journal", [])
    journal.append({"h": maintenant.isoformat(timespec="seconds"), "t": maintenant.strftime("%H:%M") + " " + texte})
    del journal[:-JOURNAL_TAILLE]


def consignes_clim(cfg, confort_chaud):
    """(Confort, Éco) de la climatisation, tenues à ECART_CHAUD_FROID_C de la consigne de chauffage."""
    clim = cfg.get("clim") or {}
    confort = nombre(clim.get("confort")) or CLIM_CONFORT_DEFAUT
    eco = nombre(clim.get("eco")) or CLIM_ECO_DEFAUT
    if nombre(confort_chaud) is not None:
        confort = max(confort, confort_chaud + ECART_CHAUD_FROID_C)
    return confort, max(eco, confort)


def arrondir(valeur, plage, pas, mode):
    """Consigne permise la plus proche, arrondie du côté qui économise en cas d'égalité."""
    pas = pas or PAS_DEFAUT
    rang = valeur / pas
    entier = math.ceil(rang - 0.5) if mode == CHAUD else math.floor(rang + 0.5)
    return round(max(plage[0], min(plage[1], entier * pas)), 2)


def consigne_stable(ideal, actuelle, plage, pas, mode, choisie=False):
    """Consigne à envoyer ; celle en place est gardée si elle reste proche, sinon un écart de 0,1 °C ferait des allers-retours.
    `choisie` par la personne : gardée telle quelle tant que la correction du plafond n'a pas bougé d'un degré."""
    pas = pas or PAS_DEFAUT
    marge = ECART_MAIN_C if choisie else MARGE_ARRONDI * pas
    if actuelle is not None and plage[0] <= actuelle <= plage[1] and abs(ideal - actuelle) < marge:
        return actuelle
    return arrondir(ideal, plage, pas, mode)


# ------------------------------------------------------------------ besoins de chaque pièce
def reference(cfg, piece, mode, suivi=None):
    """Consigne de Redoux pour la pièce dans ce mode, qu'elle demande quelque chose ou non ; None : rien à quoi comparer un réglage
    fait à la main (chauffage éteint, fonction Climatisation éteinte)."""
    if mode == CHAUD:
        cible = nombre(piece.get("chaud"))
        return nombre(piece.get("consigne_chaud")) if cible is None else cible
    if mode != FROID or not (cfg.get("clim") or {}).get("active"):
        return None
    confort, eco = consignes_clim(cfg, piece.get("confort_chaud"))
    return confort if piece.get("mode") == "CONFORT" or (suivi or {}).get("avance") else eco


def besoin_chaud(piece, en_marche, ecart=0.0):
    """(cible, raison) si la pièce demande du chaud ou doit être tenue ; (None, raison) sinon. `ecart` : accepté à la main."""
    cible, t = nombre(piece.get("chaud")), nombre(piece.get("temperature"))
    if piece.get("fenetre"):
        return None, "fenêtre ouverte"
    if cible is None:
        return None, "pas de chauffage demandé"
    cible += ecart
    if t is None:
        return cible, "thermomètre muet : l'unité règle seule à %s °C" % degres(cible)
    if t < cible + (ARRET_AU_DELA_C if en_marche else REPRISE_CHAUD_C):
        return cible, "%s °C pour une cible de %s °C" % (degres(t), degres(cible))
    return None, "%s °C, au-dessus de la cible de %s °C" % (degres(t), degres(cible))


def besoin_froid(cfg, piece, en_marche, vitesse, suivi=None, ecart=0.0):
    """(cible, raison) si la pièce doit être rafraîchie ; (None, raison) sinon. `suivi` : mémoire de la pièce ; une avance
    commencée va jusqu'au Confort, sinon l'unité hésiterait entre deux consignes à mesure que la pièce fraîchit. `ecart` : accepté
    à la main."""
    suivi = {} if suivi is None else suivi
    if not (cfg.get("clim") or {}).get("active"):
        return None, "climatisation désactivée"
    if not cfg["clim"].get("auto", True) and not en_marche:
        return None, "la climatisation se lance à la télécommande"
    if piece.get("fenetre"):
        return None, "fenêtre ouverte"
    t = nombre(piece.get("temperature"))
    if t is None:
        return None, "thermomètre muet : pas de climatisation sans mesure"
    confort, eco = consignes_clim(cfg, piece.get("confort_chaud"))
    mode, dans = piece.get("mode"), nombre(piece.get("confort_dans_h"))
    cible, pourquoi = {"CONFORT": (confort, "Confort"), "ECO": (eco, "Éco")}.get(mode, (None, None))
    if mode == "CONFORT" or dans is None or dans > AVANCE_FROID_MAX_H:
        suivi["avance"] = False
    elif t > confort + DEPART_FROID_C and dans <= min(AVANCE_FROID_MAX_H, (t - confort) / vitesse):
        suivi["avance"] = True
    if suivi.get("avance"):
        cible, pourquoi = confort, "avance sur le Confort"
    if cible is None:
        return None, "personne n'est attendu : pas de climatisation"
    cible += ecart
    if t > cible + (-ARRET_AU_DELA_C if en_marche else DEPART_FROID_C):
        return cible, "%s : %s °C pour une cible de %s °C" % (pourquoi, degres(t), degres(cible))
    return None, "%s °C, sous la cible de %s °C" % (degres(t), degres(cible))


# ------------------------------------------------------------------ mode d'un groupe extérieur
def choisir_mode(mem, chauds, froids, gel, ent, maintenant, en_marche=()):
    """(mode du groupe ou None, raison). Un seul mode pour toutes les unités ; pas d'inversion avant INVERSION_MIN_H, sauf vers le
    chauffage par temps froid.
    `en_marche` : modes des unités qui tournent déjà ; un mode déjà en place n'a plus rien à attendre."""
    dehors, moyen = nombre(ent.get("dehors")), nombre(ent.get("dehors_moyen"))
    empeche = "aucune pièce n'en a besoin"
    if gel:
        return CHAUD, "protection contre le gel"
    if chauds and dehors is not None and dehors > DEHORS_CHAUD_MAX:
        chauds, empeche = [], "trop chaud dehors pour chauffer"
    if froids and ((dehors is not None and dehors < DEHORS_FROID_MIN) or (moyen is not None and moyen < CLIM_SAISON_MIN_C)):
        froids, empeche = [], "trop froid dehors pour climatiser : aérez"
    if not chauds and not froids:
        return None, empeche
    if chauds and froids:
        saison = moyen if moyen is not None else dehors
        seuil = DEHORS_SAISON_C + {CHAUD: HYSTERESIS_SAISON_C, FROID: -HYSTERESIS_SAISON_C}.get(mem.get("mode"), 0.0)
        voulu = mem.get("mode") if mem.get("mode") in (CHAUD, FROID) and saison is None else (
            CHAUD if saison is None or saison < seuil else FROID)
        raison = "deux demandes opposées : %s, le temps est %s" % (NOM_MODE[voulu], "frais" if voulu == CHAUD else "chaud")
    else:
        voulu, raison = (CHAUD, "besoin de chaleur") if chauds else (FROID, "besoin de fraîcheur")
    oppose = FROID if voulu == CHAUD else CHAUD
    depuis = minutes_depuis((mem.get("derniere_marche") or {}).get(oppose), maintenant)
    # Par temps froid, Redoux ne climatise jamais : aucun aller-retour à craindre, le chauffage n'attend pas.
    sans_retour = voulu == CHAUD and moyen is not None and moyen < CLIM_SAISON_MIN_C
    if voulu not in en_marche and depuis is not None and depuis < INVERSION_MIN_H * 60 and not sans_retour:
        return None, "attente avant de passer en %s : %s en marche il y a %d min" % (NOM_MODE[voulu], NOM_MODE[oppose], depuis)
    return voulu, raison


# ------------------------------------------------------------------ état réel des unités
def etat_reference(m, etat, reel):
    """(mode, consigne) servant de base : l'état réel, ou celui qu'auraient produit nos ordres en simulation."""
    if not reel and m.get("simule"):
        return m["simule"]["mode"], m["simule"]["consigne"]
    return etat.get("mode"), nombre(etat.get("consigne"))


def meme_ordre(mode, consigne, autre_mode, autre_consigne):
    if mode != autre_mode:
        return False
    if mode == ARRET or consigne is None or autre_consigne is None:
        return True
    return abs(consigne - autre_consigne) < 0.26


def appels_de(mode_actuel, voulu):
    """Appels réels d'un ordre : mode puis température pour un changement de mode, un seul sinon."""
    return 2 if voulu[0] != ARRET and voulu[0] != mode_actuel else 1


def ordre_en_route(m, split, maintenant):
    """L'ordre envoyé que l'unité n'a pas encore montré, tant que le délai de confirmation court ; None sinon."""
    ordre = m.get("ordre")
    if not ordre or ordre.get("suivi") or ordre.get("perdu"):
        return None
    age = minutes_depuis(ordre["h"], maintenant)
    return ordre if age is not None and age <= CONFIRMATION_MIN[bool(split.get("nuage"))] else None


def etat_prevu(m, split, etat, ent, maintenant):
    """(mode, consigne) où l'unité se trouvera une fois nos ordres exécutés : c'est à lui que se compare la décision, sinon
    un ordre lent à s'afficher serait renvoyé à chaque passage."""
    mode, consigne = etat_reference(m, etat, ent["reel"])
    if not ent["reel"]:
        return mode, consigne
    ordre = ordre_en_route(m, split, maintenant)
    if ordre:
        return ordre["mode"], ordre["consigne"]
    ordre = m.get("ordre") or {}
    if ordre.get("suivi") and ordre.get("obtenu") is not None and meme_ordre(ordre["mode"], ordre["obtenu"], mode, consigne):
        return ordre["mode"], ordre["consigne"]          # l'unité a arrondi notre consigne : rien à renvoyer
    return mode, consigne


def accepter_arrondi(split, m, ordre, vu, memoire, maintenant, ecart_max=ARRONDI_UNITE_C):
    """Même mode, consigne voisine : l'unité a arrondi. Un demi-degré refusé fait passer aux degrés entiers."""
    if vu[0] != ordre["mode"] or vu[1] is None or ordre["consigne"] is None or abs(vu[1] - ordre["consigne"]) > ecart_max:
        return False
    if ordre["consigne"] % 1 and not vu[1] % 1 and nombre(m.get("pas")) != 1.0:
        m["pas"] = 1.0
        journaliser(memoire, maintenant, "%s n'accepte que les degrés entiers" % split["nom"])
    ordre.update(suivi=True, obtenu=vu[1])
    m["alerte"] = False
    return True


def depuis_quand(texte, maintenant):
    """« à 22:10 », « hier à 22:10 », puis la date."""
    try:
        h = datetime.fromisoformat(texte).astimezone(maintenant.tzinfo)
    except (TypeError, ValueError):
        return ""
    jours = (maintenant.date() - h.date()).days
    return ("" if jours == 0 else "hier " if jours == 1 else h.strftime("le %d/%m ")) + h.strftime("à %H:%M")


def rendre(split, m, memoire, maintenant, pourquoi):
    """Redoux reprend la main sur l'unité : arrêt, mode et température choisis à la main sont oubliés."""
    if m.get("main") or m.get("ecart") or m.get("reglage"):
        journaliser(memoire, maintenant, "%s : Redoux reprend la main, %s" % (split["nom"], pourquoi))
    m["main"] = m["ecart"] = m["reglage"] = m["manque"] = None


def noter_geste(split, m, avant, vu, piece, memoire, maintenant):
    """La personne a changé le mode ou la température de l'unité. `avant` : mode attendu jusque-là."""
    ordre, h = m.get("ordre") or {}, maintenant.isoformat()
    if ordre.get("mode") in (CHAUD, FROID):
        m["nous"] = [ordre["mode"], ordre["consigne"] if ordre.get("obtenu") is None else ordre["obtenu"]]
    m["ordre"] = None
    if vu[0] != avant or not m.get("main"):              # changer la température d'une unité, c'est aussi vouloir qu'elle tourne
        m["main"] = {"h": h, "mode": vu[0], "present": piece.get("mode") not in ABSENCES, "malgre_fenetre": bool(piece.get("fenetre"))}
    if vu[0] != avant:
        m["ecart"] = m["reglage"] = m["manque"] = None
        journaliser(memoire, maintenant, "%s %s à la main" % (
            split["nom"], "arrêtée" if vu[0] == ARRET else "mise en " + NOM_MODE.get(vu[0], "mode automatique")))
    if vu[0] in (CHAUD, FROID) + AUTOMATIQUES and vu[1] is not None:
        m["reglage"] = {"h": h, "valeur": vu[1]}


def juger_reglage(split, m, mode, piece, cible, correction, plage, pas, memoire, maintenant):
    """(écart accepté en °C, minutes à attendre avant de remettre la consigne ou None, consigne à remettre ou None). L'écart se
    compte dans la pièce : la température choisie à la main est comparée à celle que Redoux avait envoyée, qui contient déjà la
    correction du plafond."""
    ecart, programme = m.get("ecart"), piece.get("mode")
    if ecart and (cible is None or ecart["mode"] != mode or ecart["programme"] != programme or abs(ecart["cible"] - cible) >= ECART_CIBLE_C):
        ecart = m["ecart"] = None
    reglage = m.get("reglage")
    if cible is None:
        m["reglage"] = None
    if cible is None or not reglage:
        return (ecart["valeur"] if ecart else 0.0), None, None
    ideal, nous = cible + correction, m.get("nous") or [None, None]
    base = nous[1] if nous[0] == mode and nombre(nous[1]) is not None and abs(nous[1] - ideal) < pas else arrondir(ideal, plage, pas, mode)
    demande = reglage["valeur"] - base
    if abs(demande) <= ECART_MAIN_C + 0.05:
        m["reglage"] = None
        m["ecart"] = {"valeur": round(demande, 2), "mode": mode, "programme": programme, "cible": cible}
        journaliser(memoire, maintenant, "%s : %s °C choisis à la main, acceptés" % (split["nom"], degres(reglage["valeur"])))
        return demande, None, None
    m["ecart"] = None
    age = minutes_depuis(reglage["h"], maintenant)
    if age is not None and age < ATTENTE_MAIN_MIN:
        return 0.0, ATTENTE_MAIN_MIN - age, base
    m["reglage"] = None
    journaliser(memoire, maintenant, "%s : %s °C choisis à la main, plus de 1 °C d'écart, retour à %s °C" % (
        split["nom"], degres(reglage["valeur"]), degres(base)))
    return 0.0, None, base


def accorder_main(cfg, split, m, vu, piece, ordre_attendu, memoire, maintenant):
    """Fin de ce que la personne a choisi : l'unité n'est plus dans cet état (coupure, relance par le fabricant), une absence
    commence, ou le prochain Confort si on le demande."""
    main = m.get("main")
    if not main:
        return
    fenetre, programme = bool(piece.get("fenetre")), piece.get("mode")
    if not fenetre:
        main["malgre_fenetre"] = False
    if main.get("suspendue") and not fenetre and vu[0] == main["mode"]:
        main["suspendue"] = False
    if vu[0] != main["mode"] and not ordre_attendu and not main.get("suspendue"):
        rendre(split, m, memoire, maintenant, "l'unité a changé d'état d'elle-même")
        return
    if main["mode"] == ARRET:
        if programme != "CONFORT":
            main["hors_confort"] = True
        elif main.get("hors_confort") and cfg.get("reprise_confort"):
            rendre(split, m, memoire, maintenant, "une période Confort commence")
        return
    if programme in ABSENCES and main.get("present"):
        rendre(split, m, memoire, maintenant, "une absence commence")
    elif programme in ("CONFORT", "ECO"):
        main["present"] = True


def suivre_unite(split, m, etat, piece, ent, memoire, maintenant, rivale=False):
    """Reconnaît un ordre exécuté, un ordre perdu ou un geste de la personne (télécommande, application). `rivale` : une autre
    unité du groupe tourne dans un autre mode, celle-ci peut donc être en veille ; elle n'est alors pas déclarée en défaut."""
    vu = (etat.get("mode"), nombre(etat.get("consigne")))
    avant, m["vu"] = m.get("vu"), list(vu)
    if m.pop("coupee", False):
        avant = None         # retour d'une coupure : l'unité a pu redémarrer éteinte, personne n'y a touché
    if not ent["reel"]:
        m["main"] = m["ecart"] = m["reglage"] = None      # simulation : la personne pilote elle-même ses unités
        return
    m["simule"] = None
    ordre = m.get("ordre")
    delai = CONFIRMATION_MIN[bool(split.get("nuage"))]
    change = avant is not None and not meme_ordre(avant[0], avant[1], *vu)
    # Un ancien ordre qui ne s'est pas encore affiché peut arriver après un ordre plus récent : il vient de nous. S'il s'est déjà
    # affiché, le même état revu plus tard est un geste, sinon un arrêt à la main serait annulé. (Onecta relit une demi-minute
    # après chaque ordre : c'est la seule lecture en retard à craindre.)
    m["recents"] = [o for o in m.get("recents", []) if (minutes_depuis(o[0], maintenant) or 0.0) <= 2 * delai]
    age = minutes_depuis((ordre or {}).get("h"), maintenant)
    frais = age is not None and age < RELECTURE_MIN
    recents = [o for o in m["recents"] if frais or len(o) < 4]
    for o in m["recents"]:
        if len(o) < 4 and meme_ordre(o[1], o[2], *vu) and (o[1] != ARRET or avant is None or avant[0] != ARRET):
            o.append(True)
    if ordre and ordre.get("suivi") and change and not meme_ordre(ordre["mode"], ordre["consigne"], *vu) and (
            any([meme_ordre(o[1], o[2], *vu) for o in recents])
            or (frais and split.get("nuage") and ordre.get("avant") and meme_ordre(*ordre["avant"], *vu))):
        # L'état affiché date d'avant notre dernier ordre : lecture en retard, pas un geste. L'ordre est encore attendu.
        ordre["suivi"] = False
        if ordre_en_route(m, split, maintenant):
            return
        ordre["suivi"] = True
    if ordre and not ordre.get("suivi"):
        base = ordre.get("avant")
        if meme_ordre(ordre["mode"], ordre["consigne"], *vu):
            ordre["suivi"] = True
            m["alerte"] = False
        elif ordre_en_route(m, split, maintenant):
            return
        elif avant is None or base is None or meme_ordre(base[0], base[1], *vu):
            if ordre.get("essais", 1) >= 2 and not rivale:
                if accepter_arrondi(split, m, ordre, vu, memoire, maintenant, PAS_DEFAUT):
                    return
                if not m.get("alerte"):
                    journaliser(memoire, maintenant, "%s ne suit pas : ordre envoyé deux fois sans effet" % split["nom"])
                m["alerte"] = True
            ordre["perdu"] = True
            return
        elif accepter_arrondi(split, m, ordre, vu, memoire, maintenant):
            return
        elif vu[0] == ordre["mode"] and base[0] != vu[0]:
            ordre["perdu"] = True                        # le mode est passé, la température s'est perdue
            return
        else:
            change = True                                # ni l'état d'avant ni l'ordre : quelqu'un est intervenu entre-temps
    attendus = [(o[1], o[2]) for o in recents]
    if ordre and ordre.get("suivi"):
        attendus.append((ordre["mode"], ordre["consigne"] if ordre.get("obtenu") is None else ordre["obtenu"]))
    if change and not any([meme_ordre(a[0], a[1], *vu) for a in attendus]):
        noter_geste(split, m, ordre["mode"] if ordre else avant[0], vu, piece, memoire, maintenant)


def apprendre_correction(m, etat, piece, maintenant):
    """Écart entre l'air mesuré par l'unité et le thermomètre de la pièce, lissé, lu en marche réelle seulement."""
    mode = etat.get("mode")
    if mode != m.get("reel_mode"):
        m["reel_mode"], m["reel_depuis"] = mode, maintenant.isoformat()
    marche = minutes_depuis(m.get("reel_depuis"), maintenant)
    t_unite, t_piece = nombre(etat.get("temperature")), nombre(piece.get("temperature"))
    if mode not in (CHAUD, FROID) or t_unite is None or t_piece is None or marche is None or marche < CORRECTION_APRES_MIN:
        return
    derniere = minutes_depuis(m.get("correction_h"), maintenant)
    if derniere is not None and derniere < CORRECTION_PAS_MIN:
        return
    m["correction_h"] = maintenant.isoformat()
    ecart = max(CORRECTION_MIN_C, min(CORRECTION_MAX_C, t_unite - t_piece))
    corrections = m.setdefault("correction", {})
    ancien = nombre(corrections.get(mode))
    if ancien is not None:
        ecart = ancien + max(-CORRECTION_SAUT_C, min(CORRECTION_SAUT_C, CORRECTION_LISSAGE * (ecart - ancien)))
    corrections[mode] = round(ecart, 3)


def apprendre_vitesse(memoire, cle, temperature, en_froid, maintenant):
    """Vitesse de rafraîchissement de la pièce (°C/h), mesurée par tranches d'au moins une demi-heure de climatisation, tant
    que la pièce est au-dessus de sa cible : ensuite l'unité tient la température, ce n'est plus une descente."""
    suivi = memoire.setdefault("froid", {}).setdefault(cle, {})
    cible = nombre(suivi.get("cible"))
    if not en_froid or temperature is None or cible is None or temperature <= cible:
        suivi.pop("depart", None)
        return
    depart = suivi.get("depart")
    age = None if not depart else minutes_depuis(depart["h"], maintenant)
    if age is None or age > 90:
        suivi["depart"] = {"h": maintenant.isoformat(), "t": temperature}
    elif age >= 30:
        mesure = (depart["t"] - temperature) / (age / 60.0)
        mesure = max(VITESSE_FROID_BORNES[0], min(VITESSE_FROID_BORNES[1], mesure))
        ancienne = nombre(suivi.get("vitesse"))
        suivi["vitesse"] = round(mesure if ancienne is None else 0.7 * ancienne + 0.3 * mesure, 3)
        suivi["depart"] = {"h": maintenant.isoformat(), "t": temperature}


# ------------------------------------------------------------------ ventilation et climatisation sans effet
def regler_ventilation(cfg, m, etat, mode, ecart_cible, maintenant):
    """Vitesse à envoyer, ou None. La nuit, et seulement si la personne le demande : la vitesse la plus discrète, tant que la pièce
    reste près de sa cible (`ecart_cible` : °C qui manquent). Redoux ne part que d'une ventilation automatique et ne rend que ce
    qu'il a changé : une vitesse choisie à la main n'est jamais touchée."""
    vue, vitesses = etat.get("ventilation"), [str(v) for v in etat.get("ventilations") or []]
    nous, heure = m.get("vent"), maintenant.hour
    nuit = bool(cfg.get("nuit_discrete")) and (heure >= NUIT_DEBUT_H or heure < NUIT_FIN_H)
    if not nuit:
        m["vent_libre"] = False
    if mode not in (CHAUD, FROID) or vue is None or (nous and nous["mode"] != mode):
        return None
    if nous:
        age = minutes_depuis(nous["h"], maintenant)
        if vue == nous["mise"]:
            nous["vue"] = True
            if (not nuit or (ecart_cible is not None and ecart_cible > NUIT_LOIN_C)) and nous["avant"] in vitesses:
                m["vent"], m["vent_libre"] = None, nuit      # pièce loin de sa cible : pas d'aller-retour avant le matin
                return nous["avant"]
        elif nous.get("vue") or age is None or age > CONFIRMATION_MIN[True]:
            m["vent"], m["vent_libre"] = None, True      # changée à la main : plus rien jusqu'au matin
        return None
    discrete = next((v for v in vitesses if v.lower() in DISCRETES), None)
    if nuit and discrete and not m.get("vent_libre") and str(vue).lower() in ("auto", "automatic") \
            and ecart_cible is not None and ecart_cible < NUIT_PROCHE_C:
        m["vent"] = {"h": maintenant.isoformat(), "mode": mode, "avant": vue, "mise": discrete}
        return discrete
    return None


def climatisation_sans_effet(suivi, temperature, cible, en_froid, maintenant):
    """La climatisation tourne, la pièce reste à plus de 1 °C de la cible et ne baisse plus depuis SANS_EFFET_MIN."""
    if not en_froid or temperature is None or cible is None or temperature <= cible + ARRET_AU_DELA_C:
        suivi.pop("repere", None)
        return False
    repere = suivi.get("repere")
    age = minutes_depuis(repere["h"], maintenant) if repere else None
    if age is None or temperature <= repere["t"] - SANS_EFFET_C:
        suivi["repere"] = {"h": maintenant.isoformat(), "t": temperature}
        return False
    return age >= SANS_EFFET_MIN


# ------------------------------------------------------------------ un passage
def cycle(cfg, ent, memoire):
    maintenant = ent["maintenant"]
    jour = maintenant.date().isoformat()
    if memoire.get("jour") != jour:
        memoire["jour"], memoire["ordres_jour"] = jour, 0
    unites = memoire.setdefault("unites", {})
    groupes = memoire.setdefault("groupes", {})
    memoire.setdefault("froid", {})
    commandes, ventilations, publie, modes, suppl = [], [], {}, {}, 0
    pause = minutes_depuis(memoire.get("passage"), maintenant)
    memoire["passage"] = maintenant.isoformat()

    debut_minute = minutes_depuis((memoire.get("minute") or {}).get("h"), maintenant)
    if debut_minute is None or debut_minute >= 1.0:
        memoire["minute"] = {"h": maintenant.isoformat(), "n": 0}

    def rivale(entite):
        """Une autre unité du même groupe tourne dans une autre famille de mode que celle demandée à `entite`."""
        demande = ((unites.get(entite) or {}).get("ordre") or {}).get("mode")
        groupe = cfg["splits"][entite].get("groupe") or "1"
        return demande in (CHAUD, FROID) and any([
            e != entite and (s.get("groupe") or "1") == groupe and FAMILLE.get((ent["splits"].get(e) or {}).get("mode"), demande) != demande
            for e, s in cfg["splits"].items()])

    # 1. Ce que vit chaque unité, et ce que la personne a choisi.
    infos = {}
    for entite, split in cfg["splits"].items():
        m = unites.setdefault(entite, {})
        etat = ent["splits"].get(entite) or {}
        piece = ent["pieces"].get(split["piece"]) or {}
        disponible = bool(etat.get("disponible")) and etat.get("mode") not in (None, "unknown", "unavailable")
        if not disponible or (pause is not None and pause > COUPURE_MIN):
            m["coupee"] = True
        if not split.get("pilote", True):
            for cle in ("main", "ecart", "reglage", "manque", "ordre", "recents", "simule", "vu", "vent", "alerte"):
                m.pop(cle, None)                         # au retour du pilotage, rien de ce temps-là n'est pris pour un geste
        elif disponible:
            suivre_unite(split, m, etat, piece, ent, memoire, maintenant, rivale(entite))
            accorder_main(cfg, split, m, (etat.get("mode"), None), piece, ordre_en_route(m, split, maintenant), memoire, maintenant)
        mode, consigne = etat_reference(m, etat, ent["reel"])
        if disponible:
            apprendre_correction(m, etat, piece, maintenant)
            if mode != m.get("marche_mode"):
                m["marche_mode"], m["marche_depuis"] = mode, maintenant.isoformat()
        infos[entite] = {"m": m, "piece": piece, "disponible": disponible, "mode": mode, "consigne": consigne, "etat": etat,
                         "prevu": etat_prevu(m, split, etat, ent, maintenant) if disponible else (mode, consigne),
                         "marche_min": minutes_depuis(m.get("marche_depuis"), maintenant)}
    for cle, piece in ent["pieces"].items():
        en_froid = any([i["mode"] == FROID and cfg["splits"][e]["piece"] == cle for e, i in infos.items()])
        apprendre_vitesse(memoire, cle, nombre(piece.get("temperature")), en_froid and ent["reel"], maintenant)

    # 2. Un mode par groupe extérieur.
    for groupe in sorted({s.get("groupe") or "1" for s in cfg["splits"].values()}):
        membres = [e for e, s in cfg["splits"].items() if (s.get("groupe") or "1") == groupe]
        mem = groupes.setdefault(groupe, {})
        moyen = nombre(ent.get("dehors_moyen"))
        saison = moyen if moyen is not None else nombre(ent.get("dehors"))
        fraiche = saison is None or saison < DEHORS_SAISON_C       # par temps doux, une pièce trop rafraîchie n'appelle pas le chauffage
        pilotees = [e for e in membres if cfg["splits"][e].get("pilote", True)]
        froides = [e for e in pilotees if nombre(infos[e]["piece"].get("temperature")) is not None
                   and nombre(infos[e]["piece"]["temperature"]) < HORS_GEL_C and nombre(infos[e]["piece"].get("chaud")) is not None]
        for e in membres:
            main = infos[e]["m"].get("main")
            if main and (e in froides or (froides and main["mode"] not in (ARRET, CHAUD, VENTILATION))):
                rendre(cfg["splits"][e], infos[e]["m"], memoire, maintenant, "protection contre le gel")
        besoins = {}
        for e in membres:
            i, cle = infos[e], cfg["splits"][e]["piece"]
            m, split = i["m"], cfg["splits"][e]
            suivi = memoire["froid"].setdefault(cle, {})
            vitesse = nombre(suivi.get("vitesse")) or VITESSE_FROID_DEFAUT
            # L'écart choisi à la main se juge sur le mode réel de l'unité ; il décale ensuite ce que la pièce demande.
            actuel = i["prevu"][0]
            i["plage"] = {CHAUD: split.get("chaud") or PLAGE_CHAUD, FROID: split.get("froid") or PLAGE_FROID}
            i["pas"] = max(nombre(split.get("pas")) or PAS_DEFAUT, nombre(m.get("pas")) or 0.0)
            i["ecart"], i["attente"], i["remettre"] = 0.0, None, None
            if actuel in (CHAUD, FROID):
                correction = nombre((m.get("correction") or {}).get(actuel)) or 0.0
                i["ecart"], i["attente"], i["remettre"] = juger_reglage(
                    split, m, actuel, i["piece"], reference(cfg, i["piece"], actuel, suivi), correction, i["plage"][actuel], i["pas"],
                    memoire, maintenant)
            besoins[e] = {CHAUD: besoin_chaud(i["piece"], actuel == CHAUD, i["ecart"] if actuel == CHAUD else 0.0),
                          FROID: besoin_froid(cfg, i["piece"], actuel == FROID, vitesse, suivi, i["ecart"] if actuel == FROID else 0.0)}
            if e in pilotees:
                suivi["cible"] = besoins[e][FROID][0]
            else:
                besoins[e] = {CHAUD: (None, "pilotage éteint"), FROID: (None, "pilotage éteint")}
            t = nombre(i["piece"].get("temperature"))
            if t is None and besoins[e][CHAUD][0] is not None and moyen is not None and moyen >= DEHORS_SAISON_C:
                besoins[e][CHAUD] = (None, "thermomètre muet et temps doux : pas de chauffage")     # il bloquerait la clim
            # Une marche de quelques minutes (bouton pressé par erreur) ne compte pas : elle priverait la maison de chauffage 6 h.
            # Une marche décidée à la main non plus : le délai évite les allers-retours de Redoux, pas ceux de la personne.
            if i["mode"] in FAMILLE and i["marche_min"] is not None and i["marche_min"] >= MARCHE_MIN_MIN and not m.get("main"):
                mem.setdefault("derniere_marche", {})[FAMILLE[i["mode"]]] = maintenant.isoformat()

        def choisir():
            """Mode que Redoux choisirait seul, d'après les pièces dont l'unité n'est pas tenue à la main dans un autre état."""
            libres = [e for e in membres if (infos[e]["m"].get("main") or {}).get("mode") in (None, CHAUD, FROID)]
            return choisir_mode(mem, [e for e in libres if besoins[e][CHAUD][0] is not None],
                                [e for e in libres if besoins[e][FROID][0] is not None], bool(froides), ent, maintenant,
                                [FAMILLE.get(infos[e]["mode"]) for e in membres])

        mode, raison = choisir()
        # « Automatique » : la personne laisse le choix. Redoux met le mode qui convient, après le même délai que pour la température.
        for e in membres:
            main = infos[e]["m"].get("main")
            if not main or main["mode"] not in AUTOMATIQUES:
                continue
            choisi = mode or (CHAUD if fraiche else FROID)
            age = minutes_depuis(main["h"], maintenant)
            if reference(cfg, infos[e]["piece"], choisi) is None:
                main["attend"] = None                    # ni chauffage ni climatisation à régler : elle reste à la personne
            elif age is not None and age < ATTENTE_MAIN_MIN:
                main["attend"] = ATTENTE_MAIN_MIN - age
            else:
                main["mode"], infos[e]["m"]["reglage"] = choisi, None
                journaliser(memoire, maintenant, "%s : mode automatique choisi à la main, Redoux la met en %s" % (
                    cfg["splits"][e]["nom"], NOM_MODE[choisi]))
        # Une unité réglée à la main impose son mode au groupe, sauf si d'autres pièces sont déjà servies dans le mode opposé : elle
        # attend alors en veille, comme le veut le fabricant.
        tenues = {e: FAMILLE[infos[e]["m"]["main"]["mode"]] for e in membres if (infos[e]["m"].get("main") or {}).get("mode") in FAMILLE}
        imposes, bloquees = set(tenues.values()), []
        if len(imposes) == 1:
            voulu = next(iter(imposes))
            oppose = FROID if voulu == CHAUD else CHAUD
            libres = [e for e in membres if (infos[e]["m"].get("main") or {}).get("mode") not in (ARRET, "dry", VENTILATION)
                      and besoins[e][oppose][0] is not None]
            if any([e not in tenues and FAMILLE.get(infos[e]["mode"]) == oppose for e in libres]):
                mode, raison = oppose, "les autres pièces en ont besoin ; l'unité mise en %s à la main attend" % NOM_MODE[voulu]
            else:
                mode, raison = voulu, "une unité est réglée à la main en %s" % NOM_MODE[voulu]
                bloquees = libres if fraiche == (oppose == CHAUD) else []
            for e in list(tenues):                       # Redoux aurait fait le même choix : il n'y a plus rien à respecter
                m = infos[e]["m"]
                if m["main"]["mode"] == mode and besoins[e][mode][0] is not None and choisir()[0] == mode \
                        and (mode == CHAUD or (cfg.get("clim") or {}).get("auto", True)):
                    m["main"] = None
        elif len(imposes) > 1:
            mode, raison = None, "deux unités réglées à la main dans des modes opposés"
        if not bloquees:
            mem["bloque"] = None
        elif (minutes_depuis(mem.get("bloque"), maintenant) or 0.0) >= CEDE_H * 60:
            mem["bloque"] = None
            for e in tenues:
                rendre(cfg["splits"][e], infos[e]["m"], memoire, maintenant, "des pièces attendent %s" % (
                    "le chauffage" if mode == FROID else "la fraîcheur"))
            tenues = {}
            mode, raison = choisir()
        elif not mem.get("bloque"):
            mem["bloque"] = maintenant.isoformat()
        if mode is not None and mode != mem.get("mode"):
            journaliser(memoire, maintenant, "Pompe à chaleur en %s : %s" % (NOM_MODE[mode], raison))
            mem["mode"] = mode
        modes[groupe] = {"mode": mode or ARRET, "raison": raison, "conflit": len(imposes) > 1}

        # Unités encore dans un autre mode, à arrêter avant d'allumer la première dans le nouveau. Une unité sourde, réglée à
        # la main ou en ventilation n'est pas attendue : l'attente serait sans fin.
        anciennes = [e for e in pilotees if mode and infos[e]["disponible"] and infos[e]["mode"] not in (ARRET, mode, VENTILATION)
                     and not infos[e]["m"].get("main") and not infos[e]["m"].get("alerte")]

        # 3. L'ordre de chaque unité.
        for e in membres:
            i, split, m = infos[e], cfg["splits"][e], infos[e]["m"]
            main, piece = m.get("main"), i["piece"]
            nuage = bool(split.get("nuage"))
            limite = ORDRES_JOUR_MAX[nuage]
            cible, motif = besoins[e][mode] if mode else (None, raison)
            if mode and cible is None and besoins[e][FROID if mode == CHAUD else CHAUD][0] is not None:
                motif = "le groupe est en %s : toutes les unités partagent le même mode" % NOM_MODE[mode]
            propre, retenu, attente = mode, None if e in pilotees else "pilotage éteint : cette unité est entièrement à vous", False
            if main and main["mode"] == ARRET:
                cible = None
                retenu = "arrêtée à la main %s : %s" % (depuis_quand(main["h"], maintenant), "Redoux la rallumera au prochain Confort"
                                                        if cfg.get("reprise_confort") else "Redoux attend que vous la rallumiez")
            elif main and main["mode"] in (CHAUD, FROID):
                propre = main["mode"]
                cible = reference(cfg, piece, propre, memoire["froid"].get(split["piece"]))
                motif = "réglée à la main"
                if cible is None:
                    retenu = "réglée à la main : Redoux n'y touche pas, %s" % (
                        "le chauffage est éteint" if propre == CHAUD else "la fonction Climatisation est éteinte")
                elif mode and propre != mode:
                    retenu = "réglée à la main ; en veille tant que les autres sont en %s" % NOM_MODE[mode]
                elif piece.get("fenetre") and not main.get("malgre_fenetre"):
                    cible, motif, main["suspendue"] = None, "fenêtre ouverte", True
                else:
                    cible += i["ecart"]
            elif main:
                cible = None
                retenu = "en mode automatique : Redoux choisit dans %d min" % math.ceil(main["attend"]) if main.get("attend") else (
                    "en %s à la main : Redoux n'y touche pas" % NOM_MODE.get(main["mode"], "mode automatique"))
            consigne = None
            if cible is not None and retenu is None:
                correction = nombre((m.get("correction") or {}).get(propre)) or 0.0
                en_place = i["prevu"][1] if i["remettre"] is None else i["remettre"]
                consigne = consigne_stable(cible + correction, en_place if i["prevu"][0] == propre else None,
                                           i["plage"][propre], i["pas"], propre, bool(m.get("ecart")))
            voulu = (propre if cible is not None else ARRET, consigne)
            oppose = mode is not None and not main and FAMILLE.get(i["mode"], mode) != mode       # imposerait son mode aux autres
            # Fonction Climatisation éteinte : une unité au froid ou en ventilation appartient à la personne, tant qu'aucune pièce du
            # groupe ne demande de chauffage.
            a_la_personne = voulu[0] == ARRET and i["mode"] in (FROID, "dry", VENTILATION) and not (cfg.get("clim") or {}).get("active") \
                and (not fraiche or all([besoins[x][CHAUD][0] is None for x in membres]))
            if cible is not None and retenu is None and i["prevu"][0] != propre and (
                    any([a != e for a in anciennes]) or (oppose and i["prevu"][0] == ARRET)):
                # Tout l'ancien mode s'arrête d'abord ; une unité qui tourne encore s'arrête aussi avant de repartir.
                attente = i["mode"] == ARRET or i["prevu"][0] == ARRET
                if not attente:
                    voulu, consigne, motif = (ARRET, None), None, "avant de passer en %s" % NOM_MODE[mode]
            urgent = (voulu[0] == ARRET and bool(piece.get("fenetre"))) or (bool(froides) and voulu[0] == CHAUD) or oppose
            cout = appels_de(i["mode"], voulu)
            depuis_ordre = minutes_depuis((m.get("ordre") or {}).get("h"), maintenant)
            perdu = bool((m.get("ordre") or {}).get("perdu"))
            puissance = i["etat"].get("prereglage") == "boost"
            if not puissance:
                m["puissance"] = None
            elif not m.get("puissance"):
                m["puissance"] = maintenant.isoformat()
            vacances = i["etat"].get("prereglage") == "away"
            if not i["disponible"]:
                retenu = "unité injoignable"
            elif not piece:
                retenu = "pièce sans mesure ni demande : l'unité reste comme elle est"
            elif vacances and not froides:
                retenu = "le mode vacances du fabricant est allumé : Redoux attend"
            elif retenu is not None:
                pass
            elif a_la_personne:
                retenu = "la fonction Climatisation est éteinte : Redoux n'y touche pas"
            elif meme_ordre(voulu[0], voulu[1], *i["prevu"]):
                retenu = ""
            elif puissance and not urgent and (minutes_depuis(m["puissance"], maintenant) or 0.0) < PUISSANCE_MAX_MIN:
                retenu = "puissance maximale demandée à la main : Redoux attend la fin"
            elif i["attente"] is not None and voulu[0] == i["prevu"][0]:
                retenu = "%s °C choisis à la main : retour à %s °C dans %d min" % (
                    degres(i["prevu"][1]), degres(voulu[1]), math.ceil(i["attente"]))
            elif attente:
                retenu = "attend l'arrêt des unités de l'ancien mode"
            elif perdu and (m["ordre"].get("essais", 1) >= 2) and meme_ordre(voulu[0], voulu[1], m["ordre"]["mode"], m["ordre"]["consigne"]) \
                    and depuis_ordre is not None and depuis_ordre < NOUVEL_ESSAI_MIN:
                retenu = "l'unité ne suit pas, nouvel essai dans %d min" % (NOUVEL_ESSAI_MIN - depuis_ordre)
            elif depuis_ordre is not None and depuis_ordre < ENTRE_ORDRES_MIN[nuage] and not urgent:
                retenu = "un ordre vient d'être envoyé"
            elif voulu[0] != i["prevu"][0] and i["marche_min"] is not None and i["marche_min"] < MARCHE_MIN_MIN and not urgent and m.get("ordre"):
                retenu = "l'unité vient de changer d'état"
            elif memoire["ordres_jour"] + suppl + cout > limite - (0 if urgent else RESERVE_ORDRES):
                retenu = "nombre d'ordres du jour atteint"
            elif nuage and memoire["minute"]["n"] + cout > APPELS_MINUTE_MAX:
                retenu = "ordre envoyé dans une minute"
            if retenu is None:
                essais = m["ordre"].get("essais", 1) + 1 if perdu and meme_ordre(voulu[0], voulu[1], m["ordre"]["mode"], m["ordre"]["consigne"]) else 1
                texte = "%s : %s" % (split["nom"], "arrêt, %s" % motif if voulu[0] == ARRET else
                                     "%s à %s °C, %s" % (NOM_MODE[voulu[0]], degres(voulu[1]), motif))
                memoire["ordres_jour"] += 1
                memoire["minute"]["n"] += cout
                if ent["reel"]:
                    suppl += cout - 1                    # la colle les comptera en les envoyant
                    commandes.append((e, {"mode": voulu[0], "consigne": voulu[1]}))
                    m["ordre"] = {"h": maintenant.isoformat(), "mode": voulu[0], "consigne": voulu[1], "essais": min(essais, 2),
                                  "avant": [i["mode"], i["consigne"]]}
                    m["recents"] = m.get("recents", [])[-4:] + [[maintenant.isoformat(), voulu[0], voulu[1]]]
                    journaliser(memoire, maintenant, texte)
                else:
                    memoire["ordres_jour"] += cout - 1
                    m["ordre"] = {"h": maintenant.isoformat(), "mode": voulu[0], "consigne": voulu[1], "suivi": True, "avant": None}
                    m["simule"] = {"mode": voulu[0], "consigne": voulu[1]}
                    journaliser(memoire, maintenant, "Aurait réglé " + texte)
            elif e in pilotees and i["disponible"] and ent["reel"] and not puissance and not vacances and ordre_en_route(m, split, maintenant) is None:
                # Aucun autre ordre pour cette unité : sa ventilation peut suivre la nuit.
                t = nombre(piece.get("temperature"))
                manque = None if t is None or cible is None else (cible - t if i["mode"] == CHAUD else t - cible)
                if memoire["ordres_jour"] + suppl + 1 <= limite - RESERVE_ORDRES:
                    vitesse_voulue = regler_ventilation(cfg, m, i["etat"], i["mode"], manque, maintenant)
                    if vitesse_voulue is not None:
                        memoire["ordres_jour"] += 1
                        ventilations.append((e, vitesse_voulue))
                        journaliser(memoire, maintenant, "%s : ventilation %s" % (
                            split["nom"], "discrète pour la nuit" if m.get("vent") else "de nouveau automatique"))
            # Pièce qui a besoin de chauffage, mais dont l'unité est tenue à la main dans un état qui ne chauffe pas.
            if main and main["mode"] != CHAUD and besoins[e][CHAUD][0] is not None and fraiche:
                m["manque"] = m.get("manque") or maintenant.isoformat()
            else:
                m["manque"] = None
            suivi = memoire["froid"].get(split["piece"], {})
            en_veille = mode is not None and i["mode"] in FAMILLE and FAMILLE[i["mode"]] != mode
            publie[e] = {"nom": split["nom"], "piece": split["piece"], "groupe": groupe, "etat": i["mode"], "voulu": voulu[0], "consigne": voulu[1],
                         "cible": cible, "raison": retenu or motif, "ne_suit_pas": bool(m.get("alerte")), "main": main and main["mode"], "pilote": e in pilotees,
                         "ecart": i["ecart"], "disponible": i["disponible"], "correction": dict(m.get("correction") or {}),
                         "oubliee": (minutes_depuis(m.get("manque"), maintenant) or 0.0) >= RAPPEL_MAIN_H * 60,
                         "vacances": bool(vacances and i["disponible"] and e in pilotees),
                         "sans_effet": climatisation_sans_effet(suivi, nombre(piece.get("temperature")), cible, i["mode"] == FROID and ent["reel"]
                                                                and i["disponible"] and not en_veille, maintenant)}
    # Les arrêts partent d'abord : une unité dans l'ancien mode met les autres en veille.
    commandes.sort(key=lambda c: c[1]["mode"] != ARRET)
    return commandes, {"groupes": modes, "unites": publie, "ordres_jour": memoire["ordres_jour"], "reel": ent["reel"],
                       "ventilations": ventilations}


def rendre_tout(cfg, memoire, maintenant):
    """Bouton « Rendre la main à Redoux » : tout ce qui a été choisi à la main est oublié."""
    for entite, split in cfg["splits"].items():
        m = (memoire.get("unites") or {}).get(entite)
        if m:
            rendre(split, m, memoire, maintenant, "à votre demande")
            m["vent_libre"] = False
