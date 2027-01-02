"""Checks the edge code with steps of 0.1 and 0.05 us, and how the Pico is told about them. Run: python test_finer.py"""
import base64
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import blocks
import codec
import edgecode
import finebit
import finer
import link
from test_edgecode import channel

LOOK = 0.016                                                    # us between two looks of the listening Pico


def looked(on, off, r):
    """As the listening Pico sees edges: only at its next look"""
    a = r.random() * LOOK
    return (np.ceil((t + a) / LOOK) * LOOK for t in (on, off))


def trial(a):
    halvings, kw, seed, bursts = a
    k, r, good = finer.get(halvings, blocks.MORE), np.random.default_rng([halvings, seed]), 0
    for n in range(bursts):
        count = 4 if n % 5 else int(r.integers(1, 5))           # a message rarely fills its last burst
        data = [r.bytes(k.payload) for _ in range(count)]
        got, _ = k.decode(*looked(*channel(k, k.burst(k.split(b"".join(data))), r, **{"wobble": 0.005, **kw}), r))
        for i, (last, d) in got.items():
            assert i < count and d == data[i] and last == (i == count - 1), "wrong data accepted"
        good += len(got) / count
    return good


def test_messages():
    r = np.random.default_rng(1)
    for halvings in (1, 2):
        k = finer.get(halvings)
        for size in (0, 1, 176, 800, 3000):
            m = os.urandom(size)
            b = k.burst(k.split(m))
            assert all(on * k.step_us >= 10 and dark * k.step_us >= 10 for on, dark in b), "light on or off for less than 10 us"
            assert codec.join(k.decode(*channel(k, b, r, wobble=0))[0]) == (m, []), (halvings, size)


def test_noise_only():
    r = np.random.default_rng(4)
    for halvings in (1, 2):
        k = finer.get(halvings)
        assert k.decode([], []) == ({}, 0)
        for _ in range(8):
            t = np.cumsum(r.uniform(8, 30, 1154))
            assert not k.decode(t[::2], t[1::2])[0]


def test_another_setting_is_never_read_as_this_one():
    """The listener tries one setting after the other"""
    r = np.random.default_rng(5)
    codes = [edgecode.get(s, blocks.MORE) for s in (0, 2, 5)] + [finer.get(h, blocks.MORE) for h in (1, 2)]
    for sent in codes:
        on, off = channel(sent, sent.burst(sent.split(r.bytes(sent.payload * 3))), r, wobble=0.005)
        for k in codes:
            assert bool(k.decode(on, off)[0]) == (k is sent), (sent.name, k.name)


def test_what_the_pico_is_told():
    """Whole ticks look exactly as before, so a Pico with older files still understands them"""
    class Port:
        timeout, said = 1, b""
        def write(self, b):
            self.said = b
    p = link.Pico.__new__(link.Pico)
    p.s, p._reply = Port(), lambda *a: b""
    words = lambda b: [(w & 0xFFFF, w >> 16) for w in np.frombuffer(base64.b64decode(b), "<u4").tolist()]
    p.transmit([(50, 100), (60, 3000)])
    assert p.s.said[:5] == b"T0002" and words(p.s.said[5:]) == [(47, 46), (57, 2936)]
    p.transmit([(50.5, 100), (60, 3000)])
    assert p.s.said[:5] == b"T1002" and words(p.s.said[5:]) == [(98, 95), (117, 5876)]
    p.transmit([(50.25, 100), (60, 3000)])
    assert p.s.said[:5] == b"T2002" and words(p.s.said[5:]) == [(198, 195), (237, 11756)]
    for on, halvings in ((50, 0), (50.5, 1), (50.25, 2)):
        pulses = [(on, 100), (60, 3000)]
        us, rate = link.recording(pulses)
        p._reply = lambda *a: base64.b64encode(bytes((us * (round(rate * 10) * 100) // 32000 + 1) * 4))
        p.record(pulses)
        assert p.s.said[:11] == b"S%04x%x%05x" % (round(rate * 10), halvings, us), p.s.said
    assert p.s.said[:5] + p.s.said[6:11] == (b"S%04x%06x" % (round(rate * 10), us))[:5] + b"%05x" % us
    try:
        p.transmit([(50.1, 100)])
        raise AssertionError("not possible, and sent anyway")
    except ValueError:
        pass


CASES = [  # halvings of 0.2 us, what happens to the burst, share of blocks that must arrive
    (1, dict(), 0.99), (1, dict(wobble=0.014), 0.99), (1, dict(wobble=0.014, loss=0.01), 0.97), (1, dict(wobble=0.01, loss=0.02), 0.95),
    (1, dict(wobble=0.01, blocked=20), 0.95), (1, dict(wobble=0.01, false=2), 0.95), (1, dict(wobble=0.01, long=0.3), 0.97),
    (1, dict(wobble=0.01, clock=5e-5), 0.97), (1, dict(wobble=0.01, clock=-5e-5, loss=0.005), 0.97),
    (2, dict(), 0.98), (2, dict(wobble=0.003, loss=0.01), 0.95), (2, dict(wobble=0.003, long=-0.2), 0.95), (2, dict(wobble=0.003, blocked=15), 0.95),
]

def test_giving_up_early():
    """The repair of the finest bits stops when there is no hope, and goes on as long as there is some"""
    k, r = finebit.get(finer.GROUP * finer.EACH * finer.PARTS, finer.DATA), np.random.default_rng(5)
    usual, good, tried = finebit.HOPELESS, 0, 0
    try:
        for spread in (0.205, 0.215, 0.225) * 40:
            sent = k.encode(r.integers(0, 2, k.data))
            belief = finebit.beliefs(sent + r.normal(0, spread, len(sent)), spread)
            finebit.HOPELESS = {}
            slow = k.decode(belief)
            finebit.HOPELESS = usual
            fast = k.decode(belief)
            tried, good = tried + 1, good + (slow is not None)
            assert (slow is None) == (fast is None) and (slow is None or (slow == fast).all())
        assert 0.2 * tried < good < tried, (good, tried)
        noise, took = r.normal(0, 1, (20, k.bits)), []
        for rule in (usual, {}):
            finebit.HOPELESS, t = rule, time.perf_counter()
            assert all(k.decode(x) is None for x in noise)
            took.append(time.perf_counter() - t)
        assert took[0] < 0.4 * took[1], took
    finally:
        finebit.HOPELESS = usual


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
    jobs = [(h, kw, s, 10) for h, kw, _ in CASES for s in range(4)]
    with ProcessPoolExecutor(min(4, os.cpu_count())) as ex:
        good = list(ex.map(trial, jobs))
    bad = []
    for n, (h, kw, least) in enumerate(CASES):
        share = sum(good[4 * n:4 * n + 4]) / 40
        print(f"   {share:6.1%} of blocks arrive: {finer.get(h).name} steps, {kw or 'nothing wrong'}")
        if share < least:
            bad.append((h, kw, share))
    assert not bad, bad
    print("ok   lost, false and blocked flashes, wrong data never accepted")
