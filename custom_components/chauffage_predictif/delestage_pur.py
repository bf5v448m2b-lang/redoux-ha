"""Délestage des radiateurs électriques : décisions PURES (ni Home Assistant, ni entrée-sortie, ni horloge).

La maison dépasse la puissance permise : on éteint quelques radiateurs, puis on les rallume un par un dès qu'il y a de la place. C'est
un confort, pas une protection : le disjoncteur reste la seule sécurité.

- Qui s'éteint : la pièce qui a le moins besoin de chaleur d'abord ; une pièce près du gel en dernier.
- Un radiateur qui veut s'allumer attend s'il n'y a pas la place.
- Chacun son tour : après TOUR_MIN sans chauffer, une pièce prend la place d'une autre qui en a moins besoin.
- Une mesure ne sert qu'une fois l'effet du dernier ordre visible (`REPONSE_S`) : sinon on éteindrait trop de radiateurs d'un coup.
- Sans mesure depuis MESURE_VIEILLE_MIN, on ne sait plus rien : les radiateurs suivent de nouveau le chauffage, et c'est signalé.

La puissance de chaque radiateur est apprise à chaque extinction isolée ; au départ, celle du réglage.

cfg : {"limite_w", "puissance_w"} ; ent : {"maintenant", "conso_w" (None : inconnue), "mesure" (instant de la mesure),
"radiateurs": {id: {"voulu" (le chauffage le demande), "allume" (relais réellement fermé), "besoin" (°C sous la consigne, None : inconnu),
"gel" (pièce froide)}}}. Mémoire en JSON : coupes {id: instant}, dernier {h, quoi, conso}, baisses {id: [W]}, engages [[instant, id]]."""
from datetime import datetime

MARGE = 0.05                    # on rallume sous 95 % de la limite, sinon le moindre appareil recouperait aussitôt
REPONSE_S = 15.0
COUPE_MIN = 3.0                 # un radiateur éteint le reste au moins ce temps
ENTRE_RETOURS_S = 60.0
TOUR_MIN = 20.0
TOUR_ECART_C = 0.3
MESURE_VIEILLE_MIN = 10.0
PUISSANCE_DEFAUT_W, PUISSANCE_MIN_W, PUISSANCE_MAX_W = 1500.0, 200.0, 4000.0
OBSERVATIONS, OBSERVATIONS_MIN = 7, 3      # médiane : un four éteint au même instant ne fausse pas la puissance d'un radiateur


def secondes(texte, maintenant):
    """Secondes écoulées, ou None si l'instant est illisible ou dans le futur (horloge corrigée)."""
    try:
        age = (maintenant - datetime.fromisoformat(texte)).total_seconds()
    except (TypeError, ValueError):
        return None
    return age if age >= -1 else None


def puissances(memoire):
    """{id: W} apprises : médiane des dernières baisses vues, dès qu'il y en a assez."""
    return {i: sorted(vues)[len(vues) // 2] for i, vues in (memoire.get("baisses") or {}).items() if len(vues) >= OBSERVATIONS_MIN}


def puissance(cfg, memoire, ident):
    return puissances(memoire).get(ident) or cfg.get("puissance_w") or PUISSANCE_DEFAUT_W


def _apprendre(memoire, conso):
    """Un seul radiateur éteint depuis la mesure d'avant : la baisse vue est sa puissance."""
    dernier = memoire.get("dernier") or {}
    if dernier.get("vu") or not dernier.get("coupe") or dernier.get("conso") is None:
        return
    dernier["vu"] = True
    baisse = dernier["conso"] - conso
    if PUISSANCE_MIN_W <= baisse <= PUISSANCE_MAX_W:
        vues = memoire.setdefault("baisses", {}).setdefault(dernier["coupe"], [])
        vues.append(round(baisse))
        del vues[:-OBSERVATIONS]


def decider(cfg, ent, memoire):
    """Un passage. Rend {"eteints": {id}, "raison", "aveugle", "disponible_w"} : les radiateurs demandés qui doivent rester éteints."""
    maintenant, limite, conso = ent["maintenant"], cfg["limite_w"], ent.get("conso_w")
    radiateurs, coupes = ent["radiateurs"], memoire.setdefault("coupes", {})
    for ident in [i for i in coupes if i not in radiateurs or not radiateurs[i]["voulu"]]:
        coupes.pop(ident)                                    # le chauffage ne le demande plus : rien à lui rendre
    age = None if ent.get("mesure") is None else (maintenant - ent["mesure"]).total_seconds()
    if conso is None or age is None or age > MESURE_VIEILLE_MIN * 60:
        coupes.clear()
        memoire["dernier"] = None
        return {"eteints": set(), "raison": "la puissance de la maison est inconnue", "aveugle": True, "disponible_w": None}

    def besoin(ident):
        r = radiateurs[ident]
        return (bool(r["gel"]), r["besoin"] if r["besoin"] is not None else 1.0)

    def ordre(coupe=None):
        memoire["dernier"] = {"h": maintenant.isoformat(), "conso": conso, "coupe": coupe}

    depuis_ordre = secondes((memoire.get("dernier") or {}).get("h"), maintenant)
    # La mesure tient-elle compte du dernier ordre ? Sinon on attend la suivante.
    a_jour = depuis_ordre is None or depuis_ordre - max(0.0, age) >= REPONSE_S
    resultat = {"raison": "", "aveugle": False, "disponible_w": round(limite - conso)}
    en_route = [i for i, r in radiateurs.items() if r["voulu"] and r["allume"] and i not in coupes]
    # Un radiateur que le chauffage vient de demander, relais encore ouvert : il lui faut une place.
    nouveaux = [i for i, r in radiateurs.items() if r["voulu"] and not r["allume"] and i not in coupes]
    if a_jour:
        _apprendre(memoire, conso)
    if a_jour and conso > limite and en_route:
        a_gagner, choisis = conso - limite, []
        for ident in sorted(en_route, key=besoin):
            if a_gagner <= 0:
                break
            choisis.append(ident)
            a_gagner -= puissance(cfg, memoire, ident)
        for ident in choisis:
            coupes[ident] = maintenant.isoformat()
        ordre(choisis[0] if len(choisis) == 1 else None)
    # Radiateurs allumés depuis peu, que la mesure ne voit pas encore : leur puissance est déjà prise.
    memoire["engages"] = [x for x in memoire.get("engages") or [] if x[1] in radiateurs
                          and (secondes(x[0], maintenant) or 0.0) - max(0.0, age) < REPONSE_S]
    libre = limite * (1 - MARGE) - conso - sum([puissance(cfg, memoire, x[1]) for x in memoire["engages"]])
    accordes = {x[1] for x in memoire["engages"]}            # sa place est déjà prise : le relais n'a pas encore suivi
    places = [i for i in nouveaux if i not in coupes and i not in accordes]
    for ident in sorted(places, key=besoin, reverse=True):
        if puissance(cfg, memoire, ident) <= libre:
            libre -= puissance(cfg, memoire, ident)          # il s'allume : le relais suit dès ce passage
            memoire["engages"].append([maintenant.isoformat(), ident])
            ordre()
        else:
            coupes[ident] = maintenant.isoformat()
    depuis_ordre = secondes((memoire.get("dernier") or {}).get("h"), maintenant)
    if a_jour and coupes and conso <= limite and (depuis_ordre is None or depuis_ordre >= ENTRE_RETOURS_S):
        prets = [i for i in coupes if (secondes(coupes[i], maintenant) or 0.0) >= COUPE_MIN * 60 or secondes(coupes[i], maintenant) is None]
        rendu = next((i for i in sorted(prets, key=besoin, reverse=True) if puissance(cfg, memoire, i) <= libre), None)
        if rendu is not None:
            coupes.pop(rendu)
            memoire["engages"].append([maintenant.isoformat(), rendu])
            ordre()
        else:
            _tour(cfg, memoire, coupes, prets, en_route, besoin, libre, maintenant, ordre)
    if coupes:
        resultat["raison"] = "%d radiateur%s en attente : la maison consomme %d W pour %d W permis" % (
            len(coupes), "s" if len(coupes) > 1 else "", conso, limite)
    resultat["eteints"] = set(coupes)
    return resultat


def _tour(cfg, memoire, coupes, prets, en_route, besoin, libre, maintenant, ordre):
    """Une pièce attend depuis longtemps : elle prend la place de celle qui en a nettement moins besoin."""
    longs = [i for i in prets if (secondes(coupes[i], maintenant) or 0.0) >= TOUR_MIN * 60]
    allumes = [i for i in en_route if i not in coupes]
    if not longs or not allumes:
        return
    attend, cede = max(longs, key=besoin), min(allumes, key=besoin)
    gel_a, besoin_a = besoin(attend)
    gel_c, besoin_c = besoin(cede)
    if (gel_a, besoin_a) > (gel_c, besoin_c + TOUR_ECART_C) and puissance(cfg, memoire, attend) <= libre + puissance(cfg, memoire, cede):
        coupes[cede] = maintenant.isoformat()                # l'autre sera rendu au passage suivant, une fois la place mesurée
        ordre(cede)
