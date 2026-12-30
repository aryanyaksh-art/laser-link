"""What could spoil the codes on a real laser? Unsteady timing, slow switching, a badly set threshold.

wobble: share of blocks arriving with 1% of flashes lost (102 blocks per cell).
together: the same, when both ends of a flash are late or early by the same amount.
switching: share arriving in a bright beam (1 uW) when the laser takes longer to
turn on and off (60 blocks per cell, 80 for the gap code). "learned" first learns the laser's
switching from 12 known bursts, as the laptop app does.
steady: light needed by the finest step, on beams with little wobble (600 blocks per cell).
Takes a few minutes. Writes edge_limits.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare as c
import with_repair as w                 # also finds software/
import edge_light as e
import fair_repair as f
import edgecode, test_edgecode as t
from link import Demo

STEPS = (0, 0.5, 1, 2, 3, 4, 5, 10, 20)
STEADY = ((0, 20), (0, 30), (0.5, 45))    # (setting, wobble in ns) for the light test
SOME = (1, 2, 3, 4, 5)
WOBBLES = (20, 30, 45, 60, 100, 150, 250, 400)
TAUS = (0.3, 1, 2, 3, 4, 5, 7, 9)       # us, time constant of the laser switching
LIGHT = (200, 230, 260, 300, 350, 400)       # nW

def label(step):
    """0.2 us has three settings, by how much of the finest bit is data"""
    return f"0.2 {edgecode.FINE[step] / 1140:.0%}" if step in edgecode.FINE else f"{step * 0.2:.1f}"

def job(a):
    kind, step, x, *more = a
    if kind == "together":
        k, beam, r, good = edgecode.get(step), Demo(0.01, x / 1000, seed=int(x)), np.random.default_rng([int(2 * step), x]), 0
        for _ in range(34):
            data = [r.bytes(k.payload) for _ in range(3)]
            got, _ = k.decode(*edgecode.find_edges(*beam.record(k.pulses(k.burst(k.split(b"".join(data)))))))
            good += sum(got.get(i, (0, None))[1] == d for i, d in enumerate(data))
        return good / 102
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
              ("Edge code, both ends move together, ns", "together", STEPS, WOBBLES),
              ("Edge code, switching time in us", "edge", SOME, TAUS),
              ("Edge code, learned, switching time in us", "learned", SOME, TAUS),
              ("Edge code, learned, threshold at 25%", "low", SOME, TAUS),
              ("Gap code, switching time in us", "gap", SOME[1:], TAUS),
              ("On-off keying, switching time in us", "onoff", (50,), TAUS))
    jobs = [(kind, s, x) for _, kind, steps, across in tables for s in steps for x in across]
    jobs += [("steady", s, x, p, k) for s, x in STEADY for p in LIGHT for k in range(4)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    for title, kind, steps, across in tables:
        print(f"{title:42}" + "".join(f"{x:>7}" for x in across))
        out[title] = {label(s): {str(x): got[kind, s, x] for x in across} for s in steps}
        for s in steps:
            print(f"   {label(s):>7} us{'':29}" + "".join(f"{got[kind, s, x]:7.1%}" for x in across))
    for s, x in STEADY:
        rows = []
        for p in LIGHT:
            r = [got["steady", s, x, p, k] for k in range(4)]
            rows.append(dict(nw=p, share=float(np.mean([q[0] for q in r])), wrong=sum(q[1] for q in r),
                             kbps=float(np.mean([q[2] for q in r])), fj_per_bit=float(np.mean([q[3] for q in r]))))
        out[f"Edge code, {label(s)} us, light at {x} ns of wobble"] = rows
        print(f"{label(s)} us, {x} ns wobble:", ", ".join(f"{r['fj_per_bit']:.0f} fJ {r['share']:.1%}" for r in rows),
              f"  {rows[0]['kbps']:.0f} kbit/s, wrong {sum(r['wrong'] for r in rows)}")
    json.dump(out, open(os.path.join(w.HERE, "edge_limits.json"), "w"), indent=1)
