"""Draws comparison.png from with_repair.json and fair_repair.json."""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
load = lambda f: json.load(open(os.path.join(here, f)))
WOBBLE = 60
onoff = next(r for r in load("fair_repair.json") if r["wobble_ns"] == WOBBLE)
gaps = {r["step_us"]: r for r in load("with_repair.json") if r["wobble_ns"] == WOBBLE and r["receiver"] == "shape" and r["need_nw"]}
rows = [("On-off keying", onoff)] + [(f"Gap code, {s:g} µs steps", gaps[s]) for s in (1.0, 0.8, 0.6)]
plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), facecolor="#ffffff")
for ax, key, title in ((axes[0], "kbps", "Speed, kbit/s (higher is better)"),
                       (axes[1], "fj_per_bit", "Light needed per bit, fJ (lower is better)")):
    v = [r[key] for _, r in rows]
    for i, x in enumerate(v):
        ax.barh(i, x, height=0.5, color="#257de0" if i else "#b9b9b9")
        ax.text(x + max(v) * 0.02, i, f"{x:.0f}", va="center", color="#191919", fontsize=12)
    ax.set_yticks(range(len(rows)), [n for n, _ in rows], fontsize=12, color="#191919")
    ax.invert_yaxis()
    ax.set_xlim(0, max(v) * 1.15)
    ax.set_xticks([])
    ax.tick_params(length=0)
    for s in ax.spines.values(): s.set_visible(False)
    ax.set_title(title, loc="left", fontsize=12, color="#666666", pad=10)
fig.suptitle("The gap code is faster, and needs more light (simulated)", x=0.02, ha="left", fontsize=15, weight="bold", color="#191919")
fig.text(0.02, 0.02, f"Same laser, sensor, repair code and {WOBBLE} ns of timing wobble. Light is the least at which 99% of blocks arrive.", fontsize=10, color="#666666")
fig.tight_layout(rect=(0, 0.05, 1, 0.95), w_pad=4)
fig.savefig(os.path.join(here, "comparison.png"), dpi=150)
