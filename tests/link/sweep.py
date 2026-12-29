"""Search gap-code settings for the best speed at each light level, then test laser timing wobble."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c

POWERS = [30, 36, 45, 55, 70, 90, 120, 160, 220]
GRID = [(b, s) for b in (4, 5, 6, 7) for s in (0.6, 1.0, 2.0, 3.0, 5.0)]

def need(a):
    name, f, bits, kw, seed = a
    n = 100 if bits >= 6 else 150
    for p in POWERS:
        ok, total, on = f(p * 1e-9, bits, n, np.random.default_rng(seed + p), **kw)
        if ok.mean() >= 0.99:
            return name, p, 384 * n / total / 1e3, 384 * n / on, p * 1e-9 * on * c.SLOT / (384 * n) * 1e15
    return name, None, 0, 0, 0

def wobble(bits, step_us, sd_ns, rng, packets=4000):
    ns = -(-c.PACKET_BITS // bits)
    e = np.diff(rng.normal(0, sd_ns, (packets, ns + 1)), axis=1) + rng.uniform(-12, 12, (packets, ns))
    return (np.abs(e) < step_us * 500).all(1).mean()

if __name__ == "__main__":
    jobs = [("On-off keying", c.ook, 1, {}, 1)] + [(f"{1 << b}-PPM", c.ppm, b, {}, 2) for b in (2, 4, 5, 6)]
    jobs += [(f"Gap {b} bit {s} us", c.gap, b, {"step": s * 1e-6}, 3) for b, s in GRID]
    with ProcessPoolExecutor(6) as ex:
        rows = list(ex.map(need, jobs))
    print(f"{'scheme':18}{'needs nW':>9}{'kbit/s':>8}{'bits/flash':>11}{'fJ/bit':>8}")
    for r in sorted(rows, key=lambda r: r[4]):
        print(f"{r[0]:18}{str(r[1]):>9}{r[2]:8.1f}{r[3]:11.2f}{r[4]:8.0f}")
    rng = np.random.default_rng(9)
    print("\npackets that survive laser timing wobble (rms ns)")
    sd = [20, 50, 100, 150, 200, 300, 500, 800]
    print(f"{'':18}" + "".join(f"{x:>6}" for x in sd))
    table = {}
    for b, s in [(7, .2), (6, .4), (5, .6), (5, 1.0), (6, 1.0), (6, 2.0), (6, 3.0), (6, 5.0)]:
        w = [wobble(b, s, x, rng) for x in sd]
        table[f"{b},{s}"] = w
        print(f"Gap {b} bit {s} us".ljust(18) + "".join(f"{x:6.2f}" for x in w))
    json.dump({"rows": rows, "sd": sd, "wobble": table}, open(sys.argv[1], "w"))
