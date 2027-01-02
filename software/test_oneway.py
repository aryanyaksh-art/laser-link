"""Checks sending from one Pico to another that shares no clock with it. No hardware needed. Run: python test_oneway.py"""
import binascii
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import edgecode
import oneway as ow


def hear(words, seed=0):
    """Feed it in uneven pieces, as USB does. -> (messages, listener)"""
    got, r, at = [], np.random.default_rng(seed), 0
    ear = ow.Listener(lambda data, s: got.append(data))
    while at < len(words):
        n = int(r.integers(1, 510))
        ear.take("runs", words[at:at + n])
        at += n
    ear.take("quiet")
    return got, ear


STEADY = {"faster": 0.01, "fastest": 0.004}         # us of wobble, for the settings that need a steady beam


def test_same_numbers_as_the_pico():
    """The listener must undo exactly what the Pico's counter does"""
    lit = np.array([0x8000 | 1000, 2000, 0x8000 | 500])
    on, off = ow.edges(lit)
    assert np.allclose(off - on, [2003 / 125, 1003 / 125]) and np.isclose(on[1] - off[0], 4004 / 125)


def test_sizes():
    for setting in ow.SETTINGS:
        for size in (0, 1, ow.room(setting), ow.room(setting) + 1, 4000):
            m = os.urandom(size)
            air = ow.Air(1, ppm=40, wobble=STEADY.get(setting, 0.02))
            plan = ow.bursts(m, 7, setting, 1)
            assert all(len(p) <= 800 and max(b - a for a, b in p) < 65536 for _, p, _ in plan)
            air.send(plan)
            assert hear(air.runs())[0] == [m], (setting, size)


def test_clock_ratio():
    for setting in ow.SETTINGS:
        for ppm in (-180, -100, -60, 0, 60, 100, 180):
            air = ow.Air(2, ppm=ppm, wobble={"fast": 0.03, "faster": 0.015, "fastest": 0.005}.get(setting, 0.06))
            k = ow.code(setting)
            air.send([("", k.pulses(k.burst([k.blocks.make(i, False, os.urandom(50)) for i in range(3)])), 0)])
            seen = ow.clock_ratio(*ow.edges(air.runs()[1:]), k.step_us)[0] * 1e6
            assert abs(seen - ppm) < 3, (setting, ppm, seen)


def test_repeats_are_ignored_and_the_same_text_twice_is_not():
    air = ow.Air(3, ppm=-60)
    for n in (1, 2, 3):                                                     # back to back, with only the pause between bursts
        air.send(ow.bursts(b"hello", n))
    got, ear = hear(air.runs())
    assert got == [b"hello"] * 3 and not ear.open


def test_kinds():
    got, blocks_, air = [], [], ow.Air(3, ppm=60, wobble=0.02)
    for n, kind in enumerate(ow.KINDS):
        air.send(ow.bursts(b"x" * 500, 9, kind=kind, rounds=2))             # the same number and words: the kind tells them apart
    ear = ow.Listener(lambda data, st: got.append((data, st["kind"])), lambda n, total, parts, kind: blocks_.append((total, len(parts), kind)))
    ear.take("runs", air.runs())
    ear.take("quiet")
    assert got == [(b"x" * 500, k) for k in ow.KINDS] and blocks_ == [(4, i, k) for k in ow.KINDS for i in (1, 2, 3, 4)]
    strange = []                                                            # a kind from a newer version
    ear = ow.Listener(lambda *a: strange.append(a), lambda *a: strange.append(a))
    ear._block(0, True, (5).to_bytes(2, "big") + (3 << 14 | 1).to_bytes(2, "big") + bytes(4))
    assert not strange
    try:
        next(ow.plan(bytes(ow.room("safe") * (ow.MOST_BLOCKS + 1)), 1))
        raise AssertionError("too long, and sent anyway")
    except ValueError:
        pass
    for setting in ow.SETTINGS:
        for size in (0, 1, 153, 460, 5000):
            assert ow.count(size, setting, 2) == len(ow.bursts(bytes(size), 1, setting, 2))


def test_stopping():
    sent = []
    beam = type("Beam", (), {"transmit": lambda self, pulses: sent.append(pulses)})()
    st = ow.Sender(beam).send(bytes(5000), stop=lambda: len(sent) == 4)
    assert len(sent) == 4 and st["flashes"] == sum(map(len, sent))


def test_light_on_at_the_start():
    air = ow.Air(4, ppm=60, lit=True)
    air.send(ow.bursts("héllo 🚀".encode(), 1))
    assert hear(air.runs())[0] == ["héllo 🚀".encode()]


def test_starting_in_the_middle():
    """The listener is switched on part way through: the repeats fill in what it missed"""
    m = os.urandom(1000)
    air = ow.Air(5, ppm=100)
    air.send(ow.bursts(m, 1))
    words, r = air.runs(), np.random.default_rng(5)
    for _ in range(12):
        start = int(r.integers(len(words) * 6 // 10))                       # some of the second round and all of the third are left
        assert hear(words[start:])[0] == [m], start
    assert hear(words[len(words) * 9 // 10:])[0] == []                      # too late: nothing, not a piece of it


def test_times_that_never_reached_the_laptop():
    m = os.urandom(900)
    air = ow.Air(6)
    air.send(ow.bursts(m, 1))
    words, got = air.runs(), []
    ear = ow.Listener(lambda data, s: got.append(data))
    third = len(words) // 3
    ear.take("runs", words[:third // 2])
    ear.take("lost")
    ear.take("runs", words[third // 2 + 700:])
    ear.take("quiet")
    assert got == [m]


def test_other_light_is_never_a_message():
    r = np.random.default_rng(7)
    def nothing(words):
        got, ear = hear(np.asarray(words).astype(np.uint16))
        assert got == [] and not ear.open and not ear.stats["blocks"]
    light = lambda n: np.where(np.arange(n) % 2, 0x8000, 0)
    nothing(r.integers(0, 0x8000, 20000) | light(20000))                    # a hand, a lamp
    nothing(r.integers(600, 1900, 60000) | light(60000))                    # times like real ones, at random
    nothing(r.integers(0, 60, 60000) | light(60000))                        # flicker near the threshold
    nothing(np.where(np.arange(400) % 2, 0xFFFF, 50))                       # the laser held on for aiming
    nothing([])


def test_dimmed_lamps_take_no_time():
    """LED lamps are dimmed by switching them fast, which looks a little like a burst. Working on that would leave no time for messages"""
    r = np.random.default_rng(1)

    def words(us, lit):
        return np.clip(np.round((us * 125 - (3 if lit else 4)) / 2), 0, ow.LONG).astype(int) | (0x8000 if lit else 0)

    for jitter, gap, sway in ((0.05, 0, 0), (0.5, 0, 0), (0.05, 160, 0), (0.5, 160, 0), (3, 160, 0), (0.05, 160, 0.2), (0.2, 100, 0.3)):
        half = 25 * (1 + sway * np.sin(np.arange(4000) / 50))
        dark = np.where(gap and np.arange(4000) % max(gap, 1) == 0, 2000, half)
        lamp = np.column_stack((words(half + r.normal(0, jitter, 4000), 1), words(dark + r.normal(0, jitter, 4000), 0))).ravel()
        got = []
        ear = ow.Listener(lambda data, st: got.append(data))
        t = time.process_time()
        for i in range(0, len(lamp), 510):
            ear.take("runs", lamp[i:i + 510])
        took = time.process_time() - t
        assert took < 8 and not got, (jitter, gap, sway, took)
        air = ow.Air(3)                                 # and a message right after it still arrives
        air.send(ow.bursts(b"after the lamp", 7, "quick"))
        ear.take("quiet")
        ear.take("runs", air.runs())
        ear.take("quiet")
        assert got == [b"after the lamp"]


def test_every_byte_the_same():
    """Flashes that are nearly all alike must not be taken for a lamp"""
    for setting in ow.SETTINGS:
        for message in (b"\0" * 900, b"\xff" * 500, b" "):
            got, air = [], ow.Air(4, ppm=40, wobble=STEADY.get(setting, 0.02))
            air.send(ow.bursts(message, 1, setting, 1))
            ear = ow.Listener(lambda data, st: got.append(data))
            ear.take("runs", air.runs())
            ear.take("quiet")
            assert got == [message], (setting, message[:1])


def test_wrong_pieces_never_make_a_message():
    """Blocks that pass their own check but do not fit together are not shown"""
    ear = ow.Listener(lambda *a: (_ for _ in ()).throw(AssertionError("shown")))
    head = (5).to_bytes(2, "big") + (2).to_bytes(2, "big") + bytes(4)
    ear._block(0, False, head + b"abc")
    ear._block(1, True, head + b"def")                                      # the check of the whole does not match
    ear._block(2 + 170, False, head + b"x")                                       # a number that cannot be
    assert not ear.open and not ear.done


def test_edges_that_bounce():
    """A flash near the threshold can flicker as it starts and ends"""
    m, air, r = os.urandom(300), ow.Air(10, ppm=60), np.random.default_rng(10)
    air.send(ow.bursts(m, 1))
    out = []
    for w in air.runs().tolist():
        n = w & ow.LONG
        if 400 < n < ow.LONG and r.random() < 0.05:                         # 0.3 us of the other kind, just after it began
            out += [(w & 0x8000) | 15, (~w & 0x8000) | 20, (w & 0x8000) | (n - 42)]
        else:
            out.append(w)
    assert hear(np.array(out, np.uint16))[0] == [m]


def test_usb_is_read_while_a_message_is_worked_out():
    read = []
    class Pico:
        def listen(self):
            try:
                for i in range(1000):
                    read.append(i)
                    yield "runs", i
                raise OSError("unplugged")
            finally:
                read.append("stopped")
    source = ow.hear(Pico())
    assert next(source) == ("runs", 0)
    time.sleep(0.2)                                                         # busy
    assert len(read) == 1001 and [v for _, v in (next(source) for _ in range(999))][-1] == 999
    try:
        next(source)
        raise AssertionError("the problem was not passed on")
    except OSError:
        pass


def test_slow_laser():
    """The fast settings work once the listener has learned the laser from the training blocks"""
    for n, slow in enumerate(((2, 2, 0.5), (3, 2, 0.4))):
        m = os.urandom(600)
        air = ow.Air(8 + n, ppm=-50, wobble=0.03, slow=slow)
        air.send(ow.bursts(m, 1, "fast"))
        got, ear = hear(air.runs())
        assert got == [m] and ear.taught, slow
    air = ow.Air(9, ppm=50, wobble=0.03, slow=(3, 3, 0.5))                     # the safe setting needs no training
    air.send(ow.bursts(m, 1))
    assert hear(air.runs())[0] == [m]


def test_the_training_says_what_comes():
    """Then the listener tries that setting only, and goes back to trying all of them if that fails twice"""
    air = ow.Air(12, wobble=0.004)
    air.send(ow.bursts(bytes(900), 1, "faster", 1))
    got, ear = hear(air.runs())
    assert got == [bytes(900)] and ear.told == "faster" and not ear.failed
    air.send([b for b in ow.bursts(bytes(4000), 2, "fast", 2) if b[0] == "message"])        # its training was missed
    got = []
    ear.on_message = lambda data, st: got.append(data)
    ear.take("runs", air.runs())
    ear.take("quiet")
    assert got == [bytes(4000)], ear.stats


def test_a_third_of_the_bursts_lost():
    """Spare parts bring back what is missing, whichever bursts it was in. Repeats could not: a part would be lost all 3 times"""
    r = np.random.default_rng(13)
    for setting, size in (("safe", 9000), ("quick", 9001), ("fastest", 9002)):
        m, air = bytes(size - 500) + r.bytes(400) + bytes(100), ow.Air(13, ppm=40, wobble=STEADY.get(setting, 0.02))
        plan = ow.bursts(m, 1, setting)
        sent = [b for b in plan if b[0] == "message"]
        assert len(plan) == ow.count(size, setting)
        keep = r.permutation(len(sent)) >= len(sent) // 3
        keep[-len(sent) // 3] = False
        air.send([b for b in plan if b[0] != "message"] + [b for b, k in zip(sent, keep) if k])
        got, ear = hear(air.runs())
        assert got == [m] and ear.share == 1, (setting, size)


def test_a_bump_does_not_lose_the_message():
    """For a moment nothing can be read, far longer than PATIENCE. What comes after is still read"""
    r = np.random.default_rng(14)
    for setting in ("fast", "fastest"):
        m, air = r.bytes(9000), ow.Air(14, ppm=40, wobble=STEADY.get(setting, 0.02))
        plan = ow.bursts(m, 1, setting)
        for i in range(ow.TRAINING + 2, ow.TRAINING + 2 + 12):
            plan[i] = "bump", [(int(on), int(on + off)) for on, off in zip(r.integers(50, 120, 200), r.integers(50, 120, 200))], 0
        air.send(plan, 1000)
        assert hear(air.runs())[0] == [m], setting


def moved(setting, before, now):
    """-> (what the listener hears of a long message at the safe setting, a laser that is moved, and a message at this setting; that message)"""
    m, out = np.random.default_rng(16).bytes(200), []
    for number, message, s, slow in ((1, bytes(900), "safe", before), (2, m, setting, now)):
        air = ow.Air(16 + number, ppm=40, wobble=0.004, slow=slow)
        air.send(ow.bursts(message, number, s), 1000)
        out += air.runs().tolist() + [0x7FFF]
    return np.array(out, np.uint16), m


def test_a_laser_that_was_moved_between_messages():
    """It switches differently now. What the message before it taught must not be mixed with the new training: then nothing could be read"""
    for setting in ("fast", "faster", "fastest"):
        for before, now in ((None, (3, 2, 0.4)), ((3, 2, 0.4), None), ((3, 2, 0.4), (2, 2, 0.5)), ((2, 2, 0.5), (3, 2, 0.4))):
            runs, m = moved(setting, before, now)
            assert hear(runs)[0] == [bytes(900), m], (setting, before, now)


def test_listening_from_the_middle():
    """A slow laser can only be understood after training, so a long message is trained for again and again"""
    usual, ow.AFRESH = ow.AFRESH, 40
    m = np.random.default_rng(15).bytes(12000)
    plan, air = ow.bursts(m, 1, "fast"), ow.Air(15, ppm=40, wobble=0.014, slow=(5, 4, 0.4))
    assert len(plan) == ow.count(len(m), "fast") and sum(b[0] == "training" for b in plan) > ow.TRAINING
    air.send(plan[ow.TRAINING + 10:])
    ow.AFRESH = usual
    assert hear(air.runs())[0] == [m]


def test_speed_is_counted_honestly():
    for setting in ("safe", "fast"):
        m = bytes(1000)
        plan = ow.bursts(m, 1, setting, 3)
        air = sum(us for *_, us in plan)
        real = sum(p for _, pulses, _ in plan for _, p in pulses) * 0.2
        assert abs(air - real) < 1 * len(plan), (air, real)


KINDS = ("safe", 0.02), ("safe", 0.06), ("quick", 0.02), ("quick", 0.06), ("fast", 0.02), ("faster", 0.01), ("fastest", 0.004)      # setting, wobble in us


def trial(a):
    setting, ppm, drift, wobble, loss, seed = a
    r = np.random.default_rng([seed, ppm + 1000, int(loss * 1000)])
    air, sent = ow.Air([seed, 1], ppm, drift, wobble, loss, lit=seed % 2), []
    for n in range(5):                                                      # some back to back, some after a while
        sent.append(r.bytes(int(r.integers(1, 1200))))
        if n % 2:
            air.wait(r.uniform(0, 3e5))
        air.send(ow.bursts(sent[-1], n, setting))
    got, ear = hear(air.runs(), seed)
    assert all(g in sent for g in got), "wrong data accepted"
    assert len(got) == len({sent.index(g) for g in got}), "a repeat was shown"
    return sum(s in got for s in sent), ear.stats["bursts"], ear.stats["unread"]


class Coin(ow.Listener):
    """The listener with only the decoding replaced: it can read the good bursts, if it tries the right setting"""
    sent, good = "fast", True

    def _try(self, setting, on, off):
        if self.good and setting == self.sent:
            self.like = setting
            return True
        return False


def test_a_poor_beam_is_never_given_up():
    """It used to skip 4 of 5 bursts after 6 bad ones, and lost messages that the light did carry"""
    r, on = np.random.default_rng(16), np.arange(100) * 20.0
    def read(ear, good):
        ear.good = good
        ok = ear._read(on, on + 12)
        ear.failed = 0 if ok else ear.failed + 1
        return ok
    ear = Coin(lambda *a: None)
    ear.told = ear.like = "fast"
    bursts = r.random(2000) < 0.1
    assert sum(read(ear, x) for x in bursts) == bursts.sum()
    for then in ("quick", "faster", "fastest"):                             # the sender changed it, and its training was missed
        ear.failed, ear.told, ear.like, ear.sent = ow.PATIENCE + 1, "fast", "fast", then
        assert any(read(ear, True) for _ in range(9)), then


def test_rounds_are_really_sent():
    """There are only so many different spares. After those it starts again, and does not stop early"""
    for total in (1, 2, 85, 86, 400):
        for rounds in (1, 2, 3, 5, 10):
            assert sum(n for _, _, n in ow._steps(total, "safe", rounds)) == rounds * total, (total, rounds)
    m = os.urandom(153 * 4)
    assert ow.bursts(m, 1, "safe", 5)[:6] == ow.bursts(m, 1, "safe", 3)[:6]


def blocks_of(m, setting, which):
    """Blocks of this message as the listener gets them, without light: [(number, is it the last, data)]"""
    size = ow.room(setting)
    parts = [m[i:i + size] for i in range(0, len(m), size)]
    head, more = (7).to_bytes(2, "big") + len(parts).to_bytes(2, "big") + binascii.crc32(m).to_bytes(4, "big"), ow.spare.make(parts)
    return [(i, i == len(parts) - 1, head + (parts[i] if i < len(parts) else more(i - len(parts)))) for i in which]


def test_a_length_that_cannot_be_known():
    """These bytes leave the check at 0, so it fits any number of zeros after them. Then nothing is shown until the last part itself comes"""
    m, got = b"\xff" * 4 + bytes(296), []
    ear = ow.Listener(lambda data, st: got.append(data))
    for b in blocks_of(m, "safe", (0, 2, 3)):
        ear._block(*b)
    assert not got
    ear._block(*blocks_of(m, "safe", (1,))[0])
    assert got == [m]


def test_sent_again_with_another_setting():
    """Parts of two sizes never make a wrong message, and never stop the listener"""
    m = np.random.default_rng(17).bytes(300)
    for first, then in (((2,), (3, 0)), ((0,), (2, 3)), ((1,), (0, 2, 3)), ((2,), (1, 0, 1))):
        got, ear = [], ow.Listener(lambda data, st: got.append(data))
        for b in blocks_of(m, "safe", first) + blocks_of(m, "fast", then):
            ear._block(*b)
        assert got == [m], (first, then)


def test_many_messages_are_all_counted():
    ear = ow.Listener(lambda *a: None)
    for n in range(100):
        number, last, data = blocks_of(b"hello", "safe", (0,))[0]
        ear._block(number, last, n.to_bytes(2, "big") + data[2:])
    assert ear.stats["messages"] == 100


def test_send_again_after_auto_is_all_safe():
    """Somebody asks for it because it did not arrive, so the fast try did not work"""
    class Beam:
        def transmit(self, pulses):
            self.sent.append(pulses)
    beam, message = Beam(), os.urandom(5000)
    sender = ow.Sender(beam)
    usual, time.sleep = time.sleep, lambda s: None
    try:
        beam.sent = []
        sender.send(message, ow.AUTO)
        assert len(beam.sent) == ow.count(len(message), ow.AUTO) != ow.count(len(message), "safe")
        beam.sent = []
        sender.send(message, ow.AUTO, again=True)
        assert beam.sent == [b[1] for b in ow.bursts(message, sender.number, "safe")]
    finally:
        time.sleep = usual


def test_auto():
    """A fast try first, and spare parts at the safe setting. A steady beam is done after the first, and any other still gets everything"""
    for size in (0, 1, 100, 153 * ow.SHORT, 20000):
        assert len(ow.bursts(bytes(size), 1, ow.AUTO)) == ow.count(size, ow.AUTO), size
    assert ow.bursts(b"short", 1, ow.AUTO) == ow.bursts(b"short", 1, "safe"), "a fast try gains nothing here"
    message = os.urandom(ow.room(ow.AUTO) * 40 + 9)
    plan, safe = ow.bursts(message, 1, ow.AUTO), ow.bursts(message, 1, "safe")
    assert sum(b[2] for b in plan) < 1.02 * sum(b[2] for b in safe), "more light than the safe setting"
    fast = ow.TRAINING + 11
    for wobble, seen in ((0.014, plan[:fast]), (0.15, plan), (0.014, plan[:fast - 4] + plan[fast:fast + 14])):     # the last one: each fills the other's holes
        got, air = [], ow.Air(3, ppm=40, wobble=wobble)
        ear = ow.Listener(lambda data, stats: got.append(data))
        air.send(seen)
        ear.take("runs", air.runs())
        ear.take("quiet")
        assert got == [message], wobble


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
    seeds = 6 if "--long" in sys.argv else 1
    cases = [(s, ppm, drift, w, loss) for s, w in KINDS for loss in (0, 0.01, 0.02)
             for ppm, drift in ((0, 0), (60, 2), (-60, -2), (100, 2), (-100, -2))]
    jobs = [(*c, s) for c in cases for s in range(seeds)]
    with ProcessPoolExecutor(min(8, os.cpu_count())) as ex:
        out = list(ex.map(trial, jobs))
    for s, w in KINDS:
        for loss in (0, 0.01, 0.02):
            rows = [o for j, o in zip(jobs, out) if (j[0], j[3], j[4]) == (s, w, loss)]
            n, bursts, unread = np.sum(rows, 0)
            print(f"   {s:7} {w * 1000:.0f} ns wobble, {loss:.0%} lost: {n} of {5 * len(rows)} messages arrive, {unread} of {bursts} bursts not read")
    assert all(n == 5 for n, *_ in out), [j for j, o in zip(jobs, out) if o[0] < 5]
    print("ok   messages arrive with clocks up to 100 ppm apart")
