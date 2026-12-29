"""Light needed by on-off keying and PPM with three kinds of receiver.

one sample: a single look at each slot (what compare.py does)
vote:       the same comparator as the gap code, looked at 40 times a slot, majority wins
average:    the best simple receiver, which averages the light over each slot
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c

POWERS = [8, 10, 12, 14, 16, 18, 20, 22, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80, 90, 100]
WAYS = ["one sample", "vote", "average"]
PACKETS = 300

def slots(y, n):
    """samples from 2 to 10 us of each 10 us slot, one row per slot"""
    per, start = int(c.SLOT * c.FS), int(3e-6 * c.FS)         # the first slot starts at 1 us
    at = start + np.arange(n)[:, None] * per + np.arange(int(8e-6 * c.FS))
    return y[at]

def run(kind, bits, way, p, seed):
    rng = np.random.default_rng(seed)
    i = c.RESP * p * 1e-9
    if kind == "ook":
        b = rng.integers(0, 2, PACKETS * c.PACKET_BITS)
        n = len(b)
        e = np.diff(np.concatenate(([0], b, [0])))
        s, f = np.flatnonzero(e == 1) * c.SLOT, np.flatnonzero(e == -1) * c.SLOT
        on = b.sum()
    else:
        m = 1 << bits
        ns = -(-c.PACKET_BITS // bits)
        packets = PACKETS if bits == 2 else 60
        v = rng.integers(0, m, packets * ns)
        n = len(v) * m
        s = (np.arange(len(v)) * m + v) * c.SLOT
        f, on = s + c.SLOT, len(v)
    y = c.waveform(s + 1e-6, f + 1e-6, n * c.SLOT, i, rng)
    w = slots(y, n)
    score = {"one sample": lambda: w[:, -11], "vote": lambda: (w > i / 2).mean(1), "average": lambda: w.mean(1)}[way]()
    if kind == "ook":
        ok = ((score > (0.5 if way == "vote" else i / 2)) == b).reshape(PACKETS, -1).all(1)
        data = 384 * PACKETS
    else:
        ok = (score.reshape(-1, m).argmax(1) == v).reshape(packets, -1).all(1)
        data = 384 * packets
    return ok.mean(), p * 1e-9 * on * c.SLOT / data * 1e15, data / (n * c.SLOT) / 1e3

def scan(a):
    name, kind, bits, way = a
    for p in POWERS:
        ok, fj, kbps = run(kind, bits, way, p, p * 7 + bits)
        if ok >= 0.99:
            return dict(name=name, way=way, need_nw=p, fj_per_bit=round(fj), kbps=round(kbps, 1), ok=round(float(ok), 3))
    return dict(name=name, way=way, need_nw=None)

if __name__ == "__main__":
    jobs = [(n, k, b, w) for n, k, b in (("On-off keying", "ook", 1), ("4-PPM", "ppm", 2), ("64-PPM", "ppm", 6)) for w in WAYS]
    with ProcessPoolExecutor(5) as ex:
        rows = list(ex.map(scan, jobs))
    for r in rows: print(r)
    json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fair_light.json"), "w"), indent=1)
