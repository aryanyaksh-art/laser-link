"""Checks the distance tool with simulated light. Never opens a real port. Run: python test_distance.py"""
import json
import pathlib
import tempfile
import types

import numpy as np

import distance as dt
import oneway


class Air:
    """A sending Pico and a listening one, with light between them that can be changed"""
    def __init__(self, **light):
        self.light, self.events, self.n = light, [], 0
        self.block = lambda n: False                        # a rule for which bursts do not get through

    def hold(self):
        self.events += [("volts", 3.1)] * 20

    def transmit(self, pulses):
        self.n += 1
        self.events += [("volts", 0.3)]
        if not self.block(self.n):
            air = oneway.Air(self.n, **{"wobble": 0.004, "ppm": 50, **self.light})
            air.send([("", pulses, 0)])
            self.events += [("runs", air.runs()), ("quiet", None)]


def passes(air, n):
    """What the receiver hears of this many passes"""
    dt.HOLD, hold = 0.05, dt.HOLD
    done = []
    dt.send(air, lambda: len(done) == n, lambda text: done.append(text))
    dt.HOLD = hold
    return air.events


def test_everything_arrives():
    rec = dt.measure(iter(passes(Air(), 4)), 2, lambda *a, **k: None)
    d = dt.analyse(rec, 2)
    assert d["complete"] and abs(d["lit_v"] - 3.1) < 0.01 and abs(d["dark_v"] - 0.3) < 0.01 and abs(d["clock_ppm"] - 50) < 3, d
    assert all((s["arrived"], s["sent"], s["wrong"]) == (120, 120, 0) for s in d["settings"].values()), d
    assert 3 < d["wobble_ns"] < 8 and d["flashes_lost"] == 0, d


def test_wobble_is_right():
    """Also when the laser switches slowly, which is not wobble"""
    for wobble, slow in ((0.01, None), (0.03, None), (0.015, (5, 4, 0.4))):
        d = dt.analyse(dt.measure(iter(passes(Air(wobble=wobble, slow=slow), 3)), 1, lambda *a, **k: None), 1)
        assert 0.8 * wobble < d["wobble_ns"] / 1000 < 1.25 * wobble, (wobble, slow, d)
        if slow:
            assert d["uncorrected_ns"] > 3 * d["wobble_ns"], d


def test_losses_are_counted():
    air = Air(loss=0.002)
    each = sum(oneway.count(oneway.room(s) * dt.BLOCKS, s, 1) for s in dt.NAMES)
    air.block = lambda n: each < n <= each + 5              # the first 5 bursts of pass 2, all of the safe setting
    d = dt.analyse(dt.measure(iter(passes(air, 4)), 2, lambda *a, **k: None), 2)
    s = d["settings"]
    assert [s[n]["arrived"] for n in dt.NAMES] == [105, 120, 120, 120, 120] and d["complete"], d
    assert s["safe"]["range"][0] < s["safe"]["share"] == 0.875 < s["safe"]["range"][1] and 0.0005 < d["flashes_lost"] < 0.004, d


def test_the_range_holds_the_truth():
    """Blocks of a burst mostly get lost together. The 95% range must still be right about 95 times in 100"""
    r, per, n = np.random.default_rng(1), 4, 75
    for share in (0.5, 0.8, 0.95):
        good = r.binomial(n, share, 2000) * per
        held = [low <= share <= high for low, high in (dt.interval(int(g), n * per, per) for g in good)]
        assert np.mean(held) > 0.92, (share, np.mean(held))


def test_nothing_arrives():
    """Too far away: no light, and the recording ends by itself"""
    def dark():
        while True:
            yield "volts", 0.3
    d = dt.analyse(dt.measure(dark(), 2, lambda *a, **k: None, 0.01), 2)
    assert not d["complete"] and d["wobble_ns"] is None and all(s["arrived"] == 0 and s["sent"] == 120 for s in d["settings"].values())
    said = []
    dt.report(d, said.append)
    assert "No light reached the sensor" in said[-1]


def test_wrong_blocks_are_counted():
    """They never come in practice: every block is checked. If one did, it must show"""
    ear = dt.Tester()
    setting, data, check = dt.truth(3)
    head = (3).to_bytes(2, "big") + dt.BLOCKS.to_bytes(2, "big") + check.to_bytes(4, "big")
    size = oneway.room(setting)
    ear._block(0, False, head + data[:size])
    ear._block(1, False, head + bytes(size))
    ear._block(2, False, head[:4] + b"else" + data[:size])  # another message, not one of the test
    assert ear.got == {3: {0: True, 1: False}}


def test_a_whole_session():
    """Two distances, a typing mistake, then the files, the chart, and the same numbers from the raw recording"""
    with tempfile.TemporaryDirectory() as folder:
        dt.FOLDER, folder = pathlib.Path(folder), dt.FOLDER
        dt.DemoPico.pace = 0.25
        answers = iter(["five", "2,5 m", "1", ""])
        said = []
        a = types.SimpleNamespace(demo=True, note="test", passes=1)
        dt.session(dt.DemoPico(), a, lambda text: "y" if "Save it" in text else next(answers), lambda: lambda: True, lambda *x, **k: said.append(" ".join(map(str, x))))
        files = dt.saved(dt.FOLDER, True)
        assert [d["distance_m"] for _, d in files] == [1, 2.5] and all(d["simulated"] and "_demo" in f.name for f, d in files), files
        assert not dt.saved(dt.FOLDER) and dt.chart() is None                          # simulated ones never mix with measured ones
        assert (dt.FOLDER / "distance_demo.png").stat().st_size > 20000
        assert any("not a distance" in s for s in said) and any("Saved as" in s for s in said)
        for f, d in files:                                  # pretend they were measured, to try again()
            f.write_text(json.dumps({**d, "simulated": False}))
        assert dt.again(say=lambda *a: None) == 0 and dt.chart()
        f, d = files[0]
        f.write_text(json.dumps({**d, "simulated": False, "wobble_ns": 1}))
        assert dt.again(say=lambda *a: None) == 1 and json.loads(f.read_text())["wobble_ns"] == d["wobble_ns"]
        dt.FOLDER = folder


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
