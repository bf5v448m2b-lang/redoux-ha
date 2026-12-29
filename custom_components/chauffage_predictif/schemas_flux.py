"""Transforme les descriptions de formulaires de `flux_pur` en schémas de HA (sélecteurs filtrés, sections repliées)."""
import voluptuous as vol

from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector as sel

from . import flux_pur


def _selecteur(c):
    genre = c["genre"]
    if genre == "entite":
        cfg = {"domain": c["domaines"], "multiple": bool(c.get("multiple"))}
        if c.get("classes"):
            cfg["device_class"] = c["classes"]
        if c.get("inclure"):
            cfg["include_entities"] = c["inclure"]
        if c.get("exclure"):
            cfg["exclude_entities"] = c["exclure"]
        return sel.EntitySelector(sel.EntitySelectorConfig(**cfg))
    if genre == "zone_ha":
        return sel.AreaSelector(sel.AreaSelectorConfig())
    if genre == "appareil":
        filtre = {"domain": c["domaine"]}
        if c.get("classe"):
            filtre["device_class"] = c["classe"]
        return sel.DeviceSelector(sel.DeviceSelectorConfig(entity=[filtre], multiple=bool(c.get("multiple"))))
    if genre == "choix":
        options = [sel.SelectOptionDict(value=v, label=lib) for v, lib in c["options"]]
        multiple = bool(c.get("multiple"))
        mode = sel.SelectSelectorMode.LIST if len(options) <= 4 and not multiple else sel.SelectSelectorMode.DROPDOWN
        return sel.SelectSelector(sel.SelectSelectorConfig(options=options, multiple=multiple, mode=mode))
    if genre == "nombre":
        # `min`, `max` et l'unité ne sont transmis que s'ils existent : une valeur None est refusée par la validation de HA
        # (écran « Réglages avancés », dont les champs n'ont ni bornes ni unité).
        bornes = {}
        for cle_borne, valeur_borne in (("min", c.get("min")), ("max", c.get("max")), ("unit_of_measurement", c.get("unite"))):
            if valeur_borne is not None:
                bornes[cle_borne] = valeur_borne
        return sel.NumberSelector(sel.NumberSelectorConfig(
            step=c.get("pas", "any") if c.get("pas") else "any", mode=sel.NumberSelectorMode.BOX, **bornes))
    if genre == "fenetres":
        # Liste de fenêtres (bouton « Ajouter ») : orientation, largeur et hauteur en cm, volet facultatif. La fiche
        # n'en garde que la surface (voir `flux_pur.fenetres_depuis_saisie`).
        cotes = {"min": flux_pur.FENETRE_COTE_MIN_CM, "max": flux_pur.FENETRE_COTE_MAX_CM, "step": 1,
                 "unit_of_measurement": "cm", "mode": sel.NumberSelectorMode.BOX}
        champs_fenetre = {
            # Liste des 8 directions, ou angle exact tapé au clavier (ex. 117) : `orientation_vers_degres` lit les deux.
            "orientation": {"required": True, "label": "Orientation (ou angle exact, ex. 117)", "selector": sel.SelectSelector(
                sel.SelectSelectorConfig(options=[sel.SelectOptionDict(value=v, label=lib) for v, lib in c["options"]],
                                         mode=sel.SelectSelectorMode.DROPDOWN, custom_value=True))},
            "largeur": {"required": True, "label": "Largeur (cm)", "selector": sel.NumberSelector(sel.NumberSelectorConfig(**cotes))},
            "hauteur": {"required": True, "label": "Hauteur (cm)", "selector": sel.NumberSelector(sel.NumberSelectorConfig(**cotes))},
        }
        if c.get("volets"):
            champs_fenetre["volet"] = {"label": "Volet roulant (facultatif)", "selector": sel.EntitySelector(
                sel.EntitySelectorConfig(domain=["cover"]))}
        return sel.ObjectSelector(sel.ObjectSelectorConfig(fields=champs_fenetre, multiple=True, label_field="orientation"))
    if genre == "booleen":
        return sel.BooleanSelector()
    if genre == "fichier":
        return sel.FileSelector(sel.FileSelectorConfig(accept=".yaml,.yml,.txt,text/plain"))
    return sel.TextSelector()


def _cle(c):
    valeur = c.get("valeur")
    description = None
    defaut = vol.UNDEFINED
    if valeur is not None:
        if c["genre"] == "booleen":
            defaut = valeur
        else:
            description = {"suggested_value": valeur}
    if c["obligatoire"]:
        return vol.Required(c["nom"], default=defaut, description=description)
    return vol.Optional(c["nom"], default=defaut, description=description)


class SchemaRetour(vol.Schema):
    """Schéma d'un écran qui propose « ← Revenir à l'écran précédent » : si la case est cochée, le reste du formulaire
    n'est pas refusé (on ne valide pas l'écran qu'on quitte) ; il est transmis pour être réaffiché plus tard."""

    def __call__(self, data):
        if isinstance(data, dict) and data.get("revenir") is True:
            if len(data) == 1:
                return dict(data)
            try:
                return super().__call__(data)
            except vol.Invalid:
                return dict(data)
        return super().__call__(data)


def construire_schema(champs, sections_repliees=("avance", "minuterie_section", "options_piece", "gaz_section", "avance_piece"),
                      retour=False):
    """`vol.Schema` des champs ; les champs d'une même `section` sont regroupés dans une section repliée (`retour` :
    schéma d'un écran avec la case de retour, voir `SchemaRetour`)."""
    racine = {}
    groupes = {}
    for c in champs:
        cible = racine
        if c.get("section"):
            cible = groupes.setdefault(c["section"], {})
        cible[_cle(c)] = _selecteur(c)
    for nom, contenu in groupes.items():
        racine[vol.Required(nom)] = section(vol.Schema(contenu), {"collapsed": nom in sections_repliees})
    return (SchemaRetour if retour else vol.Schema)(racine)


# Erreurs qui ont leur propre texte (traductions des flux) ; toute autre erreur est une phrase de la fiche.
CLES_ERREURS = ("code_invalide", "code_en_double", "zone_sans_piece",
                "liste_invalide", "fichier_illisible", "fiche_invalide", "sonde_introuvable", "sonde_est_une_tete",
                "tetes_introuvables", "fenetre_invalide", "nom_manquant", "calendrier_introuvable", "nom_vide", "nom_reserve",
                "creation_impossible", "archivage_impossible", "securite_non_cochee",
                "humidite_manquante", "humidite_eteinte", "humidite_necessaire",
                "relais_manquants", "relais_deja_utilise",
                "unites_manquantes", "unite_deja_utilisee", "unite_sans_chauffage", "unite_deux_groupes")


def erreurs_vers_formulaire(erreurs):
    """{champ: message ou clé} -> ({champ: clé de traduction}, texte des phrases de la fiche pour le haut du formulaire).

    Une phrase de la fiche devient la clé `champ_invalide` sur son champ ; son texte est listé dans le placeholder
    `erreurs` du formulaire."""
    res = {}
    lignes = []
    for champ, message in (erreurs or {}).items():
        if message in CLES_ERREURS:
            res[champ] = message
        else:
            res[champ] = "champ_invalide"
            lignes.append("- %s" % message)
    return res, ("\n\n**À corriger :**\n" + "\n".join(lignes)) if lignes else ""
