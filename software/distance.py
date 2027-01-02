"""Measures how well the link works at each distance, with two Picos.

On the sending laptop:      python distance.py send       sends the same test over and over, until Ctrl+C
On the receiving laptop:    python distance.py listen     asks for the distance, measures, asks for the next one
Both Picos on one laptop:   python distance.py both
Look at what there is:      python distance.py chart      draws measurements/distance.png again
                            python distance.py again      works everything out again from the raw recordings
No hardware:                python distance.py listen --demo

Every pass of the test holds the laser on for a second, to measure the signal, and then sends 60 blocks at each speed setting, once.
The receiver knows what was sent, so it can count what is missing and what is wrong. It measures 5 whole passes, 300 blocks a setting.

Each distance gets two files in measurements/: the raw light and dark times (.npz), and what came out of them (.json).
The raw file is saved first. Ctrl+C halfway keeps what was recorded until then, and counts the whole passes in it.
"""
import argparse
import binascii
import itertools
import json
import os
import pathlib
import random
import sys
import threading
import time
from functools import lru_cache

import numpy as np

import check_parts
import edgecode
import oneway
from compare_codes import interval
from link import DARK, OldFiles
from oneway import HEAD, KINDS, NAMES, code, room

BLOCKS, PASSES = 60, 5
HOLD = 1.0                  # seconds of steady light in every pass
STEADY = np.tile(np.array([0x8000 | oneway.LONG, 100], np.uint16), 12)           # what the listening Pico reports of it, for simulated light
FOLDER = pathlib.Path(__file__).resolve().parent.parent / "measurements"


@lru_cache(64)
def truth(number):
    """What message number is made of -> (setting, its bytes, the check of them that every block carries)"""
    setting = NAMES[number % len(NAMES)]
    data = random.Random(number).randbytes(room(setting) * BLOCKS)
    return setting, data, binascii.crc32(data)


def messages(n):
    """The message numbers of pass n"""
    return [(n * len(NAMES) + i) % 65536 for i in range(len(NAMES))]


@lru_cache(None)
def light(setting):
    """Seconds of laser time for one message, training included"""
    return sum(us for _, _, us in oneway.plan(truth(NAMES.index(setting))[1], 0, setting, 1)) / 1e6


def pass_time():
    return HOLD + DARK + sum(map(light, NAMES))


def send(beam, stop=lambda: False, say=lambda text: None):
    pass_time()                                             # the codes' tables take a few seconds the first time
    for n in itertools.count(1):
        end = time.monotonic() + HOLD
        while time.monotonic() < end and not stop():
            beam.hold()
            time.sleep(0.02)
        time.sleep(DARK)
        for number in messages(n):
            setting, data, _ = truth(number)
            for _, pulses, us in oneway.plan(data, number, setting, 1):
                if stop():
                    return
                beam.transmit(pulses)
            time.sleep(us / 1e6)
        say(f"\rPass {n} sent. Ctrl+C stops ")


class Recording:
    """Everything the listening Pico reported, in order. marks: (light and dark times that came before it, what, value)"""
    WHAT = "volts", "quiet", "lost"

    def __init__(self, words=(), marks=()):
        self.words, self.marks = [np.asarray(words, np.uint16)], [tuple(m) for m in marks]
        self.size = len(words)

    def add(self, kind, value):
        if kind == "runs":
            self.words.append(np.asarray(value, np.uint16))
            self.size += len(value)
        else:
            self.marks.append((self.size, self.WHAT.index(kind), value or 0.0))

    def arrays(self):
        return {"words": np.concatenate(self.words), "marks": np.array(self.marks, float).reshape(-1, 3)}

    def play(self):
        words, at = np.concatenate(self.words), 0
        for before, what, value in self.marks + [(self.size, 1, 0)]:
            if before > at:
                yield "runs", words[at:int(before)]
                at = int(before)
            yield self.WHAT[int(what)], value

    def volts(self):
        return [v for _, what, v in self.marks if what == 0]

    def starts(self):
        """Where each pass begins, as places in the recording. Only its second of steady light is that long without a change, and it can
        be seen when no data arrives at all. The voltage comes 10 times a second: less than a second between them is one light, and a hand"""
        steady = np.flatnonzero(np.concatenate(self.words) == 0x8000 | oneway.LONG)
        tenths = np.searchsorted([at for at, what, _ in self.marks if what == 0], steady, "right")
        return steady[np.diff(tenths, prepend=-99) >= 10].tolist()


class Tester(oneway.Listener):
    """The link's own receiver, except that it knows the test and keeps count"""

    def __init__(self):
        super().__init__(lambda *a: None)
        self.got, self.first, self.last = {}, None, None    # got: {message number: {block: is it right}}. first, last: passes seen
        self.timed, self.now = [], []                       # timed: (setting, edges seen, edges sent, share of flashes lost)

    def _block(self, index, last, data):
        number, total, check = (int.from_bytes(data[a:b], "big") for a, b in ((0, 2), (2, 4), (4, 8)))
        if not total:                                       # training: it says which setting comes next
            super()._block(index, last, data)
        if total != (KINDS.index("text") << 14 | BLOCKS) or index >= BLOCKS:
            return
        setting, whole, right = truth(number)
        if check != right:                                  # somebody else's message
            return
        size = room(setting)
        self.got.setdefault(number, {})[index] = data[HEAD:] == whole[index * size:(index + 1) * size]
        self.last = number // len(NAMES)
        self.first = self.last if self.first is None else self.first
        self.stats["blocks"] += 1
        self.now.append((number, index, last, data))

    def _read(self, on, off):
        self.now = []
        ok = super()._read(on, off)
        if self.now and all(self.got[n][i] for n, i, _, _ in self.now):
            first = min(i for _, i, _, _ in self.now) // oneway.per_burst(truth(self.now[0][0])[0]) * oneway.per_burst(truth(self.now[0][0])[0])
            self.timed.append((self.now[0][0], first, on, off, self.clock))
        return ok


def sent_edges(number, first):
    """When the laser switched on and off in the burst that starts with this block, in us of the sender's clock"""
    setting, data, check = truth(number)
    k, size = code(setting), room(setting)
    head = number.to_bytes(2, "big") + BLOCKS.to_bytes(2, "big") + check.to_bytes(4, "big")
    return k.times(k.burst([k.blocks.make(i, i == BLOCKS - 1, head + data[i * size:(i + 1) * size])
                            for i in range(first, min(first + oneway.per_burst(setting), BLOCKS))]))


def timing(timed, most=60):
    """Compares edges seen with edges sent -> what goes in the summary"""
    runs, lost = [], []
    for number, first, on, off, clock in timed[::max(1, len(timed) // most)]:
        sent = [t * (1 + clock) for t in sent_edges(number, first)]
        run = edgecode.match(on, off, *sent)
        if not run:
            continue
        lost.append(1 - len(run[0]) / len(sent[0]))
        on, off, sent_on, sent_off = run                    # the clock once more, now from every edge
        slope = np.polyfit(np.concatenate((sent_on, sent_off)), np.concatenate((on - sent_on - np.median(on - sent_on), off - sent_off - np.median(off - sent_off))), 1)[0]
        runs.append((on, off, sent_on * (1 + slope), sent_off * (1 + slope)))
    if len(runs) < 8:
        return {"wobble_ns": None, "uncorrected_ns": None, "flashes_lost": float(np.mean(lost)) if lost else None}
    fix = edgecode.EdgeFix().learn(runs[::2][:12])          # learned from some bursts, tried on others
    return {"wobble_ns": fix.spread(runs[1::2]) * 1000, "uncorrected_ns": edgecode.EdgeFix().spread(runs[1::2]) * 1000,
            "flashes_lost": float(np.mean(lost))}


def analyse(recording, passes=PASSES):
    """-> the numbers for one distance, from the raw recording alone"""
    ear, at, seen = Tester(), 0, []                         # seen: (passes begun, the number of the pass that a block came from)
    starts = recording.starts()
    for kind, value in recording.play():
        at += len(value) if kind == "runs" else 0
        before = ear.stats["blocks"]
        ear.take(kind, value)
        if ear.stats["blocks"] > before:
            seen.append((np.searchsorted(starts, at), ear.last))
        if ear.first is not None and ear.last > ear.first + passes:
            break
    # The steady light shows where passes begin. Blocks alone cannot: on a poor beam they look like a sender that stopped
    begin = {n - begun + 1 for begun, n in seen} or {1}     # the number of the first pass that was heard from its beginning
    if starts and len(begin) == 1:
        begin, whole = begin.pop(), min(passes, len(starts) - 1)
        complete = whole == passes
    else:                                                   # no steady light to go by. The first pass may have been under way already, so it does not count
        begin, whole = (ear.first or 0) + 1, passes
        complete = ear.first is not None and ear.last > ear.first + passes
    v = recording.volts()
    out = {"lit_v": float(np.percentile(v, 95)) if v else None, "dark_v": float(np.percentile(v, 5)) if v else None,
           "clock_ppm": ear.clock and ear.clock * 1e6, **timing(ear.timed),
           "complete": complete, "whole_passes": whole, "settings": {}}
    for i, setting in enumerate(NAMES):
        got = [ear.got.get(messages(begin + p)[i], {}) for p in range(whole)]
        sent, arrived = whole * BLOCKS, sum(ok for g in got for ok in g.values())
        out["settings"][setting] = {"sent": sent, "arrived": arrived, "wrong": sum(not ok for g in got for ok in g.values()), "share": arrived / sent if sent else None,
                                    "range": [float(x) for x in interval(arrived, sent, oneway.per_burst(setting))] if sent else None,
                                    "kbps": arrived * room(setting) * 8 / (whole * light(setting) * 1000) if sent else None}
    return out


def measure(source, passes=PASSES, say=print, pace=1.0, recording=None):
    """source: what oneway.hear() gives -> Recording that holds that many whole passes, and a bit before and after.
    It only records. Working it out comes later, so that a slow laptop does not look like a bad beam.
    recording: give an empty one to keep what there is when this is stopped"""
    recording, told = recording or Recording(), 0
    end = time.monotonic() + (passes + 2) * 1.3 * pass_time() * pace
    for kind, value in source:
        recording.add(kind, value)
        t = time.monotonic()
        if t > end:
            break
        if t - told > 0.25:
            told = t
            say(f"\r  Recording, {end - t:.0f} s to go  ", end="", flush=True)
    return recording


def aim(source, pressed, say=print):
    """Shows the signal until pressed() is true"""
    seen = []
    while not pressed():
        kind, value = next(source)
        if kind == "volts":
            t = time.monotonic()
            seen = [(a, v) for a, v in seen if t - a < 2 * pass_time()] + [(t, value)]
            best = max(v for _, v in seen)
            say(f"\r  Signal {best:.2f} V{' (aimed)' if best > 3 else '        '}  Press Enter to measure ", end="", flush=True)


def enter():
    """-> a function that tells whether Enter was pressed since"""
    done = threading.Event()
    threading.Thread(target=lambda: (sys.stdin.readline(), done.set()), daemon=True).start()
    return done.is_set


def report(d, say=print):
    number = lambda x, unit, f=".0f": "unknown" if x is None else f"{x:{f}} {unit}"
    say(f"  Signal {number(d['lit_v'], 'V', '.2f')} with the laser on, {number(d['dark_v'], 'V', '.2f')} off. "
        f"Wobble {number(d['wobble_ns'], 'ns')}, before correction {number(d['uncorrected_ns'], 'ns')}")
    for name, s in d["settings"].items():
        if s["sent"]:
            say(f"  {name:7} {s['arrived']:4} of {s['sent']} blocks arrived ({s['share']:.1%}), {s['wrong']} wrong, {s['kbps']:.0f} kbit/s")
    if not any(s["arrived"] for s in d["settings"].values()) and (d["lit_v"] or 0) < (d["dark_v"] or 0) + 0.2:
        say("  No light reached the sensor. Aim until the signal is above 3 V, then measure again. With two laptops, check that the sending one runs: python distance.py send")
    elif not d["whole_passes"]:
        say("  It stopped before one whole pass of the test, so there are no shares")
    elif d["whole_passes"] < d["passes"]:
        say(f"  Only {d['whole_passes']} of {d['passes']} passes were heard from beginning to end. The shares are about those")
    elif not d["complete"]:
        say("  The end of the test was not seen, so some of these shares may be too low. Is the other program still sending?")


def write(f, d):
    """In one go, so that there is never half a file"""
    f.with_suffix(".new").write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(f.with_suffix(".new"), f)


def save(recording, d, folder=None):
    """-> the .json file, next to the raw recording"""
    folder = folder or FOLDER
    folder.mkdir(exist_ok=True)
    start = time.strftime("%Y-%m-%d_%H%M%S_distance") + "_demo" * d["simulated"]
    name = next(n for n in itertools.chain([start], (f"{start}_{i}" for i in itertools.count(2))) if not (folder / (n + ".npz")).exists())
    np.savez_compressed(folder / (name + ".npz"), **recording.arrays())
    write(folder / (name + ".json"), d)
    return folder / (name + ".json")


def saved(folder, demo=False):
    """-> [(file, what is in it)], nearest first"""
    files = [(f, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(folder.glob("*_distance*.json"))]
    return sorted([x for x in files if x[1]["simulated"] == demo], key=lambda x: x[1]["distance_m"])


def again(folder=None, say=print):
    """Works every summary out from its raw recording. -> how many were different"""
    changed = 0
    for f, old in saved(folder or FOLDER):
        with np.load(f.with_suffix(".npz")) as raw:
            new = {**old, **analyse(Recording(raw["words"], raw["marks"]), old["passes"])}
        same = json.loads(json.dumps(new)) == old
        changed += not same
        say(f"{old['distance_m']:g} m, {old['when']}: {'the same' if same else 'DIFFERENT, saved again'}")
        report(new, say)
        write(f, new)
    return changed


def chart(folder=None, demo=False):
    """Draws everything that was measured -> the picture's path, or None if there is nothing yet"""
    folder = folder or FOLDER
    all_ = [d for _, d in saved(folder, demo) if d.get("chart", True) and d.get("whole_passes") != 0 and "settings" in d]
    if not all_:
        return None
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, dim, grid = "#191919", "#666666", "#e4e4e4"
    colours = dict(zip(NAMES, ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac")))
    from matplotlib import font_manager
    here = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family": next(f for f in ("Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans") if f in here or f == "DejaVu Sans"),
                         "font.size": 11, "text.color": ink, "axes.labelcolor": dim, "xtick.color": dim, "ytick.color": dim})
    fig, axes = plt.subplots(3, 1, figsize=(8, 9.2), sharex=True, height_ratios=(3, 2, 2))
    far = sorted({d["distance_m"] for d in all_})
    right = far[-1] * 1.02 if far[-1] else 1

    def line(ax, value, colour, label):
        """A dot for every measurement, and a line through the average at each distance"""
        dots = [(d["distance_m"], value(d)) for d in all_ if value(d) is not None]
        if not dots:
            return None
        xs = sorted({x for x, _ in dots})
        ys = [np.mean([y for x, y in dots if x == at]) for at in xs]
        ax.plot(xs, ys, color=colour, lw=2, solid_joinstyle="round", zorder=3, label=label)
        for whole in (True, False):                         # hollow: the recording ended before the test did
            some = [(d["distance_m"], value(d)) for d in all_ if value(d) is not None and d["complete"] == whole]
            if some:
                ax.scatter(*zip(*some), s=52, color=colour if whole else "white", edgecolor="white" if whole else colour, linewidth=1.5, zorder=4)
        return ys[-1]

    for name in NAMES:
        line(axes[0], lambda d: d["settings"][name]["kbps"], colours[name], f"{name}: {room(name) * BLOCKS * 8 / light(name) / 1000:.0f} if every block arrives")
    top = 1.06 * max(room(s) * BLOCKS * 8 / light(s) / 1000 for s in NAMES)
    axes[0].set_ylim(-0.03 * top, top)
    axes[0].legend(frameon=False, loc="lower left", bbox_to_anchor=(-0.01, 0.98), ncols=3, labelcolor=ink, fontsize=10, handlelength=1.4, columnspacing=1.6)
    line(axes[1], lambda d: d["wobble_ns"], "#257de0", "")
    axes[1].set_ylim(0, max([d["wobble_ns"] or 0 for d in all_] + [20]) * 1.25)
    for value, colour, name, up in ((lambda d: d["lit_v"], "#257de0", "laser on", 7), (lambda d: d["dark_v"], "#8a8a8a", "laser off", -7)):
        y = line(axes[2], value, colour, name)              # the names are kept apart, because without light both lines end at the same voltage
        if y is not None:
            axes[2].annotate(name, (right, y), (6, up), textcoords="offset points", va="center", color=ink, annotation_clip=False)
    axes[2].set_ylim(0, 3.5)
    for ax, title in zip(axes, ("Data that arrived (kbit/s), everything sent once", "Timing wobble of an edge (ns)", "Light on the sensor (V)")):
        ax.set_title(title, loc="left", fontsize=12, fontweight="semibold", color=ink, pad=52 if ax is axes[0] else 8)
        ax.grid(axis="y", color=grid, lw=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
    axes[2].set_xlim(0, right)
    axes[2].set_xlabel("Distance between laser and sensor (m)")
    wrong, sent = (sum(s[key] for d in all_ for s in d["settings"].values()) for key in ("wrong", "sent"))
    fig.suptitle(("SIMULATED, not measured\n" if demo else "") + f"The laser link at {len(far)} distance{'s' * (len(far) != 1)}", x=0.02, ha="left", fontsize=16, fontweight="bold")
    fig.text(0.02, 0.008, f"{len(all_)} measurements, {sent:,} blocks sent, {wrong} arrived wrong." + " Hollow dots: fewer whole passes than planned." * (not all(d["complete"] for d in all_)), color=dim, fontsize=10)
    fig.tight_layout(rect=(0, 0.02, 1, 1), h_pad=2)
    path = folder / f"distance{'_demo' * demo}.png"
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


class DemoPico:
    """Simulated light that gets weaker, and wobbles more, with distance. Made up, only to try the program"""
    metres, pace = 1.0, 1.0

    def listen(self):
        r, n, due = np.random.default_rng(), 1, time.monotonic()

        def wait(seconds):
            nonlocal due
            due += seconds * self.pace
            time.sleep(max(0, due - time.monotonic()))
        while True:
            lit = min(3.28, 0.3 + 90 / (self.metres + 2) ** 2)
            air = oneway.Air(int(r.integers(1 << 30)), ppm=40, wobble=0.014 + 0.0022 * self.metres ** 1.5, loss=min(0.9, 2e-5 * self.metres ** 3))
            for i, v in enumerate([lit] * 10 + [0.3] * 3):
                if v > 0.35 and i < 10:
                    yield "runs", STEADY
                yield "volts", v + r.normal(0, 0.01)
                wait(0.1)
            for number in messages(n):
                setting, data, _ = truth(number)
                air.on, air.off = [], []
                air.send(oneway.plan(data, number, setting, 1))
                words = air.runs()
                for i in range(0, len(words), 510):
                    yield "runs", words[i:i + 510]
                    wait(light(setting) * 510 / len(words))
                yield "quiet", None
            n += 1


def session(ear, a, ask=input, pressed=enter, say=print, failed=lambda: None):
    """Measures at one distance after another"""
    pass_time()                                             # the codes' tables take a few seconds the first time
    say("Move the laser or the sensor, then type how far apart they are. Press only Enter to stop")
    while True:
        text = ask("\nDistance in metres: ").strip().lower().removesuffix("m").strip().replace(",", ".")
        if not text:
            return
        try:
            metres = float(text)
            if not 0 <= metres < 1e5:
                raise ValueError
        except ValueError:
            say("That is not a distance. Type a number, such as 2.5")
            continue
        if a.demo:
            ear.metres = metres
        source, recording, problem = oneway.hear(ear), Recording(), None
        try:
            aim(source, pressed(), say)
            say("")
            measure(source, a.passes, say, getattr(ear, "pace", 1), recording)
            failed()
        except (KeyboardInterrupt, OSError) as e:           # stopped halfway, or a cable came loose
            if not recording.size and not recording.marks:
                raise
            problem = e
        finally:
            source.close()
        d = {"when": time.strftime("%Y-%m-%d %H:%M"), "simulated": a.demo, "distance_m": metres, "note": a.note, "passes": a.passes}
        file = save(recording, d)                           # before anything else can go wrong
        say(f"\r  Recorded. Working it out ...{' ' * 10}", end="", flush=True)
        d.update(analyse(recording, a.passes))
        write(file, d)
        say("\r" + " " * 40)
        report(d, say)
        say(f"  Saved as measurements/{file.stem}")
        if problem:
            draw(a.demo, say)
            raise problem
        if not d["complete"] and not ask("  Show it in the chart? y or n: ").strip().lower().startswith("y"):
            write(file, {**d, "chart": False})
        draw(a.demo, say)


def draw(demo, say=print):
    try:
        picture = chart(demo=demo)
        say(f"  Chart: measurements/{picture.name}" if picture else "  Nothing for the chart yet")
    except OSError:
        say("  The chart could not be saved. Is it open in another program? The measurement is safe. Draw it later with: python distance.py chart")


def connect(port):
    beam = check_parts.connect(port or check_parts.only_pico())
    beam.check()
    return beam


def main():
    ap = argparse.ArgumentParser(description="Measure the link at each distance")
    ap.add_argument("job", choices=("send", "listen", "both", "chart", "again"))
    ap.add_argument("--port", help="the Pico's serial port, found automatically if left out. For both: the sender's")
    ap.add_argument("--note", default="", help="anything that matters: film, room light, mirror")
    ap.add_argument("--passes", type=int, default=PASSES, help=f"more takes longer and is more exact (default {PASSES})")
    ap.add_argument("--demo", action="store_true", help="simulated light, no hardware needed")
    a = ap.parse_args()
    a.passes = max(1, a.passes)
    try:
        if a.job == "chart":
            draw(a.demo)
        elif a.job == "again":
            again()
            chart()
        elif a.demo:
            print("SIMULATED light, no Pico is used")
            session(DemoPico(), a)
        elif a.job == "send":
            send(connect(a.port), say=lambda text: print(text, end="", flush=True))
        elif a.job == "listen":
            session(connect(a.port), a)
        else:
            pair, problem = check_parts.connect_pair(a.port), []

            def sending():
                try:
                    send(pair.out)
                except Exception as e:
                    problem.append(e)

            def failed():
                if problem:
                    raise problem[0]
            threading.Thread(target=sending, daemon=True).start()
            session(pair.ear, a, failed=failed)
    except check_parts.SetupProblem as e:
        sys.exit("\nPICO NOT READY: " + str(e))
    except OldFiles as e:
        sys.exit(f"\nPICO NOT READY: {e}")
    except OSError as e:
        sys.exit(f"\nLOST THE PICO: {e}\n  - Check the USB cable, unplug the Pico, plug it back in, and run this again")
    except KeyboardInterrupt:
        print("\nStopped")


if __name__ == "__main__":
    main()
