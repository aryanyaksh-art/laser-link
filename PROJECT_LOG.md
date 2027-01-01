# Project log: Optical communications (TKS Create)

**Project:** a $150 laser data link that carries data in the timing of its flashes.  
**Log runs:** 2026-11-21 (Day 1) to 2027-01-09, the deadline.  
**Format per day:** what we did, what we learned, decisions, next.

---

## Tools and parts

### Software

**Programming the Pico**
- [MicroPython for Pico](https://micropython.org/download/RPI_PICO/): easiest way to start
- [Arduino-Pico core](https://github.com/earlephilhower/arduino-pico): Arduino-style C++ for faster code
- [Pico SDK (C/C++)](https://github.com/raspberrypi/pico-sdk): full speed, for precise pulse timing
- [Pico documentation](https://www.raspberrypi.com/documentation/microcontrollers/): includes PIO, the Pico's timing hardware (8 ns steps at 125 MHz)
- [RP2040 datasheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf): PIO chapter for pulse generation

**Code editors**
- [Thonny](https://thonny.org/): simple editor for MicroPython
- [VS Code](https://code.visualstudio.com/) + [Raspberry Pi Pico extension](https://marketplace.visualstudio.com/items?itemName=raspberry-pi.raspberry-pi-pico)

**Laptop analysis (Python)**
- [Python](https://www.python.org/)
- [NumPy](https://numpy.org/): math on the measured data
- [Matplotlib](https://matplotlib.org/): the graphs, including the bits-per-photon plot
- [SciPy](https://scipy.org/): signal processing and curve fitting
- [Jupyter](https://jupyter.org/): notebooks to keep experiments organized
- [pySerial](https://pyserial.readthedocs.io/): read data from the Pico over USB
- [reedsolo](https://pypi.org/project/reedsolo/): Reed-Solomon error correction

**Measuring signals**
- [PulseView (sigrok)](https://sigrok.org/wiki/PulseView): free software for cheap logic analyzers
- [Saleae Logic](https://www.saleae.com/downloads/): alternative logic analyzer software

**Circuit design**
- [LTspice](https://www.analog.com/en/resources/design-tools-and-calculators/ltspice-simulator.html): check the photodiode amplifier before building it
- [KiCad](https://www.kicad.org/): schematics for the build guide

**Mounts and enclosures**
- [Tinkercad](https://www.tinkercad.com/): quick 3D models for printed mounts
- [FreeCAD](https://www.freecad.org/): more precise parts

**Sharing**
- [GitHub](https://github.com/): code, schematics and build guide
- [DaVinci Resolve](https://www.blackmagicdesign.com/products/davinciresolve): free video editing

### Hardware (target: under $150)

| Part | Approx. cost | Where to look |
|---|---|---|
| 2× Raspberry Pi Pico (TX and RX) | ~$8–10 | [Raspberry Pi Pico](https://www.raspberrypi.com/products/raspberry-pi-pico/) |
| Red laser diode module, 5 mW 650 nm | ~$5–10 | [Adafruit search](https://www.adafruit.com/?q=laser+diode) |
| Logic-level MOSFET (laser driver) | ~$2 | [DigiKey search](https://www.digikey.com/en/products/result?keywords=logic%20level%20mosfet%20to-92) |
| Fast PIN photodiode (e.g. SFH 213) | ~$2–5 | [DigiKey search](https://www.digikey.com/en/products/result?keywords=SFH%20213) |
| Fast op-amp for the receiver amplifier | ~$3–8 | [DigiKey search](https://www.digikey.com/en/products/result?keywords=transimpedance%20op%20amp) |
| Red bandpass filter or red acrylic | ~$5–15 | [Edmund Optics filters](https://www.edmundoptics.com/c/optical-filters/615/) |
| Lenses (magnifier, old camera lens) | ~$0–20 | Reuse what you have |
| Cheap logic analyzer (8-channel) | ~$10–15 | Works with PulseView |
| Breadboard, jumpers, resistors, capacitors | ~$15 | Any electronics shop |
| Aluminum (heat sink, mounts, rigid base) | ~$0–10 | Scrap or hardware store |
| Matte black tube (PVC, card, paint) | ~$5 | Hardware store |
| Tinted film or sunglasses (to dim the beam) | ~$0–5 | Reuse |
| Laser safety glasses (for 650 nm) | ~$10–15 | Rated for your laser wavelength |
| Tripod or adjustable mount | ~$0–15 | Reuse or 3D print |
| **Oscilloscope** | Borrow | School or university lab |

---

## Day 1: Sat 2026-11-21

**Did**
- Picked the topic: optical and quantum communications, sending data from satellites to Earth faster.
- Decided to build real hardware, not a simulation.
- Set a hard budget of $150 (dropped an earlier ~$2,900 multi-wavelength design).
- Chose the focus: raw speed, measured as bits per photon.
- Chose the angle: a custom pulse-pattern codebook, tuned to our own hardware and tested against on-off keying and standard pulse-position modulation (PPM) on the same hardware.
- Researched the field and downloaded three papers (see `papers/`).
- Wrote summaries (`docs/paper-summaries.md`) and four outreach drafts (`OUTREACH_DRAFTS.md`).

**Learned (takeaways from the papers)**
1. Bits per photon is the metric: how much data each bit of light carries.
2. There's a hard ceiling of about 10 bits per photon at low background noise (log2(1 + 1/n_b), with n_b = 0.001).
3. Timing beats on/off. Pulse-position modulation (PPM) puts data in when a pulse arrives, and real deep-space missions use it.
4. Background light lowers the ceiling, so blocking stray light directly improves performance.
5. Pulses need to be strong enough to stand out clearly above the background.
6. The receiver matters as much as the transmitter. A smarter decoder gains performance with no new hardware.
7. Simple decoders can work well. Lookup tables and small memory get close to the best results, so a Pico can run one.
8. NASA's Psyche mission uses 128-slot PPM, which shows the method works in real space links.
9. The principle works at any scale. We test it by dimming our beam and comparing energy per bit.

**Decisions**
- Budget: $150 max.
- Hardware plan: Raspberry Pi Pico, laser diode + MOSFET driver, fast photodiode + amplifier, lenses, aluminum heat sink and mounts, optional servo pointing.
- Biggest need: access to an oscilloscope.

**Next (Day 2)**
- Read the Banaszek paper (abstract, introduction, conclusion first).
- Fill in and send outreach draft 1 (TKS mentor or teacher) to ask for oscilloscope access and a laser safety review.
- Start the pulse design.

---

## Day 2: [date]

**Did**

**Learned**

**Decisions**

**Next**

---

## Day 36: Sat 2026-12-26

**Did**
- Finalized the parts list: $97.21 CAD with shipping. Not ordered yet.
- Tested the design in simulation before buying anything: the code on an emulated Pico, the circuit, and the light signal. Full results are in `tests/RESULTS.md`.
- Compared our pulse pattern with on-off keying and PPM under the same simulated conditions.
- Wrote the Pico program (`software/pico/`) and a laptop app (`software/talk.py`) that sends typed messages and files.
- Added repair for lost flashes (`software/codec.py`).

**Learned**
1. The best pattern puts data in the gap between flashes. Each gap carries 6 bits.
2. Without repair data, it runs at 106 kbit/s, against 92 for on-off keying (15% faster), and needs half the light per bit. **Corrected on Day 39: the light claim is wrong. It needs more light per bit, not less.**
3. 64-slot PPM needs half as much light per bit as ours, but ours is 12 times faster. **Corrected on Day 39: against PPM with finer steps, ours is about 1.6 times faster.**
4. Sending data in the gaps is a known idea, called DPIM. Our part is tuning it to the measured limits of cheap hardware.
5. Repair works. With 2% of flashes lost, 97.5% of blocks arrive, up from 26%. No wrong data was accepted.
6. Repair costs speed: a full block drops from 106 to 84 kbit/s.
7. Python alone is too slow to feed the laser, so the Pico's DMA hardware does it.

**Decisions**
- Use the gap code: 6 bits per gap, 1 µs steps, 10 µs flashes.
- Use one Pico to both send and receive.
- Drive the laser with two 2N2222 transistors, because it needs a 5 V signal and the Pico gives 3.3 V.
- Use a 10k resistor with 22 pF in the receiver. A 100k resistor alone gave false flashes.

**Next**
- Order the parts.
- Put the code on the real Pico and test it with one wire, then an LED, then the laser.
- Measure the real timing wobble and tune the gaps to it.

---

## Day 38: Mon 2026-12-28

**Did**
- Started ordering the parts.
- Found and fixed a bug in the lost-flash repair (`software/codec.py`), and added a test for it.
- Made a visualization of the link and the results so far.
- Made the gap steps adjustable. The laptop app now tests the beam and picks the fastest step that works.
- Designed and trained a small neural network to correct flash timing (`ml/`).
- Outlined the Medium article and paper (`docs/article-outline.md`).

**Learned**
- Short messages were the weak spot. At 2% loss, one-block messages arrived 85.5% of the time. After the fix it is 98%, with no wrong data accepted (simulated).
- With repair on and 0.6 µs steps, the link runs at 112 kbit/s. That is 22% faster than on-off keying without repair, with 35% less light per bit (simulated). **Corrected on Day 39: the light claim is wrong.**
- The neural network works, but a straight-line fit does as well. In very dim light either one takes blocks arriving from 59% to 99% at the fastest setting (simulated).

**Decisions**
- Finish by January 9.
- Use the straight-line timing fix, and try the network again on real flashes.

**Next**
- Make the Pico record when each flash ends, so the timing fix can be used.
- Write on-off keying for the real laser, for a fair comparison.
- When the parts arrive: one-wire test, then LED, then laser (steps in `tests/RESULTS.md`).

---

## Day 39: Tue 2026-12-29

**Did**
- Had the whole project reviewed for weak spots, then checked each finding.
- Retested the light claim with a fair receiver. It was wrong, so it is now corrected in every file and the chart is redrawn.
- Rebuilt the decoder so it survives false flashes and blocked beams (`software/codec.py`).
- The Pico now records the whole sensor signal, up to 25 million samples a second, and the laptop finds the flashes (`software/receive.py`).
- Added the straight-line timing fix to the laptop app (`software/link.py`).
- Wrote on-off keying for the same laser, with the same repair code (`software/onoff.py`), and a program that tests both in turn and saves the results (`software/compare_codes.py`).
- Made a window that shows a photo arriving over the laser, block by block (`software/photo.py`).
- Measured error ranges for the light figures, with 1,200 blocks at each brightness (`tests/link/light_range.py`).
- Built a notebook that lets a reviewer rerun our results in a browser (`tests/check_our_results.ipynb`). From an empty folder, 18 of 18 numbers matched.
- Organized the project and put it on GitHub, with a README and automatic tests.
- Added a second test suite (`software/test_link.py`) and reran every test on emulated Picos.

**Learned** (all simulated)
1. With the same repair code on both, the gap code runs at 112 kbit/s against 76 for on-off keying. That is 48% faster.
2. It pays for that with light: 159 fJ per bit against 57. At 1 µs steps it is 14% faster for 1.2 times the light.
3. The first comparison was unfair because it judged on-off keying by one noisy look at each bit. Averaging over the whole bit cut the light it needs to a quarter.
4. Using the whole flash instead of its first edge cuts the light our code needs by 30 to 50%.
5. One false flash per burst used to leave 41% of blocks. Now all of them arrive.
6. The receiver needs 0.14 mW of light, not 0.1.
7. A long test found that the Pico ran out of usable memory after a few dozen bursts. Setting the memory aside once at start-up fixed it.

**Decisions**
- The story is now "faster for cheap lasers that can only flash so often". No claims about needing less light.
- When light is scarce, 64-PPM is the better pattern. Say so in the article.
- Every speed we quote counts laser time only.
- No fixed work for each day. Do as much as possible daily and log it.

**Next**
- When the parts arrive, follow the steps in `tests/RESULTS.md`: one wire, LED, laser, then the blocked-beam check.
- Run `compare_codes.py` on the real laser. That result decides the headline.
- Read the two DPIM papers listed in `docs/article-outline.md`.

### Overnight

**Did**
- Improved the decoder (`software/codec.py`). It rounds every flash to one shared time grid, and gives the most doubtful flashes a second try. On-off keying got the same second try, to keep the test fair.
- Tested PPM on the same laser model, with the same repair code (`tests/link/ppm_repair.py`). It covers 4, 16, 32 and 64 positions.
- Remeasured every pattern with 1,200 blocks at each brightness (`tests/link/light_range.py`).
- Made a picture build guide (`docs/build-guide.md`) and a program that checks each build step and names the problem (`software/check_parts.py`). It passed on the emulated Pico, including with faults put in on purpose.
- Reran the reviewer notebook from an empty folder: 20 of 20 numbers matched.
- Drafted the Medium article, with blanks for the real laser's numbers.

**Learned** (all simulated)
1. The gap code now reaches 135 kbit/s, 79% faster than on-off keying, for 3.2 times the light. Before tonight, 0.4 µs steps did not work at 60 ns of wobble.
2. At 98 kbit/s it is 30% faster for 17% more light. That is the best trade.
3. The 0.6 µs setting needs 77 fJ per bit, down from 159.
4. The gap code beats the best PPM by about 13 to 19% in speed at similar light. 64-PPM still needs the least light.
5. The first PPM test was unfair to PPM at 0.4 µs, because its receiver could not settle ties. Fixed before using the numbers.
6. The laptop could mistake a leftover `READY` from the Pico for a recording. Fixed, with a test.

**Decision**
- These numbers replace the ones above for Day 39. The headline is "up to 79% faster than on-off keying, in simulation".

### Parts list check

**Did**
- Checked every part again on the store pages. All are in stock, and the kit has every small part the circuit needs.
- Added a micro-USB data cable, because the one in the kit does not fit the Pico.
- Added PN2222ABU transistors with a known leg order, and a spare op-amp.
- The total is now $105.23 CAD with tax and DigiKey shipping.
- Added a second Pico, laser and USB cable, a fourth transistor, and a stand that holds the laser still. This brings DigiKey to $100.06, which makes shipping free.
- The final total is $143.57 CAD with tax. Both orders were placed on 2026-12-29.

**Idea for later:** the spares are nearly enough for a second station, so the link could send both ways. One-way comes first.

### Edge code

**Did**
- Built a faster code (`software/edgecode.py`). Each flash's length now carries data too, not only the gap after it.
- Made it the code the laptop app, the photo window and the parts checker use. The Pico needed no changes.
- Stress-tested it (`software/test_edgecode.py`): lost, false and blocked flashes, clock drift, and flashes that always look too long or too short.
- Measured the light it needs, how much wobble it takes, and how slow the laser may switch (`tests/link/light_range.py`, `tests/link/edge_limits.py`).
- Sent messages and a 1,500-byte file with it through emulated Picos.
- Redrew the chart and pictures, and added it to the reviewer notebook and the automatic tests.

**Learned** (all simulated)
1. At its top speed the edge code reaches 232 kbit/s, 3.1 times on-off keying and 71% faster than the gap code. It needs 4.3 times the light per bit of on-off keying.
2. At 1.0 µs steps it reaches 173 kbit/s for 88 fJ per bit. That is faster than the gap code's best setting, with about half the light.
3. The first version accepted one wrong block on a very dim beam. Keeping one spare symbol to confirm each guess fixed it, at no cost in speed or light.
4. It depends on the laser switching off cleanly. If the switching time constant is 5 µs, the edge code mostly fails and the gap code at 1.0 µs steps still works.
5. The idea is known as digital pulse interval and width modulation (Ghassemlooy et al., 1996).
6. Our Pico test was slightly unfair to on-off keying. The recording could stop before a burst ending in zeros was over, which lost about 0.8% of its bursts. Fixed, with a test.

**Decisions**
- The headline is now "3 times as fast as on-off keying, in simulation".
- The real laser gets all three codes. If it switches too slowly for the edge code, the gap code is the backup.

### Slow lasers and finer steps

**Did**
- Taught the edge code to learn how the laser switches (`EdgeFix` in `software/edgecode.py`). It sends 12 known bursts, works out the rise time, fall time and threshold, and corrects every edge.
- Added 0.2 µs steps for very steady beams. The app picks them by itself.
- Added a slow laser to the simulated beam, with tests, and on-off keying to the slow-laser table.

**Learned** (all simulated)
1. The weak spot from this morning is gone. With a switching time constant of 5 µs, 0.6 µs steps went from 0% of blocks to 100%, and they hold up to 9 µs. The gap code fails there.
2. With 20 to 30 ns of wobble, the edge code reaches 261 kbit/s, 3.5 times on-off keying.
3. On-off keying does not mind a slow laser at all, because it looks at whole 10 µs slots.

**Decision**
- The edge code is now the first choice for a slow laser too. The gap code stays in the comparison.

### Blocked beams

**Did**
- Spread every block over the whole burst, and doubled the burst to 8 blocks. One blockage now costs each block a little instead of wiping out one or two.
- Made the decoder find its place from the clock after a long blockage, skip false flashes, and use each opened block to correct its neighbours.
- Wrote `tests/link/edge_blocked.py` to measure it.

**Learned** (all simulated)
1. With 6 flashes in a row blocked, first-try arrivals went from 77% to 100%. With 30 blocked, from 67% to 100%. At 40 (about 1 ms) it is 99%.
2. Past that it falls off a cliff: at 50 flashes the whole burst is lost and sent again. The gap code loses fewer blocks there.
3. The top speed also needs less light now: 196 fJ per bit, down from 218. That is 3.8 times on-off keying.
4. The first version was worse at 4.0 µs steps, 80 to 90% of blocks. A lost flash could be put in the wrong gap, and with spread blocks that hurt all of them. The decoder now tries the other gaps it fits, and accepts one only if at least two blocks open. That brought it back to 91 to 100%.
5. At the very edge of what it can take, such as a 9 µs laser at 0.4 µs steps, the spread code does worse (40% before, 12% now). Blocks now tend to arrive or fail together.

### Less overhead

**Did**
- Worked out where the bits go. Headers took 11% and repair 13%, so only 76% was data.
- Wrote `software/blocks.py`: blocks of 190 bytes with one short header and a longer repair code. One flash and the gap after it now hold exactly one byte.
- Gave on-off keying and PPM the same blocks and repair, to keep the comparison fair, and measured them all again.
- Measured seven amounts of repair (`tests/link/repair_amount.py`). The app uses 24 bytes a block, and changes to 40 by itself on a beam that loses many flashes.

**Learned** (all simulated)
1. The edge code went from 232 to 257 kbit/s with the same light per bit. On a very steady beam it reaches 291.
2. On-off keying gained too, from 76 to 85 kbit/s, so the edge code is still 3 times as fast, not more.
3. With 16 repair bytes it would reach 270 kbit/s, but then a blocked beam with a few lost flashes breaks it. 24 is the least that keeps what the old code could survive.
4. Blocked beams got better: 60 flashes in a row, up from 40.
5. Testing more lengths of blockage found an old bug. The code survived 40 or 60 blocked flashes but not 50, because a frame has 48 flashes and losing 50 looked like losing 2. Fixed, with a test.
6. The bigger blocks make the limits sharper. At 0.4 µs steps with 100 ns of wobble, half the blocks used to arrive and now none do. The beam test then picks a wider step.
7. The gap code still has its old small blocks, so PPM with the new ones has caught up with it.

### Dry run of the build

**Did**
- Went through the build guide as if the parts had arrived: every command, every wire against the tested circuit, and every small part against the kit's list.
- Added `check_parts.py receiver`. The receiver step had no check, and it needed a meter that the kit does not have. Now the Pico reads the voltages through one spare wire on GP26.
- Wrote out how to put MicroPython and our program on a new Pico, with the exact version we tested.
- Fixed `talk.py`: it crashed when the same file was sent twice, and when Thonny was still open.

**Learned**
1. A dim LED could fail step 3 with perfect wiring. In the circuit model the receiver needs about 0.2 mW at the 1.0 V setting, but only 0.1 mW at 0.6 V. The guide now says to turn the knob down for the LED.
2. All the small parts we need are on the kit's list.

## Day 40: Wed 2026-12-30

**Did**
- Changed what the edge code reads. The data is now where each edge lands on the time grid, not the length between two edges, so one misread edge spoils one value instead of two.
- Cut the usual repair from 24 to 16 bytes a block, for on-off keying and PPM too. The link goes back up to 24 or 40 by itself on a beam that loses more.
- Added 0.2 µs steps that work on a normal beam. The finest bit is often misread, so it has its own repair (`software/finebit.py`).
- Tested many amounts of that repair at ten levels of wobble, and kept three. The beam test picks between them.
- Gave 16-PPM the same trick, to keep the comparison fair, and measured nearly everything again. The gap code did not change.
- Sent four files through emulated Picos, with 20 to 60 ns of wobble and 1 to 6% of flashes lost. All arrived identical.

**Learned** (all simulated)
1. The edge code went from 257 to 288 kbit/s with 60 ns of wobble. That is 3.3 times on-off keying, which gained a little too (85 to 89).
2. A steadier beam gets 322 kbit/s at 45 ns of wobble and 334 at 30 ns. The best before was 291.
3. The top speed needs a lot of light: 7.3 times the light per bit of on-off keying. The 0.4 µs setting is 3 times as fast for 4.3 times the light.
4. Less repair has a price. The usual setting now survives about 40 blocked flashes in a row, down from 60.
5. The 0.2 µs step needs a laser that switches in about 1 µs. For a slower one the beam test picks a wider step.
6. 16-PPM gained from the same trick too, up to 146 kbit/s. The edge code is still about twice as fast.
7. The first version reached 299 kbit/s and passed the main tests, but those moved the two ends of each flash separately. In the demo, where both ends move together, it lost about 4% of blocks. More repair fixed that for 11 kbit/s, and it needs less light too. There is now a test for it.

**Idea for later:** use short flashes and gaps more often than long ones, since they take less time. Worked out on paper, this would add at most 5 to 6% at the top speed (289 to about 306 kbit/s) and about 7% at 1.0 µs steps. But all three blocks of a burst would then have to arrive before any could be read. Not worth it before the real laser is tested.

## Day 41: Thu 2026-12-31

**Did**
- Put MicroPython and our program on a real Pico for the first time.
- Seated the Pico on the breadboard and joined GP15 to GP16 with one wire.
- The wire check passed on real hardware: 100% of flashes seen, no false ones, messages arrive.

**Learned**
1. The check first failed with only 24% of flashes seen, though the wire was good. The laptop was reading the Pico's answer one byte at a time, and pieces of it were lost on USB. Reading in big pieces fixed it: nothing missing in 20 bursts, and each took a third of the time. A short answer is now asked for again and never used.
2. The emulated Pico could not show this.
3. Over a wire the best speed is about 335 kbit/s. That only checks the Pico and the software. It is not a laser result.

**Later the same day: first light on the sensor**
- Built half of the receiver: the op-amp, its power wires, the sensor (SFH 213) and the parts around pins 1 to 3.
- The bias point reads 0.301 V, as designed (0.30 V).
- The output reads 0.32 V in room light and reached 2.99 V with a phone flashlight aimed at it. This is the first light measured on real hardware.
- The sensor only sees what is straight in front of it: aimed a little off, the reading stayed near 0.4 V.
- Still to build: the second amplifier stage, the threshold knob, the wire back to the Pico, the laser driver.
- Tidied the GitHub page: a shorter README with a build checklist, and images, video scripts and the Wokwi demo in their own folders.
- Made a live dashboard (`python dashboard.py`): test-wire voltage, a 30-second graph and flash measurements in the browser. First tested with simulated readings, then used on the real Pico the same day.

**Later still: the receiver works**
- Added the second amplifier stage, the threshold knob (set to 1.00 V) and the 100 ohm link to GP16.
- The receiver's output reads 0.01 V in room light and 3.30 V under a phone flashlight, so it switches fully between dark and light. How fast it switches is not measured yet: that is the LED check.
- One leg went into row 31 instead of 30 and was caught in a photo before power went on.

**That evening: the first message by light**
- A red LED on GP15, held against the sensor, sent "HELLO EARTH" and "First message by light". Both arrived with 0 of 193 flashes lost and nothing resent.
- The link chose 4.0 us steps, an estimated 83 kbit/s. Messages this short ran at 13 and 23 kbit/s in the air. This is an LED at touching distance, not the laser result.
- The LED is dim: it raised the sensor's output only from 0.32 V to 0.41 V, so nothing crossed the 1.0 V threshold. With the knob at 0.36 V, four runs of the LED check each saw 100% of flashes and no false ones.
- The LED check still does not pass: the flash times wobble by 362 to 368 ns and the limit is 200 ns. The likely cause is the weak light, which leaves only about 0.05 V above the threshold. The laser should show whether that is right.
- Paper check: with paper between the LED and the sensor, the signal stopped completely (GP16 high 0% of the time, even with the LED held on). With the paper out, "HELLO EARTH" arrived again, twice, with 0 of 193 flashes lost. The message travels by light, not through the wires.
- The first check after the paper came out still saw nothing. A few seconds later the signal was back, and three more checks each saw 100% of flashes. The cause was not found; the LED may still have been settling into place.
- After the paper came out the wobble was lower, 274 to 280 ns, still over the 200 ns limit. The link then chose 2.0 us steps, an estimated 140 kbit/s.

**Then: the first message by laser**
- Built the laser driver (two PN2222ABU transistors) and turned the light sensor to face out of the left side of the board, away from the wires.
- With the threshold back at 1.0 V, the laser beam test passed three times out of three: 100% of flashes seen, no false ones, 10.9 us long (10 sent), 2 to 8 ns of wobble. The wobble on the LED was 274 to 368 ns, so the dim light was the likely cause.
- "HELLO EARTH, THIS IS SPACE CALLING" arrived with 0 of 193 flashes lost. The link chose 0.2 us steps, an estimated 334 kbit/s. That is the beam test's estimate, not yet a measured result.
- A 3-round trial of the code comparison lost the beam completely partway through round 2. Every burst before that had its full number of flashes and every one after had none. With the laser held on afterwards, the sensor read only 0.36 V, against 3.29 V when aimed. The cause: a wire was bumped and moved the board. The trial is not used as a result.

**The main result: the codes compared on the real laser**
- Taped everything down, aimed again (3.29 V on the sensor) and ran 50 bursts of each code, taking turns.

| Code | Speed | Blocks that arrived | Laser on, per bit |
|---|---|---|---|
| On-off keying | 88.7 kbit/s | 150 of 150 | 5.61 us |
| Gap code, 0.4 us steps | 135.6 kbit/s | 200 of 200 | 2.27 us |
| Gap code, 1.0 us steps | 85.7 kbit/s | 200 of 200 | 2.27 us |
| Edge code, 1.0 us steps | 200.3 kbit/s | 150 of 150 | 2.51 us |
| **Edge code, 0.2 us steps** | **334.3 kbit/s** | 150 of 150 | 1.50 us |

- The edge code is 3.8 times as fast as on-off keying. The simulation said 3.3 times (288 against 89). It assumed 60 ns of wobble and the real beam had about 14, so the link could use a setting with less repair on the finest bit.
- No wrong data got through. With 150 of 150 blocks, the true share is above 97.5% (95% range).
- This is one run, over a few cm, in a beam strong enough to push the amplifier to its limit. The aim was knocked after the run had finished.

**After the comparison**
- Aimed again (3.29 V) and sent "HELLO EARTH" over and over for 75 seconds: 243 of 243 arrived, each on one try, at the 334 kbit/s setting.
- This was meant to be the card check, but no message was blocked, so that check is still to do.

**Next:** block the laser with card.

## Day 42: Fri 2027-01-01

**The card check: passed**
- Aimed again: 3.30 V on the sensor with the beam clear, 0.50 V with card in it. The threshold is 1.0 V.
- Sent "HELLO EARTH" over and over with the card in for about 25 seconds, then pulled it out.

| Card | Messages sent | Arrived |
|---|---|---|
| In | 42 | 0. The sensor saw no flashes at all |
| Out | 20 | 20, each on one try, at the 334 kbit/s setting |

- One more message failed just as the card was coming out.
- This shows the message travels by light and not through the wires or the shared Pico.

**Next:** send typed messages to the message page by laser, then repeat the comparison further apart. Then two Picos, one sending and one receiving.
