"""Checks sending from one Pico to another that shares no clock with it. No hardware needed. Run: python test_oneway.py"""
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import edgecode
import oneway as ow


class Air:
    """Light from a sending Pico to a listening one. ppm: how much slower the sender's clock runs. drift: extra ppm per second.
    wobble: us. loss: share of flashes lost. slow: (rise, fall, level) of the laser"""

    def __init__(self, seed=0, ppm=0, drift=0, wobble=0.06, loss=0, lit=False, slow=None):
        self.r = np.random.default_rng(seed)
        self.ppm, self.drift, self.wobble, self.loss, self.lit, self.slow = ppm, drift, wobble, loss, lit, slow
        self.on, self.off, self.now = [], [], 0.0                           # now: the sender's clock, in us

    def wait(self, us):
        self.now += us

    def send(self, plan, gap=0):
        for _, pulses, _ in plan:
            on, period = np.array(pulses).T * 0.2
            start = self.now + np.concatenate(([0], np.cumsum(period[:-1])))
            self.on.append(start)
            self.off.append(start + on)
            self.now = start[-1] + period[-1] + gap

    def runs(self):
        """What the listening Pico passes on"""
        on, off = np.concatenate(self.on), np.concatenate(self.off)
        on, off = (t * (1 + self.ppm * 1e-6) + self.drift * 1e-6 * t * (t / 1e6) / 2 for t in (on, off))
        if self.slow:
            rise, fall, level = self.slow
            lit, dark = off - on, np.append(1e3, on[1:] - off[:-1])
            on = on + rise * np.log((1 - level * np.exp(-dark / fall)) / (1 - level))
            off = off + fall * np.log((1 - np.exp(-lit / rise)) / level)
        on, off = (t + self.r.normal(0, self.wobble, len(t)) for t in (on, off))
        keep = self.r.random(len(on)) >= self.loss
        on, off = on[keep], off[keep]
        t = np.column_stack((on, off)).ravel()
        t = ((t + self.r.uniform(1000, 9000)) / ow.CYCLE_US).tolist()       # the two never start together
        words, seen = [], 0
        for i, edge in enumerate(t):                                        # it looks every 2 cycles, counted from the edge before
            least = 3 + (i + 1) % 2
            n = max(0, int(np.ceil((edge - seen - least) / 2)))
            seen += 2 * n + least
            words.append(min(n, ow.LONG) | (0x8000 if i % 2 else 0))
        if self.lit:                                                        # held on for aiming when the listener starts
            words = [0x8000 | ow.LONG, 50, 0x8000 | ow.LONG] + words
        return np.array(words, np.uint16)


def hear(words, seed=0):
    """Feed it in uneven pieces, as USB does. -> (messages, listener)"""
    got, r, at = [], np.random.default_rng(seed), 0
    ear = ow.Listener(lambda data, s: got.append(data))
    while at < len(words):
        n = int(r.integers(1, 510))
        ear.take("runs", words[at:at + n])
        at += n
    ear.take("quiet")
    return got, ear


def test_same_numbers_as_the_pico():
    """The listener must undo exactly what the Pico's counter does"""
    lit = np.array([0x8000 | 1000, 2000, 0x8000 | 500])
    on, off = ow.edges(lit)
    assert np.allclose(off - on, [2003 / 125, 1003 / 125]) and np.isclose(on[1] - off[0], 4004 / 125)


def test_sizes():
    for setting in ow.SETTINGS:
        for size in (0, 1, ow.room(setting), ow.room(setting) + 1, 4000):
            m = os.urandom(size)
            air = Air(1, ppm=40, wobble=0.02)
            plan = ow.bursts(m, 7, setting, 1)
            assert all(len(p) <= 800 and max(b - a for a, b in p) < 65536 for _, p, _ in plan)
            air.send(plan)
            assert hear(air.runs())[0] == [m], (setting, size)


def test_clock_ratio():
    for setting in ow.SETTINGS:
        for ppm in (-180, -100, -60, 0, 60, 100, 180):
            air = Air(2, ppm=ppm, wobble=0.06 if setting != "fast" else 0.03)
            k = ow.code(setting)
            air.send([("", k.pulses(k.burst([k.blocks.make(i, False, os.urandom(50)) for i in range(3)])), 0)])
            seen = ow.clock_ratio(*ow.edges(air.runs()[1:]), k.step_us)[0] * 1e6
            assert abs(seen - ppm) < 3, (setting, ppm, seen)


def test_repeats_are_ignored_and_the_same_text_twice_is_not():
    air = Air(3, ppm=-60)
    for n in (1, 2, 3):                                                     # back to back, with only the pause between bursts
        air.send(ow.bursts(b"hello", n))
    got, ear = hear(air.runs())
    assert got == [b"hello"] * 3 and not ear.open


def test_light_on_at_the_start():
    air = Air(4, ppm=60, lit=True)
    air.send(ow.bursts("héllo 🚀".encode(), 1))
    assert hear(air.runs())[0] == ["héllo 🚀".encode()]


def test_starting_in_the_middle():
    """The listener is switched on part way through: the repeats fill in what it missed"""
    m = os.urandom(1000)
    air = Air(5, ppm=100)
    air.send(ow.bursts(m, 1))
    words, r = air.runs(), np.random.default_rng(5)
    for _ in range(12):
        start = int(r.integers(len(words) * 6 // 10))                       # some of the second round and all of the third are left
        assert hear(words[start:])[0] == [m], start
    assert hear(words[len(words) * 9 // 10:])[0] == []                      # too late: nothing, not a piece of it


def test_times_that_never_reached_the_laptop():
    m = os.urandom(900)
    air = Air(6)
    air.send(ow.bursts(m, 1))
    words, got = air.runs(), []
    ear = ow.Listener(lambda data, s: got.append(data))
    third = len(words) // 3
    ear.take("runs", words[:third // 2])
    ear.take("lost")
    ear.take("runs", words[third // 2 + 700:])
    ear.take("quiet")
    assert got == [m]


def test_other_light_is_never_a_message():
    r = np.random.default_rng(7)
    def nothing(words):
        got, ear = hear(np.asarray(words).astype(np.uint16))
        assert got == [] and not ear.open and not ear.stats["blocks"]
    light = lambda n: np.where(np.arange(n) % 2, 0x8000, 0)
    nothing(r.integers(0, 0x8000, 20000) | light(20000))                    # a hand, a lamp
    nothing(r.integers(600, 1900, 60000) | light(60000))                    # times like real ones, at random
    nothing(r.integers(0, 60, 60000) | light(60000))                        # flicker near the threshold
    nothing(np.where(np.arange(400) % 2, 0xFFFF, 50))                       # the laser held on for aiming
    nothing([])


def test_wrong_pieces_never_make_a_message():
    """Blocks that pass their own check but do not fit together are not shown"""
    ear = ow.Listener(lambda *a: (_ for _ in ()).throw(AssertionError("shown")))
    head = (5).to_bytes(2, "big") + (2).to_bytes(2, "big") + bytes(4)
    ear._block(0, False, head + b"abc")
    ear._block(1, True, head + b"def")                                      # the check of the whole does not match
    ear._block(7, False, head + b"x")                                       # a number that cannot be
    assert not ear.open and not ear.done


def test_edges_that_bounce():
    """A flash near the threshold can flicker as it starts and ends"""
    m, air, r = os.urandom(300), Air(10, ppm=60), np.random.default_rng(10)
    air.send(ow.bursts(m, 1))
    out = []
    for w in air.runs().tolist():
        n = w & ow.LONG
        if 400 < n < ow.LONG and r.random() < 0.05:                         # 0.3 us of the other kind, just after it began
            out += [(w & 0x8000) | 15, (~w & 0x8000) | 20, (w & 0x8000) | (n - 42)]
        else:
            out.append(w)
    assert hear(np.array(out, np.uint16))[0] == [m]


def test_usb_is_read_while_a_message_is_worked_out():
    read = []
    class Pico:
        def listen(self):
            try:
                for i in range(1000):
                    read.append(i)
                    yield "runs", i
                raise OSError("unplugged")
            finally:
                read.append("stopped")
    source = ow.hear(Pico())
    assert next(source) == ("runs", 0)
    time.sleep(0.2)                                                         # busy
    assert len(read) == 1001 and [v for _, v in (next(source) for _ in range(999))][-1] == 999
    try:
        next(source)
        raise AssertionError("the problem was not passed on")
    except OSError:
        pass


def test_slow_laser():
    """The fast settings work once the listener has learned the laser from the training blocks"""
    for n, slow in enumerate(((2, 2, 0.5), (3, 2, 0.4))):
        m = os.urandom(600)
        air = Air(8 + n, ppm=-50, wobble=0.03, slow=slow)
        air.send(ow.bursts(m, 1, "fast"))
        got, ear = hear(air.runs())
        assert got == [m] and ear.taught, slow
    air = Air(9, ppm=50, wobble=0.03, slow=(3, 3, 0.5))                     # the safe setting needs no training
    air.send(ow.bursts(m, 1))
    assert hear(air.runs())[0] == [m]


def test_speed_is_counted_honestly():
    for setting in ("safe", "fast"):
        m = bytes(1000)
        plan = ow.bursts(m, 1, setting, 3)
        air = sum(us for *_, us in plan)
        real = sum(p for _, pulses, _ in plan for _, p in pulses) * 0.2
        assert abs(air - real) < 1 * len(plan), (air, real)


KINDS = ("safe", 0.02), ("safe", 0.06), ("quick", 0.02), ("quick", 0.06), ("fast", 0.02)      # setting, wobble in us


def trial(a):
    setting, ppm, drift, wobble, loss, seed = a
    r = np.random.default_rng([seed, ppm + 1000, int(loss * 1000)])
    air, sent = Air([seed, 1], ppm, drift, wobble, loss, lit=seed % 2), []
    for n in range(5):                                                      # some back to back, some after a while
        sent.append(r.bytes(int(r.integers(1, 1200))))
        if n % 2:
            air.wait(r.uniform(0, 3e5))
        air.send(ow.bursts(sent[-1], n, setting))
    got, ear = hear(air.runs(), seed)
    assert all(g in sent for g in got), "wrong data accepted"
    assert len(got) == len({sent.index(g) for g in got}), "a repeat was shown"
    return sum(s in got for s in sent), ear.stats["bursts"], ear.stats["unread"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
    seeds = 6 if "--long" in sys.argv else 1
    cases = [(s, ppm, drift, w, loss) for s, w in KINDS for loss in (0, 0.01, 0.02)
             for ppm, drift in ((0, 0), (60, 2), (-60, -2), (100, 2), (-100, -2))]
    jobs = [(*c, s) for c in cases for s in range(seeds)]
    with ProcessPoolExecutor(min(8, os.cpu_count())) as ex:
        out = list(ex.map(trial, jobs))
    for s, w in KINDS:
        for loss in (0, 0.01, 0.02):
            rows = [o for j, o in zip(jobs, out) if (j[0], j[3], j[4]) == (s, w, loss)]
            n, bursts, unread = np.sum(rows, 0)
            print(f"   {s:5} {w * 1000:.0f} ns wobble, {loss:.0%} lost: {n} of {5 * len(rows)} messages arrive, {unread} of {bursts} bursts not read")
    assert all(n == 5 for n, *_ in out), [j for j, o in zip(jobs, out) if o[0] < 5]
    print("ok   messages arrive with clocks up to 100 ppm apart")
