"""Aérer de quand à quand (module PUR) : un créneau annoncé, puis « ouvrez maintenant » vérifié sur les mesures.

Les instants sont des secondes (temps universel) ; `tz` donne l'heure locale. La mémoire `mem` se garde en JSON :
  creneau        {debut, fin, ouvert, ouvrir_dit, annonce (début annoncé), dit_le (quand), retard, ferme_dit, fin_dite, corrige, pieces, vide,
                 bout, finie} ou None
  favorable      premier relevé qui permet d'ouvrir ; un second, au moins 10 min après, est exigé
  dernier_fin    fin du créneau précédent (un sursaut de fraîcheur juste après n'en ouvre pas un autre)
  annonce_jour   jour local de la dernière annonce faite avant l'heure du soir
  soir           {jour, genre, debut, fin, corrige, relu} : ce que le message du soir a dit
  chaleur        dernier instant où une forte chaleur était prévue
Chaque soir utile, à l'heure choisie, une prévision donne l'heure d'ouverture et l'heure de fermeture, même si
elles tombent dans la nuit. Les alertes, elles, partent sur le moment, sauf pendant les heures désactivées. `passer` fait avancer cet état et rend les messages à envoyer. L'heure estimée ne suffit jamais pour
dire d'ouvrir.

Un conseil n'est pas un fait : « ouvert » veut dire « il a été conseillé d'ouvrir », rien ne dit que la personne l'a fait, ni
toute la nuit, ni partout. Tous les calculs repartent des mesures, et `suivre_piece` regarde après coup si la pièce a vraiment
été aérée. Une pièce qui ne l'est jamais ne compte plus dans les heures de la maison. Aucun conseil quand la climatisation
tourne ou vient de tourner.

Voir venir la chaleur : une pièce qui ne dépasse sa limite que dans plusieurs jours est aérée dès cette nuit seulement s'il doit lui
rester de cette fraîcheur ce jour-là. Une maison la perd peu à peu, chacune à sa vitesse : aérer une semaine trop tôt ne sert à rien."""
import math
from datetime import datetime, timedelta, timezone

from . import protection_coeur as coeur

MINUTE, HEURE = 60.0, 3600.0
QUART = 15 * MINUTE
MATIN_H = 7.0                                # fin de la nuit
ANNONCE_MIN, ANNONCE_MAX = 17.0, 23.0        # heure de la prévision du soir
# Avant la fin de la soirée (`fin_de_soiree`), en heures :
DERNIER_PASSAGE = 1 / 6                      # un calcul toutes les 5 min tombe encore avant la nuit
SANS_REPONSE = 0.25                          # jusque-là on espère encore les prévisions et les thermomètres
CORRECTION = 1 / 3                           # une seule correction, la plus tardive possible
CORRECTION_S = 30 * MINUTE
CHALEUR_S = 36 * HEURE
RECENT_DEHORS_S, RECENT_DEDANS_S = 30 * MINUTE, 60 * MINUTE
ENTRE_RELEVES_S = 10 * MINUTE
ECART_METEO_C = 3.0                          # sans thermomètre extérieur, on demande un degré de plus
SOLEIL_SUR_CAPTEUR_C = 4.0
RETARD_S = HEURE
PREVENIR_AVANT_S = 35 * MINUTE                # prévision au moins 30 min avant d'ouvrir : un passage a lieu toutes les 5 min
FIN_AVANCEE_S = HEURE
RAPPEL_S = 30 * MINUTE
DISPARU_S = 30 * MINUTE
REPOS_S = 3 * HEURE
APPRENDRE_S = 3 * HEURE
TROU_S = 15 * MINUTE
ANTICIPER_H = 7 * 24                          # jusqu'où l'on cherche une chaleur à venir
RESTE_MIN_C = 0.5                             # °C de fraîcheur qui doivent rester quand elle arrive
OMBRE_C = 1.0                                 # au-delà de l'horizon, les volets pilotés sont supposés fermés à ce point de la limite
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
REFERMER_VISIBLE_S = 2 * HEURE                # « refermez » reste visible deux heures sur le téléphone
VENT_FORT, RAFALE_FORTE = 40.0, 60.0         # km/h
PLUIE = ("rainy", "pouring", "snowy", "snowy-rainy", "hail")
ORAGE = ("lightning", "lightning-rainy")
INTEMPERIES_EN_COURS = ("pouring", "hail") + ORAGE


# ------------------------------------------------------------------ calcul du créneau
def _croisement(avant, apres):
    """Part du pas (0 à 1) où une grandeur passe de négative à positive."""
    return 1.0 if apres <= avant else max(0.0, min(1.0, -avant / (apres - avant)))


def affiner(plan, temperature, serie, dehors, modele, limite, k_aeration):
    """Début et fin à la minute au lieu de la demi-heure : sans cela, l'heure annoncée avancerait et reculerait à chaque
    calcul. Ajoute `fraiche` : la fin vient de ce que la pièce est assez fraîche, et non de l'air extérieur."""
    if plan["debut"] is None:
        return plan
    pas = coeur.PAS_H
    e = int(round(plan["debut"] / pas))
    debut = plan["debut"]
    if e:
        def ecart(i):
            return (serie[i - 1] if i else temperature) - coeur.ECART_AERER_C - dehors[i]
        debut = (e - 0.5 + _croisement(ecart(e - 1), ecart(e))) * pas
    fin, t = int(round(plan["fin"] / pas)), serie[e - 1] if e else temperature
    ventilee = dict(modele, k=modele["k"] + k_aeration)
    precedente = t
    for i in range(e, fin):
        precedente, t = t, coeur.simuler(t, ventilee, [dehors[i]], [0.0])[0]
    sol = limite - coeur.FRAICHEUR_SUFFISANTE_C
    fraiche = t <= sol
    bout = plan["fin"]
    if fin > e and fraiche:
        bout = (fin - 1 + _croisement(sol - precedente, sol - t)) * pas
    elif fin > e and fin < len(dehors):
        def rattrape(i, dedans):
            return dehors[i] - dedans + coeur.ECART_FERMER_C
        bout = (fin - 0.5 + _croisement(rattrape(fin - 1, precedente), rattrape(fin, t))) * pas
    return dict(plan, debut=debut, fin=max(debut, bout), fraiche=fraiche)


def suite_meteo(points, moment, latitude, longitude):
    """[(°C dehors, nuages %, hauteur, azimut du soleil)] de chaque pas après l'horizon, jusqu'au dernier point connu. `points` :
    [(heures depuis maintenant, °C, nuages ou None)]."""
    points, suite = sorted([p for p in points or [] if p[1] is not None], key=lambda p: p[0]), []
    if not points:
        return suite
    depart = moment.astimezone(timezone.utc)
    for e in range(coeur.ETAPES, int(min(ANTICIPER_H, points[-1][0]) / coeur.PAS_H)):
        h = (e + 0.5) * coeur.PAS_H
        t, nuages = coeur._interpoler(points, h)
        suite.append((t, 50.0 if nuages is None else nuages) + coeur.position_soleil(depart + timedelta(hours=h), latitude, longitude))
    return suite


def chaleur_lointaine(temperature, modele, limite, fenetres, suite):
    """Dans combien d'heures une pièce gardée fermée dépasse sa limite, au-delà de l'horizon ; None si cela n'arrive pas. `temperature` :
    celle de la fin de l'horizon. Les volets pilotés sont supposés fermés dès que la pièce approche de sa limite."""
    t = temperature
    for e, (dehors, nuages, hauteur, azimut) in enumerate(suite):
        soleil = 0.0
        for f in fenetres if hauteur > 0 else []:
            ferme = f.get("pilotable") and t > limite - OMBRE_C
            soleil += coeur.soleil_sur_vitre(f, hauteur, azimut, nuages)[0] * max(0.0, f["surface"]) \
                * f.get("facteur_solaire", coeur.FACTEUR_SOLAIRE_DEFAUT) * (f.get("transmission", coeur.TRANSMISSION_FERME) if ferme else 1.0)
        t = coeur.simuler(t, modele, [dehors], [soleil])[0]
        if t > limite:
            return (coeur.ETAPES + e + 1) * coeur.PAS_H
    return None


def planifier_piece(p, dehors):
    """Plan d'une pièce. `p["loin"]` : dans combien d'heures elle dépassera sa limite, au-delà de l'horizon, ou None. Le plan porte alors
    `anticipe` (elle y gagne dès cette nuit) ou `attente` (il est trop tôt, ou l'air n'est pas assez frais : `tot`)."""
    loin, limite, t = p.get("loin"), p["limite"], p["temperature"]
    plan = affiner(coeur.plan_aeration(t, p["serie"], dehors, p["modele"], limite, p["k"], p["ouverte"], p["froid"], loin is not None),
                   t, p["serie"], dehors, p["modele"], limite, p["k"])
    if loin is None or t is None or p["froid"] or t > limite - coeur.MARGE_AERER_C or max(p["serie"]) > limite:
        return plan
    if plan["debut"] is not None:
        reste = plan["gain"] * math.exp(-p["modele"]["k"] * max(0.0, loin - plan["fin"]))
        if p["ouverte"] or reste >= RESTE_MIN_C:
            return dict(plan, anticipe=loin)
    return {"debut": None, "fin": None, "gain": 0.0, "plus_frais": None, "raison": "inutile", "attente": loin, "tot": plan["debut"] is not None}


def _aerer(p, dehors, t, debut, fin):
    """Température de la pièce à la fin, fenêtres ouvertes du pas `debut` au pas `fin`, en partant de `t`."""
    aeree = dict(p["modele"], k=p["modele"]["k"] + p["k"])
    return coeur.simuler(t, aeree, dehors[debut:fin], [0.0] * (fin - debut))[-1] if fin > debut else t


def comparer(maison, p, dehors, coucher_h, matin_h):
    """Pour la pièce qui y gagne le plus : `gain` à l'heure de fermeture de la maison ; `gain_coucher` si l'on ouvre au coucher ;
    `coucher_chaud`, dehors est alors encore plus chaud que dedans ; `cout_matin`, °C repris si l'on ne referme qu'à 7 h."""
    def dedans(e):
        return p["serie"][e - 1] if e else p["temperature"]
    debut, fin = [min(len(dehors), int(round(maison[c] / coeur.PAS_H))) for c in ("debut", "fin")]
    res = {"gain": maison["gain"], "gain_coucher": None, "coucher_chaud": False, "cout_matin": None}
    if fin > debut:
        res["gain"] = max(0.0, dedans(fin) - _aerer(p, dehors, dedans(debut), debut, fin))
    if coucher_h is not None and coucher_h < maison["debut"]:
        coucher = int(math.ceil(coucher_h / coeur.PAS_H))
        if coucher < fin:
            res["gain_coucher"] = dedans(fin) - _aerer(p, dehors, dedans(coucher), coucher, fin)
            res["coucher_chaud"] = dehors[coucher] >= dedans(coucher)
    if matin_h is not None and maison["fin"] < matin_h:
        matin = min(len(dehors), int(round(matin_h / coeur.PAS_H)))
        if matin > fin:
            t = _aerer(p, dehors, dedans(debut), debut, fin)
            fermee = coeur.simuler(t, p["modele"], dehors[fin:matin], [0.0] * (matin - fin))[-1]
            res["cout_matin"] = _aerer(p, dehors, t, fin, matin) - fermee
    return res


def calculer(pieces, dehors, coucher_h, matin_h):
    """Créneau de la maison. `pieces` : {clé: {temperature, serie, modele, limite, k, ouverte, froid, aeree, loin}} ; `dehors` : °C prévus
    par pas ; `coucher_h`, `matin_h` : heures jusqu'au coucher (None si elles sont passées) et jusqu'à 7 h. Rend
    `coeur.aeration_maison`, avec en plus plans, comptees, fraiche, `comparer`, et `anticipe` ou `attente` {h, limite, tot} si seule une chaleur
    lointaine compte. Une pièce que l'on ne voit jamais aérée ne fixe
    pas les heures et n'est pas citée, sauf si aucune ne l'est."""
    plans = {}
    for cle, p in pieces.items():
        plans[cle] = planifier_piece(p, dehors)
    comptees = [c for c, p in pieces.items() if p.get("aeree", True)] or list(pieces)
    maison = coeur.aeration_maison({c: plans[c] for c in comptees})
    maison.update(plans=plans, comptees=comptees, fraiche=False, anticipe=None, attente=None)
    utiles = [c for c in comptees if plans[c]["debut"] is not None]
    quoi = "anticipe" if utiles else "attente"
    loin = [c for c in utiles or comptees if plans[c].get(quoi) is not None]
    if loin and (len(loin) == len(utiles) if utiles else maison["raison"] == "inutile"):
        piece = min(loin, key=lambda c: plans[c][quoi])
        maison[quoi] = {"h": plans[piece][quoi], "limite": pieces[piece]["limite"], "tot": plans[piece].get("tot", False)}
    if maison["debut"] is not None:
        maison["fraiche"] = any([plans[c].get("fraiche", False) for c in comptees if plans[c]["fin"] == maison["fin"]])
        maison.update(comparer(maison, pieces[maison["piece"]], dehors, coucher_h, matin_h))
    return maison


# ------------------------------------------------------------------ heures et phrases
def local(instant, tz):
    return datetime.fromtimestamp(instant, tz)


def heure_du_jour(instant, tz):
    t = local(instant, tz)
    return t.hour + t.minute / 60.0 + t.second / 3600.0


def fin_de_soiree(annonce):
    """L'heure du coucher supposée : 22 h, ou une heure après la prévision si elle est plus tardive (23 h 30 au plus)."""
    return min(23.5, max(22.0, annonce + 1))


def nuit(instant, tz, annonce):
    h = heure_du_jour(instant, tz)
    return h >= fin_de_soiree(annonce) or h < MATIN_H


def dans_la_plage(heure, debut, fin):
    """Heures « HH:MM » ; la plage peut passer minuit. Deux heures égales : pas de plage."""
    return debut <= heure < fin if debut <= fin else heure >= debut or heure < fin


def plage_du_moment(plages, heure):
    """Parmi plusieurs plages « HH:MM », celle en cours, sinon la dernière finie. Une plage sans durée ne compte pas."""
    utiles = [p for p in plages if p[0] != p[1]]
    en_cours = [p for p in utiles if dans_la_plage(heure, *p)]
    return (en_cours or [max(utiles, key=lambda p: (p[1] <= heure, p[1]))])[0] if utiles else ("00:00", "00:00")


def _sortie_du_calme(instant, tz, calme):
    """Instant, le jour local même, où la plage désactivée se termine ; None sans plage."""
    heures, minutes = calme[1].split(":")
    return a_l_heure(instant, tz, int(heures) + int(minutes) / 60) if calme[0] != calme[1] else None


def a_l_heure(instant, tz, heure, jours=0):
    """Instant de `heure` (en heures) le jour local de `instant`, plus `jours` : juste aussi quand on change d'heure."""
    jour = local(instant, tz).date() + timedelta(days=jours)
    minutes = int(round(heure * 60))
    return datetime(jour.year, jour.month, jour.day, minutes // 60, minutes % 60, tzinfo=tz).timestamp()


def dire_heure(instant, tz):
    """« 21 h 45 », « 8 h »."""
    t = local(round(instant / QUART) * QUART, tz)
    return "%d h %02d" % (t.hour, t.minute) if t.minute else "%d h" % t.hour


def dire_jour(instant, h, tz):
    """« demain », « jeudi », « dans une semaine »."""
    jours = (local(instant, tz).date() - local(h, tz).date()).days
    return "aujourd'hui" if jours <= 0 else "demain" if jours == 1 else JOURS[local(instant, tz).weekday()] if jours < 7 else "dans une semaine"


def dire_chaleur(chaleur, h, tz):
    """« sans aérer, la maison dépasserait 25 °C jeudi » ; `chaleur` : {le (instant), limite}."""
    return "sans aérer, la maison dépasserait %s °C %s" % (("%g" % chaleur["limite"]).replace(".", ","), dire_jour(chaleur["le"], h, tz))


def dire_degres(valeur):
    return "%d °C" % round(valeur)


def dire_gain(valeur):
    demi = max(0.5, round(valeur * 2) / 2)
    return ("%g" % demi).replace(".", ",") + " °C"


def intemperie(points, debut, fin, tz):
    """Phrase sur la pluie, l'orage ou le vent fort prévus pendant le créneau, ou "". Points : [instant, °C, nuages, temps
    annoncé, vent km/h, rafales km/h] (les trois derniers peuvent manquer)."""
    pluie = orage = vent = None
    for p in points or []:
        if not debut - 30 * MINUTE <= p[0] < fin or len(p) < 6:
            continue
        orage = p[0] if orage is None and p[3] in ORAGE else orage
        pluie = p[0] if pluie is None and p[3] in PLUIE else pluie
        fort = (p[4] or 0) >= VENT_FORT or (p[5] or 0) >= RAFALE_FORTE
        vent = p[0] if vent is None and fort else vent
    if orage is not None:
        return "Orage annoncé vers %s : n'ouvrez que les fenêtres abritées." % dire_heure(max(orage, debut), tz)
    if pluie is not None:
        return "Pluie annoncée vers %s : n'ouvrez que les fenêtres abritées." % dire_heure(max(pluie, debut), tz)
    if vent is not None:
        return "Vent fort annoncé vers %s : calez bien les fenêtres ouvertes." % dire_heure(max(vent, debut), tz)
    return ""


# ------------------------------------------------------------------ vérification sur les mesures
def capteur_au_soleil(dehors, meteo, soleil_leve):
    """Un thermomètre bien plus chaud que la météo, en plein jour, mesure sans doute le soleil."""
    return bool(soleil_leve and dehors is not None and meteo is not None and dehors - meteo > SOLEIL_SUR_CAPTEUR_C)


def releve(vue):
    """(°C dehors, instant, écart exigé, d'après la météo) sur lequel conclure, ou None. Un thermomètre muet depuis 30 min
    laisse la place à la météo ; un thermomètre au soleil fait attendre."""
    if vue["au_soleil"]:
        return None
    d = vue["dehors"]
    if d is not None and vue["h"] - d[1] < RECENT_DEHORS_S:
        return d[0], d[1], coeur.ECART_AERER_C, False
    if vue["meteo"] is None:
        return None
    return vue["meteo"], vue["h"], ECART_METEO_C, True


def pieces_recentes(vue, cles):
    return {c: vue["dedans"][c][0] for c in cles
            if vue["dedans"].get(c) is not None and vue["h"] - vue["dedans"][c][1] < RECENT_DEDANS_S}


def _verifier_ouverture(mem, vue):
    """{piece, dehors, dedans, meteo} si c'est vraiment le moment d'ouvrir, sinon None."""
    r, maison = releve(vue), vue["maison"]
    if maison is None or maison["debut"] != 0 or r is None or vue["temps"] in INTEMPERIES_EN_COURS:
        mem["favorable"] = None
        return None
    candidates = pieces_recentes(vue, [c for c in maison["comptees"] if maison["plans"][c]["debut"] == 0])
    bonnes = [c for c, t in candidates.items() if r[0] <= t - r[2]]
    if not bonnes:
        mem["favorable"] = None
        return None
    if mem.get("favorable") is None or mem["favorable"] > r[1]:
        mem["favorable"] = r[1]
    if r[1] - mem["favorable"] < ENTRE_RELEVES_S:
        return None
    piece = max(bonnes, key=lambda c: maison["plans"][c]["gain"])
    return {"piece": piece, "dehors": r[0], "dedans": candidates[piece], "meteo": r[3]}


def _dehors_rattrape(vue, creneau):
    """La mesure montre-t-elle que l'air extérieur ne rafraîchit plus aucune pièce ouverte ?"""
    r = releve(vue)
    comptees = (vue["maison"] or {}).get("comptees") or []
    pieces = [c for c in creneau["pieces"] if c in comptees] or creneau["pieces"]
    dedans = pieces_recentes(vue, pieces) if r else {}
    return bool(dedans) and all([r[0] > t - coeur.ECART_FERMER_C for t in dedans.values()])


# ------------------------------------------------------------------ déroulement
def memoire_vide():
    return {"creneau": None, "favorable": None, "dernier_fin": None, "annonce_jour": None, "soir": None, "chaleur": None,
            "affichee": None}


def _nouveau_creneau():
    return {"debut": None, "fin": None, "ouvert": None, "ouvrir_dit": False, "annonce": None, "dit_le": None,
            "retard": False, "ferme_dit": False, "fin_dite": None, "corrige": False, "pieces": [], "vide": None, "bout": None, "finie": False,
            "anticipe": None}


def _publier(creneau, cle, instant):
    """L'heure publiée ne bouge que d'un quart d'heure au moins."""
    if creneau[cle] is None or abs(instant - creneau[cle]) >= QUART:
        creneau[cle] = round(instant / QUART) * QUART


def _inconnu(maison):
    """Ni prévisions, ni thermomètre de pièce : le calcul ne dit rien, et surtout pas de garder fermé."""
    return maison is None or maison["raison"] == "sans_mesure"


def _dit_aujourd_hui(creneau, h, tz):
    return creneau["dit_le"] is not None and local(creneau["dit_le"], tz).date() == local(h, tz).date()


def _suivre_plan(mem, vue, tz):
    """Crée ou met à jour le créneau d'après le calcul. Rend vrai s'il vient de disparaître pour de bon."""
    h, maison, creneau = vue["h"], vue["maison"], mem["creneau"]
    if _inconnu(maison):                             # le dernier créneau connu reste affiché
        return False
    existe = maison["debut"] is not None
    if creneau is None:
        repos = mem["dernier_fin"] is not None and h + maison["debut"] * HEURE < mem["dernier_fin"] + REPOS_S if existe else True
        if repos and not (existe and soir_attendu(mem, h, tz, vue["heure_annonce"])):
            return False                             # le message du soir, lui, donne toujours les heures de la nuit
        creneau = mem["creneau"] = _nouveau_creneau()
    if creneau["finie"]:
        return False
    if creneau["ouvert"] is not None:
        if existe and maison["debut"] == 0 and maison["fin"] > 0:
            _publier(creneau, "fin", h + maison["fin"] * HEURE)
            for c, p in maison["plans"].items():
                if p["debut"] == 0 and c not in creneau["pieces"]:
                    creneau["pieces"].append(c)
        return False
    if existe:
        creneau["vide"], loin = None, maison.get("anticipe")
        creneau["anticipe"] = {"le": h + loin["h"] * HEURE, "limite": loin["limite"]} if loin else None
        if creneau["annonce"] is not None and h + maison["debut"] * HEURE >= creneau["fin"]:
            return False                             # le calcul parle déjà de la nuit suivante : celle-ci va à son terme
        _publier(creneau, "debut", h + maison["debut"] * HEURE)
        _publier(creneau, "fin", h + maison["fin"] * HEURE)
        return False
    if creneau["annonce"] is not None and (nuit(h, tz, vue["heure_annonce"]) or not _dit_aujourd_hui(creneau, h, tz)):
        return False                                 # la personne a déjà ses heures pour la nuit : elles vont à leur terme
    creneau["vide"] = creneau["vide"] or h
    if soir_attendu(mem, h, tz, vue["heure_annonce"]):
        return True                                  # prévisions relues à l'instant : le message du soir s'y fie
    soiree = fin_de_soiree(vue["heure_annonce"])
    dernier = soiree - DERNIER_PASSAGE <= heure_du_jour(h, tz) < soiree and h > creneau["vide"]
    return dernier or h - creneau["vide"] >= DISPARU_S


def _phrase_creneau(vue, creneau, noms, tz, entete):
    """Les deux heures, puis ce qu'il faut savoir pour décider avant de se coucher."""
    h, maison = vue["h"], vue["maison"]
    debut, fin = max(creneau["debut"], h), creneau["fin"]
    if creneau["ouvrir_dit"]:
        phrases = ["%s : aérez jusqu'à %s, puis refermez." % (entete, dire_heure(fin, tz))]
    elif creneau["ouvert"] is not None:
        phrases = ["%s : ouvrez les fenêtres dès maintenant, refermez-les à %s." % (entete, dire_heure(fin, tz))]
    else:
        phrases = ["%s : ouvrez les fenêtres à %s, refermez-les à %s." % (entete, dire_heure(debut, tz), dire_heure(fin, tz))]
    if maison is None or maison["debut"] is None:
        phrases.append("%s : comparez dehors et dedans avant d'ouvrir." % (
            "Les prévisions météo ne répondent plus" if maison is None else "Les thermomètres des pièces ne répondent plus"))
        return " ".join(phrases)
    piece = noms.get(maison["piece"], "")
    if creneau["ouvert"] is None:
        phrases.append("Il fera %s au plus frais. Fenêtres ouvertes tout ce temps, la pièce « %s » peut perdre environ %s." % (
            dire_degres(maison["plus_frais"]), piece, dire_gain(maison["gain"])))
        phrases.append(anticipation(creneau, h, tz))
        if maison["gain_coucher"] is not None and debut >= a_l_heure(h, tz, fin_de_soiree(vue["heure_annonce"])):
            if maison["gain_coucher"] >= coeur.GAIN_AERATION_MIN_C:
                au_lieu, en_vrai = dire_gain(maison["gain"]), dire_gain(maison["gain_coucher"])
                egal = "autant de degrés" if maison["gain_coucher"] >= maison["gain"] - 0.05 else "presque autant de degrés"
                phrases.append("Si vous préférez ne pas vous relever : ouvrir à %s convient aussi, la pièce perd %s." % (
                    dire_heure(a_l_heure(h, tz, fin_de_soiree(vue["heure_annonce"])), tz),
                    "%s au lieu de %s" % (en_vrai, au_lieu) if au_lieu != en_vrai and maison["gain_coucher"] < maison["gain"] else egal))
                if maison["coucher_chaud"]:
                    phrases.append("Au début, il fera toujours plus chaud dehors que dedans.")
            else:
                phrases.append("N'ouvrez pas les fenêtres avant %s : dehors, il %s." % (dire_heure(debut, tz), (
                    "fait encore plus chaud que dedans" if maison["coucher_chaud"] else "ne fait pas encore assez frais")))
    phrases += [_phrase_matin(vue, fin, piece, tz), intemperie(vue["points"], debut, fin, tz)]
    return " ".join([p for p in phrases if p])


def _phrase_matin(vue, fin, piece, tz):
    """Fermeture en pleine nuit : ce que coûte d'attendre 7 h."""
    maison = vue["maison"]
    if maison["cout_matin"] is None or not nuit(fin, tz, vue["heure_annonce"]):
        return ""
    if maison["cout_matin"] < 0.25:
        return "La fermeture tombe dans la nuit : refermer à 7 h convient aussi."
    return "La fermeture tombe dans la nuit : si vous ne refermez qu'à 7 h, la pièce « %s » reprend environ %s." % (
        piece, dire_gain(maison["cout_matin"]))


def _entete(debut, tz):
    return "Aujourd'hui" if 7 <= heure_du_jour(debut, tz) < 18 else "Cette nuit"


def _heure_du_soir(h, tz, heure):
    """Instant de la prévision du soir."""
    return a_l_heure(h, tz, max(ANNONCE_MIN, min(ANNONCE_MAX, heure)))


def soir_attendu(mem, h, tz, heure):
    """Le message du soir est dû et n'est pas encore parti."""
    return _heure_du_soir(h, tz, heure) <= h and not nuit(h, tz, heure) \
        and (mem["soir"] or {}).get("jour") != local(h, tz).date().isoformat()


def relire_avant(mem, h, tz, heure):
    """Faut-il relire les prévisions avant ce passage : message du soir dû, ou dernière occasion de le corriger ?"""
    if soir_attendu(mem, h, tz, heure):
        return True
    soir = mem["soir"]
    if soir and soir["jour"] == local(h, tz).date().isoformat() and not soir["relu"] and not nuit(h, tz, heure) \
            and heure_du_jour(h, tz) >= fin_de_soiree(heure) - CORRECTION:
        soir["relu"] = True
        return True
    return False


def _dire_soir(mem, h, tz, genre):
    creneau = mem["creneau"] if genre == "creneau" else None
    mem["soir"] = {"jour": local(h, tz).date().isoformat(), "genre": genre, "corrige": False, "relu": False,
                   "debut": creneau["debut"] if creneau else None, "fin": creneau["fin"] if creneau else None}
    if creneau:
        creneau["fin_dite"] = creneau["fin"]
        if creneau["ouvert"] is None:
            creneau["annonce"], creneau["dit_le"] = creneau["debut"], h


def _creneau_de_la_nuit(mem, h, tz):
    creneau = mem["creneau"]
    return creneau is not None and not creneau["finie"] and creneau["debut"] is not None \
        and creneau["debut"] < a_l_heure(h, tz, MATIN_H, 1)


def _message_du_soir(mem, vue, noms, tz):
    """Chaque soir utile, à l'heure réglée : les deux heures ; ou « gardez fermé » ; ou l'aveu que l'on ne sait pas."""
    h, maison = vue["h"], vue["maison"]
    if not soir_attendu(mem, h, tz, vue["heure_annonce"]):
        return None
    chaud = vue["chaud"] or vue["forte_chaleur"] or (mem["chaleur"] is not None and h - mem["chaleur"] <= CHALEUR_S)
    if _inconnu(maison) and heure_du_jour(h, tz) < fin_de_soiree(vue["heure_annonce"]) - SANS_REPONSE:
        return None                                  # au redémarrage, tout n'a pas encore répondu : on essaie encore
    if _creneau_de_la_nuit(mem, h, tz):
        _dire_soir(mem, h, tz, "creneau")
        return _phrase_creneau(vue, mem["creneau"], noms, tz, "Cette nuit")
    if not (chaud if _inconnu(maison) else vue["forte_chaleur"]):
        _dire_soir(mem, h, tz, "rien")
        return None
    _dire_soir(mem, h, tz, "ferme")
    if maison is None:
        return ("Les prévisions météo manquent ce soir : impossible de donner les heures d'aération. "
                "Ouvrez seulement s'il fait plus frais dehors que dedans.")
    if maison["raison"] == "sans_mesure":
        return "Aucun thermomètre de pièce ne répond ce soir : impossible de donner les heures d'aération."
    if maison["raison"] in ("inutile", "froid"):
        return "Cette nuit, inutile d'ouvrir : la maison reste assez fraîche."
    return "Cette nuit, gardez fermé : il ne fera pas assez frais dehors."


def _corriger_le_soir(mem, vue, noms, tz):
    """Une seule correction entre la prévision et la fin de la soirée, si une heure a bougé d'une demi-heure ou plus."""
    h, soir, creneau = vue["h"], mem["soir"], mem["creneau"]
    if soir is None or soir["corrige"] or soir["jour"] != local(h, tz).date().isoformat() or vue["maison"] is None \
            or not _creneau_de_la_nuit(mem, h, tz) or creneau["vide"] is not None:
        return None
    debuts = [creneau["debut"]]
    if soir["genre"] == "creneau":
        # Début « maintenant » mais pas encore confirmé par les mesures : ce sera « ouvrez » ou « pas encore ».
        ouvert = creneau["ouvert"] is not None or vue["maison"]["debut"] == 0
        if abs(creneau["fin"] - soir["fin"]) < CORRECTION_S and (ouvert or abs(creneau["debut"] - soir["debut"]) < CORRECTION_S):
            return None
        debuts.append(soir["debut"])
    soiree = fin_de_soiree(vue["heure_annonce"])
    if heure_du_jour(h, tz) < soiree - CORRECTION and min(debuts) >= a_l_heure(h, tz, soiree):
        return None                                  # rien ne presse : on corrigera avec les dernières prévisions du soir
    entete = "Cette nuit" if soir["genre"] == "rien" else "Changement pour cette nuit"
    _dire_soir(mem, h, tz, "creneau")
    mem["soir"]["corrige"] = True
    return _phrase_creneau(vue, creneau, noms, tz, entete)


def _annoncer_tot(mem, vue, noms, tz):
    """Créneau qui commence avant l'heure du soir : la prévision part au moins 30 minutes avant. En fin de journée, elle remplace
    celle du soir."""
    h, creneau, maison = vue["h"], mem["creneau"], vue["maison"]
    jour = local(h, tz).date().isoformat()
    if maison is None or maison["debut"] is None or creneau is None or mem["annonce_jour"] == jour:
        return None
    debut = creneau["debut"]
    if creneau["ouvert"] is not None or creneau["finie"] or not h < debut <= h + PREVENIR_AVANT_S \
            or debut >= _heure_du_soir(h, tz, vue["heure_annonce"]):
        return None
    mem["annonce_jour"] = jour
    creneau["annonce"], creneau["dit_le"], creneau["fin_dite"] = debut, h, creneau["fin"]
    if heure_du_jour(debut, tz) >= ANNONCE_MIN:
        _dire_soir(mem, h, tz, "creneau")
    return _phrase_creneau(vue, creneau, noms, tz, _entete(debut, tz))


def _pas_encore(vue, creneau, tz):
    """Une heure de retard : on le dit une fois, avec la nouvelle estimation."""
    r = releve(vue)
    if r is None:
        return None                                  # rien de sûr à dire : on attend
    creneau["retard"] = True
    if vue["temps"] in INTEMPERIES_EN_COURS:
        return "Pas encore : l'orage ou la forte pluie doit d'abord passer."
    texte = "Pas encore : dehors, il fait toujours %s%s." % (dire_degres(r[0]), " d'après la météo" if r[3] else "")
    if vue["maison"] is not None and vue["maison"]["debut"]:
        texte += " Nouvelle estimation : %s." % dire_heure(creneau["debut"], tz)
    return texte


CLIM_REPOS_S = 12 * HEURE                    # la climatisation vient de tourner : la maison est fermée, elle le reste
CLIM_EN_MARCHE, CLIM_RECENTE = "en_marche", "recente"


def etat_clim(derniere, h):
    """« en_marche », « recente » ou None. `derniere` : dernier instant où un climatiseur rafraîchissait, ou None."""
    if derniere is None or h - derniere >= CLIM_REPOS_S:
        return None
    return CLIM_EN_MARCHE if h <= derniere else CLIM_RECENTE


def _climatiser(mem, vue, muet):
    """Avec la climatisation, on n'aère pas : le créneau disparaît. Qui a reçu une heure ou le conseil d'ouvrir est prévenu."""
    creneau = mem["creneau"]
    mem["creneau"] = mem["favorable"] = None
    if creneau is None or creneau["finie"] or muet or vue["clim"] != CLIM_EN_MARCHE \
            or (creneau["ouvert"] is None and creneau["annonce"] is None):
        return []
    return [("fermer", "La climatisation tourne : gardez les fenêtres fermées.")]


def passer(mem, vue, noms, tz):
    """Fait avancer l'aération. Rend [(famille, texte)] ; famille : « creneau », « ouvrir » ou « fermer ».

    vue : {h, maison (`calculer`, ou None sans prévisions), dehors (°C, instant) ou None, meteo (°C actuels de la météo,
    ou None), au_soleil, temps (temps actuel), dedans {pièce: (°C, instant)}, points, heure_annonce, forte_chaleur (une pièce dépassera
    sa limite volets ouverts), chaud (une pièce en est proche), prevenir_ouvrir (la personne reçoit « ouvrez »),
    clim (`etat_clim`), muets {famille: (« HH:MM », « HH:MM »)} : heures où ce message est désactivé}. La prévision, elle, part toujours."""
    h, messages, veille = vue["h"], [], nuit(vue["h"], tz, vue["heure_annonce"])
    muet = {f: dans_la_plage(local(h, tz).strftime("%H:%M"), *plage) for f, plage in vue["muets"].items()}

    def dire(famille, texte):
        if texte and not muet[famille]:
            messages.append((famille, texte))

    if vue["forte_chaleur"]:
        mem["chaleur"] = h
    if vue.get("clim"):
        return _climatiser(mem, vue, muet["fermer"])
    disparu = _suivre_plan(mem, vue, tz)
    creneau = mem["creneau"]
    if disparu:
        if creneau["annonce"] is not None and not muet["creneau"]:
            dire("creneau", "Finalement, gardez fermé cette nuit.")
            if heure_du_jour(h, tz) >= ANNONCE_MIN:
                _dire_soir(mem, h, tz, "ferme")
        mem["creneau"] = creneau = None
    if creneau is not None and creneau["ouvert"] is None and not creneau["finie"]:
        bon = _verifier_ouverture(mem, vue)
        if bon:
            creneau["ouvert"], creneau["debut"], mem["favorable"] = h, round(h / QUART) * QUART, None
            creneau["pieces"] = [c for c, p in vue["maison"]["plans"].items() if p["debut"] == 0]
            if not muet["ouvrir"]:
                creneau["ouvrir_dit"] = vue["prevenir_ouvrir"]
                creneau["fin_dite"] = creneau["fin"]
                if vue["prevenir_ouvrir"] and soir_attendu(mem, h, tz, vue["heure_annonce"]):
                    _dire_soir(mem, h, tz, "creneau")        # ce message donne déjà l'heure de fermeture
                elif vue["prevenir_ouvrir"] and mem["soir"]:
                    mem["soir"]["fin"] = creneau["fin"]
            dire("ouvrir", " ".join([p for p in ["C'est le moment d'ouvrir les fenêtres : %s dehors%s, %s dans la pièce « %s ». Refermez vers %s." % (
                dire_degres(bon["dehors"]), " d'après la météo" if bon["meteo"] else "", dire_degres(bon["dedans"]),
                noms.get(bon["piece"], ""), dire_heure(creneau["fin"], tz)),
                anticipation(creneau, h, tz), _phrase_matin(vue, creneau["fin"], noms.get(vue["maison"]["piece"], ""), tz),
                intemperie(vue["points"], h, creneau["fin"], tz)] if p]))
        elif creneau["annonce"] is not None and not creneau["retard"] and not muet["creneau"] and not veille and creneau["vide"] is None \
                and h - creneau["annonce"] >= RETARD_S and _dit_aujourd_hui(creneau, h, tz) and h < creneau["fin"]:
            dire("creneau", _pas_encore(vue, creneau, tz))
    prevision = _message_du_soir(mem, vue, noms, tz)
    if not prevision and not veille:
        prevision = _annoncer_tot(mem, vue, noms, tz)
    if prevision:                                    # jamais désactivée par une plage
        messages.append(("creneau", prevision))
    elif not muet["creneau"] and not veille:
        dire("creneau", _corriger_le_soir(mem, vue, noms, tz))
    if creneau is not None:
        _refermer(mem, vue, tz, muet["fermer"], dire)
    return messages


def noter_affichee(mem, famille, h, tz):
    """Message envoyé : jusqu'à quand il a un sens sur le téléphone. Un conseil d'ouvrir suit l'heure de fin du créneau."""
    creneau = mem["creneau"]
    suit = famille != "fermer" and creneau is not None and not creneau["finie"]
    if famille == "fermer":
        fin = h + REFERMER_VISIBLE_S
    elif suit:
        fin = creneau["fin"]
    else:                                            # « gardez fermé cette nuit » : jusqu'au matin
        matin = a_l_heure(h, tz, MATIN_H)
        fin = matin if matin > h else a_l_heure(h, tz, MATIN_H, 1)
    mem["affichee"] = {"fin": fin, "suit": suit}


def perimee(mem, h):
    """Vrai, une seule fois, quand la notification affichée n'a plus de sens."""
    affichee, creneau = mem["affichee"], mem["creneau"]
    if affichee is None:
        return False
    if affichee["suit"]:
        affichee["fin"] = creneau["fin"] if creneau is not None and not creneau["finie"] else min(affichee["fin"], h)
    if h < affichee["fin"]:
        return False
    mem["affichee"] = None
    return True


def _refermer(mem, vue, tz, muet, dire):
    """Message 3 et fin du créneau."""
    h, creneau, maison = vue["h"], mem["creneau"], vue["maison"]
    if creneau["ouvert"] is not None and not creneau["finie"]:
        rattrape = _dehors_rattrape(vue, creneau)
        epuise = not _inconnu(maison) and (maison["debut"] != 0 or maison["fin"] <= 0)
        creneau["bout"] = (creneau["bout"] or h) if rattrape or epuise else None
        if (creneau["bout"] is not None and h - creneau["bout"] >= ENTRE_RELEVES_S) or h >= creneau["fin"]:
            creneau["finie"] = True
            creneau["fin"] = min(creneau["fin"], round(h / QUART) * QUART)
    elif not creneau["finie"] and h >= creneau["fin"]:
        creneau["finie"] = True
    concerne = creneau["ouvert"] is not None or creneau["annonce"] is not None
    if concerne and not creneau["ferme_dit"] and not muet:
        dite, sortie = creneau["fin_dite"], _sortie_du_calme(h, tz, vue["muets"]["fermer"])
        if creneau["finie"]:
            # Fini plus tôt que l'heure donnée, peut-être pendant la nuit : on le dit dès que possible.
            if dite is not None and (sortie is None or not dite <= sortie <= h) and h < dite + RAPPEL_S:
                creneau["ferme_dit"] = True
                dire("fermer", "Si vos fenêtres sont ouvertes, refermez-les maintenant : %s." % (
                    "la maison est assez fraîche" if maison is not None and maison["fraiche"] else
                    "l'air extérieur ne rafraîchit plus la maison"))
        elif h >= creneau["fin"] - RAPPEL_S:
            creneau["ferme_dit"] = True
            dire("fermer", "Si vos fenêtres sont ouvertes, refermez-les avant %s : %s." % (
                dire_heure(creneau["fin"], tz), "la maison sera assez fraîche" if maison is not None and maison["fraiche"] else
                "dehors, il fera bientôt plus chaud que chez vous"))
        elif dite is not None and creneau["ouvert"] is not None and not creneau["corrige"] and creneau["fin"] < dite - FIN_AVANCEE_S:
            creneau["corrige"], creneau["fin_dite"] = True, creneau["fin"]
            if mem["soir"]:
                mem["soir"]["fin"] = creneau["fin"]
            dire("fermer", "Si vos fenêtres sont ouvertes, refermez-les plus tôt que prévu : vers %s." % dire_heure(creneau["fin"], tz))
    if creneau["finie"]:
        attend = False
        if muet and concerne and not creneau["ferme_dit"] and creneau["fin_dite"] is not None:
            sortie = _sortie_du_calme(h, tz, vue["muets"]["fermer"])
            attend = creneau["fin_dite"] > (sortie if sortie > h else sortie + 24 * HEURE)
        if not attend:
            mem["dernier_fin"], mem["creneau"], mem["favorable"] = creneau["fin"], None, None


# ------------------------------------------------------------------ ce qu'on affiche
RAISONS = {"trop_chaud": "Dehors, il ne fera pas assez frais pour rafraîchir la maison dans les prochaines 24 heures.",
           "inutile": "La maison reste sous votre limite : inutile d'aérer pour la rafraîchir.",
           "froid": "Il fait froid dehors : la maison garde sa chaleur.",
           "sans_mesure": "Aucun thermomètre de pièce ne répond : impossible de conseiller."}


RAISONS_PIECE = {"trop_chaud": "pas assez frais dehors", "inutile": "inutile, la pièce reste sous la limite",
                 "froid": "inutile, il fait froid", "sans_mesure": "pas de mesure récente"}


def anticipation(creneau, h, tz):
    """Pourquoi aérer alors qu'il ne fait pas encore chaud ; "" pour une aération ordinaire."""
    chaleur = creneau.get("anticipe") if creneau else None
    return "C'est en prévision de la chaleur : %s." % dire_chaleur(chaleur, h, tz) if chaleur else ""


def _attente(chaleur, h, tz):
    return "Chaleur en vue : %s. %s" % (dire_chaleur({"le": h + chaleur["h"] * HEURE, "limite": chaleur["limite"]}, h, tz), (
        "Il est encore trop tôt pour aérer, la fraîcheur serait perdue d'ici là." if chaleur["tot"] else
        "Pour l'instant, aérer ne rafraîchirait pas assez la maison."))


def dehors_affiche(vue):
    """(°C dehors à montrer, vrai si la valeur vient de la météo). Un thermomètre muet ou au soleil laisse la place à la météo."""
    d = vue["dehors"]
    if d is not None and not vue["au_soleil"] and (vue["h"] - d[1] < RECENT_DEHORS_S or vue["meteo"] is None):
        return d[0], False
    return vue["meteo"], vue["meteo"] is not None


def explication(mem, vue, tz, noms=None):
    creneau, maison = mem["creneau"], vue["maison"]
    if vue.get("clim"):
        return "La climatisation tourne : gardez les fenêtres fermées." if vue["clim"] == CLIM_EN_MARCHE else \
            "La climatisation a tourné il y a moins de 12 heures : aucune aération n'est conseillée."
    if creneau is None or creneau["finie"]:
        texte = "Aucune prévision météo utilisable." if maison is None else _attente(
            maison["attente"], vue["h"], tz) if maison.get("attente") else RAISONS.get(
            maison["raison"], "Le créneau vient de se terminer.")
    elif creneau["ouvert"] is not None:
        texte = "C'est le moment : les mesures confirment qu'il fait plus frais dehors. Refermez vers %s." % dire_heure(
            creneau["fin"], tz)
    else:
        texte = "Créneau estimé de %s à %s. Le moment d'ouvrir sera vérifié avec les mesures." % (
            dire_heure(creneau["debut"], tz), dire_heure(creneau["fin"], tz))
    if vue["au_soleil"]:
        texte += " Le thermomètre extérieur semble au soleil : il n'est pas pris en compte pour l'instant."
    elif (releve(vue) or (0, 0, 0, False))[3]:
        texte += " La température extérieure vient de la météo."
    ecartees = [] if maison is None else ["« %s »" % (noms or {}).get(c, c) for c in maison["plans"] if c not in maison["comptees"]]
    if ecartees:
        texte += " Sans tenir compte de %s : %s." % (", ".join(ecartees), (
            "ces pièces n'ont pas été aérées" if len(ecartees) > 1 else "cette pièce n'a pas été aérée") + " ces dernières nuits")
    return texte


# ------------------------------------------------------------------ la pièce a-t-elle vraiment été aérée ?
BLOC_S = HEURE                               # la baisse de température se juge heure par heure
BAISSE_VUE_C = 0.2                           # °C perdus en une heure de plus que fenêtres fermées : quelqu'un a ouvert
NUITS_FERMEES = 4                            # nuits conseillées de suite sans aération : la pièce ne compte plus
FENETRE_PROBABLE = "fenêtre ouverte probable"       # réponse de `coeur.apprendre`


def piece_aeree(mem):
    """Faux pour une pièce que l'on n'a pas vue aérée depuis plusieurs nuits où c'était conseillé."""
    return (mem.get("nuits_fermees") or 0) < NUITS_FERMEES


def _ajouter_bloc(p):
    if p["bloc"][0] > 0:
        p["blocs"].append([p["bloc"][0], round(p["t_bloc"] - p["t"], 3), round(p["bloc"][1], 3)])
    p["bloc"], p["t_bloc"] = [0.0, 0.0], p["t"]


def suivre_piece(mem, h, conseillee, dedans, dehors, modele):
    """Pendant que l'aération est conseillée, note heure par heure la baisse de la pièce et l'écart dedans-dehors. À la fin d'une
    période de 3 h au moins, dit si la pièce a été aérée (`fenetres_vues`, `nuits_fermees`). `k_aeration`, la vitesse à laquelle elle
    se rafraîchit fenêtres ouvertes, n'est corrigée que sur les heures où elles l'étaient, s'il y en a 3 au moins : une aération
    brève ne dit rien d'une nuit entière. Une mesure absente ou un trou annule la période. Vrai si une période a servi."""
    p = mem.get("aeree")
    if p and (h - p["h"] > TROU_S or (conseillee and None in (dedans, dehors))):
        p = mem["aeree"] = None
    if conseillee:
        if None in (dedans, dehors):
            return False
        if not p:
            mem["aeree"] = {"debut": h, "h": h, "t": dedans, "t_bloc": dedans, "bloc": [0.0, 0.0], "blocs": []}
            return False
        duree = (h - p["h"]) / HEURE
        p["bloc"] = [p["bloc"][0] + duree, p["bloc"][1] + (dedans - dehors) * duree]
        p["h"], p["t"] = h, dedans
        if p["bloc"][0] * HEURE >= BLOC_S - MINUTE:
            _ajouter_bloc(p)
        return False
    mem["aeree"] = None
    if not p:
        return False
    _ajouter_bloc(p)
    blocs, k = p["blocs"], modele["k"]
    vus = [i for i, (duree, baisse, ecart) in enumerate(blocs)
           if baisse - k * ecart >= max(BAISSE_VUE_C * duree, coeur.K_AERATION_VU_MIN * ecart)]
    longue = p["h"] - p["debut"] >= APPRENDRE_S
    vue = bool(vus)
    if longue and not vue:                           # une fenêtre à peine entrouverte ne se voit que sur toute la nuit
        vue = bool(coeur.apprendre_aeration(coeur.K_AERATION_DEPART, sum([b[1] for b in blocs]), sum([b[2] for b in blocs]), modele)[1])
        vus = [0, len(blocs) - 1] if vue else []
    if not vue and not longue:
        return False
    mem["fenetres_vues"], mem["nuits_fermees"] = vue, 0 if vue else (mem.get("nuits_fermees") or 0) + 1
    if vue:
        ouverts = blocs[vus[0]:vus[-1] + 1]
        if sum([b[0] for b in ouverts]) * HEURE >= APPRENDRE_S - MINUTE:
            mem["k_aeration"] = coeur.apprendre_aeration(mem.get("k_aeration", coeur.K_AERATION_DEPART), sum([b[1] for b in ouverts]),
                                                         sum([b[2] for b in ouverts]), modele)[0]
    return True


def noter_refus(mem, reponse, dedans, dehors):
    """L'apprentissage a cru voir une fenêtre ouverte alors que rien n'était conseillé : cette pièce s'aère bel et bien."""
    if reponse == FENETRE_PROBABLE and None not in (dedans, dehors) and dehors < dedans:
        mem["nuits_fermees"] = 0
