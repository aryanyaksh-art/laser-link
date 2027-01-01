<p align="center"><img src="docs/images/banner.svg" alt="Laser Link: data in the timing of laser flashes" width="100%"></p>

<p align="center">
  <a href="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-1f2722?style=flat-square">
  <img alt="hardware" src="https://img.shields.io/badge/hardware-Raspberry%20Pi%20Pico-1f2722?style=flat-square">
  <img alt="status" src="https://img.shields.io/badge/status-working%20on%20a%20real%20laser-2e9e5b?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-1f2722?style=flat-square">
</p>

<h3 align="center">Send more data with every flash of a cheap laser.</h3>

<p align="center">
  <a href="#the-idea">The idea</a> ·
  <a href="#results">Results</a> ·
  <a href="#try-it">Try it</a> ·
  <a href="#build-it">Build it</a> ·
  <a href="PROJECT_LOG.md">Project log</a>
</p>

A cheap laser can only flash so many times a second. Laser Link gets more out of every flash by putting the message in **the timing**: how long each flash lasts, and how long the dark gap after it is.

| **3.8× as fast** | **334 kbit/s** | **40 flashes in a row** | **About $144 CAD** |
|:---:|:---:|:---:|:---:|
| as on-off keying, the ordinary way, on a real laser | top speed on a real laser, repair data included | can be blocked, and about 99% of blocks still arrive first try | for all the parts, with spares |

<p align="center"><sub>Speeds are measured on the real laser over a few cm (<a href="measurements/2026-12-31_183018.json">data</a>). The 40 blocked flashes are simulated.</sub></p>

<p align="center"><img src="docs/images/demo.gif" alt="A picture arriving block by block over a simulated beam" width="85%"><br><sub>A picture arriving over a simulated beam that loses 2% of its flashes. Gaps fill in when missing blocks are sent again.</sub></p>

## Where the build is

| Step | Status |
|---|---|
| Design, code and simulation | ✅ Done |
| Fair comparison with on-off keying and PPM (simulated) | ✅ Done |
| Real Pico running the code, checked over a wire | ✅ Done |
| Light receiver | ✅ Done: 0.01 V in room light, 3.30 V under a flashlight |
| First message by light, from a red LED | ✅ "HELLO EARTH" arrived: 193 flashes, 0 lost |
| First message by laser | ✅ Beam test passed 3 out of 3, and a 34-letter message arrived with 0 lost |
| The same comparison on the real laser | ✅ 334 kbit/s against 89 for on-off keying. Every block arrived |
| Block the laser and check the message stops | ✅ Card in: 0 of 42 arrived. Card out: 20 of 20 |
| Two Picos: one sends, one receives | 🔧 Next |

## The idea

<p align="center"><img src="docs/images/same-message.svg" alt="The same six letters sent with on-off keying, the gap code and the edge code" width="100%"></p>

The laser is rated for 50,000 flashes a second, so a flash can't be shorter than 10 µs. But the Pico can time *when* the light turns on and off far more finely than that. There are two versions:

- **Gap code:** every flash is the same. Each wait is one of 64 lengths, as little as 0.4 µs apart, so it carries 6 bits.
- **Edge code:** the flash carries data too. Each flash and each wait ends on one of 16 places on a fine time grid, so each carries 4 bits. At the top speed there are 32 places, and the extra bit gets its own repair. The light is still never on or off for less than 10 µs.

The picture shows the word "photon" sent all three ways with 0.6 µs steps, before repair data is added. It is a typical case, close to the average.

## Results

### On the real laser

50 bursts each, taking turns on the same laser, sensor and Pico, a few cm apart. Repair data is included in the speeds.

| | Speed | Blocks that arrived | Laser on, per bit |
|---|---|---|---|
| On-off keying | 88.7 kbit/s | 150 of 150 | 5.61 µs |
| Gap code, 0.4 µs steps (older, smaller blocks) | 135.6 kbit/s | 200 of 200 | 2.27 µs |
| Edge code, 1.0 µs steps | 200.3 kbit/s | 150 of 150 | 2.51 µs |
| **Edge code, 0.2 µs steps** | **334.3 kbit/s** | 150 of 150 | 1.50 µs |

No wrong data got through. This is one run in a bright, short beam, and PPM has not been run on the real laser yet. The numbers and some raw recordings are in [`measurements/`](measurements).

### In simulation

These assume 60 ns of timing wobble. The real beam had about 14 ns, which is why the top setting runs faster there.

<p align="center"><img src="tests/link/comparison.png" alt="Speed against light needed per bit for the edge code, 16-PPM and on-off keying" width="90%"></p>

| With repair data included | Speed | Light per bit |
|---|---|---|
| On-off keying | 89 kbit/s | 50 fJ |
| 16-PPM, the best all-round PPM tested | 102 to 137 kbit/s | 59 to 202 fJ |
| Gap code, 0.4 µs steps (older, smaller blocks) | 135 kbit/s | 164 fJ |
| Edge code, 1.0 µs steps | 201 kbit/s | 83 fJ |
| Edge code, 0.4 µs steps | 270 kbit/s | 214 fJ |
| **Edge code, 0.2 µs steps** | **288 kbit/s** | 365 fJ |

**Speed costs light.** The top speed takes 7.3 times the light per bit of on-off keying. Gentler settings are 3 times as fast for 4.3 times the light, or 2.3 times as fast for 1.7 times the light.

- **Faster than PPM too:** 1.8 to 2 times the best PPM that works on the same light or less.
- **Repairs itself:** with 2% of flashes lost, every block in the test still arrived. If the beam loses more, it adds repair data.
- **Rejects wrong data:** none got through in any test of the final code.
- **Learns the laser:** cheap lasers can switch slowly, which blurs the timing. The link measures this and corrects it.
- **Picks its own speed** by testing the beam before it sends.

These numbers come from the real Pico program on an emulated Pico, a circuit model, and a noise model of the light. Speeds count laser time only. Every test, and a claim we got wrong and corrected, is in [the results](tests/RESULTS.md).

## Try it

No laser or Pico needed.

```bash
git clone https://github.com/aryanyaksh-art/laser-link
cd laser-link
pip install -r requirements.txt
cd software

python photo.py --demo --file ../docs/images/planet.png   # watch a picture arrive
python talk.py --demo --drop 2                     # type messages, with 2% of flashes lost
python compare_codes.py --demo                     # all three methods on the same beam
```

**Check our numbers:** open the notebook, then choose **Run all**. It takes about 20 minutes and holds all the code it needs.

<a href="https://colab.research.google.com/github/aryanyaksh-art/laser-link/blob/main/tests/check_our_results.ipynb"><img alt="Open in Colab" src="https://colab.research.google.com/assets/colab-badge.svg"></a>

## How it works

<p align="center"><img src="docs/images/how-it-works.svg" alt="Laptop to Pico to laser, then light sensor to Pico to laptop" width="100%"></p>

One Pico does both ends. It records the sensor up to 25 million times a second, and the laptop works out when each flash started and ended.

## Build it

The parts cost about **$144 CAD** with tax, including a spare of every main part. The [full list with links](docs/build-guide.md#parts) is in the build guide.

Follow the **[picture build guide](docs/build-guide.md)**: one wire, then an LED, then the laser. After each step, `python check_parts.py` says PASS, or names the problem and what to try. **Never look into the beam or its reflection.**

## What's in here

| Folder | What it holds |
|---|---|
| [`software/`](software) | The link, the apps and the build checks |
| [`software/pico/`](software/pico) | The MicroPython program for the Pico |
| [`tests/`](tests) | [Results](tests/RESULTS.md), the reviewer notebook, and the light, circuit and Pico simulations |
| [`docs/`](docs) | [Build guide](docs/build-guide.md), [paper summaries](docs/paper-summaries.md), article outline, video scripts and images |
| [`ml/`](ml) | A neural network for timing errors. A straight line did as well, so the link uses the line |
| [`PROJECT_LOG.md`](PROJECT_LOG.md) | What was done, learned and decided, day by day |

<details>
<summary><b>The main code files</b></summary>

| File | What it does |
|---|---|
| [`edgecode.py`](software/edgecode.py) | The edge code |
| [`codec.py`](software/codec.py) | The gap code |
| [`onoff.py`](software/onoff.py) | On-off keying, for comparison |
| [`blocks.py`](software/blocks.py), [`finebit.py`](software/finebit.py) | Blocks and repair |
| [`receive.py`](software/receive.py) | Finds the flashes in a recording |
| [`link.py`](software/link.py) | Talks to the Pico and runs the link |
| [`talk.py`](software/talk.py), [`photo.py`](software/photo.py) | Send messages, files and pictures |
| [`compare_codes.py`](software/compare_codes.py) | Runs every method on the same beam |
| [`check_parts.py`](software/check_parts.py) | Tests each build step |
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
