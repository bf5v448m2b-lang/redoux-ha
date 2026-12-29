"""Cœur de la protection thermique : décisions PURES (ni Home Assistant, ni entrée-sortie).

Principe : le budget de soleil. Chaque pièce peut recevoir une certaine quantité de soleil avant de dépasser la température
que la personne juge trop chaude. On prévoit la température de la pièce sur HORIZON_H heures, volets ouverts. Si elle reste
sous la limite, le soleil entre. Sinon on ferme, une fenêtre après l'autre, celles qui évitent le plus de chaleur par heure
de pénombre, jusqu'à ce que la prévision tienne sous la limite (ou que fermer davantage ne serve plus à rien).

Il n'y a donc ni saison ni période à régler : par temps froid le budget est large et rien ne se ferme ; pendant une canicule
il est nul et tout ce qui reçoit du soleil se ferme ; entre les deux, seul le nécessaire se ferme. La chaleur emmagasinée
aujourd'hui compte encore demain : l'horizon de deux jours anticipe une vague de chaleur.

Modèle d'une pièce (une inertie) :  dT/dt = k (dehors - T) + g Q + b
  k : 1/h ; Q : kW de soleil entrés par les vitres ; g : °C par kWh entré ; b : °C/h (apports internes).
Les valeurs de départ viennent de la surface et de l'inertie déclarées ; `apprendre` les corrige avec les mesures.
"""
import math
from datetime import timedelta, timezone

HORIZON_H = 48
PAS_H = 0.5
ETAPES = int(HORIZON_H / PAS_H)

# --- Soleil et vitrage
FACTEUR_SOLAIRE_DEFAUT = 0.6       # part du soleil qu'un double vitrage laisse entrer
TRANSMISSION_FERME = 0.1           # part qui passe encore, volet roulant fermé
ALBEDO = 0.2
PUISSANCE_MIN_KW_M2 = 0.10         # soleil utile sur la vitre (kW par m²) : en dessous, fermer ne sert à rien
PUISSANCE_FORTE_KW_M2 = 0.30       # cœur du passage : c'est lui que l'on ferme d'abord, les bords restent ouverts si possible
HAUTEUR_MIN = 3.0

# --- Pièce (valeurs de départ)
CAPACITE_WH_M2 = {"legere": 35.0, "moyenne": 60.0, "lourde": 80.0}     # Wh par °C et par m² de sol, murs compris sur deux jours
K_DEPART = {"legere": 0.050, "moyenne": 0.035, "lourde": 0.018}
APPORTS_DEPART = 0.015
BORNES = {"k": (0.004, 0.12), "g": (0.05, 6.0), "b": (-0.02, 0.10)}

# --- Décision
LIMITE_DEFAUT = 25.0
PRIORITES = ("lumiere", "equilibre", "fraicheur")
# (°C ajoutés à la limite, °C évités dans la pièce au minimum par heure de pénombre, °C.h de surchauffe évités au minimum par
# heure de pénombre). Le deuxième écarte les fermetures qui n'arrêtent presque rien (soleil rasant, ciel couvert), le troisième
# celles qui ne changeraient qu'un dépassement insignifiant.
REGLES_PRIORITE = {"lumiere": (1.0, 0.15, 1.0), "equilibre": (0.0, 0.10, 1.0), "fraicheur": (-1.0, 0.0, 0.05)}
MAINTIEN = 0.5                     # un volet déjà fermé le reste pour la moitié de l'exigence : pas de va-et-vient
DEHORS_FROID_C = 12.0              # moyenne prévue sur l'horizon : en dessous, la maison a besoin de chaque rayon de soleil
AVANCE_FERMETURE_H = 0.5           # on ferme avant l'arrivée du soleil

# --- Aération
ECART_AERER_C = 2.0                # dehors au moins 2 °C plus frais que dedans : ouvrir rafraîchit
ECART_FERMER_C = 0.5               # dehors presque aussi chaud que dedans : refermer
MARGE_AERER_C = 2.0                # la pièce est à moins de 2 °C de sa limite, ou va la dépasser

PREVISIONS_MIN_H = 18.0            # moins d'une journée de prévisions : on ne décide rien

NUAGES_CONDITION = {"sunny": 5, "clear-night": 5, "partlycloudy": 45, "windy": 40, "windy-variant": 60, "cloudy": 90,
                    "fog": 95, "hail": 95, "lightning": 90, "lightning-rainy": 97, "pouring": 100, "rainy": 95,
                    "snowy": 95, "snowy-rainy": 97, "exceptional": 50}


# ------------------------------------------------------------------ soleil
def position_soleil(moment, latitude, longitude):
    """(hauteur, azimut) du soleil en degrés (NOAA simplifié). `moment` : date-heure avec fuseau."""
    decalage = moment.utcoffset().total_seconds() / 3600.0
    heure = moment.hour + moment.minute / 60.0 + moment.second / 3600.0 - decalage
    a = 2 * math.pi / 365 * (moment.timetuple().tm_yday - 1 + (heure - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(a) - 0.032077 * math.sin(a) - 0.014615 * math.cos(2 * a)
                   - 0.040849 * math.sin(2 * a))
    d = (0.006918 - 0.399912 * math.cos(a) + 0.070257 * math.sin(a) - 0.006758 * math.cos(2 * a)
         + 0.000907 * math.sin(2 * a) - 0.002697 * math.cos(3 * a) + 0.00148 * math.sin(3 * a))
    h = math.radians((heure * 60 + eq + 4 * longitude) / 4 - 180)
    lat = math.radians(latitude)
    sin_h = math.sin(lat) * math.sin(d) + math.cos(lat) * math.cos(d) * math.cos(h)
    hauteur = math.degrees(math.asin(max(-1.0, min(1.0, sin_h))))
    azimut = math.degrees(math.atan2(math.sin(h), math.cos(h) * math.sin(lat) - math.tan(d) * math.cos(lat))) + 180
    return hauteur, azimut % 360


def ciel(hauteur, nuages):
    """(direct perpendiculaire, diffus horizontal, global horizontal) en kW/m² pour une nébulosité en %."""
    if hauteur <= 0:
        return 0.0, 0.0, 0.0
    sin_h = math.sin(math.radians(hauteur))
    masse = 1.0 / (sin_h + 0.50572 * (hauteur + 6.07995) ** -1.6364)
    direct = 1.353 * 0.7 ** (masse ** 0.678)
    clair = 1.1 * direct * sin_h
    n = max(0.0, min(1.0, (nuages or 0.0) / 100.0))
    total = clair * (1 - 0.75 * n ** 3.4)                       # Kasten et Czeplak : un ciel à moitié couvert reste lumineux
    diffus = total * min(1.0, 0.1 + 0.2 * n + 0.7 * n ** 2)
    return (total - diffus) / sin_h if hauteur > HAUTEUR_MIN else 0.0, diffus, total


def soleil_sur_vitre(fenetre, hauteur, azimut, nuages):
    """(kW/m² total, kW/m² direct) sur la vitre. L'inclinaison vaut 90 pour une fenêtre de façade, 45 pour une fenêtre de
    toit. `hauteur_min` et `hauteur_max` : le soleil est caché en dessous (maison d'en face) ou au-dessus (balcon)."""
    direct, diffus, total = ciel(hauteur, nuages)
    pente = math.radians(fenetre.get("inclinaison", 90))
    h = math.radians(hauteur)
    cosinus = (math.sin(h) * math.cos(pente)
               + math.cos(h) * math.sin(pente) * math.cos(math.radians(azimut - fenetre["orientation"])))
    masque = hauteur < fenetre.get("hauteur_min", 0) or hauteur > fenetre.get("hauteur_max", 90)
    recu = 0.0
    if cosinus > 0.05 and not masque:
        recu = direct * cosinus * max(0.0, 1 - 0.1 * (1 / cosinus - 1))
    reste = diffus * (1 + math.cos(pente)) / 2 + total * ALBEDO * (1 - math.cos(pente)) / 2
    return recu + reste, recu


# ------------------------------------------------------------------ météo
def nombre(valeur):
    if valeur is None or isinstance(valeur, bool):
        return None
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def nuages_point(point):
    """Nébulosité (%) d'un point de prévision : la valeur donnée, sinon celle que le temps annoncé laisse supposer
    (Météo-France ne donne pas la nébulosité)."""
    valeur = nombre(point.get("cloud_coverage"))
    return valeur if valeur is not None else NUAGES_CONDITION.get(point.get("condition"))


def _interpoler(points, h):
    """(°C, nuages ou None) prévus à l'échéance `h` ; la valeur du bord en dehors des points."""
    i = 0
    while i + 1 < len(points) and points[i + 1][0] < h:
        i += 1
    a, b = points[i], points[min(i + 1, len(points) - 1)]
    part = 0.0 if b[0] <= a[0] else max(0.0, min(1.0, (h - a[0]) / (b[0] - a[0])))
    na, nb = a[2], b[2]
    return a[1] + part * (b[1] - a[1]), na if nb is None else nb if na is None else na + part * (nb - na)


def serie_meteo(points, maintenant, dehors=None, nuages=None):
    """[(°C dehors, nuages %)] au milieu de chaque pas de l'horizon, ou None s'il y a moins de PREVISIONS_MIN_H de prévisions.
    `points` : [(heures depuis maintenant, °C, nuages ou None)]. Au-delà du dernier point, la journée précédente est répétée."""
    points = sorted([p for p in points if nombre(p[0]) is not None and nombre(p[1]) is not None], key=lambda p: p[0])
    if len(points) < 6 or points[-1][0] < PREVISIONS_MIN_H:
        return None
    dehors, nuages = nombre(dehors), nombre(nuages)
    un_jour = int(24 / PAS_H)
    brute = []
    for e in range(ETAPES):
        h = (e + 0.5) * PAS_H
        brute.append(_interpoler(points, h) if h <= points[-1][0] or e < un_jour else brute[e - un_jour])
    # La mesure du moment corrige la prévision du moment, de moins en moins sur six heures.
    ecart = 0.0 if dehors is None else dehors - _interpoler(points, 0.0)[0]
    serie = []
    for e, (t, n) in enumerate(brute):
        h = (e + 0.5) * PAS_H
        if nuages is not None and h <= 1:
            n = nuages
        serie.append((t + max(0.0, 1 - h / 6.0) * ecart, 50.0 if n is None else n))
    return serie


# ------------------------------------------------------------------ modèle d'une pièce
def modele_depart(surface, inertie="moyenne"):
    inertie = inertie if inertie in CAPACITE_WH_M2 else "moyenne"
    return {"k": K_DEPART[inertie], "g": 1000.0 / (CAPACITE_WH_M2[inertie] * max(4.0, surface)), "b": APPORTS_DEPART}


def simuler(t0, modele, dehors, soleil):
    """Températures à la fin de chaque pas."""
    k, g, b = modele["k"], modele["g"], modele["b"]
    reste = math.exp(-k * PAS_H)
    serie = []
    t = t0
    for e in range(len(dehors)):
        equilibre = dehors[e] + (g * soleil[e] + b) / k
        t = equilibre + (t - equilibre) * reste
        serie.append(t)
    return serie


# ------------------------------------------------------------------ plan
LEVER = "_lever"                   # clé réservée : pas du prochain lever du soleil


def _suites(vrais):
    """[(début, fin)] des suites de valeurs vraies."""
    blocs, debut = [], None
    for e, vrai in enumerate(list(vrais) + [False]):
        if vrai and debut is None:
            debut = e
        elif not vrai and debut is not None:
            blocs.append((debut, e))
            debut = None
    return blocs


def blocs_de_soleil(fenetres, maintenant, latitude, longitude, meteo):
    """Pour chaque fenêtre : `puissance` (kW entrés volet ouvert, à chaque pas), `blocs` (passages du soleil, [(début, fin)] en
    pas) et `coeurs` (partie la plus forte de chaque passage, ou None)."""
    depart = maintenant.astimezone(timezone.utc)                 # en heure universelle : le changement d'heure ne décale rien
    positions = [position_soleil(depart + timedelta(hours=(e + 0.5) * PAS_H), latitude, longitude) for e in range(ETAPES)]
    resultat = {}
    for f in fenetres:
        puissance, clair = [], []
        for e, (h, a) in enumerate(positions):
            puissance.append(soleil_sur_vitre(f, h, a, meteo[e][1])[0] * max(0.0, f["surface"])
                             * f.get("facteur_solaire", FACTEUR_SOLAIRE_DEFAUT))
            clair.append(soleil_sur_vitre(f, h, a, 0)[1])         # par ciel clair : un nuage ne coupe pas un passage
        blocs = _suites([c > PUISSANCE_MIN_KW_M2 for c in clair]) if f["surface"] > 0 else []
        coeurs = []
        for d, fin in blocs:
            forts = [e for e in range(d, fin) if clair[e] > PUISSANCE_FORTE_KW_M2]
            coeurs.append((forts[0], forts[-1] + 1) if forts else None)
        resultat[f["id"]] = {"puissance": puissance, "blocs": blocs, "coeurs": coeurs}
    lever = [e for e in range(1, ETAPES) if positions[e][0] > 0 >= positions[e - 1][0]]
    resultat[LEVER] = lever[0] if lever else ETAPES
    return resultat


def surchauffe(serie, limite):
    return sum([t - limite for t in serie if t > limite]) * PAS_H


def planifier(piece, fenetres, maintenant, latitude, longitude, meteo, priorite="equilibre"):
    """Plan d'une pièce sur l'horizon.

    piece : {temperature, limite, modele}. fenetres : [{id, surface, orientation, pilotable, ferme (état actuel),
    inclinaison, hauteur_min, hauteur_max, facteur_solaire, transmission}].
    Rend {fermer: {id: [(début h, fin h)]}, sans, avec (températures maximales), limite, kwh_evites, froid, raison}."""
    ecart, chaleur_min, exigence = REGLES_PRIORITE.get(priorite, REGLES_PRIORITE["equilibre"])
    limite = piece["limite"] + ecart
    modele, t0 = piece["modele"], piece["temperature"]
    dehors = [m[0] for m in meteo]
    soleil = blocs_de_soleil(fenetres, maintenant, latitude, longitude, meteo)
    par_id = {f["id"]: f for f in fenetres}
    ouvert = [0.0] * ETAPES
    for f in fenetres:
        # Un volet que l'on ne pilote pas reste fermé jusqu'au prochain lever du soleil, puis on le suppose ouvert ; un volet
        # piloté est supposé ouvert.
        jusqu = soleil[LEVER] if f.get("ferme") and not f.get("pilotable") else 0
        for e in range(ETAPES):
            ouvert[e] += soleil[f["id"]]["puissance"][e] * (f.get("transmission", TRANSMISSION_FERME) if e < jusqu else 1.0)

    def essayer(choix):
        """(températures, surchauffe, soleil entré) si l'on ferme les intervalles de `choix` {(id, rang): (début, fin)}."""
        recu = list(ouvert)
        for (ident, _rang), (d, fin) in choix.items():
            coupe = 1 - par_id[ident].get("transmission", TRANSMISSION_FERME)
            for e in range(d, fin):
                recu[e] -= soleil[ident]["puissance"][e] * coupe
        serie = simuler(t0, modele, dehors, recu)
        return serie, surchauffe(serie, limite), recu

    serie, chaleur, recu = essayer({})
    plan = {"fermer": {}, "sans": max(serie), "avec": max(serie), "limite": limite, "kwh_evites": 0.0, "soleil": soleil, "serie": serie,
            "froid": sum(dehors) / len(dehors) < DEHORS_FROID_C, "raison": "sous_limite"}
    if plan["froid"]:
        plan["raison"] = "froid"
        return plan
    if chaleur <= 0:
        return plan

    def seuil(cle, intervalle):
        """Exigence pour ce passage : moindre si le volet est déjà fermé pour lui."""
        return max(1e-6, exigence * (MAINTIEN if par_id[cle[0]].get("ferme") and intervalle[0] <= 1 else 1.0))

    def utile(cle, intervalle, actuel=None):
        """Assez de chaleur arrêtée par heure de pénombre ajoutée ?"""
        pas = [e for e in range(*intervalle) if actuel is None or not actuel[0] <= e < actuel[1]]
        coupe = 1 - par_id[cle[0]].get("transmission", TRANSMISSION_FERME)
        evite = modele["g"] * coupe * sum([soleil[cle[0]]["puissance"][e] for e in pas]) / len(pas)
        return evite >= chaleur_min * (MAINTIEN if par_id[cle[0]].get("ferme") and intervalle[0] <= 1 else 1.0)

    choix = {}
    while chaleur > 0:
        meilleur = None
        for f in fenetres:
            if not f.get("pilotable"):
                continue
            for rang, bloc in enumerate(soleil[f["id"]]["blocs"]):
                cle, actuel = (f["id"], rang), choix.get((f["id"], rang))
                if actuel == bloc:
                    continue
                suivant = soleil[f["id"]]["coeurs"][rang] if actuel is None else bloc     # le cœur, puis le passage entier
                for intervalle in ([suivant, bloc] if suivant not in (None, bloc) else [bloc]):
                    if not utile(cle, intervalle, actuel):
                        continue
                    essai = dict(choix)
                    essai[cle] = intervalle
                    duree = (intervalle[1] - intervalle[0] - (0 if actuel is None else actuel[1] - actuel[0])) * PAS_H
                    valeur = (chaleur - essayer(essai)[1]) / duree
                    if valeur >= seuil(cle, intervalle) and (meilleur is None or valeur > meilleur[0]):
                        meilleur = (valeur, essai)
        if meilleur is None:
            break
        choix = meilleur[1]
        chaleur = essayer(choix)[1]
    # Une fermeture choisie au début peut être devenue inutile : on retire celles qui ne valent plus leur pénombre.
    encore = True
    while encore and choix:
        encore = False
        pertes = []
        for cle, (d, fin) in choix.items():
            sans = {c: i for c, i in choix.items() if c != cle}
            perte = (essayer(sans)[1] - chaleur) / ((fin - d) * PAS_H)
            if perte < seuil(cle, (d, fin)):
                pertes.append((perte, cle))
        if pertes:
            choix.pop(min(pertes, key=lambda p: p[0])[1])
            chaleur = essayer(choix)[1]
            encore = True
    serie, _chaleur, garde = essayer(choix)
    for (ident, _rang), (d, fin) in sorted(choix.items(), key=lambda c: c[1]):
        plan["fermer"].setdefault(ident, []).append((d * PAS_H, fin * PAS_H))
    plan["kwh_evites"] = (sum(recu) - sum(garde)) * PAS_H
    plan["serie"] = serie
    plan["avec"] = max(serie)
    plan["raison"] = "protege" if choix else "peu_utile"
    return plan


def a_fermer_maintenant(plan, ident):
    """(vrai, fin du passage en heures) si le plan demande ce volet fermé maintenant (avance comprise)."""
    for debut, fin in plan["fermer"].get(ident, []):
        if debut <= AVANCE_FERMETURE_H:
            return True, fin
    return False, None


def soleil_en_face(plan, ident):
    """Le soleil frappe-t-il (ou va-t-il frapper dans la demi-heure) cette fenêtre, nuages ignorés ?"""
    return any(b[0] * PAS_H <= AVANCE_FERMETURE_H for b in plan["soleil"][ident]["blocs"])


# ------------------------------------------------------------------ aération
def conseil_aeration(temperature, dehors, limite, maximum_prevu, precedent=None, froid=False):
    """« ouvrir », « fermer » ou None (rien à dire). La maison est chaude ou va l'être, et l'air extérieur la rafraîchit.
    `froid` (celui du plan) : la maison a besoin de sa chaleur, aucun conseil."""
    if temperature is None or dehors is None or froid:
        return None
    besoin = temperature > limite - MARGE_AERER_C or (maximum_prevu is not None and maximum_prevu > limite)
    if precedent == "ouvrir":
        if dehors > temperature - ECART_FERMER_C:
            return "fermer"
        return "ouvrir" if temperature > limite - 2 * MARGE_AERER_C else None
    if not besoin:
        return None
    if dehors <= temperature - ECART_AERER_C:
        return "ouvrir"
    return "fermer" if dehors > temperature - ECART_FERMER_C else precedent


K_AERATION_DEPART = 0.05           # 1/h, fenêtres ouvertes la nuit : médiane mesurée sur une maison réelle (0,03 à 0,07)
K_AERATION_VU_MIN, K_AERATION_MAX = 0.015, 0.5
GAIN_AERATION_MIN_C = 0.5          # en dessous, ouvrir ne vaut pas le dérangement
DUREE_AERATION_MIN_H = 1.0
FRAICHEUR_SUFFISANTE_C = 5.0       # pièce descendue à la limite moins 5 °C : inutile d'aller plus loin


def plan_aeration(temperature, serie_fermee, dehors, modele, limite, k_aeration=K_AERATION_DEPART, ouverte=False, froid=False,
                  anticiper=False):
    """De quand à quand aérer une pièce dans les 24 h : {debut, fin (heures), gain (°C), plus_frais (°C dehors), raison}.

    `serie_fermee` : températures prévues fenêtres fermées (`plan["serie"]`). `ouverte` : l'aération est déjà conseillée.
    `anticiper` : une chaleur plus lointaine que l'horizon justifie d'aérer une pièce qui reste sous sa limite d'ici là.
    On ouvre quand dehors est plus frais que la pièce de ECART_AERER_C ; on referme juste avant que l'air extérieur ne la
    réchauffe, ou quand elle est assez fraîche. debut et fin valent None si aérer est inutile ou sans effet (`raison`)."""
    rien = {"debut": None, "fin": None, "gain": 0.0, "plus_frais": None}
    if temperature is None:
        return dict(rien, raison="sans_mesure")
    if froid:
        return dict(rien, raison="froid")
    un_jour = int(24 / PAS_H)
    # Une plage commencée va jusqu'à son heure de fin : la pièce déjà rafraîchie ne la rend pas inutile.
    if not ouverte and not anticiper and temperature <= limite - MARGE_AERER_C and max(serie_fermee) <= limite:
        return dict(rien, raison="inutile")
    debut = 0 if ouverte and dehors[0] < temperature - ECART_FERMER_C else None
    for e in range(un_jour):
        if debut is not None:
            break
        if dehors[e] <= (serie_fermee[e - 1] if e else temperature) - ECART_AERER_C:
            debut = e
    if debut is None:
        return dict(rien, raison="trop_chaud")
    aeree = dict(modele, k=modele["k"] + k_aeration)
    t = serie_fermee[debut - 1] if debut else temperature
    fin = debut
    while fin < min(ETAPES, debut + un_jour) and dehors[fin] < t - ECART_FERMER_C and t > limite - FRAICHEUR_SUFFISANTE_C:
        t = simuler(t, aeree, [dehors[fin]], [0.0])[0]
        fin += 1
    gain = (serie_fermee[fin - 1] if fin else temperature) - t
    if not ouverte and (gain < GAIN_AERATION_MIN_C or (fin - debut) * PAS_H < DUREE_AERATION_MIN_H):
        return dict(rien, raison="trop_chaud")
    return {"debut": debut * PAS_H, "fin": fin * PAS_H, "gain": gain, "plus_frais": min(dehors[debut:fin] or [dehors[0]]),
            "raison": "aerer"}


def aeration_maison(plans):
    """Une seule plage pour la maison : dès que la première pièce y gagne, jusqu'à ce que la première pièce se réchaufferait.
    `plans` : {pièce: plan_aeration}. Rend {debut, fin, gain, piece (celle qui y gagne le plus), plus_frais, raison}."""
    utiles = {c: p for c, p in plans.items() if p["debut"] is not None}
    if not utiles:
        raisons = [p["raison"] for p in plans.values()]
        choix = [r for r in ("trop_chaud", "inutile", "froid") if r in raisons]
        return {"debut": None, "fin": None, "gain": 0.0, "piece": None, "plus_frais": None, "raison": choix[0] if choix else "sans_mesure"}
    debut = min(p["debut"] for p in utiles.values())
    fins = [p["fin"] for p in utiles.values() if p["fin"] >= debut + DUREE_AERATION_MIN_H]
    piece = max(utiles, key=lambda c: utiles[c]["gain"])
    return {"debut": debut, "fin": min(fins) if fins else utiles[piece]["fin"], "gain": utiles[piece]["gain"], "piece": piece,
            "plus_frais": min(p["plus_frais"] for p in utiles.values()), "raison": "aerer"}


def apprendre_aeration(k_aeration, baisse, ecart_h, modele):
    """(nouveau k_aeration, fenêtres vues ouvertes) après une période où aérer était conseillé. `baisse` : °C perdus ;
    `ecart_h` : intégrale de (dedans - dehors) en °C.h. Une pièce qui refroidit à peine plus que fermée n'apprend rien."""
    if None in (nombre(baisse), nombre(ecart_h)) or ecart_h < 5:
        return k_aeration, None
    vu = baisse / ecart_h - modele["k"]
    if vu < K_AERATION_VU_MIN:
        return k_aeration, False
    return round(0.7 * k_aeration + 0.3 * min(K_AERATION_MAX, vu), 4), True


# ------------------------------------------------------------------ apprentissage
OUBLI = 0.999                      # par fenêtre de trois heures : environ quatre mois de mémoire
DEHORS_MIN_APPRENTISSAGE = 14.0    # moyenne de 24 h : en dessous, le chauffage peut fausser les mesures
BRUIT_C = 0.25                     # précision d'une variation mesurée sur trois heures
INCERTITUDE = {"k": 0.6, "g": 0.6, "b": 1.5}      # écart-type relatif des valeurs de départ
OBSERVATIONS_FIABLES = 40


def apprentissage_vide(depart):
    return {"depart": dict(depart), "a": [[0.0] * 3 for _ in range(3)], "v": [0.0] * 3, "n": 0}


def resoudre(a, v):
    m = [list(a[i]) + [v[i]] for i in range(3)]
    for i in range(3):
        p = max(range(i, 3), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(3):
            if r != i:
                q = m[r][i] / m[i][i]
                m[r] = [x - q * y for x, y in zip(m[r], m[i])]
    return [m[i][3] / m[i][i] for i in range(3)]


def modele_appris(etat):
    """Modèle : valeurs de départ corrigées par les mesures (régression avec a priori), bornées."""
    noms = ("k", "g", "b")
    d = etat["depart"]
    a = [list(l) for l in etat["a"]]
    v = list(etat["v"])
    for i, nom in enumerate(noms):
        poids = (BRUIT_C / (INCERTITUDE[nom] * abs(d[nom]))) ** 2
        a[i][i] += poids
        v[i] += poids * d[nom]
    x = resoudre(a, v)
    return {nom: max(BORNES[nom][0], min(BORNES[nom][1], x[i])) for i, nom in enumerate(noms)}


def apprendre(etat, variation, ecart_h, soleil_kwh, duree_h, dehors_24h, aeration=False):
    """Ajoute une observation : variation (°C), intégrale de (dehors - dedans) en °C.h, soleil entré en kWh, durée.
    `aeration` : le conseil était d'ouvrir les fenêtres, la pièce perd alors sa chaleur bien plus vite que fermée.
    Rend « appris » ou la raison du refus."""
    if None in [nombre(x) for x in (variation, ecart_h, soleil_kwh, duree_h)] or duree_h <= 0:
        return "mesure illisible"
    if aeration:
        return "fenêtres sans doute ouvertes"
    if dehors_24h is None or dehors_24h < DEHORS_MIN_APPRENTISSAGE:
        return "chauffage possible"
    m = modele_appris(etat)
    attendu = m["k"] * ecart_h + m["g"] * soleil_kwh + m["b"] * duree_h
    if abs(variation - attendu) > max(1.0, 1.5 * abs(attendu)):
        return "fenêtre ouverte probable"
    x = (ecart_h, soleil_kwh, duree_h)
    for i in range(3):
        etat["v"][i] = OUBLI * etat["v"][i] + x[i] * variation
        for j in range(3):
            etat["a"][i][j] = OUBLI * etat["a"][i][j] + x[i] * x[j]
    etat["n"] += 1
    return "appris"
