# Hot-water heating guide

Underfloor heating or hot-water radiators, from buying the hardware to live control. Electric radiators: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. What you need

You need Home Assistant 2026.12 or newer. Your devices are already in it, each assigned to its area.

![How it works: the thermometers and TRVs report to the integration, which controls the TRVs and the relay](../../custom_components/chauffage_predictif/schemas/en/principe.svg)

- A Zigbee dongle, for example SONOFF ZBDongle-E.
- One thermometer per room, about 1.5 m above the floor, away from direct sun, windows and the heating. Choose AA or AAA batteries, which also come in rechargeable versions: SONOFF SNZB-02B or SNZB-02DR2 (AAA).
- One Zigbee thermostat (TRV) per radiator or per underfloor heating loop, for example SONOFF TRVZB (3 AA batteries).
- One relay, connected in place of the room thermostat. The boiler's manual tells you which one to choose:

| Boiler thermostat input | Relay |
|---|---|
| Dry contact, no voltage (the most common case) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (with neutral) |

If in doubt, ask a heating professional: a 230 V relay on a low-voltage input destroys the boiler's circuit board.

Details, gas tracking and pitfalls: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Safety

Warm Spell controls your heating. It does not replace the safety devices of your heating system: they must stay in place and work without Home Assistant (boiler overheat protection, underfloor heating safety thermostat, pressure relief valve). A computer can crash, a relay can get stuck, a radio link can drop.

You install and use this integration at your own risk, with no warranty. If you have any doubts about your boiler, ask a heating professional.

- Connect the relay in place of the room thermostat, to the input provided by the manufacturer (dry contact). Never connect it to the boiler's power supply.
- Choose a relay that stays off (contact open) when the power comes back.
- Underfloor heating: the water sent to the floor must be limited to about 35 °C, on the boiler or with a mixing valve. Wire the underfloor heating safety thermostat back in series with the relay.
- Let the boiler manage its water temperature and its safety devices. Do not force the boiler on manually during live control.
- A circulation pump that runs while all the valves are closed wears out and can overheat. You need a bypass valve, or one radiator without a TRV, unless the boiler stops its pump by itself.

![The boiler keeps its internal safety devices; the underfloor heating thermostat is in series with the relay](../../custom_components/chauffage_predictif/schemas/en/securite.svg)

## 2. Install

In **Settings, Marketplace**, add the repository from a link: `https://github.com/bf5v448m2b-lang/redoux-ha`. The Marketplace may ask you to connect a GitHub account. Install “Warm Spell (Redoux)”, then restart Home Assistant if it asks you to.

## 3. Follow the setup wizard

**Settings, Devices & services, Add integration**, “Warm Spell (Redoux)”: 15 minutes. You can go back from any screen without losing what you entered.

Some screens only explain: read them, then confirm. On these screens, you have a choice to make:

1. “Welcome”: leave **Start in observation mode (recommended)** checked.
2. “What you want”: underfloor heating or hot-water radiators. For shutters: [SHUTTERS.md](SHUTTERS.md).
3. “Safety: read before continuing”: read it, then check the box.
4. “Boiler”: choose its relay, or **The boiler runs on its own**. If the relay has an internal timer, check **Turn on the fail-safe**.
5. “Radiator thermostats (TRVs)”: keep the values found.
6. “Weather”: choose the forecast source.
7. “Starting temperatures”: Comfort, Eco, Away, Frost protection.
8. “Rooms found”: uncheck the ones you want to add later.
9. “Room 1 of N”, then the next ones: name, thermometer, TRVs, windows.
10. “Your heating zones”: choose **One zone for all rooms** if the schedule is the same everywhere.
11. “Calendar for exceptions”: **Create a “Heating” calendar for your exceptions (recommended)**.
12. “Options”: keep the suggested choices. You can change everything later on the **Features** page.

![When the relay is on, its contact closes and the boiler starts](../../custom_components/chauffage_predictif/schemas/en/chaudiere.svg)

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

On site, in a heated house.

1. Relay off (contact open), one TRV open: the boiler does not heat.
2. Relay on (contact closed), one TRV open: the boiler starts within a few minutes and the pipe to that room gets hot.
3. Right after a heating run, relay off and all TRVs closed: if the circulation pump keeps running for more than a few minutes, check that the water can still flow (bypass valve or radiator without a TRV).
4. Cut the power to the relay, then restore it: the relay must stay off.
5. Underfloor heating: during a heating run, the water sent to the floor does not go above the set limit.
6. If your relay has an internal timer, turn on the relay fail-safe (Configure, Boiler). Then stop Home Assistant during a heating run: the relay must turn off by itself within the set time.

You then run the TRV test from Configure, TRV test. Check **I am near the radiators and can touch them**, choose the TRVs, confirm. Each one must start heating in less than 3 minutes, then close.

![The TRV is opened, it must start heating in less than 3 minutes, then it is put back in its original state](../../custom_components/chauffage_predictif/schemas/en/essai_tetes.svg)

Then, for 30 minutes, check that no TRV closes by itself when the radiator is hot. Do not run this test in a cold house: with a temperature offset of −6 °C, a TRV at 11 °C thinks it is at 5 °C and no longer closes.

## 7. Switch to live control

Stop your old system first.

1. **Configure**, **Steps to live control**: the test and the 3 days are tracked automatically. Check the other boxes only if they are true.
2. **Settings** page: turn on **Live control**.

![Four conditions before live control](../../custom_components/chauffage_predictif/schemas/en/mise_en_service.svg)

You are done when “Your progress” shows “Step 3 of 3: live control”. To go back, turn off **Live control**. Warm Spell then turns the boiler off and sends nothing more: start your old heating system again.

## 8. If something goes wrong

| What you see | Likely cause | What to do |
|---|---|---|
| “No temperature measurement” | Low thermometer battery | Change the battery. |
| Zone on Frost protection | Week not saved | **Schedule**, **Save**. |
| “A TRV failed the test” | TRV out of range | Run the test again from nearby, or confirm in **Steps to live control**. |
| Circulation pump still running after heating | The water can no longer flow | Add a bypass valve or a radiator without a TRV. |
| “The heating is locked for safety” | Heating runs with no rise in temperature | Check the boiler, the valves and the thermometers, then **Reset**. |
| Cold house: the TRVs no longer close | Negative offset too large | Raise the Away temperature or reduce the offset. |

Next: [DAILY_USE.md](DAILY_USE.md).
