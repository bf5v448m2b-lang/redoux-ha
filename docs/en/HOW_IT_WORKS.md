# How decisions are made

This page is for the curious. There is nothing to set here.

The integration decides when to turn the heating on so that each room reaches the requested temperature at the requested time, using as little energy as possible. Everything that depends on the house comes from the configuration you entered in the setup wizard. An invalid entry is refused with a clear message, or reported in the Home Assistant alerts.

> **Hot-water heating**
>
> The integration controls one relay for the boiler, and radiator thermostats (TRVs) used as valves. Gas, the boiler and TRVs only concern this type of heating.

> **Electric radiators**
>
> The integration controls one relay per radiator. There is no boiler and no TRV. It creates one thermostat per relay: a high target temperature turns it on, a low one turns it off. With a target temperature in between, the relay follows the room thermometer. Without a measurement, it stays off. These thermostats only obey while **Live control** and **Main heating** are on, and during the radiator test. Otherwise, they refuse commands and show the state of the relay.

> **Air-to-air heat pump**
>
> The calculation decides when to heat each room and to what temperature, then turns this into commands for the units, which adjust their own power. Units on the same outdoor unit are all heating or all cooling. The remote control keeps priority ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Tested in simulation only.

## The four roles

| Role | What it does |
|---|---|
| Calendar | Reads the grid and the exceptions, publishes the schedule for the next 48 hours for each zone |
| Data collection | Gathers the forecasts, the sun and the humidity every 5 minutes |
| Learning | Adjusts the thermal model of each room |
| Main control | Decides on each pass: start, stop, preheat |

A safeguard sends alerts but controls nothing. The calculations run one at a time, in a fixed order, and never block Home Assistant.

## The type of heating

The setup wizard asks for the type of heating. Your choice sets the starting values, not the logic. The model replaces them with measurements from the very first heating runs.

- **Underfloor heating**: very slow to react. It warms the room by 0.3 to 0.5 °C per hour, and the floor slab keeps giving off heat after the heating stops. Preheating takes hours.
- **Radiators**: quick to respond, with a delay of a few minutes to an hour, warming the room by 1 to 2 °C per hour. Electric radiators are treated like other radiators.

![Underfloor heating takes several hours to respond, a radiator less than an hour](../../custom_components/chauffage_predictif/schemas/en/emetteurs.svg)

## Target temperatures and calendar

You set the usual week in the grid on the **Schedule** page. The integration writes it to its own local calendar, created the first time you save. The calendar that holds your exceptions is read, never written to.

Each zone follows the grid and the exceptions, read together. Comfort wins over Eco. Away and Frost protection go on top. Between the two, the lower target temperature wins. Events that are not recognized are ignored. If a calendar cannot be read, the previous schedule is kept for up to 24 hours. If only one of the two responds, the integration keeps reading it and an alert tells you so.

A moment with no target temperature at all, for example because the grid was never saved, gives Frost protection and an alert.

![The grid, the calendar of exceptions and the result](../../custom_components/chauffage_predictif/schemas/en/semaine.svg)

## Preheating

To reach the Comfort temperature on time, the integration calculates:

    duration = difference / (warm-up rate + expected sun) + response delay

It looks for the shortest duration that gets there on time. It never starts late, and never earlier than needed. Once started, a heating run lasts at least as long as the learned delay: its first hour has no visible effect yet.

Preheating aims for the target temperature minus a tolerance of 0.5 °C by default. A wider tolerance saves energy, but Comfort starts out a little cooler. You set it in the advanced settings of **Configure**.

Heating stops before the end of Comfort, by a lead time equal to the learned delay: the stored heat holds the target temperature until the end. Nothing is heated for the next period.

![Heating starts before the Comfort time and stops before the end](../../custom_components/chauffage_predictif/schemas/en/prechauffe.svg)

## The sun

For each room, the integration estimates the sun expected over 24 hours. It uses the forecasts, the clouds, the windows and the position of the shutters. Expected sun shortens the warm-up, so heating starts later. If the sun alone will bring the room to its target temperature within half an hour, nothing turns on. The wait is limited: if the room does not warm up as expected, heating starts.

## Small rooms and open rooms

A room that is open to another one accepts a larger difference as long as the other room is at the right temperature. The relay only turns on if at least one room is calling for heat.

> **Hot-water heating**
>
> With the “Small room: never turn the boiler on just for this room” option, a kitchen, for example, is heated at the same time as another room, or just before that room's calculated start.

## Learning

Learning adjusts settings for each room, never the code. It measures the heat loss, the heat produced inside, the solar gain through the glass, the warm-up rate and the response delay.

- It forgets slowly: a measurement counts half as much after about a month.
- It leaves out misleading measurements: open window, leftover heat, small difference between indoors and outdoors, humidity rising fast, jump after a battery change.
- It uses the thermal response from the very first measurement, blended with the starting values.
- It never guesses: an unknown shutter position is left out.

For a breakdown or a manual test, the **Ignore thermal measurements** switch pauses the learning. An alert reminds you to resume it at the right time.

![Learning is paused during a breakdown or a manual test](../../custom_components/chauffage_predictif/schemas/en/pause_apprentissage.svg)

### The two-tank model

Each room also has a detailed model that separates the air, which reacts quickly, from the heat source (the floor or the radiator), which reacts slowly. It simulates hundreds of combinations of power, time constant and delay. It scores each one on how well it predicts the next temperature.

It takes over from the simple model only if:

- 7 learning days have passed (can be set from 1 to 60);
- over the last three arrivals, its median error is at most 45 minutes (20 for radiators) and lower than that of the simple model.

It hands control back if it gets worse, and a notification tells you in both cases. It only decides the start time, within 2 hours of the simple model (1 hour for radiators). Stopping and safety remain with the simple model.

> **Hot-water heating**
>
> If the TRVs have a local temperature offset setting, the integration can learn this offset. After each Comfort period, it compares the temperature read by the TRV with the one from the thermometer. The conditions are strict: room heated on 2 of the last 3 days, recent measurements, room close to its target temperature, windows closed. From 3 measurements on, the learned offset replaces the fixed one. In observation mode and in simulation, nothing is sent: the **Rooms** page shows the value.

## Starting values

The numeric settings get a recommended value when they are created. Examples: minimum cycle duration 15 minutes, time to wait for the sun 45 minutes, heating trial budget 6 hours. You can still choose a lower value, but the **Home** page and an alert tell you about it, without blocking anything.

## Safety features

- **Heating run with no effect**: if a zone heats for a long time without getting warmer, a fault is counted. After three faults, the heating is locked and a notification tells you. A sufficient rise in temperature clears the faults.
- **Thermometer not responding**: with no reading for 120 minutes, it is treated as not responding. A faulty outdoor thermometer is replaced by the weather service.
- **Another heating system**: if it is really in control, observation and simulation are still possible, but live control is refused. If it comes back during live control, live control is turned off and an alert explains why.
- **Integration stopped**: if it is turned off, deleted or unable to start while in live control, it turns the relays off and tells you. Simply reloading it turns nothing off. In simulation, it turns nothing off: the relays belong to your other heating system.
- **Radio commands**: spaced out to go easy on the Zigbee network, except for turning a relay off, which is always immediate.
- **Steps to live control**: live control is only possible once the list is complete. The test and the 3 days of simulation are tracked automatically. You check the rest yourself.

![After several heating runs with no effect, the heating locks until you press Reset](../../custom_components/chauffage_predictif/schemas/en/chauffe_sans_effet.svg)

> **Hot-water heating**
>
> The relay never turns on unless a TRV has confirmed that it is open. The integration reads the actual state of the TRV: the target temperature it shows is not enough. When heating stops, the relay turns off first, then the TRVs close, so that the circulation pump does not run against closed valves. In live control, a relay turned on by hand while no room is calling for heat is turned off after 5 minutes; in simulation, you are only notified. When you leave live control, the relay is turned off. If the boiler runs on its own, each TRV is sent the Eco temperature once. With the fail-safe (optional), the relay turns off by itself if Home Assistant stops.

> **Air-to-air heat pump**
>
> Below 8 °C in a room, a controlled unit starts heating again. The number of commands per day is limited. If Home Assistant stops, each unit keeps its last setting.

> **Electric radiators**
>
> At startup, nothing is controlled: the target temperature is aligned with the actual state of the relay. If the integration is turned off during live control, the relays that are on are turned off. When you turn off **Live control** or **Main heating**, the relays are turned off, then no longer controlled: another heating system can use them.

## Optional features

You turn each one on from the **Features** page. Turning a feature off only removes its option: the learned data, the readings and the history are kept.

- **Presence**: someone at home switches their zone to Comfort until 14:00, or until the evening ([PRESENCE.md](PRESENCE.md)). **Temporary Comfort** does the same on request.
- **Power limit** (electric radiators): when the house uses too much power, the least cold rooms wait.
- **Cooling** (heat pump): follows the same grid. In summer, Comfort means cool.
- **Humidity**: detects cooking, showers, open windows and occupancy, to leave out some measurements and avoid heating for nothing.
- **Shutters**: read to work out the sun, controlled if you ask for it ([SHUTTERS.md](SHUTTERS.md)).
- **Batteries and signal**: tracks the voltage, recognizes the type of battery, learns how long it really lasts and warns you before it runs out. It also records the quality of each device's Zigbee signal. RSSI: good at −65 dBm or higher, fair at −75, weak at −85. Without RSSI, LQI: good at 150 or higher, fair at 100, weak at 50.
- **Heating trials while you are away**: short trials at Comfort or Eco, at times when the calendar has the zone on Away, on Frost protection or with no event. Never during a scheduled Comfort or Eco period. At most 6 hours per trial and 2 trials per zone per day, within a limited number of hours.

> **Hot-water heating**
>
> **Gas**: reads the gas usage sensor to calculate the cost. The gas day starts at the time of the supplier's reading. A base amount for hot water is subtracted to isolate the heating.

![While you are away, short Comfort or Eco trials within a limited number of hours](../../custom_components/chauffage_predictif/schemas/en/essais_absence.svg)
