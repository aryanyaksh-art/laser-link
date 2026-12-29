"""The edge code through the same light and noise model as every other pattern.

Each edge gets its own 60 ns of wobble, which is harder than the gap code's
test, where both ends of a flash move together.
"""
import numpy as np

import compare as c
import with_repair as w                 # also finds software/
import codec, edgecode

def run(step, p, wobble, bursts, seed=()):
    k, rng = edgecode.get(step), np.random.default_rng([55, step, p, wobble, *seed])
    ok = wrong = 0
    air = lit = 0.0
    for _ in range(bursts):
        sent = [rng.bytes(codec.PAYLOAD) for _ in range(4)]
        b = np.array(k.burst(k.split(b"".join(sent)))) * k.step_us * 1e-6
        on = 5e-6 + np.concatenate(([0], np.cumsum(b.sum(1))[:-1]))
        off = on + b[:, 0]
        air += off[-1] - on[0]
        lit += b[:, 0].sum()
        on, off = (t + rng.normal(0, wobble * 1e-9, len(t)) for t in (on, off))
        i = c.RESP * p * 1e-9
        y = c.waveform(on, off, off[-1] + 20e-6, i, rng)
        got, _ = k.decode(*edgecode.find_edges(y > i / 2, c.FS / 1e6))
        for n, (_, data) in got.items():
            if n < 4 and data == sent[n]: ok += 1
            else: wrong += 1
    bits = bursts * 4 * codec.PAYLOAD * 8
    return ok / (bursts * 4), wrong, bits / air / 1e3, p * 1e-9 * lit / bits * 1e15
