# Electric radiator guide

One relay per radiator, from buying the hardware to live control. Hot-water heating (underfloor heating, boiler): [GUIDE_WATER.md](GUIDE_WATER.md). Air-to-air heat pump: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. What you need

Home Assistant 2026.12 or newer, with your devices assigned to their areas.

![For everyone, a Zigbee dongle and one thermometer per room; for radiators, one Zigbee relay per radiator](../../custom_components/chauffage_predictif/schemas/en/prerequis_electrique.svg)

- A Zigbee dongle, for example SONOFF ZBDongle-E.
- One thermometer per room, about 1.5 m above the floor, away from direct sun, windows and the radiator. Choose AA or AAA batteries, which also come in rechargeable versions: SONOFF SNZB-02B or SNZB-02DR2 (AAA).
- One Zigbee relay per radiator, chosen for its power:

| Radiator | Relay |
|---|---|
| Up to 1500 W | SONOFF ZBMINIR2 (10 A, with neutral) |
| Up to 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Plugged into a socket | SONOFF S60ZBTPF smart plug (16 A, for French sockets) |

A radiator runs for hours without stopping, so leave some margin. A 2000 W model draws 8.7 A. Do not use a power strip or an extension cord.

### Safety

Warm Spell controls your heating. It does not replace the safety devices of your heating system: they must stay in place and work without Home Assistant (radiator overheat protection). A computer can crash, a relay can get stuck, a radio link can drop.

You install and use this integration at your own risk, with no warranty. If you have any doubts about your electrical system, ask an electrician.

- Set the thermostat of each radiator to a fixed temperature above your Comfort temperature: for example 23 °C. The relay controls the heating. If the relay gets stuck on, the radiator's own thermostat turns it off at 23 °C.
- The relay must be able to handle the radiator's current, with some margin: do not exceed 80% of the current rating marked on the relay. Current = power ÷ 230.
- When the power comes back, the relay must stay off. Set it that way in Home Assistant (power-on behavior: off).
- The 230 V wiring must comply with local electrical regulations (NF C 15-100 in France). Have an electrician do it if you are not qualified.

![The relay turns the radiator on or off; its thermostat, set to a fixed temperature, remains the safety device](../../custom_components/chauffage_predictif/schemas/en/securite_electrique.svg)

## 2. Install

In **Settings, Marketplace**, add the repository from a link: `https://github.com/bf5v448m2b-lang/redoux-ha`. The Marketplace may ask you to connect a GitHub account. Install “Warm Spell (Redoux)”, then restart Home Assistant if it asks you to.

## 3. Follow the setup wizard

**Settings, Devices & services, Add integration**, “Warm Spell (Redoux)”: 15 minutes. You can go back from any screen without losing what you entered.

![The thermometers report to the integration, which controls the radiator relays](../../custom_components/chauffage_predictif/schemas/en/principe_electrique.svg)

Some screens only explain: read them, then confirm. On these screens, you have a choice to make:

1. “Welcome”: leave **Start in observation mode (recommended)** checked.
2. “What you want”: electric radiators. For shutters: [SHUTTERS.md](SHUTTERS.md).
3. “Safety: read before continuing”: read it, then check the box.
4. “Weather”: choose the forecast source.
5. “Starting temperatures”: Comfort, Eco, Away, Frost protection.
6. “Rooms found”: uncheck the ones you want to add later.
7. “Room 1 of N”, then the next ones: name, thermometer, **Relays for this room's radiators**, windows.
8. “Your heating zones”: choose **One zone for all rooms** if the schedule is the same everywhere.
9. “Calendar for exceptions”: **Create a “Heating” calendar for your exceptions (recommended)**.
10. “Options”: keep the suggested choices. You can change everything later on the **Features** page.

You are done when **Warm Spell** appears in the sidebar.

## 4. Set the week

1. Open **Warm Spell** in the sidebar, then the **Schedule** page. A week is already suggested.
2. Tap the half-hours when you want to be warm, or swipe across them. Orange: Comfort. The rest: Eco.
3. Press **Save**. Until you do, the house stays on Frost protection. The first time, use a Home Assistant administrator account.

You are done when “Your progress”, on the **Home** page, no longer asks you to save the week.

## 5. Let it simulate for 3 days

The integration calculates everything, but turns nothing on or off. Your current heating keeps working.

On the integration's page, open **Configure**, then **Operating mode**, and check **Switch to simulation**.

![Step 2 of 3: simulate](../../custom_components/chauffage_predictif/schemas/en/trois_temps_simulation.svg)

“Your progress” shows the time left. In **Rooms**, “Why?” explains each decision. If one looks absurd, check the thermometer first.

## 6. Run the tests

1. Relay off: the radiator stays cold.
2. Relay on: the radiator gets warm within a few minutes.
3. Cut the power to the relay, then restore it: the relay must stay off.
4. After an hour of heating, touch the relay or its socket: they must be no more than lukewarm. If they are hot, turn everything off and use a more powerful relay.

You then run the radiator test from Configure, Radiator test. Check **I am near the radiators and can touch them**, choose the radiators, confirm. Each one must start heating in less than 3 minutes, then turn off.

![The radiator is turned on: the relay must respond in less than 3 minutes, then it is put back in its original state](../../custom_components/chauffage_predictif/schemas/en/essai_radiateurs.svg)

## 7. Switch to live control

Stop your old system first.

1. **Configure**, **Steps to live control**: the test and the 3 days are tracked automatically. Check the box for the relays only if they have been installed and tested.
2. **Settings** page: turn on **Live control**.

![Three conditions before live control](../../custom_components/chauffage_predictif/schemas/en/mise_en_service_electrique.svg)

You are done when “Your progress” shows “Step 3 of 3: live control”. To go back, turn off **Live control**. Warm Spell then turns your radiators off and sends nothing more: start your old heating system again, or the house is no longer heated.

## 8. If something goes wrong

| What you see | Likely cause | What to do |
|---|---|---|
| “No temperature measurement” | Low thermometer battery | Change the battery. |
| Zone on Frost protection | Week not saved | **Schedule**, **Save**. |
| “A radiator failed the test” | Relay unreachable | Run the test again, or confirm in **Steps to live control**. |
| “The radiators have been turned off for safety” | The integration is turned off | Turn it back on in **Settings, Devices & services**. |

Does the circuit breaker trip often? See the power limit in [PRESENCE.md](PRESENCE.md).

Next: [DAILY_USE.md](DAILY_USE.md).
