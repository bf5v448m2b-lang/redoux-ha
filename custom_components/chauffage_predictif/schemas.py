"""Schémas illustrés (fichiers SVG du dossier `schemas/`) : chemin statique et images pour les écrans de HA.

Les images portent leur propre fond clair : elles restent lisibles en thème clair comme en thème sombre. Elles sont
servies sous `URL_BASE` ; `image(nom)` donne le marqueur markdown à placer dans une description, `lien(nom)` un simple
lien (repli si un écran ne rend pas les images).
"""
import json
from pathlib import Path

DOSSIER = Path(__file__).parent / "schemas"
URL_BASE = "/chauffage_predictif/schemas"
_CLE_ENREGISTRE = "chauffage_predictif_schemas_enregistres"

# nom du fichier (sans .svg) -> texte alternatif (en français, pour les lecteurs d'écran)
SCHEMAS = {
    "principe": "La mesure de température va de la pièce à Home Assistant puis à Redoux, qui envoie ses ordres aux têtes des radiateurs et au relais de la chaudière.",
    "trois_temps_observation": "Trois étapes : observer, simuler, piloter. Étape actuelle : observer.",
    "trois_temps_simulation": "Trois étapes : observer, simuler, piloter. Étape actuelle : simuler.",
    "trois_temps_reel": "Trois étapes : observer, simuler, piloter. Étape actuelle : piloter.",
    "emetteurs": "Un plancher chauffant réagit lentement, après plusieurs heures. Un radiateur réagit en moins d'une heure.",
    "chaudiere": ("Quand le relais est allumé, son contact se ferme et la chaudière se met en marche. Un capteur de marche, "
                  "facultatif, confirme qu'elle chauffe."),
    "minuterie": ("Le relais reçoit un ordre régulièrement. Si l'ordre n'est plus renouvelé, il s'éteint tout seul après le délai "
                  "réglé, 10 minutes par défaut."),
    "tetes_roles": ("Rôle vanne : la tête s'ouvre ou se ferme et le thermomètre de la pièce décide. Rôle consigne : la tête règle "
                    "elle-même son ouverture, avec une sonde externe facultative."),
    "decouverte": "Chaque pièce de Home Assistant qui a un thermomètre devient une pièce du chauffage. Les pièces sont ensuite regroupées en zones. Le thermomètre intégré à la tête est ignoré.",
    "orientation": "Une rose des vents : choisissez la direction vers laquelle la vitre est tournée.",
    "zones": "Les pièces sont regroupées en zones, par exemple Jour et Nuit. Le titre d'un événement du calendrier commence par le repère calendrier de la zone, puis le mode.",
    "semaine": "En haut, la semaine habituelle se règle dans la grille : Confort dans les cases cochées, Éco ailleurs. Au milieu, le calendrier note les exceptions, par exemple Absent pendant des vacances. En bas, le résultat : Absent passe avant la grille.",
    "prechauffe": ("Le chauffage démarre avant l'heure Confort, selon son temps de réaction, pour arriver à la bonne température. Il "
                   "s'arrête avant la fin pour profiter de la chaleur restante."),
    "essai_tetes": "On ouvre la tête, elle doit répondre qu'elle chauffe en moins de 3 minutes, puis on la remet dans son état d'origine.",
    "securite_relais": ("Trois règles : le relais ne s'allume jamais sans tête confirmée ouverte ; à l'arrêt, le relais s'éteint d'abord, "
                        "puis les têtes se ferment ; un relais allumé à la main reste allumé 5 minutes."),
    "mise_en_service": ("Quatre conditions avant le pilotage réel : l'essai des têtes et trois jours de simulation sont vérifiés "
                        "automatiquement, le relais posé et la sécurité du plancher sont à cocher."),
    "chauffe_sans_effet": "Si la chauffe ne fait pas monter la température, le chauffage fait une pause. Après trois fois, il est bloqué jusqu'à ce que vous appuyiez sur Réarmer.",
    "pause_apprentissage": "On met l'apprentissage en pause en cas de panne du chauffage ou d'essai manuel. On le reprend quand rien ne chauffe et qu'aucune préchauffe n'est prévue dans les 2 heures.",
    "piles": "Après un changement de pile, appuyez sur Pile changée : les mesures de la période sont mises de côté et la tête est reprogrammée.",
    "memoire": "On peut sauvegarder la mémoire dans un fichier et la restaurer. L'ancienne mémoire est archivée, jamais effacée.",
    "volets": ("Période chaude, quand une pièce risque d'avoir trop chaud : le volet se ferme avant l'arrivée du soleil, puis se "
               "rouvre quand il est passé. Période froide : le soleil entre et aucun volet ne se ferme pour lui."),
    "essais_absence": "Pendant une absence, le système peut faire de courts essais Confort ou Éco, dans la limite d'un budget d'heures.",
    "presentation": "Une journée en frise : à 7 h on veut 19 degrés, la courbe de température arrive pile à cette heure, et le départ de la chauffe est calculé nettement avant. Quand le soleil aide, le départ est plus tard.",
    "prerequis": ("Trois colonnes : le chauffage à eau a besoin d'une tête thermostatique par radiateur et d'un relais pour la "
                  "chaudière ; le chauffage électrique, d'un relais Zigbee par radiateur et d'un thermomètre dans la pièce ; les "
                  "volets doivent être dans Home Assistant et indiquer leur position. Dans tous les cas : une clé Zigbee et un "
                  "thermomètre par pièce."),
    "prerequis_plancher": "Pour tous : une clé Zigbee et un thermomètre par pièce. Le plancher chauffant a besoin d'une tête thermostatique par boucle et d'un relais pour la chaudière.",
    "prerequis_plancher_volets": "Pour tous : une clé Zigbee et un thermomètre par pièce. Le plancher chauffant a besoin d'une tête thermostatique par boucle et d'un relais pour la chaudière. Les volets pilotés doivent être des volets de Home Assistant qui indiquent leur position.",
    "prerequis_radiateurs": "Pour tous : une clé Zigbee et un thermomètre par pièce. Les radiateurs à eau ont besoin d'une tête thermostatique par radiateur et d'un relais pour la chaudière.",
    "prerequis_radiateurs_volets": "Pour tous : une clé Zigbee et un thermomètre par pièce. Les radiateurs à eau ont besoin d'une tête thermostatique par radiateur et d'un relais pour la chaudière. Les volets pilotés doivent être des volets de Home Assistant qui indiquent leur position.",
    "prerequis_electrique": "Pour tous : une clé Zigbee et un thermomètre par pièce. Les radiateurs électriques ont besoin d'un relais Zigbee par radiateur et d'un thermomètre dans la pièce.",
    "prerequis_electrique_volets": "Pour tous : une clé Zigbee et un thermomètre par pièce. Les radiateurs électriques ont besoin d'un relais Zigbee par radiateur et d'un thermomètre dans la pièce. Les volets pilotés doivent être des volets de Home Assistant qui indiquent leur position.",
    "principe_electrique": "La mesure de température va de la pièce à Home Assistant puis à Redoux, qui envoie ses ordres aux relais des radiateurs.",
    "securite_electrique": "Home Assistant envoie un ordre au relais, qui allume ou coupe le radiateur. Le thermostat du radiateur, réglé à une température fixe comme 23 degrés, reste la sécurité. Si Home Assistant s'arrête, le thermostat du radiateur limite la chauffe.",
    "decouverte_simple": "Chaque pièce de Home Assistant qui a un thermomètre devient une pièce du chauffage. Ici la pièce Séjour a un thermomètre : elle est trouvée. Les pièces sont ensuite regroupées en zones.",
    "mise_en_service_electrique": ("Trois conditions avant le pilotage réel : l'essai des radiateurs et trois jours de simulation sont vérifiés "
                                   "automatiquement, les relais des radiateurs posés et essayés sont à cocher."),
    "essai_radiateurs": ("Home Assistant allume le relais, qui met le radiateur en marche. Le relais doit répondre en moins de 3 minutes, "
                         "puis on le remet dans son état d'origine. Restez près des radiateurs."),
    "piles_electrique": "Après un changement de pile, appuyez sur Pile changée : les mesures de la période sont mises de côté.",
    "prerequis_pac": "Pour tous : une clé Zigbee et un thermomètre par pièce. La pompe à chaleur air/air a besoin d'unités reliées à Home Assistant et d'un thermomètre dans chaque pièce, en plus de celui de l'unité.",
    "prerequis_pac_volets": "Pour tous : une clé Zigbee et un thermomètre par pièce. La pompe à chaleur air/air a besoin d'unités reliées à Home Assistant et d'un thermomètre dans chaque pièce, en plus de celui de l'unité. Les volets pilotés doivent être des volets de Home Assistant qui indiquent leur position.",
    "principe_pac": "La mesure de température va de la pièce à Home Assistant puis à Redoux, qui envoie ses ordres à chaque unité. Toutes les unités d'un même groupe extérieur chauffent ou rafraîchissent ensemble, jamais l'un et l'autre.",
    "securite_pac": "Home Assistant envoie des ordres aux unités, comme une télécommande. Les sécurités restent dans la pompe à chaleur. Si Home Assistant s'arrête, chaque unité garde son dernier réglage et la télécommande fonctionne toujours.",
    "essai_pac": "On demande à l'unité de chauffer un peu plus que la pièce. Elle doit montrer l'ordre reçu, chauffe quelques minutes, puis retrouve son état d'avant. Aucune unité ne doit être en climatisation pendant l'essai.",
    "mise_en_service_pac": ("Trois conditions avant le pilotage réel : l'essai des unités et trois jours de simulation sont vérifiés "
                            "automatiquement ; les programmations de l'application et des télécommandes éteintes sont à cocher."),
    "securite": "La chaudière garde sa sécurité interne. Le thermostat de sécurité du plancher est en série avec le relais, que Home Assistant commande. Si Home Assistant s'arrête, les sécurités de la chaudière restent.",
}


# Écran (identifiant de l'étape du flux) -> schéma affiché dans le marqueur `{schema}` (S2). Une étape absente n'a pas
# d'image : le marqueur est alors vide. « mode », « mise_en_service » et « essai_tetes » dépendent de l'état : voir
# `pour_etape` et les flux qui les affichent.
SCHEMA_ECRAN = {
    "user": "decouverte_simple",
    "presentation": "presentation",
    "donnees": "principe",
    "securite": "securite",
    "besoins": "emetteurs",
    "prerequis": "prerequis",
    "volets": "volets",
    "chaudiere": "chaudiere",
    "tetes": "tetes_roles",
    "tete": "tetes_roles",
    "calendrier_choix": "semaine",
    "pieces_trouvees": "decouverte",
    "constat": "decouverte",
    "zones_choix": "zones",
    "zone": "zones",
    "zone_code": "zones",
    "avance": "prechauffe",
    "essai_tetes": "essai_tetes",
    "pac_groupes": "principe",
    "pac_regroupement": "principe",
}

# Réparation (clé) -> schéma. Les autres réparations n'ont pas d'image.
SCHEMA_REPARATION = {
    "verrou_securite": "chauffe_sans_effet",
    "pause_securite": "chauffe_sans_effet",
    "minuterie_refusee": "minuterie",
    "apprentissage_en_pause": "pause_apprentissage",
    "apprentissage_en_pause_chauffe": "pause_apprentissage",
    "commande_concurrente": "securite_relais",
    "tete_echouee": "essai_tetes",
    "tete_echouee_electrique": "essai_radiateurs",
    "tete_echouee_pac": "essai_pac",
}

# Étape de la mise en service (`mise_en_service.etat()["etape"]`) -> frise « observer, simuler, piloter ».
FRISE_ETAPE = {"observation": "trois_temps_observation", "simulation": "trois_temps_simulation",
               "a_completer": "trois_temps_simulation", "pret": "trois_temps_simulation", "reel": "trois_temps_reel"}


# Variantes pour des radiateurs électriques : `<nom>_electrique`, sauf les noms listés ici.
VARIANTE_ELECTRIQUE = {"essai_tetes": "essai_radiateurs", "decouverte": "decouverte_simple"}


# Variantes pour une pompe à chaleur air/air : `<nom>_pac`, sauf les noms listés ici.
VARIANTE_PAC = {"essai_tetes": "essai_pac", "decouverte": "decouverte_simple", "piles": "piles_electrique"}


def pour_type(nom, type_chauffage=None):
    """Nom du schéma à montrer pour ce type de chauffage : la variante électrique (`<nom>_electrique`, ou celle de
    `VARIANTE_ELECTRIQUE`) si elle existe et que le type est « electrique », de même pour « pac », sinon `nom`. Pur."""
    if type_chauffage not in ("electrique", "pac"):
        return nom
    variante = (VARIANTE_PAC if type_chauffage == "pac" else VARIANTE_ELECTRIQUE).get(nom, "%s_%s" % (nom, type_chauffage))
    return variante if variante in SCHEMAS else nom


def pour_ecran(etape, table=None, type_chauffage=None):
    """Marqueur d'image de l'écran `etape` (identifiant d'étape du flux), ou texte vide s'il n'en a pas. `table` remplace
    `SCHEMA_ECRAN` pour un flux dont les écrans portent d'autres images ; `type_chauffage` choisit la variante
    (voir `pour_type`). Pur."""
    nom = (SCHEMA_ECRAN if table is None else table).get(etape)
    return image(pour_type(nom, type_chauffage)) if nom else ""


def nom_prerequis(type_chauffage=None, volets_pilotes=False):
    """Schéma « Ce qu'il vous faut » du type de chauffage choisi (colonne des volets seulement s'ils sont pilotés) ;
    le schéma général à trois colonnes si le type est inconnu. Pur."""
    if type_chauffage not in ("plancher", "radiateurs", "electrique", "pac"):
        return "prerequis"
    return "prerequis_%s%s" % (type_chauffage, "_volets" if volets_pilotes else "")


def pour_reparation(cle, type_chauffage=None):
    """Marqueur d'image d'une réparation (clé de traduction), ou texte vide. Pur."""
    nom = SCHEMA_REPARATION.get(cle)
    if nom == "securite_relais" and type_chauffage in ("electrique", "pac"):
        return ""                      # les sécurités du relais de la chaudière ne concernent pas des radiateurs électriques
    return image(pour_type(nom, type_chauffage)) if nom else ""


def pour_etape(etape):
    """Frise « observer, simuler, piloter » avec l'étape courante de la mise en service ; vide si inconnue. Pur."""
    nom = FRISE_ETAPE.get(etape)
    return image(nom) if nom else ""


# Révision des images (contre le cache du navigateur) : à incrémenter quand un SVG change sans que la version de
# l'intégration change. 2  : les SVG portent une largeur et une hauteur explicites (ils étaient invisibles). 3 : « Ce qu'il vous faut » par type de chauffage. 4 : variantes pour des radiateurs électriques. 6 : image « semaine » refaite (grille et exceptions).
REVISION_IMAGES = 7


def _version():
    try:
        base = str(json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")).get("version", "0"))
    except (OSError, ValueError):
        base = "0"
    return "%s.%d" % (base, REVISION_IMAGES)


VERSION = _version()


def _url(nom):
    if nom not in SCHEMAS:
        raise KeyError("schéma inconnu : " + str(nom))
    return "%s/%s.svg?v=%s" % (URL_BASE, nom, VERSION)


def image(nom):
    """Marqueur markdown d'une image : `![texte alternatif](url)`. Pur."""
    return "![%s](%s)" % (SCHEMAS[nom], _url(nom))


def lien(nom):
    """Lien markdown vers le schéma (repli quand l'écran ne rend pas les images). Pur."""
    return "[Voir le schéma](%s)" % _url(nom)


async def async_enregistrer(hass):
    """Déclare le dossier des schémas comme chemin statique. Idempotent ; sans serveur web, ne fait rien."""
    if getattr(hass, "http", None) is None or hass.data.get(_CLE_ENREGISTRE):
        return
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths([StaticPathConfig(URL_BASE, str(DOSSIER), True)])
    hass.data[_CLE_ENREGISTRE] = True
