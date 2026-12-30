<p align="center"><img src="docs/banner.svg" alt="Laser Link: data in the timing of laser flashes" width="100%"></p>

<p align="center">
  <a href="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-1f2722?style=flat-square">
  <img alt="hardware" src="https://img.shields.io/badge/hardware-Raspberry%20Pi%20Pico-1f2722?style=flat-square">
  <img alt="status" src="https://img.shields.io/badge/status-simulation%20only-e0a21a?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-1f2722?style=flat-square">
</p>

# Laser Link

A cheap laser can only flash so many times a second. This project gets more data out of every flash by putting the message in **the timing of the flashes**: how long each one lasts, and how long the dark gap after it is. In simulation it sends data **3.3 times as fast as on-off keying**, the ordinary way, with the same laser, sensor and repair. That top speed takes 7.3 times the light per bit. Gentler settings are 3 times as fast for 4.3 times the light, or 2.3 times as fast for 1.7 times the light. A very steady beam reaches 3.8 times.

The code, circuit and tests are done. The parts are ordered, and the real link is next.

<p align="center"><img src="docs/demo.gif" alt="A picture arriving block by block over a simulated beam" width="85%"><br><sub>A picture arriving over a simulated beam that loses 2% of its flashes. Gaps fill in when missing blocks are sent again.</sub></p>

## The idea

<p align="center"><img src="docs/same-message.svg" alt="The same six letters sent with on-off keying, the gap code and the edge code" width="100%"></p>

The laser is rated for 50,000 flashes a second, so a flash can't be shorter than 10 µs. But the Pico can time *when* the light turns on and off far more finely than that. There are two versions:

- **Gap code:** every flash is the same. Each wait is one of 64 lengths, as little as 0.4 µs apart, so it carries 6 bits.
- **Edge code:** the flash carries data too. Each flash and each wait ends on one of 16 places on a fine time grid, so each carries 4 bits. At the top speed there are 32 places, and the extra bit gets its own repair. The light is still never on or off for less than 10 µs.

The picture shows the word "photon" sent all three ways with 0.6 µs steps, before repair data is added. It is a typical case, close to the average.

## Results

<p align="center"><img src="tests/link/comparison.png" alt="Speed against light needed per bit for the edge code, 16-PPM and on-off keying" width="90%"></p>

| With repair data included | Speed | Light per bit |
|---|---|---|
| On-off keying | 89 kbit/s | 50 fJ |
| 16-PPM, the best all-round PPM tested | 102 to 137 kbit/s | 59 to 202 fJ |
| Gap code, 0.4 µs steps (older, smaller blocks) | 135 kbit/s | 164 fJ |
| Edge code, 1.0 µs steps | 201 kbit/s | 83 fJ |
| Edge code, 0.4 µs steps | 270 kbit/s | 214 fJ |
| **Edge code, 0.2 µs steps** | **288 kbit/s** | 365 fJ |

- **It beats PPM on speed too.** The edge code is 1.8 to 2 times as fast as the best PPM that works on the same light or less.
- **It repairs itself.** With 2% of flashes lost, every block in the test still arrived. If the beam loses more, the link adds repair data by itself.
- **It survives a blocked beam.** Every block is spread over the whole burst, so 40 flashes in a row can be blocked (about 1 ms) and about 99% of blocks still arrive on the first try. The rest are sent again.
- **It rejects false flashes.**
- **It rejects wrong data.** None got through in any test of the final code.
- **It learns the laser.** Cheap lasers can switch slowly, which blurs the timing. The link measures this from a few known bursts and corrects it, so it now works with a laser more than twice as slow as before.
- **It picks its own speed** by testing the beam before it sends.

These numbers are simulated: the real Pico program on an emulated Pico, a circuit model, and a noise model of the light. Speeds count laser time only. Every test, and a claim we got wrong and corrected, is in [the results](tests/RESULTS.md).

## Try it

No laser or Pico needed.

```bash
git clone https://github.com/aryanyaksh-art/laser-link
cd laser-link
pip install -r requirements.txt
cd software

python photo.py --demo --file ../docs/planet.png   # watch a picture arrive
python talk.py --demo --drop 2                     # type messages, with 2% of flashes lost
python compare_codes.py --demo                     # all three methods on the same beam
```

**Check our numbers:** open the notebook, then choose **Run all**. It takes about 20 minutes and holds all the code it needs.

<a href="https://colab.research.google.com/github/aryanyaksh-art/laser-link/blob/main/tests/check_our_results.ipynb"><img alt="Open in Colab" src="https://colab.research.google.com/assets/colab-badge.svg"></a>

## How it works

<p align="center"><img src="docs/how-it-works.svg" alt="Laptop to Pico to laser, then light sensor to Pico to laptop" width="100%"></p>

One Pico does both ends. It records the sensor up to 25 million times a second, and the laptop works out when each flash started and ended.

## Build it

The parts cost about **$144 CAD** with tax, including a spare of every main part. The [full list with links](docs/build-guide.md#parts) is in the build guide.

Follow the **[picture build guide](docs/build-guide.md)**: one wire, then an LED, then the laser. After each step, `python check_parts.py` says PASS, or names the problem and what to try. **Never look into the beam or its reflection.**

## What's in here

| Folder | What it holds |
|---|---|
| [`software/`](software) | The code: [`codec.py`](software/codec.py) (gap code), [`blocks.py`](software/blocks.py) (blocks and repair), [`finebit.py`](software/finebit.py) (repair for the finest bit), [`edgecode.py`](software/edgecode.py) (edge code), [`receive.py`](software/receive.py) (finds flashes), [`onoff.py`](software/onoff.py) (on-off keying), the apps, and [`check_parts.py`](software/check_parts.py) (tests each build step) |
| [`software/pico/`](software/pico) | The MicroPython program for the Pico |
| [`tests/`](tests) | [Results](tests/RESULTS.md), reviewer notebook, and the light, circuit and Pico simulations |
| [`ml/`](ml) | A neural network for timing errors. A straight line did as well, so the link uses the line |
| [`docs/`](docs) | [Build guide](docs/build-guide.md), [paper summaries](docs/paper-summaries.md), article outline and images |
| [`scripts/`](scripts) | Video scripts and a small browser demo for Wokwi |
| [`PROJECT_LOG.md`](PROJECT_LOG.md) | What was done, learned and decided, day by day |

## Next

- [x] Design, code and simulate the link
- [x] Fair comparison with on-off keying and PPM
- [ ] Build it: one wire, then an LED, then the laser
- [ ] Run the same comparison on the real beam
- [ ] Write it up

## Background

Neither idea is new. Sending data in the time between pulses is called digital pulse interval modulation (DPIM). Using the pulse lengths as well is called digital pulse interval and width modulation (DPIWM). Our part is fitting them to a cheap laser that limits how often it can flash, and adding repair and automatic speed. When light is scarce, as it is from deep space, pulse-position modulation (PPM) is the better choice.

- Ghassemlooy et al., *Digital pulse interval modulation for optical communications*, IEEE Communications Magazine, 1998
- Ghassemlooy et al., *Digital pulse interval and width modulation*, Microwave and Optical Technology Letters 11(4), 1996
- Mahdiraji et al., *Comparison of Selected Digital Modulation Schemes (OOK, PPM and DPIM) for Wireless Optical Communications*, IEEE SCOReD, 2006
- Banaszek et al., [*Approaching the ultimate capacity limit in deep-space optical communication*](https://arxiv.org/abs/1902.03654), 2019

A [TKS](https://www.tks.world) Create project. MIT license. `tests/emulator/bootrom.ts` is Raspberry Pi's [Pico boot ROM](https://github.com/raspberrypi/pico-bootrom), under its own license.
