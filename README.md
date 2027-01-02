<p align="center"><img src="docs/images/banner.svg" alt="Laser Link: data in the timing of laser flashes" width="100%"></p>

<p align="center">
  <a href="#the-idea">The idea</a> ·
  <a href="#results">Results</a> ·
  <a href="#try-it">Try it</a> ·
  <a href="#build-it">Build it</a> ·
  <a href="PROJECT_LOG.md">Project log</a>
  <br><br>
  <a href="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml/badge.svg"></a>
</p>

A cheap laser can only flash so many times a second. Laser Link gets more out of every flash by putting the message in **the timing**: how long each flash lasts, and how long the dark gap after it is.

<p align="center"><img src="docs/images/numbers.svg" alt="3.8 times as fast as on-off keying. 334 kbit/s on a real laser. 850 of 850 blocks arrived, none wrong. About $144 CAD for the parts, with spares." width="100%"></p>

<p align="center"><sub>Measured on the real laser over a few cm, repair data included (<a href="measurements/2026-12-31_183018.json">data</a>).</sub></p>

<p align="center"><img src="docs/images/demo.gif" alt="A picture arriving block by block over a simulated beam" width="85%"><br><sub>A picture arriving over a simulated beam that loses 2% of its flashes. Gaps fill in when missing blocks are sent again.</sub></p>

## Where the build is

| Step | Status |
|---|---|
| Design, code and simulation | ✅ |
| Light receiver | ✅ |
| First message by laser | ✅ 0 of 193 flashes lost |
| Codes compared on the real laser | ✅ 334 kbit/s, against 89 for on-off keying |
| Blocking the beam stops the message | ✅ Card in: 0 of 42 arrived. Card out: 20 of 20 |
| Two Picos: one sends, one receives | 🔧 Now |

## The idea

<p align="center"><img src="docs/images/same-message.svg" alt="The same six letters sent with on-off keying, the gap code and the edge code" width="100%"></p>

The laser is rated for 50,000 flashes a second, so we never leave it on or off for less than 10 µs, with any method. But the Pico can time *when* the light turns on and off far more finely than that. There are two versions:

- **Gap code:** every flash is the same. Each wait is one of 64 lengths, as little as 0.4 µs apart, so it carries 6 bits.
- **Edge code:** the flash carries data too. Each flash and each wait ends on one of 16 places on a fine time grid, so each carries 4 bits. At the top speed there are 32 places, and the extra bit gets its own repair. The light is still never on or off for less than 10 µs.

The picture shows the word "photon" sent all three ways with 0.6 µs steps, before repair data is added. It is a typical case, close to the average.

## Results

### On the real laser

50 bursts each, taking turns on the same laser, sensor and Pico, a few cm apart. Speeds include repair data and count only the time the laser is sending. Passing each burst over USB takes longer.

<p align="center"><img src="docs/images/speeds.svg" alt="Speed on the real laser: on-off keying 89, gap code 136, edge code 200 and 334 kbit/s" width="100%"></p>

| | Speed | Blocks that arrived | Laser on, per bit |
|---|---|---|---|
| On-off keying | 88.7 kbit/s | 150 of 150 | 5.61 µs |
| Gap code, 0.4 µs steps (older, smaller blocks) | 135.6 kbit/s | 200 of 200 | 2.27 µs |
| Gap code, 1.0 µs steps (older, smaller blocks) | 85.7 kbit/s | 200 of 200 | 2.27 µs |
| Edge code, 1.0 µs steps | 200.3 kbit/s | 150 of 150 | 2.51 µs |
| **Edge code, 0.2 µs steps, steady-beam setting** | **334.3 kbit/s** | 150 of 150 | 1.50 µs |

No wrong data got through. No burst out of 50 was lost, which means more than 92.9% arrive (95% range). This is one run in a bright, short beam, with one Pico and one clock for both ends. PPM has not been run on the real laser yet. The numbers and some raw recordings are in [`measurements/`](measurements). The first message and the card test were only written down in the [project log](PROJECT_LOG.md).

**Speed costs light.** In simulation, the edge code at 288 kbit/s takes 7.3 times the light per bit of on-off keying. Gentler settings are 3 times as fast for 4.3 times the light, or 2.3 times as fast for 1.7 times the light. That is for a receiver whose threshold follows the signal. Ours is fixed, and needs about 0.14 mW with any method.

<details>
<summary><b>In simulation, with light per bit and PPM</b></summary>

These assume 60 ns of timing wobble. The real beam had about 11 to 14 ns, so the link chose its steady-beam setting there. For a beam that steady, the simulation gives 334 kbit/s too.

<p align="center"><img src="tests/link/comparison.png" alt="Simulated speed against light needed per bit for the edge code, 16-PPM and on-off keying" width="90%"></p>

| With repair data included | Speed | Light per bit |
|---|---|---|
| On-off keying | 89 kbit/s | 50 fJ |
| 16-PPM, the best all-round PPM tested | 102 to 137 kbit/s | 59 to 202 fJ |
| Gap code, 0.4 µs steps (older, smaller blocks) | 135 kbit/s | 164 fJ |
| Edge code, 1.0 µs steps | 201 kbit/s | 83 fJ |
| Edge code, 0.4 µs steps | 270 kbit/s | 214 fJ |
| **Edge code, 0.2 µs steps, setting for 60 ns** | **288 kbit/s** | 365 fJ |

- **Faster than PPM too:** 1.8 to 2 times the best PPM tested that works on the same light or less.
- **Repairs itself:** with 2% of flashes lost, every block in the test still arrived. If the beam loses more, it adds repair data.
- **Rejects wrong data:** none got through in any test of the final code.
- **Learns the laser:** cheap lasers can switch slowly, which blurs the timing. The link measures this and corrects it.
- **Picks its own speed** by testing the beam before it sends.

These numbers come from the real Pico program on an emulated Pico, a circuit model, and a noise model of the light. Speeds count laser time only. Every test, and a claim we got wrong and corrected, is in [the results](tests/RESULTS.md).

</details>

## Try it

No laser or Pico needed.

```bash
git clone https://github.com/aryanyaksh-art/laser-link
cd laser-link
pip install -r requirements.txt
cd software

python photo.py --demo --file ../docs/images/planet.png   # watch a picture arrive
python talk.py --demo --drop 2                     # type messages, with 2% of flashes lost
python compare_codes.py --demo                     # every method on the same beam
```

**Check our numbers:** open the notebook, then choose **Run all**. It takes about 20 minutes and holds all the code it needs.

<a href="https://colab.research.google.com/github/aryanyaksh-art/laser-link/blob/main/tests/check_our_results.ipynb"><img alt="Open in Colab" src="https://colab.research.google.com/assets/colab-badge.svg"></a>

## How it works

<p align="center"><img src="docs/images/how-it-works.svg" alt="Laptop to Pico to laser, then light sensor to Pico to laptop" width="100%"></p>

One Pico does both ends. Both ends share its clock. It records the sensor up to 25 million times a second, and the laptop works out when each flash started and ended.

## Build it

The parts cost about **$144 CAD** with tax, including a spare of every main part. The [full list with links](docs/build-guide.md#parts) is in the build guide.

Follow the **[picture build guide](docs/build-guide.md)**: one wire, then an LED, then the laser. After each step, `python check_parts.py` says PASS, or names the problem and what to try. The laser is Class IIIa, 5 mW. **Never look into the beam or its reflection.**

## What's in here

| Folder | What it holds |
|---|---|
| [`software/`](software) | The link, the apps and the build checks |
| [`software/pico/`](software/pico) | The MicroPython program for the Pico |
| [`web/`](web) | A browser page that sends and receives text, pictures and files with nothing installed. Not yet run on the real Picos |
| [`tests/`](tests) | [Results](tests/RESULTS.md), the reviewer notebook, and the light, circuit and Pico simulations |
| [`docs/`](docs) | [Build guide](docs/build-guide.md), [two laptops](docs/two-laptops.md), [hardware day checklist](docs/hardware-day.md), [what to measure next](docs/next-measurements.md), [paper summaries](docs/paper-summaries.md), article outline, video scripts and images |
| [`ml/`](ml) | A neural network for timing errors. A straight line did as well, so the link uses the line |
| [`PROJECT_LOG.md`](PROJECT_LOG.md) | What was done, learned and decided, day by day |

<details>
<summary><b>The main code files</b></summary>

| File | What it does |
|---|---|
| [`edgecode.py`](software/edgecode.py), [`finer.py`](software/finer.py) | The edge code, and a version with finer steps for very steady beams |
| [`codec.py`](software/codec.py) | The gap code |
| [`onoff.py`](software/onoff.py), [`runlength.py`](software/runlength.py) | On-off keying, and the stronger run-length code of hard disks, for comparison |
| [`blocks.py`](software/blocks.py), [`finebit.py`](software/finebit.py) | Blocks and repair |
| [`receive.py`](software/receive.py) | Finds the flashes in a recording |
| [`link.py`](software/link.py) | Talks to the Pico ([how](docs/pico-protocol.md)) and runs the link |
| [`talk.py`](software/talk.py), [`photo.py`](software/photo.py) | Send messages, files and pictures |
| [`oneway.py`](software/oneway.py) | Two Picos: one only sends, the other only listens. `python oneway.py listen` and `python oneway.py send hello`. [What is in the light](docs/light-format.md) |
| [`spare.py`](software/spare.py) | Spare parts that fill any hole in a message. `python compare_repeats.py` compares them with sending everything again. `python compare_auto.py` tries a fast setting first, and the safe one for the spares |
| [`send_page.py`](software/send_page.py), [`listen_page.py`](software/listen_page.py) | The same two jobs as pages in the browser, on one or [two laptops](docs/two-laptops.md). They send text, pictures and files. Try both with `--demo` |
| [`picture.py`](software/picture.py) | Cuts a picture up so that every part can be shown as soon as it arrives |
| [`compare_codes.py`](software/compare_codes.py) | Runs every method on the same beam, with [PPM](software/ppm.py) too. `--shortest 10 5 3` tries flashes shorter than the laser is rated for |
| [`distance.py`](software/distance.py) | Measures at each [distance](docs/two-laptops.md#6-measure-the-distance) what arrives, the timing wobble and the signal, and draws the chart. Try `python distance.py listen --demo` |
| [`put_program.py`](software/put_program.py) | Puts our program on every Pico that is plugged in, and checks it |
| [`check_parts.py`](software/check_parts.py) | Tests each build step, and the two Picos together |
| [`dashboard.py`](software/dashboard.py) | Live voltage and flash readings from the Pico in the browser, with a button that holds the laser on for aiming. Try `python dashboard.py --demo` |
| [`receiver_page.py`](software/receiver_page.py) | Shows a message in the browser as it arrives over the light. It has the same laser button. Try `python receiver_page.py --demo` |

</details>

## Background

Neither idea is new. Sending data in the time between pulses is called digital pulse interval modulation (DPIM). Using the pulse lengths as well is called digital pulse interval and width modulation (DPIWM). Our part is fitting them to a cheap laser that limits how often it can flash, and adding repair and automatic speed. When light is scarce, as it is from deep space, pulse-position modulation (PPM) is the better choice.

- Ghassemlooy et al., *Digital pulse interval modulation for optical communications*, IEEE Communications Magazine, 1998
- Ghassemlooy et al., *Digital pulse interval and width modulation*, Microwave and Optical Technology Letters 11(4), 1996
- Mahdiraji et al., *Comparison of Selected Digital Modulation Schemes (OOK, PPM and DPIM) for Wireless Optical Communications*, IEEE SCOReD, 2006
- Banaszek et al., [*Approaching the ultimate capacity limit in deep-space optical communication*](https://arxiv.org/abs/1902.03654), 2019

---

A [TKS](https://www.tks.world) Create project. MIT license. `tests/emulator/bootrom.ts` is Raspberry Pi's [Pico boot ROM](https://github.com/raspberrypi/pico-bootrom), under its own license.
