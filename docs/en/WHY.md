# Why these choices

Each choice in a sentence or two: what the integration does, and why.

## Hardware and control

The first four points are about hot-water heating.

- **Separate room thermometers, never the TRVs' own reading.** Mounted on a hot pipe, a TRV measures the heat of the pipe, not of the room.
- **TRVs fully open or fully closed (30 °C open, 5 °C closed).** Warm Spell alone decides when to heat. A TRV's internal control would work against it.
- **A relay rather than the boiler's own control.** One single controller that knows the house avoids two controls that contradict each other.
- **The relay never turns on without a TRV confirmed open.** A circulation pump that runs against closed valves wears out. When heating stops, the relay turns off first.
- **The confirmed state, not the target temperature shown.** The only way to spot a lost command is to look at the device's actual state.
- **Internal timer in the relay (optional).** If Home Assistant crashes, the relay turns off by itself instead of leaving the heating on.
- **Simulation by default.** You read the decisions for several days before you let the integration take control.

## Calendar and preheating

- **The grid for the week, the calendar for exceptions.** You set the week with one finger on your phone. Exceptions stay in a calendar you already use, which the integration never changes.
- **Priorities.** Comfort wins over Eco. Away and Frost protection go on top, and the lower target temperature wins: this reading saves the most energy and holds the fewest surprises.
- **Preheating = difference / (rate + sun) + delay.** Every term can be measured. Expected sun delays the start instead of heating for nothing.
- **Arrival tolerance.** Starting Comfort one degree lower or one hour late costs less than preheating far in advance.
- **Preheating is not interrupted.** The first hour of a heating run has no visible effect: cutting it short would make it useless.
- **Stopping before the end.** The stored heat finishes the job. Nothing is heated for what comes after.

## Learning

- **Measure it or leave it out.** Assuming a shutter's position throws off the calculations without anyone noticing. It is better not to bet.
- **Slow forgetting and exclusions.** The seasons change, and so does the house. An open window or cooking would distort the heat loss.
- **Thermal response used from the first measurement.** Waiting for ten cycles wastes the first few days. Blending it with the starting values gives a useful result right away.
- **The model learns, the code stays stable.** How the house responds to the weather, the sun and the shutters is worked out from the measurements.
- **Measurements set aside.** A battery change or radio interference causes a jump that has nothing to do with heat.
- **Two tanks.** The air reacts quickly, the floor or the radiator slowly. A single tank gets it wrong after the heating stops.
- **The model takes over only if it is more accurate.** It must prove on past arrivals that it does better. It hands control back if it gets worse.

## Sun and weather

- **Limited wait for the sun.** Without a limit, a sky that clouds over would leave the room cold.
- **Shutters are read, not assumed.** A closed shutter blocks almost all the heat from the sun.
- **A second source for clouds.** Sun forecasts alone are too optimistic.

## Faults and safety

- **Keep going despite a partial fault.** A room whose thermometer has stopped responding is no longer heated, and the others carry on. The weather service replaces the outdoor thermometer. The last calendar read is kept.
- **Heating runs with no effect are measured from the lowest point.** A room that still cools down a little at the start does not count as a failure.
- **A safeguard that sends alerts but controls nothing.** A second controller would mean two systems giving orders.

## Heat pump

- **The remote control decides.** The person in the room knows how it feels: a difference of one degree is accepted. Beyond that, the target temperature comes back after 3 minutes.
- **One mode per outdoor unit.** One unit heating and another cooling cannot run together.
- **Open windows are never assumed.** Nobody opens the windows every single time, or while the air conditioning is running.

## Rooms and software

- **Rooms open to another one.** Turning the boiler on for a small room costs more than it brings.
- **Gas day from 6:00 to 6:00.** GRDF reads the usage from 6:00 to 6:00. Counting from midnight to midnight would show differences that are not real.
- **A native integration rather than scripts.** Someone with no technical knowledge can install it without editing a file. The engine is the same code as the original version: replayed scenarios prove it.
- **Values for each type of heating.** Underfloor heating and a radiator differ by a factor of 5 to 10. Starting values on the right scale avoid a bad first few days.
