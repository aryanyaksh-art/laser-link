"""Does the timing network help? Simulated laser, sensor and noise.

"plain" is the model used so far. "warm-up" adds an ASSUMED quirk: the laser
switches on later after a short rest (up to 0.4 us). Whether the real module
does this is unknown until it is measured.
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "software"), os.path.join(HERE, "..", "tests", "link")]
import codec, compare as c
from timing_net import Net, Line, train

def beam(gaps_us, nw, wobble, warm, rng, loss=0.0):
    """-> rising and falling edge times seen, in us"""
    t = 5 + np.concatenate(([0], np.cumsum(gaps_us)))
    rest = np.concatenate(([200], np.diff(t) - 10))
    on = t + rng.normal(0, wobble / 1000, len(t))
    off = on + 10
    on = on + warm * np.exp(-rest / 25)
    keep = rng.random(len(t)) >= loss
    i = c.RESP * nw * 1e-9
    y = c.waveform(on[keep] * 1e-6, off[keep] * 1e-6, (t[-1] + 25) * 1e-6, i, rng)
    hi, lo = i * 0.55, i * 0.45
    up = np.flatnonzero((y[:-1] < hi) & (y[1:] >= hi))
    dn = np.flatnonzero((y[:-1] >= lo) & (y[1:] < lo))
    rise, fall, last = [], [], -1
    for u in up:
        if u <= last: continue
        j = np.searchsorted(dn, u)
        if j == len(dn): break
        d = last = dn[j]
        rise.append(u + (hi - y[u]) / (y[u + 1] - y[u])); fall.append(d + (y[d] - lo) / (y[d] - y[d + 1]))
    q = lambda a: np.round(np.array(a) / c.FS / c.COUNTER) * c.COUNTER * 1e6
    return q(rise), q(fall)

def job(a):
    name, nw, wobble, warm, seed = a
    rng = np.random.default_rng(seed)
    runs = []
    while len(runs) < 40:                                       # about half a second of laser time
        g = rng.integers(100, 420, 260) * 0.2
        r, f = beam(g, nw, wobble, warm, rng)
        if len(r) == len(g) + 1: runs.append((r, f, g))
    ways = {"none": None, "line": train(Line(), runs), "network": train(Net(), runs)}
    out = {}
    for way, net in ways.items():
        fix = (lambda r, f: r) if net is None else net.correct
        test = np.random.default_rng(seed + 1)
        err = []
        for _ in range(15):
            g = test.integers(100, 420, 260) * 0.2
            r, f = beam(g, nw, wobble, warm, test)
            if len(r) == len(g) + 1: err.append(np.diff(fix(r, f)) - g)
        arrive = {}
        for step in codec.STEPS[:4]:
            k, ok, wrong = codec.get(step), 0, 0
            for _ in range(25):
                sent = [test.bytes(36) for _ in range(4)]
                r, f = beam(np.array(k.burst(k.split(b"".join(sent)))) * k.step_us, nw, wobble, warm, test, 0.01)
                for b, (_, d) in k.decode(np.diff(fix(r, f)) / k.step_us, tries=300)[0].items():
                    if b < 4 and d == sent[b]: ok += 1
                    else: wrong += 1
            arrive[round(k.step_us, 1)] = (ok, wrong)
        out[way] = (float(np.concatenate(err).std() * 1000), arrive)
    return name, out

CASES = [("plain, bright", 1000, 40, 0), ("plain, dim", 110, 20, 0), ("plain, very dim", 80, 20, 0),
         ("warm-up, bright", 1000, 40, 0.4), ("warm-up, dim", 110, 20, 0.4)]
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex:
        rows = list(ex.map(job, [(*x, 100 * i) for i, x in enumerate(CASES)]))
    print("gap error in ns, then blocks arriving out of 100 at 0.4 / 0.6 / 0.8 / 1.0 us steps, 1% of flashes lost")
    for name, out in rows:
        for way, (e, a) in out.items():
            print(f"{name:16} {way:8} {e:5.0f} ns  ", *[f"{ok:4d}" for ok, _ in a.values()], " wrong", sum(w for _, w in a.values()))
    json.dump(rows, open(os.path.join(HERE, "results.json"), "w"), indent=1)
