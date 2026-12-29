"""Bilan de chaque pièce sur 24 heures (module PUR) : tient-elle sa consigne ?

Un relevé toutes les 5 minutes, [instant, °C, consigne, mode], gardé 24 h. Pendant le Confort seulement : écart habituel (médiane des
écarts absolus), plus grand dépassement, temps à plus de 1 °C sous la consigne. La première heure d'un Confort ne compte pas : la
montée se juge ailleurs. Moins d'une heure de Confort : rien n'est affirmé."""
from datetime import datetime, timedelta

PAS_MIN = 5.0
DUREE = timedelta(hours=24)
MONTEE = timedelta(hours=1)
TROU = timedelta(minutes=15)
SOUS_C = 1.0
RELEVES_MIN = 12


def _nombre(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def noter(memoire, maintenant, zones):
    """Ajoute les relevés du passage ; `zones` : publiées par le moteur. Vrai si quelque chose a été noté."""
    dernier = memoire.get("h")
    if dernier:
        age = (maintenant - datetime.fromisoformat(dernier)).total_seconds() / 60.0
        if 0 <= age < PAS_MIN - 0.5:
            return False
    memoire["h"] = maintenant.isoformat()
    pieces = memoire.setdefault("pieces", {})
    for cle in [c for c in pieces if c not in zones]:
        pieces.pop(cle)
    limite = (maintenant - DUREE).isoformat()
    for cle, z in zones.items():
        t, cible = _nombre(z.get("temperature")), _nombre(z.get("cible_optimisee"))
        liste = [r for r in pieces.get(cle, []) if limite <= r[0] < maintenant.isoformat()]
        if t is not None and cible is not None and z.get("source_temperature", "sonde") == "sonde":
            liste.append([maintenant.isoformat(), round(t, 2), cible, z.get("mode_calendrier")])
        pieces[cle] = liste
    return True


def bilan(releves):
    """{ecart, depassement, sous_h, confort_h} ou None."""
    retenus, debut, avant, precedent = [], None, None, None
    for h, t, cible, mode in releves:
        instant = datetime.fromisoformat(h)
        if precedent is not None and instant - precedent > TROU:
            debut = None                             # arrêt de Home Assistant : on ne sait pas ce qui s'est passé entre-temps
        precedent = instant
        if mode != "CONFORT":
            debut, avant = None, None
            continue
        if debut is None or cible != avant:
            debut, avant = instant, cible
        if instant - debut >= MONTEE:
            retenus.append(t - cible)
    if len(retenus) < RELEVES_MIN:
        return None
    absolus = sorted(abs(e) for e in retenus)
    return {"ecart": round(absolus[len(absolus) // 2], 1), "depassement": round(max(0.0, max(retenus)), 1),
            "sous_h": round(sum(1 for e in retenus if e < -SOUS_C) * PAS_MIN / 60.0, 1), "confort_h": round(len(retenus) * PAS_MIN / 60.0, 1)}


def _degres(v):
    return ("%.1f" % v).replace(".", ",") + " °C"


def phrase(b):
    """Une phrase pour l'onglet Pièces."""
    if b is None:
        return "Pas encore assez de Confort mesuré sur 24 heures."
    texte = "Sur %d h de Confort : écart habituel %s, au plus %s au-dessus de la consigne" % (round(b["confort_h"]), _degres(b["ecart"]), _degres(b["depassement"]))
    if b["sous_h"] >= 0.25:
        texte += ", et %s h à plus de 1 °C en dessous" % ("%g" % b["sous_h"]).replace(".", ",")
    return texte + "."
