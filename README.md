<p align="center"><img src="docs/banner.svg" alt="Laser Link: data in the time between laser flashes" width="100%"></p>

<p align="center">
  <a href="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/aryanyaksh-art/laser-link/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-1f2722?style=flat-square">
  <img alt="hardware" src="https://img.shields.io/badge/hardware-Raspberry%20Pi%20Pico-1f2722?style=flat-square">
  <img alt="status" src="https://img.shields.io/badge/status-simulation%20only-e0a21a?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-1f2722?style=flat-square">
</p>

# Laser Link

A cheap laser can only flash so many times a second. This project gets more data out of every flash by putting the message in **the time between flashes**. In simulation it sends data **up to 79% faster than on-off keying**, the ordinary way, with the same laser, sensor and repair code. The top speed takes more light per bit. A gentler setting is 30% faster for 17% more light.

The code, circuit and tests are done. The parts are being ordered, and the real link is next.

<p align="center"><img src="docs/demo.gif" alt="A picture arriving block by block over a simulated beam" width="85%"><br><sub>A picture arriving over a simulated beam that loses 2% of its flashes. Gaps fill in when missing blocks are sent again.</sub></p>

## The idea

<p align="center"><img src="docs/same-message.svg" alt="The same six letters sent with on-off keying and with the gap code" width="100%"></p>

The laser is rated for 50,000 flashes a second, so a flash can't be shorter than 10 µs. But the Pico can time *when* a flash starts far more finely than that. Each wait is one of 64 lengths, as little as 0.4 µs apart, so it carries 6 bits.

The picture shows the word "photon" sent both ways with 0.6 µs steps, before repair data is added. It is a typical case, close to the average.

## Results

<p align="center"><img src="tests/link/comparison.png" alt="Speed against light needed per bit for the gap code, 16-PPM and on-off keying" width="90%"></p>

| With repair data included | Speed | Light per bit |
|---|---|---|
| On-off keying | 76 kbit/s | 51 fJ |
| Gap code, 0.8 µs steps | 98 kbit/s | 59 fJ |
| Gap code, 0.6 µs steps | 112 kbit/s | 77 fJ |
| **Gap code, 0.4 µs steps** | **135 kbit/s** | 164 fJ |
| 16-PPM, the fastest PPM tested | 87 to 117 kbit/s | 63 to 211 fJ |

- **It beats PPM on speed too**, by about 13 to 19% at similar light.

- **It repairs itself.** With 2% of flashes lost, 98% of blocks still arrive. Without repair, 26% do.
- **It rejects false flashes** and recovers after the beam is briefly blocked.
- **It never accepted wrong data** in any test.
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
python compare_codes.py --demo                     # both methods on the same beam
```

**Check our numbers:** open the notebook, then choose **Run all**. It takes about 15 minutes and holds all the code it needs.

<a href="https://colab.research.google.com/github/aryanyaksh-art/laser-link/blob/main/tests/check_our_results.ipynb"><img alt="Open in Colab" src="https://colab.research.google.com/assets/colab-badge.svg"></a>

## How it works

<p align="center"><img src="docs/how-it-works.svg" alt="Laptop to Pico to laser, then light sensor to Pico to laptop" width="100%"></p>

One Pico does both ends. It records the sensor up to 25 million times a second, and the laptop works out where each flash was.

## Build it

The parts cost **$97 CAD** with shipping: a Raspberry Pi Pico H, a 5 mW red laser module (Adafruit 1056), SFH 213 photodiodes, an MCP6022 op-amp and a basic electronics kit.

Follow the **[picture build guide](docs/build-guide.md)**: one wire, then an LED, then the laser. After each step, `python check_parts.py` says PASS, or names the problem and what to try. **Never look into the beam or its reflection.**

## What's in here

| Folder | What it holds |
|---|---|
| [`software/`](software) | The code: [`codec.py`](software/codec.py) (gap code and repair), [`receive.py`](software/receive.py) (finds flashes), [`onoff.py`](software/onoff.py) (on-off keying), the apps, and [`check_parts.py`](software/check_parts.py) (tests each build step) |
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

Sending data in the time between pulses is a known method, called digital pulse interval modulation (DPIM). Our part is fitting it to a cheap laser that limits how often it can flash, and adding repair and automatic speed. When light is scarce, as it is from deep space, pulse-position modulation (PPM) is the better choice.

- Ghassemlooy et al., *Digital pulse interval modulation for optical communications*, IEEE Communications Magazine, 1998
- Mahdiraji et al., *Comparison of Selected Digital Modulation Schemes (OOK, PPM and DPIM) for Wireless Optical Communications*, IEEE SCOReD, 2006
- Banaszek et al., [*Approaching the ultimate capacity limit in deep-space optical communication*](https://arxiv.org/abs/1902.03654), 2019

A [TKS](https://www.tks.world) Create project. MIT license. `tests/emulator/bootrom.ts` is Raspberry Pi's [Pico boot ROM](https://github.com/raspberrypi/pico-bootrom), under its own license.
