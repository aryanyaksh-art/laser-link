"""Draws comparison.png: speed against light per bit for the patterns that share the same blocks, from light_range.json.

Patterns missing from that file come from with_repair.json and fair_repair.json, if they are there.
"""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
load = lambda f: json.load(open(os.path.join(here, f))) if os.path.exists(os.path.join(here, f)) else {}
STEPS = (0.2, 0.4, 0.6, 0.8, 1.0)
INK, SOFT, EDGE, PPM, OOK = "#191919", "#666666", "#1baf7a", "#eb6834", "#191919"

all_ = {"On-off keying": next((r for r in load("fair_repair.json") if r["wobble_ns"] == 60), None)}
all_.update({f"Gap code, {r['step_us']} us": r for r in load("with_repair.json")
             if r["wobble_ns"] == 60 and r["receiver"] == "shape" and r["fj_per_bit"]})
all_.update(load("light_range.json"))
point = lambda name: (all_[name]["fj_per_bit"], all_[name]["kbps"])

plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
fig, ax = plt.subplots(figsize=(10, 6.4), facecolor="#ffffff")
ax.set_xscale("log")
def line(form, color, title, at, below):
    pts = [(s, *point(form.format(s))) for s in STEPS if all_.get(form.format(s), {}).get("fj_per_bit")]
    if not pts:
        return
    ax.plot([p[1] for p in pts], [p[2] for p in pts], "-o", color=color, lw=2, ms=9, mec="#ffffff", mew=2, zorder=3)
    for s, x, y in pts:
        ax.annotate(f"{s:g} µs", (x, y), (0, -20) if below else (-9, 9), textcoords="offset points", ha="center" if below else "right", color=SOFT, fontsize=10)
    ax.annotate(title, at, color=INK, fontsize=13, weight="bold", ha="center")
line("Edge code, {} us", EDGE, "Edge code (ours)", (130, 280), False)
line("16-PPM, {} us", PPM, "16-PPM", (150, 108), True)
x, y = point("On-off keying")
ax.plot(x, y, "s", color=OOK, ms=10, mec="#ffffff", mew=2, zorder=3)
ax.annotate("On-off keying", (x, y), (0, -22), textcoords="offset points", ha="center", color=INK, fontsize=13, weight="bold")
ax.set_xlim(38, 470)
ax.set_ylim(55, 315)
ax.set_xticks([50, 100, 200, 400], ["50", "100", "200", "400"])
ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
ax.set_xlabel("Light needed per bit, fJ (further left is better)", color=SOFT, fontsize=11)
ax.set_ylabel("Speed, kbit/s (higher is better)", color=SOFT, fontsize=11)
ax.grid(color="#ececec", lw=1)
ax.tick_params(length=0, colors=SOFT, labelsize=11)
for s in ax.spines.values(): s.set_visible(False)
fig.suptitle("The edge code is 3.3 times as fast as on-off keying (simulated)", x=0.02, ha="left", fontsize=15, weight="bold", color=INK)
fig.text(0.02, 0.02, "Same laser, sensor, blocks, repair and 60 ns of timing wobble. Labels show the timing step. Light is the least at which 99% of blocks arrive.", fontsize=9.5, color=SOFT)
fig.tight_layout(rect=(0, 0.05, 1, 0.98))
fig.savefig(os.path.join(here, "comparison.png"), dpi=150)
