"""Uses the sending and the listening page for a long time, at random: texts, files, pictures, lost light, pulled cables and the laser button.
Everything the listening page shows has to be exactly something that was sent, and everything has to arrive in the end.
Simulated light between two stand-in Picos. Never opens a real port.

python stress_pages.py --minutes 10 --seed 1
"""
import argparse
import collections
import io
import queue
import random
import sys
import time
import traceback

import numpy as np
from PIL import Image

import test_station as t

WOBBLE = {"safe": 0.15, "quick": 0.05, "fast": 0.03, "faster": 0.016, "fastest": 0.007, "auto": 0.016}     # us that each setting can take
TRIES = 12                          # times to press Send again before it counts as not arrived


class Cable(t.Cable):
    wobble, loss, slow, heard = 0.02, 0, None, 0

    def listen(self):
        told = 0
        while True:
            self.volts()
            try:
                pulses = self.light.get(timeout=0.005)
                self.heard += 1
                air = t.Air(self.heard, ppm=self.ppm, wobble=self.wobble, loss=self.loss, slow=self.slow)
                air.send([("", pulses, 0)])
                yield "runs", air.runs()
                yield "quiet", None
            except queue.Empty:
                pass
            if time.time() - told > 0.02:
                told = time.time()
                yield "volts", 3.2 if told - self.lit < 0.1 else 0.3


def content(r, n):
    """-> (kind, what to send)"""
    kind = r.choice(["text"] * 4 + ["file"] * 2 + ["picture"])
    if kind == "text":
        return kind, "".join(r.choice("abc dEF,.é你🚀\n\"<&") for _ in range(r.choice([1, 2, 30, 200, 900]))).strip() or "x"
    if kind == "file":
        return kind, (r.choice(["a.bin", "ünï 你.txt", "x" * 120 + ".dat", 'quo"te;name.pdf']), n.bytes(r.choice([1, 168, 170, 5000, 40000])))
    w, h = r.choice([(3, 3), (64, 64), (640, 480), (1000, 60), (1500, 1100)])
    out = io.BytesIO()
    Image.fromarray(n.integers(0, 256, (h // 8 + 1, w // 8 + 1, 3), dtype=np.uint8)).resize((w, h)).save(out, r.choice(["PNG", "JPEG"]))
    return kind, ("photo.png", out.getvalue())


class Stress:
    def __init__(self, b, seed):
        self.b, self.r, self.n = b, random.Random(seed), np.random.default_rng(seed)
        self.tally, self.problems, self.sent, self.got, self.items = collections.Counter(), [], set(), [], []
        ask, take = b.out.ask, b.inn.message

        def asked(item, again=False):
            ok = ask(item, again)
            if ok and not again:
                self.items.append(item if isinstance(item, tuple) else (item, "text"))
                self.sent.add((self.items[-1][1], bytes(self.items[-1][0])))
            return ok

        def message(data, st):
            self.got.append((st["kind"], bytes(data)))
            take(data, st)
        b.out.ask, b.inn.message = asked, message
        b.inn.changed = True                            # start over, with the message() above
        time.sleep(0.5)

    def wrong(self, *what):
        self.problems.append(what)
        print("   PROBLEM", *what, flush=True)

    def wait(self, ok, seconds, what):
        end = time.time() + seconds
        while not ok():
            if time.time() > end:
                self.wrong(what, "sender:", self.b.out.now["state"], "listener:", self.b.inn.now["state"])
                return False
            time.sleep(0.01)
        return True

    def settle(self):
        """Until everything was sent, and nothing new was read for a while. The listener reads ahead, so an empty cable is not enough"""
        self.wait(lambda: self.b.out.now["beam"] and not self.b.out.now["busy"], 90, "the sender hangs")
        seen, since = None, time.time()

        def quiet():
            nonlocal seen, since
            now = self.b.ear.light.qsize(), self.b.inn.ear and self.b.inn.ear.stats["bursts"], self.b.inn.now["n"]
            if now != seen:
                seen, since = now, time.time()
            return time.time() - since > 1.2
        self.wait(quiet, 150, "the listener hangs")

    def one(self):
        b, r = self.b, self.r
        setting = b.out.setting = r.choice(list(WOBBLE))
        b.ear.wobble, b.ear.loss, b.ear.ppm = WOBBLE[setting] * r.choice([0.3, 0.9]), r.choice([0, 0, 0.01, 0.03]), r.choice([-90, -40, 0, 50, 90])
        b.ear.slow = r.choice([None, None, (2, 2, 0.5), (3, 2, 0.4)])           # the laser was moved, so it switches differently now
        drop = r.choice([0, 0, 0, 0.1, 0.3, 0.6])
        b.mouth.block = lambda n: random.random() < drop
        kind, what = content(r, self.n)
        about = setting, kind, len(what if kind == "text" else what[1]), f"{b.ear.wobble * 1000:.0f} ns", b.ear.loss, b.ear.ppm, b.ear.slow, drop
        before = len(self.got)
        if (t.send(b.typing, what) != 204) if kind == "text" else b.out.attach(*what):
            return self.wrong("refused", *about)
        item, act = self.items[-1], r.choice(["nothing"] * 6 + ["mouth", "ear", "laser"])
        if act in ("mouth", "ear"):
            cable, page = (b.mouth, b.out) if act == "mouth" else (b.ear, b.inn)
            time.sleep(r.random() * 0.3)
            cable.plugged = False
            time.sleep(0.1 + r.random() * 0.2)
            cable.plugged = True
            self.wait(lambda: page.now["beam"], 15, "it does not come back after the cable was out")
        self.settle()
        there = lambda: self.got[before:].count((item[1], bytes(item[0])))
        tries = 0
        while not there() and tries < (TRIES if drop or act in ("mouth", "ear") else 0):
            tries += 1
            b.mouth.block = lambda n: random.random() < min(drop, 0.3)
            last = b.out.last
            if last and last[0] == item[0]:
                b.out.repeat()
            else:                                       # the cable came out before it was begun
                b.out.ask(item if len(item) > 2 else item[0])
            self.settle()
        self.tally.update({"sent": 1, kind: 1, "cable pulled": act in ("mouth", "ear"), "sent again": tries, "arrived": bool(there())})
        if not there():
            self.wrong("did not arrive", *about, act, "share", b.inn.now["share"])
        if there() > 1 and act not in ("mouth", "ear"):
            self.wrong("shown twice", *about)
        for shown in self.got[before:]:
            if shown not in self.sent:
                self.wrong("WRONG DATA SHOWN", shown[0], len(shown[1]), *about)
        if act == "laser":
            self.tally["aimed"] += 1
            b.typing.ask("/laser/on")
            self.wait(lambda: b.inn.now["state"] == "aiming", 5, "the light is on, and the page does not say so")
            b.typing.ask("/laser/off")
            self.wait(lambda: b.inn.now["state"] != "aiming", 5, "the light is off, and the page still says aiming")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    t.Cable, faults, tell = Cable, [], traceback.print_exc

    def noted():                                        # a page catches its own faults and starts over. Here they count
        faults.append(traceback.format_exc())
        tell()
    traceback.print_exc = noted
    print("SIMULATED light, no Pico is used")
    with t.Both() as b:
        s, end = Stress(b, a.seed), time.time() + 60 * a.minutes
        while time.time() < end:
            s.one()
    print(", ".join(f"{k} {v}" for k, v in s.tally.items()))
    print(f"{len(s.problems)} problems, {len(faults)} faults in the program")
    sys.exit(bool(s.problems or faults))


if __name__ == "__main__":
    main()
