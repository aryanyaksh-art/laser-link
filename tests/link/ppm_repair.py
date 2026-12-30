"""Pulse-position modulation with the same repair code, through the light and noise model.

Same blocks, repair, flash, wobble, noise, 1-bit recording and second-choice
decoding as the edge code and on-off keying.

Two kinds, both with 10 us flashes:
  slots  the ordinary way: positions 10 us apart
  fine   positions a small step apart, with frames long enough to keep
         flashes 20 us apart, as the laser needs
  finest 0.2 us positions, with the edge code's own repair for the finest bit
PPM is told when the burst starts, how late the light arrives, and the
sender's clock, all for free. The gap code works out its own timing.
"""
import numpy as np

import compare as c
import with_repair as w                 # also finds software/
import blocks, edgecode, finebit

def layout(kind):
    """-> (bits per flash, us between positions, us per frame)"""
    if kind[0] == "slots":
        return kind[1], 10.0, 10.0 * 2 ** kind[1]
    return kind[2], kind[1], 20 + (2 ** kind[2] - 1) * kind[1]

def light_delay():
    """us from sending a flash to the middle of its recording, less half a flash, measured without noise"""
    noise, c.noise = c.noise, lambda n, i, rng: 0
    y = c.waveform(np.array([20e-6]), np.array([20e-6 + c.SLOT]), 60e-6, 1.0, None)
    c.noise = noise
    return float(np.flatnonzero(y > 0.5).mean() + 0.5) / c.FS * 1e6 - 20 - c.SLOT * 5e5

LATE = light_delay()

def read(x, frames, bits, step, frame):
    """0/1 samples at 20 MHz -> (best position, second best, how clear the choice was)"""
    n = int(c.SLOT * c.FS)
    total = np.concatenate(([0], np.cumsum(x, dtype=np.int64)))
    begin = 5 + LATE + np.arange(frames)[:, None] * frame + np.arange(1 << bits) * step
    k = np.rint(begin * c.FS / 1e6).astype(int)
    # add up windows shifted by up to 0.2 us, so that flashes seen slightly long give no ties
    score = sum(total[k + d + n] - total[k + d] for d in (-4, -2, 0, 2, 4))
    order = np.argsort(score, 1, kind="stable")
    first, second = order[:, -1], order[:, -2]
    at = np.arange(frames)
    return first, second, score[at, first] - score[at, second]

BLOCKS = 3                              # blocks per burst

def run_finest(kind, p, wobble, bursts, seed=(), parity=None):
    """16 places of 0.4 us, and one more bit that says which half. The three blocks share the repair of that bit."""
    fine = finebit.get(1140, edgecode.FINE[1])
    b = blocks.get(parity, blocks.SIZE + fine.data // 24)
    rng = np.random.default_rng([78, p, wobble, *seed])
    flashes, frame = fine.bits, 20 + 31 * 0.2
    ok = wrong = 0
    for _ in range(bursts):
        sent = [rng.bytes(b.payload) for _ in range(BLOCKS)]
        stream = blocks.mix([b.make(i, i == BLOCKS - 1, d) for i, d in enumerate(sent)])
        half = np.column_stack((stream[:flashes // 2] >> 4, stream[:flashes // 2] & 15)).ravel()
        v = 2 * np.array(edgecode.UNGRAY)[half] + fine.encode(np.unpackbits(stream[flashes // 2:].astype(np.uint8)))
        t = 5 + np.arange(flashes) * frame + v * 0.2 + rng.normal(0, wobble / 1000, flashes)
        i_peak = c.RESP * p * 1e-9
        y = c.waveform(t * 1e-6, t * 1e-6 + c.SLOT, (flashes * frame + 40) * 1e-6, i_peak, rng)
        on, off = edgecode.find_edges(y > i_peak / 2, c.FS / 1e6)
        real = off - on > 7.5
        at = ((on + off) / 2 - c.SLOT * 5e5 - LATE - 5)[real]
        k = np.floor((at + 5) / frame).astype(int)
        place = np.full(flashes, np.nan)
        good = (k >= 0) & (k < flashes)
        place[k[good]] = (at[good] - k[good] * frame) / 0.2
        seen = ~np.isnan(place)
        place = np.nan_to_num(place)
        gone = place - np.round(place)                          # how steady the beam is, from the misses themselves
        spread = np.sqrt(-np.log(np.clip(abs(np.exp(2j * np.pi * gone[seen]).mean()), 1e-3, 0.999)) / 2) / np.pi if seen.any() else 1
        bits = fine.decode(np.where(seen, finebit.beliefs(place, spread), 0))
        if bits is None:
            continue
        x = (place - bits) / 2
        near = np.clip(np.round(x), 0, 15).astype(int)
        other = np.clip(near + np.where(x > near, 1, -1), 0, 15)
        g = np.array(edgecode.GRAY)
        word = g[near[::2]] << 4 | g[near[1::2]]
        known = np.packbits(bits[:fine.data].astype(np.uint8)).astype(int)
        word, sure = np.append(word, known), np.append(seen[::2] & seen[1::2], np.ones(len(known), bool))
        order = np.argsort(-np.abs(x - near) * seen, kind="stable")[:96]
        got = {}
        for q in range(BLOCKS):
            doubts = [{int(e // 2 // 3): int(g[other[e]] << 4 | word[e // 2] & 15 if e % 2 == 0 else word[e // 2] & 240 | g[other[e]])}
                      for e in order if e // 2 % 3 == q and seen[e]]
            r = b.open(word[q::3], np.flatnonzero(~sure[q::3]).tolist(), doubts[:32])
            if r:
                got[r[0][0]] = r[0][2]
        good = sum(q < BLOCKS and d == sent[q] for q, d in got.items())
        ok, wrong = ok + good, wrong + len(got) - good
    bits_sent = bursts * BLOCKS * b.payload * 8
    count = bursts * flashes
    return ok / (BLOCKS * bursts), wrong, bits_sent / (count * frame) * 1e3, p * 1e-9 * count * c.SLOT / bits_sent * 1e15

def run(kind, p, wobble, bursts, seed=(), parity=None):
    if kind[0] == "finest":
        return run_finest(kind, p, wobble, bursts, seed, parity)
    b190 = blocks.get(parity)
    bits, step, frame = layout(kind)
    rng = np.random.default_rng([77, bits, round(step * 10), p, wobble, *seed])
    per_block = -(-blocks.SIZE * 8 // bits)
    powers = 1 << np.arange(bits - 1, -1, -1)
    ok = wrong = flashes = 0
    air = 0.0
    for _ in range(bursts):
        sent = [rng.bytes(b190.payload) for _ in range(BLOCKS)]
        got = {}
        for i, d in enumerate(sent):
            b = np.unpackbits(np.frombuffer(b190.make(i, i == BLOCKS - 1, d), np.uint8))
            v = np.pad(b, (0, per_block * bits - len(b))).reshape(-1, bits) @ powers
            t = 5 + np.arange(per_block) * frame + v * step + rng.normal(0, wobble / 1000, per_block)
            i_peak = c.RESP * p * 1e-9
            y = c.waveform(t * 1e-6, t * 1e-6 + c.SLOT, (per_block * frame + 40) * 1e-6, i_peak, rng)
            first, second, clear = read(y > i_peak / 2, per_block, bits, step, frame)
            def seen(u):
                return np.packbits((u[:, None] >> np.arange(bits - 1, -1, -1) & 1).ravel()[:blocks.SIZE * 8])
            word, doubts = seen(first), []
            for k in np.argsort(clear, kind="stable")[:32]:
                u = first.copy()
                u[k] = second[k]
                other = seen(u)
                doubts.append({int(j): int(other[j]) for j in np.flatnonzero(other != word)})
            r = b190.open(word, (), [d for d in doubts if d])
            if r:
                got[r[0][0]] = r[0][2]
            air += per_block * frame
            flashes += per_block
        for b, data in got.items():
            if b < BLOCKS and data == sent[b]: ok += 1
            else: wrong += 1
    bits_sent = bursts * BLOCKS * b190.payload * 8
    return ok / (BLOCKS * bursts), wrong, bits_sent / air * 1e3, p * 1e-9 * flashes * c.SLOT / bits_sent * 1e15
