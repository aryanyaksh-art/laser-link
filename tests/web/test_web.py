"""Checks that the web page's code gives the same answers as the Python. Needs Node and Pillow. Run: python test_web.py (--long for more)

Python makes the questions, answers them itself, and asks the page's own files the same. Only then does it compare."""
import binascii
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from unittest import mock

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import edgecode
import listen_page
import oneway as ow
import picture
import send_page
import spare
from test_oneway import KINDS, blocks_of, moved

LONG = "--long" in sys.argv


class Page:
    """The page's code, running in Node"""

    def __init__(self):
        self.p = subprocess.Popen(["node", os.path.join(HERE, "answers.cjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def ask(self, job, **q):
        plain = lambda v: v.tolist() if hasattr(v, "tolist") else v
        self.p.stdin.write(json.dumps({"job": job, **q}, default=plain) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())


@lru_cache(None)
def page():
    """One for each process that this runs in"""
    return Page()


def test_sends_the_same_pulses(setting):
    r, n = np.random.default_rng(1), 0
    for size in (0, 1, 2, 50, ow.room(setting), ow.room(setting) + 1, 3 * ow.room(setting), 1000, 4000, 90000):      # the last one is trained for again on the way
            m, number, rounds, kind = r.bytes(size), int(r.integers(65536)), int(r.integers(1, 7)) if size < 9000 else 3, ow.KINDS[n % 3]
            random, real = [], os.urandom
            os.urandom = lambda k: random.append(real(k)) or random[-1]
            try:
                plan = ow.bursts(m, number, setting, rounds, kind)
            finally:
                os.urandom = real
            many, got = page().ask("send", message=m.hex(), number=number, setting=setting, rounds=rounds, kind=kind, random=[x.hex() for x in random])
            assert [g[:2] for g in got] == [[k, [list(x) for x in p]] for k, p, _ in plan] and many == len(plan), (setting, size)
            assert np.allclose([g[2] for g in got], [us for *_, us in plan], rtol=1e-12)
            n += len(plan)
            assert setting == ow.AUTO or sum(g[0] == "message" for g in got) >= rounds * max(1, math.ceil(size / ow.room(setting))) / ow.per_burst(setting)
            assert size < 90000 or setting in ("safe", ow.AUTO) or sum(b[0] == "training" for b in plan) > ow.TRAINING
    return f"{n} bursts identical"


def hurt(r, on, off, kind):
    """One way for a burst to be damaged"""
    keep = np.ones(len(on), bool)
    if kind == "lost":
        keep = r.random(len(on)) > r.choice([0.01, 0.02, 0.05, 0.1])
    elif kind == "blocked":
        a = int(r.integers(len(on)))
        keep[a:a + int(r.integers(3, 60))] = False
    elif kind == "start and end cut":
        keep[:int(r.integers(0, 20))] = False
        keep[len(on) - int(r.integers(0, 20)):] = False
    on, off = on[keep], off[keep]
    if kind == "false":
        k = np.sort(r.choice(len(on) - 1, max(1, len(on) // 50), False))
        a = off[k] + 3
        on, off = np.sort(np.append(on, a)), np.sort(np.append(off, a + r.uniform(3, 9, len(a))))
    return on, off


DAMAGE = ("none", "lost", "blocked", "start and end cut", "false")


WOBBLE = {"safe": (0.02, 0.06, 0.15, 0.25), "quick": (0.02, 0.05, 0.08), "fast": (0.01, 0.02, 0.03, 0.045),
          "faster": (0.005, 0.01, 0.02, 0.03), "fastest": (0.002, 0.005, 0.009, 0.015)}


def test_reads_damaged_bursts_the_same(setting, damage):
    r, same, total, part, none = np.random.default_rng(2), 0, 0, 0, 0
    k = ow.code(setting)
    for i in range(60 if LONG else 10):
        n = int(r.integers(1, 4))
        burst = k.burst([k.blocks.make(j, j == n - 1, r.bytes(int(r.integers(8, k.payload + 1)))) for j in range(n)])
        on, off = hurt(r, *(t + r.normal(0, r.choice(WOBBLE[setting]), len(t)) for t in k.times(burst)), damage)
        got, rebuilt = k.decode(on, off, i % 2 == 1)
        answer = [[[j, last, data.hex()] for j, (last, data) in got.items()], rebuilt]
        same += page().ask("decode", step=ow.SETTINGS[setting], parity=ow.REPAIR, on=on, off=off, level=i % 2 == 1) == answer
        total, part, none = total + 1, part + (0 < len(got) < n), none + (not got)
    assert same == total, f"{same} of {total}"
    return f"{total} bursts read the same: {total - part - none} whole, {part} in part, {none} not at all"


def test_same_numbers_along_the_way(seed=5):
    with mock.patch("os.urandom", np.random.default_rng(seed).bytes):
        same_numbers()


def same_numbers():
    for seed, slow in enumerate((None, (2, 2, 0.5), (3, 2, 0.4))):
        air = ow.Air(20 + seed, ppm=70, wobble=0.03, slow=slow)
        air.send([("", k.pulses(k.burst([k.blocks.make(0, True, os.urandom(50))])) , 0) for k in [ow.code("safe")]])
        runs = air.runs()[1:]
        on, off = ow.edges(runs)
        assert np.allclose(page().ask("edges", runs=runs), (on, off), atol=1e-6)
        flicker = np.insert(runs, 9, [runs[9] & 0x8000 | 15, ~runs[9] & 0x8000 | 20])
        assert np.allclose(page().ask("edges", runs=flicker), ow.edges(flicker), atol=1e-6)
        for step in (0.05, 0.2, 1.0):
            assert np.allclose(page().ask("ratio", on=on, off=off, step=step), ow.clock_ratio(on, off, step), atol=1e-9)
    ear = ow.Listener(lambda *a: None)
    air = ow.Air(30, wobble=0.03, slow=(3, 2, 0.4))
    air.send(ow.bursts(b"x", 1, "fast", 1)[:ow.TRAINING])
    ear.take("runs", air.runs())
    ear.take("quiet")
    ear._learn()
    runs = ear.known[-12:]
    mine = edgecode.EdgeFix().learn(runs)
    slow, longer, line, a, b = page().ask("learn", runs=[[x.tolist() for x in run] for run in runs], on=on, off=off)
    assert len(runs) >= 7 and bool(slow) == bool(mine.slow) and line == (mine.line is not None)
    # many answers are about equally good, and the last digit decides which one the search ends at. So: is the page's as good,
    # and does it then correct a burst the way Python does with that answer?
    if slow:
        its = edgecode.EdgeFix(slow)
        its.longer = float(np.median(np.concatenate([(lambda x, y: y - x - (d - c))(*its(p, q)) for p, q, c, d in runs])))
        assert abs(longer - its.longer) < 1e-9 and np.abs(np.array([a, b]) - its(on, off)).max() < 1e-6
        assert its.spread(runs) < 1.02 * mine.spread(runs), (its.spread(runs), mine.spread(runs))


def note_all():
    """-> (a Python listener, the list of everything it says)"""
    said = []
    ear = ow.Listener(lambda data, s: said.append(["message", data.hex(), s["number"], s["blocks"], s["kind"]]),
                      lambda n, total, parts, kind: said.append(["block", n, total, list(parts), kind, ear.share, binascii.crc32(b"".join(parts.values()))]))
    return ear, said


def test_fills_holes_the_same(setting):
    """Parts and spares of a message, in any order, also twice, and some of them nonsense"""
    r, whole, n = np.random.default_rng(ow.NAMES.index(setting)), 0, 0
    size = ow.room(setting)
    for total in (1, 2, 3, 20, 84, 85, 86, 171, 260):
        for ends in ("random", "zeros", "all zeros", "wrong"):
            m = r.bytes(size * total - int(r.integers(0, size)))
            m = m[:-50] + bytes(50) if ends == "zeros" else bytes(len(m)) if ends == "all zeros" else m
            parts = [m[i:i + size] for i in range(0, len(m), size)]
            one, head = spare.make(parts), bytes([0, 7]) + (1 << 14 | total).to_bytes(2, "big") + binascii.crc32(m).to_bytes(4, "big")
            blocks = [(int(i), bool(i == total - 1), head + (parts[i] if i < total else one(int(i) - total))) for i in r.integers(0, total + min(spare.most(total), 2 * total), 2 * total)]
            if ends == "wrong":
                blocks.insert(int(r.integers(total)), (total, False, head + r.bytes(size)))
            blocks.append((total + spare.most(total), False, head + bytes(size)))                # a number that cannot be
            ear, said = note_all()
            for b in blocks:
                ear._block(*b)
            its = page().ask("hear", blocks=[(i, last, data.hex()) for i, last, data in blocks])["said"]
            assert its == said, (total, ends)
            whole, n = whole + any(s[0] == "message" for s in said), n + 1
    return f"{n} messages, {whole} of them whole"


def test_odd_messages_the_same():
    """A last part whose length the check cannot tell, and a message sent again in parts of another size, in any order"""
    r, whole, n = np.random.default_rng(21), 0, 0
    def both(m, blocks):
        nonlocal whole, n
        ear, said = note_all()
        for b in blocks:
            ear._block(*b)
        its = page().ask("hear", blocks=[(i, last, data.hex()) for i, last, data in blocks])
        assert its["said"] == said and its["stats"] == ear.stats, n
        for s in said:
            assert s[0] != "message" or s[1] == m.hex()
        whole, n = whole + any(s[0] == "message" for s in said), n + 1
        return said
    for zeros in (1, 20, 296, 600):
        m = b"\xff" * 4 + bytes(zeros)                                       # leaves the check at 0, so any number of zeros after it fits
        total = -(-len(m) // ow.room("safe"))
        for _ in range(10):
            both(m, blocks_of(m, "safe", r.permutation(3 * total).tolist()))
    both(b"\xff" * 4 + bytes(296), blocks_of(b"\xff" * 4 + bytes(296), "safe", (0, 2, 3)))
    assert whole == 40, whole                                               # all but the last, which never got its last part
    for _ in range(150):
        m = r.bytes(int(r.integers(1, 1200)))
        a, b = (ow.NAMES[i] for i in r.permutation(5)[:2])
        some = [blocks_of(m, s, r.integers(0, 3 * -(-len(m) // ow.room(s)), int(r.integers(1, 12))).tolist()) for s in (a, b, a)]
        both(m, sum(some, []))
    return f"{n} messages, {whole} of them whole, none wrong"


def listen_both(words, seed):
    """The same light and dark times, in the same uneven pieces, to both listeners. -> (Python's answers, the page's)"""
    r, pieces, at = np.random.default_rng(seed), [], 0
    while at < len(words):
        n = int(r.integers(1, 510))
        pieces.append(words[at:at + n].tolist())
        at += n
        if r.random() < 0.01:
            pieces.append("lost")
    pieces.append("quiet")
    ear, said = note_all()
    for p in pieces:
        ear.take(p) if isinstance(p, str) else ear.take("runs", np.array(p, np.uint16))
    return {"said": said, "stats": ear.stats, "taught": ear.taught, "clock": ear.clock}, page().ask("hear", pieces=pieces)


def test_hears_the_same(n, loss):
    """Whole messages through the simulated air: clocks apart, flashes lost, a blocked beam, a slow laser, pieces lost on USB"""
    setting, wobble = KINDS[n % len(KINDS)]
    r = np.random.default_rng([n, int(loss * 100)])
    air = ow.Air([n, int(loss * 100)], float(r.uniform(-120, 120)), 2, wobble, loss, lit=n % 2, slow=(2, 2, 0.5) if n % 3 == 2 else None)
    for number in range(3):
        plan = ow.bursts(r.bytes(int(r.integers(1, 900))), number, setting, kind=ow.KINDS[(n + number) % 3])
        air.send(plan)
        if number == 1:                                                     # a card in the beam for a while
            for side in (air.on, air.off):
                a = len(side) - len(plan) // 2
                side[a] = side[a][:len(side[a]) // 2]
    mine, its = listen_both(air.runs(), n)
    assert its["said"] == mine["said"] and its["stats"] == mine["stats"] and its["taught"] == mine["taught"], (mine["stats"], its["stats"])
    assert (its["clock"] is None) == (mine["clock"] is None) and abs((its["clock"] or 0) - (mine["clock"] or 0)) < 2e-7
    whole = sum(s[0] == "message" for s in mine["said"])
    return f"{mine['stats']['bursts']} bursts, {mine['stats']['unread']} not read, {whole} of 3 messages whole on both"


def test_a_bumped_laser_to_both(setting):
    """For a moment nothing can be read, far longer than PATIENCE. Then some of the bursts are tried, and both pick the same ones"""
    r, air = np.random.default_rng(14), ow.Air(14, ppm=40, wobble=0.004)
    plan = ow.bursts(r.bytes(15000), 1, setting)
    for i in range(ow.TRAINING + 2, ow.TRAINING + 2 + 23):
        plan[i] = "bump", [(int(on), int(on + off)) for on, off in zip(r.integers(50, 120, 200), r.integers(50, 120, 200))], 0
    air.send(plan, 1000)
    mine, its = listen_both(air.runs(), 2)
    assert its["said"] == mine["said"] and its["stats"] == mine["stats"], (mine["stats"], its["stats"])
    assert mine["said"][-1][0] == "message" and mine["stats"]["unread"] >= 20
    return f"{mine['stats']['unread']} bursts not read, and the message whole on both"


def test_a_laser_that_was_moved_to_both(setting):
    """Between two messages, so that it switches differently. Neither mixes the old lesson with the new one"""
    for before, now in ((None, (3, 2, 0.4)), ((3, 2, 0.4), (2, 2, 0.5))):
        runs, m = moved(setting, before, now)
        mine, its = listen_both(runs, 2)
        assert its["said"] == mine["said"] and its["stats"] == mine["stats"], (mine["stats"], its["stats"])
        assert mine["stats"]["messages"] == 2, (setting, before, now, mine["stats"])


def test_a_third_lost_both_ways(setting, kind):
    """Python sends and the page listens, then the other way round, with 30% of the message's bursts lost on the way"""
    r, room, notes = np.random.default_rng([[*ow.NAMES, ow.AUTO].index(setting), ow.KINDS.index(kind)]), ow.room(setting), []
    inside = r.bytes(90000 if setting in ("fast", "fastest") else 20000 if setting == ow.AUTO else 9000)                  # the long one is trained for again on the way
    m = {"text": ("Hello \u00e9 \U0001F680 " * 300).encode(), "file": send_page.file_message("a.bin", inside), "picture": packed_by_python("photo", room)[0]}[kind]
    random = [r.bytes(ow.room("safe")) for _ in range(200)]
    theirs = page().ask("send", message=m.hex(), number=8, setting=setting, rounds=ow.ROUNDS, kind=kind, random=[x.hex() for x in random])[1]
    for sender, plan in (("Python", ow.bursts(m, 7, setting, kind=kind)), ("page", [(what, [tuple(p) for p in pulses], us) for what, pulses, us in theirs])):
        sent = [i for i, b in enumerate(plan) if b[0] == "message"]
        assert len(inside) < 90000 or kind != "file" or len(plan) - len(sent) > ow.TRAINING
        gone = set(r.permutation(sent)[:round(0.3 * len(sent))].tolist())
        air = ow.Air(9, ppm=40, wobble=0.004)
        air.send([b for i, b in enumerate(plan) if i not in gone])
        ear, said = note_all()
        if sender == "Python":
            said = page().ask("hear", pieces=[air.runs().tolist(), "quiet"])["said"]
        else:
            ear.take("runs", air.runs())
            ear.take("quiet")
        whole = [s for s in said if s[0] == "message"]
        assert [(s[1], s[4]) for s in whole] == [(m.hex(), kind)], (sender, len(whole))
        notes.append(f"{sender} sent {len(sent)} bursts and {len(gone)} were lost")
    return f"{len(m)} bytes whole: " + ", ".join(notes)


def test_other_light_is_nothing_to_both():
    r, light = np.random.default_rng(7), lambda n: np.where(np.arange(n) % 2, 0x8000, 0)
    for words in (r.integers(600, 1900, 20000) | light(20000), r.integers(0, 60, 20000) | light(20000), r.integers(0, 0x8000, 9000) | light(9000)):
        mine, its = listen_both(words.astype(np.uint16), 1)
        assert mine["said"] == its["said"] == [], its


def noisy(w, h, seed=0):
    return Image.fromarray(np.random.default_rng(seed).integers(0, 256, (h, w, 3), np.uint8))


PLANET = os.path.join(HERE, "..", "..", "docs", "images", "planet.png")
PICTURES = {"photo": PLANET, "noise": noisy(640, 480), "tall": noisy(10, 3000), "odd": noisy(333, 501), "just over": noisy(800, 593), "one dot": noisy(1, 1), "plain": Image.new("RGB", (300, 200), (255, 0, 0)),
            "stripes": Image.fromarray(np.tile(np.array([[[255] * 3, [0] * 3, [255, 0, 0], [0, 0, 255]]], np.uint8), (160, 40, 1)))}


def packed_by_python(name, room):
    """-> (the message, the size of the picture, what it looked like at each size that was tried)"""
    sizes, wanted, resize, jpeg = {}, [], Image.Image.resize, picture._jpeg
    def see_resize(im, size, *a, **kw):
        wanted[:] = size
        return resize(im, size, *a, **kw)
    def see_jpeg(im, quality):
        sizes["x".join(map(str, [*im.size, *wanted]))] = np.dstack((np.asarray(im), np.zeros(im.size[::-1], np.uint8))).tobytes().hex()
        return jpeg(im, quality)
    im = PICTURES[name]
    im = (Image.open(im) if isinstance(im, str) else im).convert("RGB")
    with mock.patch.object(Image.Image, "resize", see_resize), mock.patch.object(picture, "_jpeg", see_jpeg):
        return picture.pack(im, room), im.size, sizes


def test_packs_pictures_the_same(name):
    """The same pixels give the same message, byte for byte"""
    for setting in ow.SETTINGS:
        room = ow.room(setting)
        mine, (w, h), sizes = packed_by_python(name, room)
        assert page().ask("pack", width=w, height=h, sizes=sizes, room=room) == mine.hex(), setting
    return f"{len(mine)} bytes, {len(sizes)} sizes tried"


def test_draws_pictures_the_same():
    """Whole, with pieces missing, and with pieces that are nonsense: the same JPEG, byte for byte"""
    r, n, nothing = np.random.default_rng(3), 0, 0
    def same(parts, total):
        nonlocal n, nothing
        mine = picture.draw(parts, total)
        assert page().ask("draw", parts=[[i, p.hex()] for i, p in parts.items()], total=total) == (mine and [mine[0].hex(), mine[1]]), (total, list(parts))
        n, nothing = n + 1, nothing + (mine is None)
    for name in PICTURES:
        for setting in ("safe", "fastest"):
            room = ow.room(setting)
            m = packed_by_python(name, room)[0]
            parts = [m[i:i + room] for i in range(0, len(m), room)]
            for keep in {1, len(parts) // 4 or 1, len(parts) // 2 or 1, len(parts)}:
                same({int(i): parts[i] for i in r.permutation(len(parts))[:keep]}, len(parts))
            broken = dict(enumerate(parts))
            i = int(r.integers(len(parts)))
            broken[i] = broken[i][:3] + r.bytes(room - 3)
            same(broken, len(parts))
    for quality in range(0, 97):
        same({0: bytes([quality, 3, 2, 0, 0, 255]) + bytes(50)}, 2)
    for _ in range(200):
        total = int(r.integers(1, 9))
        same({i: r.bytes(int(r.integers(0, 150))) for i in range(total)}, total)
    return f"{n} the same, {nothing} of them no picture"


def test_files_are_the_same():
    r = np.random.default_rng(4)
    names = ["a.txt", "no ending", ".hidden", "..a.b", "a.", "C:\\x\\y.pdf", "/etc/passwd", "x" * 300 + ".jpeg", "\u00e9" * 100 + ".\u00e9" + "z" * 30, "\U0001F680" * 40 + ".png", "two\nlines.txt", ""]
    for name in names:
        data = r.bytes(int(r.integers(0, 400)))
        mine = send_page.file_message(name, data)
        assert page().ask("file", name=name, data=data.hex()) == mine.hex(), name
    bad = ["../../evil.exe", "con", "CON.txt", "com1.x", "console.txt", "a<b>|?*.txt", " . dots . ", "...", "", "\u202egpj.exe", "nul\0.txt", "x\x7f", "\u00fc.txt", "\ufeffbom"]
    for message in [bytes([len(b.encode())]) + b.encode() + b"inside" for b in bad] + [b"", b"\x05ab", b"\x03\xff\xfe\x41rest"] + [r.bytes(60) for _ in range(200)]:
        name, inside = listen_page.read_file(message)
        assert page().ask("open", message=message.hex()) == [name, inside.hex()], message
    for total in (1, 7, 300, 301, 6537):
        parts = np.flatnonzero(r.random(total) < 0.4).tolist()
        at = np.arange(total) * min(total, listen_page.CELLS) // total
        there = np.bincount(at[parts], minlength=at[-1] + 1)
        assert page().ask("squares", parts=parts, total=total) == "".join(map(str, 9 * there // np.bincount(at))), total


CASES = {
    test_sends_the_same_pulses: [(s,) for s in [*ow.SETTINGS, ow.AUTO]],
    test_reads_damaged_bursts_the_same: [(s, d) for s in ow.SETTINGS for d in DAMAGE],
    test_same_numbers_along_the_way: [()],
    test_fills_holes_the_same: [(s,) for s in ow.SETTINGS],
    test_hears_the_same: [(n, loss) for n in range(len(KINDS) * (6 if LONG else 1)) for loss in (0, 0.02, 0.05)],
    test_a_bumped_laser_to_both: [(s,) for s in ow.NAMES[1:]],
    test_a_laser_that_was_moved_to_both: [(s,) for s in ow.NAMES[1:]],
    test_a_third_lost_both_ways: [(s, k) for s in [*ow.SETTINGS, ow.AUTO] for k in ow.KINDS],
    test_other_light_is_nothing_to_both: [()],
    test_packs_pictures_the_same: [(name,) for name in PICTURES],
    test_draws_pictures_the_same: [()],
    test_files_are_the_same: [()],
    test_odd_messages_the_same: [()],
}


def run(job):
    name, a = job
    start = time.time()
    try:
        return True, globals()[name](*a) or "", time.time() - start
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:600], time.time() - start


if __name__ == "__main__":
    jobs = [(t.__name__, a) for t, cases in CASES.items() for a in cases]
    bad = 0
    with ProcessPoolExecutor(min(8, os.cpu_count())) as ex:
        for (name, a), (ok, note, took) in zip(jobs, ex.map(run, jobs)):
            bad += not ok
            print("ok  " if ok else "FAIL", name, *a, f"({took:.0f} s)", note, flush=True)
    sys.exit(f"{bad} failed" if bad else 0)
