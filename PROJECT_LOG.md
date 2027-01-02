# Project log

A laser data link, built for about $150, that carries data in the timing of its flashes. Started 2026-11-21, due 2027-01-09.

| Day | What happened |
|---|---|
| [1](#day-1-sat-2026-11-21) | Picked the idea and read the papers |
| [36](#day-36-sat-2026-12-26) | First code, tested in simulation |
| [38](#day-38-mon-2026-12-28) | Better repair, and a small neural network |
| [39](#day-39-tue-2026-12-29) | Found and corrected a wrong claim. Parts ordered. The edge code |
| [40](#day-40-wed-2026-12-30) | Edge code up to 288 kbit/s in simulation |
| [41](#day-41-thu-2026-12-31) | **First message by laser, and 334 kbit/s measured** |
| [42](#day-42-fri-2027-01-01) | **Blocking the beam stops the message** |
| [43](#day-43-sat-2027-01-02) | A browser page that sends and listens |

Speeds include repair data unless it says otherwise, and count laser time only. Everything before Day 41 is simulated. Full numbers are in [the test results](tests/RESULTS.md).

---

## Day 1: Sat 2026-11-21

- Picked the goal: send data from satellites to Earth faster, with real hardware for under $150.
- Read three papers ([summaries](docs/paper-summaries.md)). The main lesson: *when* a flash arrives can carry more than whether it is there.
- Chose the angle: design our own timing pattern, and test it against the usual ones on the same hardware.

## Day 36: Sat 2026-12-26

- Wrote the Pico program and the laptop app, and tested both on an emulated Pico before buying anything.
- Chose the **gap code**: the data is in the wait between flashes. It is a known idea, called DPIM. Our part is tuning it to cheap hardware.
- Added repair for lost flashes. With 2% lost, 97.5% of blocks arrive, up from 26%.
- Claimed it needs half the light of on-off keying. **That was wrong. See Day 39.**

## Day 38: Mon 2026-12-28

- Fixed a repair bug: short messages went from arriving 85.5% of the time to 98%, with 2% of flashes lost.
- The link now tests the beam and picks its own speed.
- Trained a small neural network to correct flash timing. A straight line did as well, so the link uses the line.

## Day 39: Tue 2026-12-29

**A correction.** The first comparison judged on-off keying by one noisy look at each bit, which was unfair. With a fair receiver, the gap code is faster than on-off keying but needs *more* light per bit, not less. The claim was fixed in every file, and every method now gets the same repair.

- Ordered the parts: $143.57 CAD with tax, with a spare of every main part.
- Built the **edge code**: each flash's length carries data too, not only the gap after it. This is also a known idea, called DPIWM.
- Taught it to learn how slowly a laser switches, and to survive a blocked beam.
- Cut the overhead with bigger blocks. The edge code reached 257 kbit/s, against 85 for on-off keying.
- Stopped it from accepting a wrong block on a very dim beam, by keeping one spare symbol to confirm each guess.
- Put the project on GitHub, with automatic tests and a notebook that lets anyone rerun the numbers.
- Wrote the [build guide](docs/build-guide.md) and a program that checks each step of the build.

## Day 40: Wed 2026-12-30

- Changed the edge code so one misread edge spoils one value instead of two, and added 0.2 µs steps.
- It now reaches **288 kbit/s**, 3.3 times on-off keying, for 7.3 times the light per bit.
- An early version reached 299, but failed a more realistic test. More repair fixed it, and the test stayed.

## Day 41: Thu 2026-12-31

**The Pico**
- The first check on a real Pico saw only 24% of flashes. The laptop was losing pieces of the Pico's answer over USB. Reading it in bigger pieces fixed it. The emulated Pico could not have shown this.

**The receiver**
- Its output reads 0.01 V in room light and 3.30 V under a flashlight.

**First message by light**
- A red LED held against the sensor sent "HELLO EARTH", with 0 of 193 flashes lost. Paper in between stopped it.
- The LED was too dim to pass the full check: its timing wobbled by 274 to 368 ns, and the limit is 200.

**First message by laser**
- "HELLO EARTH, THIS IS SPACE CALLING" arrived with 0 of 193 flashes lost. The wobble was only 2 to 8 ns.
- A short trial of the comparison lost the beam because a wire was bumped. It is not used as a result.

**The codes compared on the real laser**

50 bursts of each code, taking turns, over a few cm.

| Code | Speed | Blocks that arrived | Laser on, per bit |
|---|---|---|---|
| On-off keying | 88.7 kbit/s | 150 of 150 | 5.61 µs |
| Gap code, 0.4 µs steps | 135.6 kbit/s | 200 of 200 | 2.27 µs |
| Gap code, 1.0 µs steps | 85.7 kbit/s | 200 of 200 | 2.27 µs |
| Edge code, 1.0 µs steps | 200.3 kbit/s | 150 of 150 | 2.51 µs |
| **Edge code, 0.2 µs steps** | **334.3 kbit/s** | 150 of 150 | 1.50 µs |

- The edge code is **3.8 times as fast** as on-off keying. The simulation said 3.3. It assumed 60 ns of wobble, and the real beam had about 14.
- No wrong data got through. All 150 blocks arrived, sent in 50 bursts. Blocks in a burst mostly get lost together, so we count bursts: the true share is above 92.9% (95% range).
- This is one run, in a beam strong enough to push the amplifier to its limit. [The data](measurements/2026-12-31_183018.json).

**Many messages in a row**
- Sent "HELLO EARTH" 243 times. All 243 arrived on the first try.

## Day 42: Fri 2027-01-01

**Blocking the beam**

| Card in the beam | Messages sent | Arrived |
|---|---|---|
| In | 42 | 0. The sensor saw no flashes |
| Out | 20 | 20, all on the first try |

One more message failed just as the card was coming out. So the message travels by light, not through the wires.

**Also**
- Made a page that shows a message as it arrives, and a button on it that turns the laser on for aiming.
- Started on two Picos: one sends, one receives, each on its own laptop.

**Next:** build the sender on its own breadboard, then repeat the comparison further apart.

## Day 43: Sat 2027-01-02

**A page that works on any computer with Chrome, Edge or Firefox**
- Plug in a Pico, open [the page](web), and press Send or Listen. Nothing to install, and no internet needed.
- If a Pico is unplugged, the page carries on when it is back, and no words are lost. If more was lost than the spare parts can fill, **Send again** fills in only what is missing.
- It sends pictures and files too. A picture fills in as it arrives, and what is missing stays dark. A file can only be saved, and only once all of it is there.
- It makes the same bursts as the Python at all five settings, and reads 250 damaged ones the same way. Messages, a picture and a file went from one browser window to another through two emulated Picos with 2% of flashes lost. [Details](tests/RESULTS.md#the-browser-page).
- Added `auto`, and made reading faster: it keeps up with the light at every setting.
- A separate AI agent reviewed the page and found 11 faults. The worst: a double click on "Turn laser off" left the laser on. All are fixed and tested.
- Every error now says what to do next. Closing the page turns the laser off: 34 of 34 times on an emulated Pico, counting double clicks, in at most 0.23 s.
- Added a menu for the speed, a button that copies a message, and [steps for trying it on a real Pico](web/try-it.md).
- Not yet run on the real Picos.
- Looked into the Pico carrying the page itself, as a USB drive. That needs specially built firmware and wipes the Pico, so the page stays a folder.
