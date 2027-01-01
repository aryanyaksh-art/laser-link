"""Checks the receiver page with a stand-in Pico. Never opens a real port. Run: python test_receiver_page.py"""
import http.client
import re
import time

import numpy as np

import check_parts as cp
import dashboard as d
import receiver_page as rp
from link import Demo
from test_dashboard import Page, until

d.RETRY = rp.BEAT = 0.02
d.LINGER = 0.1


class Fake:
    """A Pico on a cable that can be pulled out, with a beam that can be blocked"""
    plugged, blocked, opened, closed, bursts = True, False, 0, 0, 0
    value, holds, held, early = 0.3, 0, 0, 0        # early: bursts sent while the laser could still be held on
    light = None                                    # a rule for which bursts get through

    def __init__(self):
        self.beam = Demo(0.01, 0.06, seed=3)

    def connect(self):
        if not self.plugged:
            raise d.Unplugged
        self.opened += 1
        return self

    def volts(self):
        if not self.plugged:
            raise OSError("ClearCommError failed")  # what pyserial says when the cable comes out
        return self.value

    def hold(self):
        self.volts()
        self.holds, self.held = self.holds + 1, time.time()

    def on(self):
        """The real laser goes off by itself this long after the last hold"""
        return time.time() - self.held < 0.9 * d.DARK

    def record(self, pulses):
        self.volts()
        self.early += self.on()
        self.bursts += 1
        x, rate = self.beam.record(pulses)
        return np.zeros_like(x) if self.blocked or (self.light and not self.light(self.bursts)) else x, rate

    def close(self):
        self.closed += 1


def send(page, text):
    c = http.client.HTTPConnection(*page.at, timeout=5)
    c.request("POST", "/send", body=text if isinstance(text, bytes) else text.encode(), headers={"X-Dashboard": "1"})
    status = c.getresponse().status
    c.close()
    return status


def over(s):
    return s["state"] in ("arrived", "failed", "nolight") and not s["busy"]


def ready(s):
    return s["state"] == "waiting" and s["beam"] and not s["busy"]


def test_pieces_become_text():
    whole = "Hi 👩‍🚀 é ok".encode()
    assert rp.runs({}) == [] and rp.runs({0: whole}) == [whole.decode()]
    for cut in range(1, len(whole)):                # an emoji cut in half never shows as a broken letter
        part = rp.runs({0: whole[:cut]})[0]
        assert whole.decode().startswith(part) and "\ufffd" not in part, (cut, part)
        assert rp.runs({cut: whole[cut:], 0: whole[:cut]}) == [whole.decode()]
        late = rp.runs({cut: whole[cut:]})
        assert late[0] is None and whole.decode().endswith(late[1])
    assert rp.runs({0: b"abc", 6: b"ghi"}) == ["abc", None, "ghi"]


def test_only_decoded_text_is_shown():
    """The display gets what the receiver decoded, even when that differs from what was typed"""
    screen = rp.Receiver(None)
    stats = {"flashes": 100, "lost": 2, "seconds": 0.2, "air_us": 1000}

    class Other:
        def send(self, message, on_blocks):
            on_blocks({0: b"what ar"}, 0.5)
            assert screen.now["state"] == "arriving" and screen.now["parts"] == ["what ar"] and screen.now["share"] == 0.5
            return b"what arrived", stats
    screen.link = Other()
    screen.deliver(b"what was typed")
    assert screen.now["parts"] == ["what arrived"] and "typed" not in str(screen.now)
    assert screen.now["stats"] == {"flashes": 100, "lost": 2, "seconds": 0.2, "kbits": 96}


def test_messages_arrive():
    server, screen = rp.start(d.DemoPico, True)
    try:
        page = Page(server)
        assert page.wait(lambda s: s["state"] == "testing", 60)["parts"] == []
        assert page.wait(ready, 60)["demo"]
        for text in ("HELLO EARTH", "👩‍🚀🇨🇦 héllo 你好", "<b>not html</b> & \"quotes\"", "long message 🚀 " * 150):
            before, seen = screen.now["n"], []
            assert send(page, text) == 204
            done = page.wait(lambda s: (s["n"] > before and seen.append(s), s["n"] > before and over(s))[1])
            assert done["state"] == "arrived" and done["parts"] == [text] and done["stats"]["flashes"] > 0 and done["stats"]["kbits"] > 0
            shares = [s["share"] for s in seen if s["state"] == "arriving"]
            assert shares == sorted(shares)
            for s in seen:
                assert all(p in text for p in s["parts"] if p), "something was shown that was not in the message"
        page.close()
    finally:
        d.stop(server, screen)


def test_blocked_beam():
    fake = Fake()
    server, screen = rp.start(fake.connect)
    try:
        page = Page(server)
        fake.blocked = True
        now = page.wait(lambda s: s["state"] == "nolight", 60)
        assert now["parts"] == [] and not now["beam"] and send(page, "too early") == 409
        fake.blocked = False
        page.ask("/test")
        page.wait(ready, 60)

        fake.blocked = True
        send(page, "nobody sees this")
        now = page.wait(over)
        assert now["state"] == "nolight" and now["parts"] == [] and now["stats"]["lost"] == now["stats"]["flashes"] > 0
        assert now["stats"]["kbits"] is None and "nobody" not in str(now)

        fake.blocked, first = False, fake.bursts + 1
        fake.light = lambda n: n == first           # only the first burst gets through
        text = "".join(chr(97 + i % 26) for i in range(2000))
        send(page, text)
        now = page.wait(lambda s: over(s) and s["parts"])
        assert now["state"] == "failed" and now["parts"][-1] is None and 0 < now["share"] < 1
        assert text.startswith(now["parts"][0]) and now["stats"]["kbits"] is None

        fake.light = None                           # and it works again without another test
        send(page, "back")
        assert page.wait(lambda s: over(s) and s["state"] == "arrived")["parts"] == ["back"]
        page.close()
    finally:
        d.stop(server, screen)


def test_laser_button():
    fake = Fake()
    server, screen = rp.start(fake.connect)
    try:
        page = Page(server)
        fake.blocked = True                         # not aimed yet: the beam test finds no light
        assert not page.wait(lambda s: s["state"] == "nolight" and not s["busy"], 60)["laser"]
        for headers in ({"Origin": "http://elsewhere.example"}, {"X-Dashboard": "1", "Host": "elsewhere.example"}):
            assert page.ask("/laser/on", **headers)[0] == 403
        assert page.ask("/laser/on", "GET")[0] == 404 and not fake.holds

        assert page.ask("/laser/on")[0] == 204
        now = page.wait(lambda s: s["laser"])
        assert now["state"] == "aiming" and now["volts"] == 0.3 and not now["aimed"] and now["parts"] == []
        assert send(page, "too early") == 409
        fake.value, fake.blocked = 3.28, False      # the user moves the laser
        assert page.wait(lambda s: s["volts"] == 3.28)["aimed"]
        bursts = fake.bursts
        page.ask("/laser/off")                      # off runs the beam test, and then it is ready to send
        assert not page.wait(lambda s: s["state"] == "testing")["laser"]
        now = page.wait(ready, 60)
        assert fake.bursts > bursts and not fake.early and now["volts"] is None and not now["laser"]

        page.ask("/laser/on")                       # a message turns it off, and it stays off
        page.wait(lambda s: s["laser"])
        assert send(page, "hello") == 204 and page.ask("/laser/on")[0] == 409
        now = page.wait(over)
        assert now["state"] == "arrived" and now["parts"] == ["hello"] and not now["laser"]
        holds = fake.holds
        time.sleep(0.2)
        assert fake.holds == holds and not fake.early and screen.now["state"] == "arrived"

        page.ask("/laser/on")                       # so does a beam test
        page.wait(lambda s: s["laser"])
        page.ask("/test")
        page.wait(ready, 60)
        assert not fake.early and not screen.lit

        page.ask("/laser/on")                       # unplugged: off, and still off when it is back
        page.wait(lambda s: s["laser"])
        fake.plugged = False
        assert not page.wait(lambda s: s["state"] == "unplugged")["laser"] and page.ask("/laser/on")[0] == 409
        fake.plugged, holds = True, fake.holds
        page.wait(ready, 60)
        assert fake.holds == holds

        page.ask("/laser/on")                       # closing the page turns it off, with no beam test in an empty room
        page.wait(lambda s: s["laser"])
        bursts = fake.bursts
        page.close()
        until(lambda: fake.closed == fake.opened)
        assert not fake.on() and fake.bursts == bursts and not screen.now["laser"] and not screen.lit

        page = Page(server)                         # and so does stopping the program
        page.wait(ready, 60)
        page.ask("/laser/on")
        page.wait(lambda s: s["laser"])
    finally:
        d.stop(server, screen)
    assert not fake.on() and fake.closed == fake.opened
    page.close()


def test_unplug_and_let_go():
    fake = Fake()
    server, screen = rp.start(fake.connect)
    try:
        until(lambda: screen.is_alive())
        assert not fake.opened, "the port was opened with no page open"
        page = Page(server)
        page.wait(ready, 60)
        send(page, "hello")
        page.wait(lambda s: s["state"] == "arrived")
        fake.plugged = False
        now = page.wait(lambda s: s["state"] == "unplugged")
        assert now["parts"] == [] and now["stats"] is None and not now["busy"] and send(page, "lost") == 409
        assert fake.closed == fake.opened == 1
        fake.plugged = True
        page.wait(ready, 60)
        assert fake.opened == 2 and screen.typed is None
        page.close()
        until(lambda: fake.closed == 2)             # the port is free again
        quiet = fake.bursts
        until(lambda: screen.now["state"] == "connecting")
        assert fake.bursts == quiet, "the laser ran with no page open"
    finally:
        d.stop(server, screen)
    assert fake.closed == fake.opened


def test_problems_are_explained():
    class Mute(Fake):
        def volts(self):
            raise OSError("No answer from the Pico. Is main.py saved on it?")
        record = lambda self, pulses: self.volts()

    def busy():
        raise cp.SetupProblem("Another program is using the Pico on COM3. Close Thonny and run this again")
    for connect, words in ((busy, "Another program is using the Pico on COM3. Close Thonny, the dashboard page"), (Mute().connect, "No answer from the Pico")):
        server, screen = rp.start(connect)
        try:
            page = Page(server)
            now = page.wait(lambda s: s["state"] == "problem")
            assert now["text"].startswith(words) and "run this again" not in now["text"], now
            page.close()
        finally:
            d.stop(server, screen)


def test_only_our_page_is_answered():
    fake = Fake()
    server, screen = rp.start(fake.connect)
    try:
        page = Page(server)
        page.wait(ready, 60)
        assert server.server_address[0] == "127.0.0.1"
        status, body = page.ask("/", "GET")
        assert status == 200 and b"Simulated beam" in body
        assert not re.search(rb"(src|href)=[\"']?(https?:)?//|url\(|@import", body), "the page needs the internet"
        assert b"innerHTML" not in body             # decoded text is text, not HTML
        before = fake.bursts
        for path, headers, want in (("/", {"Host": "elsewhere.example"}, 403), ("/live", {"Host": "elsewhere.example"}, 403), ("/nowhere", {}, 404)):
            assert page.ask(path, "GET", **headers)[0] == want, path
        assert page.ask("/send", Origin="http://elsewhere.example")[0] == 403
        assert page.ask("/test", Origin="http://elsewhere.example")[0] == 403
        assert page.ask("/nowhere")[0] == 404
        assert send(page, "  ") == 400 and send(page, b"\xff\xfe") == 400 and send(page, "x" * (rp.MOST + 1)) == 413
        assert fake.bursts == before, "the laser ran for a request that was refused"
        page.close()
    finally:
        d.stop(server, screen)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
