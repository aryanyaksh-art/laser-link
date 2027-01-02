# Room for the light sensor

**A proposal. The board that works now stays as it is.** Do this only when the laser has its own board ([step 6 of the build guide](build-guide.md#6-sender-board)), and the laser parts have come off this one.

The sensor is hard to bend clear of the wires, because it sits right next to the chip. On the emptied board it can have its own space.

![Receiver board with the sensor in its own space](images/layout-receiver.svg)

## What changes

Only the sensor moves. The circuit stays the same, and every other receiver part stays where it is. Columns a to e are the left side, with the USB end at the top.

**Take out first**

| Part | Holes |
|---|---|
| Laser, both transistors and their resistors | Left rows 45 to 60 |
| Wire from GP15 | a20 to c45 |
| **5 V wire** | **j1 to a60. No 5 V may stay on this board** |

**Then move the sensor**

| Part | From | To |
|---|---|---|
| Sensor, short leg (flat side) | a31 | a42 |
| Sensor, long leg | left blue rail | a43 |
| New wire, pin 2 | | d31 to d42 |
| New wire, GND | | c33 to c43 |

Use wires with plastic around them, as they cross the parts in row 32. Keep left rows 37 to 48 empty, and the rails beside them.

**What stays near it**

| Part | Holes |
|---|---|
| MCP6022 | Rows 30 to 33, pin 1 at left row 30 |
| 10k and 22 pF | b30 to b31, c30 to c31 |
| 1k and 100 nF | b32 and c32 to left blue |
| 10k | d32 to left red |
| GND wire | a33 to left blue |
| Knob | Right side, about rows 44 to 46 |

## Why there

- **The legs can't touch.** They sit side by side in rows 42 and 43, so both bend the same way, out over the left edge. That is the way the sensor points now.
- **Nothing is in front of it.** No wire can shade it, and a tube or holder fits around it.
- **It is still close.** Row 42 is only 11 rows from the chip, so the new wires are about 3 cm.
- **The 10k and 22 pF stay at the chip.** They matter most for a clean signal.

## Do the longer wires hurt?

Two wires of about 3 cm and two more rows of holes add roughly 5 pF, by estimate. **Simulated, not measured**, with the circuit test in [`tests/circuit`](../tests/circuit/circuit.mjs):

| Added | Light | Flashes seen | Each 10 µs flash looks | Timing error |
|---|---|---|---|---|
| 0 pF | 0.5 mW | 10 of 10 | 10.87 µs | 1 ns |
| 5 pF | 0.5 mW | 10 of 10 | 10.87 µs | 1 ns |
| 100 pF | 0.5 mW | 10 of 10 | 10.79 µs | 2 ns |
| 0 pF | 5 mW | 10 of 10 | 12.06 µs | 3 ns |
| 5 pF | 5 mW | 10 of 10 | 12.15 µs | 2 ns |
| 100 pF | 5 mW | 10 of 10 | 14.11 µs | 2 ns |

So no. In the strongest light a flash looks 0.1 µs longer, and the receiver corrects for that by itself. To run it: `node circuit.mjs wire`.

The simulation leaves out hum and other noise that a longer wire can pick up. Keep the sensor's legs short and the pin 2 wire flat.

## When you move it

1. Take a photo of the board first. Check every hole above against it: the knob's rows were never written down exactly.
2. Unplug the Pico. Move the sensor and add the two wires.
3. Run `python check_parts.py receiver`, then `python check_parts.py pair`. Compare the wobble with the value from before.
4. If it got worse, put the sensor back.
