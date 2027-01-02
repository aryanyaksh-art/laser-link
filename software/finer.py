"""The edge code with steps of 0.1 or 0.05 us, for a beam that is very steady.

At 0.2 us (edgecode.py) each length carries 5 bits: 4 that are hardly ever misread, and a finest one with its own repair.
Half the step makes room for one more bit in the same time. That bit gets the same repair (finebit.py). The finest bit is
read first. Once it is known, the lines left to choose from are twice as far apart, and so on, up to the 4 safe bits.

Working out which flashes were lost does not need fine steps, so the 0.2 us code does that part.
"""
from functools import lru_cache

import numpy as np

import blocks
import codec
import edgecode
import finebit
from edgecode import FLASHES, LEVELS, PAIRS, PARTS, UNGRAY

DATA = 1008                         # of the 1,140 edges in a burst, how many of each fine bit carry data
GROUP, EACH = 4, 3                  # blocks in a burst, and frames for each. Longer blocks do not fit the repair code
LEAST = 0.06                        # a typical error below this, in steps, is not believed: nothing is that certain


class Finer(edgecode.EdgeCodec):
    each, group = EACH, GROUP

    def __init__(self, halvings=1, parity=None):
        self.scale = 1 << halvings                              # steps in 0.2 us
        self.coarse = edgecode.get(0, parity)
        self.fine = finebit.get(GROUP * EACH * PARTS, DATA)
        self.bits = halvings + 1                                # fine bits in each length
        self.step = 1 / self.scale                              # in ticks of 0.2 us
        self.levels = 2 * LEVELS * self.scale
        self.margin, self.slack = 5 * self.scale, 3 * self.scale
        self.room = GROUP * EACH * PAIRS + GROUP * EACH // 2 + self.bits * DATA // 8        # bytes in a burst of 4 blocks
        self.blocks = blocks.get(parity, self.room // GROUP)
        self.payload = self.blocks.payload
        self.base = round(edgecode.SHORTEST_US / codec.TICK_US) * self.scale
        self.sync = self.base + self.levels - 1 + self.margin

    @property
    def name(self):
        return f"{self.step_us:.2g} us"

    def burst(self, some):
        some = [some[i % len(some)] for i in range(-(-len(some) // GROUP) * GROUP)]
        groups, frames = len(some) // GROUP, EACH * len(some)
        stream = np.zeros(groups * self.room, int)
        mixed = blocks.mix(some)
        stream[:len(mixed)] = mixed
        half = np.array(UNGRAY)[np.column_stack((stream >> 4, stream & 15))]
        turn = np.concatenate((half[:PAIRS * frames].reshape(frames, 2 * PAIRS), half[PAIRS * frames:][:frames // 2].reshape(frames, 1)), 1).ravel()
        extra = np.unpackbits(stream[PAIRS * frames + frames // 2:].astype(np.uint8)).reshape(self.bits, groups, DATA)
        for bit in extra[::-1]:                                 # the finest one is the first in the stream, and the last here
            turn = 2 * turn + np.concatenate([self.fine.encode(e) for e in bit])
        size = (self.base + np.diff(turn, prepend=0) % self.levels).reshape(frames, PARTS)
        out = []
        for f in size.tolist():
            f = [self.sync] + f
            out += zip(f[::2], f[1::2])
        return out + [(self.sync, self.base)]

    def _place(self, whole):
        n = len(whole)
        lit, dark = whole[:, 1] - whole[:, 0] - self.base, whole[1:, 0] - whole[:-1, 1] - self.base
        every = np.arange(n) % FLASHES
        long, top = lit > self.levels - 1 + self.margin // 2, self.levels - 1 + self.slack // 2
        if n % FLASHES == 1 and (long == (every == 0)).all() and lit.min() >= -self.slack // 2 and dark.min() >= -self.slack // 2 \
                and dark.max() <= top and lit[~long].max(initial=0) <= top:
            return every, np.zeros(n, int)                      # nothing is missing
        return self.coarse._place(np.round(whole / self.scale).astype(int))

    def _number(self, whole, places, gone):
        return self.coarse._number(np.round(whole / self.scale).astype(int), places, gone)

    def _open(self, number, place, frames, guesses=(False,)):
        e = np.flatnonzero((number >= 0) & (number <= frames * FLASHES))
        if not len(e):
            return {}
        seen, first = self._seen(number[e], place[e], frames)
        for way in sorted(range(-self.scale, self.scale + 1), key=abs)[:2 * self.scale]:        # the count may start a few steps off
            at, spread, known = seen - way, max(self.spread, LEAST), []
            for _ in range(self.bits):
                belief = np.where(np.isnan(at), 0, finebit.beliefs(np.nan_to_num(at), spread))
                bits = [self.fine.decode(b) for b in belief.reshape(-1, self.fine.bits)]
                if any(b is None for b in bits):
                    break
                known += [b[:DATA] for b in bits]
                at, spread = (at - np.concatenate(bits)) / 2, max(spread / 2, LEAST)
            else:
                for by in [0, 1, -1] if first else range(LEVELS):
                    got = self._read(at - by, np.concatenate(known), frames, (False,))
                    if got:
                        return got
        return {}


@lru_cache(None)
def get(halvings=1, parity=None):
    return Finer(halvings, parity)
