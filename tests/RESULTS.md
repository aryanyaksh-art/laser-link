# Laser link test results (2026-12-26, updated 2026-12-30)

**On the real laser, 2026-12-31:** the edge code reached 334.3 kbit/s against 88.7 for on-off keying, 3.8 times as fast. All 850 blocks arrived and none were wrong: 150 of them at 334.3 kbit/s. It was one run of 50 bursts per code over a few cm, with about 14 ns of wobble, and one Pico and one clock for both ends. No burst out of 50 was lost, which means more than 92.9% arrive (95% range). Numbers: [`measurements/2026-12-31_183018.json`](../measurements/2026-12-31_183018.json).

Everything below is simulated: an emulated Pico running real MicroPython, a SPICE model of the circuit, and a noise model of the light. The readings from the real parts are in the [project log](../PROJECT_LOG.md). Speeds in kbit/s count laser time only, not the USB cable or the laptop's decoding.

**Correction, 2026-12-29.** Earlier versions said the gap code needs half the light per bit of on-off keying, and is 12 times faster than 64-PPM. Both are wrong. The first test judged on-off keying and PPM by one noisy look at each bit, and only let PPM place its flashes in 10 us steps. With a fair receiver, the gap code is faster than both but needs more light per bit than on-off keying.

## Results (simulated)

| Test | Result |
|---|---|
| Demo code (`tests/wokwi/main.py`) | Pass. Decodes "HI SPACE" |
| Full-speed code (`software/pico/laser_link.py`) on an emulated Pico | Pass. Messages from 0 to 251 bytes all correct |
| 2% of flashes blocked | Damaged packets rejected (29 of 60). Wrong data never accepted |
| Same loss with the new repair code (`software/codec.py`) | 98% of blocks arrive, up from 26%. Wrong data never accepted |
| Laptop app (`software/talk.py`) through the emulated Pico | Pass. Typed messages and a 1,500-byte file arrive at 0, 1 and 2% of flashes lost, with 40, 60 and 150 ns of wobble. The 1% run also had 2% false flashes |
| Laptop app with the edge code, through the emulated Pico | Pass. A 1,500-byte file at 1% of flashes lost arrived identical with 20, 45 and 60 ns of wobble. The app chose a different one of the three 0.2 us settings each time, by itself |
| Same app with 6% of flashes lost | Pass. It added more repair by itself. A 1,500-byte file lost 130 of 2,308 flashes and arrived identical, with nothing sent again |
| Bench test (`software/pico/bench_test.py`) on the emulated Pico | Pass. 400 of 400 flashes, 20 of 20 packets |
| Photo window (`software/photo.py`) with a simulated beam | Pass. 20,736 bytes, every byte matches |
| 60 ns of timing wobble added | 12 of 12 packets correct at the default setting |
| Laser driver | Pass. Laser stays off while the Pico boots |
| Receiver, 10k resistor, threshold at 1.0 V | Works from 0.14 mW to the full 5 mW. From 1 mW up the amplifier is at its limit, so keep some dimming film at hand |
| Receiver, dim light (an LED may be dim) | At 1.0 V it needs about 0.2 mW on the sensor. With the threshold at 0.6 V, 0.1 mW is enough, and it still works at 5 mW |
| Voltage reading for the build (GP26) on the emulated Pico | Pass. 1.00 V in, 1.00 V read |
| Room light | Works up to 50 uA of background current, fails at 100 uA. Keep it out of sunlight |
| Laser turn-on speed | First code: works if the laser's rise time constant is 3 us or less, fails at 5 us. The edge code now learns the switching and works to 9 us in a bright beam |

## Every pattern compared (simulated)

All use the same laser, sensor, noise and 60 ns of timing wobble. The edge code, on-off keying and PPM also share the same blocks and repair (`software/blocks.py`): 190 bytes, of which 169 are data, 16 are repair and 5 are the header. At 0.2 us steps a block is 210 bytes, with 189 of data. The gap code keeps its older 47-byte blocks, with 36 bytes of data, so its rows are not a like-for-like comparison. The light is never on or off for less than 10 us, because the laser is rated for 50 kHz. When a block fails, every receiver gets a second chance with its most doubtful readings: it treats them as missing, then tries 6 of them the other way (the gap code only does the second). Light per bit is the least at which 99% of blocks arrive, out of 612 at each brightness, or 1,200 for the gap code (`link/light_range.py`). The range shows how sure that is, going by 95% intervals at the light levels tested.

![Simulated speed against light per bit](link/comparison.png)

| Pattern, repair included | Speed (kbit/s) | Light per bit (fJ) | Range |
|---|---|---|---|
| On-off keying | 89 | 50 | 45 to 50 |
| Gap code, 1.0 us steps | 86 | 55 | 55 to 59 |
| Gap code, 0.8 us steps | 98 | 59 | 59 to 68 |
| Gap code, 0.6 us steps | 112 | 77 | 77 to 100 |
| Gap code, 0.4 us steps | 135 | 164 | 164 to 227 |
| Edge code, 1.0 us steps | 201 | 83 | 83 |
| Edge code, 0.8 us steps | 214 | 94 | 94 to 103 |
| Edge code, 0.6 us steps | 238 | 122 | 122 |
| Edge code, 0.4 us steps | 270 | 214 | 214 |
| **Edge code, 0.2 us steps, setting for 60 ns** | **288** | 365 | 365 to 418 |
| 16-PPM, 1.0 us steps | 102 | 59 | 59 |
| 16-PPM, 0.8 us steps | 111 | 76 | 67 to 76 |
| 16-PPM, 0.6 us steps | 123 | 101 | 101 |
| 16-PPM, 0.4 us steps | 137 | 202 | 202 |
| 16-PPM, 0.2 us steps | 146 | 313 | 313 |
| 32-PPM, 0.4 us steps | 137 | 162 | 162 to 180 |
| 64-PPM, 1.0 us steps | 64 | 38 | 38 |
| 64-PPM, 0.6 us steps | 92 | 60 | 60 to 68 |
| 64-PPM, 0.4 us steps | 118 | 128 | 128 |
| 4-PPM, 10 us steps | 44 | 34 | 34 |
| 64-PPM, 10 us steps | 8 | 15 | 13 to 15 |

- The light figures are for a receiver whose threshold is always at half the signal. Ours is fixed, and needs about 0.14 mW with any pattern.
- At 0.2 us steps, the edge code is 3.3 times as fast as on-off keying and needs 7.3 times the light per bit.
- At 0.4 us steps, it is 3 times as fast for 4.3 times the light.
- At 1.0 us steps, it is 2.3 times as fast for 1.7 times the light.
- The edge code is 1.8 to 2 times as fast as the best PPM that worked on the same light or less.
- 16-PPM at 0.2 us steps got the same repair for its finest bit as the edge code.
- With the same small blocks for everyone, the gap code was 79% faster than on-off keying at 0.4 us steps, and 13 to 19% faster than the best PPM at similar light. The bigger blocks were not built for it, so that lead is gone from this table.
- 64-PPM needs the least light by far. It is the better choice when light is scarce, as it is from deep space.
- On-off keying still needs less light than any gap code or edge code here.
- PPM was told when each burst starts, how late the light arrives, and the sender's clock. On-off keying was told the burst length. The gap code and the edge code work all of this out themselves.
- The edge code's test lets the start and the end of each flash wobble separately, 60 ns each. The other tests move a whole flash together. The edge code is tested that way too, in the wobble tables below.
- The PPM frames are long enough to keep flashes 20 us apart, as the laser needs. 8-PPM was not run: by arithmetic it is slower than 16-PPM at every step here.

**Update, 2026-12-29.** The gap code used to need 68, 96 and 159 fJ at 1.0, 0.8 and 0.6 us steps, and never reached 99% at 0.4 us. Two changes to the decoder fixed that. It rounds each flash to one shared time grid instead of rounding each gap, which has the timing error of two flashes. And it uses the second chance above, which also took on-off keying from 57 to 51 fJ.

**Bigger blocks, 2026-12-29.** Only 76% of the bits used to be data: 11% went to headers and 13% to repair. Blocks of 190 bytes share one header over 161 bytes of data, and a long repair code does more with less, so 85% is now data. One flash and the gap after it hold exactly one byte, so a lost flash damages only two bytes. That took the edge code from 232 to 257 kbit/s at the same light. On-off keying got the same blocks and went from 76 to 85.

**Better use of each edge, 2026-12-30.** Three changes took the edge code from 257 to 288 kbit/s:

1. *Data in the place, not the length.* The data used to be the length between two edges, so one misread edge spoiled two lengths. Now it is where each edge lands on the time grid, counted round and round in 16 places. One misread edge spoils one value, and a lost flash one byte.
2. *Less repair.* Because less goes wrong, 16 repair bytes a block do the job of 24. That gives 270 kbit/s at 0.4 us steps. On-off keying and PPM got the same cut, and on-off keying went from 85 to 89.
3. *A finest bit with its own repair.* At 0.2 us steps every edge has 32 places instead of 16. With 60 ns of wobble the extra bit is often misread, so it is protected by its own code, an LDPC code read from how sure each edge is (`software/finebit.py`). Once that bit is known, the places left to choose from are 0.4 us apart, which is safe.

The first version of the third change gave 299 kbit/s, but it ran too close to the limit. The light test moves the start and the end of each flash separately. When both ends move together, as they may on a real laser, it lost about 4% of blocks at 60 ns of wobble, and 63% at 65 ns. With more repair for the finest bit, 100% and 94% arrive (210 blocks each). It also needs less light: 365 fJ per bit instead of 503.

The cost: with 16 repair bytes a blocked beam is survived for about 40 flashes in a row, down from 60. The link goes back to 24 or 40 bytes by itself on a beam that loses more.

**Is 16 fair to on-off keying?** Yes, at the losses compared here. It gives on-off keying its best speed with no flashes lost (89 kbit/s against 84 with 24 bytes) and with 1% lost (98% of blocks arrive, about 87 kbit/s, against 84). With 2% lost it does better with 24 (93% of blocks against 55%, about 79 kbit/s), while the edge code still gets every block through with 16. Each figure is 600 blocks.

**Is plain on-off keying a strong enough opponent?** It is the ordinary way, but not the fastest known code. CDs, DVDs and hard disks cut time into finer cells, and keep the light from changing twice too soon. So the comparison now also runs the (2,7) code from hard disks, with the same 10 us rule, blocks and repair (`software/runlength.py`). EFMPlus, the code of DVDs, has the same speed. Simulated, 14 ns of wobble:

| Code | Speed | The edge code at 334 is |
|---|---|---|
| Plain on-off keying | 89 kbit/s | 3.8 times as fast |
| Run-length code (2,7) | 133 kbit/s | 2.5 times as fast |

With 1% of flashes lost, 100% of the run-length code's blocks arrive, and 94% of on-off keying's (120 blocks each). It has not run on the real laser yet. The edge code belongs to the same family, with much finer steps. At 0.2 us steps no code can pass 416 kbit/s, even without noise or repair (`python link/stronger_onoff.py`).

**What if the laser can go faster than 10 us?** In simulation all gain, and the edge code the least. It is 3 times as fast as on-off keying at 5 us and 1.9 times at 2 us, and 2 and 1.3 times as fast as the run-length code. The table is in [what to measure next](../docs/next-measurements.md#shorter-flashes-in-simulation).

The same comparison on the emulated Pico (`software/compare_codes.py`, 60 ns wobble):

| Pattern, repair included | No flashes lost | 1% of flashes lost | Laser on per bit |
|---|---|---|---|
| On-off keying | 88.7 kbit/s, 75 of 75 | 86.3 kbit/s, 73 of 75 | 5.6 us |
| Gap code, 1.0 us steps | 86.2 kbit/s, 100 of 100 | 85.5 kbit/s, 100 of 100 | 2.3 us |
| Gap code, 0.4 us steps | 135.6 kbit/s, 100 of 100 | 135.5 kbit/s, 100 of 100 | 2.3 us |
| Edge code, 1.0 us steps | 200.3 kbit/s, 75 of 75 | 200.2 kbit/s, 75 of 75 | 2.5 us |
| Edge code, 0.2 us steps | 288.4 kbit/s, 75 of 75 | 288.5 kbit/s, 75 of 75 | 1.7 us |

Each column joins two runs. The counts are blocks: 169 bytes of data each, 189 at 0.2 us steps, or 36 for the gap code.

The gap code and the edge code keep the laser on for less time per bit, but need a brighter beam to time each flash, so their total light per bit is higher at the dimmest usable setting. Numbers are in `emulator/compare_no_loss.json` and `compare_1pct_loss.json`.

Sending data in the gap between pulses is a known idea, called digital pulse interval modulation (DPIM). Ghassemlooy et al. (1998) found that it carries more than PPM for the same bits per symbol, with slightly more errors. Those studies make each flash as short as one time step. Our laser cannot do that: its flash is 10 us and the steps are about 1 us, so each flash uses more light than the timing needs. That is why DPIM needs more light than on-off keying here. The original part of this project is tuning the gaps to the measured limits of cheap hardware.

## Edge code: both edges of every flash (simulated)

The gap code keeps every flash at 10 us, so only the start of a flash carries data. The edge code (`software/edgecode.py`) uses the end as well. Each flash and each dark gap lasts 10 us plus 0 to 15 steps, and the place where it ends holds 4 bits (5 at 0.2 us steps). A frame is one extra long flash, then 95 lengths. A block is 4 frames long, and a burst holds 3 blocks. They take turns, one byte each, so every block is spread over the whole burst.

The Pico needs no changes, because it already takes a separate length for every flash. The laptop app now uses the edge code.

This is a known idea too. Ghassemlooy et al. (1996) called it digital pulse interval and width modulation (DPIWM). CDs also store data in the lengths between edges. Our part is the fit to this laser, the repair and the automatic speed.

Lost and false flashes, 300 blocks a row at 60 ns of wobble (`software/test_edgecode.py`):

| What happens | Step | Repair bytes | Blocks that arrive |
|---|---|---|---|
| 1% or 2% of flashes lost | 0.4 us | 16 | 100% |
| 5% of flashes lost | 0.4 us | 24 | 100% |
| 7% of flashes lost | 0.4 us | 40 | 100% |
| 2% of flashes lost | 0.2 us | 16 | 100% |
| 5% of flashes lost | 0.2 us | 24 | 100% |
| 2% of flashes lost | 1.0 us | 16 | 100% |
| 4 false flashes per burst | 0.4 us | 16 | 100% |
| 2 false flashes and 1% lost | 0.2 or 0.4 us | 16 | 100% |
| Every flash looks 1.1 us too long | 0.2 or 0.4 us | 16 | 100% |
| Every flash looks 0.9 us too short | 0.6 us | 16 | 100% |

**How much repair?** `link/repair_amount.py` tried seven amounts at 0.2 us steps (300 blocks per cell):

| Repair bytes in 210 | Speed (kbit/s) | 2% lost | 5% lost | 8% lost | 40 blocked | 40 blocked and 1% lost | 60 blocked |
|---|---|---|---|---|---|---|---|
| 12 | 295 | 100% | 73% | 14% | 0% | 0% | 0% |
| **16, the usual amount** | **288** | 100% | 96% | 50% | 99% | 51% | 0% |
| 20 | 282 | 100% | 99.7% | 85% | 100% | 99% | 15% |
| **24, more** | 276 | 100% | 100% | 98% | 98% | 97% | 73% |
| 32 | 263 | 100% | 100% | 100% | 98% | 96% | 66% |
| **40, strong** | 250 | 100% | 100% | 100% | 100% | 100% | 68% |
| 48 | 238 | 100% | 100% | 100% | 99% | 99% | 70% |

The app uses 16. It changes to 24 by itself when the beam test loses more than 1.5% of flashes, and to 40 above 4.5%. At 60 blocked flashes the finest bit is what fails, so more repair bytes stop helping at 0.2 us steps.

**Blocked beams.** Share of blocks that arrive on the first try when something blocks the beam for a number of flashes in a row (`link/edge_blocked.py`, 600 blocks per cell, 800 for the gap code):

| Flashes blocked in a row | 6 | 20 | 40 | 50 | 60 | 70 | 80 | 100 | 120 |
|---|---|---|---|---|---|---|---|---|---|
| **Edge code, 0.2 us** | 99.5% | 100% | 99% | 0% | 0% | 0% | 0% | 0% | 0% |
| Edge code, 0.2 us, 24 repair bytes | 100% | 100% | 100% | 99.5% | 74% | 16% | 0% | 0% | 0% |
| Edge code, 0.4 us | 100% | 100% | 99% | 0% | 0% | 0% | 0% | 0% | 0% |
| Edge code, 0.4 us, 24 repair bytes | 100% | 100% | 100% | 100% | 99.7% | 51% | 0% | 0% | 0% |
| Edge code, 0.4 us, 40 repair bytes | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 28% |
| Gap code | 98% | 69% | 62% | 58% | 51% | 50% | 47% | 40% | 24% |

Forty flashes is about 1 ms. The day before, 60 were survived with the usual repair, which was then 24 bytes. A longer blockage loses the whole burst, which is then sent again. The gap code does not spread its blocks, so it loses some to any long blockage but rarely all.

Blocks arriving with 1% of flashes lost, by timing wobble (`link/edge_limits.py`, 102 blocks per cell):

| Step | 30 ns | 45 ns | 60 ns | 100 ns | 150 ns | 250 ns | 400 ns |
|---|---|---|---|---|---|---|---|
| 0.2 us, finest bit 88% data | 100% | 21% | 0% | 0% | 0% | 0% | 0% |
| 0.2 us, 72% data | 100% | 100% | 0% | 0% | 0% | 0% | 0% |
| 0.2 us, 27% data | 100% | 100% | 100% | 0% | 0% | 0% | 0% |
| 0.4 us | 100% | 100% | 100% | 0% | 0% | 0% | 0% |
| 0.6 us | 100% | 100% | 100% | 100% | 0% | 0% | 0% |
| 0.8 us | 100% | 100% | 100% | 100% | 100% | 0% | 0% |
| 1.0 us | 100% | 100% | 100% | 100% | 100% | 0% | 0% |
| 2.0 us | 100% | 100% | 100% | 93% | 98% | 97% | 93% |
| 4.0 us | 97% | 98% | 98% | 91% | 98% | 98% | 98% |

The same when both ends of a flash move together:

| Step | 30 ns | 45 ns | 60 ns | 100 ns | 150 ns | 250 ns | 400 ns |
|---|---|---|---|---|---|---|---|
| 0.2 us, finest bit 88% data | 100% | 6% | 0% | 0% | 0% | 0% | 0% |
| 0.2 us, 72% data | 100% | 100% | 0% | 0% | 0% | 0% | 0% |
| 0.2 us, 27% data | 100% | 100% | 100% | 0% | 0% | 0% | 0% |
| 0.4 us | 100% | 100% | 100% | 29% | 0% | 0% | 0% |
| 0.6 us | 100% | 100% | 100% | 100% | 19% | 0% | 0% |
| 0.8 us | 100% | 100% | 100% | 100% | 100% | 0% | 0% |
| 1.0 us | 100% | 100% | 100% | 100% | 100% | 23% | 0% |
| 2.0 us | 98% | 95% | 100% | 100% | 100% | 100% | 95% |
| 4.0 us | 98% | 95% | 100% | 96% | 98% | 98% | 93% |

**A steadier beam goes faster.** The 0.2 us step has three settings, which differ in how much of the finest bit is data and how much is its repair. The laptop app tests the beam and picks one by itself.

| Finest bit | Good up to | Speed | Light per bit |
|---|---|---|---|
| 88% data | about 35 ns of wobble | 334 kbit/s, 3.8 times on-off keying | 300 fJ or less at 20 ns, 345 fJ at 30 ns |
| 72% data | about 45 ns | 322 kbit/s | 468 fJ at 45 ns |
| 27% data | about 60 ns | 288 kbit/s | 365 fJ at 60 ns |

Light is the least at which 99% of blocks arrive, out of 600 at each brightness (612 for the last row).

**Slow lasers.** A laser that switches slowly makes each edge late, by an amount that depends on the light before it. If the light rises and falls exponentially, that delay follows exactly from the seen times. The app sends 12 known bursts at the start, learns the rise time, the fall time and the threshold, and moves every edge back. It keeps the fix only if it helps on bursts it did not learn from. Blocks arriving in a bright beam, by the time constant of the laser's switching (`link/edge_limits.py`, 60 blocks per cell, 80 for the gap code):

| Pattern | 2 us | 3 us | 4 us | 5 us | 7 us | 9 us |
|---|---|---|---|---|---|---|
| Edge code, 0.2 us steps, learned | 95% | 90% | 20% | 0% | 0% | 0% |
| Edge code, 0.4 us steps, no fix | 100% | 93% | 0% | 0% | 0% | 0% |
| Edge code, 0.4 us steps, learned | 100% | 100% | 100% | 92% | 8% | 0% |
| Edge code, 0.6 us steps, no fix | 100% | 100% | 97% | 0% | 0% | 0% |
| **Edge code, 0.6 us steps, learned** | 100% | 100% | 100% | 100% | 100% | 100% |
| Edge code, 1.0 us steps, learned | 100% | 100% | 100% | 100% | 100% | 100% |
| Gap code, 0.4 us steps | 100% | 100% | 85% | 11% | 0% | 0% |
| Gap code, 1.0 us steps | 100% | 100% | 100% | 100% | 30% | 0% |
| On-off keying | 100% | 100% | 100% | 100% | 100% | 100% |

At 0.3 and 1 us every pattern gets 100%. The 0.2 us step needs a laser that switches in about 1 us, and the beam test picks a wider step for a slower one. The gap code is shown without its own timing fix. With the threshold at 25% of the signal instead of 50%, the learned edge code still gets 100% up to 5 us at 0.6 us steps and wider, and nothing at 7 us, because the light no longer falls below the threshold between flashes.

**Wrong data.** The first version accepted 1 wrong block in the light test, at the dimmest settings. When a block has missing flashes, the repair can use up all its spare data, and then almost any guess fits. The decoder now always keeps 1 or 2 repair bytes to confirm the result. `link/edge_wrong.py` checks this on beams far too dim to use: of 9,720 blocks, 6,735 were rejected and none were wrong. One wrong candidate reached the final check, which caught it. That check itself misses only 1 in 65,536.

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
| 0.8 us | 121 fJ | 59 fJ |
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

## Both pages at random (simulated)

`python software/stress_pages.py` uses the sending and the listening page like a clumsy person would: texts, files and pictures at every setting, up to 60% of bursts lost, cables pulled out, the laser moved, and the laser button. On 2027-01-02:

| | Sent | Arrived | Wrong |
|---|---|---|---|
| First runs, 3 times 9 minutes | 703 | 695 | 0 |
| After the fix below, 2 times 8 minutes | 527 | 527 | 0 |

The 8 that got lost were one bug. If the laser was moved after a message at `safe`, the listener mixed what it had learned before with the new training, and a message at `faster` or `fastest` could not be read at all. Now it learns from the newest training only. The browser page had the same bug and got the same fix.

## The browser page

[`web/`](../web) sends and listens from a browser. Checked on 2027-01-02, **not yet on the real Picos**.

| Test | Result |
|---|---|
| Same bursts as the Python, flash for flash (`web/test_web.py`) | Pass. 3,781 of 3,781, at all five settings and `auto`, with spare parts, repeated training, and messages sent up to six times over |
| Same answer as the Python to odd messages: parts that change size, or a last part that could have more than one length | Pass. 191 messages the same. 182 came whole, and none came out wrong |
| Python to the page and the page to Python, with 30% of the message's bursts lost, in simulated light | Pass. Text, a picture and a file arrived whole both ways at all five settings and `auto`. The longest file was 90,000 bytes |
| Same answer as the Python on damaged bursts: flashes lost, blocked, false, or cut off at the ends | Pass. 250 of 250. In a longer run 4,799 of 4,800: one burst at the edge of what can be read was read by the page and not by the Python, and was right |
| Same holes filled from spare parts as the Python, in any order, with parts twice, and with wrong ones | Pass. 180 messages, of 1 to 260 parts |
| Same messages heard as the Python, with 0, 2 and 5% of flashes lost and two clocks that disagree | Pass. 21 of 21 runs, and 4 of 4 with a bumped laser in the middle |
| Same picture message as the Python from the same pixels, and the same JPEG back, byte for byte, whole, with pieces missing and with nonsense in them | Pass. 40 pictures packed, 371 drawn |
| Same file message and same safe file names as the Python | Pass. 12 files, and 217 messages made to cause trouble |
| From one Chrome window to another, with stand-in Picos (`web/test_page.mjs`) | Pass. Text, pictures and files, also with 5% of flashes lost, a card in the beam, light too shaky to read, a Pico pulled out in the middle or not answering, old Pico files, Picos with the files from before the two finest settings, two Picos and two pages on one computer, 5,000 letters, Arabic, Hindi and emoji, keyboard only, a speed changed between messages, copying a message, and no internet |
| A picture with a third of its bursts lost | Pass. Spare parts filled every hole |
| A picture with a card in the beam part of the time, and all its spare parts blocked | Pass. Every 16 x 16 square was either the one that was sent or dark. Sending again filled in the rest |
| Every state of the page at six window sizes, from a phone to a big screen, and zoomed to 400% | Pass. Nothing is cut off or overlaps |
| The same with two emulated Picos running the real Pico program, 2% of flashes lost, 30 ns of wobble | Pass. 7 short messages, one of 1,000 characters, a picture, and a file of 1,500 bytes |
| All five settings with the emulated Picos, 2% of flashes lost, 4 ns of wobble | Pass |
| A file of 5,000 bytes at `auto` with the emulated Picos, 2% of flashes lost | Pass. Arrived byte for byte, with 4 ns of wobble and with 150 ns, where the fast try cannot be read |
| Emulated Picos with the wrong files: the very first Laser Link files, the ones from before the two finest settings, and no program at all | Pass. The page names what is wrong and the command that fixes it. The second kind still sends at `safe` |
| Text, a picture and a file with every flash blocked | Pass. Nothing was shown |
| The laser after a double click on its button, and after clicks while a message starts (stand-in Picos) | Pass, after a fix. **Before it, a double click on "Turn laser off" left the laser on while the page said it was off** |
| A review of the code by a separate AI agent that did not write it | 11 faults found and reproduced, all fixed. Each now has a test |
| Turning the laser off, with the real Pico program on an emulated Pico | Pass. It went off every time and stayed off for the half second we watched. Longest wait: 0.23 s after closing the page while aiming (11 times), 0.08 s after closing it in the middle of a file (12 times), and 0.23 s after a double click on "Turn laser off" (11 times) |
| Texts of 10,000 and 90,000 letters, in a laptop-sized and a phone-sized window (stand-in Picos) | Pass. 20-pixel letters in lines of at most 680 pixels, one scroll bar, and the whole text arrives. The page never stood still for more than 0.07 s. It was 0.5 s at 9,990 letters before a fix |

- **Speed:** reading keeps up with the light at every setting, measured at the most wobble each one takes. Simulated light, 30,000 bytes, decoding alone in Node on our laptop:

  | Setting | Wobble | Burst lasts | Reading it takes | With 2% of flashes lost |
  |---|---|---|---|---|
  | `safe` | 200 ns | 21 ms | 2.0 ms | 2.0 ms |
  | `quick` | 60 ns | 16 ms | 2.0 ms | 2.2 ms |
  | `fast` | 35 ns | 16 ms | 2.9 ms | 3.5 ms |
  | `faster` | 20 ns | 16 ms | 4.8 ms | 13.9 ms |
  | `fastest` | 9 ns | 16 ms | 6.6 ms | 9.3 ms |

  The slowest single burst took 0.13 s, and the page was never more than 0.2 s behind, also at `auto` with 150 ns of wobble, where the fast try cannot be read. The USB cable and a slower computer add to this.
- Getting a picture ready takes up to about 0.2 s, and drawing it from what has arrived 1 to 2 ms, also in Node.
- The stand-in and emulated Picos replace the browser's USB connection too. The browser's own list of Picos has not been tried.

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
15. The first version of the 0.2 us step passed every test that moved the two ends of a flash separately, but lost 4% of blocks when they moved together. It now has more repair, and a test for this case.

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

Follow the [build guide](../docs/build-guide.md). It has pictures and a check for every step (`software/check_parts.py`), and ends with the first real measurement.

`software/pico/bench_test.py` is a second check of the timing. Run it in Thonny with a wire or a working beam between GP15 and GP16. It prints the real timing wobble, which decides how far the gaps can be tuned.

## Run the simulations again

- Edge code: in `software/`, run `python test_edgecode.py`. In `link/`, run `python edge_limits.py`, `python edge_blocked.py`, `python repair_amount.py` and `python edge_wrong.py` (one to two minutes each)
- Easiest: open `tests/check_our_results.ipynb` in Google Colab and choose Run all. It holds all the code it needs, runs the tests, and compares its numbers with ours. Run from an empty folder on 2027-01-02, 21 of 21 matched. It has not been run on Colab itself yet. After changing the code, rebuild it with `python tests/make_notebook.py`
- Emulator: in `emulator/`, run `npm install`, download the v1.22.0 Pico firmware (.uf2) from micropython.org, then `npx tsx run.ts <firmware.uf2> ../../software/pico/laser_link.py test_edge.py`
- Browser page: `python web/test_web.py` and `node web/test_page.mjs`. For emulated Picos, start `two.ts` in `emulator/` with `--ppm=60 --jitter=30 --drop=0.02`, wait until both say ready, then add `--emulated`. For every setting use `--jitter=4` and `--emulated=fine`. For `auto` use `--jitter=4` or `150` and `--emulated=auto`. For a blocked beam use `--drop=1` and `--emulated=blocked`
- Circuit: in `circuit/`, run `npm install`, then `node circuit.mjs driver` (or `power`, `light`, `laser`, `cap`, `wire`)
- Repair code: in `software/`, run `python test_codec.py`
- Both pages at random, as long as you like: in `software/`, run `python stress_pages.py --minutes 10`
- Parts checker: in `software/`, run `python test_check_parts.py`
- Receiver, on-off keying, false flashes and blocked beams: in `software/`, run `python test_link.py`
- All patterns, no hardware: in `software/`, run `python compare_codes.py --demo`
- Laptop app with no hardware: in `software/`, run `python talk.py --demo --drop 2`
- Light needed: in `link/`, run `python with_repair.py` (about 3 minutes), `python fair_repair.py` and `python fair_light.py`, then `python chart.py`. For every pattern with error ranges, including PPM, run `python light_range.py` (about 13 minutes)
- Timing network: in `ml/` (top folder), run `python experiment.py` (about 2 minutes)
