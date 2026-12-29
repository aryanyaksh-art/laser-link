"""How long may the beam be blocked? Share of blocks that arrive on the first try, by flashes blocked in a row.

Edge code with 4 and 8 blocks per burst, and the gap code with 4. 60 ns of wobble, 0.4 us steps,
the blockage starts at a random flash. 800 blocks per cell. Takes about a minute. Writes edge_blocked.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import with_repair as w                 # also finds software/
import codec, test_edgecode as t

BLOCKED = (0, 3, 6, 10, 15, 20, 25, 30, 40, 50, 60)

def gap(x, seed, bursts):
    c, r, good = codec.get(2), np.random.default_rng([8, x, seed]), 0
    for _ in range(bursts):
        data = [r.bytes(codec.PAYLOAD) for _ in range(4)]
        at = np.concatenate(([0], np.cumsum(c.burst(c.split(b"".join(data)))))) * c.step_us
        at = at + r.normal(0, 0.06, len(at))
        i = r.integers(len(at) - x)
        got, _ = c.decode(np.diff(np.delete(at, np.arange(i, i + x))) / c.step_us)
        for b, (_, d) in got.items():
            assert d == data[b], "wrong data accepted"
            good += 1
    return good

def job(a):
    kind, x, seed = a
    if kind == "gap":
        return gap(x, seed, 50)
    n = int(kind)
    return t.trial((2, dict(blocked=x, blocks=n), 100 + seed, 200 // n))

if __name__ == "__main__":
    jobs = [(k, x, s) for k in ("4", "8", "gap") for x in BLOCKED for s in range(4)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    print(f"{'flashes blocked':34}" + "".join(f"{x:>7}" for x in BLOCKED))
    for k, name in (("4", "Edge code, 4 blocks per burst"), ("8", "Edge code, 8 blocks per burst"), ("gap", "Gap code, 4 blocks per burst")):
        out[name] = {str(x): sum(got[k, x, s] for s in range(4)) / 800 for x in BLOCKED}
        print(f"{name:34}" + "".join(f"{v:7.1%}" for v in out[name].values()))
    json.dump(out, open(os.path.join(w.HERE, "edge_blocked.json"), "w"), indent=1)
