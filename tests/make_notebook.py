"""Builds check_our_results.ipynb: one file a reviewer can run in Google Colab.

The code in it is copied from software/ and tests/link/, so run this again after
changing either. Nothing is uploaded.
"""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
FILES = ["software/codec.py", "software/blocks.py", "software/finebit.py", "software/edgecode.py", "software/finer.py", "software/receive.py", "software/onoff.py", "software/runlength.py", "software/ppm.py", "software/link.py", "software/talk.py", "software/compare_codes.py",
         "software/test_codec.py", "software/test_link.py", "software/test_edgecode.py", "tests/link/compare.py", "tests/link/with_repair.py",
         "tests/link/fair_repair.py", "tests/link/ppm_repair.py", "tests/link/edge_light.py", "tests/link/light_range.py", "tests/link/chart.py"]
read = lambda p: open(os.path.join(ROOT, p), encoding="utf-8").read().replace("\r\n", "\n")
cells = []

def add(kind, text, **meta):
    c = dict(cell_type=kind, metadata=meta, source=text.strip("\n").splitlines(True))
    if kind == "code":
        c.update(execution_count=None, outputs=[])
    cells.append(c)

add("markdown", """
# Laser link: check our results

This runs our simulations from scratch. In Colab, choose **Runtime > Run all**. It takes about 20 minutes and needs no GPU.

We send data in the timing of laser flashes, in two ways:

- **Gap code:** the time between flashes carries the data. This is a known method, called digital pulse interval modulation (DPIM).
- **Edge code:** the length of each flash carries data too. This is also a known idea, called digital pulse interval and width modulation (DPIWM).

Our part is fitting them to a cheap laser that can flash at most 50,000 times a second, with repair for lost flashes.

**The claim:** with the same laser, sensor, and repair, the edge code is up to 3.3 times as fast as on-off keying and about twice as fast as pulse-position modulation (PPM). It needs more light per bit than on-off keying: 7 times as much at its top speed, and 1.7 times at its gentlest setting here.

The gap code is our older version. It keeps its own smaller blocks, so its speed is not a like-for-like comparison.

Everything here is simulated. Speeds count laser time only.
""")
add("markdown", "## 1. The code\n\nThese cells write our files to disk. `codec.py` holds the gap code, `blocks.py` holds the blocks and repair that the other codes share, `edgecode.py` holds the edge code, `finebit.py` repairs its finest bit, `finer.py` has even finer steps, `receive.py` finds the flashes, `onoff.py` is on-off keying, `runlength.py` is the run-length code of hard disks, and `ppm.py` is pulse-position modulation.")
add("code", "import os\nTOP = os.getcwd()\nfor d in ('software', 'tests/link'):\n    os.makedirs(d, exist_ok=True)")
for f in FILES:
    add("code", f"%%writefile {f}\n" + read(f), jupyter={"source_hidden": True}, cellView="form")
add("markdown", "## 2. Tests\n\nLost flashes, false flashes, blocked beams, timing errors and empty signals. \"Wrong data\" counts blocks accepted with bad contents, and must be 0.")
add("code", "!cd software && python test_codec.py")
add("code", "!cd software && python test_link.py")
add("code", "!cd software && python test_edgecode.py")
add("markdown", "## 3. Every method on the same simulated beam\n\n1% of flashes lost and 60 ns of timing wobble. They take turns, burst by burst.")
add("code", "!cd software && python compare_codes.py --demo --rounds 25 --drop 1 --wobble 60 | tr '\\r' '\\n' | grep -v round")
add("markdown", "## 4. How much light each needs\n\nThe least light at which 99% of blocks arrive, with a model of the sensor, the amplifier and their noise. This is the slow step, about 10 minutes on Colab.")
add("code", "!cd tests/link && python fair_repair.py && python with_repair.py")
add("markdown", "Now three rows with many more blocks at each brightness: PPM, the gap code and the edge code, at the same 1 us step. Remove the names to run every pattern, which takes much longer.")
add("code", "!cd tests/link && python light_range.py '16-PPM, 1.0 us' 'Gap code, 1.0 us' 'Edge code, 1.0 us'")
add("code", "!cd tests/link && python chart.py\nfrom IPython.display import Image, display\ndisplay(Image(os.path.join(TOP, 'tests/link/comparison.png')))")
add("markdown", "## 5. Do you get our numbers?\n\nOur published values, against the ones you just made.")
ours = {k: json.loads(read(f"tests/link/{k}.json")) for k in ("fair_repair", "with_repair")}
ours = {k: [{x: r.get(x) for x in ("receiver", "step_us", "wobble_ns", "kbps", "fj_per_bit")} for r in v] for k, v in ours.items()}
wide = json.loads(read("tests/link/light_range.json"))
wide = {k: {x: wide[k][x] for x in ("kbps", "fj_per_bit", "low", "high")} for k in ("16-PPM, 1.0 us", "Gap code, 1.0 us", "Edge code, 1.0 us")}
add("code", "import json\nours = json.loads('''" + json.dumps(ours) + "''')\nwide = json.loads('''" + json.dumps(wide) + "''')\n" + """
same = total = 0
for name, rows in ours.items():
    for a, b in zip(rows, json.load(open(os.path.join(TOP, 'tests/link', name + '.json')))):
        what = 'on-off keying' if a['step_us'] is None else f"gap code {a['step_us']} us, {a['receiver']}"
        ok = all(a[k] == b.get(k) for k in ('kbps', 'fj_per_bit'))
        same, total = same + ok, total + 1
        print(f"{what:24} {a['wobble_ns']} ns   ours {a['kbps']} kbit/s, {a['fj_per_bit']} fJ   yours {b.get('kbps')} kbit/s, {b.get('fj_per_bit')} fJ   {'same' if ok else 'DIFFERENT'}")
new = json.load(open(os.path.join(TOP, 'tests/link/light_range.json')))
for name, a in wide.items():
    ok = all(a[k] == new[name][k] for k in a)
    same, total = same + ok, total + 1
    print(f"{name:24} many blocks    ours {a['kbps']:.1f} kbit/s, {a['fj_per_bit']:.1f} fJ   yours {new[name]['kbps']:.1f} kbit/s, {new[name]['fj_per_bit']:.1f} fJ   {'same' if ok else 'DIFFERENT'}")
print(f"\\n{same} of {total} the same. None means 99% was never reached.")
""")
nb = dict(cells=cells, metadata=dict(kernelspec=dict(name="python3", display_name="Python 3", language="python"), language_info=dict(name="python")), nbformat=4, nbformat_minor=4)
out = os.path.join(HERE, "check_our_results.ipynb")
json.dump(nb, open(out, "w", encoding="utf-8", newline="\n"), indent=1)
print("Wrote", os.path.normpath(out), len(cells), "cells")
