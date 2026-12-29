# Hardware for hot-water heating

No brand is required: what matters is what the devices can do. For electric radiators, see [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## What you need

Home Assistant 2026.12 or newer, with a Zigbee gateway: **ZHA** or **Zigbee2MQTT**. The devices must already be added and assigned to their area.

### For everyone

- **Home Assistant** with a Zigbee dongle (for example SONOFF ZBDongle-E).
- **One thermometer per room**, about 1.5 m above the floor, away from direct sun, windows and the heating.
- **Batteries**: where possible, choose devices that use AA or AAA batteries.
- Examples with AAA batteries: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- You can put rechargeable NiMH batteries in them. Coin cells (CR2032, CR2450, CR2477) cannot be recharged. With rechargeable batteries, some devices report a low battery too early: the Battery monitoring option takes this into account.

### Hot-water heating

- **One Zigbee thermostat (TRV) per hot-water radiator or per underfloor heating loop.**
- **One relay for the boiler**, connected in place of the room thermostat.
- Underfloor heating: a limit on the temperature of the water sent to the floor (about 35 °C) and an underfloor heating safety thermostat.
- Example of a TRV: SONOFF TRVZB (3 AA batteries).
- If your boiler's thermostat input needs a dry contact (no voltage, the most common case): SONOFF MINI-ZBD (dry contact, 12 to 48 V, 1 A).
- If the input is 230 V: SONOFF ZBMINIR2 (10 A, with neutral).
- The boiler's manual says which one it is. If in doubt, ask a heating professional: a 230 V relay on a low-voltage input destroys the boiler's circuit board.

### Gas tracking

- **A Gazpar smart gas meter**, from GRDF.
- **The “GrDF Gazpar” integration**, available from the Home Assistant Marketplace, with your GRDF account.
- Readings arrive 2 to 3 days after the gas was used, so the latest days appear later.
- Enter the price per kWh in Configure, Options and notifications. The amounts do not include the fixed monthly charge.
- The heating works just the same without it.

## Other items

- **Thermometer**: at least one reading every 15 minutes, accurate to 0.1 °C or better. A presence sensor is a poor choice: its readings are far apart and its battery runs out quickly.
- **Weather**: an integration that provides hourly forecasts, for example Météo-France. Without an outdoor thermometer, the outdoor temperature comes from it.
- **Outdoor thermometer** (optional): the most useful addition. Put it in the shade, not against metal, not in a closed bag and not behind a roller shutter. A closed shutter blocks the radio signal: if the signal gets weaker at night, the shutter is the cause, not the cold. A badly placed thermometer is worse than no thermometer.
- **Rechargeable batteries**: battery monitoring learns how long they really last. It recognizes a rechargeable battery by its voltage.
- **Relay with an internal timer** (optional, ZHA): the relay turns off by itself if Home Assistant stops. It needs recent firmware. A relay that is too old does not accept the timer: an alert tells you so and offers to turn the timer off. Zigbee2MQTT cannot control this timer.

## Pitfalls

- **TRVs that close by themselves.** A TRV mounted next to a hot radiator may think the room has reached its temperature. A temperature offset set in the TRV (for example −6 °C) corrects this error. The TRV test checks that it opens in less than 3 minutes. Then watch it for 30 minutes: the TRV must not close by itself when the radiator is hot.
- **Negative offset and cold house.** With −6 °C, a TRV that measures 11 °C thinks it is at 5 °C: the closing target of 5 °C no longer closes it. In a house left on Away, at around 11 to 12 °C, the rooms can no longer be controlled one by one. Keep a higher Away temperature or a smaller offset, and run the test in a heated house.
- **TRVs fully open or fully closed.** The setup wizard suggests an opening temperature of 30 °C and a closing temperature of 5 °C. The temperature measured by a TRV is ignored: the hot pipe makes it wrong.
- **Underfloor heating: limited water temperature.** Limit the water sent to the floor to about 35 °C, on the boiler or with a mixing valve. Otherwise, the floor slab can be damaged. Do not turn on live control before this is done. Keep an underfloor heating safety thermostat wired in series with the relay: the relay does not replace it. A new floor must first dry out with the boiler alone, without live control, following the manufacturer's instructions.
- **Radiators.** No special water temperature setting is needed.
- **Boiler relay.** It replaces the room thermostat. The boiler's internal safety devices stay in place and must work without Home Assistant. After a power outage, check that the relay has stayed off.
- **Circulation pump.** It wears out if it runs while all the valves are closed. Plan for a bypass valve or a radiator without a TRV.
- **Zigbee network.** Add at least one mains-powered device that relays Zigbee, for example a smart plug. If the boiler relay is the only one, the sensors that go through it stop reporting when it breaks down. ZHA's signal indicators are off by default. Turning them on reloads ZHA (about 1 minute) and helps you place the devices.
- **Batteries.** A low battery makes a thermometer unreliable. Battery monitoring is recommended for the TRVs and the thermometers.

## TRVs that adjust their own valve, boiler that starts on its own

These are two choices in the setup wizard, both optional.

- **Target temperature TRVs.** The TRV adjusts its own valve. It must report whether it is heating. An external sensor is optional: if the TRV accepts one, the integration sends it the room temperature. Without one, the integration learns the difference between the TRV and the room and makes up for it. This is not recommended with underfloor heating: the floor slab is too slow for a TRV that adjusts its own valve.
- **Boiler that starts on its own.** The integration only controls the TRVs. Without a sensor that shows when the boiler is running, it does not know whether the boiler has heated: the learning can be wrong and the gas hours are estimated. A sensor you already have in Home Assistant solves this. The boiler may pump against closed TRVs: plan for a bypass valve.
