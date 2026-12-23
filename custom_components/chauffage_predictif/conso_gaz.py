"""Consommation de gaz par jour, semaine, mois et année (module PUR : aucune importation de Home Assistant).

Entrée : les relevés de GRDF `{"AAAA-MM-JJ": {"kwh": ...}}` (journées gazières de 6 h à 6 h, gardées 400 jours par le
moteur) et le prix du kWh (hors abonnement). Les relevés arrivent 2 à 3 jours après la consommation : une période en
cours est donc toujours incomplète, ce que les résultats indiquent (`complete`, `jours`, `jours_total`).

Arrondis : kWh à 0,1 ; euros à 0,01. Sans prix (absent, nul ou illisible), les euros valent None."""
import calendar as _calendrier
from datetime import date, timedelta

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def prix_valide(prix):
    """Prix du kWh en nombre positif, ou None."""
    try:
        valeur = float(prix)
    except (TypeError, ValueError):
        return None
    if valeur != valeur or valeur <= 0:
        return None
    return valeur


def _jour(texte):
    try:
        return date.fromisoformat(str(texte)[:10])
    except (TypeError, ValueError):
        return None


def _kwh(valeur):
    try:
        kwh = float(valeur)
    except (TypeError, ValueError):
        return None
    return kwh if kwh == kwh else None


def jours_releves(releves):
    """Relevés lisibles, triés par date : [(date, kWh)]. Les entrées illisibles sont ignorées."""
    sortie = []
    if not isinstance(releves, dict):
        return sortie
    for cle, valeur in releves.items():
        jour = _jour(cle)
        kwh = _kwh(valeur.get("kwh") if isinstance(valeur, dict) else valeur)
        if jour is not None and kwh is not None:
            sortie.append((jour, kwh))
    sortie.sort()
    return sortie


def _euros(kwh, prix):
    return None if kwh is None or prix is None else round(kwh * prix, 2)


def periode(jours, debut, fin, prix):
    """Totaux des jours connus entre `debut` et `fin` (inclus). `jours` : [(date, kWh)] (voir `jours_releves`)."""
    choisis = [(j, k) for j, k in jours if debut <= j <= fin]
    total = sum(k for _j, k in choisis)
    prix = prix_valide(prix)
    jours_total = (fin - debut).days + 1
    return {"debut": debut.isoformat(), "fin": fin.isoformat(),
            "kwh": round(total, 1) if choisis else None, "euros": _euros(total, prix) if choisis else None,
            "jours": len(choisis), "jours_total": jours_total,
            "dernier_jour": choisis[-1][0].isoformat() if choisis else None,
            "complete": len(choisis) == jours_total}


def _bornes_semaine(jour):
    debut = jour - timedelta(days=jour.weekday())
    return debut, debut + timedelta(days=6)


def _bornes_mois(annee, mois):
    return date(annee, mois, 1), date(annee, mois, _calendrier.monthrange(annee, mois)[1])


def _decaler_mois(annee, mois, delta):
    index = annee * 12 + (mois - 1) + delta
    return index // 12, index % 12 + 1


def libelle_mois(annee, mois):
    return "%s %d" % (MOIS[mois - 1], annee)


def totaux(releves, prix, aujourdhui):
    """Dernier jour connu, semaine (lundi à dimanche, ISO), mois et année en cours, et les mêmes périodes d'avant."""
    jours = jours_releves(releves)
    prix = prix_valide(prix)
    dernier = None
    if jours:
        j, k = jours[-1]
        dernier = {"date": j.isoformat(), "kwh": round(k, 1), "euros": _euros(k, prix)}
    debut_s, fin_s = _bornes_semaine(aujourdhui)
    debut_sp, fin_sp = _bornes_semaine(debut_s - timedelta(days=1))
    debut_m, fin_m = _bornes_mois(aujourdhui.year, aujourdhui.month)
    debut_mp, fin_mp = _bornes_mois(*_decaler_mois(aujourdhui.year, aujourdhui.month, -1))
    annee = aujourdhui.year
    return {"prix": prix, "dernier_jour": dernier,
            "semaine": periode(jours, debut_s, fin_s, prix), "semaine_precedente": periode(jours, debut_sp, fin_sp, prix),
            "mois": periode(jours, debut_m, fin_m, prix), "mois_precedent": periode(jours, debut_mp, fin_mp, prix),
            "annee": periode(jours, date(annee, 1, 1), date(annee, 12, 31), prix),
            "annee_precedente": periode(jours, date(annee - 1, 1, 1), date(annee - 1, 12, 31), prix)}


def par_mois(releves, prix, n=12, aujourdhui=None):
    """Les `n` derniers mois, du plus ancien au plus récent, jusqu'au mois d'`aujourdhui` (à défaut, celui du dernier
    jour connu). Liste vide sans relevé ni date."""
    jours = jours_releves(releves)
    fin = aujourdhui or (jours[-1][0] if jours else None)
    if fin is None or n < 1:
        return []
    sortie = []
    for decalage in range(-(n - 1), 1):
        annee, mois = _decaler_mois(fin.year, fin.month, decalage)
        debut, dernier = _bornes_mois(annee, mois)
        p = periode(jours, debut, dernier, prix)
        p.update({"mois": "%04d-%02d" % (annee, mois), "libelle": libelle_mois(annee, mois)})
        sortie.append(p)
    return sortie


def par_semaine(releves, prix, n=8, aujourdhui=None):
    """Les `n` dernières semaines ISO (lundi à dimanche), du plus ancien au plus récent."""
    jours = jours_releves(releves)
    fin = aujourdhui or (jours[-1][0] if jours else None)
    if fin is None or n < 1:
        return []
    lundi, _dimanche = _bornes_semaine(fin)
    sortie = []
    for i in range(n - 1, -1, -1):
        debut = lundi - timedelta(days=7 * i)
        sortie.append(periode(jours, debut, debut + timedelta(days=6), prix))
    return sortie
