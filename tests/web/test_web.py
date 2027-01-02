"""Checks that the web page's code gives the same answers as the Python. Needs Node. Run: python test_web.py (--long for more)

Python makes the questions, answers them itself, and asks the page's own files the same. Only then does it compare."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import edgecode
import oneway as ow
from test_oneway import KINDS

LONG = "--long" in sys.argv


class Page:
    """The page's code, running in Node"""

    def __init__(self):
        self.p = subprocess.Popen(["node", os.path.join(HERE, "answers.cjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, job, **q):
        plain = lambda v: v.tolist() if hasattr(v, "tolist") else v
        self.p.stdin.write(json.dumps({"job": job, **q}, default=plain) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())


@lru_cache(None)
def page():
    """One for each process that this runs in"""
    return Page()


def test_sends_the_same_pulses(setting):
    r, n = np.random.default_rng(1), 0
    for size in (0, 1, 2, 50, ow.room(setting), ow.room(setting) + 1, 3 * ow.room(setting), 1000, 4000):
            m, number, rounds = r.bytes(size), int(r.integers(65536)), int(r.integers(1, 4))
            random, real = [], os.urandom
            os.urandom = lambda k: random.append(real(k)) or random[-1]
            try:
                plan = ow.bursts(m, number, setting, rounds)
            finally:
                os.urandom = real
            got = page().ask("send", message=m.hex(), number=number, setting=setting, rounds=rounds, random=[x.hex() for x in random])
            assert [g[:2] for g in got] == [[k, [list(map(int, x)) for x in p]] for k, p, _ in plan], (setting, size)
            assert np.allclose([g[2] for g in got], [us for *_, us in plan], rtol=1e-12)
            n += len(plan)
    return f"{n} bursts identical"


def hurt(r, on, off, kind):
    """One way for a burst to be damaged"""
    keep = np.ones(len(on), bool)
    if kind == "lost":
        keep = r.random(len(on)) > r.choice([0.01, 0.02, 0.05, 0.1])
    elif kind == "blocked":
        a = int(r.integers(len(on)))
        keep[a:a + int(r.integers(3, 60))] = False
    elif kind == "start and end cut":
        keep[:int(r.integers(0, 20))] = False
        keep[len(on) - int(r.integers(0, 20)):] = False
    on, off = on[keep], off[keep]
    if kind == "false":
        k = np.sort(r.choice(len(on) - 1, max(1, len(on) // 50), False))
        a = off[k] + 3
        on, off = np.sort(np.append(on, a)), np.sort(np.append(off, a + r.uniform(3, 9, len(a))))
    return on, off


DAMAGE = ("none", "lost", "blocked", "start and end cut", "false")


WOBBLE = {"safe": (0.02, 0.06, 0.15, 0.25), "quick": (0.02, 0.05, 0.08), "fast": (0.01, 0.02, 0.03, 0.045)}


def test_reads_damaged_bursts_the_same(setting, damage):
    r, same, total, part, none = np.random.default_rng(2), 0, 0, 0, 0
    k = ow.code(setting)
    for i in range(60 if LONG else 10):
        n = int(r.integers(1, 4))
        burst = k.burst([k.blocks.make(j, j == n - 1, r.bytes(int(r.integers(8, k.payload + 1)))) for j in range(n)])
        on, off = hurt(r, *(t + r.normal(0, r.choice(WOBBLE[setting]), len(t)) for t in k.times(burst)), damage)
        got, rebuilt = k.decode(on, off)
        answer = [[[j, last, data.hex()] for j, (last, data) in got.items()], rebuilt]
        same += page().ask("decode", step=ow.SETTINGS[setting], parity=ow.REPAIR, on=on, off=off) == answer
        total, part, none = total + 1, part + (0 < len(got) < n), none + (not got)
    assert same == total, f"{same} of {total}"
    return f"{total} bursts read the same: {total - part - none} whole, {part} in part, {none} not at all"


def test_same_numbers_along_the_way(seed=5):
    with mock.patch("os.urandom", np.random.default_rng(seed).bytes):
        same_numbers()


def same_numbers():
    for seed, slow in enumerate((None, (2, 2, 0.5), (3, 2, 0.4))):
        air = ow.Air(20 + seed, ppm=70, wobble=0.03, slow=slow)
        air.send([("", k.pulses(k.burst([k.blocks.make(0, True, os.urandom(50))])) , 0) for k in [ow.code("safe")]])
        runs = air.runs()[1:]
        on, off = ow.edges(runs)
        assert np.allclose(page().ask("edges", runs=runs), (on, off), atol=1e-6)
        flicker = np.insert(runs, 9, [runs[9] & 0x8000 | 15, ~runs[9] & 0x8000 | 20])
        assert np.allclose(page().ask("edges", runs=flicker), ow.edges(flicker), atol=1e-6)
        assert np.allclose(page().ask("ratio", on=on, off=off, step=1.0), ow.clock_ratio(on, off, 1.0), atol=1e-9)
    ear = ow.Listener(lambda *a: None)
    air = ow.Air(30, wobble=0.03, slow=(3, 2, 0.4))
    air.send(ow.bursts(b"x", 1, "fast", 1)[:ow.TRAINING])
    ear.take("runs", air.runs())
    ear.take("quiet")
    ear._learn()
    slow, longer, line, a, b = page().ask("learn", runs=[[x.tolist() for x in run] for run in ear.known[-12:]], on=on, off=off)
    mine = ear.fix(on, off)
    assert len(ear.known) >= 7 and (slow is None) == (ear.fix.slow is None)              # None: no slow switching to correct
    assert (slow is None or np.allclose(slow, ear.fix.slow, rtol=1e-3)) and line == (ear.fix.line is not None)
    assert abs(longer - ear.fix.longer) < 1e-4 and np.abs(np.array([a, b]) - mine).max() < 1e-3      # 1 ns


def listen_both(words, seed):
    """The same light and dark times, in the same uneven pieces, to both listeners. -> (Python's answers, the page's)"""
    r, pieces, at = np.random.default_rng(seed), [], 0
    while at < len(words):
        n = int(r.integers(1, 510))
        pieces.append(words[at:at + n].tolist())
        at += n
        if r.random() < 0.01:
            pieces.append("lost")
    pieces.append("quiet")
    said = []
    ear = ow.Listener(lambda data, s: said.append(["message", data.hex(), s["number"], s["blocks"]]),
                      lambda n, total, parts: said.append(["block", n, total, list(parts)]))
    for p in pieces:
        ear.take(p) if isinstance(p, str) else ear.take("runs", np.array(p, np.uint16))
    return {"said": said, "stats": ear.stats, "taught": ear.taught, "clock": ear.clock}, page().ask("hear", pieces=pieces)


def test_hears_the_same(n, loss):
    """Whole messages through the simulated air: clocks apart, flashes lost, a blocked beam, a slow laser, pieces lost on USB"""
    setting, wobble = KINDS[n % len(KINDS)]
    r = np.random.default_rng([n, int(loss * 100)])
    air = ow.Air([n, int(loss * 100)], float(r.uniform(-120, 120)), 2, wobble, loss, lit=n % 2, slow=(2, 2, 0.5) if n % 3 == 2 else None)
    for number in range(3):
        plan = ow.bursts(r.bytes(int(r.integers(1, 900))), number, setting)
        air.send(plan)
        if number == 1:                                                     # a card in the beam for a while
            for side in (air.on, air.off):
                a = len(side) - len(plan) // 2
                side[a] = side[a][:len(side[a]) // 2]
    mine, its = listen_both(air.runs(), n)
    assert its["said"] == mine["said"] and its["stats"] == mine["stats"] and its["taught"] == mine["taught"], (mine["stats"], its["stats"])
    assert (its["clock"] is None) == (mine["clock"] is None) and abs((its["clock"] or 0) - (mine["clock"] or 0)) < 2e-7
    whole = sum(s[0] == "message" for s in mine["said"])
    return f"{mine['stats']['bursts']} bursts, {mine['stats']['unread']} not read, {whole} of 3 messages whole on both"


def test_other_light_is_nothing_to_both():
    r, light = np.random.default_rng(7), lambda n: np.where(np.arange(n) % 2, 0x8000, 0)
    for words in (r.integers(600, 1900, 20000) | light(20000), r.integers(0, 60, 20000) | light(20000), r.integers(0, 0x8000, 9000) | light(9000)):
        mine, its = listen_both(words.astype(np.uint16), 1)
        assert mine["said"] == its["said"] == [], its


CASES = {
    test_sends_the_same_pulses: [(s,) for s in ow.SETTINGS],
    test_reads_damaged_bursts_the_same: [(s, d) for s in ow.SETTINGS for d in DAMAGE],
    test_same_numbers_along_the_way: [()],
    test_hears_the_same: [(n, loss) for n in range(len(KINDS) * (6 if LONG else 1)) for loss in (0, 0.02, 0.05)],
    test_other_light_is_nothing_to_both: [()],
}


def run(job):
    name, a = job
    start = time.time()
    try:
        return True, globals()[name](*a) or "", time.time() - start
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:600], time.time() - start


if __name__ == "__main__":
    jobs = [(t.__name__, a) for t, cases in CASES.items() for a in cases]
    bad = 0
    with ProcessPoolExecutor(min(8, os.cpu_count())) as ex:
        for (name, a), (ok, note, took) in zip(jobs, ex.map(run, jobs)):
            bad += not ok
            print("ok  " if ok else "FAIL", name, *a, f"({took:.0f} s)", note, flush=True)
    sys.exit(f"{bad} failed" if bad else 0)
