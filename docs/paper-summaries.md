# Paper summaries

## 1. Approaching the ultimate capacity limit in deep-space optical communication
Banaszek, Kunz, Jarzyna, Jachura — https://arxiv.org/html/1902.03654v1

**What it's about:** how many bits you can send per photon when the signal is very weak and background noise gets in the way (deep-space links).

**Key ideas**
- **Photon information efficiency (PIE)** = bits delivered per photon received.
- The best approach combines three things: filtering the signal in time so noise is rejected, detectors that count photons, and high-order formats like PPM (pulse-position), FSK (frequency) and BPSK Hadamard words.
- There is a theoretical ceiling (the Holevo bound): PIE = log2(1 + 1/n_b), where n_b is the background noise level. With n_b = 0.001, that is just under 10 bits per photon.
- Pulses should be bright enough to give several photocounts, so the receiver can tell signal from background.

**Take for our project**
- Bits per photon is what counts when light is scarce. Our link has plenty of light and a slow laser, so we count bits per second, and light per bit.
- High-order PPM is the baseline to beat.
- Noise level (n_b) decides the ceiling, so measure our background light carefully.

## 2. Greedy receiver for photon-efficient optical communication
Łukanowski — https://arxiv.org/html/2403.02634v2

**What it's about:** a simple receiver for PPM that decides slot by slot, using a tiny memory, and gets close to the best possible performance.

**Key ideas**
- Compares against direct detection (DD) and conditional pulse nulling (CPN).
- Reaches the quantum-optimal error scaling in the photon-starved regime, where CPN does worse.
- In a simulation of 128-PPM like NASA's Psyche mission, it closes half the gap to the theoretical bound (about 0.15 dB better than DD and CPN).
- Works with simple lookup tables, so it scales to very high modulation orders.

**Take for our project**
- A smart decision rule on the receiver side can add performance without new hardware. Our Pico could run a lightweight decoder like this.
- Our pulse patterns can be paired with a matching decoder, as a pair.

## Reading order
1. Banaszek et al. for the big picture and the PIE metric.
2. Łukanowski for receiver ideas.
3. Next: search for "multi-pulse PPM", "digital pulse interval modulation" and "coded PPM" to see the neighbouring pulse-shape schemes.
