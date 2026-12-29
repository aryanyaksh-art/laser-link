"""How sure are the light figures? 1,200 fresh blocks at each brightness, with 95% ranges.

with_repair.py and fair_repair.py stop at the first brightness where 198 of 200
blocks arrive. This measures the share arriving around that point much more
closely. 60 ns of wobble. Writes light_range.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import fair_repair as f
import with_repair as w
from compare_codes import interval

WOBBLE, PARTS, BURSTS = 60, 6, 50
ROWS = {"On-off keying": (None, [6, 7, 8, 9, 10, 11]),
        "Gap code, 1.0 us": (5, [24, 26, 28, 30, 32, 34, 38]),
        "Gap code, 0.8 us": (4, [32, 35, 38, 42, 46, 50, 55]),
        "Gap code, 0.6 us": (3, [50, 55, 60, 65, 70, 80, 90])}

def job(a):
    step, p, part = a
    return f.run(p, WOBBLE, BURSTS, (part + 1,)) if step is None else w.run("shape", step, p, WOBBLE, BURSTS, (part + 1,))

if __name__ == "__main__":
    jobs = [(s, p, k) for s, ps in ROWS.values() for p in ps for k in range(PARTS)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out, n = {}, PARTS * BURSTS * 4
    for name, (s, ps) in ROWS.items():
        out[name] = []
        for p in ps:
            r = [got[s, p, k] for k in range(PARTS)]
            good = round(sum(x[0] for x in r) * BURSTS * 4)
            lo, hi = interval(good, n)
            out[name].append(dict(nw=p, share=good / n, low=lo, high=hi, wrong=sum(x[1] for x in r),
                                  kbps=float(sum(x[2] for x in r) / PARTS), fj_per_bit=float(sum(x[3] for x in r) / PARTS)))
            print(f"{name:18} {p:3} nW {good / n:7.2%} ({lo:.2%} to {hi:.2%})  {out[name][-1]['fj_per_bit']:4.0f} fJ  {out[name][-1]['kbps']:.1f} kbit/s  wrong {out[name][-1]['wrong']}")
    json.dump(out, open(os.path.join(w.HERE, "light_range.json"), "w"), indent=1)
