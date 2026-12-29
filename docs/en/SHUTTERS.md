# Roller shutters

The integration reads the position of your shutters. If you ask it to, it also controls them: open in the morning, closed in the evening, and protection from the heat.

![Hot period: the shutter closes before the sun arrives, then reopens. Cold period: the sun comes in](../../custom_components/chauffage_predictif/schemas/en/volets.svg)

## What you need

- **Your shutters must appear in Home Assistant as “Cover” entities** that you can open and close from Home Assistant.
- **They must report their position.**
- Without the position, the integration cannot tell when you move a shutter by hand, so it cannot respect your choice.
- Somfy: TaHoma box, with the Overkiz integration in Home Assistant. io-homecontrol motors report their position. RTS motors do not.
- Bubendorff or Legrand: iDiamant with Netatmo box, with the Netatmo integration in Home Assistant.
- Wired shutters: a Zigbee roller shutter module installed behind the switch.

## Get started

1. On each room's screen, enter the shutter of each window. On the integration's page, use **Reconfigure** on the room.
2. Open **Configure**, **Roller shutters**. Check **Control the shutters** and choose which shutters to include. The others stay under your control.
3. For a few days, let the integration record what it would do. The log of the “Shutters” sensor lists the last 40 decisions. Example: “Would have closed Living room window: sun on the glass”.
4. If the decisions suit you, turn on **Live shutter control** (**Shutters** page), which is off by default.

Commands are sent only if the box is checked, the switch is on, observation mode is over and no other system controls your shutters. The heating can stay in simulation.

## Sun protection

When the period is set to **Automatic**, the integration forecasts the temperature of each room over two days, with the shutters open.

- The room stays under its limit: the sun comes in.
- The room would go over it: the shutters that help close before the sun arrives, then reopen once it has passed.
- Below 12 °C outside on average over those two days: no shutter closes because of the sun.

The limit is the “Temperature limit” setting. Raise it if a room is too dark. There are three exceptions:

- Without the sun, the room would need heating: the limit goes up to 25 °C.
- A heat wave is forecast: the limit goes down by one degree.
- Warm Spell is cooling ([heat pump](GUIDE_HEAT_PUMP.md)): the limit stays 1 °C below the Comfort temperature for cooling.

The **Shutters** page shows **Hot period** if protection is planned, **Cold period** otherwise, and says why. Example: “Living room would reach 26.4 °C with the sun coming in, for a limit of 25 °C”.

You can also set the period yourself:

- **Always hot**: shutters in the sun close.
- **Always cold**: no shutter closes because of the sun.

The forecast uses what the integration has learned about each room, or an estimate based on its windows if it has not learned enough. It never counts on open windows. Without hourly forecasts, only heat waves count.

Warm Spell also tells you when to open and close the windows: see [Open the windows at the right time](DAILY_USE.md#open-the-windows-at-the-right-time). Do not install the “Cool Spell (À la fraîche)” integration as well: it does the same thing, for houses that Warm Spell does not heat.

## Settings

On the **Shutters** page or in **Configure**, **Roller shutters**: the values are the same.

- **Living area: opening time** and **Bedrooms: opening time**: the earliest opening times, 07:30 and 09:00 by default. A shutter never opens before sunrise.
- “Evening closing: minutes before sunset”: 30 by default.
- “Temperature limit”: the limit for each room in summer, 20 °C by default and always at least Comfort + 2 °C.
- **Presence sensor** (optional): the shutters close in the evening only if nobody was detected during the day.

## The features, one by one

Each feature has a switch on the “Shutter features” card. They only work if **Control the shutters** is checked.

| Feature | What it does | By default |
|---|---|---|
| Open shutters in the morning | Opens after sunrise, never before the time you set | on |
| Close shutters in the evening | Closes before sunset if nobody was home during the day | on |
| Sun protection | Closes before the sun arrives if the room would get too hot, then reopens | on |
| Leave shutters alone after I move them | Leaves a shutter alone for 2 hours after you move it | on |
| Away mode | Keeps the unchecked shutters closed when a zone is set to Away | on |
| Presence sensor | Skips the evening closing if someone was home | on |
| Open all the shutters | See below | off |
| Close the last shutter | See below | off |

Turning off **Sun protection** reopens the shutters that the integration had closed because of the sun.

## Two ways to open, two ways to close

“Open shutters in the morning” works on its own, at the time you set. “Open all the shutters” waits for you: in the morning, when you open one shutter by hand, the others open too. Bedroom shutters do not move unless you chose them.

In the same way, “Close shutters in the evening” works on its own. “Close the last shutter” waits until all the others are closed, then closes the last one.

Choose the shutters, the days and the times in **Configure**, **Roller shutters**: up to 4 opening rules and one closing rule. Only a person moving a shutter triggers them, never a command from the integration.

## When you are away

When a zone is set to Away, the controlled shutters stay closed. Only the ones checked under **Also open while you are away** keep opening and closing. A shutter you open by hand stays open for 2 hours, then closes.

## Safeguards

- A shutter moves at most 12 times a day, with at least 20 minutes between two movements.
- A shutter opens or closes all the way. Leave out awnings and exterior venetian blinds: the wind can damage them.
- If another system already controls your shutters, **Live shutter control** will not turn on.
- An alert lists the automations that also control one of these shutters. They are never modified. To make them ignore the integration's movements, test the “Shutter moving” state.
