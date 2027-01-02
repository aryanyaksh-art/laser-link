"""Checks the repair code against random lost flashes. Run: python test_codec.py"""
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import codec as c


def channel(gaps, step_us, drop, jitter_us, rng):
    """Sent gaps -> gaps seen after losing flashes and shifting the rest."""
    t, seen = 0, []
    for g in [0] + gaps:
        t += g * step_us
        if rng.random() >= drop:
            seen.append(t + rng.gauss(0, jitter_us))
    return [round((b - a) / 0.024) * 0.024 / step_us for a, b in zip(seen, seen[1:])]     # the Pico counts in 24 ns


def trial(a):
    step, drop, jitter, seed, n = a
    k = c.get(step)
    rng = random.Random(seed)
    good = wrong = slow = 0
    for _ in range(n):
        sent = [rng.randbytes(c.PAYLOAD) for _ in range(4)]
        gaps = k.burst(k.split(b"".join(sent)))
        seen = channel(gaps, k.step_us, drop, jitter, rng)
        t0 = time.perf_counter()
        got, _ = k.decode(seen)
        slow = max(slow, time.perf_counter() - t0)
        for i, (last, data) in got.items():
            if i < 4 and data == sent[i] and last == (i == 3):
                good += 1
            else:
                wrong += 1
    return step, drop, jitter, good, wrong, 4 * n, slow


def test_rs():
    rng = random.Random(1)
    for _ in range(600):
        w = c.rs_encode([rng.randrange(64) for _ in range(c.K)])
        errors = rng.randint(0, 4)
        spots = rng.sample(range(63), errors + c.PARITY - 2 * errors)
        bad = w[:]
        for i in spots:
            bad[i] ^= rng.randrange(1, 64)
        assert c.rs_decode(bad, sorted(spots[errors:])) == w


def test_messages():
    for step in c.STEPS:
        k = c.get(step)
        assert k.base * step >= 100, "flashes closer than 20 us"
        assert k.sync < 256, "gap does not fit in one byte"
        for size in (0, 1, 8, 36, 37, 500, 3000):
            m = os.urandom(size)
            got, _ = k.decode(k.burst(k.split(m)))
            assert c.join(got) == (m, []), (step, size)


def test_nearly_empty_block():
    """A full block, and then one with a single byte. Its 50 shortest gaps were once taken for false flashes, and nothing was read"""
    m = bytes.fromhex("e8555405951cb239f5c49204cd75b66554847e25bb200b09e99905b88891bbf5ecac042972")
    for step in c.STEPS:
        k = c.get(step)
        assert c.join(k.decode(k.burst(k.split(m)))[0]) == (m, []), step


def test_short():
    """One-block messages with exactly two flashes lost must nearly always survive."""
    rng, good, k = random.Random(1), 0, c.get(5)
    for _ in range(100):
        m = rng.randbytes(rng.randint(1, c.PAYLOAD))
        gaps, lost, seen, acc = k.burst(k.split(m)), rng.sample(range(2, 64), 2), [], 0
        for i, g in enumerate(gaps):
            acc += g
            if i not in lost:
                seen.append(acc)
                acc = 0
        got = c.join(k.decode(seen)[0])[0]
        assert got in (None, m), "wrong data accepted"
        good += got == m
    assert good >= 95, good


def test_grid():
    """Unsteady flashes, a sender whose clock is off, and flashes with no grid at all."""
    r = np.random.default_rng(3)
    #       step, wobble in steps, clock error, share of blocks that must arrive
    for step, wobble, clock, least in ((3, 0.18, 0, 0.98), (2, 0.18, 0, 0.98), (3, 0.12, 6e-5, 0.98), (2, 0.12, -6e-5, 0.98),
                                       (2, 0.12, 2e-5, 0.98), (5, 0.45, 0, 0), (50, 0.05, 1e-4, 0.98)):
        k, good = c.get(step), 0
        for _ in range(25):
            data = [r.bytes(c.PAYLOAD) for _ in range(4)]
            t = np.concatenate(([0], np.cumsum(k.burst(k.split(b"".join(data)))))) * (1 + clock)
            got, _ = k.decode(np.diff(t + r.normal(0, wobble, len(t))), tries=300)
            for i, (_, d) in got.items():
                assert i < 4 and d == data[i], "wrong data accepted"
                good += 1
        assert good >= least * 100, (step, wobble, clock, good)


if __name__ == "__main__":
    test_rs()
    test_messages()
    test_nearly_empty_block()
    test_short()
    test_grid()
    print("Reed-Solomon, message sizes, short messages and unsteady flashes: ok")
    cases = [(st, d, 0.06) for st in (3, 5) for d in (0, 0.005, 0.01, 0.02, 0.03, 0.05)] + [(5, 0.02, 0.15), (10, 0.02, 0.25)]
    jobs = [(*case, 100 * k + s, 25) for k, case in enumerate(cases) for s in range(4)]
    tot = {}
    with ProcessPoolExecutor(6) as ex:
        for st, d, j, g, w, n, slow in ex.map(trial, jobs):
            r = tot.setdefault((st, d, j), [0, 0, 0, 0])
            r[0] += g; r[1] += w; r[2] += n; r[3] = max(r[3], slow)
    print("  step  flashes lost  wobble   blocks ok   without repair   wrong data   slowest burst")
    for (st, d, j), (g, w, n, slow) in tot.items():
        plain = (1 - d) ** 66 * 100
        print(f"{st * c.TICK_US:4.1f}us {d * 100:8.1f}%  {j * 1000:5.0f} ns {g / n * 100:9.1f}% {plain:13.0f}% {w:12d} {slow:13.2f} s")
