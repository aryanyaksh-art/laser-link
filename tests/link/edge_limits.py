"""What could spoil the edge code on a real laser? Unsteady timing, and a laser that switches slowly.

wobble: share of blocks arriving with 1% of flashes lost (100 blocks per cell).
switching: share arriving in a bright beam (1 uW) when the laser takes longer to
turn on and off (80 blocks per cell), for the edge code and the gap code.
Takes about a minute. Writes edge_limits.json.
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c
import with_repair as w                 # also finds software/
import edge_light as e
import test_edgecode as t

STEPS = (2, 3, 4, 5, 10, 20)
WOBBLES = (30, 60, 100, 150, 250, 400)
TAUS = (0.3, 1, 2, 3, 4, 5)             # us, time constant of the laser switching

def job(a):
    kind, step, x = a
    if kind == "wobble":
        return t.trial((step, dict(loss=0.01, wobble=x / 1000), x, 25)) / 100
    pole = np.exp(-1 / (c.FS * x * 1e-6))
    c.B1, c.A1 = [1 - pole], [1, -pole]
    return e.run(step, 1000, 60, 20)[0] if kind == "edge" else w.run("shape", step, 1000, 60, 20)[0]

if __name__ == "__main__":
    jobs = [("wobble", s, x) for s in STEPS for x in WOBBLES] + [(k, s, x) for k in ("edge", "gap") for s in STEPS[:4] for x in TAUS]
    with ProcessPoolExecutor(4) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    for title, kind, steps, across in (("Edge code, wobble in ns", "wobble", STEPS, WOBBLES), ("Edge code, laser switching time in us", "edge", STEPS[:4], TAUS),
                                       ("Gap code, laser switching time in us", "gap", STEPS[:4], TAUS)):
        print(f"{title:40}" + "".join(f"{x:>7}" for x in across))
        out[title] = {f"{s * 0.2:.1f}": {str(x): got[kind, s, x] for x in across} for s in steps}
        for s in steps:
            print(f"   {s * 0.2:.1f} us steps{'':25}" + "".join(f"{got[kind, s, x]:7.0%}" for x in across))
    json.dump(out, open(os.path.join(w.HERE, "edge_limits.json"), "w"), indent=1)
