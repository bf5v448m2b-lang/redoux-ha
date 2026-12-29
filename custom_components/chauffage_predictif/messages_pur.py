"""Messages envoyés au téléphone (module PUR) : désactivés, standards ou urgents, selon leur sujet et l'heure.

Le moteur envoie ses messages sans rien savoir de ces réglages ; `messages_ha` les applique au passage. Aux heures où un genre de
message est désactivé, celui du moteur attend et part ensuite : une panne de nuit est connue au matin. Les notifications affichées
dans Home Assistant ne changent pas."""

ALERTES, INFOS = "alertes", "infos"
OUVRIR, FERMER = "ouvrir", "fermer"          # fenêtres : voir `aeration_ha`
NIVEAUX = ["non", "normale", "urgente"]
# Titres du moteur qui sont de simples informations. Tout autre titre est une alerte : dans le doute, on prévient.
TITRES_INFOS = ("Chauffage - résumé du jour", "Chauffage - piles", "Chauffage - calendrier", "Chauffage - programmation",
                "Chauffage - préchauffe", "Chauffage - fenêtre", "Chauffage - sonde extérieure", "Chaudière : consommation du jour")
DEFAUTS = {ALERTES: "urgente", INFOS: "normale", OUVRIR: "urgente", FERMER: "urgente",
           "prevision": True, "prevision_heure": "21:00",
           "calme": True, "calme_debut": "23:00", "calme_fin": "07:00",            # standards désactivées
           "sourdine": True, "sourdine_debut": "23:00", "sourdine_fin": "07:00",   # urgentes désactivées
           "jour": False, "jour_debut": "09:00", "jour_fin": "17:00",              # seconde plage du même genre
           "discret": True}                                # pendant ces deux plages, une urgente arrive quand même, en standard
PLAGES = ("calme", "sourdine", "jour")
INTERRUPTEURS = PLAGES + ("discret",)
HEURES = ("prevision_heure",) + tuple(nom + bord for nom in PLAGES for bord in ("_debut", "_fin"))
ATTENTE_MAX = 20
# iPhone : « notification urgente » (elle passe le mode Concentration) ; Android : livrée aussitôt, même en veille.
URGENTE = {"push": {"interruption-level": "time-sensitive"}, "ttl": 0, "priority": "high"}


def valeur(reglages, cle):
    v = (reglages or {}).get(cle)
    return DEFAUTS[cle] if v is None else v


def famille(titre):
    return INFOS if titre in TITRES_INFOS else ALERTES


def plage(reglages, nom):
    """(début, fin) « HH:MM » ; deux heures égales si elle est éteinte."""
    return (valeur(reglages, nom + "_debut"), valeur(reglages, nom + "_fin")) if valeur(reglages, nom) else ("00:00", "00:00")


def dans_la_plage(reglages, nom, heure):
    """`heure` : « HH:MM ». La plage peut passer minuit ; éteinte ou sans durée, elle n'existe pas."""
    debut, fin = plage(reglages, nom)
    return debut <= heure < fin if debut <= fin else heure >= debut or heure < fin


def plages_de(reglages, sujet):
    """Heures où les messages de ce sujet sont désactivés, selon leur genre ; une urgente peut en avoir deux. La prévision du soir est
    standard."""
    if sujet not in (ALERTES, INFOS, OUVRIR, FERMER) or valeur(reglages, sujet) != "urgente":
        return ("calme",)
    return ("sourdine", "jour") if valeur(reglages, "sourdine") else ()


def plages_muettes(reglages, sujet):
    """[(début, fin)] où rien ne part pour ce sujet : une urgente remplacée par une standard, elle, part toujours."""
    noms = plages_de(reglages, sujet)
    return [] if noms != ("calme",) and valeur(reglages, "discret") else [plage(reglages, n) for n in noms]


def decider(reglages, sujet, heure):
    """« non », « attendre », « normale » ou « urgente »."""
    niveau = valeur(reglages, sujet)
    if niveau == "non" or not any(dans_la_plage(reglages, n, heure) for n in plages_de(reglages, sujet)):
        return niveau
    return "normale" if niveau == "urgente" and valeur(reglages, "discret") else "attendre"


def habiller(service, donnees, decision):
    """Données de l'appel ; seule l'application mobile connaît les notifications urgentes."""
    if decision != "urgente" or not str(service).startswith("mobile_app_"):
        return donnees
    return dict(donnees, data=dict(donnees.get("data") or {}, **URGENTE))


def mettre_en_attente(attente, service, donnees, identifiant):
    """Le dernier message d'un même sujet remplace le précédent. `identifiant` : notification de Home Assistant jumelle, ou None."""
    garde = [m for m in attente if identifiant is None or (m["service"], m["identifiant"]) != (service, identifiant)]
    return (garde + [{"service": service, "donnees": dict(donnees), "identifiant": identifiant}])[-ATTENTE_MAX:]


def oublier(attente, identifiant):
    """Le problème est réglé avant la fin de la plage : son message n'a plus d'objet."""
    return [m for m in attente if m["identifiant"] != identifiant]
