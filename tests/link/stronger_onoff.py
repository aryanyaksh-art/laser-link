"""How much faster could on-off codes be under the same rule: nothing on or off for less than 10 us? Arithmetic only, nothing is simulated.

Plain on-off keying uses 10 us bits. Run-length codes, as on CDs and hard disks, use finer bits but never change twice within 10 us.
d: at least d + 1 fine bits between two changes, so a fine bit lasts 10 / (d + 1) us. The limit for any such code is log2(x) bits per fine bit,
with x^(d+1) = x^d + 1 (Shannon, 1948). The edge code is in the same family, with d = 49 at 0.2 us.
Repair costs all of them the same share as on-off keying here: 88.7 of 100 kbit/s are left.
Run: python tests/link/stronger_onoff.py
"""
import math

SHARE = 88.7 / 100


def limit(d):
    low, high = 1.0, 2.0
    while high - low > 1e-13:
        x = (low + high) / 2
        low, high = (low, x) if x ** (d + 1) > x ** d + 1 else (x, high)
    return math.log2(low) * (d + 1) / 10 * 1000


print("Known code                     before repair   with repair   the edge code's 334.3 is")
for name, d, rate in (("Plain on-off keying", 0, 1), ("(1,7) code, hard disks", 1, 2 / 3), ("EFM, CDs", 2, 8 / 17), ("(2,7) code, EFMPlus on DVDs", 2, 1 / 2)):
    raw = rate * (d + 1) / 10 * 1000
    print(f"{name:30} {raw:6.1f} kbit/s {raw * SHARE:8.1f} kbit/s {334.3 / raw / SHARE:6.1f} times as fast")
print("\nThe limit of any code, no noise and no repair")
for d in (0, 1, 2, 4, 9, 24, 49):
    print(f"   {10 / (d + 1):5.2f} us steps: {limit(d):6.1f} kbit/s")
