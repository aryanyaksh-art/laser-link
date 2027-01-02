"""Simulation: spare parts (spare.py) against sending the whole message 3 times, with the same light and the same losses.

Each burst of 3 blocks either arrives or not, and both ways lose the same bursts. Prints how many messages arrive, and how much light
it took until they were whole, in times what it takes to send the message once. Run: python compare_repeats.py
"""
import numpy as np

import spare

BURST, ROUNDS, TRIALS, BURST_MS = 3, 3, 1000, 21.0             # ms: a full burst at the safe setting
SIZES = {"text, 300 bytes": 2, "picture, 20 KB": 131, "picture, 60 KB": 393, "file, 1 MB": 6536}        # blocks


def lost(kind, n, r):
    """Which of n bursts do not arrive"""
    t, end = np.arange(n) * BURST_MS, n * BURST_MS
    if kind == "1 in 10 bursts lost":
        return r.random(n) < 0.1
    if kind == "1 in 3 bursts lost":
        return r.random(n) < 1 / 3
    if kind == "hand in the beam for a third of the time":
        start = r.uniform(0, end * 2 / 3)
        return (t + BURST_MS > start) & (t < start + end / 3)
    if kind == "listener starts late, up to half way":
        return t < r.uniform(0, end / 2)
    if kind == "flickering: 50 ms gone, 100 ms there, on average":
        gone, out = r.random() < 1 / 3, np.zeros(n, bool)
        for i in range(n):
            out[i] = gone
            gone = r.random() > BURST_MS / 50 if gone else r.random() < BURST_MS / 100
        return out


def light(total, blocks, gone):
    """-> light until the message was whole, or nan. blocks: the number of every block sent, in order, or -1"""
    there = blocks.reshape(-1, BURST)[~gone]
    when = np.repeat(np.flatnonzero(~gone), BURST)
    there = there.ravel()
    when, there = when[there >= 0], there[there >= 0]
    new, first = np.unique(there, return_index=True)
    n, most = spare.groups(total), 0
    for g in range(n):                                          # parts of a group and its spares count the same
        mine = np.where(new < total, new % n, (new - total) % n) == g
        need = len(range(g, total, n))
        if mine.sum() < need:
            return np.nan
        most = max(most, np.sort(when[first[mine]])[need - 1])
    return (most + 1) / -(-total // BURST)


def main():
    kinds = ("1 in 10 bursts lost", "1 in 3 bursts lost", "flickering: 50 ms gone, 100 ms there, on average", "hand in the beam for a third of the time", "listener starts late, up to half way")
    print(f"{'':68}{'sent 3 times':^24}{'spare parts':^24}\n{'':68}{'arrive':>10}{'light':>10}    {'arrive':>10}{'light':>10}")
    for kind in kinds:
        print(kind)
        for name, total in SIZES.items():
            r, rows = np.random.default_rng(1), []
            pad = -total % BURST
            once = np.append(np.arange(total), np.full(pad, -1))
            again = np.tile(once, ROUNDS)
            spares = np.concatenate([once] + [np.where(once < 0, -1, once + total * k) for k in range(1, ROUNDS)])
            for _ in range(TRIALS if total < 1000 else TRIALS // 10):
                gone = lost(kind, len(again) // BURST, r)
                old = np.nan if len(set(again.reshape(-1, BURST)[~gone].ravel()) - {-1}) < total else \
                    (np.unique(again.reshape(-1, BURST)[~gone][:, 0], return_index=True)[1].max())
                if old == old:
                    old = (np.flatnonzero(~gone)[int(old)] + 1) / (len(once) // BURST)
                rows.append((old, light(total, spares, gone)))
            old, new = np.array(rows).T
            show = lambda x: f"{np.mean(~np.isnan(x)):10.1%}" + (f"{np.nanmean(x):9.2f}x" if np.isfinite(x).any() else f"{'-':>10}")
            print(f"    {name:64}{show(old)}    {show(new)}", flush=True)


if __name__ == "__main__":
    main()
