"""Runs on the Pico at power-up. The laptop programs drive it over USB.

Laptop sends:  S<rate in 100 kHz, 4 hex digits><length in us, 6 hex digits><pulse words, 8 hex digits each>
Pico replies:  R<recording of the receiver pin, in base64>
Laptop sends:  V        Pico replies: V<voltage on GP26 (pin 31), in millivolts>
"""
import binascii
import gc
import sys
from machine import ADC
try:
    from laser_link import Link
except ImportError:
    pass            # already pasted in

link = Link()
link.reserve()
meter = ADC(26)
gc.collect()
print("READY")
while True:
    line = sys.stdin.readline().strip()
    if line == "?":
        print("READY")
    elif line == "V":
        print("V%d" % (sum(meter.read_u16() for _ in range(200)) * 3300 // (200 * 65535)))
    elif line[:1] == "S":
        try:
            gc.collect()
            count = (len(line) - 11) // 8
            if count > len(link.words):
                raise ValueError("burst too long")
            for i in range(count):
                link.words[i] = int(line[11 + 8 * i:19 + 8 * i], 16)
            seen = link.record(count, int(line[5:11], 16), int(line[1:5], 16) * 100000)
            sys.stdout.write("R")
            n = len(seen)
            for i in range(0, n, 384):          # 384 words = 1536 bytes, a multiple of 3
                sys.stdout.write(binascii.b2a_base64(seen[i:i + 384])[:-1].decode())
            print()
        except (ValueError, IndexError, MemoryError, OSError) as e:
            print("E", e)
