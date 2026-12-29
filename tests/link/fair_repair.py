"""On-off keying with the same repair code, through the light and noise model.

Same blocks, repair, flash timing wobble, noise and 99% rule as the edge code. The receiver averages the comparator output over each 10 us slot.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c
import with_repair as w                 # also finds software/
import blocks, codec, onoff

POWERS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 23, 26, 30]

BLOCKS = 3                              # blocks per burst

def run(p, wobble, bursts, seed=(), parity=None):
    b190 = blocks.get(parity)
    rng = np.random.default_rng([99, p, wobble, *seed])
    ok = wrong = lit = 0
    air = 0.0
    for _ in range(bursts):
        sent = [rng.bytes(b190.payload) for _ in range(BLOCKS)]
        bits = onoff.burst(b190.split(b"".join(sent)))
        on, period = np.array(onoff.pulses(bits)).T * codec.TICK_US
        t = 5 + np.concatenate(([0], np.cumsum(period[:-1]))) + rng.normal(0, wobble / 1000, len(on))
        i = c.RESP * p * 1e-9
        y = c.waveform(t * 1e-6, (t + on) * 1e-6, len(bits) * 1e-5 + 40e-6, i, rng)
        air += len(bits) * 1e-5
        lit += on.sum()
        for b, (_, data) in onoff.decode(y > i / 2, c.FS / 1e6, BLOCKS, parity).items():
            if b < BLOCKS and data == sent[b]: ok += 1
            else: wrong += 1
    bits = bursts * BLOCKS * b190.payload * 8
    return ok / (BLOCKS * bursts), wrong, bits / air / 1e3, p * 1e-9 * lit * 1e-6 / bits * 1e15

def scan(wobble):
    for p in POWERS:
        if run(p, wobble, 5)[0] < 0.9: continue
        ok, wrong, kbps, fj = run(p, wobble, 50)
        if ok >= 0.99:
            return dict(wobble_ns=wobble, need_nw=p, kbps=round(kbps, 1), fj_per_bit=round(float(fj)), ok=ok, wrong=wrong)

if __name__ == "__main__":
    with ProcessPoolExecutor(2) as ex:
        rows = list(ex.map(scan, (20, 60)))
    for r in rows: print(r)
    json.dump(rows, open(os.path.join(w.HERE, "fair_repair.json"), "w"), indent=1)
