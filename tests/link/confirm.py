"""Finer, independent check of the headline schemes. Writes confirm.json."""
import json, os, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c

POWERS = list(range(35, 125, 5))
SCHEMES = [("On-off keying", c.ook, 1, {}, 300), ("4-PPM", c.ppm, 2, {}, 300), ("64-PPM", c.ppm, 6, {}, 100),
           ("Gap code (6 bit, 1 us)", c.gap, 6, {"step": 1e-6}, 300), ("Gap code (5 bit, 1 us)", c.gap, 5, {"step": 1e-6}, 300)]

def scan(k):
    name, f, bits, kw, n = SCHEMES[k]
    seen = []
    for p in POWERS:
        ok, total, on = f(p * 1e-9, bits, n, np.random.default_rng(1000 * k + p + 77), **kw)
        seen.append((p, float(ok.mean())))
        if ok.mean() >= 0.99:
            return dict(name=name, need_nw=p, kbps=384 * n / total / 1e3, bits_per_flash=float(384 * n / on),
                        fj_per_bit=float(p * 1e-9 * on * c.SLOT / (384 * n) * 1e15), seen=seen)
    return dict(name=name, need_nw=None, seen=seen)

if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        rows = list(ex.map(scan, range(len(SCHEMES))))
    for r in rows:
        print(r)
    json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "confirm.json"), "w"), indent=1)
