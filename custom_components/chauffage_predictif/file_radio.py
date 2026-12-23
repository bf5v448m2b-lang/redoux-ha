"""File des ordres radio (module PUR : aucune importation de Home Assistant).

Le dongle Zigbee n'aime pas les rafales. Ce module décide, sans rien envoyer lui-même :
- quel est l'écart minimal entre deux ordres envoyés à des appareils (`Ordonnanceur`) ;
- si un ordre identique vient déjà de partir (`Doublons`) ;
- combien d'ordres sont partis, par heure glissante et par jour, appareil par appareil (`Compteur`) ;
- quand l'envoi devient excessif (`depassements`).
La colle (`file_radio_ha.py`) applique ces décisions aux appels de service de Home Assistant.
"""
import json
from collections import deque

# --- Espacement -------------------------------------------------------------------------------------------------------
# Écart minimal entre deux ordres envoyés à des appareils (têtes, relais, volets, radiateurs) : le dongle traite les ordres
# l'un après l'autre et perd ceux qui arrivent en rafale.
ECART_APPAREILS_S = 0.5
# Écart minimal avant l'ordre d'un volet : un volet est un moteur, ses ordres partent l'un après l'autre.
ECART_VOLETS_S = 1.0
# Domaines d'appel de service qui vont à un appareil ; le reste (calendrier, météo, notification) n'est jamais retardé.
DOMAINES_APPAREILS = frozenset({"climate", "switch", "number", "cover", "light", "zha", "select"})

# --- Doublons ---------------------------------------------------------------------------------------------------------
# Un ordre identique (même appareil, même service, mêmes données) au dernier ordre envoyé à cet appareil il y a moins de
# 30 s est sauté : HA n'a pas encore relu la valeur, le moteur la renvoie. Le moteur ne renvoie volontairement qu'à 4 min
# d'intervalle au plus court, donc aucun renvoi voulu n'est sauté. Jamais sautés : la minuterie du relais (domaine zha) et
# toute coupure.
FENETRE_DOUBLON_S = 30.0

# --- Compteur et seuils -----------------------------------------------------------------------------------------------
FENETRE_HEURE_S = 3600.0
NB_PLUS_SOLLICITES = 5
# Réparation si plus de 120 ordres en une heure en tout, ou plus de 30 en une heure vers un même appareil à pile.
SEUIL_ORDRES_HEURE_TOTAL = 120
SEUIL_ORDRES_HEURE_APPAREIL_PILE = 30


def est_appareil(domaine):
    """Vrai si l'appel de service va à un appareil (donc passe par la file)."""
    return domaine in DOMAINES_APPAREILS


def est_coupure(domaine, service):
    """Coupure de sécurité : `switch.turn_off` (relais de la chaudière ou d'un radiateur). Jamais retardée ni sautée."""
    return domaine == "switch" and service == "turn_off"


def cibles(domaine, donnees):
    """Appareils visés par un appel : entités (`entity_id`, texte ou liste) ou, pour une commande ZHA, l'adresse IEEE.
    Renvoie une liste de textes (vide si aucune cible lisible)."""
    donnees = donnees if isinstance(donnees, dict) else {}
    brut = donnees.get("entity_id")
    if isinstance(brut, str):
        liste = [brut]
    elif isinstance(brut, (list, tuple)):
        liste = [e for e in brut if isinstance(e, str)]
    else:
        liste = []
    if not liste and domaine == "zha" and isinstance(donnees.get("ieee"), str):
        liste = ["zha:" + donnees["ieee"]]
    return liste


def empreinte(domaine, service, donnees):
    """Texte stable qui décrit un ordre (pour reconnaître un doublon)."""
    try:
        return json.dumps([domaine, service, donnees], sort_keys=True, default=str)
    except (TypeError, ValueError):
        return repr((domaine, service, donnees))


class Ordonnanceur:
    """Réserve des créneaux d'envoi : deux ordres à des appareils sont séparés d'au moins l'écart demandé."""

    def __init__(self):
        self.dernier = None          # instant du dernier créneau réservé (secondes)

    def reserver(self, maintenant, ecart_s=ECART_APPAREILS_S, urgent=False):
        """Renvoie le temps à attendre (secondes, 0 si le créneau est libre). Un ordre urgent n'attend jamais : il passe en
        tête, et les suivants se rangent après lui."""
        if urgent:
            self.dernier = maintenant if self.dernier is None else max(self.dernier, maintenant)
            return 0.0
        creneau = maintenant if self.dernier is None else max(maintenant, self.dernier + ecart_s)
        self.dernier = creneau
        return creneau - maintenant


class Doublons:
    """Dernier ordre envoyé à chaque cible, pour sauter un ordre identique trop proche."""

    def __init__(self):
        self.derniers = {}           # {cible: (instant, empreinte)}

    def est_doublon(self, maintenant, cible, texte):
        trouve = self.derniers.get(cible)
        return trouve is not None and trouve[1] == texte and 0 <= maintenant - trouve[0] < FENETRE_DOUBLON_S

    def noter(self, maintenant, cible, texte):
        """Retient l'ordre ; renvoie ce qu'il y avait avant (pour l'annuler si l'envoi échoue)."""
        avant = self.derniers.get(cible)
        self.derniers[cible] = (maintenant, texte)
        if len(self.derniers) > 500:                      # borne de mémoire : on oublie les plus anciens
            for ancienne in sorted(self.derniers, key=lambda c: self.derniers[c][0])[:100]:
                del self.derniers[ancienne]
        return avant

    def oublier(self, cible, avant, maintenant_noté):
        """Annule `noter` après un envoi en échec (rétablit l'ordre précédent)."""
        if self.derniers.get(cible, (None,))[0] != maintenant_noté:
            return
        if avant is None:
            self.derniers.pop(cible, None)
        else:
            self.derniers[cible] = avant


class Compteur:
    """Ordres envoyés : par heure glissante et par jour, appareil par appareil (clés de texte)."""

    def __init__(self):
        self.recents = deque()       # (instant, cle) sur la dernière heure
        self.jour = None
        self.du_jour = {}            # {cle: nombre} pour `self.jour`

    def noter(self, maintenant, cle, jour):
        if jour != self.jour:
            self.jour = jour
            self.du_jour = {}
        self.recents.append((maintenant, cle))
        self.du_jour[cle] = self.du_jour.get(cle, 0) + 1
        self._purger(maintenant)

    def _purger(self, maintenant):
        while self.recents and maintenant - self.recents[0][0] > FENETRE_HEURE_S:
            self.recents.popleft()

    def derniere_heure(self, maintenant):
        """(total, {cle: nombre}) sur l'heure écoulée."""
        self._purger(maintenant)
        par = {}
        for _t, cle in self.recents:
            par[cle] = par.get(cle, 0) + 1
        return len(self.recents), par

    def aujourd_hui(self, jour):
        """(total, {cle: nombre}) du jour ; vide si le jour a changé depuis le dernier ordre."""
        if jour != self.jour:
            return 0, {}
        return sum(self.du_jour.values()), dict(self.du_jour)


def plus_sollicites(par_appareil, n=NB_PLUS_SOLLICITES):
    """Les `n` appareils qui ont reçu le plus d'ordres : [(cle, nombre)], du plus au moins sollicité (égalité : ordre des clés)."""
    return sorted(par_appareil.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def depassements(total, par_appareil, appareils_a_pile):
    """Excès à signaler : {"total": n ou None, "appareils": {cle: n}}. `appareils_a_pile` : clés des appareils à pile."""
    return {"total": total if total > SEUIL_ORDRES_HEURE_TOTAL else None,
            "appareils": {c: n for c, n in par_appareil.items()
                          if c in appareils_a_pile and n > SEUIL_ORDRES_HEURE_APPAREIL_PILE}}
