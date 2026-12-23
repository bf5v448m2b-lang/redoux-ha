"""Entités de réglage des volets (heures d'ouverture, minutes avant le coucher, période, plafond de période chaude).

Elles existent seulement si la lecture des volets est active et qu'au moins un volet est déclaré. Leur valeur est celle de
`options["volets_pilotage"]` (la même source que l'écran de Configurer) ; une écriture n'recharge pas l'intégration et
déclenche un passage du pilotage (voir `PilotageVolets.async_regler_valeur`)."""
from homeassistant.core import callback

from . import descriptions, fonctions
from .entite import EntiteChauffage, appareil_principal


def reglages_volets_voulus(entry, moteur):
    """Vrai si les entités de réglage des volets doivent exister pour cette entrée."""
    return bool(descriptions.option_active(fonctions.VOLETS, entry.options) and moteur.volets.declares)


class EntiteReglageVolets(EntiteChauffage):
    """Socle : une entité par réglage, rafraîchie quand le pilotage des volets change."""

    def __init__(self, entry, moteur, plateforme, cle, icone):
        suffixe = "volets_" + cle
        super().__init__(entry, moteur, plateforme, suffixe, suffixe, appareil_principal(entry), None, icone)
        self._cle = cle
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        self.async_write_ha_state()

    def _valeur(self):
        return self.moteur.volets.valeur_reglage(self._cle)
