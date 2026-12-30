"""Speed and light per bit for every pattern: about 600 fresh blocks at each brightness (1,200 for the gap code, whose blocks are smaller), with 95% ranges.

All use the same laser, sensor, noise and 60 ns of wobble. The edge code, on-off
keying and PPM share the same blocks (190 bytes, or 210 at 0.2 us steps), repair and decoding of doubtful
readings. The gap code keeps its own 47-byte blocks. "Light needed" is the dimmest level where 99%
of blocks arrive, and stay above 99% at every brighter level tested. The range
runs from the dimmest level that could be at 99% to the first that surely is,
going by 95% intervals. Writes light_range.json.
To redo only some rows, name them: python light_range.py "PPM, 0.4 us"
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import edge_light as e
import fair_repair as f
import ppm_repair as q
import with_repair as w
from compare_codes import interval

WOBBLE, PARTS = 60, 6
ROWS = {"On-off keying": ("onoff", [5, 6, 7, 8, 9, 10, 11, 12]),
        "Gap code, 1.0 us": (5, [18, 20, 22, 24, 26, 28, 30, 33]),
        "Gap code, 0.8 us": (4, [22, 24, 26, 28, 30, 32, 35, 38]),
        "Gap code, 0.6 us": (3, [28, 31, 34, 37, 40, 44, 48, 53]),
        "Gap code, 0.4 us": (2, [58, 65, 72, 80, 90, 100, 115, 130]),
        "Edge code, 1.0 us": (("edge", 5), [24, 27, 30, 33, 36, 40, 44, 50]),
        "Edge code, 0.8 us": (("edge", 4), [30, 33, 36, 40, 44, 48, 53, 60]),
        "Edge code, 0.6 us": (("edge", 3), [40, 44, 48, 53, 58, 64, 72, 80]),
        "Edge code, 0.4 us": (("edge", 2), [80, 90, 100, 115, 130, 150, 170, 200]),
        "Edge code, 0.2 us": (("edge", 1), [180, 210, 240, 270, 300, 350, 400, 500]),
        "64-PPM, 1.0 us": (("fine", 1.0, 6), [13, 14, 15, 16, 18, 20, 23]),
        "64-PPM, 0.6 us": (("fine", 0.6, 6), [22, 24, 26, 29, 32, 36, 40]),
        "64-PPM, 0.4 us": (("fine", 0.4, 6), [36, 40, 45, 52, 60, 68]),
        "32-PPM, 0.4 us": (("fine", 0.4, 5), [45, 50, 56, 64, 72, 80, 92]),
        "16-PPM, 1.0 us": (("fine", 1.0, 4), [13, 15, 17, 19, 21, 24, 27]),
        "16-PPM, 0.8 us": (("fine", 0.8, 4), [15, 17, 19, 21, 24, 27, 31]),
        "16-PPM, 0.6 us": (("fine", 0.6, 4), [20, 23, 26, 29, 32, 36, 40]),
        "16-PPM, 0.4 us": (("fine", 0.4, 4), [50, 56, 64, 72, 80, 90, 100]),
        "16-PPM, 0.2 us": (("finest",), [100, 120, 150, 180, 210, 250, 300, 350]),
        "4-PPM, 10 us": (("slots", 2), [4, 5, 6, 7, 8, 9, 10]),
        "64-PPM, 10 us": (("slots", 6), [4, 5, 6, 7, 8, 9, 10])}

def size(kind):
    """-> (bursts per job, blocks per burst)"""
    return (50, 4) if isinstance(kind, int) else (34, e.BLOCKS)

def job(a):
    kind, p, part = a
    bursts = size(kind)[0]
    if kind == "onoff":
        return f.run(p, WOBBLE, bursts, (part + 1,))
    if isinstance(kind, tuple) and kind[0] == "edge":
        return e.run(kind[1], p, WOBBLE, bursts, (part + 1,))
    if isinstance(kind, tuple):
        return q.run(kind, p, WOBBLE, bursts, (part + 1,))
    return w.run("shape", kind, p, WOBBLE, bursts, (part + 1,))

def summary(rows):
    """-> (light needed, low end, high end) in fJ per bit; None where the test did not reach it"""
    good = [r for i, r in enumerate(rows) if all(s["share"] >= 0.99 for s in rows[i:])]
    could = [r for i, r in enumerate(rows) if r["high"] >= 0.99]
    sure = [r for i, r in enumerate(rows) if all(s["low"] >= 0.99 for s in rows[i:])]
    return [x[0]["fj_per_bit"] if x else None for x in (good, could, sure)]

if __name__ == "__main__":
    path = os.path.join(w.HERE, "light_range.json")
    chosen = {k: v for k, v in ROWS.items() if k in sys.argv[1:]} or ROWS
    jobs = [(s, p, k) for s, ps in chosen.values() for p in ps for k in range(PARTS)]
    jobs.sort(key=lambda j: j[0] != ("slots", 6))               # the slowest first
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = json.load(open(path)) if chosen is not ROWS and os.path.exists(path) else {}
    for name, (s, ps) in chosen.items():
        rows, n = [], PARTS * size(s)[0] * size(s)[1]
        for p in ps:
            r = [got[s, p, k] for k in range(PARTS)]
            good = round(sum(x[0] for x in r) * n / PARTS)
            lo, hi = interval(good, n)
            rows.append(dict(nw=p, share=good / n, low=lo, high=hi, wrong=sum(x[1] for x in r),
                             kbps=float(sum(x[2] for x in r) / PARTS), fj_per_bit=float(sum(x[3] for x in r) / PARTS)))
        need, lo, hi = summary(rows)
        out[name] = dict(kbps=rows[0]["kbps"], fj_per_bit=need, low=lo, high=hi, wrong=sum(r["wrong"] for r in rows), rows=rows)
        show = lambda v: "?" if v is None else f"{v:.0f}"
        print(f"{name:18} {out[name]['kbps']:6.1f} kbit/s  {show(need):>4} fJ ({show(lo)} to {show(hi)})  wrong {out[name]['wrong']}   "
              + " ".join(f"{r['nw']}:{r['share']:.3f}" for r in rows), flush=True)
    json.dump(out, open(path, "w"), indent=1)
