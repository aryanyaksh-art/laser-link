"""How long may the beam be blocked? Share of blocks that arrive on the first try, by flashes blocked in a row.

The edge code with its usual repair and with the strong one for lossy beams, and
the gap code. 60 ns of wobble, 0.4 us steps, the blockage starts at a random
flash. 600 blocks per cell (800 for the gap code). Takes about a minute. Writes edge_blocked.json.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import with_repair as w                 # also finds software/
import blocks, codec, test_edgecode as t

BLOCKED = (0, 6, 10, 20, 30, 40, 50, 60, 70, 80, 100, 120)
WAYS = ((blocks.PARITY, "Edge code"), (blocks.STRONG, "Edge code, strong repair"), ("gap", "Gap code"))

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
    return good / (4 * bursts)

def job(a):
    way, x, seed = a
    if way == "gap":
        return gap(x, seed, 50)
    return t.trial((2, dict(blocked=x, parity=way), 100 + seed, 50)) / 150

if __name__ == "__main__":
    jobs = [(k, x, s) for k, _ in WAYS for x in BLOCKED for s in range(4)]
    with ProcessPoolExecutor(6) as ex:
        got = dict(zip(jobs, ex.map(job, jobs)))
    out = {}
    print(f"{'flashes blocked':28}" + "".join(f"{x:>7}" for x in BLOCKED))
    for k, name in WAYS:
        out[name] = {str(x): sum(got[k, x, s] for s in range(4)) / 4 for x in BLOCKED}
        print(f"{name:28}" + "".join(f"{v:7.1%}" for v in out[name].values()))
    json.dump(out, open(os.path.join(w.HERE, "edge_blocked.json"), "w"), indent=1)
