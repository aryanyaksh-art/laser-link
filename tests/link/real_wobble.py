"""How much timing wobble is in the saved recordings of the real laser?

Reads measurements/2026-12-31_183018.npz, decodes each recording, and compares every edge with when it was sent.
Nothing is sent and nothing is changed. Run: python tests/link/real_wobble.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import edgecode

raw = np.load(os.path.join(HERE, "..", "..", "measurements", "2026-12-31_183018.npz"))

print("Edge code: both ends of every flash")
for name, step, rate in (("edge_0.2_us_(finest_bit_88%_data)", 0, 25), ("edge_1.0_us", 5, 12.5)):       # rate: samples per us
    k = edgecode.get(step)
    for i in range(3):
        on, off = edgecode.find_edges(np.unpackbits(raw[f"{name}_{i}"]), rate)
        got, _ = k.decode(on, off)
        run = edgecode.match(on, off, *k.times(k.burst([k.blocks.make(j, *got[j]) for j in range(3)])))
        print(f"   {k.step_us:.1f} us steps, recording {i}: {edgecode.EdgeFix().spread([run]) * 1000:4.1f} ns")
        if not step:                                                    # 5 looks in every step, by the clock that also sent it
            x = np.diff(np.unpackbits(raw[f"{name}_{i}"]).astype(int), prepend=0)
            up, down = np.flatnonzero(x == 1), np.flatnonzero(x == -1)
            places = [np.bincount((t - up[0]) % 5, minlength=5).tolist() for t in (up, down)]
            print(f"      on which of the 5 looks in a step: starts {places[0]}, ends {places[1]}")

print("Gap code: only when flashes start")
same = gaps = 0
for name, step in (("gap_0.4_us", 10), ("gap_1.0_us", 25)):             # step: in samples of 40 ns
    for i in range(3):
        x = np.unpackbits(raw[f"{name}_{i}"]).astype(int)
        apart = np.diff(np.flatnonzero(np.diff(np.append(0, x)) == 1))
        same, gaps = same + int((apart % step == 0).sum()), gaps + len(apart)
print(f"   {same} of {gaps} gaps are exactly right, to the sample")
