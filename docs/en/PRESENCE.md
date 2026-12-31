# Presence, temporary Comfort and power limit

## Temporary Comfort

**Home** page, “Temporary Comfort” card: one switch per zone. It sets the zone to Comfort for the **Requested duration**, even while you are away. Turn it off to go back to the schedule.

If a scheduled Comfort period starts less than an hour later, the zone stays in Comfort in between.

With underfloor heating, the suggested duration is 4 hours, because the heat takes several hours to arrive. For other types of heating, it is 2 hours.

Nothing is written to your calendars.

## Presence

This feature is optional. When someone is home outside Comfort hours, their zone switches to Comfort:

- **in the morning**, until 14:00;
- **in the afternoon**, until the evening Comfort period, with no break in between. If no Comfort is scheduled in the evening, until 22:00.

Someone detected between 13:00 and 14:00 counts for the afternoon: a single hour of heating would be no use. If someone was already home in the morning, what happens after 14:00 decides what comes next. This time, 14:00 by default, is the **Start of the afternoon** setting in **Configure**, **Presence**.

### What counts as presence

- **A shutter operated by hand.** The shutters listed with your windows are tracked with nothing to set up.
- **Another device used by hand**, if you add it: switch, light, button, door or window.
- **A presence sensor**, active for 5 minutes, or twice within half an hour. Someone just passing through does not count.

Each device counts for the zone of its room. If it is not part of a window you listed, assign it to the right area in Home Assistant.

### What does not count

- A command sent through Home Assistant: dashboard, Home Assistant app, voice assistant, automation, scene, another integration. The person may be somewhere else.
- A device that acts at the same minute almost every day. That is a timer.
- Anything that happens at night, after the evening Comfort period, in the half-hour after a Comfort period (you are leaving) or in the hour before one (it is already being prepared).
- Anything that happens during a scheduled absence, unless you check **Also detect during a scheduled absence**.
- An empty house, if you fill in **People in the house**: the schedule resumes 15 minutes after the last person leaves.

Turning off temporary Comfort for a zone also stops presence detection, until the next half-day.

### Limits

If you open a shutter as you leave, more than half an hour after Comfort ends, the zone is heated for nothing until 14:00. Increase **Wait after a Comfort period**, or fill in the people in the house.

A command given in the shutter manufacturer's app, or by its own schedules, does not go through Home Assistant. Warm Spell takes it for someone operating the shutter by hand. Control these shutters from Home Assistant instead. A timer built into a shutter is taken for a person for the first three days.

> **Electric radiators**
>
> ## Power limit
>
> When the house uses more than the power you chose, Warm Spell puts some radiators on hold, starting with the least cold rooms. It turns them back on one by one, after at least 3 minutes. If the house uses a lot of power for a long time, the rooms take turns heating.
>
> You need a meter that reports the power used by the whole house to Home Assistant, at least once a minute. Choose it in **Configure**, **Power limit**, with a limit a little lower than your electricity contract allows.
>
> If the meter stops responding for 10 minutes, the power limit stops working and an alert tells you so. The circuit breaker is still your only protection. In simulation, the power limit does not touch any radiator.

These features have been tested in simulation. Keep an eye on their log for the first few days.
