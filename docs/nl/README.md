# Dooi (Redoux) voor Home Assistant: slimme verwarming per kamer (zoneregeling), en rolluiken tegen de hitte

[English](../../README.md) · [Français](../../README.fr.md) · [Deutsch](../de/README.md) · **Nederlands** · [Italiano](../it/README.md) · [Español](../es/README.md) · [Polski](../pl/README.md)

<img src="../../custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Een huis: aan de zomerkant een rolluik dicht tegen de zon, aan de winterkant smeltende sneeuw en een verlicht raam">

**In de winter op tijd de juiste temperatuur, in de zomer een huis dat niet te warm wordt.**

Bij dooi stijgt de temperatuur midden in de winter. Bij jou thuis gebeurt dat precies op de tijd die jij kiest.

Jij zegt wanneer je het warm wilt hebben. Dooi leert hoe elke kamer opwarmt en afkoelt, volgt het weer en zet de verwarming precies op tijd aan. Dooi verwarmt niet eerder dan nodig: goed voor de planeet en voor je rekening.

- **Vooruitkijken.** De verwarming start eerder als het erg koud is, en later als de zon gaat helpen. Ze stopt al voor het einde als de opgeslagen warmte genoeg is.
- **Leren.** Voor elke kamer meet de integratie hoe snel het warmer wordt, hoe snel de verwarming reageert, hoeveel warmte er bij welke buitentemperatuur verloren gaat en hoeveel zon er binnenkomt. Ze begint met gemiddelde waarden en wordt met de weken nauwkeuriger.
- **Agenda.** De week van elke zone (Comfort of Eco) stel je in een weekrooster in. Uitzonderingen, zoals vakanties, zet je in een agenda van Home Assistant.
- **Rolluiken (optioneel).** De integratie leest hun stand om te weten hoeveel zon er binnenkomt. Ze kan ze ook aansturen: 's ochtends open, 's avonds dicht. Dreigt een kamer te warm te worden, dan sluit ze de rolluiken voordat de zon komt en opent ze die weer als de zon weg is.
- **Bewaking.** Als er verwarmd wordt, moet de temperatuur stijgen. Gebeurt dat niet, dan stopt Dooi de verwarming en krijg je bericht.

In het begin wordt er niets aangestuurd: de integratie kijkt mee en noteert wat ze zou hebben gedaan. “Echt aansturen” zet je later aan, als je tevreden bent met haar beslissingen.

**Nieuw in 0.5.0**

- **Zeven talen**: Frans, Engels, Duits, Nederlands, Italiaans, Spaans en Pools.
- **Luchten.** In de zomer lees je 's avonds in een voorspelling wanneer je de ramen kunt openen en wanneer je ze weer sluit.
- **Pagina's per seizoen**: in de winter de verwarming, in de zomer de bescherming tegen de hitte.

**Bètaversie.** Bekijk de beslissingen eerst in de simulatie, voordat je Dooi je verwarming laat regelen.

![In zeven stappen van de apparaten naar echt aansturen](../images/nl/parcours.svg)

## Welke handleiding heb je nodig

Je hebt Home Assistant 2026.12 of nieuwer nodig, een Zigbee-stick en een thermometer per kamer. Je installeert de integratie via de Marketplace van Home Assistant en stelt alles in op het scherm. Je hoeft geen bestanden te bewerken.

| Je verwarming | Handleiding |
|---|---|
| Vloerverwarming of radiatoren met water, met cv-ketel | [GUIDE_WATER.md](GUIDE_WATER.md) |
| Elektrische radiatoren | [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) |
| Lucht-luchtwarmtepomp (splitunits), alleen getest in simulatie | [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md) |

Daarna: [DAILY_USE.md](DAILY_USE.md) voor dagelijks gebruik, [SHUTTERS.md](SHUTTERS.md) voor de rolluiken, [PRESENCE.md](PRESENCE.md) voor aanwezigheid en vermogensbegrenzing, [WATER_HARDWARE.md](WATER_HARDWARE.md) voor meer over de apparaten bij verwarming met water, [HOW_IT_WORKS.md](HOW_IT_WORKS.md) en [WHY.md](WHY.md) om te begrijpen hoe het werkt.

## Installeren

[![Deze repository openen in de Marketplace van je Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. Voeg bij **Instellingen, Marketplace** de repository toe via een link: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Installeer “Warm Spell (Redoux)” en herstart als Home Assistant erom vraagt.
3. Voeg de integratie toe bij **Instellingen, Apparaten & diensten**.

## Veiligheid

De integratie stuurt je verwarming aan. Een computer kan vastlopen, een relais kan blijven plakken, een radioverbinding kan wegvallen: de beveiligingen van je installatie moeten blijven zitten en ook zonder Home Assistant werken.

Lees vóór “Echt aansturen” het deel “Veiligheid” van je handleiding en doe de tests: [verwarming met water](GUIDE_WATER.md#veiligheid), [elektrische radiatoren](GUIDE_ELECTRIC.md#veiligheid) of [warmtepomp](GUIDE_HEAT_PUMP.md#veiligheid). Je installeert en gebruikt deze integratie op eigen verantwoordelijkheid, zonder garantie.

## Hulp van Claude (optioneel)

Met een Claude-account kun je hulp bij problemen en een controle van 30 dagen toevoegen. Claude leest alleen mee: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](../DIAGNOSTIC_1ER_MOIS.md) (in het Frans). Voor de verwarming zelf heb je nooit een Claude-account nodig.

## Veelgestelde vragen

**Hoe heb ik het op tijd warm zonder te vroeg te verwarmen?**
Dooi meet hoe snel elke kamer opwarmt, leest de weersverwachting en berekent de starttijd. Je stelt alleen in hoe laat je het warm wilt hebben.

**Wat is het verschil met een klokthermostaat?**
Een klokthermostaat start op een vaste tijd. Dooi start eerder als het erg koud is, later als de zon gaat helpen, en stopt voor het einde als de opgeslagen warmte genoeg is.

**Met welke verwarming werkt het?**
Vloerverwarming, radiatoren met water, elektrische radiatoren en een lucht-luchtwarmtepomp.

**Kan ik het zonder risico uitproberen?**
Ja. In het begin kijkt Dooi mee en noteert wat het zou hebben gedaan. Er wordt niets aangestuurd voordat jij daar toestemming voor geeft.

**Heb ik een account of een onlinedienst nodig?**
Nee. Alles wordt bij jou thuis berekend, in Home Assistant.

## Repository

`custom_components/chauffage_predictif/`: de integratie. `suivi/` en `outils/`: de hulp van Claude en de hulpmiddelen. `tests/`, `tests_ha/`: de tests. `docs/`: de documentatie, waaronder [de werkwijze](../METHODE.md) (in het Frans).

## Licentie

[MIT](../../LICENSE): je mag het vrij gebruiken, aanpassen en delen.
