"""What could spoil the codes on a real laser? Unsteady timing, slow switching, a badly set threshold.

wobble: share of blocks arriving with 1% of flashes lost (102 blocks per cell).
switching: share arriving in a bright beam (1 uW) when the laser takes longer to
turn on and off (60 blocks per cell, 80 for the gap code). "learned" first learns the laser's
switching from 12 known bursts, as the laptop app does.
steady: light needed by the finest step, on beams with little wobble (600 blocks per cell).
Takes about two minutes. Writes edge_limits.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c
import with_repair as w                 # also finds software/
import edge_light as e
import fair_repair as f
import test_edgecode as t

STEPS = (1, 2, 3, 4, 5, 10, 20)
WOBBLES = (20, 30, 60, 100, 150, 250, 400)
TAUS = (0.3, 1, 2, 3, 4, 5, 7, 9)       # us, time constant of the laser switching
LIGHT = (170, 200, 230, 260, 300)       # nW

def job(a):
    kind, step, x, *more = a
    if kind == "wobble":
        return t.trial((step, dict(loss=0.01, wobble=x / 1000), x, 34)) / 102
    pole = np.exp(-1 / (c.FS * (0.3 if kind == "steady" else x) * 1e-6))    # set for every job: workers are reused
    c.B1, c.A1 = [1 - pole], [1, -pole]
    if kind == "steady":
        return e.run(step, more[0], x, 50, (more[1],))
    if kind == "onoff":
        return f.run(1000, 60, 20)[0]
    if kind == "gap":
        return w.run("shape", step, 1000, 60, 20)[0]
    return e.run(step, 1000, 60, 20, fixed=kind != "edge", level=0.25 if kind == "low" else 0.5)[0]

if __name__ == "__main__":
    tables = (("Edge code, wobble in ns", "wobble", STEPS, WOBBLES),
              ("Edge code, switching time in us", "edge", STEPS[1:5], TAUS),
              ("Edge code, learned, switching time in us", "learned", STEPS[1:5], TAUS),
              ("Edge code, learned, threshold at 25%", "low", STEPS[1:5], TAUS),
              ("Gap code, switching time in us", "gap", STEPS[1:5], TAUS),
              ("On-off keying, switching time in us", "onoff", (50,), TAUS))
    jobs = [(kind, s, x) for _, kind, steps, across in tables for s in steps for x in across]
    jobs += [("steady", 1, x, p, k) for x in (20, 30) for p in LIGHT for k in range(4)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    for title, kind, steps, across in tables:
        print(f"{title:42}" + "".join(f"{x:>7}" for x in across))
        out[title] = {f"{s * 0.2:.1f}": {str(x): got[kind, s, x] for x in across} for s in steps}
        for s in steps:
            print(f"   {s * 0.2:4.1f} us{'':32}" + "".join(f"{got[kind, s, x]:7.1%}" for x in across))
    for x in (20, 30):
        rows = []
        for p in LIGHT:
            r = [got["steady", 1, x, p, k] for k in range(4)]
            rows.append(dict(nw=p, share=float(np.mean([q[0] for q in r])), wrong=sum(q[1] for q in r),
                             kbps=float(np.mean([q[2] for q in r])), fj_per_bit=float(np.mean([q[3] for q in r]))))
        out[f"Edge code, 0.2 us steps, {x} ns of wobble"] = rows
        print(f"0.2 us steps, {x} ns wobble:", ", ".join(f"{r['fj_per_bit']:.0f} fJ {r['share']:.1%}" for r in rows),
              f"  {rows[0]['kbps']:.0f} kbit/s, wrong {sum(r['wrong'] for r in rows)}")
    json.dump(out, open(os.path.join(w.HERE, "edge_limits.json"), "w"), indent=1)
