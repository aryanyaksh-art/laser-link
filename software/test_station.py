"""Checks the sending and listening pages with stand-in Picos. Never opens a real port. Run: python test_station.py"""
import http.client
import io
import os
import queue
import sys
import time
import urllib.request
from urllib.parse import quote

import numpy as np
from PIL import Image

import check_parts as cp
import dashboard as d
import listen_page
import oneway
import picture
import send_page
import station
from oneway import Air, bursts
from test_dashboard import Page, until
from test_receiver_page import send

d.RETRY = station.BEAT = 0.02
d.LINGER = 0.1


class Cable:
    """A Pico that can be unplugged. The light from a sending one goes to the other"""
    plugged, answers, old, lit, blinks = True, True, False, 0, 0

    def __init__(self, other=None):
        self.other, self.light, self.opened, self.closed, self.bursts = other, queue.Queue(), 0, 0, 0
        self.ppm, self.pulses, self.block = 50, [], lambda n: False     # block: a rule for which bursts do not get through

    def connect(self):
        if not self.plugged:
            raise d.Unplugged
        self.opened += 1
        return self

    def check(self):
        if self.old:
            raise OSError("The Pico has older files")

    def volts(self):
        if not self.plugged:
            raise OSError("ClearCommError failed")
        return 0.3

    def hold(self):
        self.volts()
        self.other.lit = time.time()

    def blink(self):
        self.blinks += 1

    def transmit(self, pulses):
        self.volts()
        self.bursts += 1
        if not self.block(self.bursts):
            self.other.light.put(pulses)

    def listen(self):
        told = 0
        while True:
            self.volts()
            if not self.answers:
                raise OSError("No answer from the Pico")
            try:
                pulses = self.light.get(timeout=0.005)
                air = Air(1, ppm=self.ppm, wobble=0.02)
                air.send([("", pulses, 0)])
                yield "runs", air.runs()
                yield "quiet", None
            except queue.Empty:
                pass
            if time.time() - told > 0.02:
                told = time.time()
                yield "volts", 3.2 if told - self.lit < 0.1 else 0.3

    def close(self):
        self.closed += 1


class Both:
    """Both pages, with an open browser window each"""
    def __enter__(self):
        self.ear = Cable()
        self.mouth = Cable(self.ear)
        self.out, self.inn = send_page.SendPage(self.mouth.connect), listen_page.ListenPage(self.ear.connect)
        self.servers = [(station.start(s), s) for s in (self.out, self.inn)]
        self.typing, self.screen = (Page(s) for s, _ in self.servers)
        self.typing.wait(lambda s: s["state"] == "ready")
        self.screen.wait(lambda s: s["state"] == "waiting")
        return self

    def __exit__(self, *a):
        for s, st in self.servers:
            d.stop(s, st)

    def send(self, text):
        end = time.time() + 20
        while self.out.now["busy"] and time.time() < end:       # a message can arrive while its last spare parts are still being sent
            time.sleep(0.01)
        n = self.out.now["n"]
        assert send(self.typing, text) == 204
        return self.typing.wait(lambda s: s["n"] > n and s["state"] == "sent")

    def shown(self, text, seconds=20):
        return self.screen.wait(lambda s: s["state"] == "arrived" and s["parts"] == [text], seconds)


def test_messages_cross():
    with Both() as b:
        for text in ("HELLO EARTH", "👩‍🚀🇨🇦 héllo 你好", "<b>not html</b> & \"quotes\"", "long message 🚀 " * 150, "!"):
            sent = b.send(text)
            got = b.shown(text)
            assert sent["stats"]["flashes"] > 100 and sent["share"] == 1 and got["stats"]["bytes"] == len(text.encode())
            assert abs(got["stats"]["ppm"] - 50) < 15, got["stats"]
        assert got["stats"]["count"] == 5
        assert send(b.typing, "  ") == 400 and send(b.typing, b"\xff\xfe") == 400


def test_send_again_repairs_but_never_repeats():
    """A blocked beam loses a part. Sending again fills it in, and one that arrived is not shown twice"""
    with Both() as b:
        text = "part of this gets lost. " * 60
        each = len(bursts(text.encode(), 1, "safe", 1))
        b.mouth.block = lambda n: n == 1 or n > each    # the first burst, and every spare part
        b.send(text)
        bad = b.screen.wait(lambda s: s["state"] == "failed")
        assert None in bad["parts"] and all(p in text for p in bad["parts"] if p) and bad["parts"] != [text]
        b.mouth.block = lambda n: False
        assert b.typing.ask("/again")[0] == 204
        b.shown(text)
        count, n, so_far = len(b.inn.ear.done), b.inn.now["n"], b.mouth.bursts
        b.typing.wait(lambda s: s["state"] == "sent" and not s["busy"])
        b.typing.ask("/again")
        until(lambda: b.mouth.bursts > so_far and not b.out.now["busy"] and b.ear.light.empty())
        time.sleep(0.3)
        assert (len(b.inn.ear.done), b.inn.now["n"]) == (count, n)
        b.send(text)                                    # typed again: that is a new message
        until(lambda: len(b.inn.ear.done) == count + 1)


def test_nothing_is_shown_from_noise():
    with Both() as b:
        before = b.inn.now["n"]
        for _ in range(5):
            b.ear.light.put([(50, 300)] * 40)
            b.ear.light.put([(5, 7)] * 400)
        until(b.ear.light.empty)
        time.sleep(0.3)
        assert b.inn.now["n"] == before and b.inn.now["state"] == "waiting" and b.inn.now["parts"] == []
        b.send("still works")
        b.shown("still works")


def test_aiming():
    with Both() as b:
        assert b.typing.ask("/laser/on")[0] == 204
        b.typing.wait(lambda s: s["state"] == "aiming" and s["laser"])
        assert b.screen.wait(lambda s: s["state"] == "aiming")["aimed"]
        send(b.typing, "turns the laser off first")
        b.shown("turns the laser off first")
        until(lambda: not b.out.now["busy"])            # it is sent 3 times, and the laser button waits for the last one
        assert b.typing.ask("/laser/on")[0] == 204
        b.typing.wait(lambda s: s["laser"])
        b.screen.wait(lambda s: s["state"] == "aiming")
        b.typing.close()                                # nobody watches the page, so nobody watches the laser
        until(lambda: b.mouth.closed and time.time() - b.ear.lit > 0.2)
        b.shown("turns the laser off first")


def test_unplugging_either_side():
    with Both() as b:
        for cable, page, good in ((b.mouth, b.typing, "ready"), (b.ear, b.screen, "waiting")):
            cable.plugged = False
            page.wait(lambda s: s["state"] == "unplugged")
            if cable is b.mouth:
                assert send(page, "nobody home") == 409 and page.ask("/laser/on")[0] == 409 and page.ask("/again")[0] == 409
            cable.plugged = True
            page.wait(lambda s: s["state"] == good)
            b.send("back again")
            b.shown("back again")
        b.ear.answers = False                           # it hangs
        assert "No answer" in b.screen.wait(lambda s: s["state"] == "problem")["text"]
        b.ear.answers = True
        b.screen.wait(lambda s: s["state"] == "waiting")
        b.mouth.block = lambda n: n % 3 == 1 and setattr(b.mouth, "plugged", False)     # halfway a message
        send(b.typing, "cut off " * 100)
        b.typing.wait(lambda s: s["state"] == "unplugged")
        b.mouth.block, b.mouth.plugged = lambda n: False, True
        b.typing.wait(lambda s: s["state"] == "ready")
        b.send("and on")
        b.shown("and on")


def test_which_pico():
    """Two Picos on one laptop"""
    picos, busy = {"COM4": Cable(Cable()), "COM7": Cable(Cable())}, set()
    plugged = [("COM4", "AAAA"), ("COM7", "BBBB")]

    def opened(port):
        if port in busy:
            raise cp.SetupProblem(f"Another program is using {port}. Close it")
        return picos[port].connect()
    find = station.Finder(None, opened, lambda: list(plugged), lambda port: port not in busy)
    page_ = send_page.SendPage(find)
    server = station.start(page_)
    try:
        page = Page(server)
        ask = page.wait(lambda s: s["state"] == "choose")["picos"]
        assert ask == [{"port": "COM4", "number": "AAAA", "free": True}, {"port": "COM7", "number": "BBBB", "free": True}]

        def send_(path, body):
            r = urllib.request.Request("http://%s:%d%s" % (*page.at, path), body.encode(), {"X-Dashboard": "1"})
            return urllib.request.urlopen(r, timeout=5).status
        assert send_("/blink", "BBBB") == 204
        until(lambda: picos["COM7"].blinks == 1)
        assert not picos["COM4"].blinks
        assert send_("/choose", "BBBB") == 204
        assert page.wait(lambda s: s["state"] == "ready")["port"] == "COM7"
        plugged[:] = [("COM4", "AAAA")]                 # the other one is never used instead
        picos["COM7"].plugged = False
        page.wait(lambda s: s["state"] == "choose")     # it asks, in case they were swapped
        time.sleep(0.1)
        assert not picos["COM4"].opened
        picos["COM9"] = Cable(Cable())                  # the same Pico in another socket
        plugged.append(("COM9", "BBBB"))
        assert page.wait(lambda s: s["state"] == "ready")["port"] == "COM9"
        send_("/choose", "")
        page.wait(lambda s: s["state"] == "choose")
        picos["COM4"].old = True
        send_("/choose", "AAAA")
        assert "older files" in page.wait(lambda s: s["state"] == "problem")["text"]
    finally:
        d.stop(server, page_)
    busy.add("COM4")                                    # the other page has that one
    find = station.Finder(None, opened, lambda: list(plugged), lambda port: port not in busy)
    assert find() is picos["COM9"]
    busy.add("COM9")
    try:
        station.Finder(None, opened, lambda: list(plugged), lambda port: port not in busy)()
        raise AssertionError("took a Pico that is in use")
    except station.Choose as e:
        assert [p[2] for p in e.args[0]] == [False, False]
    assert station.Finder("COM7", lambda port: picos[port], None)().__class__ is Cable      # --port asks nothing


def test_never_the_wrong_pico():
    """Both pages look for their Pico at the same time. Each opens a port for a moment to see if it is free"""
    plugged, looks = [("COM4", "AAAA"), ("COM7", "BBBB")], []

    def finder(free):
        f = station.Finder(None, lambda port: Cable(Cable()), lambda: list(plugged), free)
        f.wait = lambda s: None
        return f

    def asks(f):
        try:
            f()
        except station.Choose:
            return True
        return False
    for busy_at in range(0, 8, 2):                      # the other page has COM4 open for one of the looks only
        looks.clear()
        assert asks(finder(lambda port: looks.append(port) or len(looks) - 1 != busy_at)), busy_at
    taken = finder(lambda port: port != "COM4")         # this one really is in use, every time
    assert not asks(taken) and (taken.at, taken.chosen) == ("COM7", "BBBB")
    taken.free = lambda port: True
    plugged[:] = [("COM4", "AAAA")]                     # both cables come out, and the other page's Pico is back first
    assert asks(taken)
    taken.free = lambda port: False
    try:
        taken()
        raise AssertionError("took the other page's Pico")
    except d.Unplugged:
        pass
    plugged.append(("COM8", "BBBB"))
    assert not asks(taken) and taken.at == "COM8"


def test_message_comes_back_after_aiming():
    with Both() as b:
        b.send("still here")
        b.shown("still here")
        b.typing.ask("/laser/on")
        assert b.screen.wait(lambda s: s["state"] == "aiming")["parts"] == []
        b.typing.ask("/laser/off")
        b.shown("still here")


def test_a_fault_in_the_program_is_shown():
    with Both() as b:
        sensor, b.inn.sensor = b.inn.sensor, lambda v: 1 / 0
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            assert "went wrong" in b.screen.wait(lambda s: s["state"] == "problem")["text"]
            b.inn.sensor = sensor
            b.screen.wait(lambda s: s["state"] == "waiting")
        finally:
            sys.stderr = err
        b.send("and on")
        b.shown("and on")


def attach(page, name, data):
    """Drop a file on the sending page -> (status, what it says)"""
    c = http.client.HTTPConnection(*page.at, timeout=20)
    c.request("POST", "/file?" + quote(name), body=data, headers={"X-Dashboard": "1"})
    r = c.getresponse()
    got = r.status, r.read().decode()
    c.close()
    return got


def photo(w=320, h=240):
    f = io.BytesIO()
    Image.fromarray(np.random.default_rng(1).integers(0, 256, (h // 16, w // 16, 3), np.uint8)).resize((w, h)).save(f, "PNG")
    return f.getvalue()


def test_a_picture_fills_in():
    with Both() as b:
        got = lambda: np.asarray(Image.open(io.BytesIO(b.screen.ask("/picture", "GET")[1])).convert("RGB")).astype(int)
        assert b.screen.ask("/picture", "GET")[0] == b.screen.ask("/save", "GET")[0] == 404
        n = oneway.count(len(picture.pack(photo(), oneway.room("safe"))), "safe", 1)
        b.mouth.block = lambda i: (i - 1) % 4 == 1 or i > n     # a quarter of it never gets through, and no spare parts
        assert attach(b.typing, "holiday.png", photo()) == (204, "")
        b.typing.wait(lambda s: s["state"] == "sending" and s["picture"] and s["kind"] == "picture")
        some = b.screen.wait(lambda s: s["state"] == "failed")
        assert some["picture"] and not some["whole"] and 0.5 < some["share"] < 0.9 and b.screen.ask("/save", "GET")[0] == 404
        want = np.asarray(Image.open(io.BytesIO(b.typing.ask("/picture", "GET")[1])).convert("RGB")).astype(int)
        part = got()
        middle = lambda x: x[8::16, 8::16]              # the edges of a tile blend with its neighbours
        same = (np.abs(middle(part) - middle(want)) <= 2).all(2)
        assert 0.3 < same.mean() < 0.95 and (np.abs(middle(part)[~same] - picture.DARK) < 6).all(), "a part was neither right nor dark"
        b.mouth.block = lambda n: False
        b.typing.wait(lambda s: s["state"] == "sent" and not s["busy"])
        b.typing.ask("/again")
        now = b.screen.wait(lambda s: s["state"] == "arrived")
        assert now["kind"] == "picture" and now["whole"] and np.array_equal(got(), want)
        status, saved = b.screen.ask("/save", "GET")
        assert status == 200 and saved == b.typing.ask("/picture", "GET")[1]
        b.send("words again")                           # and the picture goes away
        now = b.screen.wait(lambda s: s["parts"] == ["words again"])
        assert now["picture"] is None and not now["whole"] and now["kind"] == "text"


def test_half_a_picture_never_passes_for_a_whole_one():
    """One picture arrives, the next one only in part. After aiming, the page shows the first one again, as it was"""
    with Both() as b:
        got = lambda: b.screen.ask("/picture", "GET")[1]
        attach(b.typing, "one.png", photo())
        b.screen.wait(lambda s: s["state"] == "arrived")
        b.typing.wait(lambda s: s["state"] == "sent" and not s["busy"])
        whole = got()
        start = b.mouth.bursts
        b.mouth.block = lambda i: i > start + 12
        attach(b.typing, "two.png", photo(640, 480))
        b.screen.wait(lambda s: s["state"] == "failed" and s["picture"])
        assert got() != whole
        b.typing.wait(lambda s: s["state"] == "sent" and not s["busy"])
        b.typing.ask("/laser/on")
        b.screen.wait(lambda s: s["state"] == "aiming")
        b.typing.ask("/laser/off")
        b.screen.wait(lambda s: s["state"] == "arrived" and s["whole"])
        assert got() == whole == b.screen.ask("/save", "GET")[1]


def test_closing_the_page_stops_the_light():
    with Both() as b:
        attach(b.typing, "a.bin", os.urandom(60000))
        b.typing.wait(lambda s: s["state"] == "sending" and s["share"] > 0.02)
        b.typing.close()
        until(lambda: b.mouth.closed)
        assert b.mouth.bursts < 0.7 * oneway.count(60000)


def test_stopping_is_not_called_sent():
    with Both() as b:
        attach(b.typing, "a.bin", os.urandom(60000))
        b.typing.wait(lambda s: s["state"] == "sending" and s["share"] > 0.02)
        assert b.typing.ask("/stop")[0] == 204
        s = b.typing.wait(lambda s: s["state"] == "cut")
        assert s["stats"]["rounds"] is None, "the page would say that all the spare parts were sent"


def test_files_arrive_exactly():
    with Both() as b:
        for name, data, want in (("notes.txt", b"plain words", "notes.txt"), ("../../evil\\..\\x.bin", os.urandom(3000), "x.bin"), ("con.txt", b"\0" * 1000, "_con.txt"),
                                 ("\u202egpj.exe", b"1", "_gpj.exe"), ("n" * 300 + ".pdf", b"2", "n" * 116 + ".pdf"), ("你好 🚀.zip", b"PK" + os.urandom(20000), "你好 🚀.zip")):
            assert attach(b.typing, name, data) == (204, "")
            now = b.screen.wait(lambda s: s["state"] == "arrived" and s["kind"] == "file" and s["parts"] == [want])
            assert now["whole"] and now["size"] == len(data) and set(now["map"]) == {"9"} and len(now["map"]) <= listen_page.CELLS
            c = http.client.HTTPConnection(*b.screen.at, timeout=5)
            c.request("GET", "/save")
            r = c.getresponse()
            assert r.read() == data and r.getheader("Content-Disposition") == "attachment; filename*=UTF-8''" + quote(want, safe="")
            assert r.getheader("Content-Type") == "application/octet-stream" and r.getheader("X-Content-Type-Options") == "nosniff"
            c.close()
            b.typing.wait(lambda s: s["state"] == "sent" and not s["busy"])


def test_part_of_a_file_cannot_be_saved():
    with Both() as b:
        b.mouth.block = lambda n: n == 3
        b.out.rounds = 1
        assert attach(b.typing, "a.bin", os.urandom(5000))[0] == 204
        now = b.screen.wait(lambda s: s["state"] == "failed")
        assert not now["whole"] and now["parts"] == ["a.bin"] and "0" in now["map"] and "9" in now["map"]
        assert b.screen.ask("/save", "GET")[0] == 404


def test_what_cannot_be_sent():
    with Both() as b:
        before = b.mouth.bursts
        assert attach(b.typing, "a.txt", b"") == (400, "That file is empty")
        assert attach(b.typing, "a.bin", bytes(send_page.MOST_FILE + 1))[1].startswith("Too big")
        assert "JPEG" in attach(b.typing, "IMG_1.HEIC", b"ftypheic")[1]
        most, send_page.SendPage.BIGGEST = send_page.SendPage.BIGGEST, 10
        assert attach(b.typing, "a.bin", b"12345678901")[0] == 413
        send_page.SendPage.BIGGEST = most
        assert b.screen.ask("/file?a")[0] == 404        # the listening page takes none
        assert b.mouth.bursts == before
        for path in ("/picture", "/save"):
            assert b.screen.ask(path, "GET", **{"Sec-Fetch-Site": "cross-site"})[0] == 403
        assert attach(b.typing, "long.bin", os.urandom(200_000))[0] == 204
        assert attach(b.typing, "b.txt", b"too soon") == (400, "The Pico is not ready")
        b.typing.wait(lambda s: s["state"] == "sending" and s["share"] > 0.01)
        assert b.typing.ask("/stop")[0] == 204
        b.typing.wait(lambda s: s["state"] == "cut" and not s["busy"])
        assert b.mouth.bursts - before < 500
        b.screen.wait(lambda s: s["state"] == "failed")
        b.send("fine after that")
        b.shown("fine after that")


def test_only_our_page_is_answered():
    with Both() as b:
        for path in ("/", "/send", "/again", "/stop", "/file?a", "/laser/on", "/choose", "/blink"):
            assert b.typing.ask(path, **{"X-Nothing": "1"})[0] == 403
            assert b.typing.ask(path, **{"X-Dashboard": "1", "Host": "evil.example"})[0] == 403
        for path in ("/send", "/again", "/stop", "/laser/on", "/laser/off", "/test"):
            assert b.screen.ask(path)[0] == 404, path   # the listening page cannot fire anything
        assert b.typing.ask("/", "GET")[0] == 200 and b.screen.ask("/", "GET")[0] == 200


def test_demo():
    """The two demo pages reach each other on this computer"""
    station.AIR = ("127.0.0.1", 18799)
    out, inn = send_page.SendPage(station.DemoSender, True), listen_page.ListenPage(station.DemoEar, True)
    servers = [(station.start(s), s) for s in (out, inn)]
    try:
        a, b = (Page(s) for s, _ in servers)
        a.wait(lambda s: s["state"] == "ready")
        b.wait(lambda s: s["state"] == "waiting" and s["demo"])
        send(a, "over the simulated light")
        b.wait(lambda s: s["parts"] == ["over the simulated light"])
        a.wait(lambda s: s["state"] == "sent")
        assert a.ask("/laser/on")[0] == 204
        b.wait(lambda s: s["state"] == "aiming" and not s["aimed"])
        b.wait(lambda s: s["aimed"])
    finally:
        for s, st in servers:
            d.stop(s, st)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
