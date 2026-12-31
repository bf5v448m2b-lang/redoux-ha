# Air-to-air heat pump guide

Wall or floor units (“mini-splits”), for heating in winter and, if you want it, cooling in summer. Other types of heating: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> This type of heating has been tested in simulation, never on a real unit. Review Warm Spell's decisions before you trust it with your units, and keep a remote control within reach.

## 1. What you need

Home Assistant 2026.12 or newer, with your devices assigned to their areas.

![For everyone, a Zigbee dongle and one thermometer per room; for the heat pump, units linked to Home Assistant](../../custom_components/chauffage_predictif/schemas/en/prerequis_pac.svg)

- Indoor units that appear in Home Assistant as thermostats. Any brand will do, as long as its integration can turn them on, turn them off and set them.
- One thermometer per room, about 1.5 m above the floor, away from direct sun and the air blown by the unit. The unit's own thermometer measures the air near the ceiling: Warm Spell learns the difference and corrects the target temperature.

### Safety

Warm Spell acts like a remote control. The heat pump's protections stay inside the unit and work without Home Assistant.

- If Home Assistant or the Internet goes down, each unit keeps its last setting. Nothing turns it off for you.
- Maintenance, wiring and refrigerant are jobs for a professional.

You install and use this integration at your own risk, with no warranty.

## 2. Link the units to Home Assistant

### Recent Daikin units: through Onecta

This is the usual case for FTXA-C (Stylish) units. In the versions known to date (up to 2.6.3), their built-in Wi-Fi does not allow any direct control over your own network. Commands go through the Internet.

![Commands go from Warm Spell to Home Assistant, to Daikin's cloud, then to the units; their state comes back the same way](../images/en/pac_liaison.svg)

1. In the Onecta app, add each unit. Use 2.4 GHz Wi-Fi and a password with no special characters.
2. Create an account on `developer.cloud.daikineurope.com`, with the same email address and the same sign-in method as in Onecta.
3. On that site, create an application. Redirect address: `https://my.home-assistant.io/redirect/oauth`. Write down the client ID and the secret, and do not give them to anyone.
4. In the Home Assistant Marketplace, install “Daikin Onecta”, version 6 or newer, then restart Home Assistant.
5. **Settings, Devices & services, Add integration**, “Daikin Onecta”: enter the client ID and the secret, then grant access.

You are done when each unit appears and you can change its temperature from Home Assistant.

Daikin allows 200 requests per day. Reading the state of the units uses about half of them, with the integration's default settings. Warm Spell stops at 60 for its commands and keeps 10 in reserve for open windows and frost. A change made with the remote control can take 10 to 30 minutes to appear.

### Other units

Some older Daikin units and other brands can be controlled directly over your own network. This is faster and works without the Internet. Try your brand's integration in Home Assistant.

You can find the Wi-Fi version, or “firmware”, in the unit's information in Onecta and, once the unit is linked, on the device page in Home Assistant.

## 3. Turn off the other schedules

1. Turn off the schedules in the manufacturer's app and the timers on each remote control (orange light). Warm Spell cannot see these timers.
2. Turn off the Intelligent Eye (motion sensor) on each Daikin unit: after 20 minutes without movement, it shifts the temperature by 2 °C when heating and by 1 or 2 °C when cooling, without telling Home Assistant.
3. Turn off Onecta's holiday mode. When you go away, use **Away** in your schedule.
4. Ask your installer to leave the “priority room” function off. When it is on, it lets a single unit choose the mode.

Units on the same outdoor unit all heat or all cool together. The first one turned on sets the mode. This is why Warm Spell stops all the units before changing the mode.

![To go from cooling to heating, all the units stop, then the ones that are needed start again in heating](../images/en/pac_un_mode.svg)

A blinking light on a unit set to the other mode is not a fault: the unit is waiting.

## 4. Install and follow the setup wizard

Install “Warm Spell (Redoux)” as in [chapter 2 of the electric radiator guide](GUIDE_ELECTRIC.md#2-install). Then **Settings, Devices & services, Add integration**, “Warm Spell (Redoux)”: 15 minutes.

1. “Welcome”: leave **Start in observation mode (recommended)** checked.
2. “What you want”: **Air-to-air heat pump (mini-splits)**.
3. “Safety: read before continuing”: read it, then check the box.
4. “Room 1 of N”, then the next ones: name, thermometer, **Indoor units in this room**, windows.
5. “Outdoor unit”: leave the box unchecked if all your indoor units are connected to the same outdoor unit.
6. On the other screens, keep the suggested choices.

Then open **Warm Spell** in the sidebar, **Schedule** page. Tap the half-hours for Comfort, then **Save**. Until you do, the house stays on Frost protection. The first time, use a Home Assistant administrator account.

## 5. Simulate, test, control

1. **Configure**, **Operating mode**, check **Switch to simulation**. For 3 days, Warm Spell records what it would have done. You keep setting your units yourself.
2. Read the **Heat pump** page: the mode, one line per unit with its reason, today's commands and the log.
3. **Configure**, **Indoor unit test**, when it is below 24 °C outside and no unit is cooling. Stay nearby to feel the warm air.
4. **Configure**, **Steps to live control**: check the box that says the timers are off, if it is true.
5. **Settings** page: turn on **Live control**.

![The unit is asked to heat, it shows that it received the command, then goes back to its previous state](../../custom_components/chauffage_predictif/schemas/en/essai_pac.svg)

To go back, turn off **Live control**: the units keep their last setting, and it is up to you to change it.

### You can still use the remote control

| You change | What Warm Spell does |
|---|---|
| Off | The unit stays off until the next Comfort period, or until you turn it back on. |
| Mode | It keeps your mode and only sets the temperature. It takes over again when an absence starts, or after 2 hours if this mode leaves rooms without the heating or cooling they need. |
| Automatic mode | After 3 minutes, it switches to heating or cooling: the manufacturer's automatic mode would change the mode by itself. |
| Temperature, 1 °C away or less | It keeps your temperature until the next change of period. |
| Temperature, more than 1 °C away | It goes back to its own target temperature after 3 minutes. |
| Fan | It keeps your setting. |
| Maximum power (Powerful) | It waits until it ends. |

- Through Onecta, Warm Spell sees your change up to 10 minutes late during the day, 30 at night. The 3 minutes start when it sees it. If it sends a command at the same moment, make your change again.
- The difference is measured from the temperature sent to the unit, which you can see in Home Assistant. It is often higher than the room temperature, because the unit measures the air near the ceiling.
- Each time you press a button, a remote control may send all its settings again. Check its screen first.
- **Hand control back to Warm Spell**, on the **Heat pump** page, clears all your choices.
- **Resume at the next Comfort** is on by default. When it is off, the unit waits for you to turn it back on, with a reminder after 24 hours if the room needs heating.
- **Controlled units**: turn off a unit's switch and Warm Spell no longer sends it anything, even in very cold weather.
- **Quiet fan** chooses the quietest speed from 22:00 to 7:00. It leaves alone any speed you have chosen.
- Below 8 °C in a room, a controlled unit starts heating again no matter what.

## 6. Winter and summer

### In winter

Each unit starts heating before the time you want, then holds its target temperature by lowering its power. It stops if the room goes 1 °C above the target. Defrosting stops the warm air for a few minutes: this is normal.

### In summer

Cooling is off by default. Turn it on from the **Features** page, then set Comfort and Eco on the **Heat pump** page (26 and 28 °C by default). The same grid is used all year: in summer, Comfort means cool. During an absence planned in the calendar, nothing runs.

Would you rather start it yourself? Turn off **Automatic start**: Warm Spell then holds the temperature of the units you turned on with the remote control.

Keep the windows closed while it is running. FTXA-C units do not detect an open window. If you added a window sensor to the room, the unit stops after 2 minutes, then starts again when the window is closed. Otherwise, Warm Spell alerts you if the room stops cooling down.

If Warm Spell also controls your [shutters](SHUTTERS.md), it closes them before it starts cooling.

Do you leave the feature off? The air conditioning is entirely yours, including the temperature. Warm Spell stops it only if a room needs heating in cool weather.

### Between the two

Warm Spell waits 6 hours between heating and cooling. After a morning with heating, cooling may therefore have to wait until the evening: close the shutters or open the windows. If the average forecast over 24 hours is below 10 °C, it does not cool, even in a sunny room, and the heating does not wait.

## 7. Limits

- No tests on a real unit to date. The house model used in the tests is simple.
- Through Onecta, a command depends on the Internet and on Daikin's cloud. An open window does not stop the unit right away.
- An outdoor unit with several indoor units cannot go down to very low power. In spring and fall, it may run in short bursts. Warm Spell only turns on the rooms that need it.
- The thermal sensor on FTXA units, which finds the hot and cold areas of the room, helps the unit direct the air. Onecta does not pass on this map, and Warm Spell does not change the airflow direction.
- A room with no temperature measurement is not cooled. In winter, its unit controls the heating on its own.

| What you see | Likely cause | What to do |
|---|---|---|
| Blinking light, no air | Another unit is running in the other mode | Set them to the same mode. |
| “An indoor unit is not following commands” | Connection, or a schedule in the manufacturer's app | Try the remote control, then check the connection and the schedules. |
| “An indoor unit has been unreachable for over an hour” | Wi-Fi, power or the manufacturer's cloud | Check Onecta, then the Wi-Fi. |
| “Daily command limit reached” | Another program is changing the settings | Turn it off. Everything resumes at midnight. |

Next: [DAILY_USE.md](DAILY_USE.md).
