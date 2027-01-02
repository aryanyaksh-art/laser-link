"""Checks the distance tool with simulated light. Never opens a real port. Run: python test_distance.py"""
import json
import pathlib
import sys
import tempfile
import threading
import time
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
        self.events += [("runs", dt.STEADY)] + [("volts", 3.1)] * 5

    def transmit(self, pulses):
        self.n += 1
        self.events += [("volts", 0.3)]
        if not self.block(self.n):
            air = oneway.Air(self.n, **{"wobble": 0.004, "ppm": 50, **self.light})
            air.send([("", pulses, 0)])
            self.events += [("runs", air.runs()), ("quiet", None)]


class RealTime:
    """Two Picos that take as long as real ones: the light takes its time, one burst waits while another is in the air, and the listener
    hands over 510 light and dark times at a time, as they happen. What nobody listened to is gone"""
    LIGHT = {"wobble": 0.014, "ppm": 50}

    def __init__(self, light=None, share=1.0):
        self.light, self.share, self.r = light or self.LIGHT, share, np.random.default_rng(1)       # share: of the bursts that get through
        self.air, self.free, self.lit, self.n, self.lock, self.broken = [], 0.0, 0.0, 0, threading.Lock(), False
        self.started, self.slowest = time.monotonic(), 0.0

    def hold(self):
        now = time.monotonic()
        with self.lock:
            if now - self.lit > 0.3 and self.share:
                self.air.append((now, [("runs", dt.STEADY)]))
            self.lit = now

    def transmit(self, pulses):
        if self.broken:
            raise OSError("ClearCommError failed")
        self.n += 1
        now = time.monotonic()
        begins, seconds = max(now, self.free), sum(p for _, p in pulses) * 0.2e-6
        if self.r.random() < self.share:
            air = oneway.Air(self.n, **self.light)
            air.send([("", pulses, 0)])
            words = air.runs()
            pieces = [(begins + seconds * min(1, (i + 510) / len(words)), [("runs", words[i:i + 510])]) for i in range(0, len(words), 510)]
            pieces[-1][1].append(("quiet", None))
            with self.lock:
                self.air += pieces
        wait, self.free = begins - now, begins + seconds
        time.sleep(wait)                                    # it answers when the burst before this one is over

    def listen(self):
        told = begun = time.monotonic()
        while True:
            if self.broken:
                raise OSError("ClearCommError failed")
            now = time.monotonic()
            with self.lock:
                due, self.air = [x for x in self.air if x[0] <= now], [x for x in self.air if x[0] > now]
            for at, items in due:
                if at > begun:
                    self.slowest = max(self.slowest, now - at)
                    yield from items
            if now - told > 0.1:
                told = now
                yield "volts", 3.1 if self.share and now - self.lit < 0.2 else 0.3
            time.sleep(0.003)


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
        dt.session(dt.DemoPico(), a, lambda text: "y" if "Show it" in text else next(answers), lambda: lambda: True, lambda *x, **k: said.append(" ".join(map(str, x))))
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


def both(pair, folder, metres, passes=1, during=lambda ask: None, answers=()):
    """python distance.py both, from beginning to end, with these simulated Picos. -> everything it printed, and how it ended"""
    said, left = [], iter([str(metres), *answers, ""])
    kept = dt.FOLDER, dt.check_parts.connect_pair, dt.session, sys.argv, dt.oneway.hear
    session = dt.session

    def heard(pico, in_order=False):
        for i, item in enumerate(kept[4](pico, in_order)):
            during(time.monotonic() - pair.started)
            yield item
    try:
        dt.FOLDER, dt.oneway.hear = pathlib.Path(folder), heard
        dt.check_parts.connect_pair = lambda port: types.SimpleNamespace(out=pair, ear=pair)
        dt.session = lambda ear, a, failed: session(ear, a, lambda text: next(left), lambda: lambda: True, lambda *x, **k: said.append(" ".join(map(str, x))), failed)
        sys.argv = ["distance.py", "both", "--passes", str(passes), "--note", "SIMULATED"]
        pair.started, end = time.monotonic(), ""
        try:
            dt.main()
        except SystemExit as e:
            end = str(e)
    finally:
        dt.FOLDER, dt.check_parts.connect_pair, dt.session, sys.argv, dt.oneway.hear = kept
        pair.broken = True                                  # the sending thread ends
    return "\n".join(said), end


def test_both_at_real_speed():
    """A good distance, one where nothing arrives, one stopped halfway, one where a cable comes loose, and a second run that adds to the first"""
    dt.pass_time()
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        good = RealTime()
        said, _ = both(good, folder, 1)
        assert "60 of 60 blocks arrived" in said and "Chart: measurements/distance.png" in said, said
        first = {f.name: f.read_bytes() for f in folder.iterdir() if f.suffix != ".png"}

        said, _ = both(RealTime(share=0), folder, 30, answers=["y"])                    # no light at all
        assert "No light reached the sensor" in said, said
        weak = RealTime()
        weak.r = types.SimpleNamespace(random=lambda: 2)                                # steady light is seen, and no burst
        said, _ = both(weak, folder, 20)                                                # so this is a whole measurement, and nobody is asked
        assert "0 of 60 blocks arrived" in said and "Is the other program" not in said, said

        def stop(seconds):
            if seconds > 1.35 * dt.pass_time() + 1:
                raise KeyboardInterrupt
        said, _ = both(RealTime(), folder, 2, 3, stop)
        assert "Saved as" in said and ("Only 1 of 3 passes" in said and "60 of 60" in said or "before one whole pass" in said), said

        loose = RealTime()

        def pull(seconds):
            loose.broken = seconds > 2
        said, end = both(loose, folder, 3, 1, pull)
        assert "Saved as" in said and "LOST THE PICO" in end, (said, end)

        said, _ = both(RealTime(), folder, 1)                                           # another run, at a distance that was measured before
        files = dt.saved(folder)
        assert [d["distance_m"] for _, d in files] == [1, 1, 2, 3, 20, 30], files
        assert all((folder / n).read_bytes() == b for n, b in first.items()), "a second run changed the first"
        assert [d["complete"] for _, d in files if d["distance_m"] in (1, 20)] == [True] * 3, files
        assert dt.again(folder, lambda *a: None) == 0, "the raw recordings give other numbers"
        assert dt.chart(folder).stat().st_size > 20000


def test_the_chart_cannot_be_saved():
    """Windows does not let a program write a picture that another one has open"""
    def busy(**k):
        raise PermissionError(13, "in use")
    said, chart = [], dt.chart
    dt.chart = busy
    dt.draw(False, said.append)
    dt.chart = chart
    assert "The measurement is safe" in said[0]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
