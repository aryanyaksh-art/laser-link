"""Checks the live dashboard with a stand-in Pico. Never opens a real port. Run: python test_dashboard.py"""
import http.client
import json
import sys
import time
import types

import numpy as np

import check_parts as cp
import dashboard as d
from link import Demo

d.EVERY = d.RETRY = 0.01
d.LINGER = 0.1


class Fake:
    """A Pico on a cable that can be pulled out"""
    plugged, opened, closed, value, beam = True, 0, 0, 0.32, None

    def connect(self):
        if not self.plugged:
            raise d.Unplugged
        self.opened += 1
        return self

    def volts(self):
        if not self.plugged:
            raise OSError("ClearCommError failed")          # what pyserial says when the cable comes out
        return self.value

    def record(self, pulses):
        if self.beam:
            return self.beam.record(pulses)
        return np.zeros(5000, np.uint8), 25                 # nothing wired to GP16

    def close(self):
        self.closed += 1


class Page:
    """A stand-in for the browser"""
    def __init__(self, server):
        self.at = server.server_address
        self.c = http.client.HTTPConnection(*self.at, timeout=5)
        self.c.request("GET", "/live")
        self.live = self.c.getresponse()

    def wait(self, ok, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            line = self.live.readline()
            if line.startswith(b"data: "):
                now = json.loads(line[6:])
                if ok(now):
                    return now
        raise AssertionError("the page never showed it")

    def ask(self, path, method="POST", **headers):
        c = http.client.HTTPConnection(*self.at, timeout=5)
        c.request(method, path, headers=headers or {"X-Dashboard": "1"})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    def close(self):
        self.live.close()
        self.c.close()


def until(ok, seconds=10):
    end = time.time() + seconds
    while not ok():
        assert time.time() < end, "took too long"
        time.sleep(0.01)


def test_limits_match_the_build_checks():
    for point, v, good in (("pin1", 0.1, False), ("pin1", 0.32, True), ("pin1", 0.9, None), ("pin1", 2.99, True), ("pin3", 0.301, True),
                           ("pin3", 0.03, False), ("pin3", 3.0, False), ("knob", 1.0, True), ("knob", 0.5, False), ("other", 3.3, None)):
        assert d.meaning(point, v)[0] is good, (point, v)
    assert d.POINTS["pin3"]["marks"][0][:2] == list(cp.PIN3_V)


def test_flashes_are_never_made_up():
    fake = Fake()
    r = d.flashes(fake)
    assert r["title"] == "Not connected yet" and not r["ok"]
    assert all(r[k] is None for k in ("seen", "false", "width", "wobble")), r
    fake.record = lambda pulses: (np.random.default_rng(1).random(50000) < 0.3, 25)     # noise
    r = d.flashes(fake)
    assert not r["ok"] and r["seen"] is None, r
    good = d.flashes(Demo(0, 0.05, seed=1))
    assert good["ok"] and good["seen"] > 0.99 and 9 < good["width"] < 11 and 0 < good["wobble"] < 200, good


def test_page_live_unplug_and_let_go():
    fake = Fake()
    server, meter = d.start(fake.connect)
    try:
        time.sleep(0.3)
        assert not fake.opened, "the port was opened with no page open"
        page = Page(server)
        now = page.wait(lambda s: s["state"] == "live" and s["volts"])
        assert now["volts"] == 0.32 and now["good"] and not now["demo"]

        page.ask("/point/pin3")
        assert not page.wait(lambda s: s["point"] == "pin3" and s["volts"] and s["volts"] == 0.32 and s["means"])["means"].startswith("Normal")
        page.ask("/measure")
        assert page.wait(lambda s: s["flash"])["flash"]["title"] == "Not connected yet"

        fake.plugged = False
        now = page.wait(lambda s: s["state"] == "unplugged")
        assert now["volts"] is None and now["flash"] is None, "an old reading was left on the page"
        assert fake.closed == fake.opened
        fake.plugged = True
        page.wait(lambda s: s["state"] == "live")
        assert fake.opened == 2

        page.close()
        until(lambda: fake.closed == 2)                 # the port is free again
        page = Page(server)
        page.wait(lambda s: s["state"] == "live")
        page.close()
    finally:
        d.stop(server, meter)
    assert fake.closed == fake.opened


def test_real_connection():
    """The real way of connecting, over a stand-in serial port"""
    class Cable(Fake):
        timeout, out = 1, b"READY\r\n"
        def __enter__(self):
            return self
        def __exit__(self, *a):
            self.close()
        @property
        def in_waiting(self):
            if not self.plugged:
                raise OSError("ClearCommError failed")
            return len(self.out)
        def write(self, line):
            self.out += {b"?": b"READY\r\n", b"V": b"V321\r\n"}[line.strip()]
        def read(self, n):
            got, self.out = self.out[:n], self.out[n:]
            return got
    cable, real, find = Cable(), sys.modules.get("serial"), (d.find_pico, cp.find_pico)
    sys.modules["serial"] = types.SimpleNamespace(SerialException=OSError, serial_for_url=lambda *a, **k: cable)
    d.find_pico = cp.find_pico = lambda: "COM3" if cable.plugged else None
    server, meter = d.start(d.real)
    try:
        page = Page(server)
        assert page.wait(lambda s: s["volts"])["volts"] == 0.321
        cable.plugged = False
        page.wait(lambda s: s["state"] == "unplugged")
        cable.plugged = True
        assert page.wait(lambda s: s["volts"])["volts"] == 0.321
        page.close()
    finally:
        d.stop(server, meter)
        d.find_pico, cp.find_pico = find
        if real:
            sys.modules["serial"] = real
        else:
            del sys.modules["serial"]
    assert cable.closed == 4                        # each connection opens it twice: a check, then the link


def test_problem_is_explained():
    def busy():
        raise cp.SetupProblem("Another program is using the Pico on COM3. Close Thonny and run this again")
    server, meter = d.start(busy)
    try:
        page = Page(server)
        assert page.wait(lambda s: s["state"] == "problem")["text"].endswith("Close Thonny")
        page.close()
    finally:
        d.stop(server, meter)


def test_only_our_page_is_answered():
    server, meter = d.start(d.DemoPico, True)
    try:
        page = Page(server)
        assert page.wait(lambda s: s["volts"])["demo"]
        assert server.server_address[0] == "127.0.0.1"
        status, body = page.ask("/", "GET")
        assert status == 200 and b"SIMULATED" in body and b"Op-amp pin 3" in body and b"http://" not in body.replace(b"http://www.w3.org", b"")
        assert page.ask("/", "GET", Host="elsewhere.example")[0] == 403
        assert page.ask("/measure", Origin="http://elsewhere.example")[0] == 403
        assert page.ask("/point/nowhere")[0] == 404
        page.ask("/measure")
        assert page.wait(lambda s: s["flash"])["flash"]["ok"]
        page.close()
    finally:
        d.stop(server, meter)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
