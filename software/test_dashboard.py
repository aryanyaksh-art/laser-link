"""Checks the live dashboard with a stand-in Pico. Never opens a real port. Run: python test_dashboard.py"""
import http.client
import json
import sys
import time
import types

import numpy as np

import check_parts as cp
import codec
import dashboard as d
from link import DARK, Demo, Pico

d.EVERY = d.RETRY = 0.01
d.LINGER = 0.1


class Fake:
    """A Pico on a cable that can be pulled out"""
    plugged, opened, closed, value, beam = True, 0, 0, 0.32, None
    holds, held, early, nap = 0, 0, 0, 0                    # early: flashes sent while the laser could still be held on. nap: the laptop sleeps

    def connect(self):
        if not self.plugged:
            raise d.Unplugged
        self.opened += 1
        return self

    def volts(self):
        if not self.plugged:
            raise OSError("ClearCommError failed")          # what pyserial says when the cable comes out
        return self.value

    def hold(self):
        self.volts()
        nap, self.nap = self.nap, 0
        time.sleep(nap)
        self.holds, self.held = self.holds + 1, time.time()

    def on(self):
        """The real laser goes off by itself this long after the last hold"""
        return time.time() - self.held < 0.9 * d.DARK

    def record(self, pulses):
        self.early += self.on()
        if self.beam:
            return self.beam.record(pulses)
        return np.zeros(5000, np.uint8), 25                 # nothing wired to GP16

    def close(self):
        self.closed += 1


class Page:
    """A stand-in for the browser"""
    def __init__(self, server, tab="", **headers):
        self.at = server.server_address
        self.c = http.client.HTTPConnection(*self.at, timeout=5)
        self.c.request("GET", "/live" + (tab and "?" + tab), headers=headers)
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


def test_laser_button():
    fake = Fake()
    server, meter = d.start(fake.connect)
    try:
        assert Page.ask(types.SimpleNamespace(at=server.server_address), "/laser/on")[0] == 409, "no page is open"
        page = Page(server)
        assert page.wait(lambda s: s["volts"])["laser"] is False
        for headers in ({"Origin": "http://elsewhere.example"}, {"X-Dashboard": "1", "Host": "elsewhere.example"}):
            assert page.ask("/laser/on", **headers)[0] == 403
        assert page.ask("/laser/on", "GET")[0] == 404 and page.ask("/laser/maybe")[0] == 404
        time.sleep(0.1)
        assert not fake.holds, "the laser came on without the button"

        assert page.ask("/laser/on")[0] == 204
        now = page.wait(lambda s: s["laser"])
        assert now["volts"] == 0.32 and now["good"] is None and now["means"].startswith("Not aimed yet")
        fake.value = 3.29                               # the voltage is still live while the laser is on
        assert page.wait(lambda s: s["volts"] == 3.29)["means"].startswith("Aimed")
        before = fake.holds
        until(lambda: fake.holds > before + 20)
        assert fake.on()

        page.ask("/laser/off")
        now = page.wait(lambda s: not s["laser"])
        assert not fake.on(), "the page said off too early"
        assert page.wait(lambda s: s["n"] > now["n"])["means"] == "Bright light seen"

        page.ask("/laser/on")                           # a flash test turns it off, and it stays off
        page.wait(lambda s: s["laser"])
        page.ask("/measure")
        page.wait(lambda s: s["flash"])
        before = fake.holds
        time.sleep(0.1)
        assert not fake.early and fake.holds == before and not meter.now["laser"]

        page.ask("/laser/on")                           # unplugged: off, and still off when it is back
        page.wait(lambda s: s["laser"])
        fake.plugged = False
        assert not page.wait(lambda s: s["state"] == "unplugged")["laser"]
        assert page.ask("/laser/on")[0] == 409
        fake.plugged, before = True, fake.holds
        page.wait(lambda s: s["state"] == "live")
        time.sleep(0.1)
        assert fake.holds == before and not meter.now["laser"]

        page.ask("/laser/on")                           # closing the page turns it off before the port is let go
        page.wait(lambda s: s["laser"])
        page.close()
        until(lambda: fake.closed == fake.opened)
        assert not fake.on() and not meter.now["laser"] and not meter.lit

        page = Page(server)                             # and so does stopping the program
        page.wait(lambda s: s["state"] == "live")
        page.ask("/laser/on")
        page.wait(lambda s: s["laser"])
    finally:
        d.stop(server, meter)
    assert not fake.on() and fake.closed == fake.opened
    page.close()


def test_laser_goes_off_by_itself():
    """When the page that turned it on is closed, when the laptop was asleep, and after a few minutes"""
    fake = Fake()
    server, meter = d.start(fake.connect)
    longest = d.LONGEST
    try:
        first, second = Page(server, "first"), Page(server, "second")
        first.wait(lambda s: s["volts"]), second.wait(lambda s: s["volts"])
        assert first.ask("/laser/on", **{"X-Dashboard": "1", "X-Tab": "stranger"})[0] == 409
        on = lambda page, tab: page.ask("/laser/on", **{"X-Dashboard": "1", "X-Tab": tab})[0] == 204
        assert on(first, "first")
        second.wait(lambda s: s["laser"])
        first.close()                                   # the other page is still open
        second.wait(lambda s: not s["laser"])
        assert not fake.on() and not meter.lit

        assert on(second, "second")                     # the laptop goes to sleep while the laser is held on
        second.wait(lambda s: s["laser"])
        fake.nap = 1.3
        second.wait(lambda s: not s["laser"])
        holds = fake.holds
        time.sleep(0.2)
        assert fake.holds == holds and meter.now["state"] == "live"

        d.LONGEST = 0.3
        assert on(second, "second")
        second.wait(lambda s: s["laser"])
        second.wait(lambda s: not s["laser"])
        assert meter.now["state"] == "live"
        second.close()
    finally:
        d.LONGEST = longest
        d.stop(server, meter)


def test_other_websites_cannot_keep_it_open():
    fake = Fake()
    server, meter = d.start(fake.connect)
    try:
        here = types.SimpleNamespace(at=server.server_address)
        for headers in ({"Origin": "https://elsewhere.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
            assert Page.ask(here, "/live", "GET", **headers)[0] == 403
        assert not meter.viewers and not fake.opened
        page = Page(server, "", **{"Sec-Fetch-Site": "same-origin"})
        page.wait(lambda s: s["volts"])
        page.close()
    finally:
        d.stop(server, meter)


def test_hold_command():
    """What goes to the Pico: nothing main.py does not already know, and it goes dark by itself in time"""
    line = Pico.HOLD.decode().strip()
    words = [int(line[i:i + 8], 16) for i in range(11, len(line), 8)]
    assert line[0] == "S" and len(line) == 11 + 8 * len(words) and set(words) == {0xFFFF}
    assert (len(words) + 5) * (0xFFFF + 10) * codec.TICK_US / 1e6 < DARK       # 4 more wait in the chip and 1 is under way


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
            self.out += b"".join({b"?": b"READY\r\n", b"V": b"V321\r\n"}[w] for w in line.split())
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
    assert cable.closed == 2                        # once when it was pulled out, and once at the end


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
