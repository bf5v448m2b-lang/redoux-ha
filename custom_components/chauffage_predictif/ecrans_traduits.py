"""Écrans de l'assistant et des réparations : les textes composés par le code sont affichés dans la langue de Home Assistant.

Les textes fixes viennent de `translations/` ; ceux d'ici (listes de choix, constats, images) passent par `langues.py`."""
import voluptuous as vol
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector as sel

from . import langues
from .const import DOMAIN


def _selecteur(champ, traduire):
    """Copie d'un sélecteur aux libellés traduits ; les valeurs enregistrées ne changent pas."""
    if isinstance(champ, section):
        return section(schema(champ.schema, traduire), champ.options)
    if not isinstance(champ, (sel.SelectSelector, sel.ObjectSelector)):
        return champ
    config = dict(champ.config)
    if isinstance(champ, sel.SelectSelector):
        config["options"] = [dict(o, label=traduire(o["label"])) if isinstance(o, dict) else o for o in config["options"]]
        return sel.SelectSelector(config)
    champs = {}
    for cle, details in (config.get("fields") or {}).items():
        details = dict(details)
        if details.get("label"):
            details["label"] = traduire(details["label"])
        choix = details.get("selector")
        if isinstance(choix, dict) and isinstance((choix.get("select") or {}).get("options"), list):
            details["selector"] = {"select": dict(choix["select"], options=[
                dict(o, label=traduire(o["label"])) if isinstance(o, dict) else o for o in choix["select"]["options"]])}
        champs[cle] = details
    return sel.ObjectSelector(dict(config, fields=champs))


def schema(donnees, traduire):
    """Copie d'un schéma de formulaire aux libellés traduits."""
    if donnees is None or not traduire.actif:
        return donnees
    # Même classe : l'écran à case de retour (`SchemaRetour`) ne doit pas redevenir un schéma ordinaire.
    neuf = type(donnees)({cle: _selecteur(champ, traduire) for cle, champ in donnees.schema.items()}, extra=donnees.extra)
    return neuf


class EcransTraduits:
    """À placer avant la classe de flux de Home Assistant."""

    @property
    def traduire(self):
        return langues.de(self.hass, DOMAIN)

    def async_show_form(self, **ecran):
        traduire = self.traduire
        if traduire.actif:
            ecran["data_schema"] = schema(ecran.get("data_schema"), traduire)
        return super().async_show_form(**self._marqueurs(ecran))

    def _marqueurs(self, ecran):
        if self.traduire.actif and ecran.get("description_placeholders"):
            ecran["description_placeholders"] = self.traduire.tout(ecran["description_placeholders"])
        return ecran

    def async_show_menu(self, **ecran):
        return super().async_show_menu(**self._marqueurs(ecran))

    def async_abort(self, **ecran):
        return super().async_abort(**self._marqueurs(ecran))

    def async_show_progress(self, **ecran):
        return super().async_show_progress(**self._marqueurs(ecran))

    def async_create_entry(self, **ecran):
        return super().async_create_entry(**self._marqueurs(ecran))
