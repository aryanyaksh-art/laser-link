"""Checks the edge code: message sizes, lost and false flashes, blocked beams, unsteady edges. Run: python test_edgecode.py"""
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import blocks
import codec
import edgecode
from link import Demo, EdgeLink


def channel(k, burst, r, loss=0, wobble=0.06, false=0, blocked=0, long=0, clock=0):
    """Sent burst -> edge times seen, in us. long: us that every flash looks too long"""
    b = np.array(burst) * k.step_us * (1 + clock)
    on = 20 + np.concatenate(([0], np.cumsum(b.sum(1))[:-1]))
    off = on + b[:, 0] + long
    end = off[-1]
    on, off = (t + r.normal(0, wobble, len(t)) for t in (on, off))
    keep = r.random(len(on)) >= loss
    if blocked:
        i = r.integers(len(on) - blocked)
        keep[i:i + blocked] = False
    on, off = on[keep], off[keep]
    for t in r.uniform(20, end, false):                         # a false flash can also touch a real one
        a, b = t, t + r.uniform(1, 9)
        touch = (on <= b) & (off >= a)
        if touch.any():
            a, b = min(a, on[touch].min()), max(b, off[touch].max())
        on, off = np.append(on[~touch], a), np.append(off[~touch], b)
    order = on.argsort()
    return on[order], off[order]


def trial(a):
    step, kw, seed, bursts = a
    kw = dict(kw)
    count = kw.pop("blocks", 3)
    k, r = edgecode.get(step, kw.pop("parity", None)), np.random.default_rng([step, seed])
    good = 0
    for _ in range(bursts):
        data = [r.bytes(k.payload) for _ in range(count)]
        got, _ = k.decode(*channel(k, k.burst(k.split(b"".join(data))), r, **kw))
        for i, (last, d) in got.items():
            assert i < count and d == data[i] and last == (i == count - 1), "wrong data accepted"
            good += 1
    return good


def test_messages():
    r = np.random.default_rng(1)
    for step in edgecode.STEPS:
        k = edgecode.get(step)
        assert k.base * k.step_us >= 10, "light on or off for less than 10 us"
        for size in (0, 1, 36, 169, 170, 500, 3000):
            m = os.urandom(size)
            b = k.burst(k.split(m))
            assert all(on >= k.base and dark >= k.base for on, dark in b)
            assert codec.join(k.decode(*channel(k, b, r, wobble=0))[0]) == (m, []), (step, size)


def test_edges():
    """The receiver must find every edge in a noisy recording."""
    k, r = edgecode.get(5), np.random.default_rng(2)
    b = k.burst(k.split(r.bytes(144)))
    for noise, spread in ((0, 0.03), (0.05, 0.05), (0.15, 0.15)):
        x, rate = Demo(0, 0, noise=noise, seed=1).record(k.pulses(b))
        on, off = edgecode.find_edges(x, rate)
        assert len(on) == len(off) == len(b), (noise, len(on), len(off))
        wrong = off - on - np.array(b)[:, 0] * k.step_us
        assert abs(wrong.mean()) < 0.03 and wrong.std() < spread, (noise, wrong.mean(), wrong.std())
    assert len(edgecode.find_edges(np.zeros(5000), 25)[0]) == 0
    assert k.decode([], []) == ({}, 0)


def test_noise_only():
    """Pure noise must never open a block."""
    r = np.random.default_rng(4)
    k = edgecode.get(5)
    for _ in range(20):
        assert not k.decode(*edgecode.find_edges(r.random(200_000) < 0.5, 25))[0]
        t = np.cumsum(r.uniform(8, 30, 400))
        assert not k.decode(t[::2], t[1::2])[0]


def test_slow_lasers():
    """The link must learn how the laser switches, and send correctly through it."""
    for n, slow in enumerate(((4, 4, 0.5), (3, 6, 0.4), (6, 2, 0.6), (3, 3, 0.25))):
        link = EdgeLink(Demo(0.005, 0.04, seed=n, slow=slow)).tune()
        assert link.wobble_ns < 70, (slow, link.wobble_ns)     # 40 ns of it is real
        m = os.urandom(600)
        assert link.step <= 4 and link.send(m)[0] == m, (slow, link.step)


def test_fast_laser_is_left_alone():
    fix = EdgeLink(Demo(0, 0.05, seed=5)).tune().edge_fix
    on = np.cumsum(np.random.default_rng(1).uniform(20, 60, 50))
    a, b = fix(on, on + 12)
    assert np.ptp(a - on) < 0.03 and np.abs(b - a - 12).max() < 0.03, "changed good edges"


def test_steady_beam_goes_faster():
    link = EdgeLink(Demo(0, 0.02, seed=6)).tune()
    assert link.step == 1 and link.speed > 280, (link.step, link.speed)


def test_heavy_loss_gets_more_repair():
    for drop, parity in ((0.01, blocks.PARITY), (0.07, blocks.STRONG)):
        link = EdgeLink(Demo(drop, 0.04, seed=7)).tune()
        m = os.urandom(1500)
        assert link.parity == parity and link.send(m)[0] == m, (drop, link.parity)


CASES = [  # what happens to the burst, step in ticks, share of blocks that must arrive
    (dict(), 2, 0.99), (dict(), 5, 0.99),
    (dict(loss=0.005), 2, 0.97), (dict(loss=0.01), 2, 0.96), (dict(loss=0.02), 2, 0.97), (dict(loss=0.05), 2, 0.7), (dict(loss=0.07, parity=blocks.STRONG), 2, 0.95),
    (dict(loss=0.01), 5, 0.96), (dict(loss=0.02), 5, 0.97), (dict(loss=0.01), 10, 0.95), (dict(loss=0.01), 20, 0.94),
    (dict(false=1), 2, 0.95), (dict(false=4), 2, 0.97), (dict(false=2, loss=0.01), 2, 0.97),
    (dict(blocked=6), 2, 0.98), (dict(blocked=15), 2, 0.97), (dict(blocked=30), 2, 0.97), (dict(blocked=30), 5, 0.97),
    (dict(blocked=40), 2, 0.98), (dict(blocked=50), 2, 0.97), (dict(blocked=60), 2, 0.97), (dict(blocked=20, loss=0.01), 2, 0.95),
    (dict(long=0.3), 2, 0.98), (dict(long=1.1), 2, 0.98), (dict(long=-0.9), 3, 0.98),
    (dict(clock=6e-5), 2, 0.98), (dict(clock=-9e-5), 3, 0.98),
]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
    jobs = [(step, kw, s, 25) for kw, step, _ in CASES for s in range(4)]
    with ProcessPoolExecutor(min(4, os.cpu_count())) as ex:
        good = list(ex.map(trial, jobs))
    bad = []
    for n, (kw, step, least) in enumerate(CASES):
        share = sum(good[4 * n:4 * n + 4]) / 300
        print(f"   {share:6.1%} of blocks arrive: {step * codec.TICK_US:.1f} us steps, {kw or 'nothing wrong'}")
        if share < least:
            bad.append((kw, step, share))
    assert not bad, bad
    print("ok   lost, false and blocked flashes, wrong data never accepted")
