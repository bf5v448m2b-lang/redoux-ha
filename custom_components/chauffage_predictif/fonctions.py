"""Fonctions facultatives activables depuis le panneau « Chauffage » (module PUR : aucune importation de Home Assistant).

Sept fonctions : suivi du gaz, volets, humidité, piles, essais pendant l'absence, thermomètre extérieur, notifications.
Quatre ont leur propre onglet dans le panneau tant qu'elles sont actives (gaz, volets, piles, essais) ; l'humidité, le
thermomètre extérieur et les notifications se règlent seulement dans la carte « Fonctions ». Ce module décide ce qui se teste sans Home Assistant : fonctions utiles selon le type de chauffage,
lignes « trouvé / manquant », refus d'activation, options à écrire. La colle (`fonctions_ha.py`) rassemble ce que HA
sait (capteurs Gazpar, thermomètres, services de messages, volets déclarés) et écrit les options de l'entrée.

Désactiver une fonction retire son option et rien d'autre : la mémoire apprise, les relevés et l'historique sont gardés."""
import copy

from . import descriptions, radiateurs_electriques, reglages_pur, textes_info
from .moteur import chauffage_fiche

GAZ = textes_info.FONCTION_GAZ
VOLETS = textes_info.FONCTION_VOLETS
HUMIDITE = textes_info.FONCTION_HUMIDITE
PILES = textes_info.FONCTION_PILES
ESSAIS = textes_info.FONCTION_ESSAIS
EXTERIEUR = textes_info.FONCTION_EXTERIEUR
NOTIFICATIONS = textes_info.FONCTION_NOTIFICATIONS

ORDRE = (GAZ, VOLETS, HUMIDITE, PILES, ESSAIS, EXTERIEUR, NOTIFICATIONS)
# Fonctions qui ont leur onglet dans le panneau (dans l'ordre des onglets) : clé -> (adresse de l'onglet, titre de l'onglet).
# L'humidité n'en a pas (comme le thermomètre extérieur et les notifications) : elle se règle seulement dans l'onglet Fonctions.
# L'onglet des piles porte aussi le suivi du signal Zigbee.
ONGLETS = {GAZ: ("gaz", "Gaz"), VOLETS: ("volets", "Volets"), PILES: ("piles", "Piles et signal"), ESSAIS: ("essais", "Essais")}
# Fonctions qui n'existent pas pour un chauffage électrique (pas de chaudière à gaz).
SANS_ELECTRIQUE = (GAZ,)

# clé -> (titre, une phrase qui dit à quoi elle sert)
INFOS = {
    GAZ: ("Suivi du gaz", "Suit votre consommation de gaz et son coût, jour par jour."),
    VOLETS: ("Volets roulants", "Lit la position de vos volets pour calculer le soleil, et peut aussi les piloter."),
    HUMIDITE: ("Humidité", "Repère les douches et les nuits dans les pièces qui ont un capteur d'humidité."),
    PILES: ("Suivi des piles et du signal", "Suit l'usure des piles et la qualité du signal Zigbee de vos appareils, et vous dit quand intervenir."),
    ESSAIS: ("Essais pendant l'absence",
             "Fait de courts essais de chauffe quand la maison est vide, pour mieux connaître vos pièces."),
    EXTERIEUR: ("Thermomètre extérieur", "Utilise un thermomètre placé dehors plutôt que la température de la météo."),
    NOTIFICATIONS: ("Notifications", "Envoie les alertes du chauffage sur votre téléphone."),
}

# Un onglet par fonction, rangé juste avant « Fonctions » et « Aide ».
CHAMPS_BOOLEENS = (VOLETS, HUMIDITE, PILES, ESSAIS)


def pertinentes(type_chauffage):
    """Fonctions utiles pour ce type de chauffage (le gaz n'existe pas en électrique)."""
    return [c for c in ORDRE if not (type_chauffage == radiateurs_electriques.TYPE_ELECTRIQUE and c in SANS_ELECTRIQUE)]


def titre(cle):
    return INFOS[cle][0]


def est_active(cle, options):
    """La fonction est activée dans les options de l'entrée (les mêmes critères que les entités et les onglets)."""
    o = options if hasattr(options, "get") else {}
    if cle == EXTERIEUR:
        return bool((o.get("exterieur") or {}).get("sonde"))
    if cle == NOTIFICATIONS:
        return bool((o.get("notifications") or {}).get("services"))
    return descriptions.option_active(cle, o)


def onglets_actifs(options):
    """[(clé, adresse, titre)] des fonctions actives qui ont un onglet, dans l'ordre des onglets. Le gaz n'a pas d'onglet
    en chauffage électrique."""
    type_ = radiateurs_electriques.type_chauffage(options)
    res = []
    for cle in pertinentes(type_):
        if cle in ONGLETS and est_active(cle, options):
            res.append((cle,) + ONGLETS[cle])
    return res


def adresse_onglet(cle):
    return ONGLETS[cle][0] if cle in ONGLETS else None


# ------------------------------------------------------------------ ce que HA a trouvé : contexte de la colle
# Contexte = {"gazpar": [{"valeur", "nom"}], "fenetres_volets": int, "humidites": int,
#             "thermometres": [{"valeur", "nom"}], "notifications": [{"valeur", "nom"}]}

def candidats_gazpar(etats, plateformes):
    """Capteurs de gaz de GrDF Gazpar : {"valeur", "nom"}. `etats` : [{"entity_id", "attributes"}] (états de HA),
    `plateformes` : {entité: intégration qui la fournit}. Un capteur est retenu s'il vient de l'intégration `gazpar` ou
    s'il est un capteur d'énergie ou de gaz qui porte l'attribut `daily`."""
    res = []
    for e in sorted(etats, key=lambda x: x["entity_id"]):
        eid = e["entity_id"]
        if not eid.startswith("sensor."):
            continue
        attrs = e.get("attributes") or {}
        if plateformes.get(eid) == "gazpar" or (attrs.get("device_class") in ("energy", "gas") and "daily" in attrs):
            res.append({"valeur": eid, "nom": attrs.get("friendly_name") or eid.split(".", 1)[1].replace("_", " ")})
    return res


def nom_service_notification(service):
    """Nom d'usage d'un service de messages (« notify.mobile_app_pixel_8 » -> « Application mobile : pixel 8 »)."""
    reste = service.split(".", 1)[-1]
    if reste == "notify":
        return "Notification par défaut"
    if reste.startswith("mobile_app_"):
        return "Application mobile : " + reste[len("mobile_app_"):].replace("_", " ")
    return reste.replace("_", " ").capitalize()


def candidats_notifications(services):
    """[{"valeur", "nom"}] pour les services « notify.xxx » donnés."""
    return [{"valeur": s, "nom": nom_service_notification(s)} for s in services]


def candidats_thermometres(thermometres, pieces_sondes, actuel=None):
    """Thermomètres extérieurs possibles : les capteurs de température qui ne sont pas la sonde d'une pièce du chauffage.
    `thermometres` : [{"entite", "nom"}] ; la sonde déjà choisie reste proposée."""
    exclus = set(p for p in pieces_sondes if p)
    res = []
    for t in thermometres:
        if t["entite"] in exclus and t["entite"] != actuel:
            continue
        res.append({"valeur": t["entite"], "nom": t["nom"]})
    return res


# ------------------------------------------------------------------ lignes « trouvé / manquant »
def etat_prerequis(cle, ctx):
    """Lignes « ✓ … » (trouvé) ou « ✗ … » (manquant, avec ce qu'il faut faire) pour une fonction."""
    if cle == GAZ:
        n = len(ctx.get("gazpar") or [])
        if n == 0:
            return ["✗ Aucun capteur Gazpar trouvé : installez l'intégration GrDF Gazpar depuis le Marketplace de Home Assistant (Paramètres, Marketplace), ajoutez votre compte GRDF "
                    "puis revenez ici."]
        if n == 1:
            return ["✓ Capteur Gazpar trouvé : %s." % ctx["gazpar"][0]["nom"]]
        return ["✓ %d capteurs Gazpar trouvés : choisissez le vôtre." % n]
    if cle == VOLETS:
        n = int(ctx.get("fenetres_volets") or 0)
        if n == 0:
            return ["✗ Aucune fenêtre n'a de volet : ouvrez la page de l'intégration, la pièce concernée, puis ses "
                    "fenêtres, et choisissez le volet de chaque fenêtre."]
        return ["✓ %d fenêtre%s avec un volet trouvée%s." % (n, "s" if n > 1 else "", "s" if n > 1 else "")]
    if cle == HUMIDITE:
        n = int(ctx.get("humidites") or 0)
        if n == 0:
            return ["✗ Aucune pièce n'a de capteur d'humidité : ouvrez la page de l'intégration, la pièce concernée, et "
                    "choisissez son capteur."]
        return ["✓ %d pièce%s avec un capteur d'humidité." % (n, "s" if n > 1 else "")]
    if cle == PILES:
        return ["✓ Rien à installer : vos thermomètres et vos têtes sont suivis."]
    if cle == ESSAIS:
        return ["✓ Rien à installer."]
    if cle == EXTERIEUR:
        n = len(ctx.get("thermometres") or [])
        if n == 0:
            return ["✗ Aucun thermomètre disponible hors de vos pièces : sans lui, la température extérieure vient de la "
                    "météo."]
        return ["✓ %d thermomètre%s possible%s trouvé%s." % (n, "s" if n > 1 else "", "s" if n > 1 else "", "s" if n > 1 else "")]
    if cle == NOTIFICATIONS:
        n = len(ctx.get("notifications") or [])
        if n == 0:
            return ["✗ Aucun service de messages trouvé : installez l'application Home Assistant sur votre téléphone, "
                    "puis revenez ici."]
        return ["✓ %d destination%s trouvée%s." % (n, "s" if n > 1 else "", "s" if n > 1 else "")]
    return []


# ------------------------------------------------------------------ réglages actuels
def reglages_actuels(cle, options):
    """Valeurs actuelles utiles à l'activation."""
    o = options if hasattr(options, "get") else {}
    if cle == GAZ:
        g = (o.get("options") or {}).get("gaz") or {}
        return {"gazpar": g.get("gazpar"), "prix_kwh": g.get("prix_kwh"),
                "debut_journee_h": g.get("debut_journee_h", chauffage_fiche.GAZ_DEBUT_JOURNEE_DEFAUT_H)}
    if cle == EXTERIEUR:
        return {"sonde": (o.get("exterieur") or {}).get("sonde")}
    if cle == NOTIFICATIONS:
        return {"services": list((o.get("notifications") or {}).get("services") or [])}
    return {}


def choix(cle, ctx):
    """Candidats à proposer dans la carte (noms d'usage, valeur technique à part)."""
    if cle == GAZ:
        return list(ctx.get("gazpar") or [])
    if cle == EXTERIEUR:
        return list(ctx.get("thermometres") or [])
    if cle == NOTIFICATIONS:
        return list(ctx.get("notifications") or [])
    return []


# ------------------------------------------------------------------ refus et options à écrire
def _valeurs(candidats):
    return [c["valeur"] for c in candidats]


def refus(cle, ctx, options, reglages):
    """None si la fonction peut être activée, sinon (clé de message traduit, valeurs du message)."""
    reglages = reglages if isinstance(reglages, dict) else {}
    actuels = reglages_actuels(cle, options)
    if cle == GAZ:
        candidats = ctx.get("gazpar") or []
        capteur = reglages.get("gazpar") or actuels.get("gazpar")
        if not capteur and len(candidats) == 1:
            capteur = candidats[0]["valeur"]
        if not candidats and not capteur:
            return "fonction_gaz_sans_capteur", {}
        if not capteur:
            return "fonction_gaz_choix", {}
        if capteur not in _valeurs(candidats) and capteur != actuels.get("gazpar"):
            return "fonction_gaz_choix", {}
        prix = reglages.get("prix_kwh") if reglages.get("prix_kwh") not in (None, "") else actuels.get("prix_kwh")
        if reglages_pur.prix_valide(prix)[0] is None:
            return "fonction_gaz_prix", {"mini": reglages_pur.PRIX_MIN, "maxi": reglages_pur.PRIX_MAX}
        debut = reglages.get("debut_journee_h", actuels.get("debut_journee_h"))
        try:
            if not 0 <= int(debut) <= 23:
                raise ValueError
        except (TypeError, ValueError):
            return "fonction_gaz_debut", {}
        return None
    if cle == VOLETS:
        return None if int(ctx.get("fenetres_volets") or 0) > 0 else ("fonction_volets_sans_fenetre", {})
    if cle == HUMIDITE:
        return None if int(ctx.get("humidites") or 0) > 0 else ("fonction_humidite_sans_capteur", {})
    if cle == EXTERIEUR:
        sonde = reglages.get("sonde") or actuels.get("sonde")
        if not sonde or (sonde not in _valeurs(ctx.get("thermometres") or []) and sonde != actuels.get("sonde")):
            return "fonction_exterieur_choix", {}
        return None
    if cle == NOTIFICATIONS:
        services = reglages.get("services") if "services" in reglages else actuels.get("services")
        services = [s for s in (services or []) if isinstance(s, str)]
        permis = _valeurs(ctx.get("notifications") or []) + list(actuels.get("services") or [])
        if not services or any(s not in permis for s in services):
            return "fonction_notifications_choix", {}
        return None
    return None


def options_apres(cle, active, options, ctx, reglages=None):
    """Copie des options de l'entrée avec la fonction activée ou désactivée (aucune vérification : voir `refus`)."""
    reglages = reglages if isinstance(reglages, dict) else {}
    o = copy.deepcopy(dict(options))
    sec = dict(o.get("options") or {})
    actuels = reglages_actuels(cle, options)
    if cle == GAZ:
        sec.pop("gaz", None)
        if active:
            candidats = ctx.get("gazpar") or []
            capteur = reglages.get("gazpar") or actuels.get("gazpar") or (candidats[0]["valeur"] if len(candidats) == 1 else None)
            prix = reglages.get("prix_kwh") if reglages.get("prix_kwh") not in (None, "") else actuels.get("prix_kwh")
            debut = reglages.get("debut_journee_h", actuels.get("debut_journee_h"))
            sec["gaz"] = {"gazpar": capteur, "prix_kwh": reglages_pur.prix_valide(prix)[0], "debut_journee_h": int(debut)}
    elif cle in CHAMPS_BOOLEENS:
        sec[cle] = bool(active)
        if cle == VOLETS and not active:
            # Sans lecture des volets, leur pilotage n'a plus de sens et ne doit pas continuer sans onglet pour le surveiller.
            pilotage = dict(o.get("volets_pilotage") or {})
            if pilotage.get("actif"):
                pilotage["actif"] = False
                o["volets_pilotage"] = pilotage
    elif cle == EXTERIEUR:
        ancien = o.get("exterieur") or {}
        o.pop("exterieur", None)
        if active:
            sonde = reglages.get("sonde") or actuels.get("sonde")
            nouveau = {"sonde": sonde}
            if ancien.get("sonde") == sonde:
                for k in ("batterie", "rssi", "lqi"):
                    if ancien.get(k):
                        nouveau[k] = ancien[k]
            o["exterieur"] = nouveau
    elif cle == NOTIFICATIONS:
        services = reglages.get("services") if "services" in reglages else actuels.get("services")
        o["notifications"] = {"services": [s for s in (services or []) if isinstance(s, str)] if active else []}
    o["options"] = sec
    return o


def description(cle, options, ctx):
    """Ligne de `fonctions_lire` pour une fonction."""
    titre_, phrase = INFOS[cle]
    return {"cle": cle, "titre": titre_, "phrase": phrase, "prerequis": textes_info.prerequis_fonction(cle),
            "active": est_active(cle, options), "etat_prerequis": etat_prerequis(cle, ctx),
            "reglages": reglages_actuels(cle, options), "choix": choix(cle, ctx), "onglet": adresse_onglet(cle),
            "onglet_titre": ONGLETS[cle][1] if cle in ONGLETS else None}
