# Warm Spell (Redoux) for Home Assistant: smart predictive heating, room by room, and shutters that keep the heat out

**English** · [Français](README.fr.md) · [Deutsch](docs/de/README.md) · [Nederlands](docs/nl/README.md) · [Italiano](docs/it/README.md) · [Español](docs/es/README.md) · [Polski](docs/pl/README.md)

<img src="custom_components/chauffage_predictif/brand/icon.png" width="160" alt="A house: a closed shutter in the sun on the summer side, melting snow and a lit window on the winter side">

**The right temperature at the right time in winter, a house protected from overheating in summer.**

A warm spell is when the temperature climbs back up in the middle of winter. In your home, it arrives right on time.

You say when you want to be warm. Warm Spell learns how each room heats up and cools down, follows the weather, then turns the heating on at just the right time. It avoids heating earlier than needed, for the planet as much as for your bill.

- **Anticipation.** Heating starts earlier in very cold weather and later when the sun will help. It stops before the end when the heat already stored is enough.
- **Learning.** For each room, the integration measures how fast it warms up, how long the heating takes to respond, how much heat is lost depending on the outdoor temperature, and how much sun comes in. It starts from average values, then refines them over the weeks.
- **Calendar.** You set each zone's week (Comfort or Eco) in a schedule grid, and exceptions, such as vacations, in a Home Assistant calendar.
- **Shutters (optional).** The integration reads their position to know how much sun comes in. It can also control them: open them in the morning, close them in the evening. When a room would get too hot, it closes that room's shutters before the sun arrives, then reopens them once it has passed.
- **Monitoring.** Every heating run must raise the temperature. If one does not, Warm Spell stops the heating and alerts you.

At first, nothing is controlled: the integration observes and records what it would have done. You turn on live control later, when its decisions look right to you.

**New in 0.5.0**

- **Seven languages**: French, English, German, Dutch, Italian, Spanish and Polish.
- **Ventilation.** In summer, an evening forecast tells you when to open the windows and when to close them.
- **Pages that follow the season**: heating in winter, protection from the heat in summer.

**Beta version.** Review its decisions in simulation before you trust it with your heating.

![From hardware to live control, in seven steps](docs/images/en/parcours.svg)

## Which guide to read

You need Home Assistant 2026.12 or newer, a Zigbee dongle and one thermometer per room. You install the integration from the Home Assistant Marketplace and set it up on screen, with no files to edit.

| Your heating | Guide |
|---|---|
| Underfloor heating or hot-water radiators, with a boiler | [GUIDE_WATER.md](docs/en/GUIDE_WATER.md) |
| Electric radiators | [GUIDE_ELECTRIC.md](docs/en/GUIDE_ELECTRIC.md) |
| Air-to-air heat pump (mini-splits), tested in simulation only | [GUIDE_HEAT_PUMP.md](docs/en/GUIDE_HEAT_PUMP.md) |

Next: [DAILY_USE.md](docs/en/DAILY_USE.md) for everyday use, [SHUTTERS.md](docs/en/SHUTTERS.md) for shutters, [PRESENCE.md](docs/en/PRESENCE.md) for presence and the power limit, [WATER_HARDWARE.md](docs/en/WATER_HARDWARE.md) for details on hot-water heating hardware, [HOW_IT_WORKS.md](docs/en/HOW_IT_WORKS.md) and [WHY.md](docs/en/WHY.md) to understand how it works and why.

## Install

[![Open this repository in the Marketplace of your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. In **Settings, Marketplace**, add the repository from a link: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Install “Warm Spell (Redoux)”, then restart if Home Assistant asks you to.
3. Add it in **Settings, Devices & services**.

## Safety

The integration controls your heating. A computer can crash, a relay can get stuck, a radio link can drop: the safety devices of your heating system must stay in place and work without Home Assistant.

Before live control, read the “Safety” section of your guide and run the tests: [hot-water heating](docs/en/GUIDE_WATER.md#safety), [electric radiators](docs/en/GUIDE_ELECTRIC.md#safety) or [heat pump](docs/en/GUIDE_HEAT_PUMP.md#safety). You install and use this integration at your own risk, with no warranty.

## Help from Claude (optional)

With a Claude account, you can add troubleshooting help and 30 days of monitoring, both read-only: [VOLET_CLAUDE.md](docs/VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](docs/DIAGNOSTIC_1ER_MOIS.md) (in French). The heating never needs a Claude account.

## Frequently asked questions

**How can I be warm at the right time without heating too early?**
Warm Spell measures how fast each room warms up, reads the weather forecast and calculates when to start. All you set is the time you want to be warm.

**How is this different from a programmable thermostat?**
A programmable thermostat starts at a fixed time. Warm Spell starts earlier in very cold weather, later when the sun will help, and stops before the end if the stored heat is enough.

**Which types of heating does it work with?**
Underfloor heating, hot-water radiators, electric radiators and air-to-air heat pumps.

**Can I try it without any risk?**
Yes. At first, Warm Spell observes and records what it would have done. Nothing is controlled until you say so.

**Do I need an account or an online service?**
No. Everything is calculated in your home, in Home Assistant.

## Repository

`custom_components/chauffage_predictif/`: the integration. `suivi/` and `outils/`: the help from Claude and the tools. `tests/`, `tests_ha/`: the tests. `docs/`: the documentation, including [how we work](docs/METHODE.md) (in French).

## License

[MIT](LICENSE): free to use, modify and share.
