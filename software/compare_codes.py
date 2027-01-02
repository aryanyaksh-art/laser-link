"""Edge code and gap code against on-off keying, the run-length code of hard disks, and pulse-position modulation (PPM), on the same laser, sensor and recording.

python compare_codes.py --rounds 50 --note "30 cm, no film"
python compare_codes.py --shortest 10 8 5 4 3 2.4 --rounds 50     flashes shorter than the laser is rated for
python compare_codes.py --demo

They take turns, so a drifting beam affects both. Results go to a new file in
../measurements, with a few raw recordings, so anyone can check them later.
"""
import argparse
import itertools
import json
import os
import time

import numpy as np

import blocks
import codec
import edgecode
import finer
import onoff
import ppm
import runlength
from link import BURST, EdgeLink, GapLink, NoSignal, gap_pulses
from receive import find_flashes
from talk import connect, options

# the fastest kinds of PPM with 10 us flashes that start 20 us apart: for the 0.1 us steps of finer.py, for 0.2 us, and one with more room for wobble
PPMS = ppm.PPM(6, 0.5), ppm.PPM(5, 1), ppm.PPM(5, 2)
HERE = os.path.dirname(os.path.abspath(__file__))


def interval(good, n, together=1):
    """95% range for a share (Wilson). together: blocks that are sent in one burst. They mostly arrive or get lost as one,
    so they count as one try. Counting each of them makes the range too narrow"""
    p, z = good / n, 1.96
    n /= together
    mid, half = p + z * z / (2 * n), z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5
    return max(0.0, (mid - half) / (1 + z * z / n)), min(1.0, (mid + half) / (1 + z * z / n))


def compare(link, rounds, steps, edge_steps=(), ppms=(), keep=3, progress=None, edge_fix=lambda on, off: (on, off)):
    """steps: gap code speeds to test. edge_steps: edge code speeds to test, -1 for 0.1 us (finer.py). ppms: kinds of PPM to test.
    edge_fix: what the edge code's beam test learned. PPM and the run-length code get it too."""
    def gap(step):
        def send(data, c=codec.get(step)):
            return gap_pulses(c.burst(c.split(b"".join(data))), step), lambda x, rate: c.decode(np.diff(link.fix(*find_flashes(x, rate))) / c.step_us)[0]
        return codec.PAYLOAD, BURST, send

    def ook(data):
        return onoff.pulses(onoff.burst(blocks.get().split(b"".join(data)))), lambda x, rate: onoff.decode(x, rate, len(data))

    def run(data):
        return runlength.pulses(blocks.get().split(b"".join(data))), lambda x, rate: runlength.decode(*edge_fix(*edgecode.find_edges(x, rate)), len(data))

    def edge_code(step):
        return edgecode.get(step) if step >= 0 else finer.get(-step)

    def edge(step, e):
        def send(data):
            return e.pulses(e.burst(e.split(b"".join(data)))), lambda x, rate: e.decode(*edge_fix(*edgecode.find_edges(x, rate)))[0]
        return e.payload, max(EdgeLink.per_burst, e.group), send

    def position(p):
        def send(data):
            starts = p.burst(blocks.get().split(b"".join(data)))
            return p.pulses(starts), lambda x, rate: p.decode(*edge_fix(*edgecode.find_edges(x, rate)), starts, len(data))
        return blocks.get().payload, EdgeLink.per_burst, send

    # the gap code has its own small blocks. The others share the same ones. -> data bytes per block, blocks per burst, how to send
    ways = {**{f"gap {s * codec.TICK_US:.1f} us": gap(s) for s in steps}, "on-off keying": (blocks.get().payload, EdgeLink.per_burst, ook),
            "run-length (2,7)": (blocks.get().payload, EdgeLink.per_burst, run),
            **{p.name: position(p) for p in ppms}, **{f"edge {edge_code(s).name}": edge(s, edge_code(s)) for s in edge_steps}}
    tally = {w: dict(sent=0, arrived=0, bits=0, wrong=0, air_us=0.0, lit_us=0.0) for w in ways}
    raw = {}
    for n in range(rounds):
        for w in np.random.permutation(list(ways)).tolist():
            size, count, send = ways[w]
            data = [os.urandom(size) for _ in range(count)]
            pulses, decode = send(data)
            x, rate = link.beam.record(pulses)
            got = decode(x, rate)
            t = tally[w]
            good = sum(got.get(i, (0, None))[1] == d for i, d in enumerate(data))
            t["sent"] += count
            t["arrived"] += good
            t["bits"] += good * size * 8
            t["wrong"] += len(got) - good
            t["air_us"] += sum(p for _, p in pulses[:-1]) * codec.TICK_US + (0 if w.startswith("gap") else pulses[-1][0] * codec.TICK_US)     # both ends of the light
            t["lit_us"] += sum(on for on, _ in pulses) * codec.TICK_US
            if n < keep:
                raw[f"{w} {n}".replace(" ", "_")] = np.packbits(np.asarray(x, np.uint8))
        if progress:
            progress(n + 1)
    for t in tally.values():
        bits = t["bits"]
        t["kbps"] = bits / t["air_us"] * 1000
        t["share"], t["range"] = t["arrived"] / t["sent"], interval(t["arrived"], t["sent"], t["sent"] / rounds)
        t["lit_us_per_bit"] = t["lit_us"] / bits if bits else None
    return tally, raw


def show(tally):
    print(f"\n\n{'':14} {'speed':>12} {'blocks arriving (95% range)':>30} {'wrong':>6} {'laser on per bit':>17}")
    for w, t in tally.items():
        lit = "-" if t["lit_us_per_bit"] is None else f"{t['lit_us_per_bit']:.2f} us"
        lo, hi = t["range"]
        print(f"{w:14} {t['kbps']:7.1f} kbit/s {t['share']:12.1%} ({lo:.1%} to {hi:.1%}) {t['wrong']:6d} {lit:>17}")


def save(a, tally, raw, extra, folder=None):
    folder = folder or os.path.join(HERE, "..", "measurements")
    os.makedirs(folder, exist_ok=True)
    start = os.path.join(folder, time.strftime("%Y-%m-%d_%H%M%S") + ("_demo" if a.demo else ""))
    name = next(n for n in itertools.chain([start], (f"{start}_{i}" for i in itertools.count(2))) if not os.path.exists(n + ".json"))    # two can end in the same second
    with open(name + ".json", "x") as f:
        json.dump(dict(when=time.strftime("%Y-%m-%d %H:%M"), simulated=a.demo or "://" in (a.port or ""), note=a.note, rounds=a.rounds, **extra, results=tally), f, indent=1)
    np.savez_compressed(name + ".npz", **raw)
    print("\nSaved", os.path.relpath(name + ".json"))


def set_shortest(us):
    """Nothing is on or off for less than this, in on-off keying, the run-length code and the edge code"""
    onoff.SLOT_US = edgecode.SHORTEST_US = us
    edgecode.get.cache_clear()
    finer.get.cache_clear()


def shorter(beam, a, folder=None):
    """On-off keying and the run-length code against the edge code, with flashes as short as each of a.shortest. 10 us is what the laser is rated for.
    The edge code sends most of its time in the steps, so on-off keying gains more from a laser that can go faster."""
    try:
        for us in a.shortest:
            set_shortest(us)
            edge = EdgeLink(beam)
            try:
                edge.tune()
            except NoSignal:
                print(f"\n{us:g} us: the edge code found no usable signal, so it runs at 1.0 us steps, untuned")
                edge = EdgeLink(beam)
                edge.step = 5
            print(f"\nNothing shorter than {us:g} us")
            tally, raw = compare(edge, a.rounds, (), sorted({edge.step, 5}), edge_fix=edge.edge_fix, progress=lambda n: print(f"\r   round {n} of {a.rounds}", end="", flush=True))
            show(tally)
            save(a, tally, raw, dict(shortest_us=us, edge_wobble_ns=edge.wobble_ns, edge_beam_test=edge.log), folder)
            yield us, tally
    finally:
        set_shortest(10)


def whole_ticks_us(text):
    us = float(text)
    if not 1 <= us <= 10 or abs(us / codec.TICK_US - round(us / codec.TICK_US)) > 1e-6:
        raise argparse.ArgumentTypeError("use 1 to 10 us, in steps of 0.2 us")
    return us


def main():
    ap = options("Compare the edge code and the gap code with on-off keying and PPM")
    ap.add_argument("--rounds", type=int, default=50, help="bursts sent each way (default 50)")
    ap.add_argument("--note", default="", help="what was set up: distance, film, room light")
    ap.add_argument("--shortest", nargs="+", type=whole_ticks_us, metavar="US", help="only on-off keying, the run-length code and the edge code, with flashes as short as this, in us. One or more, such as 10 5 3. The laser is rated for 10")
    a = ap.parse_args()
    edge = connect(a)
    if a.shortest:
        done = list(shorter(edge.beam, a))
        print(f"\n{'shortest':>8} {'on-off keying':>20} {'run-length (2,7)':>20} {'best edge code':>20} {'times on-off':>13} {'times run-length':>17}")
        for us, tally in done:
            ook, run, best = tally["on-off keying"], tally["run-length (2,7)"], max((t for w, t in tally.items() if w.startswith("edge")), key=lambda t: t["kbps"])
            times = lambda t: best["kbps"] / t["kbps"] if t["kbps"] else float("nan")
            cell = lambda t: f"{t['kbps']:.0f} kbit/s, {t['share']:.0%}"
            print(f"{us:5g} us {cell(ook):>20} {cell(run):>20} {cell(best):>20} {times(ook):13.1f} {times(run):17.1f}")
        return
    link = GapLink(edge.beam)
    try:
        link.tune()
    except NoSignal:
        print("The gap code found no usable signal, so it runs at 1.0 us steps, untuned.")
        link.step = 5
    steps, edge_steps, ppms = sorted({link.step, 5}), sorted({edge.step, 5}), PPMS
    if getattr(edge.beam, "version", lambda: 4)() >= 4:
        edge_steps.insert(0, -1)                            # 0.1 us steps. The link does not use them by itself yet
    else:
        ppms = PPMS[1:]
        print("This Pico has older files, so 0.1 us steps are left out. Copy software/pico/laser_link.py and main.py to it to test them")
    tally, raw = compare(link, a.rounds, steps, edge_steps, ppms, edge_fix=edge.edge_fix, progress=lambda n: print(f"\r   round {n} of {a.rounds}", end="", flush=True))
    show(tally)
    save(a, tally, raw, dict(gap_wobble_ns=link.wobble_ns, edge_wobble_ns=edge.wobble_ns, timing_fix=list(link.fix.w), beam_test=link.log, edge_beam_test=edge.log))


if __name__ == "__main__":
    main()
