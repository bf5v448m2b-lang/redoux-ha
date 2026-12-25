"""Écrans « Présence » et « Délestage » de Configurer."""
import voluptuous as vol

from homeassistant.helpers import selector as sel

from . import delestage_ha, delestage_pur, presence_ha, presence_pur, radiateurs_electriques

LIMITE_MIN_W, LIMITE_MAX_W = 1000, 40000


def _entites(domaines, classes=None):
    filtre = {"domain": domaines}
    if classes:
        filtre["device_class"] = classes
    return sel.EntitySelector(sel.EntitySelectorConfig(multiple=True, filter=filtre))


def _nombre(mini, maxi, pas, unite):
    return sel.NumberSelector(sel.NumberSelectorConfig(min=mini, max=maxi, step=pas, unit_of_measurement=unite, mode=sel.NumberSelectorMode.BOX))


def schema_presence(s):
    def suggere(cle):
        return {"suggested_value": s[cle]} if s.get(cle) else {}
    return vol.Schema({
        vol.Required("active", default=bool(s.get("active", True))): sel.BooleanSelector(),
        vol.Optional("capteurs", description=suggere("capteurs")): _entites(["binary_sensor"], ["occupancy", "presence", "motion"]),
        vol.Optional("appareils", description=suggere("appareils")): _entites(list(presence_ha.DOMAINES_APPAREILS)),
        vol.Optional("personnes", description=suggere("personnes")): _entites(["person", "device_tracker", "binary_sensor", "input_boolean", "group"]),
        vol.Required("pivot", default=s.get("pivot") or "%02d:00:00" % presence_pur.PIVOT_DEFAUT_H): sel.TimeSelector(),
        vol.Required("marge_min", default=s.get("marge_min", presence_pur.MARGE_DEFAUT_MIN)): _nombre(0, 120, 5, "min"),
        vol.Required("meme_absent", default=bool(s.get("meme_absent"))): sel.BooleanSelector()})


def schema_delestage(s):
    def suggere(cle):
        return {"suggested_value": s[cle]} if s.get(cle) else {}
    return vol.Schema({
        vol.Required("active", default=bool(s.get("active", True))): sel.BooleanSelector(),
        vol.Required("compteur", description=suggere("compteur")): sel.EntitySelector(sel.EntitySelectorConfig(
            filter={"domain": "sensor", "device_class": ["power", "apparent_power"]})),
        vol.Required("limite_w", description=suggere("limite_w")): _nombre(LIMITE_MIN_W, LIMITE_MAX_W, 100, "W"),
        vol.Required("puissance_w", default=s.get("puissance_w") or delestage_pur.PUISSANCE_DEFAUT_W): _nombre(200, 4000, 50, "W")})


class OptionsPresenceMixin:
    """Ajouté au flux d'options ; `_opts()` rend une copie des options."""

    def _entrees_presence(self):
        """Lignes du menu : le délestage seulement pour des radiateurs électriques."""
        return ["presence"] + (["delestage"] if radiateurs_electriques.est_electrique(self._opts()) else [])

    def _formulaire(self, etape, schema, erreurs=None, **marqueurs):
        return self.async_show_form(step_id=etape, data_schema=schema, errors=erreurs or None, description_placeholders=marqueurs or None)

    async def async_step_presence(self, user_input=None):
        opts = self._opts()
        actuelle = presence_ha.section(opts)
        if user_input is None:
            return self._formulaire("presence", schema_presence(actuelle), appareils="")
        volets = presence_ha.volets_des_pieces(self.config_entry)
        choisis = list(user_input.get("capteurs") or []) + list(user_input.get("appareils") or [])
        perdues = presence_ha.zones_des_appareils(self.hass, self.config_entry, choisis)[1]
        pivot = presence_ha.reglages_purs({presence_ha.CLE_OPTIONS: user_input})["pivot"]
        erreurs = {}
        if perdues:                      # sans pièce, on ne saurait pas quelle zone chauffer
            erreurs["base"] = "presence_sans_piece"
        elif not 11 <= pivot <= 17:
            erreurs["pivot"] = "presence_pivot"
        elif user_input["active"] and not choisis and not volets:
            erreurs["base"] = "presence_sans_appareil"
        if erreurs:
            noms = [e.name if (e := self.hass.states.get(x)) is not None else "un appareil" for x in perdues]
            return self._formulaire("presence", schema_presence(user_input), erreurs, appareils=", ".join(noms))
        opts[presence_ha.CLE_OPTIONS] = dict(actuelle, **{c: user_input.get(c) or [] for c in ("capteurs", "appareils", "personnes")},
                                             **{c: user_input[c] for c in ("active", "pivot", "marge_min", "meme_absent")})
        return self.async_create_entry(data=opts)

    async def async_step_delestage(self, user_input=None):
        opts = self._opts()
        if user_input is None:
            return self._formulaire("delestage", schema_delestage(delestage_ha.section(opts)))
        if user_input["active"] and delestage_ha.watts(self.hass.states.get(user_input["compteur"])) is None:
            return self._formulaire("delestage", schema_delestage(user_input), {"compteur": "delestage_compteur"})
        opts[delestage_ha.CLE_OPTIONS] = dict(user_input)
        return self.async_create_entry(data=opts)
