"""Simulation: the auto setting (oneway.py) against the safe one, with about the same light.

auto sends the message once at a fast setting and its spare parts at the safe one. Every burst goes through the real decoder.
Prints how many of 30 messages of 18 KB arrive in each case, and how much light it took until those were whole. Takes about one and a half minutes.
Run: python compare_auto.py
"""
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import oneway as ow

MESSAGES, PARTS, AT_ONCE = 30, 120, 5
# wobble in us, share of bursts lost, and how the laser switches (see oneway.Air)
CASES = {
    "steady beam, 14 ns of wobble": (0.014, 0, None),
    "18 ns": (0.018, 0, None),
    "18 ns, 1 in 3 bursts lost": (0.018, 1 / 3, None),
    "14 ns, a laser that switches slowly": (0.014, 0, (0.3, 0.2, 0.3)),
    "unsteady beam, 60 ns": (0.06, 0, None),
    "150 ns": (0.15, 0, None),
    "150 ns, 1 in 3 bursts lost": (0.15, 1 / 3, None),
    "150 ns, half of the bursts lost": (0.15, 1 / 2, None),
}


def trial(job):
    """-> (arrived, something wrong arrived, ms of light until then) for a few messages"""
    name, setting, seed = job
    wobble, lost, slow = CASES[name]
    r, out = np.random.default_rng([seed, list(CASES).index(name)]), []
    for _ in range(AT_ONCE):
        message, got, light = r.bytes(ow.room(setting) * PARTS - 5), [], 0
        ear = ow.Listener(lambda data, stats: got.append(data))
        air = ow.Air(int(r.integers(1 << 30)), ppm=r.uniform(-60, 60), wobble=wobble, loss=0.001, slow=slow)
        for burst in ow.plan(message, int(r.integers(1 << 16)), setting):
            light += burst[2]
            if r.random() >= lost:
                air.on, air.off, air.now = [], [], 0.0
                air.send([burst])
                ear.take("runs", air.runs())
                ear.take("quiet")
            if got:
                break
        out.append((got == [message], bool(got) and got != [message], light / 1000 if got else np.nan))
    return out


def main():
    jobs = [(name, setting, seed) for seed in range(MESSAGES // AT_ONCE) for name in CASES for setting in ("safe", ow.AUTO)]
    with ProcessPoolExecutor(max(1, min(6, (os.cpu_count() or 2) - 2))) as ex:
        results = list(ex.map(trial, jobs))
    print(f"{'':38}{'safe: arrive, after':>24}{'auto: arrive, after':>24}   wrong")
    for name in CASES:
        row, wrong = "", 0
        for setting in ("safe", ow.AUTO):
            got = np.array(sum((x for job, x in zip(jobs, results) if job[:2] == (name, setting)), []))
            row += f"{f'{got[:, 0].sum():.0f} of {len(got)}':>14}{np.nanmean(got[:, 2]):7.0f} ms"
            wrong += int(got[:, 1].sum())
        print(f"{name:38}{row}{wrong:8}")
    print("The times are averages of the messages that arrived.")


if __name__ == "__main__":
    main()
