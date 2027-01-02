"""What if the laser may flash faster than its 50 kHz rating? Simulated.

On-off keying, the run-length code of hard disks and the edge code, with nothing on or off for less than each time. 14 ns of wobble, no flashes lost, 20 bursts of 3 blocks each.
Two lasers: one that follows at once, and one that takes time to switch (time constant 2 us). Which is closer to ours has not been measured.
Run: python tests/link/shorter_flashes.py (about 5 minutes) -> shorter_flashes.json
"""
import json
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import compare_codes
from link import Demo

a = types.SimpleNamespace(shortest=[10, 8, 5, 4, 3, 2.4, 2], rounds=20, demo=True, port=None, note="")
out = {}
for laser, slow in (("follows at once", None), ("time constant 2 us", (2, 2, 0.5))):
    out[laser] = {}
    with tempfile.TemporaryDirectory() as folder:
        for us, tally in compare_codes.shorter(Demo(0, 0.014, seed=1, slow=slow), a, folder):
            out[laser][us] = {way: {k: t[k] for k in ("kbps", "arrived", "sent", "wrong")} for way, t in tally.items()}
with open(os.path.join(HERE, "shorter_flashes.json"), "w") as f:
    json.dump(out, f, indent=1)
for laser, rows in out.items():
    print(f"\nA laser that {laser}" if laser.startswith("follows") else f"\nA laser with a {laser}")
    for us, t in rows.items():
        plain, run, best = t["on-off keying"]["kbps"], t["run-length (2,7)"]["kbps"], max(x["kbps"] for way, x in t.items() if way.startswith("edge"))
        print(f"   {us:4} us: on-off keying {plain:4.0f} kbit/s, run-length {run:4.0f}, edge code {best:4.0f}: {best / plain:.1f} and {best / max(run, 1):.1f} times")
