"""The edge code through the same light and noise model as every other pattern.

Each edge gets its own 60 ns of wobble, which is harder than the gap code's
test, where both ends of a flash move together.
"""
import numpy as np

import compare as c
import with_repair as w                 # also finds software/
import edgecode

def learn(p, wobble, rng, level=0.5):
    """What the laptop app does first: send 12 known bursts and learn how the laser switches"""
    runs = []
    for n in range(12):
        k = edgecode.get(edgecode.KNOWN[n % 3])
        burst = k.burst(k.split(rng.bytes(k.payload)))
        on, off = k.times(burst)
        a, b = (5e-6 + t * 1e-6 + rng.normal(0, wobble * 1e-9, len(t)) for t in (on, off))
        i = c.RESP * p * 1e-9
        seen = edgecode.find_edges(c.waveform(a, b, b[-1] + 40e-6, i, rng) > i * level, c.FS / 1e6)
        run = edgecode.match(*seen, on, off)
        if run:
            runs.append(run)
    return edgecode.EdgeFix().learn(runs)

BLOCKS = 3                              # blocks per burst

def run(step, p, wobble, bursts, seed=(), fixed=False, level=0.5, parity=None):
    """fixed: learn the laser's switching first. level: the threshold, as a share of the full signal"""
    k, rng = edgecode.get(step, parity), np.random.default_rng([55, int(step), p, wobble, *seed])
    fix = learn(p, wobble, np.random.default_rng([77, int(step), p, *seed]), level) if fixed else lambda on, off: (on, off)
    ok = wrong = 0
    air = lit = 0.0
    for _ in range(bursts):
        sent = [rng.bytes(k.payload) for _ in range(BLOCKS)]
        b = np.array(k.burst(k.split(b"".join(sent)))) * k.step_us * 1e-6
        on = 5e-6 + np.concatenate(([0], np.cumsum(b.sum(1))[:-1]))
        off = on + b[:, 0]
        air += off[-1] - on[0]
        lit += b[:, 0].sum()
        on, off = (t + rng.normal(0, wobble * 1e-9, len(t)) for t in (on, off))
        i = c.RESP * p * 1e-9
        y = c.waveform(on, off, off[-1] + 20e-6, i, rng)
        got, _ = k.decode(*fix(*edgecode.find_edges(y > i * level, c.FS / 1e6)))
        for n, (_, data) in got.items():
            if n < BLOCKS and data == sent[n]: ok += 1
            else: wrong += 1
    bits = bursts * BLOCKS * k.payload * 8
    return ok / (bursts * BLOCKS), wrong, bits / air / 1e3, p * 1e-9 * lit / bits * 1e15
