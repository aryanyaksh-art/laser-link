"""Checks the receiver, on-off keying, timing fix and messy signals. Run: python test_link.py"""
import base64
import os
import random

import numpy as np

import blocks
import codec
import onoff
from link import START_US, recording, BURST, Demo, GapLink, NoSignal, Pico, gap_pulses
from receive import find_flashes


def test_receiver_finds_every_flash():
    gaps = [random.randrange(100, 700) for _ in range(300)]
    for noise in (0, 0.05, 0.15):
        x, rate = Demo(0, 0, noise=noise, seed=1).record(gap_pulses(gaps, 1))
        start, width = find_flashes(x, rate)
        rounding = 1 / rate / 6 ** 0.5          # us, from rounding both ends of a gap to a sample
        assert len(start) == 301, (noise, len(start))
        off = np.diff(start) - np.array(gaps) * 0.2
        assert abs(off.mean()) < 0.01 and off.std() < 1.3 * rounding + 1.5 * noise, (noise, off.std())
        assert abs(width.mean() - 10) < 0.05 + 8 * noise


def test_empty_recording():
    assert len(find_flashes(np.zeros(5000), 25)[0]) == 0
    assert codec.get(5).decode([]) == ({}, 0)
    assert onoff.decode(np.zeros(500), 25, 4) == {}


def messy(step, loss=0, false=0, blocked=0, wobble=0.06, bursts=25):
    """share of blocks arriving. false: flashes per burst, blocked: flashes in a row"""
    c, r, ok = codec.get(step), random.Random(7), 0
    for _ in range(bursts):
        data = [r.randbytes(codec.PAYLOAD) for _ in range(BURST)]
        t = [0.0]
        for g in c.burst(c.split(b"".join(data))):
            t.append(t[-1] + g * c.step_us)
        end = t[-1]
        t = [x + r.gauss(0, wobble) for x in t if r.random() >= loss]
        if blocked:
            i = r.randrange(len(t) - blocked)
            del t[i:i + blocked]
        t = sorted(t + [r.uniform(0, end) for _ in range(false)])
        for i, (_, d) in c.decode(np.diff(t) / c.step_us)[0].items():
            assert i < BURST and d == data[i], "wrong data accepted"
            ok += 1
    return ok / (BURST * bursts)


def test_messy_signals():
    for want, kw in ((0.97, dict(step=3, false=1)), (0.95, dict(step=3, false=4)), (0.9, dict(step=3, false=2, loss=0.01)),
                     (0.9, dict(step=3, blocked=6)), (0.5, dict(step=3, blocked=30)), (0.94, dict(step=5, false=2)),
                     (0.9, dict(step=20, loss=0.01, wobble=0.5)), (0.9, dict(step=50, loss=0.01, wobble=1.2))):
        got = messy(**kw)
        print(f"   {got:6.1%} of blocks arrive: {kw}")
        assert got >= want, (kw, got)


def test_on_off_keying():
    beam = Demo(0, 0.06, noise=0.1, seed=2)
    for _ in range(10):
        data = [os.urandom(blocks.get().payload) for _ in range(3)]
        bits = onoff.burst(blocks.get().split(b"".join(data)))
        got = onoff.decode(*beam.record(onoff.pulses(bits)), 3)
        assert [got[i][1] for i in range(3)] == data


def test_on_off_zeros_at_the_end():
    """A burst can end in many zeros. The recording must not stop before they are over."""
    data = [bytes(36)] * 4
    bits = onoff.burst([codec._block_symbols(i, i == 3, d) for i, d in enumerate(data)])
    last = max(i for i, b in enumerate(bits) if b)
    for zeros in range(1, 40):
        us, _ = recording(onoff.pulses(bits[:last + 1] + [0] * zeros))
        assert us >= START_US + 10 * (last + 1 + zeros) + 1, zeros


def test_timing_fix():
    late = GapLink(Demo(0, 0.03, warm=0.4, seed=3)).tune()
    assert late.fix.w.any() and late.wobble_ns < 45, late.wobble_ns
    clean = GapLink(Demo(0, 0.03, seed=3)).tune()
    assert not clean.fix.w.any(), "a fix was used where nothing needed fixing"


def test_messages_arrive():
    for kw in (dict(drop=0), dict(drop=0.02, false=1), dict(drop=0.01, wobble=0.3), dict(drop=0, wobble=1.0)):
        link = GapLink(Demo(seed=4, **kw)).tune()
        for size in (0, 1, 36, 37, 700):
            m = os.urandom(size)
            assert link.send(m)[0] == m, (kw, size)
    try:
        GapLink(Demo(drop=1)).tune()
        raise AssertionError("a dead beam was not noticed")
    except NoSignal:
        pass


class Port:
    """A stand-in for the serial port that hands over `data` in small pieces."""
    timeout = 20

    def __init__(self, *replies):
        self.replies, self.data, self.asked = list(replies), b"READY\n", 0

    def write(self, command):
        self.data += self.replies.pop(0)
        self.asked += 1

    @property
    def in_waiting(self):
        return min(len(self.data), 64)

    def read(self, n):
        piece, self.data = self.data[:n], self.data[n:]
        return piece


def reply(length):
    return b"R" + base64.b64encode(bytes([1, 2, 3]) + bytes(length - 3)) + b"\n"


def record(*replies):
    beam = Pico.__new__(Pico)
    beam.s, beam.got = Port(*replies), b""
    x, _ = beam.record([(50, 300)])         # 141 words, so 564 bytes come back
    return x, beam.s.asked


def test_leftover_ready():
    """A second READY from plugging in must not be read as a recording."""
    x, asked = record(reply(564))
    assert len(x) == 564 * 8 and x.sum() == 4 and asked == 1


def test_lost_usb_data():
    """A recording with a piece missing is asked for again, never used."""
    x, asked = record(reply(516), reply(564))
    assert len(x) == 564 * 8 and asked == 2
    try:
        record(reply(516), reply(516), reply(516))
    except OSError:
        return
    raise AssertionError("a short recording was accepted")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
