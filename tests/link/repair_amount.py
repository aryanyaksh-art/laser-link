"""How much repair should a block carry? Speed, light needed, and what each amount survives, at 0.2 us steps, the fastest.

Light: least per bit at which 98% of blocks arrive, 240 blocks per brightness.
Loss and blocked columns: share of blocks arriving on the first try, 300 blocks per cell.
Takes about two minutes. Writes repair_amount.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import with_repair as w                 # also finds software/
import edge_light as e
import edgecode
import test_edgecode as t

PARITY = (12, 16, 20, 24, 32, 40, 48)
LIGHT = (180, 210, 240, 270, 300)          # nW
CASES = [("2% lost", dict(loss=0.02)), ("3% lost", dict(loss=0.03)), ("5% lost", dict(loss=0.05)), ("8% lost", dict(loss=0.08)),
         ("40 blocked", dict(blocked=40)), ("40 blocked, 1% lost", dict(blocked=40, loss=0.01)), ("60 blocked", dict(blocked=60)), ("90 blocked", dict(blocked=90))]

def job(a):
    kind, parity, x, part = a
    if kind == "light":
        return e.run(1, x, 60, 40, (part,), parity=parity)
    return t.trial((1, dict(CASES[x][1], parity=parity), 40 + part, 50)) / 150

if __name__ == "__main__":
    jobs = [("light", p, x, k) for p in PARITY for x in LIGHT for k in range(2)] + [("case", p, x, k) for p in PARITY for x in range(len(CASES)) for k in range(2)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    print(f"{'repair':>6} {'kbit/s':>7} {'fJ/bit':>7}  " + "".join(f"{n:>21}" for n, _ in CASES))
    for p in PARITY:
        light = [[got["light", p, x, k] for k in range(2)] for x in LIGHT]
        share = [np.mean([r[0] for r in rs]) for rs in light]
        need = next((float(light[i][0][3]) for i in range(len(LIGHT)) if min(share[i:]) >= 0.98), None)
        row = {n: float(np.mean([got["case", p, i, k] for k in range(2)])) for i, (n, _) in enumerate(CASES)}
        out[p] = dict(kbps=float(light[0][0][2]), fj_per_bit=need, light=dict(zip(map(str, LIGHT), map(float, share))), **row)
        print(f"{p:6} {out[p]['kbps']:7.1f} {need or 0:7.0f}  " + "".join(f"{v:21.1%}" for v in row.values()), " ".join(f"{s:.2f}" for s in share))
    json.dump(out, open(os.path.join(w.HERE, "repair_amount.json"), "w"), indent=1)
