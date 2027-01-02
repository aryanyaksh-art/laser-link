"""Checks one step of the build and says what is wrong in plain words. Takes under a minute.

python check_parts.py wire      one wire from GP15 to GP16
python check_parts.py receiver  the receiver alone, with one test wire on GP26
python check_parts.py led       LED on GP15, light sensor on GP16
python check_parts.py laser     laser and its driver on GP15, light sensor on GP16
python check_parts.py block     as laser, then you block the beam with your hand
python check_parts.py volts     show the voltage on GP26, like a meter
python check_parts.py sender    the sender's own board with its laser. It asks what you see
python check_parts.py pair      sender and receiver, each with its own Pico, both plugged into this laptop
python check_parts.py laser --demo    see a good result with no hardware

Close Thonny first: only one program can use the Pico at a time.
"""
import argparse
import os
import random
import re
import sys
import time

import numpy as np

import codec
import oneway
from link import Demo, EdgeLink, NoSignal, OldFiles, Pico, find_pico, find_picos
from receive import find_flashes

FLASHES = 220
LOST, FALSE = 0.05, 0.02            # most of each we accept, as a share of flashes
SHORT, LONG = 8, 13                 # us; a flash should be 10
WOBBLE = {"wire": 60}               # ns; a wire has no light or amplifier to add any
WOBBLE_LIGHT = 200                  # beyond this the fast speeds stop working
WAIT = 25                           # seconds to block or clear the beam
PAUSE = 0.25                        # seconds between voltage readings
KNOB_V, PIN3_V, SHADE_V = (0.95, 1.05), (0.25, 0.35), (0.25, 0.60)     # volts, lowest and highest we accept
ON_TIME = 4                         # seconds the sender check holds the laser on
BRIGHT_V = 1.2                      # pin 1 goes above this in bright light

TITLE = {
    "pass": "PASS",
    "low": "NO SIGNAL: the sensor pin (GP16) never goes high",
    "high": "STUCK HIGH: the sensor pin (GP16) never goes low",
    "strange": "NOT OUR FLASHES: GP16 changes, but not in time with what we send",
    "upside": "UPSIDE DOWN: GP16 goes low during a flash and high between flashes",
    "short": "FLASHES TOO SHORT",
    "long": "FLASHES TOO LONG",
    "lost": "TOO MANY LOST FLASHES",
    "false": "TOO MANY FALSE FLASHES",
    "wobble": "TOO MUCH WOBBLE: the flash times are unsteady",
    "messages": "MESSAGES FAIL, although the flashes look good",
    "leak": "STILL ARRIVING: flashes got through while the beam should be blocked",
    "not_back": "THE SIGNAL DID NOT COME BACK after the beam was cleared",
    "knob": "THE KNOB NEVER REACHED 1.0 V",
    "pin3": "WRONG VOLTAGE ON PIN 3: it should be 0.30 V",
    "rest": "WRONG VOLTAGE ON PIN 1: it should be 0.25 to 0.60 V with no light on the sensor",
    "blind": "THE SENSOR DOES NOT SEE THE LIGHT: pin 1 did not rise",
    "always_on": "THE LASER IS ON WHEN IT SHOULD BE OFF",
    "never_on": "THE LASER DOES NOT COME ON",
    "stuck": "PIN 7 DOES NOT FOLLOW THE LIGHT: GP16 should be low in the shade and high in bright light",
}
KNOB = "Turn the potentiometer until its middle pin reads 1.0 V"
# what to try, most likely first: one list for the wire, one for light
TRY = {
    "low": (["Check the wire goes from GP15 (pin 20) to GP16 (pin 21)", "Push both ends in fully, or try another wire"],
            ["Point the light straight at the sensor, a few cm away",
             "Check the light is on at all (LED: long leg towards GP15. Laser: look at the spot on paper, never into the beam)",
             "Turn the photodiode around", KNOB + ". Too high hides the light. A dim LED may need 0.6 V", "Check the amplifier has 3V3 and GND, and pin 7 reaches GP16"]),
    "high": (["GP16 is probably touching 3V3. Check nothing else is on that row of the breadboard"],
             ["Shade the sensor from room light and sunlight", KNOB + ". Too low sees light all the time",
              "Check pin 7 of the amplifier is not touching 3V3"]),
    "strange": (["The wire is loose or in the wrong hole. It should join GP15 (pin 20) and GP16 (pin 21)"],
                ["Switch off lamps near the sensor: many flicker", "Point the light straight at the sensor", KNOB,
                 "Look for a loose wire around the amplifier"]),
    "upside": (["Something other than a plain wire is between GP15 and GP16. Use just the wire"],
               ["LED: it should go from GP15 to GND, not from 3V3 to GP15", "Laser: check both transistors are in place. With only one, on and off swap",
                "Check amplifier pins 5 and 6 are not swapped"]),
    "short": (["Use a short plain wire and nothing else between the pins"],
              ["More light: aim better, or move the light closer", KNOB + ". Too high cuts flashes short"]),
    "long": (["Use a short plain wire and nothing else between the pins"],
             ["Less light: move back, or put a layer of tinted film in the way", KNOB + ". Too low stretches flashes",
              "Check the part beside the 10k resistor is 22 pF, not something bigger"]),
    "lost": (["The wire is loose. Push both ends in, or try another wire"],
             ["Aim better and fix both ends down so nothing moves", KNOB, "Look for a loose wire"]),
    "false": (["Keep the wire short and away from chargers and motors"],
              ["Shade the sensor from room light", KNOB, "Check the 100 nF capacitors next to the amplifier"]),
    "wobble": (["Use a short plain wire and nothing else between the pins"],
               ["More light: aim better, or move the light closer", KNOB, "Shade the sensor, and check the 100 nF capacitors"]),
    "messages": (["Run it again. If it repeats, put fresh copies of the files in software/pico/ on the Pico"],
                 ["Fix both ends down and run it again: something may be moving"]),
    "leak": ([], ["Block the beam completely with something solid, right at the sensor, and run this again",
                  "If it still arrives, the signal is leaking through the wires. Move GP15's wires away from GP16's"]),
    "not_back": ([], ["The light or sensor was knocked. Aim it again, then run: python check_parts.py laser"]),
    "knob": ([], ["Check the knob's outer pins go to 3V3 and GND, and the test wire is on its middle pin",
                  "Turn it slowly from one end to the other: 1.0 V is about a third of the way up from GND"]),
    "pin3": ([], ["About 3 V: the 10k and the 1k are swapped. The 10k goes to 3V3 and the 1k to GND",
                  "Near 0 V: the 10k to 3V3 is missing, or it is a 100k", "Near 3.3 V: the 1k to GND is missing",
                  "Check the chip's notch is at the top, so that pin 3 is third down on the left"]),
    "rest": ([], ["Above 0.60 V: shade the sensor. If it stays high, check the 10k between pins 1 and 2",
                  "Below 0.25 V: turn the sensor around. Its short leg goes to pin 2",
                  "Check pin 8 has 3V3 and pin 4 has GND"]),
    "blind": ([], ["Hold the phone light closer, pointing straight at the tip of the sensor", "Turn the sensor around. Its short leg goes to pin 2",
                   "Check the sensor's legs are in the rows for pin 2 and GND"]),
    "always_on": ([], ["Check Q2's legs: E, B, C from left to right with the flat side towards you",
                       "Check the 5k goes from VBUS to the row with Q1's C and Q2's B", "Check Q2's E goes to GND",
                       "Check Q1's C and E are not in the same row"]),
    "never_on": ([], ["Check the laser's red wire goes to VBUS (pin 40) and its black wire to GND",
                      "Check the yellow wire is in the row with Q2's C, and the 1k goes from there to VBUS",
                      "Check GP15 (pin 20) goes through the other 1k to Q1's B", "Check Q1's legs: E, B, C from left to right with the flat side towards you"]),
    "stuck": ([], ["Check pin 7 goes through the 100 ohm to GP16 (pin 21)", "Check the 1k from pin 1 to pin 5, and the 100k from pin 7 to pin 5",
                   KNOB, "Check the knob's middle pin goes to pin 6"]),
}


PAIR_LOW = ["No light from either Pico reached the other one. Try these in order:",
            "  1. Aim again: open send_page.py and listen_page.py, turn the laser on, and move it until the other page says Aimed. Then close both",
            "  2. Check each board by itself, with only its own Pico plugged in: python check_parts.py sender, then python check_parts.py receiver"]


class SetupProblem(Exception):
    """The Pico itself is not ready."""


def ask_pico(s, seconds=3):
    """Read everything the Pico says until it is quiet."""
    s.timeout, seen, end = 0.3, b"", time.time() + seconds
    while time.time() < end:
        got = s.read(4096)
        if not got and seen:
            break
        seen += got
    return seen.decode(errors="replace")


def check_program(s):
    """Raises SetupProblem unless our program answers on this port."""
    s.write(b"?\r\n")             # the MicroPython prompt needs the \r
    said = ask_pico(s)
    if "READY" in said:
        return
    if ">>>" not in said and "Error" not in said:
        raise SetupProblem("The Pico is plugged in but does not answer.\n"
                           "  - Unplug it, plug it back in, and run this again\n"
                           "  - If it still does not answer, put MicroPython 1.22 or newer on it again")
    # MicroPython is there, but main.py is not running. Only look; change nothing.
    s.write(b"import sys,os;print('HAS',sys.implementation[1][:2],os.listdir())\r\n")
    has = re.search(r"HAS \((\d+), (\d+)\) (\[.*?\])", ask_pico(s))
    if has:
        if (int(has[1]), int(has[2])) < (1, 22):
            raise SetupProblem(f"The Pico has MicroPython {has[1]}.{has[2]}, which is too old. Put 1.22 or newer on it")
        missing = [f for f in ("laser_link.py", "main.py") if f"'{f}'" not in has[3]]
        if missing:
            raise SetupProblem(f"MicroPython is working, but the Pico is missing {' and '.join(missing)}.\n"
                               "  - Run this, then try again: python put_program.py")
    raise SetupProblem("Our files are on the Pico, but the program is not running.\n"
                       "  - Unplug the Pico, plug it back in, and run this again\n"
                       "  - If it repeats, run: python put_program.py")


def not_allowed(e):
    """Linux keeps serial ports for one group of users. Windows says "denied" when another program has the port"""
    return os.name != "nt" and getattr(e, "errno", None) == 13


NO_PICO = ("No Pico found on USB.\n  - Use a USB cable that carries data: some only charge\n"
           "  - A new Pico needs MicroPython first. Hold BOOTSEL while plugging it in, then drop the .uf2 file on it")


def port_problem(e, port):
    """Why this port would not open, in plain words"""
    if not_allowed(e):
        return SetupProblem(f"This user may not open {port}. Run this, then log out and in again: sudo usermod -aG dialout $USER")
    if any(w in str(e).lower() for w in ("denied", "busy", "lock")):
        return SetupProblem(f"Another program is using the Pico on {port}. Close Thonny, our pages and any check that is running, then run this again")
    try:
        here = [p for p, _ in find_picos()]
    except ImportError:
        here = []
    return SetupProblem(f"Could not open {port}. " + (f"The Picos on this laptop: {', '.join(here)}" if here else "Check the port name and the cable"))


def only_pico():
    """The port of the one Pico on this laptop. With two, taking the first could mean the wrong one"""
    here = [p for p, _ in find_picos()]
    if len(here) > 1:
        raise SetupProblem(f"There are {len(here)} Picos on this laptop: {', '.join(here)}. Unplug the ones you don't need, or say which one: --port {here[0]}")
    if not here:
        raise SetupProblem(NO_PICO)
    return here[0]


def connect(port):
    import serial
    port = port or find_pico()
    if not port:
        raise SetupProblem(NO_PICO)
    try:
        try:
            beam = Pico(port)
        except serial.SerialException:
            raise
        except OSError:                                 # it does not answer: find out why
            with serial.serial_for_url(port, 115200, timeout=1) as s:
                check_program(s)
            beam = Pico(port)
    except serial.SerialException as e:
        raise port_problem(e, port)
    print("Connected to the Pico on", port)
    return beam


def pattern(seed):
    """Flashes with random gaps, so that nothing else can look like them. -> (pulses, start times in us)"""
    r = random.Random(seed)
    pulses = [(50, r.randrange(225, 425)) for _ in range(FLASHES)]
    return pulses, np.concatenate(([0], np.cumsum([p for _, p in pulses[:-1]]))) * codec.TICK_US


def runs(x, rate):
    """Lit stretches, ignoring anything under about 0.5 us. -> (starts, ends) in us"""
    n = int(rate) | 1                                   # about 1 us, odd so there are no ties
    lit = np.convolve(x, np.ones(n), "same") > n / 2
    edge = np.diff(np.concatenate(([0], lit.astype(int), [0])))
    return np.flatnonzero(edge == 1) / rate, np.flatnonzero(edge == -1) / rate


def look(x, rate, sent):
    """Compare one recording with what was sent. -> dict of measurements"""
    x = np.asarray(x, float)
    m = {"lit": x.mean(), "match": 0.0}
    k = int(rate)
    y = x[:len(x) // k * k].reshape(-1, k).mean(1)      # about 1 us per point
    if not 0.001 < m["lit"] < 0.999 or y.std() == 0:
        return m
    s = np.zeros(len(y) + 10)
    at = np.minimum((sent * rate / k).astype(int), len(y))
    for i in range(10):
        s[at + i] = 1
    s, z = s[:len(y)], y - y.mean()
    scale, best = len(y) * y.std() * s.std(), 0
    for d in range(200):                                # the Pico takes a moment to start
        c = z[d:] @ s[:len(s) - d] / scale
        if abs(c) > abs(m["match"]):
            m["match"], best = float(c), d * k / rate
    if m["match"] < 0.25:
        return m
    a, b = runs(x, rate)
    i = np.array([np.argmin(np.abs(a - (s + best))) for s in sent]) if len(a) else np.zeros(len(sent), int)
    hit = np.abs(a[i] - sent - best) < 6 if len(a) else np.zeros(len(sent), bool)
    m["there"] = float(hit.mean())
    m["width"] = float(np.median((b - a)[i[hit]])) if hit.any() else 0.0
    start, _ = find_flashes(x, rate)                    # what the real receiver sees
    if len(start):
        near = np.argmin(np.abs(start[:, None] - (sent + best)[None]), 1)
        off = start - sent[near] - best
        off = off - np.median(off[np.abs(off) < 6]) if (np.abs(off) < 6).any() else off
        good = np.abs(off) < 5
        m["false"] = float((~good).sum()) / len(sent)
        m["off"] = off[good]
    return m


def measure(beam, times=4, seed=1):
    """Several recordings -> one dict of measurements"""
    all_ = []
    for i in range(times):
        pulses, sent = pattern(seed + i)
        all_.append(look(*beam.record(pulses), sent))
    m = {"lit": np.mean([a["lit"] for a in all_]), "match": np.mean([a["match"] for a in all_])}
    seen = [a for a in all_ if "there" in a]
    m["there"] = sum(a["there"] for a in seen) / times
    if seen:
        m["width"] = float(np.median([a["width"] for a in seen if a["there"]] or [0]))
        m["false"] = float(np.mean([a.get("false", 0) for a in seen]))
        off = np.concatenate([[]] + [a["off"] for a in seen if "off" in a])
        m["wobble"] = float(np.std(off) * 1000) if len(off) else 0.0
    return m


def judge(m, stage):
    """Measurements -> the name of the first problem, or "pass" """
    if m["lit"] < 0.002:
        return "low"
    if m["lit"] > 0.998:
        return "high"
    if m["match"] < -0.25:
        return "upside"
    if "width" not in m:
        return "strange"
    if m["there"] > 0.2 and m["width"] < SHORT:
        return "short"
    if m["width"] > LONG:
        return "long"
    if m["there"] < 1 - LOST:
        return "lost"
    if m["false"] > FALSE:
        return "false"
    if m["wobble"] > WOBBLE.get(stage, WOBBLE_LIGHT):
        return "wobble"
    return "pass"


def explain(problem, stage):
    lines = ["", TITLE[problem]]
    if problem in TRY:
        lines += ["Try these in order:"] + [f"  {i}. {t}" for i, t in enumerate(TRY[problem][stage != "wire"], 1)]
    return "\n".join(lines)


def messages(link, sizes=(8, 36, 200)):
    for n in sizes:
        m = os.urandom(n)
        if link.send(m)[0] != m:
            return False
    return True


def wait_for(beam, blocked, say):
    """Watch until the light is gone, or back, three times running. -> True if it happened in time"""
    end, row = time.time() + WAIT, 0
    while row < 3:
        if time.time() > end:
            return False
        seen = measure(beam, 1)["there"]
        row = row + 1 if (seen < 0.02 if blocked else seen > 1 - LOST) else 0
    return True


def check(beam, stage, say=print):
    """Runs one stage. -> name of the problem, or "pass" """
    m = measure(beam)
    if "width" in m:
        say(f"Flashes seen: {m['there']:.0%}. Length {m['width']:.1f} us (should be 10). "
            f"False flashes {m['false']:.1%}. Wobble {m['wobble']:.0f} ns")
    else:
        say(f"GP16 was high {m['lit']:.0%} of the time (about 16% is right)")
    problem = judge(m, stage)
    if problem == "pass":
        link = EdgeLink(beam)
        try:
            link.tune()
            if not messages(link):
                problem = "messages"
        except NoSignal:
            problem = "messages"
    if problem == "pass":
        say(f"Messages arrive. Best speed here: about {link.speed:.0f} kbit/s")
        if stage == "block":
            problem = block(beam, link, say)
    say(explain(problem, stage))
    return problem


def block(beam, link, say):
    say(f"\nBLOCK the beam now and hold it. You have {WAIT} seconds")
    if not wait_for(beam, True, say):
        return "leak"
    if link.send(b"BLOCKED", tries=2)[0] is not None:
        return "leak"
    say("Good, nothing gets through.\n\nCLEAR the beam now")
    if not wait_for(beam, False, say):
        return "not_back"
    if not messages(link):
        return "messages"
    say("Messages arrive again")
    return "pass"


def quick(beam):
    """Share of the time that GP16 is high"""
    return float(np.mean(beam.record(pattern(1)[0])[0]))


def receiver(beam, say=print, ask=lambda text: input("\n" + text + ": ")):
    """Checks the receiver with the Pico as the meter. -> name of the problem, or "pass" """
    ask("Run one test wire from GP26 (pin 31) to the potentiometer's middle pin. Never touch it to VBUS. Press Enter")
    say(f"Turn the knob slowly until it stays at 1.0 V. You have {4 * WAIT} seconds")
    end, row = time.time() + 4 * WAIT, 0
    while row < 8:
        if time.time() > end:
            say(explain("knob", "receiver"))
            return "knob"
        v = beam.volts()
        row = row + 1 if KNOB_V[0] <= v <= KNOB_V[1] else 0
        print(f"\r   {v:.2f} V  ", end="", flush=True)
        time.sleep(PAUSE)
    print()
    problem = "pass"
    ask("Good. Move the test wire to MCP6022 pin 3 and press Enter")
    v = beam.volts()
    say(f"Pin 3: {v:.2f} V (should be 0.30)")
    if not PIN3_V[0] <= v <= PIN3_V[1]:
        problem = "pin3"
    if problem == "pass":
        ask("Move the test wire to pin 1. Shade the sensor with your hand and press Enter")
        dark, low = beam.volts(), quick(beam)
        say(f"Pin 1, shaded: {dark:.2f} V (should be 0.25 to 0.60)")
        if not SHADE_V[0] <= dark <= SHADE_V[1]:
            problem = "rest"
    if problem == "pass":
        ask("Hold your phone's light right at the sensor, keep it there and press Enter")
        lit, high = beam.volts(), quick(beam)
        say(f"Pin 1, bright: {lit:.2f} V (should be above 1.2)")
        if lit < BRIGHT_V:
            problem = "blind"
        elif low > 0.05 or high < 0.5:              # some phone lights flicker
            problem = "stuck"
    say(explain(problem, "receiver"))
    if problem == "pass":
        say("Take the test wire out")
    return problem


def yes(text):
    while True:
        said = input(f"\n{text} (y or n): ").strip().lower()[:1]
        if said in ("y", "n"):
            return said == "y"


def sender(beam, say=print, yes=yes):
    """Checks the sender's board with your eyes as the sensor. -> name of the problem, or "pass" """
    def on(seconds):
        end = time.time() + seconds
        while time.time() < end:
            beam.hold()                                 # it goes off by itself soon after the last of these
            time.sleep(0.02)
    say("Point the laser at a piece of paper, away from faces. Look only at the paper, never into the beam")
    problem = "pass"
    if not yes("Is the laser off now?"):
        problem = "always_on"
    else:
        say(f"Watch the paper. The laser comes on for {ON_TIME} seconds")
        on(ON_TIME)
        if not yes("Did a red dot appear?"):
            problem = "never_on"
        elif not yes("Is the dot gone again?"):
            problem = "always_on"
    say(explain(problem, "sender"))
    if problem == "pass":
        say("Next: plug in the receiver's Pico too, aim the laser at its sensor and run: python check_parts.py pair")
    return problem


class Pair:
    """Two Picos that share no clock, used like one: the sender flashes, and the other one's times become a recording"""
    RATE = 25                                           # samples per us in the recording

    def __init__(self, out, ear):
        self.out, self.ear, self.heard, self.level = out, ear, oneway.hear(self, in_order=True), 0.0

    def listen(self):
        for kind, value in self.ear.listen():
            yield kind, (value, time.monotonic())

    def _until_quiet(self, take):
        """Wait until everything that was sent has come in: the voltage comes 10 times a second, behind the flashes"""
        told, start = 0, time.monotonic()
        while told < 3:
            kind, (value, at) = next(self.heard)
            if kind == "volts":                         # one from before the start may have waited here for a while
                self.level, told = value, told + (at > start)
            else:
                take(kind, value)

    def record(self, pulses):
        got = []
        self._until_quiet(lambda *a: None)
        self.out.transmit(pulses)
        self._until_quiet(lambda kind, value: got.append(value) if kind == "runs" else None)
        words = np.concatenate(got).astype(int) if got else np.zeros(0, int)
        # the burst is what lies between two long waits
        cut = np.concatenate(([-1], np.flatnonzero((words & oneway.LONG) * 2 * oneway.CYCLE_US >= 500), [len(words)]))
        i = int(np.argmax(np.diff(cut)))
        burst = words[cut[i] + 1:cut[i + 1]]
        if len(burst) < 2:                              # nothing changed, so only the voltage tells light from dark
            return np.full(5000, float(self.level > 1)), self.RATE
        lit = burst >> 15
        us = (2 * (burst & oneway.LONG) + 4 - lit) * oneway.CYCLE_US
        edge = np.cumsum(us)
        edge = np.concatenate(([0], edge)) * self._clock(np.concatenate(([0], edge[:-1]))[lit == 1], pulses)
        at = np.round((edge + 50) * self.RATE).astype(int)
        x = np.full(at[-1] + 50 * self.RATE, float(1 - lit[0]))
        for a, b, v in zip(at, at[1:], lit):
            x[a:b] = v
        x[at[-1]:] = 1 - lit[-1]
        return x, self.RATE

    @staticmethod
    def _clock(seen, pulses):
        """-> what to multiply the times with, so that the two Picos' clocks agree"""
        sent = np.concatenate(([0], np.cumsum([p for _, p in pulses[:-1]]))) * codec.TICK_US
        apart = (seen[:, None] - sent[None]).ravel()
        count, edges = np.histogram(apart, np.arange(apart.min() - 4, apart.max() + 8, 4)) if len(apart) else ([0], [0])
        if max(count) < 20:
            return 1.0
        off = seen - edges[int(np.argmax(count))] - 2
        near = np.argmin(np.abs(off[:, None] - sent[None]), 1)
        good = np.abs(off - sent[near]) < 6
        slope = np.polyfit(seen[good], sent[near][good], 1)[0] if good.sum() > 20 else 1.0
        return slope if abs(slope - 1) < 5e-4 else 1.0

    def messages(self, setting, sizes=(8, 36, 200)):
        """Do messages of all these sizes arrive?"""
        got = []
        ear, out = oneway.Listener(lambda data, st: got.append(data)), oneway.Sender(self.out)
        sent = [os.urandom(n) for n in sizes]
        for m in sent:
            out.send(m, setting)
        self._until_quiet(ear.take)
        ear.take("quiet")
        return got == sent

    def swapped(self):
        """The same two Picos, each doing the other's job"""
        self.heard.close()                              # the one that listened must stop before it can send
        return Pair(self.ear, self.out)

    def close(self):
        self.heard.close()
        self.out.s.close()
        self.ear.s.close()


def pair(beam, say=print):
    """Checks a sender and a receiver that share nothing but light. -> name of the problem, or "pass" """
    m = measure(beam)
    if m["there"] < 0.2:                                # no light got across. Perhaps it is the other Pico that has the laser
        other = beam.swapped()
        m2 = measure(other)
        if m2["there"] > 0.5:
            say("The two Picos were mixed up: the laser is on the other one's board. Checked the right way round instead")
            beam, m = other, m2
        else:
            beam = other.swapped()
    if "width" in m:
        say(f"Flashes seen: {m['there']:.0%}. Length {m['width']:.1f} us (should be 10). "
            f"False flashes {m['false']:.1%}. Wobble {m['wobble']:.0f} ns")
    say(f"Voltage on the receiver's GP26: {beam.level:.2f} V")
    problem = judge(m, "pair")
    if problem == "pass":
        best = next((s for s in ("fastest", "faster", "fast", "quick", "safe") if beam.messages(s)), None)
        if best:
            say(f"Messages arrive. Fastest setting that works here: {best}")
        else:
            problem = "messages"
    if problem == "low":
        say("\n".join(["", TITLE["low"], *PAIR_LOW]))
    else:
        say(explain(problem, "pair"))
    if problem == "pass":
        say("Now open both pages: python send_page.py and python listen_page.py")
    return problem


def connect_pair(port, yes=yes):
    """Finds out which Pico is the sender by blinking one. port: the sender's, if you already know"""
    picos = [p for p, _ in find_picos()]
    if len(picos) != 2:
        raise SetupProblem(f"This check needs both Picos plugged into this laptop, and {len(picos) or 'none'} can be found.\n"
                           "  - Use USB cables that carry data: some only charge")
    both = {}
    for p in picos:
        both[p] = connect(p)
        both[p].check()
    if port not in picos:
        both[picos[0]].blink()
        port = picos[0] if yes("A green light is blinking on one Pico. Is that the one on the laser's board?") else picos[1]
    return Pair(both.pop(port), both.popitem()[1])


def volts(beam):
    print("Voltage on GP26 (pin 31). Never touch that wire to VBUS. Press Ctrl+C to stop")
    try:
        while True:
            print(f"\r   {beam.volts():.2f} V  ", end="", flush=True)
            time.sleep(PAUSE)
    except KeyboardInterrupt:
        print()


def main():
    ap = argparse.ArgumentParser(description="Check one step of the build")
    ap.add_argument("stage", choices=("wire", "receiver", "led", "laser", "block", "volts", "sender", "pair"))
    ap.add_argument("--port", help="serial port, found automatically if left out. For pair: the sender's")
    ap.add_argument("--demo", action="store_true", help="simulate a good link, no hardware needed")
    a = ap.parse_args()
    say = print
    if a.demo and a.stage in ("receiver", "volts", "sender", "pair"):
        sys.exit("This check needs real parts. Try: python check_parts.py led --demo")
    try:
        if a.demo:
            print("Simulated beam, not real parts")
            beam = Demo(0, 0.01 if a.stage == "wire" else 0.05)

            def say(text):              # the simulated hand
                print(text)
                if "BLOCK the" in text or "CLEAR the" in text:
                    beam.drop = float("BLOCK the" in text)
        elif a.stage == "pair":
            sys.exit(pair(connect_pair(a.port)) != "pass")
        else:
            beam = connect(a.port or only_pico())
        if a.stage == "sender":
            sys.exit(sender(beam) != "pass")
        if a.stage == "volts":
            volts(beam)
            return
        if a.stage == "receiver":
            sys.exit(receiver(beam) != "pass")
        sys.exit(check(beam, a.stage, say) != "pass")
    except SetupProblem as e:
        sys.exit("\nPICO NOT READY: " + str(e))
    except OldFiles as e:
        sys.exit(f"\nPICO NOT READY: {e}")
    except OSError as e:
        sys.exit(f"\nLOST THE PICO: {e}\n  - Check the USB cable, unplug the Pico, plug it back in, and run this again")
    except KeyboardInterrupt:
        sys.exit("\nStopped")


if __name__ == "__main__":
    main()
