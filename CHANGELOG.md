# Changelog

## 0.5.5 (beta)

- **Going from simulation to live control**: when your other heating system goes into simulation or stops, the “Live control” switch now becomes available by itself, within a minute. Before, it stayed greyed out until Home Assistant restarted, and a planned switchover could fail.
- Nothing else changes.

## 0.5.4 (beta)

- **Electric radiators, going back to simulation**: when you turn off “Live control”, Warm Spell turns your radiators off, then stops controlling them. Before, it kept them at the Eco temperature with no time limit, and turned off a radiator that your other heating system had turned on. A notification reminds you to start another heating system: otherwise, your home is no longer heated.
- **Electric radiators, “Main heating” off**: the radiators are now turned off, like a boiler. Before, they stayed at the Eco temperature.
- **Thermostats of the electric radiators**: in simulation, they refuse commands and only show the state of the relay. The radiator test still works, and turns a radiator back on afterward if your other heating system had turned it on.
- **Update**: if Warm Spell was still holding your radiators at Eco, it turns them off once and tells you.
- **Documentation**: the guides now say what Warm Spell does in simulation, what happens when you go back to simulation, and who can change the settings.
- Boiler and heat pump: nothing changes.

## 0.5.3 (beta)

- **Simulation**: while live control is off, turning off or deleting Warm Spell, or a failed start, no longer turns off the boiler or the electric radiators. They belong to your other heating system. In live control, or just after leaving it, they are still turned off for safety.
- **Load shedding, electric radiators**: in simulation, it no longer turns off a radiator that another heating system turned on.
- **Invalid configuration**: in simulation, the boiler relay is no longer turned off.
- **Switching to observation, or replacing a relay**: if the boiler or a radiator was on in live control, it is now turned off. Before, it stayed on with nothing controlling it.
- **Lost memory**: if the file holding what Warm Spell has learned is lost or unreadable while it was in live control, the boiler is turned off instead of staying on.
- **Languages**: the last words left in French are translated, such as “Garde-fou” and “Hors-gel”. The status of a room now has a clear name, such as “Temperature reached”, instead of a code. If one of your automations reads this status, its value is now in lowercase (`cible_atteinte`).
- The way the heating is controlled does not change.

## 0.5.2 (beta)

- **Setup, going back**: “Back to the previous screen” no longer loses what you entered. Your thermometers, TRVs, windows and shutters are still there when you return to a screen, and a field you emptied stays empty. With custom zones, the right zone is shown. Going back now also works in every language when a required field is empty.
- **Setup, thermometers**: a forecast from “Cool Spell” is no longer proposed as the thermometer of a room. A measured temperature always comes first.
- **Setup, boiler relay**: the list only shows real switches, without the settings of your devices. If only one name mentions the boiler, it is already selected.
- **TRV offset**: it is now recognized when Home Assistant is not in English.
- **Humidity**: a clear message explains what is missing when a room with a shower, or occupied at night, has no humidity sensor.
- The way the heating is controlled and your settings do not change.

## 0.5.1 (beta)

- **Simulation**: while live control is off, Warm Spell no longer sends any command to the relay or the TRVs. Before, it turned off a relay that another heating system had turned on, after 5 minutes. Now it only shows a notification. When you leave live control, it still turns the relay off, so that the boiler is not left on.
- **Permissions**: only a Home Assistant administrator can turn a feature on or off, or save the schedule for the first time (this creates the calendar). After that, everyone can edit the week.
- Italian and Spanish: a relay that is on is no longer called “closed”.

## 0.5.0 (beta)

- **Seven languages**: French, English, German, Dutch, Italian, Spanish and Polish, for the interface, the messages and the documentation. If Home Assistant is not in French, the calendar understands the modes in your language, for example “Z1 - Away”.
- The page in the sidebar is called **Warm Spell**. Its icon and its pages follow the season: heating, or protection from the heat. The season is automatic, or chosen in **Settings**. The way the heating is controlled does not change.
- Fewer pages: Gas, Batteries, Trials and Model open from **Monitoring**, Features and Help from **Settings**.
- **Ventilation**: in the protection season, the Home page tells you when to open the windows and when to close them. An evening forecast and notifications at the right moment are sent to your phone.
- **Prepare for heat waves**: the ventilation advice looks 7 days ahead. It tells you to open the windows on the nights before the heat arrives, if the house can hold on to the coolness. When this feature is off, the advice looks 48 hours ahead.
- **Notifications**: each one is off, standard or urgent, and you choose the hours when they are turned off.
- **Presence**: a shutter started by a scene, a group of groups or Home Assistant's “favorite position” button is no longer taken for someone operating it by hand. Neither is the end of a slow movement.
- **Clearer wording**: a relay is “on” or “off”, and each setting has a single name. The setting that decides when the sun protection starts is now called “Temperature limit”.
- Do not install “Cool Spell” as well as Warm Spell.

## 0.4.1 (beta)

- The shutter and ventilation integration, previously called “Protection thermique”, is now called [“Cool Spell (À la fraîche)”](https://github.com/bf5v448m2b-lang/a-la-fraiche-ha). Warm Spell uses this name in the reasons shown for the shutters.
- More complete documentation: heat pump, presence, 24-hour summary.
- The heating and your settings do not change.

## 0.4.0 (beta)

New type of heating: air-to-air heat pumps (mini-splits). It has been tested in simulation, never on a real unit: see [GUIDE_HEAT_PUMP.md](docs/en/GUIDE_HEAT_PUMP.md).

- Warm Spell turns on, sets and stops the units in each room, ahead of time as with the other types of heating.
- Units on the same outdoor unit all heat or all cool. Warm Spell stops them before changing the mode.
- You can still use the remote control: turning a unit off, its mode and its fan setting are kept, and so is the temperature, within 1 °C. Beyond that, the target temperature comes back after 3 minutes.
- Schedules and holiday mode left on in Onecta are reported. Window sensors, which are optional, stop the unit in their room.
- A unit turned off with the remote control starts again at the next Comfort period. Each unit also has its own switch, so that Warm Spell stops controlling it.
- A quiet fan at night, if you turn it on.
- Cooling is optional and off by default. It follows the same grid as the heating, and the controlled shutters close before it starts.

For all types of heating:

- **Temporary Comfort**: one switch per zone, for as long as you choose.
- **Presence**, optional: a shutter operated by hand or a sensor switches the zone to Comfort until 14:00, or until the evening. See [PRESENCE.md](docs/en/PRESENCE.md).
- **24-hour summary** on the Rooms page: typical difference and largest overshoot during Comfort.
- **Power limit**, optional, for electric radiators: the least useful ones wait when the house uses too much power. Tested in simulation only.

Sun protection with the shutters, when the period is “Automatic”:

- Each room is forecast over two days. Only the shutters that help close, including in spring and fall.
- The “Température d'activation” (activation temperature) setting is now the limit for each room. Before, during a hot period, all the shutters in the sun closed, whatever this setting was.
- As long as a room would need heating without the sun, the sun comes in, up to 25 °C. When a heat wave is forecast, the limit is lowered by one degree to keep the house cool.
- A room whose thermometer is not responding is protected too, using an estimated temperature.
- Forecasts without cloud cover, such as those from Météo-France, are taken into account using the forecast weather conditions.
- “Current period” shows the room concerned and the forecast temperature.
- The sun protection never counts on open windows. The heat loss learned in summer, with the windows open, is no longer used for the forecast: the values from winter replace it.
- Warm Spell leaves sun protection to the “Cool Spell” integration for the shutters that Cool Spell controls.

“Always hot”, “Always cold”, the morning opening, the evening closing, Away mode and the linked shutters do not change. Your settings are kept.

Fix: the evening summary about the boiler is no longer sent to homes without a monitored boiler, such as those with electric radiators.

## 0.3.1 (beta)

- The integration is now called **Redoux** (“Warm Spell” in English), with a new logo.
- Nothing else changes: your settings, what the integration has learned and your automations stay in place.

## 0.3.0 (beta)

First public version.

- Hot-water heating (underfloor heating or radiators) and electric radiators.
- Heating starts ahead of time, based on what the integration has learned about each room.
- You set the week in a grid, and vacations and public holidays in a calendar.
- Optional features: shutters, gas, batteries and signal, humidity, heating trials while you are away.
- The integration simulates for 3 days before it can control your heating.

Beta version: it has not yet been through a full winter in live control. Review its decisions before you trust it with your heating.
