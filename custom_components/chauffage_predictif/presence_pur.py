"""Présence et Confort temporaire, zone par zone : décisions PURES (ni Home Assistant, ni entrée-sortie, ni horloge).

Le moteur ne connaît que le programme. Quand quelqu'un est là en dehors des heures de Confort, ou demande du Confort, ce module
ajoute une période Confort à ce que le moteur lit dans le calendrier (`appliquer`). Rien n'est écrit dans aucun calendrier.

Deux demandes par zone, indépendantes :
- « bouton » : Confort demandé par la personne, pour une durée. Il passe avant tout, absence comprise ;
- « presence » : quelqu'un est sur place. La journée se partage au PIVOT (14 h) :
    le matin, Confort jusqu'à 14 h ; l'après-midi, jusqu'au Confort du soir, qu'il rejoint d'un seul tenant.
  Dans l'heure qui précède le pivot, une présence compte pour l'après-midi : chauffer moins d'une heure ne sert à rien.

Preuves de présence, toujours sur place :
- une action (volet, interrupteur) : une seule suffit. La colle écarte ce que commande Home Assistant, une application ou une
  automatisation ; ici on écarte en plus un appareil qui agit chaque jour à la même minute (`habituelle`) : c'est une horloge ;
- un capteur : actif 5 minutes sans arrêt, ou deux détections espacées de 5 minutes en une demi-heure. Un passage bref ne compte pas.

Rien ne se déclenche : pendant un Confort ; dans la demi-heure qui suit un Confort (la personne s'en va) ; la nuit ; après le Confort
du soir ; dans l'heure qui précède un Confort (il est déjà préparé) ; pendant une absence du programme, sauf réglage contraire ; ni
quand toutes les personnes suivies sont sorties.

Périodes : [(début, fin, mode)], dates-heures avec fuseau ; modes CONFORT, ECO, ABSENT, HORS_GEL. Mémoire en JSON :
  zones {code: {bouton, presence : {debut, fin} ou None, refus ("AAAA-MM-JJ:matin"), confort [début, fin] du dernier Confort vu,
         capteurs {entité: début}, detections [instants], pourquoi}}, actions {entité: [instants]}, vide_depuis, journal."""
import unicodedata
from datetime import datetime, timedelta

MODES = {"CONFORT": "CONFORT", "ECO": "ECO", "ABSENT": "ABSENT", "HORSGEL": "HORS_GEL"}
MODES_BAS = ("ABSENT", "HORS_GEL")
RANG = {"HORS_GEL": 4, "ABSENT": 3, "CONFORT": 2, "ECO": 1}

PIVOT_DEFAUT_H = 14.0
MARGE_DEFAUT_MIN = 30.0
JOUR_DEBUT_H, SOIR_H = 6.0, 18.0          # ni la nuit, ni après un Confort qui a fini le soir
SANS_SOIR_FIN_H, SANS_SOIR_DERNIER_H = 22.0, 20.0      # aucun Confort prévu le soir : fin à 22 h, plus rien après 20 h
AVANT_PIVOT_H = 1.0                       # dans l'heure avant le pivot, on est déjà dans l'après-midi
AVANT_CONFORT_H = 1.0
JOINTURE = timedelta(hours=1)             # un Confort qui reprend moins d'une heure après est rejoint, sans arrêt du chauffage

CAPTEUR_CONTINU_MIN = 5.0
CAPTEUR_ECART_MIN, CAPTEUR_FENETRE_MIN = 5.0, 30.0
MAISON_VIDE_MIN = 15.0
HORLOGE_ECART_MIN, HORLOGE_JOURS, HORLOGE_FOIS = 2.0, 7, 3
DUREES = {"plancher": 4.0}                # une dalle met des heures à répondre : deux heures n'y feraient presque rien
DUREE_DEFAUT_H, DUREE_MIN_H, DUREE_MAX_H = 2.0, 1.0, 12.0
JOURNAL_TAILLE = 30


# ------------------------------------------------------------------ programme
def mode_du_titre(titre, codes):
    """(code de zone, mode) d'un titre « Z1 - Éco », ou None ; mêmes règles que le moteur (un banc le vérifie)."""
    texte = str(titre or "").upper().strip()
    for tiret in ("–", "—", "−"):
        texte = texte.replace(tiret, "-")
    zone, separateur, reste = texte.partition("-")
    sans_accent = "".join(c for c in unicodedata.normalize("NFKD", reste) if not unicodedata.combining(c))
    mode = MODES.get(sans_accent.replace("-", "").replace("_", "").replace(" ", ""))
    return (zone.strip(), mode) if separateur and mode and zone.strip() in codes else None


def instant(valeur, fuseau):
    """Date-heure d'un événement ; un jour entier commence à minuit. None si illisible."""
    try:
        d = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (d.replace(tzinfo=fuseau) if d.tzinfo is None else d).astimezone(fuseau)


def periodes(evenements, codes, fuseau):
    """{code: [(début, fin, mode)]} des événements lisibles, dans l'ordre."""
    res = {code: [] for code in codes}
    for e in evenements or []:
        lu = mode_du_titre(e.get("summary"), codes) if isinstance(e, dict) else None
        if lu:
            debut, fin = instant(e.get("start"), fuseau), instant(e.get("end"), fuseau)
            if debut is not None and fin is not None and debut < fin:
                res[lu[0]].append((debut, fin, lu[1]))
    for liste in res.values():
        liste.sort(key=lambda p: p[0])
    return res


def mode_a(liste, h):
    """Mode retenu par le moteur à cet instant ; None : rien de prévu."""
    actifs = [mode for debut, fin, mode in liste if debut <= h < fin]
    return max(actifs, key=RANG.get) if actifs else None


def rejoindre(liste, fin):
    """Fin d'une demande, prolongée jusqu'au bout du Confort prévu qu'elle touche ou approche : le moteur voit une seule période."""
    encore = True
    while encore:
        encore = False
        for debut, bout, mode in liste:
            if mode == "CONFORT" and debut <= fin + JOINTURE and bout > fin and mode_a(liste, max(debut, min(fin, bout))) == "CONFORT":
                fin, encore = bout, True
    return fin


def a_l_heure(h, heure):
    minutes = int(round(heure * 60))
    return h.replace(hour=minutes // 60, minute=minutes % 60, second=0, microsecond=0)


def demi_journee(h, pivot):
    return "matin" if h < a_l_heure(h, pivot) - timedelta(hours=AVANT_PIVOT_H) else "apresmidi"


def fenetre(liste, h, dernier, pivot=PIVOT_DEFAUT_H, marge_min=MARGE_DEFAUT_MIN, meme_absent=False):
    """(fin du Confort de présence, "") si une présence compte en ce moment, sinon (None, pourquoi). `dernier` : [début, fin] du
    dernier Confort prévu déjà vu, ou None (le calendrier ne rend pas le passé)."""
    mode = mode_a(liste, h)
    if not liste:
        return None, "programme inconnu"
    if mode == "CONFORT":
        return None, "déjà en Confort"
    if mode in MODES_BAS and not meme_absent:
        return None, "absence au programme"
    if h < a_l_heure(h, JOUR_DEBUT_H):
        return None, "la nuit"
    if dernier and h < dernier[1] + timedelta(minutes=marge_min) and h >= dernier[1]:
        return None, "le Confort vient de finir"
    suivants = [(debut, fin) for debut, fin, m in liste if m == "CONFORT" and debut > h and mode_a(liste, debut) == "CONFORT"]
    if suivants and suivants[0][0] - h <= timedelta(hours=AVANT_CONFORT_H):
        return None, "le Confort est déjà préparé"
    if demi_journee(h, pivot) == "matin":
        return rejoindre(liste, a_l_heure(h, pivot)), ""
    du_soir = [s for s in suivants if s[0].date() == h.date()]
    if du_soir:
        return rejoindre(liste, du_soir[0][1]), ""
    if dernier and dernier[1].date() == h.date() and dernier[1] >= a_l_heure(h, SOIR_H):
        return None, "la soirée est finie"
    if h >= a_l_heure(h, SANS_SOIR_DERNIER_H):
        return None, "la journée est finie"
    return a_l_heure(h, SANS_SOIR_FIN_H), ""


# ------------------------------------------------------------------ mémoire
def memoire_zone(memoire, code):
    vide = {"bouton": None, "presence": None, "refus": None, "confort": None, "capteurs": {}, "detections": [], "pourquoi": ""}
    zone = memoire.setdefault("zones", {}).setdefault(code, {})
    for cle, valeur in vide.items():
        zone.setdefault(cle, valeur)
    return zone


def _lire(texte, fuseau):
    return instant(texte, fuseau) if texte else None


def noter(memoire, h, texte):
    journal = memoire.setdefault("journal", [])
    journal.append(h.strftime("%d/%m %H:%M ") + texte)
    del journal[:-JOURNAL_TAILLE]


def heure(h, maintenant):
    """« 14 h », « 22 h 30 », « demain à 8 h »."""
    texte = "%d h%s" % (h.hour, " %02d" % h.minute if h.minute else "")
    return texte if h.date() == maintenant.date() else ("demain à " if (h.date() - maintenant.date()).days == 1 else h.strftime("le %d/%m à ")) + texte


def active(zone, quoi, h):
    """La demande si elle court encore, sinon None (et elle est oubliée)."""
    d = zone.get(quoi)
    fin = _lire(d["fin"], h.tzinfo) if d else None
    if d and (fin is None or fin <= h):
        zone[quoi] = None
        return None
    return d


# ------------------------------------------------------------------ demandes
def demander_confort(memoire, code, nom, h, duree_h, liste):
    """Bouton : Confort pour `duree_h`. Rend l'heure de fin."""
    zone = memoire_zone(memoire, code)
    fin = rejoindre(liste, h + timedelta(hours=max(DUREE_MIN_H, min(DUREE_MAX_H, duree_h))))
    zone["bouton"], zone["refus"] = {"debut": h.isoformat(), "fin": fin.isoformat()}, None
    noter(memoire, h, "%s : Confort demandé jusqu'à %s" % (nom, heure(fin, h)))
    return fin


def annuler(memoire, code, nom, h, pivot=PIVOT_DEFAUT_H):
    """La personne arrête le Confort temporaire : une présence ne le relance pas dans la même demi-journée."""
    zone = memoire_zone(memoire, code)
    if not (active(zone, "bouton", h) or active(zone, "presence", h)):
        return                                       # rien à arrêter : une scène « tout éteindre » n'est pas un refus
    noter(memoire, h, "%s : Confort temporaire arrêté" % nom)
    zone["bouton"] = zone["presence"] = None
    zone["refus"] = "%s:%s" % (h.date().isoformat(), demi_journee(h, pivot))


def habituelle(memoire, entite, h):
    """Note l'action et dit si cet appareil agit à cette minute presque chaque jour : une horloge, pas une personne."""
    passees = [x for x in (_lire(t, h.tzinfo) for t in memoire.setdefault("actions", {}).get(entite, []))
               if x is not None and timedelta(0) <= h - x < timedelta(days=HORLOGE_JOURS)]
    minute = h.hour * 60 + h.minute + h.second / 60.0
    memes = {x.date() for x in passees if x.date() != h.date() and abs(x.hour * 60 + x.minute + x.second / 60.0 - minute) <= HORLOGE_ECART_MIN}
    memoire["actions"][entite] = [x.isoformat() for x in passees][-30:] + [h.isoformat()]
    return len(memes) >= HORLOGE_FOIS


def _presence(memoire, code, nom, h, liste, reglages, preuve):
    zone = memoire_zone(memoire, code)
    dernier = [_lire(x, h.tzinfo) for x in zone["confort"]] if zone["confort"] else None
    pivot = reglages.get("pivot", PIVOT_DEFAUT_H)
    fin, pourquoi = fenetre(liste, h, dernier if dernier and None not in dernier else None, pivot,
                            reglages.get("marge_min", MARGE_DEFAUT_MIN), reglages.get("meme_absent", False))
    if fin is not None and zone["refus"] == "%s:%s" % (h.date().isoformat(), demi_journee(h, pivot)):
        fin, pourquoi = None, "arrêté par vous pour cette demi-journée"
    if fin is not None and maison_vide(memoire, h):
        fin, pourquoi = None, "tout le monde est sorti"
    zone["pourquoi"] = pourquoi
    if fin is None or preuve is None:
        return False
    actuelle = active(zone, "presence", h)
    # Quelqu'un déjà là le matin est servi jusqu'au pivot : c'est après, seulement, que l'on voit s'il est resté.
    if actuelle and (_lire(actuelle["fin"], h.tzinfo) >= fin or h < a_l_heure(h, pivot)):
        return False
    zone["presence"] = {"debut": actuelle["debut"] if actuelle else h.isoformat(), "fin": fin.isoformat(), "preuve": preuve}
    noter(memoire, h, "%s : présence (%s), Confort jusqu'à %s" % (nom, preuve, heure(fin, h)))
    return True


def action(memoire, code, nom, h, liste, reglages, entite, preuve):
    """Un appareil de la zone vient d'être manœuvré sur place. Vrai si une demande naît ou s'allonge."""
    if habituelle(memoire, entite, h):
        noter(memoire, h, "%s : %s, à la même heure chaque jour : une horloge, pas une présence" % (nom, preuve))
        return False
    return _presence(memoire, code, nom, h, liste, reglages, preuve)


def maison_vide(memoire, h):
    depuis = _lire(memoire.get("vide_depuis"), h.tzinfo)
    return depuis is not None and h - depuis >= timedelta(minutes=MAISON_VIDE_MIN)


def _preuve_capteurs(zone, h, actifs):
    """Texte de la preuve si les capteurs de la zone montrent une vraie présence, sinon None. `actifs` : entités actives."""
    limite = h - timedelta(minutes=CAPTEUR_FENETRE_MIN)
    detections = [x for x in (_lire(t, h.tzinfo) for t in zone["detections"]) if x is not None and limite <= x <= h]
    for entite in actifs:
        if entite not in zone["capteurs"]:
            zone["capteurs"][entite] = h.isoformat()
            if not detections or h - detections[-1] >= timedelta(minutes=CAPTEUR_ECART_MIN):
                detections.append(h)
    zone["capteurs"] = {e: t for e, t in zone["capteurs"].items() if e in actifs}
    zone["detections"] = [x.isoformat() for x in detections]
    continus = [t for t in (_lire(x, h.tzinfo) for x in zone["capteurs"].values()) if t is not None
                and h - t >= timedelta(minutes=CAPTEUR_CONTINU_MIN)]
    return "capteur de présence" if continus or len(detections) >= 2 else None


def passer(memoire, h, programme, noms, reglages, capteurs, personnes):
    """Un passage (une fois par minute, et à chaque capteur). `programme` : {code: périodes} sans nos ajouts, ou None s'il n'a pas
    encore été lu ; `capteurs` : {code: entités actives} ; `personnes` : True (quelqu'un), False (tous sortis), None (inconnu).
    Rend vrai si le programme vu par le moteur doit changer."""
    change = False
    if personnes is False:
        memoire["vide_depuis"] = memoire.get("vide_depuis") or h.isoformat()
    else:
        memoire["vide_depuis"] = None
    if programme is None:
        return False
    for code, liste in programme.items():
        zone, nom = memoire_zone(memoire, code), noms.get(code, code)
        for debut, fin, mode in liste:
            if mode == "CONFORT" and debut <= h < fin and mode_a(liste, h) == "CONFORT":
                zone["confort"] = [debut.isoformat(), fin.isoformat()]
        for quoi in ("bouton", "presence"):
            if zone[quoi] and active(zone, quoi, h) is None:
                noter(memoire, h, "%s : fin du Confort temporaire" % nom)
                change = True
        if not reglages.get("active"):
            if zone["presence"]:
                zone["presence"], change = None, True
            zone["pourquoi"] = "détection éteinte"
            continue
        if zone["presence"] and maison_vide(memoire, h):
            zone["presence"], change = None, True
            noter(memoire, h, "%s : tout le monde est sorti, retour au programme" % nom)
        if zone["presence"] and mode_a(liste, h) in MODES_BAS and not reglages.get("meme_absent"):
            zone["presence"], change = None, True
            noter(memoire, h, "%s : une absence commence, retour au programme" % nom)
        preuve = _preuve_capteurs(zone, h, capteurs.get(code) or [])
        change = _presence(memoire, code, nom, h, liste, reglages, preuve) or change
        if zone["pourquoi"] == "le Confort vient de finir":
            # Un capteur actif pendant le départ ne prouve rien : le compte repart quand la marge est passée.
            zone["capteurs"], zone["detections"] = {}, []
    return change


# ------------------------------------------------------------------ ce que lit le moteur
def demandes(memoire, h):
    """{code: (début, fin)} des Conforts temporaires en cours."""
    res = {}
    for code, zone in (memoire.get("zones") or {}).items():
        for quoi in ("presence", "bouton"):
            d = zone.get(quoi)
            debut, fin = (_lire(d["debut"], h.tzinfo), _lire(d["fin"], h.tzinfo)) if d else (None, None)
            if debut is not None and fin is not None and fin > h:
                autre = res.get(code)
                res[code] = (debut, fin) if not autre else (min(debut, autre[0]), max(fin, autre[1]))
    return res


def appliquer(evenements, codes, memoire, h):
    """Événements du calendrier complétés : une période Confort par demande en cours. Une absence ou un hors-gel qui la recouvre
    est coupé pendant ce temps, sinon le moteur le garderait. Les événements reçus ne sont jamais modifiés."""
    voulues = {c: d for c, d in demandes(memoire, h).items() if c in codes}
    if not voulues:
        return evenements
    res = []
    for e in evenements or []:
        lu = mode_du_titre(e.get("summary"), codes) if isinstance(e, dict) else None
        d = voulues.get(lu[0]) if lu and lu[1] in MODES_BAS else None
        debut, fin = (instant(e.get("start"), h.tzinfo), instant(e.get("end"), h.tzinfo)) if d else (None, None)
        if d is None or debut is None or fin is None or fin <= d[0] or debut >= d[1]:
            res.append(e)
            continue
        if debut < d[0]:
            res.append(dict(e, end=d[0].isoformat()))
        if fin > d[1]:
            res.append(dict(e, start=d[1].isoformat()))
    for code, (debut, fin) in voulues.items():
        res.append({"summary": code + " - Confort", "start": debut.isoformat(), "end": fin.isoformat()})
    return res


def texte_zone(memoire, code, h):
    """Une phrase pour le panneau."""
    zone = memoire_zone(memoire, code)
    fins = [(_lire(zone[q]["fin"], h.tzinfo), q) for q in ("bouton", "presence") if active(zone, q, h)]
    if fins:
        fin, quoi = max(fins)
        origine = "à votre demande" if quoi == "bouton" else zone["presence"].get("preuve") or "présence"
        return "Confort jusqu'à %s (%s)" % (heure(fin, h), origine)
    return "Suit le programme" + (" : " + zone["pourquoi"] if zone["pourquoi"] else "")
