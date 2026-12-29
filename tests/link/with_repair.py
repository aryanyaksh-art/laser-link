"""The real codec, with its repair data, through the light and noise model.

Finds the least light at which 99% of blocks arrive, for each step size and two
receivers: "edge" times each rising edge, "shape" is software/receive.py.
Uses the same laser, sensor and noise as compare.py. Writes with_repair.json.
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import codec
from receive import find_flashes

POWERS = [14, 16, 18, 20, 22, 24, 26, 28, 31, 34, 37, 40, 44, 48, 53, 58, 65, 72, 80, 90, 100, 120, 150, 200, 400]
BURSTS = 50             # of 4 blocks

def edges(y, i):
    """rising edges from a comparator with hysteresis, in us"""
    hi, lo = i * 0.55, i * 0.45
    s = np.zeros(len(y), np.int8)
    s[y >= hi], s[y < lo] = 1, -1
    k = np.flatnonzero(s)
    s = s[k]
    q = k[1:][(s[1:] == 1) & (s[:-1] == -1)] - 1
    return np.round((q + (hi - y[q]) / (y[q + 1] - y[q])) / c.FS / c.COUNTER) * c.COUNTER * 1e6

def run(way, step, p, wobble, bursts=BURSTS, seed=()):
    k, rng = codec.get(step), np.random.default_rng([step, p, wobble, *seed])
    ok = wrong = flashes = 0
    air = 0.0
    for _ in range(bursts):
        sent = [rng.bytes(codec.PAYLOAD) for _ in range(4)]
        g = np.array(k.burst(k.split(b"".join(sent)))) * k.step_us * 1e-6
        t = 5e-6 + np.concatenate(([0], np.cumsum(g)))
        air += t[-1] - t[0]
        flashes += len(t)
        t = t + rng.normal(0, wobble * 1e-9, len(t))
        i = c.RESP * p * 1e-9
        y = c.waveform(t, t + c.SLOT, t[-1] + 20e-6, i, rng)
        seen = edges(y, i) if way == "edge" else find_flashes(y > i / 2, c.FS / 1e6)[0]
        got, _ = k.decode(np.diff(seen) / k.step_us, tries=300)
        for b, (_, data) in got.items():
            if b < 4 and data == sent[b]:
                ok += 1
            else:
                wrong += 1
    bits = bursts * 4 * codec.PAYLOAD * 8
    return ok / (bursts * 4), wrong, bits / air / 1e3, p * 1e-9 * flashes * c.SLOT / bits * 1e15

def scan(a):
    way, step, wobble = a
    row = dict(receiver=way, step_us=round(step * 0.2, 1), wobble_ns=wobble, need_nw=None, wrong=0)
    for p in POWERS:
        if run(way, step, p, wobble, 5)[0] < 0.9:       # far too dim: do not spend time on it
            continue
        ok, wrong, kbps, fj = run(way, step, p, wobble)
        row["wrong"] += wrong
        if ok >= 0.99:
            return {**row, "need_nw": p, "kbps": round(float(kbps), 1), "fj_per_bit": round(float(fj)), "ok": round(ok, 4)}
    return row

if __name__ == "__main__":
    jobs = [(w, s, j) for j in (20, 60) for s in (2, 3, 4, 5) for w in ("edge", "shape")]
    with ProcessPoolExecutor(6) as ex:
        rows = list(ex.map(scan, jobs))
    for r in rows:
        print(r)
    json.dump(rows, open(os.path.join(HERE, "with_repair.json"), "w"), indent=1)
