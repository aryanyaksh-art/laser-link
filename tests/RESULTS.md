# Laser link test results (2026-12-26, updated 2026-12-29)

All of this is simulated: an emulated Pico running real MicroPython, a SPICE model of the circuit, and a noise model of the light. No parts have been powered up yet. Speeds in kbit/s count laser time only, not the USB cable or the laptop's decoding.

**Correction, 2026-12-29.** Earlier versions said the gap code needs half the light per bit of on-off keying, and is 12 times faster than 64-PPM. Both are wrong. The first test judged on-off keying and PPM by one noisy look at each bit, and only let PPM place its flashes in 10 us steps. With a fair receiver, the gap code is faster than both but needs more light per bit than on-off keying.

## Results

| Test | Result |
|---|---|
| Demo code (`scripts/wokwi/main.py`) | Pass. Decodes "HI SPACE" |
| Full-speed code (`software/pico/laser_link.py`) on an emulated Pico | Pass. Messages from 0 to 251 bytes all correct |
| 2% of flashes blocked | Damaged packets rejected (29 of 60). Wrong data never accepted |
| Same loss with the new repair code (`software/codec.py`) | 98% of blocks arrive, up from 26%. Wrong data never accepted |
| Laptop app (`software/talk.py`) through the emulated Pico | Pass. Typed messages and a 1,500-byte file arrive at 0, 1 and 2% of flashes lost, with 40, 60 and 150 ns of wobble. The 1% run also had 2% false flashes |
| Laptop app with the edge code, through the emulated Pico | Pass. Typed messages at 2% of flashes lost, and a 1,500-byte file at 1%, identical |
| Same app with 6% of flashes lost | Pass. It changed to the strong repair by itself. A 1,500-byte file lost 135 of 2,116 flashes and arrived identical, with nothing sent again |
| Same app on a steadier emulated beam (20 ns of wobble) | Pass. It chose 0.2 us steps by itself. A 1,500-byte file at 1% of flashes lost arrived identical, at 273 kbit/s |
| Bench test (`software/pico/bench_test.py`) on the emulated Pico | Pass. 400 of 400 flashes, 20 of 20 packets |
| Photo window (`software/photo.py`) with a simulated beam | Pass. 20,736 bytes, every byte matches |
| 60 ns of timing wobble added | 12 of 12 packets correct at the default setting |
| Laser driver | Pass. Laser stays off while the Pico boots |
| Receiver, 10k resistor, threshold at 1.0 V | Works from 0.14 mW to the full 5 mW. From 1 mW up the amplifier is at its limit, so keep some dimming film at hand |
| Room light | Works up to 50 uA of background current, fails at 100 uA. Keep it out of sunlight |
| Laser turn-on speed | First code: works if the laser's rise time constant is 3 us or less, fails at 5 us. The edge code now learns the switching and works to 9 us in a bright beam |

## Every pattern compared

All use the same laser, sensor, noise and 60 ns of timing wobble. The edge code, on-off keying and PPM also share the same blocks and repair (`software/blocks.py`): 190 bytes, of which 161 are data, 24 are repair and 5 are the header. The gap code keeps its older 47-byte blocks, with 36 bytes of data, so its rows are not a like-for-like comparison. The light is never on or off for less than 10 us, because the laser is rated for 50 kHz. When a block fails, every receiver gets a second chance with its most doubtful readings: it treats them as missing, then tries 6 of them the other way (the gap code only does the second). Light per bit is the least at which 99% of blocks arrive, out of 612 at each brightness, or 1,200 for the gap code (`link/light_range.py`). The range shows how sure that is, going by 95% intervals at the light levels tested.

![Comparison](link/comparison.png)

| Pattern, repair included | Speed (kbit/s) | Light per bit (fJ) | Range |
|---|---|---|---|
| On-off keying | 85 | 47 | 47 |
| Gap code, 1.0 us steps | 86 | 55 | 55 to 59 |
| Gap code, 0.8 us steps | 98 | 59 | 59 to 68 |
| Gap code, 0.6 us steps | 112 | 77 | 77 to 100 |
| Gap code, 0.4 us steps | 135 | 164 | 164 to 227 |
| Edge code, 1.0 us steps | 191 | 79 | 79 to 87 |
| Edge code, 0.8 us steps | 204 | 99 | 99 |
| Edge code, 0.6 us steps | 227 | 117 | 117 |
| **Edge code, 0.4 us steps** | **257** | 195 | 195 |
| 16-PPM, 1.0 us steps | 97 | 56 | 56 to 62 |
| 16-PPM, 0.8 us steps | 106 | 71 | 71 |
| 16-PPM, 0.6 us steps | 117 | 94 | 94 |
| 16-PPM, 0.4 us steps | 130 | 189 | 189 |
| 32-PPM, 0.4 us steps | 131 | 151 | 151 |
| 64-PPM, 1.0 us steps | 61 | 35 | 35 to 39 |
| 64-PPM, 0.6 us steps | 88 | 63 | 57 to 63 |
| 64-PPM, 0.4 us steps | 112 | 118 | 103 to 134 |
| 4-PPM, 10 us steps | 42 | 35 | 35 |
| 64-PPM, 10 us steps | 8 | 14 | 14 |

- At 0.4 us steps, the edge code is 3 times as fast as on-off keying and needs 4.1 times the light per bit.
- At 1.0 us steps, the edge code is 2.3 times as fast as on-off keying for 1.7 times the light.
- The edge code is 1.8 to 2 times as fast as the best PPM tested at similar light.
- With the same small blocks for everyone, the gap code was 79% faster than on-off keying at 0.4 us steps, and 13 to 19% faster than the best PPM at similar light. The bigger blocks were not built for it, so that lead is gone from this table.
- 64-PPM needs the least light by far. It is the better choice when light is scarce, as it is from deep space.
- On-off keying still needs less light than any gap code or edge code here.
- PPM was told when each burst starts, how late the light arrives, and the sender's clock. On-off keying was told the burst length. The gap code and the edge code work all of this out themselves.
- The edge code's test lets the start and the end of each flash wobble separately, 60 ns each. That is harder than the other tests, where a whole flash moves together.
- The PPM frames are long enough to keep flashes 20 us apart, as the laser needs. 8-PPM was not run: by arithmetic it is slower than 16-PPM at every step here.

**Update, 2026-12-29.** The gap code used to need 68, 96 and 159 fJ at 1.0, 0.8 and 0.6 us steps, and never reached 99% at 0.4 us. Two changes to the decoder fixed that. It rounds each flash to one shared time grid instead of rounding each gap, which has the timing error of two flashes. And it uses the second chance above, which also took on-off keying from 57 to 51 fJ.

**Bigger blocks, 2026-12-29.** Only 76% of the bits used to be data: 11% went to headers and 13% to repair. Blocks of 190 bytes share one header over 161 bytes of data, and a long repair code does more with less, so 85% is now data. One flash and the gap after it hold exactly one byte, so a lost flash damages only two bytes. That took the edge code from 232 to 257 kbit/s at the same light. On-off keying got the same blocks and went from 76 to 85.

The same comparison on the emulated Pico (`software/compare_codes.py`, 60 ns wobble):

| Pattern, repair included | No flashes lost | 1% of flashes lost | Laser on per bit |
|---|---|---|---|
| On-off keying | 84.5 kbit/s, 75 of 75 | 83.4 kbit/s, 74 of 75 | 5.9 us |
| Gap code, 1.0 us steps | 85.4 kbit/s, 100 of 100 | 85.9 kbit/s, 100 of 100 | 2.3 us |
| Gap code, 0.4 us steps | 135.4 kbit/s, 100 of 100 | 135.8 kbit/s, 100 of 100 | 2.3 us |
| Edge code, 1.0 us steps | 191.1 kbit/s, 75 of 75 | 190.9 kbit/s, 75 of 75 | 2.6 us |
| Edge code, 0.4 us steps | 257.4 kbit/s, 75 of 75 | 257.5 kbit/s, 75 of 75 | 2.0 us |

Each column joins two runs. The counts are blocks: 161 bytes of data each, or 36 for the gap code.

The gap code and the edge code keep the laser on for less time per bit, but need a brighter beam to time each flash, so their total light per bit is higher at the dimmest usable setting. Numbers are in `emulator/compare_no_loss.json` and `compare_1pct_loss.json`.

Sending data in the gap between pulses is a known idea, called digital pulse interval modulation (DPIM). Ghassemlooy et al. (1998) found that it carries more than PPM for the same bits per symbol, with slightly more errors. Those studies make each flash as short as one time step. Our laser cannot do that: its flash is 10 us and the steps are about 1 us, so each flash uses more light than the timing needs. That is why DPIM needs more light than on-off keying here. The original part of this project is tuning the gaps to the measured limits of $100 hardware.

## Edge code: both edges of every flash

The gap code keeps every flash at 10 us, so only the start of a flash carries data. The edge code (`software/edgecode.py`) uses the end as well. Each flash and each dark gap lasts 10 us plus 0 to 15 steps, which is 4 bits. A frame is one extra long flash, then 95 lengths. A block is 4 frames long, and a burst holds 3 blocks. They take turns, one byte each, so every block is spread over the whole burst.

The Pico needs no changes, because it already takes a separate length for every flash. The laptop app now uses the edge code.

This is a known idea too. Ghassemlooy et al. (1996) called it digital pulse interval and width modulation (DPIWM). CDs also store data in the lengths between edges. Our part is the fit to this laser, the repair and the automatic speed.

Lost and false flashes, 300 blocks a row at 60 ns of wobble (`software/test_edgecode.py`):

| What happens | Step | Blocks that arrive |
|---|---|---|
| 1% of flashes lost | 0.4 us | 100% |
| 2% of flashes lost | 0.4 us | 100% |
| 5% of flashes lost | 0.4 us | 85% |
| 7% of flashes lost, strong repair | 0.4 us | 99% |
| 2% of flashes lost | 1.0 us | 100% |
| 4 false flashes per burst | 0.4 us | 100% |
| 2 false flashes and 1% lost | 0.4 us | 100% |
| Every flash looks 1.1 us too long | 0.4 us | 100% |
| Every flash looks 0.9 us too short | 0.6 us | 100% |

**How much repair?** `link/repair_amount.py` tried seven amounts at 0.4 us steps (300 blocks per cell):

| Repair bytes in 190 | Speed (kbit/s) | 2% lost | 5% lost | 40 blocked and 1% lost | 60 blocked | 90 blocked |
|---|---|---|---|---|---|---|
| 12 | 276 | 92% | 5% | 0% | 0% | 0% |
| 16 | 270 | 100% | 21% | 18% | 0% | 0% |
| 20 | 264 | 100% | 58% | 89% | 2% | 0% |
| **24, the usual amount** | **258** | 100% | 85% | 100% | 100% | 0% |
| 32 | 244 | 100% | 100% | 100% | 100% | 92% |
| **40, strong** | 232 | 100% | 100% | 100% | 100% | 100% |
| 48 | 219 | 100% | 100% | 100% | 100% | 100% |

The app uses 24, and changes to 40 by itself when the beam test loses more than 3.5% of flashes. More repair also needs a little less light: 174 fJ per bit with 40 bytes, against 196 with 24 in this test.

**Blocked beams.** Share of blocks that arrive on the first try when something blocks the beam for a number of flashes in a row, at 0.4 us steps (`link/edge_blocked.py`, 600 blocks per cell, 800 for the gap code):

| Flashes blocked in a row | 6 | 20 | 40 | 60 | 70 | 80 | 100 | 120 |
|---|---|---|---|---|---|---|---|---|
| **Edge code** | 100% | 100% | 100% | 99.8% | 31% | 0% | 0% | 0% |
| Edge code, strong repair | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 14% |
| Gap code | 98% | 69% | 62% | 51% | 50% | 47% | 40% | 24% |

Sixty flashes is about 1.6 ms. A longer blockage loses the whole burst, which is then sent again. The gap code does not spread its blocks, so it loses some to any long blockage but rarely all.

Blocks arriving with 1% of flashes lost, by timing wobble (`link/edge_limits.py`, 102 blocks per cell):

| Step | 30 ns | 60 ns | 100 ns | 150 ns | 250 ns | 400 ns |
|---|---|---|---|---|---|---|
| 0.2 us | 100% | 0% | 0% | 0% | 0% | 0% |
| 0.4 us | 100% | 100% | 0% | 0% | 0% | 0% |
| 0.6 us | 100% | 100% | 100% | 0% | 0% | 0% |
| 0.8 us | 100% | 100% | 100% | 100% | 0% | 0% |
| 1.0 us | 100% | 100% | 100% | 100% | 0% | 0% |
| 2.0 us | 100% | 100% | 100% | 100% | 98% | 97% |
| 4.0 us | 97% | 100% | 94% | 94% | 100% | 97% |

**A steadier beam goes faster.** With 30 ns of wobble or less, the edge code can use 0.2 us steps and reaches 291 kbit/s, 3.4 times on-off keying. It needs 293 fJ per bit at 20 ns of wobble and 345 fJ at 30 ns (99% of 600 blocks). The laptop app chooses this step by itself if the beam allows it.

**Slow lasers.** A laser that switches slowly makes each edge late, by an amount that depends on the light before it. If the light rises and falls exponentially, that delay follows exactly from the seen times. The app sends 12 known bursts at the start, learns the rise time, the fall time and the threshold, and moves every edge back. It keeps the fix only if it helps on bursts it did not learn from. Blocks arriving in a bright beam, by the time constant of the laser's switching (`link/edge_limits.py`, 60 blocks per cell, 80 for the gap code):

| Pattern | 3 us | 4 us | 5 us | 7 us | 9 us |
|---|---|---|---|---|---|
| Edge code, 0.4 us steps, no fix | 100% | 0% | 0% | 0% | 0% |
| Edge code, 0.4 us steps, learned | 100% | 100% | 95% | 2% | 0% |
| Edge code, 0.6 us steps, no fix | 100% | 100% | 0% | 0% | 0% |
| **Edge code, 0.6 us steps, learned** | 100% | 100% | 100% | 100% | 100% |
| Edge code, 1.0 us steps, learned | 100% | 100% | 100% | 100% | 100% |
| Gap code, 0.4 us steps | 100% | 85% | 11% | 0% | 0% |
| Gap code, 1.0 us steps | 100% | 100% | 100% | 30% | 0% |
| On-off keying | 100% | 100% | 100% | 100% | 100% |

At 0.3 to 2 us every pattern gets 100%. The gap code is shown without its own timing fix. With the threshold at 25% of the signal instead of 50%, the learned edge code still gets 100% up to 5 us at 0.6 us steps and wider, and nothing at 7 us, because the light no longer falls below the threshold between flashes.

**Wrong data.** The first version accepted 1 wrong block in the light test, at the dimmest settings. When a block has missing flashes, the repair can use up all its spare data, and then almost any guess fits. The decoder now always keeps 1 or 2 repair bytes to confirm the result. `link/edge_wrong.py` checks this on beams far too dim to use: of 6,480 blocks, 5,222 were rejected and none were wrong. No wrong candidate even reached the final check, which itself misses only 1 in 65,536.

## Repair for lost flashes

This section and the next three are about the gap code.


A lost flash merges two gaps into one long gap. The decoder finds the long gap, rebuilds both values from 8 spare gaps in every 63, and checks that they add up to the long gap it saw.

| Flashes lost | Blocks that arrive | Without repair |
|---|---|---|
| 0.5% | 100% | 72% |
| 1% | 99.2% | 52% |
| 2% | 98.2% | 26% |
| 3% | 94.2% | 13% |
| 5% | 80.0% | 3% |

Each row is 400 blocks at 1 us steps, sent four at a time, with 60 ns of wobble. The 0.6 us step gives the same or slightly better numbers. Messages of a single block (up to 36 bytes) arrive 98% of the time at 2% loss, and 69.5% at 5%. At 1 us steps, the spare gaps, sync gaps and block headers bring the speed from 106 to 86 kbit/s.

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
| 0.4 us | 205 fJ | 148 fJ |
| 0.6 us | 132 fJ | 77 fJ |
| 0.8 us | 132 fJ | 59 fJ |
| 1.0 us | 121 fJ | 50 fJ |

These use 200 blocks per point (`link/with_repair.py`), so they differ a little from the table above.

## Choosing the step

`talk.py` tests the beam at the start. It uses the edge code. It picks the steadiest step that gives at least 90% of the best speed.

Blocks arriving with 1% of flashes lost, by timing wobble, for the gap code. The edge code's table is above.

| Step | 30 ns | 60 ns | 100 ns | 150 ns | 250 ns | 400 ns |
|---|---|---|---|---|---|---|
| 0.4 us | 100% | 100% | 43% | 0% | 0% | 0% |
| 0.6 us | 100% | 100% | 99% | 65% | 0% | 0% |
| 0.8 us | 100% | 100% | 100% | 95% | 5% | 0% |
| 1.0 us | 99% | 99% | 99% | 99% | 65% | 0% |
| 2.0 us | 100% | 100% | 100% | 100% | 100% | 94% |
| 4.0 us | 100% | 100% | 100% | 100% | 100% | 100% |
| 10 us | 98% | 98% | 98% | 98% | 98% | 98% |

Each cell is 104 blocks. A 0.6 us step now takes about as much wobble as a 0.8 us step did before.

## Timing correction: neural network against a straight line

Both see how long each flash lasted and the gaps around it, learn from a known pattern, and correct when the flash was seen (`ml/experiment.py`). Error of a gap, in ns:

| Test | No correction | Straight line (5 numbers) | Neural network (369 numbers) |
|---|---|---|---|
| Bright | 57 | 57 | 57 |
| Dim | 78 | 59 | 59 |
| Very dim | 104 | 77 | 76 |
| Slow laser switch-on (assumed), bright | 113 | 59 | 59 |
| Slow laser switch-on (assumed), dim | 128 | 63 | 59 |

With the improved decoder, 98% or more of blocks arrive in every one of these tests even with no correction. The straight line is simpler and as good as the network, so it is the one to use. The network is worth another try on real flashes.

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

9. The laptop could mistake a leftover `READY` from the Pico for a recording, which spoiled the first burst after plugging in. It now skips it.
10. The first PPM test broke at 0.4 us steps, because its receiver could not choose between equally good positions. It now compares slightly shifted windows, and PPM's numbers improved.
11. The edge code's repair could accept a wrong block on a very dim beam. It now keeps one spare symbol to confirm a guess.
12. On-off keying lost about 0.8% of its bursts on the emulated Pico, because the recording stopped too early when a burst ended in eight or more zeros. That was unfair to it. The recording now covers the zeros, and the simulated beam starts as late as the emulated Pico does.
13. After the edge code's blocks were spread over the burst, one lost flash could spoil all of them at 2.0 and 4.0 us steps, because the loss could be put in the wrong gap. The decoder now tries the other gaps it fits, and keeps one only if more blocks open.
14. The edge code could survive 40 or 60 blocked flashes, but not 50. A frame has 48 flashes, so losing 50 looked like losing 2, although the gap was far too long for that. The decoder now rejects gaps that cannot fit.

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

The [build guide](../docs/build-guide.md) has pictures and a check for every step (`software/check_parts.py`). In short:

1. Put MicroPython 1.22 or newer on the Pico, then copy the three files in `software/pico/` to it with Thonny.
2. Join GP15 to GP16 with one wire and run `bench_test.py` in Thonny. It should print PASS.
3. Close Thonny, unplug the Pico and plug it back in. On the laptop, run `python talk.py` in `software/` and type a message.
4. Build the receiver. Put a red LED from the kit on GP15 (220 ohm resistor to GND), hold it against the sensor and repeat steps 2 and 3.
5. Swap in the laser and its driver, then repeat them again.
6. Block the beam with your hand. Everything must stop. If data still arrives, it is leaking through the wires and not the light, so move GP15's wires away from GP16's.
7. Run `python compare_codes.py --rounds 50 --note "distance, film, room light"` in `software/`. It sends all the patterns in turn and saves the numbers and some raw recordings in `measurements/`.
8. Run `python photo.py --file photo.jpg` to watch a photo arrive. Add `--slow 0.1` for filming.

The bench test prints the real timing wobble. That number decides how far the gaps can be tuned.

## Run the simulations again

- Edge code: in `software/`, run `python test_edgecode.py`. In `link/`, run `python edge_limits.py`, `python edge_blocked.py`, `python repair_amount.py` and `python edge_wrong.py` (one to two minutes each)
- Easiest: open `tests/check_our_results.ipynb` in Google Colab and choose Run all. It holds all the code it needs, runs the tests, and compares its numbers with ours. Run from an empty folder on 2026-12-29, 21 of 21 matched. It has not been run on Colab itself yet. After changing the code, rebuild it with `python tests/make_notebook.py`
- Emulator: in `emulator/`, run `npm install`, download the v1.22.0 Pico firmware (.uf2) from micropython.org, then `npx tsx run.ts <firmware.uf2> ../../software/pico/laser_link.py test_edge.py`
- Circuit: in `circuit/`, run `npm install`, then `node circuit.mjs driver` (or `power`, `light`, `laser`, `cap`)
- Repair code: in `software/`, run `python test_codec.py`
- Parts checker: in `software/`, run `python test_check_parts.py`
- Receiver, on-off keying, false flashes and blocked beams: in `software/`, run `python test_link.py`
- All patterns, no hardware: in `software/`, run `python compare_codes.py --demo`
- Laptop app with no hardware: in `software/`, run `python talk.py --demo --drop 2`
- Light needed: in `link/`, run `python with_repair.py` (about 3 minutes), `python fair_repair.py` and `python fair_light.py`, then `python chart.py`. For every pattern with error ranges, including PPM, run `python light_range.py` (about 13 minutes)
- Timing network: in `ml/`, run `python experiment.py` (about 2 minutes)
