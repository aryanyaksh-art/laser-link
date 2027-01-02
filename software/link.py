"""Talks to the Pico, or to a simulated beam, and tunes the code to it."""
import base64
import os
import time

import numpy as np

import blocks as big
import codec
import edgecode
from receive import find_flashes

BURST = 4                   # blocks per burst
TEST_BURSTS = 3             # bursts sent to test each speed
RATES = (25, 12.5, 5, 2.5, 1)  # MHz, recording speeds to choose from
MOST_SAMPLES = 400_000      # what fits in the Pico's memory
START_US = 58               # the first flash comes this long after recording starts, on an emulated Pico
LEAD_US = 60                # recorded before and after the burst
LAST = 100                  # ticks after the last flash
DARK = 0.25                 # seconds after the last hold() until the laser is surely off


class NoSignal(Exception):
    pass


def recording(pulses):
    """-> (length in us, samples per us)"""
    us = int(sum(p for _, p in pulses) * codec.TICK_US) + 2 * LEAD_US
    return us, next((r for r in RATES if us * r <= MOST_SAMPLES), RATES[-1])


class Demo:
    """Simulated beam. drop: share of flashes lost, wobble: us, false: extra blips per 100 flashes,
    noise: share of samples read wrong (a dim beam), warm: us the laser starts late after a short rest,
    slow: (rise, fall, level) of a laser that switches slowly: time constants in us, and the threshold."""

    def __init__(self, drop=0.01, wobble=0.06, false=0, noise=0, warm=0, seed=None, slow=None):
        self.slow = slow
        self.drop, self.wobble, self.false, self.noise, self.warm = drop, wobble, false, noise, warm
        self.r = np.random.default_rng(seed)

    def record(self, pulses):
        us, rate = recording(pulses)
        on, period = np.array(pulses).T * codec.TICK_US
        t = START_US + np.concatenate(([0], np.cumsum(period[:-1])))
        rest = np.concatenate(([500], (period - on)[:-1]))
        a = t + self.r.normal(0, self.wobble, len(t))
        b = a + on
        a = a + self.warm * np.exp(-rest / 25)
        keep = self.r.random(len(t)) >= self.drop
        a, b = a[keep], b[keep]
        if self.slow:
            a, b = self._switch(a, b)
        extra = self.r.uniform(20, t[-1], self.r.poisson(self.false * len(t) / 100))
        a, b = np.concatenate((a, extra)), np.concatenate((b, extra + self.r.uniform(1, 10, len(extra))))
        n = int(us * rate)
        d = np.zeros(n + 1, int)
        np.add.at(d, np.minimum((a * rate).astype(int), n), 1)
        np.add.at(d, np.minimum((b * rate).astype(int), n), -1)
        x = np.cumsum(d)[:n] > 0
        if self.noise:
            x = x ^ (self.r.random(n) < self.noise)
        return x, rate


    def _switch(self, a, b):
        """When light that rises and falls slowly crosses the threshold"""
        rise, fall, level = self.slow
        light, end, on, off = 0.0, a[0], [], []
        for s, e in zip(a, b):
            light *= np.exp(-(s - end) / fall)
            if light < level:
                on.append(s + rise * np.log((1 - light) / (1 - level)))
            else:
                off.pop()                               # it never went dark: one long flash
            light = 1 - (1 - light) * np.exp(-(e - s) / rise)
            off.append(e + fall * np.log(max(light / level, 1e-9)))
            end = e
        on, off = np.array(on), np.array(off)
        return on[on < off], off[on < off]


def whole_ticks(pulses):
    """Pulses in ticks, where finer.py also uses halves and quarters -> (how many times to halve the tick, pulses in those ticks)"""
    p = np.asarray(pulses, float)
    for halvings in range(3):
        if (p * 2 ** halvings % 1 == 0).all():
            return halvings, (p * 2 ** halvings).astype(int).tolist()
    raise ValueError("the Pico cannot time flashes that finely")


def pulse_words(pulses):
    """(on, period) in ticks -> what the Pico feeds its laser: 3 ticks to raise the pin and leave the loop, 7 in all per flash"""
    return [(p - on - 4) << 16 | on - 3 for on, p in pulses]


class OldFiles(OSError):
    """The Pico answers, but its program is from before this one"""


class Pico:
    def __init__(self, port):
        import serial
        self.s = serial.serial_for_url(port, 115200, timeout=20, write_timeout=10, exclusive=True)
        self.got = b""                          # read from the Pico but not used yet
        try:
            self._wake()
        except BaseException:
            self.s.close()
            raise

    PATIENCE = 6        # seconds without an answer before the Pico's program is started again

    def _wake(self):
        """Get the Pico's attention, whatever the last program left behind.

        A program killed while it was sending leaves half a command on the Pico, and the next thing typed becomes its
        other half. One killed while it was receiving leaves half an answer. So end the line first, ask until the answer
        comes, and throw away what came before it. If nothing helps, start the Pico's program again."""
        usual, self.s.timeout = self.s.timeout, 0.1
        try:
            for first in (b"", b"\x03\x03\x02\x04"):           # stop what runs, and start main.py as after plugging in
                self.s.write(first)
                seen, end, last, ask = b"", time.time() + self.PATIENCE, time.time() + 4 * self.PATIENCE, 0
                while time.time() < end:
                    if time.time() > ask:
                        self.s.write(b"\n?\r\n")          # the MicroPython prompt only answers to \r
                        ask = time.time() + 1
                    new = self.s.read(4096)
                    seen = (seen + new)[-9000:]
                    if len(new) == 4096:                        # still busy with a long answer to somebody else
                        end = max(end, min(time.time() + 3, last))
                    if b"READY\r\n" in seen:
                        end = time.time() + 2
                        while self.s.read(4096) and time.time() < end:     # answers to asking twice
                            pass
                        return
                    if b">>>" in (seen.partition(b"soft reboot")[2] if first else seen):     # no program is running
                        break
        finally:
            self.s.timeout = usual
        raise OSError("No answer from the Pico. Is main.py saved on it? To put it there: python put_program.py")

    def _line(self):
        """One line, read in big pieces: byte-by-byte reading is so slow that Windows drops some of a long reply"""
        end = time.time() + self.s.timeout
        while b"\n" not in self.got and time.time() < end:
            self.got += self.s.read(self.s.in_waiting or 1)
        line, newline, self.got = self.got.partition(b"\n")
        return line.strip() if newline else b""

    def _reply(self, start, wait=60):
        end = time.time() + wait
        while time.time() < end:
            line = self._line()
            if line == b"READY" and start != b"READY":      # left over from plugging in
                continue
            if line.startswith(start):
                return line[len(start):]
            if line.startswith(b"E"):
                raise OSError("The Pico could not run that burst: " + line[1:].decode(errors="replace"))
        raise OSError("No answer from the Pico. Is main.py saved on it? To put it there: python put_program.py")

    def record(self, pulses):
        us, rate = recording(pulses)
        halvings, ticks = whole_ticks(pulses)
        words = "".join("%08x" % w for w in pulse_words(ticks))
        command = ("S%04x%x%05x" % (round(rate * 10), halvings, us) + words + "\n").encode()
        size = (us * (round(rate * 10) * 100) // 32000 + 1) * 4       # bytes the Pico will send back
        for _ in range(3):
            self.s.write(command)
            try:
                seen = base64.b64decode(self._reply(b"R"))
            except ValueError:                  # a piece went missing
                continue
            if len(seen) == size:
                return np.unpackbits(np.frombuffer(seen, np.uint8), bitorder="little"), rate
        raise OSError("Part of the Pico's answer keeps getting lost on USB")

    # 12 flashes of 13 ms with under 1 us of dark between them, and the shortest recording there is
    HOLD = ("S%04x%06x" % (10, 1) + "0000ffff" * 12 + "\n").encode()

    def hold(self):
        """Laser on, or kept on. Call it again every few hundredths of a second: without that it goes off by itself.

        The Pico answers at once and goes on feeding the laser while it does other things. It ignores a new feed
        while one is running, so at most 12 flashes, 4 waiting and 1 under way are left: 0.22 s. See DARK."""
        self.s.write(self.HOLD)
        self._reply(b"R", 3)

    def volts(self):
        """Voltage on GP26 (pin 31). Never touch that wire to 5 V."""
        self.s.write(b"V\n")
        return int(self._reply(b"V", 3)) / 1000

    # ---- two Picos (oneway.py): one only sends, the other only listens
    def version(self):
        """Of the files on this Pico. 0: from before two Picos. 4: can also halve its ticks, for finer.py"""
        self.s.write(b"N\n")
        try:
            return int(self._reply(b"N", 2))
        except (OSError, ValueError):
            return 0

    def check(self):
        """Does this Pico have the files for two Picos?"""
        if self.version() < 4:
            raise OldFiles("This Pico has old files. Run this, then try again: python put_program.py")

    def blink(self):
        """Blink the green light on the Pico for 1.5 seconds, to show which one it is"""
        self.s.write(b"B\n")
        self._reply(b"B", 3)

    def transmit(self, pulses):
        """Send a burst and do not listen. Returns when it is on its way"""
        halvings, ticks = whole_ticks(pulses)
        words = np.array(pulse_words(ticks), "<u4").tobytes()
        self.s.write(b"T%x%03x" % (halvings, len(ticks)) + base64.b64encode(words) + b"\n")
        self._reply(b"T", 3)

    def listen(self):
        """Yields what the sensor sees, until the caller stops: ("runs", light and dark times), ("quiet", None) when nothing
        changed for 2 ms, ("lost", None) when some times are missing, and ("volts", voltage on GP26) 10 times a second"""
        self.s.write(b"L\n")
        try:
            while True:
                line = self._line()
                kind, rest = line[:1], line[1:]
                if kind == b"F":
                    try:
                        yield "runs", np.frombuffer(base64.b64decode(rest, validate=True), "<u2")
                    except ValueError:                  # a piece went missing
                        yield "lost", None
                elif kind == b"V":
                    yield "volts", int(rest) / 1000
                elif kind in (b"Q", b"O"):
                    yield ("quiet" if kind == b"Q" else "lost"), None
                elif not kind:
                    raise OSError("No answer from the Pico")
        finally:
            self.s.write(b"\n")
            self._reply(b"L", 3)


def find_picos():
    """Every Pico that is plugged in -> [(port, its own number, which stays the same in another socket)]"""
    from serial.tools import list_ports
    return sorted((p.device, p.serial_number or p.device) for p in list_ports.comports() if p.vid == 0x2E8A)


def find_pico():
    return next((port for port, _ in find_picos()), None)


def gap_pulses(gaps, step):
    return [(50, g * step) for g in gaps] + [(50, LAST)]


class TimingFix:
    """Straight-line correction for when a flash was seen, learned from known patterns."""

    def __init__(self):
        self.w = np.zeros(3)

    @staticmethod
    def _look(start, width):
        rest = np.concatenate(([200], np.minimum(np.diff(start), 200))) - 10
        return np.column_stack((width - 10, np.exp(-rest / 25), rest / 100))

    def __call__(self, start, width):
        return start - self._look(start, width) @ self.w if len(start) else start

    def learn(self, runs):
        """runs: list of (start, width, sent gaps in us). Keeps the fix only if it helps on runs it has not seen."""
        rows = [(np.diff(self._look(a, w), axis=0), np.diff(a) - g) for a, w, g in runs]
        if len(rows) < 4:
            return self
        def fit(some):
            x, y = np.concatenate([r[0] for r in some]), np.concatenate([r[1] for r in some])
            ok = np.abs(y - np.median(y)) < 4 * np.median(np.abs(y)) + 0.05
            return np.linalg.solve(x[ok].T @ x[ok] + 0.01 * np.eye(3), x[ok].T @ y[ok])
        spread = lambda some, w: np.sqrt(np.mean(np.concatenate([np.clip(y - x @ w, -1, 1) for x, y in some]) ** 2))
        w, test = fit(rows[::2]), rows[1::2]
        if spread(test, w) < 0.95 * spread(test, self.w):
            self.w = fit(rows)
        return self


class GapLink:
    """The gap code over a beam. Tune it, then send."""

    def __init__(self, beam):
        self.beam, self.step, self.fix = beam, 5, TimingFix()
        self.wobble_ns = self.speed = None
        self.log = []                       # (step in us, blocks arriving, kbit/s) for each speed tested

    code, steps, per_burst = staticmethod(codec.get), codec.STEPS, BURST

    @staticmethod
    def payload_of(c):
        """Data bytes in a block at this speed"""
        return getattr(c, "payload", codec.PAYLOAD)

    def exchange(self, blocks, c, tries):
        """Send blocks as one burst. -> (blocks that arrived, flashes rebuilt, us of laser time, flashes sent, flashes seen)"""
        gaps = c.burst(blocks)
        x, rate = self.beam.record(gap_pulses(gaps, c.step))
        start = self.fix(*find_flashes(x, rate))
        return *c.decode(np.diff(start) / c.step_us, tries), c.air_us(gaps), len(gaps) + 1, len(start)

    def learn(self):
        """Send known bursts. Measures the wobble and learns the timing fix."""
        c, runs, flashes = codec.get(5), [], 0
        for _ in range(12):
            gaps = c.burst(c.split(os.urandom(codec.PAYLOAD)))
            start, width = find_flashes(*self.beam.record(gap_pulses(gaps, c.step)))
            flashes += len(start)
            if len(start) == len(gaps) + 1:
                runs.append((start, width, np.array(gaps) * c.step_us))
        if flashes < 12 * codec.N / 4:
            raise NoSignal
        self.fix.learn(runs)
        if runs:
            off = np.concatenate([np.diff(self.fix(a, w)) - g for a, w, g in runs])
            # of the starts only, and two of them make a gap. Near 0 on one Pico: it sends and records by the same clock, so a
            # steady start always lands on the same sample
            self.wobble_ns = float(np.sqrt(np.mean(off ** 2) / 2) * 1000)

    def tune(self):
        """Test the beam and choose the fastest step that works well."""
        self.learn()
        self.speed, tested = 0, []
        for step in self.steps:
            c, arrived, air = self.code(step), 0, 0
            size = self.payload_of(c)
            for _ in range(TEST_BURSTS):
                data = [os.urandom(size) for _ in range(self.per_burst)]
                got, _, us, _, _ = self.exchange(c.split(b"".join(data)), c, 300)
                arrived += sum(got.get(i, (0, None))[1] == d for i, d in enumerate(data))
                air += us
            speed = arrived * size * 8000 / air
            self.log.append((c.step_us, arrived / (self.per_burst * TEST_BURSTS), speed))
            tested.append((step, speed))
            if arrived == self.per_burst * TEST_BURSTS:
                break                       # a wider step can only be slower
        # the steadiest step that gives at least 90% of the best speed
        best = max(speed for _, speed in tested)
        if not best:
            raise NoSignal
        self.step, self.speed = [t for t in tested if t[1] >= 0.9 * best][-1]
        return self

    def send(self, message, on_blocks=None, tries=6):
        """-> (message received or None, stats). Each resend goes one speed slower.
        on_blocks(new, share) is called after every burst with what arrived, as {first byte: data}, and the share done."""
        speeds = self.steps[self.steps.index(self.step):]
        # the finest steps only fill whole bursts, so a short message goes faster one step up
        full = lambda c: max(1, len(message)) > (getattr(c, "group", 1) - 1) * self.payload_of(c)
        speeds = [s for s in speeds if full(self.code(s))]
        size = max(1, len(message))                             # an empty message still needs one block
        got, have = bytearray(size), np.zeros(size, bool)
        st = {"flashes": 0, "lost": 0, "rebuilt": 0, "resent": 0, "air_us": 0, "seconds": time.time()}
        for attempt in range(tries):
            c = self.code(speeds[min(attempt, len(speeds) - 1)])
            # block sizes differ between speeds, so work out what is missing in bytes
            blocks, each = c.split(message), self.payload_of(c)
            todo = [b for b in range(len(blocks)) if not have[b * each:(b + 1) * each].all()]
            if attempt:
                st["resent"] += len(todo)
            for i in range(0, len(todo), self.per_burst):
                new, rebuilt, us, sent, seen = self.exchange([blocks[b] for b in todo[i:i + self.per_burst]], c, codec.MAX_TRIES)
                pieces = {b * each: data for b, (_, data) in new.items() if b < len(blocks)}
                for start, data in pieces.items():
                    got[start:start + len(data)] = data
                    have[start:start + max(1, len(data))] = True
                st["flashes"] += sent
                st["lost"] += max(0, sent - seen)
                st["rebuilt"] += rebuilt
                st["air_us"] += us
                if on_blocks:
                    on_blocks(pieces, float(have.mean()))
            if have.all():
                break
        st["seconds"] = time.time() - st["seconds"]
        return bytes(got[:len(message)]) if have.all() else None, st


class EdgeLink(GapLink):
    """The edge code over a beam: the length of each flash carries data too. Faster than the gap code."""

    steps, per_burst = edgecode.STEPS, 3    # three blocks fit in one recording at full detail

    def __init__(self, beam):
        super().__init__(beam)
        self.edge_fix, self.parity = edgecode.EdgeFix(), big.PARITY

    def code(self, step):
        return edgecode.get(step, self.parity)

    def learn(self):
        """Send known bursts. Learns how the laser switches, and measures the wobble that is left."""
        runs, flashes, sent = [], 0, 0
        for n in range(12):
            c = self.code(edgecode.KNOWN[n % 3])
            burst = c.burst(c.split(os.urandom(c.payload)))
            on, off = edgecode.find_edges(*self.beam.record(c.pulses(burst)))
            flashes, sent = flashes + len(on), sent + len(burst)
            run = edgecode.match(on, off, *c.times(burst))
            if run:
                runs.append(run)
        if flashes < sent / 4:
            raise NoSignal
        lost = 1 - flashes / sent
        self.parity = big.PARITY if lost < 0.015 else big.MORE if lost < 0.045 else big.STRONG
        self.edge_fix.learn(runs)
        if runs:
            self.wobble_ns = self.edge_fix.spread(runs) * 1000

    def exchange(self, blocks, c, tries):
        burst = c.burst(blocks)
        on, off = self.edge_fix(*edgecode.find_edges(*self.beam.record(c.pulses(burst))))
        return *c.decode(on, off), c.air_us(burst), len(burst), len(on)
