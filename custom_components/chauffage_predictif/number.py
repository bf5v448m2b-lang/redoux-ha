"""Nombres : consignes et réglages (valeur gardée dans la mémoire du moteur ; à la première création, la valeur de départ
conseillée de `reglages_conseilles`, ou le minimum si aucune n'est définie ; un réglage existant n'est jamais modifié)."""
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode

from . import descriptions, reglages, reglages_conseilles, reparations, volets_pur
from . import reglages_pur as rp
from .entite import EntiteChauffage, EntiteReglage, appareil_principal, nettoyer_registre
from .entites_volets import EntiteReglageVolets, reglages_volets_voulus


class NombreChauffage(EntiteReglage, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, moteur, ligne):
        suffixe, nom, minimum, maximum, pas, unite, icone, categorie = ligne
        self.suffixe_reglage = suffixe
        super().__init__(entry, moteur, "number", suffixe, nom, appareil_principal(entry), categorie, icone)
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = pas
        self._attr_native_unit_of_measurement = unite
        if unite == "°C":
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        # Première création : la valeur de départ conseillée (le minimum si aucune n'est définie). Un réglage existant
        # (valeur déjà présente dans la mémoire) n'est jamais modifié.
        if self.moteur.valeur(self.nom_reglage) is None:
            depart = reglages_conseilles.valeur_depart(self.suffixe_reglage, self._attr_native_min_value)
            self.moteur.ecrire_reglage(self.nom_reglage, str(depart))

    @property
    def native_value(self):
        try:
            return float(self.moteur.valeur(self.nom_reglage))
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value):
        self.moteur.ecrire_reglage(self.nom_reglage, str(float(value)))
        self.async_write_ha_state()
        # La réparation « réglage plus bas que conseillé » suit la valeur : créée ou effacée sans attendre le contrôle périodique.
        reparations.async_controler_reglages(self.hass, self.entry)


class NombrePrixKwh(EntiteChauffage, NumberEntity):
    """Prix du kWh de gaz (option `gaz.prix_kwh` de l'entrée ; la modification recharge l'entrée une fois)."""
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = rp.PRIX_MIN
    _attr_native_max_value = rp.PRIX_MAX
    _attr_native_step = 0.001
    _attr_native_unit_of_measurement = "€/kWh"

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "number", "prix_kwh", "prix_kwh", appareil_principal(entry), descriptions.CONFIG,
                         "mdi:currency-eur")

    @property
    def native_value(self):
        try:
            return float(((self.entry.options.get("options") or {}).get("gaz") or {}).get("prix_kwh"))
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value):
        await reglages.changer_prix(self.hass, self.entry, value)


# Réglages numériques des volets : clé, minimum, maximum, pas, unité, icône.
NOMBRES_VOLETS = (("soir_avant_min", -120, 180, 5, "min", "mdi:window-shutter-alert"),
                  ("plafond_chaud", 16, 30, 0.5, "°C", "mdi:thermometer-alert"))


class NombreVolets(EntiteReglageVolets, NumberEntity):
    """Fermeture du soir (minutes avant le coucher du soleil) et plafond de période chaude."""
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, moteur, cle, minimum, maximum, pas, unite, icone):
        super().__init__(entry, moteur, "number", cle, icone)
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = pas
        self._attr_native_unit_of_measurement = unite
        if unite == "°C":
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def native_min_value(self):
        """Température d'activation : le minimum suit la consigne Confort + 2 °C (une valeur plus basse est refusée par HA)."""
        if self._cle == "plafond_chaud":
            minimum = self.moteur.volets.plafond_minimum()
            if minimum is not None:
                return max(self._attr_native_min_value, minimum)
        return self._attr_native_min_value

    @property
    def native_value(self):
        return float(self._valeur())

    async def async_set_native_value(self, value):
        await self.moteur.volets.async_regler_valeur(self._cle, float(value))
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = []
    for ligne in descriptions.NOMBRES:
        option = descriptions.OPTION_DU_NOMBRE.get(ligne[0])
        if descriptions.option_active(option, entry.options):
            entites.append(NombreChauffage(entry, moteur, ligne))
    # Le prix n'a de sens que si le gaz est suivi (compteur choisi) : sinon la fiche signalerait un capteur manquant.
    if ((entry.options.get("options") or {}).get("gaz") or {}).get("gazpar"):
        entites.append(NombrePrixKwh(entry, moteur))
    if reglages_volets_voulus(entry, moteur):
        entites.extend([NombreVolets(entry, moteur, *ligne) for ligne in NOMBRES_VOLETS])
    async_add_entities(entites)
    nettoyer_registre(hass, entry, "number", set(e._attr_unique_id for e in entites))
