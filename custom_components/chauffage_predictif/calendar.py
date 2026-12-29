"""Calendrier « Consommation de gaz » (seulement avec l'option gaz) : un événement « journée entière » par jour relevé.

Lecture seule : aucune création ni modification d'événement. Les dates sont celles de GRDF (journée gazière de 6 h au
lendemain 6 h) : la consommation n'est jamais placée au jour de réception du relevé (2 à 3 jours plus tard)."""
from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import callback

from . import conso_gaz, descriptions
from .entite import EntiteChauffage, appareil_principal, diffuseur_de, nettoyer_registre

SUFFIXE = "gaz_consommation"


def _nombre(valeur, decimales):
    return ("%.*f" % (decimales, valeur)).replace(".", ",")


def titre_jour(kwh, prix):
    """« 12,3 kWh · 1,30 € » ; sans le prix : « 12,3 kWh »."""
    texte = "%s kWh" % _nombre(kwh, 1)
    if prix is not None:
        texte += " · %s €" % _nombre(kwh * prix, 2)
    return texte


def description_jour(jour):
    return "Gaz consommé du %s à 6 h au lendemain à 6 h. Prix hors abonnement." % _date_longue(jour)


def _date_longue(jour):
    return "%d %s %d" % (jour.day, conso_gaz.MOIS[jour.month - 1], jour.year)


def evenements(releves, prix, debut=None, fin=None):
    """Événements « journée entière » des relevés, du plus ancien au plus récent. `debut` et `fin` (dates, `fin` exclue)
    limitent la période demandée."""
    prix = conso_gaz.prix_valide(prix)
    sortie = []
    for jour, kwh in conso_gaz.jours_releves(releves):
        suivant = jour + timedelta(days=1)
        if (debut is not None and suivant <= debut) or (fin is not None and jour >= fin):
            continue
        sortie.append(CalendarEvent(start=jour, end=suivant, summary=titre_jour(kwh, prix), description=description_jour(jour)))
    return sortie


def _en_date(valeur):
    return valeur.date() if isinstance(valeur, datetime) else valeur


class CalendrierGaz(EntiteChauffage, CalendarEntity):
    """Un événement par jour relevé par GRDF ; mis à jour avec le moteur."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "calendar", SUFFIXE, SUFFIXE, appareil_principal(entry), None, "mdi:gas-burner")
        self._derniere = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        diffuseur_de(self.hass, self.moteur).ajouter(self)

    async def async_will_remove_from_hass(self):
        diffuseur_de(self.hass, self.moteur).retirer(self)
        await super().async_will_remove_from_hass()

    def _releves(self):
        return descriptions.releves_gaz(self.moteur)

    def _prix(self):
        return descriptions.prix_gaz(self.moteur)

    def rafraichir(self):
        courant = (self._releves(), self._prix())
        if courant != self._derniere:
            self._derniere = courant
            self.async_write_ha_state()

    @property
    def event(self):
        """Dernier jour relevé (affiché comme événement courant ou à venir)."""
        liste = evenements(self._releves(), self._prix())
        return self._traduits(liste[-1:])[0] if liste else None

    def _traduits(self, liste):
        """Titres et descriptions dans la langue de Home Assistant."""
        for e in liste if self.traduire.actif else []:
            e.summary, e.description = self.traduire(e.summary), self.traduire(e.description)
        return liste

    async def async_get_events(self, hass, start_date, end_date):
        return self._traduits(evenements(self._releves(), self._prix(), _en_date(start_date), _en_date(end_date)))


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    voulus = set()
    if descriptions.option_active(descriptions.OPTION_GAZ, entry.options):
        entite = CalendrierGaz(entry, moteur)
        voulus.add(entite._attr_unique_id)
        async_add_entities([entite])
    nettoyer_registre(hass, entry, "calendar", voulus)
