"""One Pico sends, another one on another laptop listens. Nothing goes back, so the sender never knows what arrived.

python oneway.py aim                 holds the sender's laser on, for aiming. Ctrl+C turns it off
python oneway.py listen              shows the sensor's voltage and every message that arrives
python oneway.py send "hello"        sends a message (--setting fast is faster, --rounds 5 repeats it more)

With two Picos on one laptop, say which is which: --port COM5

How the receiver manages without help from the sender:
- It times every stretch of light and dark, all the time, so it cannot miss the start of a burst. 0.5 ms of dark ends one.
- The two Picos' clocks differ a little. Every edge was sent on a time grid, so the receiver tries clock ratios and keeps the
  one that lines the edges up best (clock_ratio).
- Every block says which message it belongs to, its number, how many there are, and a check of the whole message. So blocks
  can come in any order and any number of times, and only a whole, checked message counts.
- The sender repeats every message a few times, because the receiver cannot ask for what it missed.
- Training blocks are ordinary blocks. Once the receiver has read a burst it knows exactly what was sent, and learns from
  that how the laser switches. Only the faster settings need it.
"""
import argparse
import binascii
import collections
import math
import os
import queue
import sys
import threading
import time

import numpy as np

import blocks
import codec
import edgecode
import finer
import spare
from link import OldFiles

# step sizes in edgecode.STEPS, or below 0 how often finer.py halves 0.2 us. In simulation, good up to about 200, 60, 35, 20 and 9 ns of wobble
SETTINGS = {"safe": 5, "quick": 2, "fast": 0, "faster": -1, "fastest": -2}
NAMES = list(SETTINGS)
AUTO = "auto"               # for the sender: the message once at FIRST, for a steady beam, and its spare parts at the safe setting, for any other
FIRST = "faster"            # its blocks have room for the parts of the safe setting, so each can fill the holes of the other
ROUNDS = 3                  # light for each message, in times what it takes to send it once. After the first time come spare parts (spare.py)
PER_BURST = 3               # blocks per burst. finer.py has its own number
REPAIR = blocks.MORE        # repair bytes per block. Nobody can report a bad beam, so it is always the larger amount
HEAD = 8                    # bytes at the start of every block: message number (2), its kind (2 bits), blocks in it (14 bits), check of the whole message (4)
KINDS = "text", "file", "picture"
MOST_BLOCKS = (1 << 14) - 1
SHORT = 30                  # blocks. Shorter messages gain nothing from a fast first try
TRAINING = 8                # training bursts of one block in front of each message, for the settings that need them
AFRESH = 250                # bursts, about 4 s, after which a long message is trained for again. Somebody may have bumped the laser
PAUSE = 5000                # ticks of dark after a burst: 1 ms
WIDEST = 2e-4               # the clocks may differ by this much. Two Picos are usually within 0.00006
CYCLE_US = 1 / 125          # the listening Pico's own clock
LONG = 0x7FFF               # the longest time it reports
MOST_RUNS = 6000            # more light and dark times than this in one burst is noise
MOST_FLASHES = 850          # a burst has at most 800
VARIED = 5                  # us. The flashes of a burst differ by 7 or more, even if every byte is the same. A dimmed lamp's do not
PATIENCE = 6                # unreadable bursts in a row, after which only the likely setting is tried, and every 3rd time another one. It may be a lamp
BEHIND = 20000              # lines from the Pico that may wait to be worked out, about 20 MB
FORGET = 64                 # messages to remember, so that their repeats are ignored


def code(setting):
    step = SETTINGS[setting]
    return edgecode.get(step, REPAIR) if step >= 0 else finer.get(-step, REPAIR)


def per_burst(setting):
    return max(PER_BURST, code(setting).group)


def room(setting):
    """Bytes of the message in each block"""
    return code("safe" if setting == AUTO else setting).payload - HEAD


# --- sending ---
def _rounds(total, rounds):
    """-> [(number of the first block, blocks)] for each round: first the message itself, then as many spares. When there are no new
    spares left, it starts again with the message"""
    left, all_, at, out = math.ceil(rounds * total - 1e-9), min(total + spare.most(total), 1 << 15), 0, []
    while left > 0:
        n = min(left, total, all_ - at)
        out.append((at, n))
        left, at = left - n, (at + n) % all_
    return out


def _trained(k):
    """Does this setting need to know how the laser switches?"""
    return k.fine is not None or k.step < 4


def _steps(total, setting, rounds):
    """-> [(setting, number of the first block, blocks)] for a message of this many blocks"""
    auto, out = setting == AUTO, []
    for i, (first, n) in enumerate(_rounds(total, rounds)):
        if total == 1:                                      # its spares would all be the same. This way programs from before spare.py read it too
            first = 0
        out.append(((FIRST if i == 0 and total >= SHORT and rounds > 1 else "safe") if auto else setting, first, n))
    if out[0][0] != out[-1][0]:                             # the fast try saved this much light. It goes into sending some parts once more
        out.append(("safe", 0, max(0, int(0.42 * total) - 10)))
    return out


def count(size, setting="safe", rounds=ROUNDS):
    """How many bursts a message of this many bytes takes"""
    out = collections.Counter()
    for s, _, n in _steps(max(1, -(-size // room(setting))), setting, rounds):
        out[s] += -(-n // per_burst(s))
    return sum(n + TRAINING * -(-n // AFRESH) * _trained(code(s)) for s, n in out.items())


def plan(message, number, setting="safe", rounds=ROUNDS, kind="text"):
    """Gives (what it is, pulses, us in the air, with the pause) for every burst. What it is: "training" or "message" """
    size = room(setting)

    def made(what, k, some):
        burst = k.burst(some)
        pulses = k.pulses(burst)
        pulses[-1] = (pulses[-1][0], pulses[-1][0] + PAUSE)
        return what, pulses, k.air_us(burst) + PAUSE * codec.TICK_US

    def training():
        slow = code("safe")
        for i in range(TRAINING):
            which = bytes([0, 0, 0, 0, NAMES.index(s), 0, 0, 0])      # "a message of 0 blocks", and the setting to expect
            yield made("training", slow, [slow.blocks.make(i, True, which + os.urandom(slow.payload - HEAD))])
    parts = [message[i:i + size] for i in range(0, len(message), size)] or [b""]
    if len(parts) > MOST_BLOCKS:
        raise ValueError("too long for one message")
    head = number.to_bytes(2, "big") + (KINDS.index(kind) << 14 | len(parts)).to_bytes(2, "big") + binascii.crc32(message).to_bytes(4, "big")
    more, n_sent = spare.make(parts), collections.Counter()
    for s, first, n in _steps(len(parts), setting, rounds):
        k = code(s)
        for i in range(first, first + n, per_burst(s)):
            if n_sent[s] % AFRESH == 0 and _trained(k):
                yield from training()
            n_sent[s] += 1
            yield made("message", k, [k.blocks.make(j, j == len(parts) - 1, head + (parts[j] if j < len(parts) else more(j - len(parts))))
                                      for j in range(i, min(i + per_burst(s), first + n))])


def bursts(*a, **kw):
    return list(plan(*a, **kw))


class Sender:
    def __init__(self, beam):
        self.beam, self.number = beam, int.from_bytes(os.urandom(2), "big")     # random, so that a restart is not taken for a repeat

    def send(self, message, setting="safe", rounds=ROUNDS, again=False, on_burst=lambda share: None, kind="text", stop=lambda: False, slow=1):
        """-> what was sent. Whether it arrived, only the other side knows.
        again: the same message as the last one, so a receiver that has it ignores this, and one that missed a part gets it
        stop: asked before every burst. slow: 0.1 takes ten times as long, to watch it arrive"""
        if again and setting == AUTO:                       # somebody asks because it did not arrive, so the fast try did not work
            setting = "safe"
        if not again:
            self.number = (self.number + 1) % 65536
        t, air, flashes, us, whole = time.time(), 0.0, 0, 0, count(len(message), setting, rounds)
        for i, (_, pulses, us) in enumerate(plan(message, self.number, setting, rounds, kind)):
            if stop():
                break
            self.beam.transmit(pulses)
            air, flashes = air + us, flashes + len(pulses)
            on_burst((i + 1) / whole)
            if slow < 1:
                time.sleep(us / 1e6 * (1 / slow - 1))
        time.sleep(us / 1e6)                                # the last one is still in the air
        return {"number": self.number, "flashes": flashes, "air_us": air, "seconds": time.time() - t, "kbits": len(message) * 8000 / max(air, 1)}


# --- receiving ---
def clock_ratio(on, off, step_us):
    """-> (by how much the sender's clock looks slow, as a share: 1e-4 is 100 parts per million; how well the edges line up, 0 to 1).
    Edges land on the sender's grid, so the right ratio is the one where they all sit the same way between two lines.
    Each edge is an arrow that turns once per step. The wrong clock makes the arrows turn slowly along the burst, and a Fourier
    transform finds how often they turn."""
    t0, span = on[0], off[-1] - on[0]
    most = WIDEST * span / step_us                          # turns over the whole burst
    if most < 0.25:
        return 0.0, 1.0
    arrows = [(np.exp(2j * np.pi * (t - t0) / step_us), (t - t0) / span) for t in (on, off)]
    n = 1 << int(np.ceil(np.log2(16 * most + 16)))
    def rough(z, s):                                        # for every quarter turn, with the edges sorted into n places
        at = np.round(s * n).astype(int)
        return np.abs(np.fft.fft(np.bincount(at, z.real, n + 1) + 1j * np.bincount(at, z.imag, n + 1), 4 * n))
    sizes, k = sum(rough(*a) for a in arrows), int(4 * most) + 1
    best = (np.concatenate((sizes[-k:], sizes[:k + 1])).argmax() - k) / 4
    near = best + np.linspace(-0.25, 0.25, 21)
    sizes = sum(np.abs(np.exp(-2j * np.pi * np.outer(near, s)) @ z) for z, s in arrows)
    return float(near[sizes.argmax()] * step_us / span), float(sizes.max() / (len(on) + len(off)))


def edges(runs):
    """Light and dark times of one burst, light first -> (times the light came on, times it went off) in us"""
    runs = np.asarray(runs).astype(int)
    lit = runs >> 15 == 1
    us = (2 * (runs & LONG) + np.where(lit, 3, 4)) * CYCLE_US
    t = np.concatenate(([0], np.cumsum(us)))
    if us.min() > 2 and (lit[::2]).all() and not lit[1::2].any():
        return t[:-1][lit], t[1:][lit]
    # the light flickers near the threshold: look at the recording as a whole, as with one Pico
    rate = 25
    at = np.round(t * rate).astype(int)
    return edgecode.find_edges(np.repeat(lit, np.diff(at)), rate)


def hear(pico, in_order=False):
    """What Pico.listen() yields, read in the background. Working out a message can take longer than its light lasted,
    and if nobody reads the USB cable meanwhile, the Pico runs out of room."""
    found, volts, stop = queue.Queue(), collections.deque(maxlen=1), threading.Event()
    def read():
        try:
            for item in pico.listen():
                if item[0] == "volts" and not in_order: # these do not wait in line: an old voltage is of no use for aiming
                    volts.append(item)
                    item = None
                elif found.qsize() > BEHIND:
                    with found.mutex:
                        found.queue.clear()
                    found.put(("lost", None))
                found.put(item)
                if stop.is_set():
                    break
        except Exception as e:
            found.put(e)
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        while True:
            if volts:
                yield volts.pop()
            try:
                item = found.get(timeout=0.2)           # with a limit, so that Ctrl+C gets through on Windows
            except queue.Empty:
                continue
            if item is None:
                continue
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        stop.set()
        reader.join(5)


class Listener:
    """Give it what Pico.listen() yields. It calls
    on_block(number, total, blocks so far as {block number: data}, kind) for every new block or spare (then share, 0 to 1, says how
    much of what the whole message takes is there), and
    on_message(data, stats) once for every message that arrived whole. kind, also in stats, is one of KINDS."""

    def __init__(self, on_message, on_block=None):
        self.on_message, self.on_block = on_message, on_block or (lambda *a: None)
        self.runs, self.open, self.done = [], {}, []
        self.fix, self.known, self.new = edgecode.EdgeFix(), [], 0      # new: bursts to learn from that came after the last lesson
        self.taught = False
        self.since, self.lesson = 0, TRAINING               # bursts to learn from since the training began, and which burst of it came last
        self.failed, self.told = 0, None                    # told: the setting that the last training announced
        self.share = 0
        self.like, self.clock = "safe", None                # the setting that worked last, and the clock ratio seen last
        self.stats = {"bursts": 0, "unread": 0, "blocks": 0, "flashes": 0, "messages": 0}

    def take(self, kind, value=None):
        if kind == "runs":
            self._runs(value)
        elif kind == "quiet":
            self._burst()
        elif kind == "lost":                                # what came before and what comes next do not belong together
            self.runs = []

    def _runs(self, new):
        """Cut the stream at every long dark or long light"""
        new = np.asarray(new)
        start = 0
        for cut in np.flatnonzero((new & LONG) * 2 * CYCLE_US >= 500).tolist():
            self.runs.append(new[start:cut])
            self._burst()
            start = cut + 1
        self.runs.append(new[start:])
        if sum(map(len, self.runs)) > MOST_RUNS:
            self._burst()

    def _burst(self):
        runs, self.runs = (np.concatenate(self.runs) if self.runs else np.zeros(0, int)), []
        if len(runs) and not runs[0] >> 15:
            runs = runs[1:]
        if len(runs) and not runs[-1] >> 15:
            runs = runs[:-1]
        if len(runs) < 20:                                  # too little to hold a block: a hand in the beam, or the lamp
            return
        on, off = edges(runs)
        lit, dark = off - on, on[1:] - off[:-1]
        if not 10 <= len(on) <= MOST_FLASHES or np.mean((lit > 8) & (lit < 33)) < 0.6 or np.mean(dark > 8) < 0.6 \
                or np.subtract(*np.percentile(lit, [98.5, 1.5])) < VARIED:                      # flicker, not a burst
            return
        self.stats["bursts"] += 1
        self.stats["flashes"] += len(on)
        self.failed = 0 if self._read(on, off) else self.failed + 1
        self.stats["unread"] += self.failed > 0

    def _read(self, on, off):
        """One burst. -> True if any block could be read"""
        wide = np.count_nonzero((off - on > 26.5) & (off - on < 32))        # only the safe setting has flashes this long
        if wide >= 3:
            return self._try("safe", on, off)
        others = [s for s in SETTINGS if s != "safe"]
        others.sort(key=lambda s: s != self.like)
        if self.failed >= PATIENCE:                         # a lamp, or a laser that was bumped for a moment
            turn, rest = divmod(self.failed - PATIENCE, 3)
            likely = self.told or others[0]                 # always, as a poor beam may still let a few bursts through
            return self._try(likely, on, off) or rest == 2 and self._try([s for s in others if s != likely][turn % 3], on, off)
        if self.told and self.failed < 2:                   # the training said what was coming. Trying everything takes long
            others = [self.told]
        if not self.taught and self.new >= 4:
            self._learn()
        if any(self._try(s, on, off) for s in others):
            return True
        if self.new < 4:
            return False
        self._learn()                                       # the laser may have been moved since, and then it switches differently
        return any(self._try(s, on, off) for s in others)

    def _try(self, setting, on, off):
        k = code(setting)
        a, b = (on, off) if setting == "safe" else self.fix(on, off)
        clock, together = clock_ratio(a, b, k.step_us)
        if k.step > 1 and together < 0.25:                  # these edges are on no grid. With 0.2 us steps it is hard to tell
            return False
        a, b = a[0] + (a - a[0]) * (1 - clock), a[0] + (b - a[0]) * (1 - clock)
        got, _ = k.decode(a, b, level=True)
        got = {i: v for i, v in got.items() if len(v[1]) >= HEAD}
        if not got:
            return False
        self.clock = clock
        first, (_, some) = min(got.items())
        which = TRAINING if int.from_bytes(some[2:4], "big") & MOST_BLOCKS else first
        if which < TRAINING and which <= self.lesson:       # a new training. The laser may have been moved since the last one
            self.since = 0
        self.lesson = which
        if setting != "safe":
            self.like = setting
            self.told = self.told and setting               # its training may have been missed
        elif len(got) == 1 or len(self.known) < 12:         # bursts of one block are training. Long ones take time
            self._teach(k, got, on, off, clock)
        for index, (last, data) in sorted(got.items()):
            self._block(index, last, data)
        return True

    # ---- learning how the laser switches, from bursts that have been read
    def _teach(self, k, got, on, off, clock):
        order = sorted(got)
        burst = k.burst([k.blocks.make(i, *got[i]) for i in order])
        sent = [t * (1 + clock) for t in k.times(burst)]
        run = edgecode.match(on, off, *sent)
        if run and len(run[0]) > 0.9 * len(burst):
            self.known, self.new, self.since = (self.known + [run])[-12:], self.new + 1, self.since + 1

    def _learn(self):
        some = self.since if self.since >= 4 else self.new  # older ones only if most of the training was lost
        self.fix = edgecode.EdgeFix().learn(self.known[-min(some, 12):])
        self.taught, self.new = True, 0

    # ---- putting messages together
    def _block(self, index, last, data):
        number, total, check = (int.from_bytes(data[a:b], "big") for a, b in ((0, 2), (2, 4), (4, 8)))
        kind, total = total >> 14, total & MOST_BLOCKS
        if not total and 0 < data[4] < len(NAMES):
            self.told = self.like = NAMES[data[4]]
        if not total or index >= total + spare.most(total) or last != (index == total - 1) or kind >= len(KINDS):   # training, or not one of ours
            return
        kind = KINDS[kind]
        self.stats["blocks"] += 1
        key = number, total, check, kind
        if key in self.done:
            return
        data = data[HEAD:]
        m, size = self.open.get(key), None if index == total - 1 else len(data)     # parts are as long as each other, only the last may be shorter
        if m and ((m["size"] or size) != (size or m["size"]) or max(m["most"], len(data)) > (m["size"] or size or len(data) + m["most"])):
            m = None                                                        # sent again with another setting, so the old parts do not fit
        if not m:
            m = self.open[key] = {"parts": {}, "holes": spare.Holes(total), "end": None, "since": time.time(), "size": None, "most": 0}
        m["size"], m["most"] = m["size"] or size, max(m["most"], len(data))
        parts, holes, filled = m["parts"], m["holes"], {}
        if index in parts:
            return
        if index == total - 1 and m["end"] is not None:                     # worked out from spares before, but this one shows its length
            parts[index], m["end"] = data, None
        elif index < total:
            parts[index] = data
            holes.have(index)
            filled = holes.fill(index % holes.n, parts)
        else:
            holes.add(index - total, data)
            filled = holes.fill((index - total) % holes.n, parts)
        self.share = holes.share()
        m["end"] = filled.pop(total - 1, m["end"])                          # its length is only known once everything is there
        parts.update(filled)
        ends = [parts.get(total - 1)]
        if len(parts) == total - 1 and m["end"] is not None:
            ends = self._ends(parts, m["end"], check)
        if len(parts) + (m["end"] is not None) == total and len(ends) < 2:  # if more than one length fits, it waits for the last part itself
            del self.open[key]
            whole = b"".join([*(parts[i] for i in range(total - 1)), *ends])
            if binascii.crc32(whole) != check:                              # never seen, but never shown either
                return
            parts[total - 1] = ends[0]
            self.done = (self.done + [key])[-FORGET:]
            self.stats["messages"] += 1
            self.on_block(number, total, parts, kind)
            self.on_message(whole, {"number": number, "kind": kind, "blocks": total, "clock": self.clock, "seconds": time.time() - m["since"]})
        else:
            self.on_block(number, total, parts, kind)
            while len(self.open) > 4:                                       # a message that never got finished
                del self.open[next(iter(self.open))]

    @staticmethod
    def _ends(parts, end, check):
        """A last part that came out of spares has zeros after it -> what it can be without them. The check of the whole message tells"""
        before = binascii.crc32(b"".join(parts[i] for i in range(len(parts))))
        return [end[:n] for n in range(len(end.rstrip(b"\0")), len(end) + 1) if binascii.crc32(end[:n], before) == check]


class Air:
    """Simulated light from a sending Pico to a listening one. ppm: how much slower the sender's clock runs. drift: extra ppm per second.
    wobble: us. loss: share of flashes lost. slow: (rise, fall, level) of the laser"""

    def __init__(self, seed=0, ppm=0, drift=0, wobble=0.06, loss=0, lit=False, slow=None):
        self.r = np.random.default_rng(seed)
        self.ppm, self.drift, self.wobble, self.loss, self.lit, self.slow = ppm, drift, wobble, loss, lit, slow
        self.on, self.off, self.now = [], [], 0.0                           # now: the sender's clock, in us

    def wait(self, us):
        self.now += us

    def send(self, plan, gap=0):
        for _, pulses, _ in plan:
            on, period = np.array(pulses).T * 0.2
            start = self.now + np.concatenate(([0], np.cumsum(period[:-1])))
            self.on.append(start)
            self.off.append(start + on)
            self.now = start[-1] + period[-1] + gap

    def runs(self):
        """What the listening Pico passes on"""
        on, off = np.concatenate(self.on), np.concatenate(self.off)
        on, off = (t * (1 + self.ppm * 1e-6) + self.drift * 1e-6 * t * (t / 1e6) / 2 for t in (on, off))
        if self.slow:
            rise, fall, level = self.slow
            lit, dark = off - on, np.append(1e3, on[1:] - off[:-1])
            on = on + rise * np.log((1 - level * np.exp(-dark / fall)) / (1 - level))
            off = off + fall * np.log((1 - np.exp(-lit / rise)) / level)
        on, off = (t + self.r.normal(0, self.wobble, len(t)) for t in (on, off))
        keep = self.r.random(len(on)) >= self.loss
        on, off = on[keep], off[keep]
        t = np.column_stack((on, off)).ravel()
        t = ((t + self.r.uniform(1000, 9000)) / CYCLE_US).tolist()       # the two never start together
        words, seen = [], 0
        for i, edge in enumerate(t):                                        # it looks every 2 cycles, counted from the edge before
            least = 3 + (i + 1) % 2
            n = max(0, int(np.ceil((edge - seen - least) / 2)))
            seen += 2 * n + least
            words.append(min(n, LONG) | (0x8000 if i % 2 else 0))
        if self.lit:                                                        # held on for aiming when the listener starts
            words = [0x8000 | LONG, 50, 0x8000 | LONG] + words
        return np.array(words, np.uint16)


def main():
    ap = argparse.ArgumentParser(description="One Pico sends by laser, another one listens")
    ap.add_argument("job", choices=("aim", "listen", "send"))
    ap.add_argument("message", nargs="*")
    ap.add_argument("--port", help="the Pico's serial port, found automatically if left out")
    ap.add_argument("--setting", choices=[*SETTINGS, AUTO], default="safe")
    ap.add_argument("--rounds", type=int, default=ROUNDS, help=f"light for the message, in times what it takes to send it once. The rest is spare parts (default {ROUNDS})")
    a = ap.parse_args()
    import check_parts                                      # not at the top, because it needs this file
    try:
        pico = check_parts.connect(a.port or check_parts.only_pico())
        pico.check()
        if a.job == "send":
            s = Sender(pico).send(" ".join(a.message).encode(), a.setting, max(1, a.rounds))
            print(f"Sent, with {max(1, a.rounds) - 1} times as many spare parts: {s['flashes']} flashes, {s['air_us'] / 1000:.0f} ms of laser time, {s['seconds']:.1f} s in all. "
                  f"{s['kbits']:.1f} kbit/s with the spares and training counted")
        elif a.job == "aim":
            print("The laser is on. Press Ctrl+C to turn it off")
            while True:
                pico.hold()
        else:
            show(pico)
    except KeyboardInterrupt:
        print("\nStopped")
    except (OldFiles, check_parts.SetupProblem) as e:
        sys.exit(str(e))
    except (OSError, ValueError) as e:
        sys.exit(f"{e}\nCheck the cable, unplug the Pico, plug it back in, and run this again")


def show(pico):
    def arrived(data, s):
        print(f"\r{data.decode('utf-8', 'replace')}\n   [message {s['number']}, {s['blocks']} blocks, clocks {s['clock'] * 1e6:+.0f} ppm apart]")
    ear = Listener(arrived)
    print("Listening. Aimed when the sensor is above 3 V with the laser held on. Ctrl+C stops")
    for kind, value in hear(pico):
        if kind == "volts":
            print(f"\rSensor {value:.2f} V, {ear.stats['bursts']} bursts seen, {ear.stats['unread']} not read ", end="", flush=True)
        else:
            ear.take(kind, value)


if __name__ == "__main__":
    main()
