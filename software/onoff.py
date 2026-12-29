"""On-off keying: the ordinary way, for a fair comparison.

Light on for 1, off for 0, 10 us each: the fastest a 50 kHz laser allows. It
uses the same blocks, repair code and recording as the gap code, so the only
difference is how the bits become light.
"""
import numpy as np

import codec

SLOT_US = 10
MARK = [1, 1, 1, 1, 1, 0, 0, 1, 1, 0, 1, 0, 1]      # Barker code: shows where the burst starts


def burst(message_blocks):
    """list of 63-symbol blocks -> bits"""
    bits = list(MARK)
    for block in message_blocks:
        for s in block:
            bits += [s >> i & 1 for i in range(5, -1, -1)]
    return bits + [0]


def pulses(bits):
    """bits -> (on, period) in 0.2 us ticks. The last period covers any zeros at the end, so they get recorded too."""
    slot = round(SLOT_US / codec.TICK_US)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], bits, [0]))))
    on, off = edges[::2], edges[1::2]
    following = np.concatenate((on[1:], [max(off[-1] + 1, len(bits))]))
    return [(int(b - a) * slot, int(c - a) * slot) for a, b, c in zip(on, off, following)]


def decode(x, rate_mhz, blocks):
    """0/1 samples -> {index: (last, data)}"""
    n = int(round(SLOT_US * rate_mhz))
    x = np.asarray(x, np.float32) * 2 - 1
    total = np.concatenate(([0], np.cumsum(x, dtype=np.float64)))
    count = len(MARK) + blocks * codec.N * 6
    late = len(x) - count * n
    if late < 1:
        return {}
    at = lambda s, k: total[s + (k + 1) * n] - total[s + k * n]
    start = np.arange(late)
    score = sum((1 if m else -1) * at(start, k) for k, m in enumerate(MARK))
    s = int(np.median(np.flatnonzero(score >= score.max() - 0.5)))
    light = at(s, np.arange(len(MARK), count))
    out = {}
    for part in light.reshape(blocks, codec.N * 6):
        def open_with(flipped):
            bits = part > 0
            bits[list(flipped)] ^= True
            fixed = codec.rs_decode((bits.reshape(-1, 6) @ (1 << np.arange(5, -1, -1))).tolist(), [])
            return codec._open_block(fixed) if fixed else None
        got = open_with(()) or codec.second_choice(open_with, np.argsort(np.abs(part), kind="stable").tolist())
        if got:
            out[got[0]] = got[1], got[2]
    return out
