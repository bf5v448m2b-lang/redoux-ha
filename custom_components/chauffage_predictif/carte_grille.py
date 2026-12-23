"""Cartes de l'intégration dans le tableau de bord : fichiers JavaScript servis par un chemin statique et chargés par l'interface.

Le dossier `frontend/` contient `grille.js` (carte « Programme », `custom:chauffage-predictif-grille`) et `fonctions.js`
(carte « Fonctions », `custom:chauffage-fonctions`), en JavaScript pur, sans build."""
import json
import logging
from pathlib import Path

DOSSIER = Path(__file__).parent / "frontend"
URL_BASE = "/chauffage_predictif/frontend"
NOM_FICHIER = "grille.js"
FICHIERS = (NOM_FICHIER, "fonctions.js")
_LOGGER = logging.getLogger(__name__)
_CLE_ENREGISTRE = "chauffage_predictif_frontend_enregistre"


def _version():
    try:
        return str(json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")).get("version", "0"))
    except (OSError, ValueError):
        return "0"


VERSION = _version()
URL_CARTE = "%s/%s" % (URL_BASE, NOM_FICHIER)
URLS_CARTES = tuple("%s/%s" % (URL_BASE, f) for f in FICHIERS)


async def async_enregistrer(hass):
    """Sert le dossier du JavaScript et demande à l'interface de charger les cartes. Idempotent ; sans serveur web, rien."""
    if getattr(hass, "http", None) is None or hass.data.get(_CLE_ENREGISTRE):
        return
    from homeassistant.components import frontend
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths([StaticPathConfig(URL_BASE, str(DOSSIER), False)])
    try:
        for url in URLS_CARTES:
            frontend.add_extra_js_url(hass, "%s?v=%s" % (url, VERSION))
    except Exception as erreur:        # interface non démarrée : les cartes manquent, le chauffage n'en dépend pas
        _LOGGER.warning("cartes du tableau de bord non chargées dans l'interface : %s", erreur)
        return
    hass.data[_CLE_ENREGISTRE] = True
