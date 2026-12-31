# Using Warm Spell

## The Warm Spell pages

Open **Warm Spell** in the sidebar. The icon and the pages follow the season: heating, or protection from the heat.

![The Warm Spell pages in the heating season and in the protection season, with what you do on each](../images/en/panneau.svg)

The season changes by itself. Warm Spell switches to protection after 5 days without heating, if hot weather is on the way. It goes back to heating as soon as a room is heated. You can also choose the season in **Settings**. The heating and the shutters work the same way in either season.

With a heat pump, the **Heat pump** page is always there.

## Open the windows at the right time

In the protection season, the **Home** page shows the next time when opening the windows will cool the house. If you chose a phone, Warm Spell sends:

- the evening forecast, at 21:00 by default. If you need to open earlier, it is sent 30 minutes before that time;
- a notification at the right moment, to open and then to close.

Up to 7 days before a heat wave, it advises you to open the windows if the house can hold on to the coolness. You can turn this off in **Settings**.

## The usual week

**Schedule** page: choose the zone with the buttons at the top. Tap the half-hours when you want to be warm, or swipe across them, then press **Save**. An orange box is Comfort, the rest is Eco. **Cancel** discards your changes. The first time, use a Home Assistant administrator account.

A typical week is suggested to start with. Tuesday to Friday follow Monday, and Sunday follows Saturday. A day you have edited shows “changed” and a “follow Monday” link (or “follow Saturday”). This link gives it back Monday's (or Saturday's) schedule.

A zone with no saved week stays on Frost protection, and you get an alert.

## Exceptions

Below the grid, the calendar holds anything out of the ordinary. The integration reads it and never writes to it.

![The grid at the top, the calendar of exceptions in the middle, the result at the bottom](../../custom_components/chauffage_predictif/schemas/en/semaine.svg)

Create an event whose title is a mode: Comfort, Eco, Away or Frost protection.

- **Vacation**: one Away event for the whole time you are away.
- **Public holiday**: a Comfort event at the times you want. Enter the time you want to be warm, not the time the heating should turn on.
- Several zones: the title starts with the calendar tag of the zone, for example “Day - Away”.

Away and Frost protection take priority over the grid. Between the two, the lower target temperature wins. A title that is not recognized is ignored, and you are told once.

With an online calendar (iCloud, Google, CalDAV), add or edit the event in your phone's calendar app.

## Set the temperatures

**Schedule** page, at the bottom: Comfort, Eco, Away, Frost protection. The **Settings** page has **Main heating** (turns everything off), **Live control** and **Learning**, then the finer settings: **Minimum cycle duration**, **Open window: temperature drop**, **Open window: duration** and **Time to wait for the sun**.

With a heat pump, you set the cooling temperatures on the **Heat pump** page.

## Optional features

**Settings** page, **Features** button: one card per feature, with what it does and what it needs. Press **Turn on**, **Save the choices** or **Turn off**. The integration reloads in a few seconds, without restarting Home Assistant. Turning a feature off keeps what it has learned. Only an administrator can change these features.

- **Cooling** (heat pump): see [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Roller shutters**: see [SHUTTERS.md](SHUTTERS.md).
- **Presence**, and **Power limit** for electric radiators: see [PRESENCE.md](PRESENCE.md), along with temporary Comfort.
- **Humidity**: detects showers and nighttime in rooms that have a humidity sensor.
- **Battery and signal monitoring**: warns you before a battery runs out. After changing a battery, press the button for that device on the **Batteries and signal** page.
- **Heating trials while you are away**: short heating trials when the house is empty, within a limited number of hours.
- **Outdoor thermometer** and **Notifications**.

> **Hot-water heating**
>
> **Gas tracking**: usage and cost per day, week and month, excluding the fixed monthly charge. GRDF readings arrive 2 to 3 days later.

## Alerts and what to do

The **Notifications** card on the **Settings** page controls the messages sent to your phone. Each one is off, standard or urgent. An urgent notification appears even when a Focus is on (iPhone). Each type is “On” (at any hour) or “Limited” (off during the hours shown). During those hours, urgent notifications can arrive as standard ones instead. If a fault is reported during those hours, the message is sent afterward.

Alerts appear in **Settings, Repairs**.

| Alert | What to do |
|---|---|
| No calendar chosen, or the calendar no longer exists | Choose one in the alert. |
| Your calendar has stopped responding | Nothing: the alert goes away when the calendar responds. The heating follows the grid only. |
| A room does not belong to any zone | Add it to a zone. |
| A setting is lower than recommended | Raise it on the **Settings** page, or ignore the alert: it does not block anything. |
| Learning has been paused for too long | Press **Resume** when the alert offers it. |
| Many radio commands | Check the batteries and the signal on the **Batteries and signal** page. |
| The calculation has stopped running | Reload the integration from its page. |
| Restart required | Restart Home Assistant. |

> **Hot-water heating**
>
> | Alert | What to do |
> |---|---|
> | The heating is locked for safety | Check the boiler, the valves and the thermometers, then **Reset**. |
> | The heating is paused as a precaution | Wait: it resumes by itself. After three failures in a row, it locks. |
> | A TRV failed the test | Run the test again, or confirm in **Steps to live control**. |
> | The relay does not accept the fail-safe | **Turn off** the fail-safe, or update the relay. |
> | An automation may be controlling the boiler or the TRVs | Turn it off: it works against the integration. |

> **Electric radiators**
>
> | Alert | What to do |
> |---|---|
> | A radiator failed the test | Run the test again, or confirm in **Steps to live control**. |
> | The integration is no longer running | Turn it back on in **Settings, Devices & services**. |
> | Warm Spell is turning your radiators off and no longer controls them | **Live control** has just been turned off: start another heating system. |
> | An automation may be controlling a radiator relay | Turn it off: it works against the integration. |

> **Heat pump**
>
> | Alert | What to do |
> |---|---|
> | An indoor unit failed the test | Run the test again, or confirm in **Steps to live control**. |
> | An indoor unit is not following commands, or is unreachable | Try the remote control, then check the Wi-Fi and the connection. |
> | A schedule or the manufacturer's holiday mode is on | Turn it off in the manufacturer's app. |
> | An automation may be controlling an indoor unit | Turn it off: it works against the integration. |
> | Two indoor units are set to opposite modes | Set them to the same mode, or turn one of them off. |
> | The air conditioning is running without cooling the room | Close the windows and doors, turn off Econo and the Intelligent Eye. |
> | A unit you set by hand is leaving a room cold | **Hand control back to Warm Spell**, **Heat pump** page. |
> | Daily command limit reached | Nothing: everything resumes at midnight. |
> | Warm Spell no longer controls your units | Turn the integration back on: the units keep their last setting. |

## Frequently asked questions

### Does the room hold its temperature?

**Rooms** page, **Last 24 hours**: the typical difference and the largest overshoot during Comfort. The first hour of each Comfort period does not count.

### Why is a room not being heated?

**Rooms** page: the “Why?” line gives the reason.

### A breakdown or a manual test distorts the learning

Turn on **Ignore thermal measurements** (**Settings** page). Turn it off only when nothing is heating and no heating is scheduled in the next 2 hours.

### How do I measure which way a window faces?

Hold your phone's compass facing the glass and read the angle.

![A compass rose for choosing which way the glass faces](../../custom_components/chauffage_predictif/schemas/en/orientation.svg)

### How do I add a room or a window?

From the integration's page: add the room, or **Reconfigure** the existing one.

### How do I go back to simulation?

Turn off **Live control**. Warm Spell stops the heating, then sends no more commands: start your old heating system again, or the house is no longer heated. With a heat pump, the units keep their last setting.

### How long does it take to learn?

The integration starts from average values and refines them room by room, over the weeks. The detailed model is only used after 7 learning days.

### Can I keep what an old heating system learned?

Yes: **Configure**, **Learned data**. Nothing is erased, and the old data is archived.

### Do I need a Claude account?

No. Optional help is available: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

To understand the decisions: [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
