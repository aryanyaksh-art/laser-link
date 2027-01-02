"""Checks that check_parts.py names each fault correctly. Run: python test_check_parts.py"""
import contextlib
import io
import queue
import sys
import time
import types

import numpy as np

import check_parts as cp
import oneway
from link import Demo


class Fault:
    """A simulated beam with something wrong with the signal."""

    def __init__(self, change=lambda x, rate, r: x, seed=5, **kw):
        kw = {"drop": 0, "wobble": 0.03, **kw}
        self.demo, self.change, self.r = Demo(seed=seed, **kw), change, np.random.default_rng(seed)

    def record(self, pulses):
        x, rate = self.demo.record(pulses)
        return self.change(np.asarray(x, bool), rate, self.r), rate


def stretch(us):
    """Make every flash longer, or shorter if us is negative."""
    def change(x, rate, r):
        n = int(abs(us) * rate)
        y = x if us > 0 else ~x
        y = np.convolve(y, np.ones(n + 1))[:len(x)] > 0
        return y if us > 0 else ~y
    return change


def lamp(x, rate, r):
    """Mains flicker and nothing else"""
    return np.sin(2 * np.pi * 100 * (np.arange(len(x)) / rate / 1e6) + r.uniform(0, 6)) > 0


FAULTS = [
    ("low", dict(change=lambda x, rate, r: x & False)),
    ("high", dict(change=lambda x, rate, r: x | True)),
    ("upside", dict(change=lambda x, rate, r: ~x)),
    ("strange", dict(change=lamp)),
    ("strange", dict(change=lambda x, rate, r: r.random(len(x)) < 0.3)),
    ("short", dict(change=stretch(-4))),
    ("short", dict(change=stretch(-7))),
    ("long", dict(change=stretch(5))),
    ("long", dict(change=stretch(15))),
    ("lost", dict(drop=0.1)),
    ("lost", dict(drop=0.6)),
    ("false", dict(false=20)),
    ("wobble", dict(wobble=0.5)),
    ("wobble", dict(wobble=1.5)),
]
GOOD = [dict(), dict(drop=0.02), dict(noise=0.1), dict(wobble=0.1), dict(change=stretch(1)), dict(change=stretch(-1)), dict(warm=0.3)]


def test_each_fault_is_named():
    for stage in ("wire", "led", "laser"):
        for want, kw in FAULTS:
            said = []
            got = cp.check(Fault(**kw), stage, said.append)
            assert got == want, (stage, want, got, said)
            assert cp.TITLE[want] in said[-1] and "  1. " in said[-1]


def test_good_links_pass():
    for seed in range(2):
        assert cp.check(Fault(seed=seed), "wire", lambda t: None) == "pass"
        for kw in GOOD:
            said = []
            assert cp.check(Fault(seed=seed, **kw), "laser", said.append) == "pass", (seed, kw, said)


def test_messages_that_fail():
    class Forgets(Fault):               # good at first, then dies
        n = 0
        def record(self, pulses):
            self.n += 1
            x, rate = super().record(pulses)
            return (x if self.n <= 4 else x & False), rate
    assert cp.check(Forgets(), "laser", lambda t: None) == "messages"


def test_blocked_beam():
    cp.WAIT = 2
    for want, blocks, clears in (("pass", True, True), ("leak", False, True), ("not_back", True, False)):
        beam = Fault()
        def say(text):
            if "BLOCK the" in text and blocks:
                beam.demo.drop = 1
            if "CLEAR the" in text and clears:
                beam.demo.drop = 0
        assert cp.check(beam, "block", say) == want, want


class Receiver:
    """A receiver on the test wire. rest and lit: pin 1 in volts; pin7: whether GP16 follows it"""
    def __init__(self, knob=1.0, pin3=0.30, rest=0.35, lit=3.2, pin7=True):
        self.values, self.lit, self.pin7 = [knob, pin3, rest, lit], lit, pin7
        self.at = -1
    def ask(self, text):
        self.at += 1
    def volts(self):
        return self.values[self.at]
    def record(self, pulses):
        return np.full(1000, self.pin7 and self.values[self.at] > 1.0), 1


def test_receiver():
    before, cp.PAUSE, cp.WAIT = (cp.PAUSE, cp.WAIT), 0, 0.05
    for want, kw in (("pass", {}), ("pass", dict(rest=0.5, lit=1.3)), ("knob", dict(knob=0)), ("pin3", dict(pin3=3.0)), ("pin3", dict(pin3=0.03)),
                     ("rest", dict(rest=0.15)), ("rest", dict(rest=3.28)), ("blind", dict(lit=0.36)), ("stuck", dict(pin7=False))):
        beam, said = Receiver(**kw), []
        with contextlib.redirect_stdout(io.StringIO()):
            got = cp.receiver(beam, said.append, beam.ask)
        assert got == want, (want, got, said)
        assert any(cp.TITLE[want] in t for t in said)
    cp.PAUSE, cp.WAIT = before


class Ear:
    """The receiver's Pico, hearing what Mouth sends. bad: changes what it hears"""
    def __init__(self, bad=lambda runs: runs, volts=0.3, **air):
        self.bad, self.v, self.air, self.light = bad, volts, air, queue.Queue()

    def listen(self):
        while True:
            try:
                while True:
                    pulses = self.light.get(timeout=0.003)
                    air = oneway.Air(4, **self.air)
                    air.send([("", pulses, 0)])
                    yield "runs", self.bad(np.append(air.runs(), 0x7FFF).astype(np.uint16))     # then it stays dark
                    yield "quiet", None
            except queue.Empty:
                yield "volts", self.v

    def transmit(self, pulses):
        """This board has no laser"""


class Mouth:
    def __init__(self, ear):
        self.ear = ear

    def transmit(self, pulses):
        self.ear.light.put(pulses)

    def listen(self):
        """This board has no sensor"""
        while True:
            time.sleep(0.003)
            yield "volts", 0.0


def test_two_picos():
    def longer(by):
        def change(runs):
            n, lit = (runs & 0x7FFF).astype(int), runs >> 15 == 1
            first = np.append(False, lit[:-1])
            return np.where(n == 0x7FFF, runs, (n + np.where(lit, by, 0) - np.where(first, by, 0)) | np.where(lit, 0x8000, 0)).astype(np.uint16)
        return change
    nothing = lambda runs: runs[:0]
    for want, ear in (("pass", Ear(ppm=80, wobble=0.02)), ("pass", Ear(ppm=-100, wobble=0.05)), ("low", Ear(nothing)), ("high", Ear(nothing, 3.2)),
                      ("upside", Ear(lambda runs: runs ^ 0x8000, ppm=40)), ("lost", Ear(ppm=50, loss=0.1)), ("long", Ear(longer(250))),
                      ("short", Ear(longer(-190))), ("wobble", Ear(ppm=90, wobble=0.35))):
        said = []
        got = cp.pair(cp.Pair(Mouth(ear), ear), said.append)
        assert got == want, (want, got, said)
        assert cp.TITLE[want] in said[-1] or want == "pass" and "works here" in " ".join(said), said
        assert "mixed up" not in " ".join(said)
    ear, said = Ear(ppm=60, wobble=0.02), []
    assert cp.pair(cp.Pair(ear, Mouth(ear)), said.append) == "pass" and "mixed up" in said[0], said


def test_sender_board():
    class Laser:
        holds = 0
        def hold(self):
            self.holds += 1
    before, cp.ON_TIME = cp.ON_TIME, 0.1
    try:
        for want, answers in (("pass", "yyy"), ("always_on", "n"), ("never_on", "yn"), ("always_on", "yyn")):
            laser, left = Laser(), [a == "y" for a in answers]
            assert cp.sender(laser, lambda *a: None, lambda text: left.pop(0)) == want and not left
            assert bool(laser.holds) == (len(answers) > 1)      # never turned on again when it is already on
    finally:
        cp.ON_TIME = before


class Serial:
    """A Pico's USB port in some state. answers: what it says to each line it is sent"""
    def __init__(self, *answers):
        self.answers, self.out, self.timeout = list(answers), b"", 0
    def write(self, b):
        self.out += self.answers.pop(0) if self.answers else b""
    def read(self, n):
        got, self.out = self.out[:n], self.out[n:]
        return got


def test_pico_not_ready():
    repl = b">>> ?\r\nSyntaxError: invalid syntax\r\n>>> "
    has = lambda v, files: ("HAS (%s) %s\r\n>>> " % (v, files)).encode()
    for want, answers in (("does not answer", []),
                          ("missing laser_link.py and main.py", [repl, has("1, 22", "[]")]),
                          ("missing main.py", [repl, has("1, 22", "['laser_link.py']")]),
                          ("too old", [repl, has("1, 19", "['laser_link.py', 'main.py']")]),
                          ("not running", [repl, has("1, 24", "['laser_link.py', 'main.py']")]),
                          ("not running", [repl])):
        try:
            cp.check_program(Serial(*answers))
            raise AssertionError("not noticed: " + want)
        except cp.SetupProblem as e:
            assert want in str(e), (want, str(e))
    cp.check_program(Serial(b"READY\r\n"))


def test_port_problems():
    class SerialException(OSError):
        pass
    def fail(text):
        def open_(*a, **k):
            raise SerialException(text)
        return open_
    real, find = sys.modules.get("serial"), cp.find_pico
    try:
        for want, port, text in (("Close Thonny", "COM3", "PermissionError(13, 'Access is denied.')"),
                                 ("Could not open COM9", "COM9", "FileNotFoundError"), ("No Pico found", None, "")):
            sys.modules["serial"] = types.SimpleNamespace(SerialException=SerialException, serial_for_url=fail(text))
            cp.find_pico = lambda: None
            try:
                cp.connect(port)
                raise AssertionError("not noticed: " + want)
            except cp.SetupProblem as e:
                assert want in str(e), str(e)
    finally:
        cp.find_pico = find
        if real:
            sys.modules["serial"] = real
        else:
            del sys.modules["serial"]


def test_demo_runs():
    for stage in ("wire", "led", "laser", "block"):
        sys.argv = ["check_parts.py", stage, "--demo"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                cp.main()
            except SystemExit as e:
                assert not e.code, (stage, out.getvalue())
        assert "PASS" in out.getvalue()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
