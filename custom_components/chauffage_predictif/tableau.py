"""Tableau de bord « Redoux » généré : configuration Lovelace produite en Python (pure, testée) et inscription
du panneau dans la barre latérale (API interne de HA ; en cas d'échec, réparation et entités toujours utilisables).

Cartes du cœur seulement : tile, entities, history-graph, calendar, heading, markdown (+ vertical-stack).
Aucune importation de Home Assistant au niveau du module (la partie pure se teste sans HA)."""
import logging

from . import (config_modele, conso_gaz, descriptions, fonctions, langues, pac, radiateurs_electriques, reglages_conseilles, saison, schemas, signal_zigbee,
               textes_info, volets_pur)
from .const import DOMAIN, TITRE

_LOGGER = logging.getLogger(__name__)

URL_PANNEAU = "chauffage-predictif"
TITRE_PANNEAU = TITRE
CHEMIN = "/" + URL_PANNEAU + "/"
ID_REPARATION = "tableau_indisponible"

# Seuls types de cartes utilisés (le banc le vérifie).
TYPES_CARTES = ("tile", "entities", "history-graph", "calendar", "heading", "markdown", "vertical-stack", "conditional", "button", "section",
                "custom:chauffage-predictif-grille", "custom:chauffage-fonctions")

# Carte de l'intégration (JavaScript dans `frontend/grille.js`, servi par `carte_grille.py`) : grille horaire du programme.
CARTE_GRILLE = "custom:chauffage-predictif-grille"
# Carte « Fonctions » (JavaScript dans `frontend/fonctions.js`) : activer les fonctions facultatives sans quitter le panneau.
CARTE_FONCTIONS = "custom:chauffage-fonctions"
# Phrases des deux cartes JavaScript (`T("…")` dans `frontend/`) : elles leur sont remises traduites, dans leur configuration.
TEXTES_CARTES = {
    CARTE_GRILLE: ("Ça n'a pas marché : {0}", "erreur inconnue", "Réessayez dans un instant.", "Chargement du programme…",
                   "Aucune zone n'est réglée. Ajoutez une zone depuis la page de l'intégration.",
                   "Copie du programme de {0} : modifiez-le si besoin.",
                   "Semaine proposée : modifiez-la si besoin, puis appuyez sur Enregistrer.", "Annuler", "Enregistrer",
                   "Case orange = Confort. Le reste du temps = Éco. Une absence posée dans votre calendrier passe avant ce programme.",
                   "Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim", "suivre lundi", "suivre samedi", "comme lundi", "comme samedi", "modifié",
                   "Enregistrement…", "Programme enregistré : {0} événements"),
    CARTE_FONCTIONS: ("Seul un administrateur de Home Assistant peut changer ces fonctions.",
                      "{0} activé : la page {1} est ajoutée.", "{0} activé.", "{0} désactivé : la page {1} est retirée.", "{0} désactivé.",
                      "Activer ou désactiver une fonction recharge l'intégration en quelques secondes. Home Assistant ne redémarre pas.",
                      "Rechargement de l'intégration…", "Ça n'a pas marché : {0}", "erreur inconnue", "Réessayez dans un instant.",
                      "Fonctions facultatives", "Chargement des fonctions…", "Activée", "Désactivée", "Ce qu'il faut", "Capteur de gaz",
                      "Thermomètre extérieur", "Choisissez…", "Prix du kWh en euros (hors abonnement)",
                      "Les relevés de GRDF arrivent 2 à 3 jours après la consommation.", "Où envoyer les alertes", "Activer",
                      "Enregistrer les choix", "Désactiver", "Activation en cours…", "Désactivation en cours…",
                      "Le rechargement prend plus de temps que prévu. Rechargez la page dans un instant."),
}
TEXTE_PROGRAMME_PAC = ("Touchez ou glissez le doigt sur les demi-heures où vous voulez être bien : au chaud l'hiver, au frais l'été si la "
                       "climatisation est activée. Puis appuyez sur **Enregistrer**. Choisissez la zone avec les boutons du haut.")
TEXTE_PROGRAMME = ("Touchez ou glissez le doigt sur les demi-heures où vous voulez avoir chaud, puis appuyez sur "
                   "**Enregistrer**. Choisissez la zone avec les boutons du haut.")

HEURES_JOUR = 24
HEURES_SEMAINE = 168

AIDE_MODELE = ("""- **Confiance du modèle** : à quel point les prévisions sont fiables.
- **Pertes** : vitesse à laquelle la pièce refroidit.
- **Constante de temps** : temps que la pièce met à perdre sa chaleur.
- **Gain solaire** : de combien le soleil réchauffe la pièce.
- **Erreur de prévision à 1 h** : écart entre la température prévue et la température mesurée une heure plus tard.
- **Vitesse de montée** : vitesse à laquelle la pièce se réchauffe quand elle chauffe.
- **Retard de la chauffe** : temps entre l'allumage et le début de la montée.
- **Coupure avant la cible** : nombre de degrés sous la température voulue où le chauffage s'arrête. La chaleur restante fait le reste.

Une valeur vide : pas encore assez de mesures.

<details><summary>Unités et termes techniques</summary>

- **Pertes** (k) : pertes par heure et par degré d'écart avec l'extérieur.
- **Constante de temps** : plus elle est grande, plus la pièce garde la chaleur.
- **Gain solaire** : montée en °C/h pour 1 kW reçu par les vitrages.
- **Erreur de prévision à 1 h** : elle sert à calculer la confiance du modèle.

</details>""")


# Phrase de la carte « Où en êtes-vous ? » selon l'étape de la mise en service (S2) : (schéma, phrase courte).
ETAPES_CARTE = (
    ("observation", "trois_temps_observation", "**Étape 1 sur 3 : observer.** L'intégration calcule, mais ne commande rien."),
    ("simulation", "trois_temps_simulation", "**Étape 2 sur 3 : simuler.** Les décisions sont calculées, mais rien n'est commandé."),
    ("a_completer", "trois_temps_simulation", "**Étape 2 sur 3 : simuler.** Quelques points restent à régler avant de piloter."),
    ("pret", "trois_temps_simulation", "**Tout est prêt.** Vous pouvez activer le pilotage réel."),
    ("reel", "trois_temps_reel", "**Étape 3 sur 3 : piloter.** L'intégration commande le chauffage."),
)

# Phrase, par état d'une pièce, pour la ligne « Pourquoi ? » (clé = état publié par le moteur).
PHRASES_ETAT = (
    ("SONDE_INDISPONIBLE", "Pas de mesure de température : la pièce n'est pas chauffée."),
    ("FENETRE_OUVERTE", "Fenêtre probablement ouverte : la chauffe est suspendue."),
    ("ATTENTE_SOLAIRE", "On attend que le soleil réchauffe la pièce avant de chauffer."),
    ("CHAUFFE", "La pièce chauffe pour atteindre sa température."),
    ("PRECHAUFFE", "Préchauffe : la pièce chauffe pour être à la bonne température à l'heure prévue."),
    ("TOLERANCE_PIECE_OUVERTE", "Pièce ouverte sur une voisine : on attend avant de chauffer."),
    ("PRECHAUFFE_ATTEINTE", "La température visée est atteinte avant l'heure prévue."),
    ("FIN_ANTICIPEE", "La fin de la période approche : la chaleur restante suffit."),
    ("CIBLE_ATTEINTE", "La température voulue est atteinte : la pièce ne chauffe pas."),
    ("HORS_GEL", "Hors-gel : la pièce n'est chauffée que pour éviter le gel."),
)

# Aide « Les zones » quand l'installation n'a qu'une zone : le titre d'un événement est le nom du mode seul.
TEXTE_AIDE_UNE_ZONE = ("Toutes les pièces suivent le même programme. Dans le calendrier, le titre d'un événement est le nom du mode, "
                       "par exemple « Absent ».")

# Vue « Aide » : (schéma, titre, deux lignes). Une carte par schéma ; « essais_absence » et « piles » seulement si leur
# option est active.
AIDE = (
    ("principe", "Comment ça marche",
     "Les thermomètres et les têtes de chaque pièce renseignent l'intégration, qui calcule quand chauffer. "
     "Elle commande ensuite les têtes et le relais de la chaudière."),
    ("zones", "Les zones",
     "Les pièces qui suivent le même programme forment une zone. Dans le calendrier, le titre d'un événement "
     "commence par le repère calendrier de la zone, par exemple « Jour - Confort »."),
    ("semaine", "Le calendrier de la semaine",
     ("La grille donne la semaine habituelle : Confort dans les cases cochées, Éco ailleurs. Le calendrier note les "
      "exceptions, comme Absent en vacances. Tant que la semaine n'est pas enregistrée, la zone reste en hors-gel et une "
      "alerte le signale.")),
    ("prechauffe", "La préchauffe",
     "Le chauffage démarre avant l'heure Confort pour que la pièce soit à bonne température à l'heure dite. "
     "Il s'arrête un peu avant la fin : la chaleur restante suffit."),
    ("securite_relais", "Les sécurités du relais",
     "La chaudière n'est jamais lancée sans tête confirmée ouverte. À l'arrêt, le relais s'éteint d'abord, puis les têtes se ferment."),
    ("pause_apprentissage", "Mettre l'apprentissage en pause",
     ("Pendant une panne ou un essai à la main, allumez « Mesures perturbées » dans la page Réglages : Redoux n'apprend "
      "plus. Éteignez-le quand rien ne chauffe et qu'aucune préchauffe n'est prévue dans les 2 heures.")),
    ("piles", "Changer une pile",
     "Après un changement de pile, appuyez sur « Pile changée » dans la page Piles et signal. Les mesures de la période "
     "sont mises de côté."),
    ("essais_absence", "Essais pendant une absence",
     "Pendant une absence, l'intégration peut faire de courts essais de chauffe, dans la limite d'un budget d'heures."),
)


# Cartes de la vue Aide qui n'existent que si leur fonction facultative est activée : schéma -> option.
AIDE_FACULTATIVES = {"essais_absence": descriptions.OPTION_ESSAIS, "piles": descriptions.OPTION_PILES}

# Textes de la vue Aide propres aux radiateurs électriques (le principe commande des relais, pas des têtes ni une chaudière).
AIDE_ELECTRIQUE = {
    "principe": "Les thermomètres de chaque pièce renseignent l'intégration, qui calcule quand chauffer. "
                "Elle commande ensuite les relais des radiateurs.",
}
# Idem pour une pompe à chaleur air/air.
AIDE_PAC = {
    "principe": "Les thermomètres de chaque pièce renseignent l'intégration, qui calcule quand chauffer. Elle règle ensuite chaque "
                "unité. Toutes les unités d'un même groupe extérieur chauffent ou rafraîchissent ensemble.",
    "prechauffe": "Le chauffage démarre avant l'heure Confort pour que la pièce soit à bonne température à l'heure dite. "
                  "Une fois la température atteinte, l'unité la tient à petite puissance.",
    "pause_apprentissage": ("Redoux met seul ses mesures de côté quand une unité rafraîchit, ou chauffe sans qu'il l'ait demandé. Pendant une "
                            "panne ou un essai, allumez vous-même « Mesures perturbées » dans la page Réglages."),
}
# Cartes de l'Aide qui ne concernent ni des radiateurs électriques ni une pompe à chaleur (relais de chaudière).
AIDE_SANS_ELECTRIQUE = ("securite_relais",)


def carte_ou_en_etes_vous():
    """Carte markdown « Où en êtes-vous ? » (gabarit Jinja) : frise de l'étape courante, phrase, puis ce qui reste à faire."""
    entite = _e("mise_en_service")
    lignes = ["{% set etape = states('" + entite + "') %}"]
    for i, (code, schema, phrase) in enumerate(ETAPES_CARTE):
        lignes.append("{% " + ("if" if i == 0 else "elif") + " etape == '" + code + "' %}")
        lignes.append(schemas.image(schema))
        lignes.append("")
        lignes.append(phrase)
    lignes.append("{% else %}")
    lignes.append("L'étape n'est pas connue pour l'instant.")
    lignes.append("{% endif %}")
    lignes.append("{% set reste = state_attr('" + entite + "', 'reste_a_faire') or [] %}")
    lignes.append("{% if reste %}")
    lignes.append("")
    lignes.append("**Il reste à faire :**")
    lignes.append("{% for phrase in reste %}")
    lignes.append("- {{ phrase }}")
    lignes.append("{% endfor %}")
    lignes.append("{% endif %}")
    return {"type": "markdown", "title": "Où en êtes-vous ?", "content": "\n".join(lignes)}


def carte_pourquoi(cle):
    """Ligne « Pourquoi ? » d'une pièce (gabarit Jinja) : l'état en phrase, puis la raison publiée par le calcul."""
    etat = _e(cle + "_etat")
    lignes = ["{% set phrases = {"]
    pieces = []
    for code, phrase in PHRASES_ETAT:
        pieces.append("'" + code + "': \"" + phrase.replace('"', "'") + "\"")
    lignes.append(", ".join(pieces))
    lignes.append("} %}")
    lignes.append("{% set e = states('" + etat + "') | upper %}")
    lignes.append("**Pourquoi ?** {{ phrases.get(e, \"Pas d'information pour l'instant.\") }}")
    lignes.append("{% set zones = state_attr('" + _e("etat") + "', 'zones') or {} %}")
    lignes.append("{% set raison = (zones.get('" + cle + "') or {}).get('raison') %}")
    lignes.append("{% if raison %}")
    lignes.append("")
    lignes.append("_{{ raison }}_")
    lignes.append("{% endif %}")
    return {"type": "markdown", "content": "\n".join(lignes)}


def carte_pourquoi_pac(cle):
    """Idem pour une pompe à chaleur : ce que fait chaque unité de la pièce et pourquoi (chauffage ou climatisation), puis l'avis
    du calcul sur le chauffage."""
    return {"type": "markdown", "content": "\n".join([
        "{% set lignes = (state_attr('" + _e("pac") + "', 'pieces') or {}).get('" + cle + "') or [] %}",
        "**Pourquoi ?** {% if not lignes %}Pas d'information pour l'instant.{% endif %}", "",
        "{% for ligne in lignes %}", "- {{ ligne }}", "{% endfor %}",
        "{% set raison = ((state_attr('" + _e("etat") + "', 'zones') or {}).get('" + cle + "') or {}).get('raison') %}",
        "{% if raison %}", "", "_Chauffage : {{ raison }}_", "{% endif %}"])}


LIEN_INTEGRATION = "/config/integrations/integration/chauffage_predictif"
TEXTE_REPRISE_MEMOIRE = (
    """Vous aviez un ancien système de chauffage et vous voulez garder ce qu'il a appris ?

1. Ouvrez [la page de l'intégration](""" + LIEN_INTEGRATION + """).
2. Cliquez sur **Configurer**, puis **Mémoire apprise**.
3. Choisissez **Reprendre depuis l'ancien système de chauffage** (ou **Restaurer depuis un fichier**).

Si une pièce n'a pas le même nom, l'écran vous demande à quelle pièce elle correspond. Rien n'est effacé : l'ancienne mémoire est d'abord archivée.""")


def _installation(options):
    """(type de chauffage ou None s'il n'est pas encore connu, pilotage des volets voulu, volets lus) d'une configuration."""
    options = options if hasattr(options, "get") else {}
    connu = options.get("emetteur") or options.get(radiateurs_electriques.CLE_TYPE)
    type_ = radiateurs_electriques.type_chauffage(options) if connu else None
    pilotes = bool((options.get("volets_pilotage") or {}).get("actif"))
    lus = bool((options.get("options") or {}).get("volets"))
    return type_, pilotes, lus


def cartes_information(options=None):
    """Les pages d'information de l'assistant (présentation, ce qu'il faut, sécurité), en tête de
    l'Aide ; « ce qu'il faut » et la sécurité suivent le type de chauffage de l'installation."""
    type_, pilotes, lus = _installation(options)
    return [{"type": "markdown", "title": textes_info.TITRE_PRESENTATION,
             "content": schemas.image("presentation") + "\n\n" + textes_info.PRESENTATION},
            {"type": "markdown", "title": textes_info.TITRE_PREREQUIS,
             "content": schemas.image(schemas.nom_prerequis(type_, pilotes)) + "\n\n" + textes_info.prerequis(type_, pilotes, lus, pied=False)},
            {"type": "markdown", "title": textes_info.TITRE_SECURITE,
             "content": schemas.image(schemas.pour_type("securite", type_)) + "\n\n" + textes_info.securite(False, type_)}]


def _vue_aide(options, zones=None, quand=saison.CHAUFFAGE):
    cartes = cartes_information(options)
    if quand == saison.PROTECTION:
        cartes.insert(0, {"type": "markdown", "title": "Protéger la maison de la chaleur", "content": textes_info.AIDE_CHALEUR})
    type_ = _installation(options)[0]
    sans_eau = type_ in (radiateurs_electriques.TYPE_ELECTRIQUE, radiateurs_electriques.TYPE_PAC)
    propres = {radiateurs_electriques.TYPE_ELECTRIQUE: AIDE_ELECTRIQUE, radiateurs_electriques.TYPE_PAC: AIDE_PAC}.get(type_, {})
    for nom, titre, texte in AIDE:
        if quand == saison.PROTECTION and nom != "piles":
            continue
        if nom in AIDE_FACULTATIVES and not descriptions.option_active(AIDE_FACULTATIVES[nom], options):
            continue
        if sans_eau and nom in AIDE_SANS_ELECTRIQUE:
            continue
        texte = propres.get(nom, texte)
        if nom == "zones" and zones is not None and len(zones) == 1:
            texte = TEXTE_AIDE_UNE_ZONE
        cartes.append({"type": "markdown", "title": titre, "content": schemas.image(schemas.pour_type(nom, type_)) + "\n\n" + texte})
    # Reprise de la mémoire : un tableau de bord ne peut pas ouvrir un écran d'options ; un lien mène à la page de l'intégration.
    if quand == saison.CHAUFFAGE:
        cartes.append({"type": "markdown", "title": "Reprendre la mémoire d'un ancien système de chauffage", "content": TEXTE_REPRISE_MEMOIRE})
    return {"title": "Aide", "path": "aide", "icon": "mdi:help-circle-outline", "cards": cartes}


def _e(suffixe, plateforme="sensor"):
    return descriptions.entity_id(plateforme, suffixe)


LIBELLE_MAX = 26          # un libellé de ligne tient en 26 caractères (téléphone tenu droit, aucune coupure)


def _court(nom):
    """Nom saisi par la personne (pièce, zone) réduit à 26 caractères au plus, « … » en fin s'il est coupé."""
    nom = str(nom)
    return nom if len(nom) <= LIBELLE_MAX else nom[:LIBELLE_MAX - 1].rstrip() + "…"


def _ligne(entite, nom=None):
    return {"entity": entite, "name": nom} if nom else {"entity": entite}


def _graphe(titre, entites, heures=HEURES_JOUR):
    return {"type": "history-graph", "title": titre, "hours_to_show": heures, "entities": list(entites)}


def _rappel_calendrier(zones):
    lignes = ["Dans le calendrier, créez des événements dont le titre est exactement :", ""]
    if len(zones) == 1:
        lignes.append(" · ".join("« %s »" % t for t in config_modele.titres_evenements(zones[0], 1)))
        return "\n".join(lignes)
    for code in zones:
        lignes.append("- **%s** : %s" % (config_modele.titre_zone(code),
                                        " · ".join("« %s »" % t for t in config_modele.titres_evenements(code))))
    if not zones:
        lignes.append("_Aucune zone de programmation pour l'instant : ajoutez-en une depuis la page de l'intégration._")
    return "\n".join(lignes)


def carte_reglages_bas(electrique=False, type_chauffage=None):
    """Carte affichée seulement si au moins un réglage chiffré est sous sa valeur conseillée (`reglages_conseilles`) : elle
    liste ces réglages, avec la valeur conseillée. Carte markdown à gabarit dans une carte conditionnelle « ou ». `electrique` :
    phrases des radiateurs électriques."""
    conditions = []
    lignes = []
    for suffixe, libelle, unite, avertissement in reglages_conseilles.SURVEILLES:
        if not reglages_conseilles.utiles({suffixe: None}, type_chauffage):
            continue
        if electrique:
            avertissement = reglages_conseilles.AVERTISSEMENT_ELECTRIQUE.get(suffixe, avertissement)
        entite = _e(suffixe, "number")
        conseillee = reglages_conseilles.conseillee(suffixe)
        conditions.append({"condition": "numeric_state", "entity": entite, "below": conseillee})
        lignes.append("{% set v = states('" + entite + "') | float(none) %}")
        lignes.append("{% if v is not none and v < " + repr(conseillee) + " %}")
        lignes.append("- **" + libelle + "** : {{ ('%g' | format(v)) | replace('.', ',') }} " + unite
                      + " (valeur conseillée : " + reglages_conseilles.texte_nombre(conseillee) + " " + unite + "). "
                      + avertissement)
        lignes.append("{% endif %}")
    contenu = "Ces réglages sont plus bas que la valeur conseillée. Ce n'est pas bloquant.\n\n" + "\n".join(lignes)
    return {"type": "conditional", "conditions": [{"condition": "or", "conditions": conditions}],
            "card": {"type": "markdown", "title": "Réglages plus bas que conseillé", "content": contenu}}


def carte_renommage():
    """Carte affichée seulement s'il y a des événements du calendrier à renommer (repère calendrier de zone changé)."""
    en_attente = _e("renommage_en_attente", "binary_sensor")
    return {"type": "conditional", "conditions": [{"condition": "state", "entity": en_attente, "state": "on"}],
            "card": {"type": "vertical-stack", "cards": [
                {"type": "markdown", "title": "Calendrier à mettre à jour",
                 "content": "{{ state_attr('" + en_attente + "', 'message') }}"},
                {"type": "entities", "show_header_toggle": False,
                 "entities": [_ligne(_e("renommer_evenements", "button"), "Renommer les événements")]}]}}


def cartes_reglages(reglages):
    """Section « Réglages de la configuration » (bas de la vue Maison) : zone de chaque pièce, noms des zones. Le prix du
    kWh et le suivi des piles ont maintenant leur onglet (Gaz, Piles, activés dans Fonctions). `reglages` :
    {"pieces": [(clé, nom)], "zones": [(identifiant de sous-entrée, nom)]}. Une carte par idée, rien de plus."""
    reglages = reglages or {}
    cartes = []
    pieces = reglages.get("pieces") or []
    zones = reglages.get("zones") or []
    if pieces or zones:
        cartes.append({"type": "heading", "heading": "Réglages de la configuration", "icon": "mdi:cog-outline"})
    if pieces and zones:
        cartes.append({"type": "entities", "title": "Dans quelle zone est chaque pièce ?", "show_header_toggle": False,
                       "entities": [_ligne(_e(cle + "_zone", "select"), _court(nom)) for cle, nom in pieces]})
    if zones:
        # Une carte par zone, titrée par son nom : lignes « Nom » et « Repère calendrier » (repère masqué s'il n'y a qu'une zone).
        for sous_id, nom in zones:
            lignes = [_ligne(_e("zone_nom_" + sous_id.lower(), "text"), "Nom")]
            if len(zones) > 1:
                lignes.append(_ligne(_e("zone_code_" + sous_id.lower(), "text"), "Repère calendrier"))
            cartes.append({"type": "entities", "title": nom, "show_header_toggle": False, "entities": lignes})
    return cartes


TEXTE_MESSAGES = ("Une panne signalée à une heure désactivée part ensuite sur le téléphone. Dans Home Assistant, elle s'affiche toujours "
                  "aussitôt.")
SUJETS_CHAUFFAGE = ("Chauffage", (("select", "alertes", "Panne ou sécurité", None), ("select", "infos", "Piles, fenêtre, bilan", None)))
SUJETS_PROTECTION = ("Fenêtres à ouvrir ou refermer", (
    ("switch", "prevision", "Prévision du soir", None), ("time", "prevision_heure", "Envoyée à", "prevision"),
    ("select", "ouvrir", "Pour ouvrir", None), ("select", "fermer", "Pour refermer", None)))
SUJETS_PANNES = ("Volets et appareils", (("select", "alertes", "Panne ou sécurité", None),))
# Le nom d'un interrupteur de notifications dit son état : (état, nom affiché).
ETATS = (("on", "Activées"), ("off", "Limitées"))
# État d'un interrupteur qui fait apparaître les réglages qui en dépendent.
OUVERT = {"prevision": "on", "calme": "off", "sourdine": "off"}
# (titre du groupe, [(plateforme, réglage, nom, interrupteur dont il dépend ou None)]) : sans son interrupteur, il disparaît.
HEURES_MESSAGES = (
    ("Notifications standards", (("switch", "calme", None, None), ("time", "calme_debut", "Désactivées de", "calme"),
                                 ("time", "calme_fin", "À", "calme"))),
    ("Notifications urgentes", (
        ("switch", "sourdine", None, None), ("time", "sourdine_debut", "Désactivées de", "sourdine"),
        ("time", "sourdine_fin", "À", "sourdine"))))


def cartes_messages(quand):
    """Messages du téléphone : lesquels, puis à quelles heures. Un bouton « + » ajoute une seconde plage."""
    def si(ligne, **etats):
        return {"type": "conditional", "row": ligne,
                "conditions": [{"entity": _e("messages_" + c, "switch"), "state": e} for c, e in etats.items()]}

    def bouton(nom, signe, action):
        return {"type": "button", "name": nom, "icon": "mdi:clock-plus-outline" if signe == "+" else "mdi:clock-minus-outline", "action_name": signe,
                "tap_action": {"action": "perform-action", "perform_action": "switch." + action,
                               "target": {"entity_id": _e("messages_jour", "switch")}}}
    lignes = []
    for titre, reglages in ((SUJETS_CHAUFFAGE,) if quand == saison.CHAUFFAGE else (SUJETS_PROTECTION, SUJETS_PANNES)) + HEURES_MESSAGES:
        lignes.append({"type": "section", "label": titre})
        for plateforme, cle, nom, depend in reglages:
            if nom is None:                          # une ligne par état, pour que le nom suive l'interrupteur
                lignes += [si(_ligne(_e("messages_" + cle, plateforme), n), **{cle: etat}) for etat, n in ETATS]
                continue
            ligne = _ligne(_e("messages_" + cle, plateforme), nom)
            lignes.append(si(ligne, **{depend: OUVERT[depend]}) if depend else ligne)
    lignes.append(si(bouton("Ajouter une plage", "+", "turn_on"), sourdine="off", jour="off"))
    lignes += [si(_ligne(_e("messages_" + cle, "time"), nom), sourdine="off", jour="on") for cle, nom in (("jour_debut", "Et de"), ("jour_fin", "À"))]
    lignes.append(si(bouton("Retirer cette plage", "−", "turn_off"), sourdine="off", jour="on"))
    lignes.append(si(_ligne(_e("messages_discret", "switch"), "Les remplacer par des standards"), sourdine="off"))      # agit pendant ces plages
    return [{"type": "entities", "title": "Notifications", "show_header_toggle": False, "entities": lignes},
            {"type": "markdown", "content": TEXTE_MESSAGES}]


def _vue_accueil(entree, zones, reglages=None):
    """Accueil en saison de chauffage : où en est la chauffe, et le Confort temporaire."""
    options = entree.get("options") or {}
    type_ = radiateurs_electriques.type_chauffage(options)
    cartes = [
        carte_ou_en_etes_vous(),
        carte_renommage(),
        carte_reglages_bas(radiateurs_electriques.est_electrique(options), type_),
        {"type": "heading", "heading": "En ce moment", "icon": "mdi:home-thermometer"},
        {"type": "tile", "entity": _e("etat"), "name": "Chauffage", "icon": "mdi:state-machine"},
        {"type": "tile", "entity": _e("relais_souhaite", "binary_sensor"), "name": "Chauffe demandée"},
        {"type": "tile", "entity": _e("observation", "binary_sensor"), "name": "Observation seule"},
        {"type": "entities", "title": "État du système", "entities": [
            _ligne(_e("zones_en_chauffe"), "Pièces en chauffe"),
            _ligne(_e("temps_chauffe_jour"), "Chauffe aujourd'hui"),
            _ligne(_e("fenetre_detectee", "binary_sensor"), "Fenêtre détectée"),
            _ligne(_e("defauts"), "Chauffes sans effet"),
            _ligne(_e("verrou"), "Blocage de sécurité"),
            _ligne(_e("source_planning"), "Horaires suivis"),
        ]},
    ]
    if zones:
        modes = []
        noms_zones = (reglages or {}).get("noms_zones") or {}
        for code in zones:
            # Nom de la zone (ex. « Vie ») et non son repère calendrier ; à défaut de nom connu, le titre du code.
            modes.append(_ligne(_e("%s_mode" % code.lower()), _court(noms_zones.get(code) or config_modele.titre_zone(code))))
        cartes.append({"type": "entities", "title": "Mode de chaque zone", "entities": modes})
        cartes.append({"type": "entities", "title": "Confort temporaire", "show_header_toggle": False, "entities": [
            _ligne(_e("confort_temporaire_" + code.lower(), "switch"), _court(noms_zones.get(code) or config_modele.titre_zone(code)))
            for code in zones] + [_ligne(_e("confort_temporaire_duree", "number"), "Durée demandée")]})
    return {"title": "Accueil", "path": "maison", "icon": "mdi:home-thermometer", "cards": cartes}


TEXTE_AERER = """{%% set a = states['%(e)s'].attributes if states['%(e)s'] else {} %%}
{%%- if a.get('debut') and a.get('fin') -%%}
## De {{ a['debut'] }} à {{ a['fin'] }}
{%%- if is_state('%(e)s', 'maintenant') %%}

**C'est le moment** : gardez les fenêtres ouvertes jusqu'à {{ a['fin'] }}.{%% endif %%}
{%%- if a.get('gain') and a.get('piece') %%}

« {{ a['piece'] }} » peut perdre environ {{ a['gain'] | string | replace('.', ',') }} °C.{%% endif %%}
{%%- if a.get('anticipation') %%}

{{ a['anticipation'] }}{%% endif %%}
{%%- if a.get('intemperie') %%}

{{ a['intemperie'] }}{%% endif %%}
{%%- else -%%}
## Rien de prévu

{{ a.get('explication') or 'En attente du premier calcul.' }}{%% endif %%}"""
TEXTE_ANTICIPER = ("**Anticiper** regarde les prévisions sur 7 jours au lieu de 48 heures. Quand la chaleur approche, vous aérez dès les "
                   "nuits d'avant : la maison l'aborde plus fraîche.")
TABLE_AERER = """| Pièce | °C | Aérer |
|:--|--:|:--|
| Dehors{{ ' (météo)' if state_attr('%(e)s', 'dehors_meteo') else '' }} | {{ (state_attr('%(e)s', 'dehors') if state_attr('%(e)s', 'dehors') is not none else '?') | string | replace('.', ',') }} | |
{%% for p in state_attr('%(e)s', 'pieces') or [] -%%}
| {{ p.nom | capitalize if p.nom == p.nom | lower else p.nom }} | {{ (p.temperature if p.temperature is not none else '?') | string | replace('.', ',') }} | {{ p.aerer }} |
{%% endfor %%}"""
TABLE_SOLEIL = """| Pièce | Max prévu | Volets |
|:--|--:|:--|
{%% for p in state_attr('%(e)s', 'pieces') or [] -%%}
| {{ p.nom | capitalize if p.nom == p.nom | lower else p.nom }} | {{ p.maximum | string | replace('.', ',') }} | {{ p.volets }} |
{%% endfor %%}"""


def carte_pannes():
    """Hors saison de chauffage, une panne du chauffage reste visible ; la carte disparaît quand tout va bien."""
    return {"type": "conditional", "conditions": [{"condition": "or", "conditions": [
        {"condition": "numeric_state", "entity": _e("defauts"), "above": 0}, {"condition": "state", "entity": _e("verrou"), "state": "verrouillee"}]}],
            "card": {"type": "entities", "title": "Chauffage : à vérifier", "entities": [
                _ligne(_e("defauts"), "Chauffes sans effet"), _ligne(_e("verrou"), "Blocage de sécurité")]}}


def _pilote_volets(options, volets):
    pilotage = (options or {}).get("volets_pilotage") or {}
    return bool(pilotage.get("actif")) and any(v in (volets or []) for v in (pilotage.get("volets") or []))


def _vue_accueil_protection(options, volets):
    """Accueil en saison de protection : d'abord quand ouvrir les fenêtres, puis ce qui attend chaque pièce."""
    e = {"e": _e("aeration")}
    cartes = [{"type": "heading", "heading": "Prochaine aération", "icon": "mdi:window-open-variant"},
              {"type": "markdown", "content": TEXTE_AERER % e}, {"type": "markdown", "content": TABLE_AERER % e}, carte_pannes(),
              {"type": "heading", "heading": "Contre la chaleur", "icon": "mdi:sun-thermometer-outline"},
              {"type": "markdown", "content": TABLE_SOLEIL % e}]
    if _pilote_volets(options, volets):
        cartes.append({"type": "markdown", "title": "Volets", "content": _etat_periode_volets()})
    return {"title": "Accueil", "path": "maison", "icon": "mdi:home-thermometer", "cards": cartes}


def _carte_consignes():
    return {"type": "entities", "title": "Consignes", "entities": [
        _ligne(_e("confort", "number"), "Confort"), _ligne(_e("eco", "number"), "Éco"),
        _ligne(_e("absent", "number"), "Absent"), _ligne(_e("hors_gel", "number"), "Hors-gel"),
    ]}


TEXTE_SAISON = ("La saison choisit les pages affichées et l'icône. **Automatique** : protection après 5 jours sans chauffage, si la chaleur "
                "menace ; chauffage dès qu'une pièce chauffe. Le chauffage et les volets fonctionnent de la même façon.")


def _bouton(nom, adresse, icone):
    return {"type": "button", "name": nom, "icon": icone, "icon_height": "32px", "show_state": False,
            "tap_action": {"action": "navigate", "navigation_path": CHEMIN + adresse}}


def _vue_reglages(entree, reglages, quand):
    options = entree.get("options") or {}
    type_ = radiateurs_electriques.type_chauffage(options)
    chauffage = quand == saison.CHAUFFAGE
    cartes = [{"type": "entities", "title": "Affichage", "show_header_toggle": False, "entities": [_ligne(_e("saison", "select"), "Saison")]},
              {"type": "markdown", "content": TEXTE_SAISON}]
    if chauffage:
        cartes.append({"type": "entities", "title": "Réglages", "show_header_toggle": False, "entities": [
                _ligne(_e("general", "switch"), "Chauffage général"),
                _ligne(_e("pilotage_reel", "switch"), "Pilotage réel"),
                _ligne(_e("apprentissage", "switch"), "Apprentissage"),
                _ligne(_e("mesures_perturbees", "switch"), "Mesures perturbées"),
            ] + [_ligne(_e(suffixe, "number"), libelle) for suffixe, libelle, _u, _a in reglages_conseilles.SURVEILLES
                 if reglages_conseilles.utiles({suffixe: None}, type_)]})
    else:
        cartes.append({"type": "entities", "title": "Aération", "show_header_toggle": False,
                       "entities": [_ligne(_e("aeration", "switch"), "Conseils d'aération"),
                                    _ligne(_e("aeration_anticiper", "switch"), "Anticiper les fortes chaleurs")]})
        cartes.append({"type": "markdown", "content": TEXTE_ANTICIPER})
    if (options.get("notifications") or {}).get("services"):
        cartes.extend(cartes_messages(quand))
    if chauffage:
        cartes.extend(cartes_reglages(reglages))
    cartes += [_bouton("Fonctions", "fonctions", "mdi:puzzle-outline"), _bouton("Aide", "aide", "mdi:help-circle-outline")]
    return {"title": "Réglages", "path": "reglages", "icon": "mdi:tune", "cards": cartes}


def _sous_vue(vue, retour):
    """Page rarement utile : absente de la barre du haut, ouverte par un bouton, avec une flèche de retour."""
    return dict(vue, subview=True, back_path=CHEMIN + retour)


def carte_decalages(cle):
    """Phrase par tête de la pièce : « Décalage appris : −5,5 °C (4 mesures) » ou « en cours d'apprentissage (1 mesure sur 3) »
    (gabarit Jinja sur le capteur des décalages, affiché seulement s'il y a une phrase pour cette pièce)."""
    entite = _e("decalages_tetes")
    lignes = ["{% set lignes = (state_attr('" + entite + "', 'pieces') or {}).get('" + cle + "') or [] %}",
              "{% if lignes %}", "**Têtes**", "{% for ligne in lignes %}", "- {{ ligne }}", "{% endfor %}", "{% endif %}"]
    return {"type": "markdown", "content": "\n".join(lignes)}


def carte_bilan(cle):
    """La pièce tient-elle sa consigne ? Phrase des dernières 24 heures."""
    return {"type": "markdown", "content": "**Dernières 24 heures**\n\n{{ (state_attr('%s', 'pieces') or {}).get('%s') or 'Pas encore de mesure.' }}" % (_e("bilan"), cle)}


def _vue_pieces(entree, pieces, decalages=()):
    options = entree.get("options") or {}
    exterieur = ((options.get("exterieur") or {}).get("sonde"))
    est_pac = pac.est_pac(options)
    cartes = []
    for p in pieces:
        cle, nom, sonde = p["cle"], p["nom"], p.get("sonde")
        lignes = []
        if sonde:
            lignes.append(_ligne(sonde, "Température mesurée"))
        lignes += [_ligne(_e(cle + "_consigne"), "Consigne de chauffage" if est_pac else "Consigne appliquée"), _ligne(_e(cle + "_etat"), "État"),
                   _ligne(_e(cle + "_chauffe", "binary_sensor"), "Chauffe en cours"),
                   _ligne(_e(cle + "_source_temperature"), "Source de la température"),
                   _ligne(_e(cle + "_apport_solaire"), "Soleil reçu")]
        graphe = []
        if sonde:
            graphe.append(sonde)
        graphe.append(_e(cle + "_consigne"))
        if exterieur:
            graphe.append(exterieur)
        cartes.append({"type": "vertical-stack", "cards": [
            {"type": "heading", "heading": nom, "icon": "mdi:thermometer"},
            {"type": "entities", "entities": lignes},
            carte_pourquoi_pac(cle) if est_pac else carte_pourquoi(cle), carte_bilan(cle)] + ([carte_decalages(cle)] if cle in decalages else []) + [
            _graphe("Dernières 24 h", graphe)]})
    if not cartes:
        cartes.append({"type": "markdown", "content": "Aucune pièce configurée : ajoutez-en une depuis la page de l'intégration."})
    return {"title": "Pièces", "path": "pieces", "icon": "mdi:floor-plan", "cards": cartes}


def _vue_modele(pieces):
    cartes = [{"type": "markdown", "title": "Ce que le modèle a appris", "content": AIDE_MODELE}]
    for p in pieces:
        cle = p["cle"]
        cartes.append({"type": "entities", "title": p["nom"], "entities": [
            _ligne(_e(cle + "_confiance"), "Confiance du modèle"), _ligne(_e(cle + "_k"), "Pertes"),
            _ligne(_e(cle + "_tau"), "Constante de temps"), _ligne(_e(cle + "_gain_solaire"), "Gain solaire"),
            _ligne(_e(cle + "_erreur_1h"), "Erreur de prévision à 1 h"),
            _ligne(_e(cle + "_vitesse_montee"), "Vitesse de montée"), _ligne(_e(cle + "_retard"), "Retard de la chauffe"),
            _ligne(_e(cle + "_arret_avant_cible"), "Coupure avant la cible")]})
    if pieces:
        cartes.append(_graphe("Erreur de prévision à 1 h", [_e(p["cle"] + "_erreur_1h") for p in pieces], HEURES_SEMAINE))
        cartes.append(_graphe("Pertes apprises", [_e(p["cle"] + "_k") for p in pieces], HEURES_SEMAINE))
    cartes.append({"type": "entities", "title": "Diagnostic", "entities": [
        _ligne(_e("configuration"), "Configuration"), _ligne(_e("modele"), "Pièces avec modèle appris"),
        _ligne(_e("modele_dalle"), "Jours d'apprentissage"), _ligne(_e("garde_fou"), "Garde-fou"),
        _ligne(_e("commandes_retenues"), "Ordres non envoyés"), _ligne(_e("dernier_calcul"), "Dernier calcul")]})
    return {"title": "Modèle", "path": "modele", "icon": "mdi:brain", "cards": cartes}


TEXTE_CALENDRIER = "Touchez un événement pour le modifier ou le supprimer."
TEXTE_CALENDRIER_ABSENT = ("Aucun calendrier n'est encore choisi. Pour en choisir un, ouvrez la page de l'intégration, "
                           "puis Configurer, Calendrier à lire.")


def _exemples_calendrier(zones):
    """Deux exemples concrets, construits depuis la première zone."""
    if not zones:
        return ""
    if len(zones) == 1:
        return ("Exemples :\n\n- Vacances : un événement « Absent » sur toute la durée de l'absence.\n"
                "- Jour férié : un événement « Confort » aux heures où vous voulez avoir chaud.")
    repere = config_modele.titre_zone(zones[0])
    return ("Exemples :\n\n- Vacances : un événement « %s - Absent » sur toute la durée de l'absence.\n"
            "- Jour férié : un événement « %s - Confort » aux heures où vous voulez avoir chaud." % (repere, repere))


PLATEFORMES_DISTANTES = ("caldav", "icloud", "google", "office365", "ical")
TEXTE_CALENDRIER_DISTANT = "Ce calendrier se modifie depuis votre téléphone."


def calendrier_distant(plateforme):
    """Vrai si la plateforme du calendrier des exceptions est un calendrier en ligne (CalDAV, iCloud…). Pur."""
    return str(plateforme or "").lower() in PLATEFORMES_DISTANTES


def _cartes_exceptions(options, zones, plateforme=None):
    """Cartes « Exceptions » : vacances, jour férié, invités (le calendrier du programme est déjà visible dans la grille)."""
    reglage = (options.get("calendrier") or {})
    calendrier = reglage.get("entite")
    cartes = [{"type": "heading", "heading": "Exceptions", "icon": "mdi:calendar-alert"}]
    if not calendrier:
        return cartes + [{"type": "markdown", "content": TEXTE_CALENDRIER_ABSENT}]
    texte = TEXTE_CALENDRIER_DISTANT if calendrier_distant(plateforme) else TEXTE_CALENDRIER
    rappel = _rappel_calendrier(zones)
    exemples = _exemples_calendrier(zones)
    contenu = rappel + ("\n\n" + exemples if exemples else "")
    return cartes + [{"type": "markdown", "content": texte},
                     {"type": "calendar", "entities": [calendrier], "initial_view": "listWeek", "title": "Calendrier"},
                     {"type": "button", "name": "Ajouter un événement", "icon": "mdi:calendar-plus",
                      "tap_action": {"action": "navigate", "navigation_path": "/calendar"}},
                     {"type": "markdown",
                      "content": "<details><summary>Titres à utiliser</summary>\n\n" + contenu + "\n\n</details>"}]


def _vue_programme(options, zones, plateforme=None):
    """Vue « Programme » : en haut la semaine habituelle (grille horaire, s'il y a des zones), dessous les exceptions."""
    cartes = []
    if zones:
        cartes += [{"type": "heading", "heading": "Semaine habituelle", "icon": "mdi:calendar-week"},
                   {"type": "markdown", "content": TEXTE_PROGRAMME_PAC if pac.est_pac(options) else TEXTE_PROGRAMME}, {"type": CARTE_GRILLE}]
    cartes += _cartes_exceptions(options, zones, plateforme)
    cartes += [{"type": "heading", "heading": "Températures", "icon": "mdi:thermometer"}, _carte_consignes()]
    return {"title": "Programme", "path": "programme", "icon": "mdi:calendar-clock", "cards": cartes}


def _lignes_signal():
    """Carte « Signal des appareils » (gabarit Jinja lu à chaque affichage) : une ligne par appareil suivi, les plus faibles d'abord ; sans appareil suivi, une phrase explique comment activer les capteurs."""
    entite = _e("signal_zigbee")
    return ("{%% set lignes = state_attr('%(e)s', 'lignes') %%}\n{%% set resume = state_attr('%(e)s', 'resume') %%}\n"
            "{%% if lignes %%}\n{{ resume }}\n\n"
            "{%% for ligne in lignes %%}- {{ ligne }}\n{%% endfor %%}\n"
            "{%% elif resume %%}\n{{ resume }}\n"
            "{%% else %%}\nLes mesures de signal s'affichent après le prochain calcul.\n{%% endif %%}" % {"e": entite})


def _lignes_ordres():
    """Carte « Ordres envoyés aujourd'hui » (gabarit Jinja) : une ligne par appareil, le plus sollicité d'abord."""
    entite = _e("ordres_radio")
    return ("{%% set lignes = state_attr('%(e)s', 'lignes') %%}\n"
            "{%% if lignes %%}\nOrdres envoyés aujourd'hui : {{ state_attr('%(e)s', 'aujourd_hui') }} au total, "
            "{{ states('%(e)s') }} dans la dernière heure.\n\n"
            "{%% for ligne in lignes %%}- {{ ligne }}\n{%% endfor %%}\n"
            "{%% else %%}\nAucun ordre envoyé aujourd'hui.\n{%% endif %%}" % {"e": entite})


def _vue_piles(appareils):
    lignes = []
    for suffixe, _nom_moteur, libelle in descriptions.boutons_piles(appareils or {}):
        lignes.append(_ligne(_e(suffixe, "button"), _court(libelle)))
    return {"title": "Piles et signal", "path": "piles", "icon": ICONE_PILES_SIGNAL, "cards": [
        {"type": "markdown", "title": "Signal Zigbee : à quoi sert-il ?", "content": signal_zigbee.EXPLICATION},
        {"type": "markdown", "title": signal_zigbee.TITRE_CARTE, "content": _lignes_signal()},
        {"type": "markdown", "title": "Ordres envoyés aujourd'hui", "content": _lignes_ordres()},
        {"type": "entities", "title": "À prévoir", "entities": [
            _ligne(_e("piles_prochaine"), "Prochain changement"), _ligne(_e("piles_minimum"), "Niveau le plus bas"),
            _ligne(_e("piles_appareil_bas"), "Appareil le plus bas"),
            _ligne(_e("pile_a_remplacer", "binary_sensor"), "Pile à remplacer")]},
        {"type": "markdown", "title": "Après un changement", "content": "Appuyez sur le bouton de l'appareil dont vous avez changé les piles."},
        {"type": "entities", "title": "J'ai changé les piles de…", "show_header_toggle": False,
         "entities": lignes + [_ligne(_e("piles_annuler", "button"), "Annuler la remise à zéro")]}]}


ICONE_PILES_SIGNAL = "mdi:battery-charging-wireless"      # pile avec ondes : piles et signal Zigbee
TEXTE_GAZ = ("Les relevés de GRDF arrivent 2 à 3 jours après la consommation : les derniers jours apparaissent plus tard. "
             "Les montants sont hors abonnement.")
TEXTE_GAZ_SANS_PRIX = " Indiquez le prix du kWh dans Configurer, Options et notifications, pour voir les euros."


def _tableau_mois_gaz():
    """Tableau des 12 derniers mois : gabarit lu à chaque affichage dans les attributs du capteur du mois. Il suit donc
    les nouveaux relevés sans recharger le tableau de bord (un texte fixe serait périmé dès le relevé suivant)."""
    entite = _e("gaz_mois_kwh")
    return ("{%% set m = state_attr('%s', 'mois_par_mois') %%}\n"
            "{%% if m %%}\n"
            "| Mois | kWh | Euros |\n|:--|--:|--:|\n"
            "{%% for x in m | reverse %%}| {{ x.libelle }} | {{ '%%.1f' | format(x.kwh) | replace('.', ',') if x.kwh is not none else '-' }}"
            " | {{ '%%.2f' | format(x.euros) | replace('.', ',') if x.euros is not none else '-' }} |\n"
            "{%% endfor %%}\n"
            "Un mois en cours ou récent est incomplet tant que tous les relevés ne sont pas arrivés.\n"
            "{%% else %%}\nAucun relevé pour l'instant.\n{%% endif %%}" % entite)


def _vue_gaz(options=None):
    gaz = (((options or {}).get("options") or {}).get("gaz") or {})
    prix = conso_gaz.prix_valide(gaz.get("prix_kwh"))
    entites = [_ligne(_e("gaz_jour_kwh"), "Dernier jour connu (kWh)")]
    colonnes = [("gaz_jour_euros", "Dernier jour connu (€)"), ("gaz_semaine_kwh", "Cette semaine (kWh)"),
                ("gaz_semaine_euros", "Cette semaine (€)"), ("gaz_mois_kwh", "Ce mois-ci (kWh)"),
                ("gaz_mois_euros", "Ce mois-ci (€)"), ("gaz_annee_kwh", "Cette année (kWh)"),
                ("gaz_annee_euros", "Cette année (€)")]
    for suffixe, nom in colonnes:
        if prix is not None or not suffixe.endswith("euros"):
            entites.append(_ligne(_e(suffixe), nom))
    cartes = [{"type": "markdown", "content": TEXTE_GAZ + ("" if prix is not None else TEXTE_GAZ_SANS_PRIX)},
              {"type": "entities", "title": "Consommation", "show_header_toggle": False, "entities": entites},
              {"type": "calendar", "entities": [_e("gaz_consommation", "calendar")], "initial_view": "dayGridMonth",
               "title": "Jour par jour"},
              {"type": "markdown", "title": "Mois par mois", "content": _tableau_mois_gaz()}]
    if gaz.get("gazpar"):            # l'entité du prix n'existe qu'avec un compteur choisi
        cartes.append({"type": "entities", "title": "Réglage", "show_header_toggle": False,
                       "entities": [_ligne(_e("prix_kwh", "number"), "Prix du kWh")]})
    return {"title": "Gaz", "path": "gaz", "icon": "mdi:gas-burner", "cards": cartes}


TEXTE_VOLETS = ("L'intégration lit la position de vos volets pour savoir combien de soleil entre dans chaque pièce.")
TEXTE_VOLETS_PILOTAGE = " Elle les pilote aussi : ouverture le matin, fermeture le soir, et protection contre la chaleur."
TEXTE_VOLETS_HORAIRES = " Elle les pilote aussi : ouverture le matin, fermeture le soir."
FONCTIONS_CHALEUR = ("solaire",)          # sans objet en saison de chauffage
TEXTE_VOLETS_SANS_PILOTAGE = (" Elle ne les pilote pas pour l'instant : allumez « Piloter les volets » plus bas pour que les fonctions agissent.")
TEXTE_VOLETS_DETAIL = (("Réglages détaillés (heures, température maximale, choix des volets, règles d'ouverture et de fermeture) : "
                        "[Configurer, Volets roulants](%s). Ouvrez la page de l'intégration, puis **Configurer**.") % LIEN_INTEGRATION)


def _aide_fonctions_volets(presentes):
    """Une phrase d'aide par fonction des volets (le nom en gras, puis ce qu'elle fait)."""
    return "\n".join(["- **%s** : %s" % (nom, phrase) for _cle, nom, phrase in presentes])


def _horaires_volets():
    """Carte « Horaires du jour » (gabarit Jinja lu à chaque affichage) : ouverture et fermeture prévues, heures locales."""
    entite = _e("volets")
    return ("{%% set ouverture = state_attr('%(e)s', 'ouverture_prevue') %%}\n"
            "{%% set fermeture = state_attr('%(e)s', 'fermeture_prevue') %%}\n"
            "{%% if ouverture or fermeture %%}\n"
            "**Ouverture prévue aujourd'hui**\n"
            "{%% for ligne in ouverture or [] %%}\n- {{ ligne }}\n{%% endfor %%}\n\n"
            "**Fermeture prévue ce soir**\n\n{{ fermeture }}\n"
            "{%% else %%}\nLes horaires du jour s'affichent après le prochain calcul.\n{%% endif %%}" % {"e": entite})


def _etat_periode_volets():
    """Carte « Période en cours » (gabarit Jinja lu à chaque affichage) : période chaude ou froide et sa raison, volets fermés
    pour le soleil, volets maintenus fermés (absence, nuit, soir)."""
    entite = _e("volets")
    return ("{%% set periode = state_attr('%(e)s', 'periode') %%}\n"
            "{%% if periode %%}\n"
            "{%% if periode == 'chaude' %%}**Période chaude** : {{ state_attr('%(e)s', 'periode_raison') }}.\n"
            "{%% else %%}**Période froide** : {{ state_attr('%(e)s', 'periode_raison') }}.\n{%% endif %%}\n"
            "{%% set soleil = state_attr('%(e)s', 'protections_actives') or [] %%}\n"
            "{%% set fermes = state_attr('%(e)s', 'maintenus_fermes') or [] %%}\n"
            "Fermés pour le soleil : {{ soleil | length }}{%% if soleil %%} ({{ soleil | join(', ') }}){%% endif %%}\n\n"
            "Maintenus fermés (absence, nuit, soir) : {{ fermes | length }}{%% if fermes %%} ({{ fermes | join(', ') }}){%% endif %%}\n"
            "{%% else %%}\nLa période s'affiche après le prochain calcul.\n{%% endif %%}" % {"e": entite})


def _vue_volets(options, volets, quand=saison.PROTECTION):
    """Vue « Volets » (lecture des volets active) : réglages en haut (période, heures, plafond, pilotage réel), horaires du
    jour et période en cours juste dessous, puis fonctions activables, position de chaque volet, pilotage, renvoi vers
    Configurer."""
    pilote, chaleur = _pilote_volets(options, volets), quand == saison.PROTECTION
    presentes = [f for f in volets_pur.FONCTIONS if chaleur or f[0] not in FONCTIONS_CHALEUR]
    cartes = [{"type": "markdown", "content": TEXTE_VOLETS + ((TEXTE_VOLETS_PILOTAGE if chaleur else TEXTE_VOLETS_HORAIRES) if pilote else TEXTE_VOLETS_SANS_PILOTAGE)}]
    if volets:
        reglages = [_ligne(_e("volets_periode", "select"), "Période"),
                    _ligne(_e("volets_heure_vie", "time"), "Ouverture pièces de vie"),
                    _ligne(_e("volets_heure_chambres", "time"), "Ouverture chambres"),
                    _ligne(_e("volets_soir_avant_min", "number"), "Fermer avant coucher (min)"),
                    _ligne(_e("volets_plafond_chaud", "number"), "Température maximale (°C)")]
        if not chaleur:
            reglages = reglages[1:-1]
        if pilote:
            reglages.append(_ligne(_e("pilotage_reel_volets", "switch"), "Pilotage réel des volets"))
        cartes.append({"type": "entities", "title": "Réglages", "show_header_toggle": False, "entities": reglages})
        if pilote:
            cartes.append({"type": "markdown", "title": "Horaires du jour", "content": _horaires_volets()})
            if chaleur:
                cartes.append({"type": "markdown", "title": "Période en cours", "content": _etat_periode_volets()})
        cartes.append({"type": "vertical-stack", "cards": [
            {"type": "entities", "title": "Fonctions des volets", "show_header_toggle": False,
             "entities": [_ligne(_e("volets_fonction_" + cle, "switch"), volets_pur.NOMS_COURTS[cle]) for cle, _n, _p in presentes]},
            {"type": "markdown", "title": "À quoi sert chaque fonction", "content": _aide_fonctions_volets(presentes)}]})
        cartes.append({"type": "entities", "title": "Vos volets", "show_header_toggle": False,
                       "entities": [_ligne(v) for v in volets]})
        lignes = [_ligne(_e("piloter_volets", "switch"), "Piloter les volets")]
        if pilote:
            lignes += [_ligne(_e("volets"), "Mode du pilotage"),
                       _ligne(_e("commande_volets", "binary_sensor"), "Volet en mouvement")]
        cartes.append({"type": "entities", "title": "Pilotage", "show_header_toggle": False, "entities": lignes})
    else:
        cartes.append({"type": "markdown", "content": "Aucun volet n'est déclaré dans une fenêtre."})
    cartes.append({"type": "markdown", "content": TEXTE_VOLETS_DETAIL})
    return {"title": "Volets", "path": "volets", "icon": "mdi:window-shutter", "cards": cartes}


TEXTE_PAC_PILOTEES = "Éteint : Redoux n'envoie plus rien à cette unité, même par grand froid. Elle garde son réglage, à vous de la commander."
TEXTE_PAC_MAIN = (
    "La télécommande reste la vôtre.\n\n"
    "- **Arrêt** : Redoux la rallume au prochain Confort si la pièce en a besoin.\n"
    "- **Mode** : gardé. Seul « automatique » est remplacé par le mode qui convient.\n"
    "- **Température** : gardée à 1 °C près. Au-delà, la consigne revient après 3 minutes.\n"
    "- **Ventilation** : gardée.")
TEXTE_PAC_CLIM = ("La climatisation suit la même semaine que le chauffage : Confort veut dire frais l'été. Pendant une absence, elle reste "
                  "éteinte. Sans départ automatique, vous la lancez à la télécommande et Redoux tient la température. Gardez les fenêtres "
                  "fermées quand elle tourne.")
TEXTE_PAC_SANS_CLIM = "La climatisation est éteinte. Pour l'utiliser, activez-la dans la page Fonctions."


def _gabarit_liste(attribut, vide, inverse=False):
    """Lignes d'un attribut du capteur « Pompe à chaleur », une par une (gabarit Jinja lu à chaque affichage)."""
    return ("{%% set lignes = state_attr('%s', '%s') or [] %%}\n{%% for ligne in lignes%s %%}- {{ ligne }}\n{%% endfor %%}\n"
            "{%% if not lignes %%}\n%s\n{%% endif %%}" % (_e("pac"), attribut, " | reverse" if inverse else "", vide))


def _vue_pac(options, pieces=()):
    """Vue « Pompe à chaleur » : mode en cours et sa raison, une ligne par unité, températures de la climatisation, ordres du jour
    et journal."""
    entite = _e("pac")
    mode = (_gabarit_liste("groupes", "Le mode s'affiche après le prochain calcul.")
            + "\n{%% set car = state_attr('%s', 'aucune_commande_car') %%}\n{%% if car %%}\nAucun ordre ne part : {{ car }}.\n{%% endif %%}" % entite)
    cartes = [{"type": "markdown", "title": "En ce moment", "content": mode},
              {"type": "markdown", "title": "Vos unités", "content": _gabarit_liste("lignes", "Les unités s'affichent après le prochain calcul.")}]
    cartes.append({"type": "vertical-stack", "cards": [
        {"type": "markdown", "title": "À la télécommande", "content": TEXTE_PAC_MAIN},
        {"type": "entities", "show_header_toggle": False, "entities": [
            _ligne(_e("pac_rendre_main", "button"), "Rendre la main à Redoux"),
            _ligne(_e("pac_reprise_confort", "switch"), "Reprise au Confort"),
            _ligne(_e("pac_nuit_discrete", "switch"), "Ventilation discrète")]}]})
    unites = [_ligne(_e("pac_piloter_%s_%d" % (p["cle"], i), "switch"), p["nom"] if p["unites"] == 1 else "%s, unité %d" % (p["nom"], i))
              for p in pieces for i in range(1, p.get("unites", 0) + 1)]
    if unites:
        cartes.append({"type": "vertical-stack", "cards": [
            {"type": "entities", "title": "Unités pilotées", "show_header_toggle": False, "entities": unites},
            {"type": "markdown", "content": TEXTE_PAC_PILOTEES}]})
    if pac.clim(options)["active"]:
        cartes.append({"type": "vertical-stack", "cards": [
            {"type": "entities", "title": "Climatisation", "show_header_toggle": False,
             "entities": [_ligne(_e("clim_confort", "number"), "Clim Confort"), _ligne(_e("clim_eco", "number"), "Clim Éco"),
                          _ligne(_e("pac_clim_auto", "switch"), "Départ automatique")]},
            {"type": "markdown", "content": TEXTE_PAC_CLIM}]})
    else:
        cartes.append({"type": "markdown", "title": "Climatisation", "content": TEXTE_PAC_SANS_CLIM})
    cartes.append({"type": "markdown", "title": "Ordres envoyés aujourd'hui",
                   "content": ("{%% set nombre = state_attr('%(e)s', 'ordres_jour') or 0 %%}\n"
                               "{%% if state_attr('%(e)s', 'aucune_commande_car') %%}{{ nombre }} prévus depuis minuit : rien n'est envoyé."
                               "{%% else %%}{{ nombre }} depuis minuit, {{ state_attr('%(e)s', 'limite_jour') }} au plus par jour.{%% endif %%}"
                               % {"e": entite})})
    cartes.append({"type": "markdown", "title": "Journal", "content": _gabarit_liste("journal", "Rien à signaler pour l'instant.", True)})
    return {"title": "Pompe à chaleur", "path": "pompe-a-chaleur", "icon": "mdi:heat-pump", "cards": cartes}


TEXTE_ESSAIS = ("Pendant une absence, l'intégration peut faire de courts essais de chauffe pour mieux connaître vos pièces. "
                "Le budget limite le nombre d'heures d'essai.")


def _vue_essais():
    """Vue « Essais » : interrupteur, budget d'heures et état des essais (entités existantes)."""
    return {"title": "Essais", "path": "essais", "icon": "mdi:flask-outline", "cards": [
        {"type": "markdown", "content": TEXTE_ESSAIS},
        {"type": "entities", "title": "Essais pendant l'absence", "show_header_toggle": False, "entities": [
            _ligne(_e("essais", "switch"), "Essais autorisés"), _ligne(_e("essais_budget_h", "number"), "Budget d'heures"),
            _ligne(_e("essais_etat"), "État des essais")]}]}


TEXTE_PRESENCE = (
    """Quelqu'un est là en dehors des heures de Confort ? Sa zone passe en Confort. Le matin, c'est jusqu'à 14 h, heure réglable. L'après-midi, c'est jusqu'au Confort du soir. Un volet manœuvré sur place suffit.

Capteurs, appareils et début de l'après-midi : **Configurer**, **Présence**.""")


def _phrases_zones(noms):
    """Une ligne par zone : ce que fait la zone et pourquoi. `noms` : {code: nom}."""
    return "\n".join("- **%s** : {{ state_attr('%s', 'explication') or 'pas encore calculé' }}." % (
        nom, _e("confort_temporaire_" + code.lower(), "switch")) for code, nom in noms.items())


def _vue_presence(noms):
    return {"title": "Présence", "path": "presence", "icon": "mdi:home-account", "cards": [
        {"type": "markdown", "title": "En ce moment", "content": _phrases_zones(noms)},
        {"type": "markdown", "title": "Comment ça marche", "content": TEXTE_PRESENCE},
        {"type": "markdown", "title": "Journal", "content": "{%% for ligne in (state_attr('%s', 'journal') or []) | reverse %%}- {{ ligne }}\n{%% endfor %%}"
         % _e("presence")}]}


def _vue_delestage():
    e = _e("delestage")
    return {"title": "Délestage", "path": "delestage", "icon": "mdi:transmission-tower-off", "cards": [
        {"type": "markdown", "title": "En ce moment", "content": (
            "{%% set noms = state_attr('%(e)s', 'en_attente') or [] %%}\n{%% if noms %%}En attente : {{ noms | join(', ') }}.\n\n{{ state_attr('%(e)s', 'raison') }}."
            "{%% elif state_attr('%(e)s', 'raison') %%}Délestage à l'arrêt : {{ state_attr('%(e)s', 'raison') }}.{%% else %%}Aucun radiateur en attente.{%% endif %%}"
            % {"e": e})},
        {"type": "markdown", "content": "Quand la maison dépasse la puissance réglée, les radiateurs des pièces les moins froides s'éteignent, puis "
         "reviennent un par un. Compteur et puissance : **Configurer**, **Délestage**. Le disjoncteur reste la seule protection."}]}


def _vue_fonctions():
    """Vue « Fonctions » : une seule carte de l'intégration (activer ou désactiver chaque fonction facultative)."""
    return {"title": "Fonctions", "path": "fonctions", "icon": "mdi:puzzle-outline", "cards": [{"type": CARTE_FONCTIONS}]}


PAGES_SUIVI = {fonctions.GAZ: "mdi:gas-burner", fonctions.PILES: ICONE_PILES_SIGNAL, fonctions.ESSAIS: "mdi:flask-outline",
               fonctions.PRESENCE: "mdi:home-account", fonctions.DELESTAGE: "mdi:transmission-tower-off"}
SUIVI_PROTECTION = (fonctions.GAZ, fonctions.PILES)      # l'eau chaude consomme du gaz toute l'année


def configuration_tableau(entree, pieces, zones, appareils_piles=None, reglages=None, quand=saison.CHAUFFAGE):
    """Configuration Lovelace complète. `quand` : saison affichée (voir `saison`) ; elle choisit les pages.

    `entree` : dictionnaire portant `options` (comme `entry.options`) ; `pieces` : [{"cle", "nom", "sonde"}] ;
    `zones` : codes de zone du calendrier ; `appareils_piles` : {clé: {"libelle"}} (option piles) ;
    `reglages` : voir `cartes_reglages` (section de réglages de la vue Maison) ; porte aussi `volets` (entités des volets
    déclarés, onglet Volets)."""
    options = entree.get("options") or {}
    connus = (reglages or {}).get("noms_zones") or {}
    noms_zones = {code: connus.get(code) or config_modele.titre_zone(code) for code in zones or []}
    volets, chauffage = (reglages or {}).get("volets"), quand == saison.CHAUFFAGE
    actives = [(cle, adresse, titre) for cle, adresse, titre in fonctions.onglets_actifs(options)]
    if chauffage:
        vues = [_vue_accueil(entree, zones, reglages), _vue_pieces(entree, pieces, (reglages or {}).get("decalages") or ()),
                _vue_programme(options, zones, entree.get("calendrier_plateforme"))]
    else:
        vues = [_vue_accueil_protection(options, volets)]
    if pac.est_pac(options):
        vues.append(_vue_pac(options, pieces))
    if fonctions.VOLETS in [cle for cle, _a, _t in actives]:
        vues.append(_vue_volets(options, volets, quand))
    fabriques = {fonctions.GAZ: lambda: _vue_gaz(options), fonctions.PILES: lambda: _vue_piles(appareils_piles), fonctions.ESSAIS: _vue_essais,
                 fonctions.PRESENCE: lambda: _vue_presence(noms_zones), fonctions.DELESTAGE: _vue_delestage}
    suivies = [(cle, adresse, titre) for cle, adresse, titre in actives if cle in fabriques and (chauffage or cle in SUIVI_PROTECTION)]
    boutons = [_bouton(titre, adresse, PAGES_SUIVI[cle]) for cle, adresse, titre in suivies]
    if chauffage:
        boutons.append(_bouton("Modèle", "modele", "mdi:brain"))
    if boutons:
        vues.append({"title": "Suivi", "path": "suivi", "icon": "mdi:chart-line", "cards": boutons})
    vues.append(_vue_reglages(entree, reglages, quand))
    vues += [_sous_vue(fabriques[cle](), "suivi") for cle, _a, _t in suivies]
    if chauffage:
        vues.append(_sous_vue(_vue_modele(pieces), "suivi"))
    vues += [_sous_vue(_vue_fonctions(), "reglages"), _sous_vue(_vue_aide(options, zones, quand), "reglages")]
    return {"title": TITRE_PANNEAU, "views": vues}


def traduite(configuration, traduire):
    """Page dans la langue de Home Assistant ; les cartes de l'intégration reçoivent leurs phrases. En français : inchangée."""
    if not traduire.actif:
        return configuration

    def completer(noeud):
        if isinstance(noeud, dict):
            noeud = {c: completer(v) for c, v in noeud.items()}
            textes = TEXTES_CARTES.get(noeud.get("type")) if isinstance(noeud.get("type"), str) else None
            return dict(noeud, textes={t: traduire.catalogue.get(t, t) for t in textes}) if textes else noeud
        return [completer(v) for v in noeud] if isinstance(noeud, list) else noeud
    return completer(traduire.page(configuration))


def types_de_cartes(configuration):
    """Ensemble des types de cartes (y compris imbriquées) d'une configuration."""
    trouves = set()

    def parcourir(noeud):
        if isinstance(noeud, dict):
            if "type" in noeud and "entity" not in noeud or noeud.get("type") in TYPES_CARTES:
                trouves.add(noeud.get("type"))
            for valeur in noeud.values():
                parcourir(valeur)
        elif isinstance(noeud, list):
            for element in noeud:
                parcourir(element)
    for vue in configuration["views"]:
        parcourir(vue["cards"])
    return trouves


# ============================================================
# INSCRIPTION DU PANNEAU (API interne de HA)
# ============================================================

def configuration_depuis_entree(entry, moteur):
    """Configuration du tableau lue à l'instant sur l'entrée (suit les pièces ajoutées ou retirées)."""
    from .entite import appareils_piles, codes_zones, pieces_de
    pieces = []
    for _sous_id, cle, titre, donnees in pieces_de(entry):
        pieces.append({"cle": cle, "nom": titre, "sonde": donnees.get("sonde"), "unites": len(pac.unites_de_piece(donnees)), "humidite": donnees.get("humidite"),
                       "douche": bool(donnees.get("douche")), "nuit": bool(donnees.get("occupation_nuit"))})
    appareils = {}
    if descriptions.option_active(descriptions.OPTION_PILES, dict(entry.options)):
        appareils = appareils_piles(moteur)
    from .reglages import zones_de
    from .volets_ha import volets_declares_entree
    reglages = {"pieces": [(p["cle"], p["nom"]) for p in pieces],
                "zones": [(z["sous_id"], z["nom"]) for z in zones_de(entry)],
                "noms_zones": {z["code"]: z["nom"] for z in zones_de(entry)},
                "volets": list(volets_declares_entree(entry)),
                "decalages": sorted(set(t["piece"] for t in moteur.decalages.tetes)) if moteur.decalages.actif else []}
    entree = {"options": dict(entry.options), "calendrier_plateforme": _plateforme_calendrier(entry)}
    return configuration_tableau(entree, pieces, codes_zones(entry), appareils, reglages, moteur.aeration.saison)


def _plateforme_calendrier(entry):
    """Plateforme (caldav, local_calendar…) du calendrier des exceptions, lue dans le registre ; None si inconnue."""
    try:
        from homeassistant.helpers import entity_registry as er
        eid = ((dict(entry.options).get("calendrier") or {}).get("entite"))
        ligne = er.async_get(entry.hass).async_get(eid) if eid else None
        return ligne.platform if ligne else None
    except Exception:
        return None


def _classe_tableau():
    """Classe de configuration Lovelace dérivée de celle de HA (importée à la demande)."""
    from homeassistant.components.lovelace.dashboard import LovelaceConfig
    from homeassistant.helpers.json import json_fragment
    from homeassistant.helpers.json import json_bytes

    class TableauGenere(LovelaceConfig):
        def __init__(self, hass, fabrique, titre):
            super().__init__(hass, URL_PANNEAU, {"mode": "yaml", "title": titre, "icon": saison.ICONES[saison.CHAUFFAGE],
                                                 "show_in_sidebar": True, "require_admin": False})
            self._fabrique = fabrique

        @property
        def mode(self):
            return "yaml"

        async def async_get_info(self):
            return {"mode": "yaml", "views": len(self._fabrique()["views"])}

        async def async_load(self, force):
            return self._fabrique()

        async def async_json(self, force):
            return json_fragment(json_bytes(self._fabrique()))
    return TableauGenere


async def async_inscrire(hass, entry):
    """Ajoute le panneau « Chauffage » ; en cas d'échec : réparation, les entités restent utilisables."""
    from . import reparations
    try:
        from homeassistant.components import frontend
        from homeassistant.components.lovelace.const import LOVELACE_DATA
        moteur = entry.runtime_data
        classe = _classe_tableau()
        traduire = langues.de(hass, DOMAIN)
        fabrique = lambda: traduite(configuration_depuis_entree(entry, moteur), traduire)
        donnees = hass.data[LOVELACE_DATA]
        existant = donnees.dashboards.get(URL_PANNEAU)
        if existant is not None and getattr(existant, "_fabrique", None) is not None:
            # Rechargement : notre tableau est resté en place (il ne se ferme pas) ; il lit désormais la nouvelle entrée.
            existant._fabrique = fabrique
            actualiser(hass, moteur.aeration.saison)
            reparations.effacer(hass, ID_REPARATION)
            return True
        tableau = classe(hass, fabrique, traduire(TITRE_PANNEAU))
        if URL_PANNEAU in donnees.dashboards:
            raise ValueError("adresse déjà utilisée par un autre tableau de bord")
        donnees.dashboards[URL_PANNEAU] = tableau
        try:
            frontend.async_register_built_in_panel(
                hass, "lovelace", frontend_url_path=URL_PANNEAU, sidebar_title=traduire(TITRE_PANNEAU),
                sidebar_icon=saison.ICONES[moteur.aeration.saison], require_admin=False, config={"mode": "yaml"}, update=False)
        except Exception:
            donnees.dashboards.pop(URL_PANNEAU, None)
            raise
        reparations.effacer(hass, ID_REPARATION)
        return True
    except Exception as erreur:
        _LOGGER.warning("tableau de bord non créé : %s", erreur)
        try:
            reparations.signaler(hass, ID_REPARATION, ID_REPARATION)
        except Exception:
            _LOGGER.exception("réparation du tableau de bord non créée")
        return False


def actualiser(hass, quand):
    """La saison a changé : nouvelle icône dans la barre latérale, et la page ouverte propose de se recharger."""
    try:
        from homeassistant.components import frontend
        from homeassistant.components.lovelace.const import EVENT_LOVELACE_UPDATED, LOVELACE_DATA
        tableau = hass.data[LOVELACE_DATA].dashboards.get(URL_PANNEAU)
        if tableau is None or getattr(tableau, "_fabrique", None) is None:
            return
        frontend.async_register_built_in_panel(
            hass, "lovelace", frontend_url_path=URL_PANNEAU, sidebar_title=langues.de(hass, DOMAIN)(TITRE_PANNEAU), sidebar_icon=saison.ICONES[quand],
            require_admin=False, config={"mode": "yaml"}, update=True)
        hass.bus.async_fire(EVENT_LOVELACE_UPDATED, {"url_path": URL_PANNEAU})
    except Exception:
        _LOGGER.debug("icône de la saison non changée", exc_info=True)


async def async_retirer(hass, entry):
    """Retire le panneau (suppression ou désactivation de l'entrée, pas un rechargement) ; sans effet s'il n'a pas été inscrit."""
    try:
        from homeassistant.components import frontend
        from homeassistant.components.lovelace.const import LOVELACE_DATA
        tableau = hass.data[LOVELACE_DATA].dashboards.get(URL_PANNEAU)
        if tableau is None or getattr(tableau, "_fabrique", None) is None:
            return
        hass.data[LOVELACE_DATA].dashboards.pop(URL_PANNEAU, None)
        frontend.async_remove_panel(hass, URL_PANNEAU)
    except Exception:
        _LOGGER.debug("retrait du panneau sans effet", exc_info=True)
