"""Checks the edge code: message sizes, lost and false flashes, blocked beams, unsteady edges. Run: python test_edgecode.py"""
import json
import os
import tempfile
import types
from concurrent.futures import ProcessPoolExecutor
from unittest import mock

import numpy as np

import blocks
import codec
import compare_codes
import edgecode
import ppm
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
    k, r = edgecode.get(step, kw.pop("parity", None)), np.random.default_rng([int(step), seed])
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
    assert link.step == 0 and link.speed > 320, (link.step, link.speed)


def test_middling_beam_uses_the_middle_setting():
    link = EdgeLink(Demo(0, 0.045, seed=6)).tune()
    assert link.step == 0.5 and link.speed > 310, (link.step, link.speed)


def test_flashes_that_move_as_one():
    """both ends of a flash late or early together: harder on the finest bit than each end alone"""
    for step, wobble in ((1, 0.06), (0.5, 0.045), (0, 0.035)):
        k, beam, r, good = edgecode.get(step), Demo(0.01, wobble, seed=8), np.random.default_rng(8), 0
        for _ in range(25):
            data = [r.bytes(k.payload) for _ in range(3)]
            got, _ = k.decode(*edgecode.find_edges(*beam.record(k.pulses(k.burst(k.split(b"".join(data)))))))
            good += sum(got.get(i, (0, None))[1] == d for i, d in enumerate(data))
        assert good >= 72, (step, good)


def test_heavy_loss_gets_more_repair():
    for drop, parity in ((0.003, blocks.PARITY), (0.03, blocks.MORE), (0.08, blocks.STRONG)):
        link = EdgeLink(Demo(drop, 0.04, seed=7)).tune()
        m = os.urandom(1500)
        assert link.parity == parity and link.send(m)[0] == m, (drop, link.parity)


def test_resend_with_other_block_sizes():
    """The finest steps use bigger blocks, so a resend at a slower speed must still fill the right holes."""
    link, m = EdgeLink(Demo(0, 0.03, seed=8)).tune(), os.urandom(3000)
    real, left, seen = link.exchange, [4], []
    def patchy(blocks, c, tries):
        new, *rest = real(blocks, c, tries)
        if left[0]:
            left[0] -= 1
            new.pop(min(new))                                   # one block of this burst never arrived
        return new, *rest
    link.exchange = patchy
    got, stats = link.send(m, lambda new, share: seen.append(share))
    assert link.step == 0 and got == m and stats["resent"] >= 4 and seen[-1] == 1, stats


def test_short_messages_stay_short():
    link = EdgeLink(Demo(0, 0.03, seed=9)).tune()
    got, stats = link.send(b"hello")
    assert link.step == 0 and got == b"hello" and stats["air_us"] < 6000, stats
    assert link.send(b"")[0] == b""


CASES = [  # what happens to the burst, step in ticks, share of blocks that must arrive
    (dict(), 2, 0.99), (dict(), 5, 0.99),
    (dict(loss=0.005), 2, 0.97), (dict(loss=0.01), 2, 0.96), (dict(loss=0.02), 2, 0.97), (dict(loss=0.05, parity=blocks.MORE), 2, 0.97), (dict(loss=0.07, parity=blocks.STRONG), 2, 0.95),
    (dict(loss=0.01), 5, 0.96), (dict(loss=0.02), 5, 0.97), (dict(loss=0.01), 10, 0.95), (dict(loss=0.01), 20, 0.94),
    (dict(false=1), 2, 0.95), (dict(false=4), 2, 0.97), (dict(false=2, loss=0.01), 2, 0.97),
    (dict(blocked=6), 2, 0.98), (dict(blocked=15), 2, 0.97), (dict(blocked=30), 2, 0.97), (dict(blocked=30), 5, 0.97),
    (dict(blocked=40), 2, 0.97), (dict(blocked=50, parity=blocks.MORE), 2, 0.97), (dict(blocked=60, parity=blocks.MORE), 2, 0.97), (dict(blocked=20, loss=0.01), 2, 0.95),
    (dict(long=0.3), 2, 0.98), (dict(long=1.1), 2, 0.98), (dict(long=-0.9), 3, 0.98),
    (dict(clock=6e-5), 2, 0.98), (dict(clock=-9e-5), 3, 0.98),
    # the finest steps, with repair for the finest bit
    (dict(), 1, 0.99), (dict(loss=0.02), 1, 0.97), (dict(loss=0.05, parity=blocks.MORE), 1, 0.95), (dict(false=2, loss=0.01), 1, 0.95),
    (dict(blocked=30), 1, 0.97), (dict(long=1.1), 1, 0.97), (dict(long=-0.5), 1, 0.97), (dict(clock=9e-5), 1, 0.97), (dict(clock=-4e-5, loss=0.01), 1, 0.97),
    (dict(wobble=0.045), 0.5, 0.99), (dict(wobble=0.045, loss=0.02), 0.5, 0.97), (dict(wobble=0.045, blocked=30), 0.5, 0.95),
    (dict(wobble=0.03), 0, 0.99), (dict(wobble=0.03, loss=0.02), 0, 0.97), (dict(wobble=0.03, false=2, clock=5e-5), 0, 0.95),
]


def test_ppm_for_comparison():
    """The rival must work as well as it can: nearly every block arrives on a beam like the real one, and nothing wrong gets through"""
    r = np.random.default_rng(1)
    for p, wobble, loss, least in ((ppm.PPM(6, 0.5), 0.005, 0, 1), (ppm.PPM(5, 1), 0.02, 0.01, 1), (ppm.PPM(5, 2), 0.06, 0, 1), (ppm.PPM(5, 2), 0.06, 0.02, 0.93), (ppm.PPM(4, 2), 0.06, 0.02, 0.93)):
        beam, back = Demo(loss, wobble, seed=4), 0
        for _ in range(20):
            data = [r.bytes(blocks.get().payload) for _ in range(3)]
            starts = p.burst(blocks.get().split(b"".join(data)))
            pulses = p.pulses(starts)
            assert min(period for _, period in pulses) >= 100 and {on for on, _ in pulses} == {50}     # the laser's limits
            x, rate = beam.record(pulses)
            got = p.decode(*edgecode.find_edges(x, rate), starts, 3)
            assert all(d == data[i] for i, (_, d) in got.items())
            back += len(got)
        assert back >= least * 60, (p.name, wobble, loss, back)
        x, rate = beam.record(p.pulses(p.burst(blocks.get().split(r.bytes(500)))))      # not what the decoder was told about
        got = p.decode(*edgecode.find_edges(x, rate), starts, 3)
        assert all(d not in data for _, d in got.values())
        assert p.decode(np.zeros(0), np.zeros(0), starts, 3) == {}


def test_shorter_flashes():
    """compare_codes.py --shortest: both codes work with flashes shorter than the laser is rated for, and 10 us comes back afterwards.
    5 us is recorded at 12.5 MHz, so a bit of on-off keying lasts 62.5 samples. Flashes of 2.4 us were once too short to be seen"""
    a = types.SimpleNamespace(shortest=[5, 2.4], rounds=3, demo=True, port=None, note="")
    with tempfile.TemporaryDirectory() as folder, mock.patch("time.strftime", return_value="2027-01-02_120000"):        # both end in the same second
        for us, tally in compare_codes.shorter(Demo(0, 0.014, seed=1), a, folder):
            assert all(t["share"] == 1 and not t["wrong"] for t in tally.values()), (us, tally)
            assert abs(tally["on-off keying"]["kbps"] * us / 887 - 1) < 0.01, (us, tally)
            assert any(way.startswith("edge 0.2 us") for way in tally), (us, list(tally))       # it did not have to fall back
        saved = [json.load(open(os.path.join(folder, f))) for f in sorted(os.listdir(folder)) if f.endswith(".json")]
    assert [d["shortest_us"] for d in saved] == [5, 2.4] and edgecode.SHORTEST_US == compare_codes.onoff.SLOT_US == 10 and edgecode.get(5).base == 10


def test_short_way_gives_the_same_answer():
    """Bursts without losses skip the search. That must not change any answer"""
    r = np.random.default_rng(6)
    for step in (0, 1, 2, 5):
        k = edgecode.get(step)
        for _ in range(3):
            on, off = k.times(k.burst(k.split(r.bytes(300))))
            on, off = ((t + r.normal(0, 0.01, len(t))) / k.step_us for t in (on, off))
            whole = edgecode._snap(on, off)[0]
            for seen in (whole, np.delete(whole, 30, 0), np.delete(whole, 48, 0), whole[1:], whole[:-1]):
                places, gone = k._place(seen)
                assert (len(seen) == len(whole)) == (not gone.any() and len(seen) % 48 == 1)
                if len(seen) == len(whole):
                    assert (places == np.arange(len(seen)) % 48).all()


def test_quick_way_to_find_lost_flashes():
    """Frames that lost only a few flashes are worked out all at once. That must read as many blocks as going flash by flash,
    also when false flashes make real ones look long."""
    r, quick, slow = np.random.default_rng(5), 0, 0
    for step, wobble in ((5, 0.1), (2, 0.05), (0, 0.03)):
        k, careful = edgecode.get(step), edgecode.EdgeCodec(step)
        careful._frames = lambda *a: {}
        for i in range(36):
            data = [r.bytes(k.payload) for _ in range(3)]
            seen = channel(k, k.burst(k.split(b"".join(data))), r, wobble=wobble, loss=(0, 0.005, 0.02)[i % 3], false=(0, 4, 8)[i // 3 % 3])
            for way in (k, careful):
                got = way.decode(*seen)[0]
                assert all(d == data[j] for j, (_, d) in got.items()), "wrong data"
                quick, slow = quick + len(got) * (way is k), slow + len(got) * (way is careful)
    assert quick >= slow - 3 and quick > 300, (quick, slow)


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
        print(f"   {share:6.1%} of blocks arrive: {edgecode.get(step).name} steps, {kw or 'nothing wrong'}")
        if share < least:
            bad.append((kw, step, share))
    assert not bad, bad
    print("ok   lost, false and blocked flashes, wrong data never accepted")
