# Outline: Medium article and paper

One set of results feeds both. The numbers come from the real laser. Until then, anything from `tests/RESULTS.md` gets called "simulated".

## The one-line story

I built a laser link for under $150 that carries data in the timing of its flashes: how long each one lasts, and how long the dark gap after it is. A cheap laser can only flash so often, and this gets more out of every flash.

## Medium article (about 1,000 words)

1. **Hook:** a photo or GIF of the laser sending a message.
2. **The problem:** a laser can only flash so many times a second, so each flash has to carry as much as possible.
3. **The idea:** put data in the wait between flashes, then in the length of each flash too. Draw one message all three ways.
4. **The build:** Pico, laser, sensor, and what it cost.
5. **What broke:** pick two or three.
   - Python was too slow to feed the laser, so the Pico's DMA hardware does it.
   - The decoder lost short messages until it learned where every burst must end.
   - I trained a neural network, and a straight line tied it.
   - My first comparison said the gap code needs half the light. It was unfair to on-off keying, and the fair one says it needs more. A better decoder then closed most of the difference.
6. **The result:** one chart, on-off keying and PPM against ours, on the same laser: speed and light per bit.
7. **What it means for space:** it fits short links with light to spare. From deep space, where light is scarce, PPM still wins.

## Paper (4 to 6 pages)

1. **Abstract:** written last.
2. **Introduction:** links are limited either by light or by how fast the laser can flash. This is about the second kind. For the first, cite Banaszek (the limit on bits per photon) and Łukanowski (simple receivers for PPM).
3. **Background:** on-off keying, PPM, and digital pulse interval modulation (DPIM). Gap coding is DPIM, a known method. The edge code is close to DPIWM, also known. Our part is tuning them to measured hardware limits, with a repair code for lost flashes and a beam test that picks the speed.
4. **Method:** circuit, Pico timing, code, repair, beam test.
5. **Simulation:** emulated Pico, circuit model, light and noise model.
6. **Experiment:** the same tests on the real link.
7. **Results:** simulated and measured side by side.
8. **Discussion:** where the two disagree, and why.
9. **References and code.** For DPIM and DPIWM, read and cite:
   - Ghassemlooy et al., "Digital pulse interval and width modulation", Microwave and Optical Technology Letters 11(4), pp. 231-236, 1996
   - Ghassemlooy et al., "Digital pulse interval modulation for optical communications", IEEE Communications Magazine, 1998
   - Mahdiraji et al., "Comparison of Selected Digital Modulation Schemes (OOK, PPM and DPIM) for Wireless Optical Communications", IEEE SCOReD, 2006

## What to collect once the parts arrive

- [ ] Photos of every build stage, and a video of the first message received
- [ ] Real timing wobble, from `bench_test.py`
- [ ] Speed and blocks arriving at each step size
- [ ] On-off keying against the gap code and the edge code on the same laser, from `compare_codes.py`
- [ ] Proof that blocking the beam stops the data
- [ ] The same tests with the beam dimmed and at two or three distances
- [ ] Final cost, from the receipts
