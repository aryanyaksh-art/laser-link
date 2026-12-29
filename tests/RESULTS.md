# Laser link test results (2026-12-26, updated 2026-12-29)

All of this is simulated: an emulated Pico running real MicroPython, a SPICE model of the circuit, and a noise model of the light. No parts have been powered up yet. Speeds in kbit/s count laser time only, not the USB cable or the laptop's decoding.

**Correction, 2026-12-29.** Earlier versions said the gap code needs half the light per bit of on-off keying, and is 12 times faster than 64-PPM. Both are wrong. The first test judged on-off keying and PPM by one noisy look at each bit, and only let PPM place its flashes in 10 us steps. With a fair receiver, the gap code is faster than on-off keying but needs more light per bit.

## Results

| Test | Result |
|---|---|
| Demo code (`scripts/wokwi/main.py`) | Pass. Decodes "HI SPACE" |
| Full-speed code (`software/pico/laser_link.py`) on an emulated Pico | Pass. Messages from 0 to 251 bytes all correct |
| 2% of flashes blocked | Damaged packets rejected (29 of 60). Wrong data never accepted |
| Same loss with the new repair code (`software/codec.py`) | 98% of blocks arrive, up from 26%. Wrong data never accepted |
| Laptop app (`software/talk.py`) through the emulated Pico | Pass. Typed messages and a 1,500-byte file arrive at 0, 1 and 2% of flashes lost, with 40, 60 and 150 ns of wobble. The 1% run also had 2% false flashes |
| Bench test (`software/pico/bench_test.py`) on the emulated Pico | Pass. 400 of 400 flashes, 20 of 20 packets |
| Photo window (`software/photo.py`) with a simulated beam | Pass. 20,736 bytes, every byte matches |
| 60 ns of timing wobble added | 12 of 12 packets correct at the default setting |
| Laser driver | Pass. Laser stays off while the Pico boots |
| Receiver, 10k resistor, threshold at 1.0 V | Works from 0.14 mW to the full 5 mW. From 1 mW up the amplifier is at its limit, so keep some dimming film at hand |
| Room light | Works up to 50 uA of background current, fails at 100 uA. Keep it out of sunlight |
| Laser turn-on speed | Works if the laser's rise time constant is 3 us or less. Fails at 5 us |

## Gap code against on-off keying

Both use the same laser, sensor, noise, 60 ns of timing wobble, message blocks and repair code. Every flash is at least 10 us, because the laser is rated for 50 kHz. Light per bit is the least at which 99% of 200 blocks arrive.

![Comparison](link/comparison.png)

| Pattern, repair included | Speed (kbit/s) | Light per bit (fJ) |
|---|---|---|
| On-off keying | 76 | 57 |
| Gap code, 1.0 us steps | 86 | 68 |
| Gap code, 0.8 us steps | 98 | 96 |
| Gap code, 0.6 us steps | 112 | 159 |
| Gap code, 0.4 us steps | 136 | Needs steadier timing: 159 at 20 ns, never reaches 99% at 60 ns |

- At 0.6 us steps, the gap code is 48% faster than on-off keying and needs 2.8 times the light per bit.
- At 1 us steps, it is 14% faster and needs 1.2 times the light per bit.
- So it suits cheap lasers that can only flash so often, when there is light to spare.
- On-off keying was given a known burst length. The gap code finds its own block edges.

**How sure are the light figures?** A second run sent 1,200 fresh blocks at each brightness (`link/light_range.py`). The true 99% point lies between these two values, going by 95% ranges:

| Pattern | Light per bit (fJ), table above | 95% range |
|---|---|---|
| On-off keying | 57 | 51 to 57 |
| Gap code, 1.0 us steps | 68 | 64 to 68 |
| Gap code, 0.8 us steps | 96 | 80 to 105 |
| Gap code, 0.6 us steps | 159 | 136 to 182 |

No range for the gap code overlaps the one for on-off keying, so the order is solid.

PPM without repair data, with a receiver that averages each 10 us slot (`link/fair_light.py`):

| Pattern | Speed (kbit/s) | Light per bit (fJ) |
|---|---|---|
| On-off keying | 92 | 76 |
| 4-PPM | 46 | 54 |
| 64-PPM | 9 | 18 |

- 64-PPM needs the least light by far. It is the better choice when light is scarce, as it is from deep space.
- With 1 us positions, 64-PPM would need 83 us per symbol to keep its flashes 20 us apart. That is about 72 kbit/s, by arithmetic. The gap code sends the same 6 bits in 52 us on average, because it does not wait for the end of a frame.

The same comparison on the emulated Pico (`software/compare_codes.py`, 60 ns wobble, 100 blocks each):

| Pattern, repair included | No flashes lost | 1% of flashes lost | Laser on per bit |
|---|---|---|---|
| On-off keying | 75.6 kbit/s, 100 of 100 | 74.8 kbit/s, 99 of 100 | 6.3 us |
| Gap code, 1.0 us steps | 85.6 kbit/s, 100 of 100 | 86.0 kbit/s, 100 of 100 | 2.3 us |
| Gap code, 0.4 us steps | 135.3 kbit/s, 100 of 100 | 135.7 kbit/s, 100 of 100 | 2.3 us |

The beam test measured 45 ns of wobble or less here, which is why 0.4 us steps worked. The gap code keeps the laser on for less time per bit, but needs a brighter beam to time each flash, so its total light per bit is still higher at the dimmest usable setting. Numbers are in `emulator/compare_no_loss.json` and `compare_1pct_loss.json`.

Sending data in the gap between pulses is a known idea, called digital pulse interval modulation (DPIM). Ghassemlooy et al. (1998) found that it carries more than PPM for the same bits per symbol, with slightly more errors. Those studies make each flash as short as one time step. Our laser cannot do that: its flash is 10 us and the steps are about 1 us, so each flash uses more light than the timing needs. That is why DPIM loses to on-off keying on light here. The original part of this project is tuning the gaps to the measured limits of $100 hardware.

## Repair for lost flashes

A lost flash merges two gaps into one long gap. The decoder finds the long gap, rebuilds both values from 8 spare gaps in every 63, and checks that they add up to the long gap it saw.

| Flashes lost | Blocks that arrive | Without repair |
|---|---|---|
| 0.5% | 100% | 72% |
| 1% | 99.2% | 52% |
| 2% | 98.2% | 26% |
| 3% | 94.2% | 13% |
| 5% | 80.0% | 3% |

Each row is 400 blocks at 1 us steps, sent four at a time, with 60 ns of wobble. The 0.6 us step gives nearly the same numbers. Messages of a single block (up to 36 bytes) arrive 98% of the time at 2% loss, and 69.5% at 5%. At 1 us steps, the spare gaps, sync gaps and block headers bring the speed from 106 to 86 kbit/s.

## False flashes and blocked beams

The decoder also handles flashes that were never sent and stretches where the beam is blocked. Each row is 100 blocks at 0.6 us steps with 60 ns of wobble. Wrong data was never accepted.

| What happens to each burst of about 260 flashes | Blocks that arrive |
|---|---|
| 1 false flash | 100% |
| 4 false flashes | 99% |
| 2 false flashes and 1% of flashes lost | 97% |
| 6 flashes in a row blocked | 97% |
| 30 flashes in a row blocked | 67% |

Blocks that do not arrive are sent again, up to 5 times, one speed slower each time.

## Finding each flash

The Pico now records the sensor pin up to 25 million times a second, and the laptop works out where each flash was (`software/receive.py`). It uses the whole flash instead of its first edge, so noise matters less. Light per bit for 99% of blocks, at 60 ns of wobble:

| Step | First edge only | Whole flash |
|---|---|---|
| 0.6 us | 227 fJ | 159 fJ |
| 0.8 us | 159 fJ | 96 fJ |
| 1.0 us | 136 fJ | 68 fJ |

## Choosing the step

`talk.py` tests the beam at the start. It picks the steadiest step that gives at least 90% of the best speed.

Blocks arriving with 1% of flashes lost, by timing wobble:

| Step | 30 ns | 60 ns | 100 ns | 150 ns | 250 ns | 400 ns |
|---|---|---|---|---|---|---|
| 0.4 us | 100% | 91% | 4% | 0% | 0% | 0% |
| 0.6 us | 100% | 100% | 85% | 3% | 0% | 0% |
| 0.8 us | 100% | 100% | 99% | 59% | 0% | 0% |
| 1.0 us | 100% | 99% | 100% | 94% | 3% | 0% |
| 2.0 us | 99% | 99% | 100% | 100% | 99% | 34% |
| 4.0 us | 100% | 98% | 98% | 100% | 100% | 99% |
| 10 us | 100% | 100% | 97% | 98% | 100% | 97% |

## Timing correction: neural network against a straight line

Both see how long each flash lasted and the gaps around it, learn from a known pattern, and correct when the flash was seen (`ml/experiment.py`). Error of a gap, in ns:

| Test | No correction | Straight line (5 numbers) | Neural network (369 numbers) |
|---|---|---|---|
| Bright | 57 | 57 | 57 |
| Dim | 78 | 59 | 59 |
| Very dim | 104 | 77 | 76 |
| Slow laser switch-on (assumed), bright | 113 | 59 | 59 |
| Slow laser switch-on (assumed), dim | 128 | 63 | 59 |

In very dim light at 0.4 us steps, either one takes blocks arriving from 59% to 99%. The straight line is simpler and as good, so it is the one to use. The network is worth another try on real flashes.

The straight-line fix is now in the laptop app (`software/link.py`). It learns from 12 known bursts at the start, and is only used if it helps on bursts it has not seen. With a simulated laser that switches on up to 0.4 us late, it brings the wobble back to 31 ns, where the laser's own wobble is 30 ns.

## Problems found and fixed

1. Python alone is too slow to feed the laser (about 60 us per flash, and 20 to 83 us is needed). The code now uses the Pico's DMA hardware.
2. The laser's control wire is specified for 5 V and the Pico outputs 3.3 V. Two transistors from the kit fix this.
3. A 100k receiver resistor without a capacitor gives false flashes. Use 10k with 22 pF.
4. The smallest gap steps (0.2 to 0.4 us) are fragile, so the default is 1 us.
5. False flashes broke the decoder: one per burst left only 41% of blocks arriving. Now they all do.
6. The beam test picked speeds with too little margin on a shaky beam. It now prefers the steadier step when speeds are close.
7. The Pico ran out of usable memory after a few dozen bursts. It now sets the memory aside once, at start-up.
8. Short messages often failed when two or more flashes were lost, because the decoder miscounted them. It now uses the fact that every burst ends on a sync gap. One-block messages at 2% loss went from 85.5% to 98%.

## Wiring that passed

Laser driver (two 2N2222 transistors, Q1 and Q2):

| From | To |
|---|---|
| Pico GP15 | 1k resistor, then Q1 base |
| Q1 collector | Q2 base, and 5k resistor to VBUS (5 V) |
| Q2 collector | Laser yellow wire, and 1k resistor to VBUS |
| Q1 and Q2 emitters | GND |
| Laser red, black | VBUS, GND |

Receiver (MCP6022, powered from **3V3**, not VBUS, because Pico pins are not 5 V safe):

| MCP6022 pin | To |
|---|---|
| 8, 4 | 3V3, GND, with 100 nF between them |
| 2 | Photodiode cathode. The anode goes to GND. If nothing is received, flip it |
| 1 to 2 | 10k resistor and 22 pF capacitor, side by side |
| 3 | 10k to 3V3, 1k to GND, 100 nF to GND |
| 1 to 5 | 1k resistor |
| 7 to 5 | 100k resistor |
| 6 | Middle pin of the potentiometer, set to 1.0 V, and 100 nF to GND. Its outer pins go to 3V3 and GND |
| 7 | 100 ohm resistor, then Pico GP16 |

Never look into the beam or its reflection.

## When parts arrive

1. Put MicroPython 1.22 or newer on the Pico, then copy the three files in `software/pico/` to it with Thonny.
2. Join GP15 to GP16 with one wire and run `bench_test.py` in Thonny. It should print PASS.
3. Close Thonny, unplug the Pico and plug it back in. On the laptop, run `python talk.py` in `software/` and type a message.
4. Build the receiver. Put a red LED from the kit on GP15 (220 ohm resistor to GND), hold it against the sensor and repeat steps 2 and 3.
5. Swap in the laser and its driver, then repeat them again.
6. Block the beam with your hand. Everything must stop. If data still arrives, it is leaking through the wires and not the light, so move GP15's wires away from GP16's.
7. Run `python compare_codes.py --rounds 50 --note "distance, film, room light"` in `software/`. It sends both patterns in turn and saves the numbers and some raw recordings in `measurements/`.
8. Run `python photo.py --file photo.jpg` to watch a photo arrive. Add `--slow 0.1` for filming.

The bench test prints the real timing wobble. That number decides how far the gaps can be tuned.

## Run the simulations again

- Easiest: open `tests/check_our_results.ipynb` in Google Colab and choose Run all. It holds all the code it needs, runs the tests, and compares its numbers with ours. Run from an empty folder on 2026-12-29, 18 of 18 matched. It has not been run on Colab itself yet. After changing the code, rebuild it with `python tests/make_notebook.py`
- Emulator: in `emulator/`, run `npm install`, download the v1.22.0 Pico firmware (.uf2) from micropython.org, then `npx tsx run.ts <firmware.uf2> ../../software/pico/laser_link.py test_edge.py`
- Circuit: in `circuit/`, run `npm install`, then `node circuit.mjs driver` (or `power`, `light`, `laser`, `cap`)
- Repair code: in `software/`, run `python test_codec.py`
- Receiver, on-off keying, false flashes and blocked beams: in `software/`, run `python test_link.py`
- Both patterns, no hardware: in `software/`, run `python compare_codes.py --demo`
- Laptop app with no hardware: in `software/`, run `python talk.py --demo --drop 2`
- Light needed: in `link/`, run `python with_repair.py` (about 3 minutes), `python fair_repair.py` and `python fair_light.py`, then `python chart.py`. For the error ranges, run `python light_range.py`
- Timing network: in `ml/`, run `python experiment.py` (about 2 minutes)
