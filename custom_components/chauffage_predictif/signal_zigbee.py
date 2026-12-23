"""Qualité du signal Zigbee des appareils sans fil (module PUR : aucune importation de Home Assistant).

Un signal faible use la pile plus vite et fait perdre des ordres. Ce module range une mesure dans l'un de quatre niveaux
(« Bon », « Correct », « Faible », « Très faible »), écrit les lignes en langage courant (avec une pastille, la valeur, l'âge
de la mesure et la tendance sur 7 jours) et garde la moyenne de chaque jour pour la tendance. La colle (`signal_ha.py`) lit
les capteurs de Home Assistant et publie le résultat."""

# --- Bandes de qualité -----------------------------------------------------------------------------------------------
# RSSI (dBm) : mêmes bandes que `moteur/piles.py` (BANDES_RSSI) : bon >= -65 > correct >= -75 > faible >= -85 > très faible.
BANDES_RSSI = (-65.0, -75.0, -85.0)
# LQI (0 à 255, sans RSSI) : bon >= 150, correct >= 100, faible >= 50, très faible < 50.
BANDES_LQI = (150.0, 100.0, 50.0)
LQI_MAX = 255
NIVEAUX = ("bon", "correct", "faible", "tres_faible")
LIBELLES = ("Bon", "Correct", "Faible", "Très faible")
PASTILLES = ("🟢", "🟡", "🟠", "🔴")
NIVEAU_FAIBLE = 2              # à partir de ce niveau (faible, très faible) l'appareil est à surveiller

# --- Historique et tendance -------------------------------------------------------------------------------------------
HISTORIQUE_JOURS = 7           # jours gardés pour la tendance
TENDANCE_JOURS_MIN = 4         # jours de mesures nécessaires pour parler d'une tendance
TENDANCE_ECART_RSSI_DB = 5.0   # écart entre les deux premiers et les deux derniers jours : au-delà, baisse ou hausse
TENDANCE_ECART_LQI = 25.0
MESURE_PERIMEE_MIN = 24 * 60   # une mesure plus vieille que cela est annoncée comme ancienne

TITRE_CARTE = "Signal des appareils"
EXPLICATION = (
    "**Ce que disent les niveaux.** Bon : rien à faire. Correct : suffisant. Faible : l'appareil use sa pile plus vite et "
    "peut manquer un ordre. Très faible : des ordres se perdent.\n\n"
    "**À faire si le signal est faible.** Placez entre la clé Zigbee et l'appareil un appareil branché sur secteur qui "
    "relaie le Zigbee, par exemple une prise ou un relais. Éloignez la clé des ports USB 3 et du Wi-Fi.")
# Seuls les appareils dont le signal est lisible figurent dans la liste. Si aucun ne l'est, cette phrase dit quoi faire.
TEXTE_AUCUN_SIGNAL = ("Aucun signal n'est suivi pour l'instant. Pour le suivre, activez les capteurs de signal dans Home "
                      "Assistant : ouvrez l'appareil, puis activez ses capteurs de diagnostic.")


def _nombre(valeur):
    if valeur is None or isinstance(valeur, bool):
        return None
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


def niveau_rssi(rssi):
    """Niveau (0 bon, 1 correct, 2 faible, 3 très faible) d'un RSSI en dBm ; None si illisible."""
    valeur = _nombre(rssi)
    if valeur is None:
        return None
    for rang, seuil in enumerate(BANDES_RSSI):
        if valeur >= seuil:
            return rang
    return 3


def niveau_lqi(lqi):
    """Niveau d'un LQI (0 à 255) ; None si illisible."""
    valeur = _nombre(lqi)
    if valeur is None:
        return None
    for rang, seuil in enumerate(BANDES_LQI):
        if valeur >= seuil:
            return rang
    return 3


def texte_rssi(rssi):
    """« −72 dBm » (vrai signe moins)."""
    return ("%d dBm" % round(float(rssi))).replace("-", "−")


def texte_lqi(lqi):
    return "qualité %d sur %d" % (round(float(lqi)), LQI_MAX)


def evaluer(rssi, lqi):
    """Niveau d'un appareil : le RSSI s'il existe, sinon le LQI. Renvoie None si aucune des deux mesures n'est lisible,
    sinon {niveau (0 à 3), cle, libelle, pastille, valeur (texte entre parenthèses), mesure (« rssi » ou « lqi »),
    nombre (valeur mesurée)}."""
    n_rssi = niveau_rssi(rssi)
    if n_rssi is not None:
        return {"niveau": n_rssi, "cle": NIVEAUX[n_rssi], "libelle": LIBELLES[n_rssi], "pastille": PASTILLES[n_rssi],
                "valeur": texte_rssi(rssi), "mesure": "rssi", "nombre": float(rssi)}
    n_lqi = niveau_lqi(lqi)
    if n_lqi is not None:
        return {"niveau": n_lqi, "cle": NIVEAUX[n_lqi], "libelle": LIBELLES[n_lqi], "pastille": PASTILLES[n_lqi],
                "valeur": texte_lqi(lqi), "mesure": "lqi", "nombre": float(lqi)}
    return None


def texte_age(minutes):
    """Âge d'une mesure en langage courant."""
    if minutes is None:
        return "âge inconnu"
    minutes = max(0, int(minutes))
    if minutes < 2:
        return "à l'instant"
    if minutes < 60:
        return "il y a %d min" % minutes
    if minutes < 48 * 60:
        return "il y a %d h" % (minutes // 60)
    return "il y a %d jours" % (minutes // 1440)


# --- Tendance sur 7 jours ----------------------------------------------------------------------------------------------

def noter(jours, jour, valeur):
    """Ajoute une mesure à la moyenne du jour. `jours` : {« AAAA-MM-JJ » : [somme, nombre]} ; seuls les derniers jours sont
    gardés. Renvoie `jours`."""
    mesure = _nombre(valeur)
    if mesure is None:
        return jours
    ligne = jours.get(jour)
    if not isinstance(ligne, list) or len(ligne) != 2:
        ligne = [0.0, 0]
    jours[jour] = [round(ligne[0] + mesure, 3), ligne[1] + 1]
    for ancien in sorted(jours)[:-(HISTORIQUE_JOURS + 1)]:
        del jours[ancien]
    return jours


def tendance(jours, mesure):
    """Tendance sur les derniers jours : {etat (« stable », « baisse », « hausse » ou None), texte}. Compare la moyenne des
    deux premiers jours à celle des deux derniers ; sans au moins TENDANCE_JOURS_MIN jours de mesures, aucun avis."""
    moyennes = []
    for jour in sorted(jours or {}):
        ligne = jours[jour]
        if isinstance(ligne, list) and len(ligne) == 2 and ligne[1] > 0:
            moyennes.append(ligne[0] / ligne[1])
    if len(moyennes) < TENDANCE_JOURS_MIN:
        return {"etat": None, "texte": "tendance : pas encore assez de jours de mesures"}
    debut = sum(moyennes[:2]) / 2.0
    fin = sum(moyennes[-2:]) / 2.0
    ecart = fin - debut
    seuil = TENDANCE_ECART_RSSI_DB if mesure == "rssi" else TENDANCE_ECART_LQI
    unite = " dB" if mesure == "rssi" else ""
    chiffre = ("%+d%s" % (round(ecart), unite)).replace("-", "−")
    if ecart <= -seuil:
        return {"etat": "baisse", "texte": "tendance : en baisse (%s sur %d jours)" % (chiffre, HISTORIQUE_JOURS)}
    if ecart >= seuil:
        return {"etat": "hausse", "texte": "tendance : en hausse (%s sur %d jours)" % (chiffre, HISTORIQUE_JOURS)}
    return {"etat": "stable", "texte": "tendance : stable sur %d jours" % HISTORIQUE_JOURS}


# --- Lignes de la carte -------------------------------------------------------------------------------------------------

def ligne_appareil(nom, evaluation, age_min, suite_tendance):
    """Ligne en langage courant d'un appareil dont le signal est suivi. `evaluation` : résultat d'`evaluer` ; sans mesure
    lisible, l'appareil n'a pas de ligne (chaîne vide)."""
    if evaluation is None:
        return ""
    ancienne = age_min is not None and age_min > MESURE_PERIMEE_MIN
    morceaux = ["%s %s : %s (%s)" % (evaluation["pastille"], evaluation["libelle"], nom, evaluation["valeur"]),
                ("mesure ancienne, " if ancienne else "mesure ") + texte_age(age_min)]
    if suite_tendance and suite_tendance.get("texte"):
        morceaux.append(suite_tendance["texte"])
    return ", ".join(morceaux) + "."


def resume(appareils):
    """Phrase de synthèse : combien d'appareils ont un signal faible ou très faible. `appareils` : liste de dictionnaires
    portant `niveau` (None si non suivi)."""
    suivis = [a for a in appareils if a.get("niveau") is not None]
    if not suivis:
        return TEXTE_AUCUN_SIGNAL
    faibles = [a for a in suivis if a["niveau"] >= NIVEAU_FAIBLE]
    if not faibles:
        return "Le signal de vos appareils est bon ou correct."
    if len(faibles) == 1:
        return "Un appareil a un signal faible : %s." % faibles[0]["nom"]
    return "%d appareils ont un signal faible : %s." % (len(faibles), ", ".join(a["nom"] for a in faibles))
