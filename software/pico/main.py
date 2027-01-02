"""Runs on the Pico at power-up. The laptop programs drive it over USB.
The same two files go on every Pico: one that does both jobs, one that only sends, or one that only listens.
The laser stays off until the laptop asks for light.

Laptop sends:  S<rate in 100 kHz, 4 hex digits><ticks, 1 hex digit><length in us, 5 hex digits><pulse words, 8 hex digits each>
Pico replies:  R<recording of the receiver pin, in base64>
               Ticks: how many times the 0.2 us tick of the pulse words is halved, 0 to 2
Laptop sends:  V        Pico replies: V<voltage on GP26 (pin 31), in millivolts>

For two Picos:
Laptop sends:  N        Pico replies: N4 (the version of this file. Files from before two Picos do not answer, and N3 has no short ticks)
Laptop sends:  B        Pico replies: B, and blinks its green light, to show which Pico it is
Laptop sends:  T<ticks, 1 hex digit><number of pulse words, 3 hex digits><pulse words, in base64>      Pico replies: T, once it is being sent
Laptop sends:  L        Pico listens until the next line comes, which it then obeys (an empty one just stops it), and sends:
    F<light and dark times, 2 bytes each, in base64>        as they come. See _pack in laser_link.py
    Q        nothing has changed for 2 ms, and every time has been sent
    O        the laptop was too slow, and some times are lost
    V<millivolts>        10 times a second
    L        it has stopped
"""
import binascii
import gc
import select
import sys
import time
from machine import ADC, Pin
try:
    from laser_link import RING, Link, _pack
except ImportError:
    pass            # already pasted in

link = Link()
link.reserve()
meter = ADC(26)
light = Pin("LED", Pin.OUT)         # the green one on the Pico: on while it listens
packed = bytearray(2 * 510)         # a multiple of 3
typed = select.poll()
typed.register(sys.stdin, select.POLLIN)


def read():
    """The next line from the laptop"""
    try:
        line = sys.stdin.readline().strip()
    except (UnicodeError, MemoryError):
        return ""
    # a program that was stopped while it was sending leaves half a command. The next one always asks "?" first
    return "?" if line[-1:] == "?" else line


def millivolts():
    return sum(meter.read_u16() for _ in range(200)) * 3300 // (200 * 65535)


def listen():
    """Pass on every light and dark time until the laptop sends a line. -> that line"""
    link.listen()
    light.on()
    sent = seen = 0
    quiet = True
    changed = told = time.ticks_us()
    while not typed.poll(0):
        now = time.ticks_us()
        n = link.heard()
        if n > 1 << 29 and (quiet or n > 3 << 28):      # the counter would stop at 1 << 30: start it again while it is dark
            link.deaf()
            link.listen()
            print("O")
            n = sent = seen = 0
        if n != seen:
            seen, changed, quiet = n, now, False
        still = time.ticks_diff(now, changed) > 2000
        if n - sent > RING - 600:       # the rest may be written over while it is being read
            print("O")
            sent = n
        elif n - sent >= 510 or (still and n > sent):
            some = min(n - sent, 510)
            _pack(link.ring, sent, some, packed)
            sys.stdout.write("F")
            sys.stdout.write(binascii.b2a_base64(memoryview(packed)[:2 * some]).decode())
            sent += some
        elif still and not quiet:
            print("Q")
            quiet = True
        elif time.ticks_diff(now, told) > 100000:
            print("V%d" % millivolts())
            told = now
    link.deaf()
    light.off()
    print("L")
    return read()


gc.collect()
print("READY")
line = ""
while True:
    line = line or read()
    if line == "L":
        line = listen()
        continue
    if line == "?":
        print("READY")
    elif line == "V":
        print("V%d" % millivolts())
    elif line == "N":
        print("N4")
    elif line == "B":
        print("B")
        for i in range(12):
            light.toggle()
            time.sleep_ms(120)
    elif line[:1] == "T":
        try:
            gc.collect()
            pulses = binascii.a2b_base64(line[5:])
            if len(pulses) != 4 * int(line[2:5], 16):
                raise ValueError("part of the burst is missing")
            link.transmit(pulses, int(line[1], 16))
            print("T")
        except (ValueError, MemoryError, OSError) as e:
            print("E", e)
    elif line[:1] == "S":
        try:
            gc.collect()
            count = (len(line) - 11) // 8
            if count < 1 or len(line) % 8 != 3:     # a count below 1 would send the Pico's whole memory as flashes
                raise ValueError("part of the burst is missing")
            if count > len(link.words):
                raise ValueError("burst too long")
            for i in range(count):
                link.words[i] = int(line[11 + 8 * i:19 + 8 * i], 16)
            seen = link.record(count, int(line[6:11], 16), int(line[1:5], 16) * 100000, int(line[5], 16))
            sys.stdout.write("R")
            n = len(seen)
            for i in range(0, n, 384):          # 384 words = 1536 bytes, a multiple of 3
                sys.stdout.write(binascii.b2a_base64(seen[i:i + 384])[:-1].decode())
            print()
        except (ValueError, IndexError, MemoryError, OSError) as e:
            print("E", e)
    line = ""
