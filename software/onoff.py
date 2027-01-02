"""On-off keying: the ordinary way, for a fair comparison.

Light on for 1, off for 0, 10 us each: the fastest a 50 kHz laser allows. It
uses the same blocks, repair and recording as the edge code, so the only
difference is how the bits become light.
"""
import numpy as np

import blocks
import codec

SLOT_US = 10
MARK = [1, 1, 1, 1, 1, 0, 0, 1, 1, 0, 1, 0, 1]      # Barker code: shows where the burst starts


def burst(some):
    """list of blocks (see blocks.py) -> bits"""
    bits = list(MARK)
    bits += np.unpackbits(blocks.mix(some).astype(np.uint8)).tolist()
    return bits + [0]


def pulses(bits):
    """bits -> (on, period) in 0.2 us ticks. The last period covers any zeros at the end, so they get recorded too."""
    slot = round(SLOT_US / codec.TICK_US)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], bits, [0]))))
    on, off = edges[::2], edges[1::2]
    following = np.concatenate((on[1:], [max(off[-1] + 1, len(bits))]))
    return [(int(b - a) * slot, int(c - a) * slot) for a, b, c in zip(on, off, following)]


def decode(x, rate_mhz, n_blocks, parity=None):
    """0/1 samples -> {index: (last, data)}"""
    n = SLOT_US * rate_mhz                                      # samples per bit. Not always a whole number
    x = np.asarray(x, np.float32) * 2 - 1
    total = np.concatenate(([0], np.cumsum(x, dtype=np.float64)))
    count = len(MARK) + n_blocks * blocks.SIZE * 8
    late = len(x) - round(count * n)
    if late < 1:
        return {}
    edge = np.round(np.arange(count + 1) * n).astype(int)
    at = lambda s, k: total[s + edge[k + 1]] - total[s + edge[k]]
    start = np.arange(late)
    score = sum((1 if m else -1) * at(start, k) for k, m in enumerate(MARK))
    s = int(np.median(np.flatnonzero(score >= score.max() - 0.5)))
    light = at(s, np.arange(len(MARK), count))
    out = {}
    light = light.reshape(-1, n_blocks, 8)
    for c in range(n_blocks):
        part = light[:, c]
        word = np.packbits(part > 0, axis=1).ravel()
        # the least certain bits, read the other way
        doubts = [{int(k // 8): int(word[k // 8]) ^ 128 >> int(k % 8)} for k in np.argsort(np.abs(part), axis=None, kind="stable")[:32]]
        got = blocks.get(parity).open(word, (), doubts)
        if got:
            (index, last, data), _ = got
            out[index] = last, data
    return out
