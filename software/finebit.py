"""Repair for the finest bit of every edge: a small LDPC code with soft reading.

With 0.2 us steps, 60 ns of wobble puts about one edge in ten on the wrong side
of a line. Mistakes that common need their own strong code. It covers only the
finest bit. Once that bit is known, the lines left to choose from are 0.4 us
apart, and the blocks' ordinary repair is enough.
"""
import random
from functools import lru_cache

import numpy as np

ROUNDS = 60
SURE = 1 - 2e-7               # nothing is believed more than this
HOPELESS = {5: 0.3, 12: 0.25, 30: 0.2}         # after this many rounds, give up if more than this share of the checks was never met.
                                                # In simulation none of 1,388 repairs that worked looked like this, and 87% of the others did


class FineCode:
    def __init__(self, bits, data):
        """bits: how many edges it covers. data: how many of those bits carry data."""
        self.bits, self.data = bits, data
        checks, pick = bits - data, random.Random(1)
        rows, cols = [set() for _ in range(checks)], [set() for _ in range(bits)]
        def join(c, v):
            rows[c].add(v)
            cols[v].add(c)
        for c in range(checks):                                 # each repair bit follows from the one before
            join(c, data + c)
            if c:
                join(c, data + c - 1)
        for v in range(data):
            for _ in range(8 if v >= round(0.75 * data) else 3):
                # join the check that is farthest away, so that no short loops form
                seen = near = cols[v]
                while near:
                    near = {c for r in near for w in rows[r] for c in cols[w]} - seen
                    if len(seen) + len(near) == checks:
                        break
                    seen = seen | near
                far = [c for c in range(checks) if c not in seen]
                least = min(len(rows[c]) for c in far)
                join(pick.choice([c for c in far if len(rows[c]) == least]), v)
        self.at = np.full((checks, max(map(len, rows))), bits)
        for c, row in enumerate(rows):
            self.at[c, :len(row)] = sorted(row)
        self.pad = self.at == bits
        self.sums = np.zeros((checks, data), int)
        for c, row in enumerate(rows):
            self.sums[c, [v for v in row if v < data]] = 1

    def encode(self, data):
        return np.concatenate((data, np.cumsum(self.sums @ data) % 2)).astype(int)

    def decode(self, belief):
        """belief: log of (chance of 0 / chance of 1) for each bit, 0 if the edge was lost. -> all bits, or None"""
        belief = np.append(belief, 0).astype(np.float32)        # half the size is twice as fast, and as good
        news, total, least = np.zeros(self.at.shape, np.float32), belief, len(self.at)
        for done in range(1, ROUNDS + 1):
            half = np.tanh(np.clip((total.take(self.at) - news) / 2, -8, 8))
            half[np.abs(half) < 1e-9] = 1e-9
            half[self.pad] = 1
            x = np.clip(half.prod(1, keepdims=True) / half, -SURE, SURE)
            news = np.log((1 + x) / (1 - x))
            news[self.pad] = 0
            total = (belief + np.bincount(self.at.ravel(), news.ravel(), self.bits + 1)).astype(np.float32)
            word = total < 0
            word[-1] = False
            least = min(least, np.count_nonzero(np.bitwise_xor.reduce(word.take(self.at), 1)))
            if not least:
                return word[:-1].astype(int)
            if least > HOPELESS.get(done, 1) * len(self.at):
                return None
        return None


@lru_cache(None)
def get(bits, data):
    return FineCode(bits, data)


def beliefs(place, spread):
    """place: where each edge fell, in fine steps. spread: its typical error in the same units"""
    x = np.asarray(place)[..., None] % 2
    even, odd = (np.exp(-(x - lines) ** 2 / (2 * spread ** 2)).sum(-1) for lines in (np.array([0, 2]), np.array([-1, 1, 3])))
    return np.log((even + 1e-12) / (odd + 1e-12))
