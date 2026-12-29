"""Edge code: the length of every flash carries data, and so does every dark gap.

The gap code (codec.py) keeps every flash at 10 us, so only one edge per flash
carries data. Here both edges do. Each flash and each gap lasts 10 us plus 0 to
15 steps, which is 4 bits. Flashes still start at least 20 us apart, and the
light is never on or off for less than 10 us, the same limits as on-off keying.

The blocks and the Reed-Solomon repair are the ones in codec.py. A block is one
extra long flash, then 95 lengths of 4 bits. A lost flash can never look like
that long flash, because losing light only makes gaps longer.

A lost flash joins gap + flash + gap into one long gap. The decoder works out
how many flashes are missing, rebuilds them from the parity, and checks that
the rebuilt lengths add up to the long gap it saw.
"""
from functools import lru_cache

import numpy as np

import codec

SHORTEST_US = 10
LEVELS = 16
PARTS = 95                                  # lengths of 4 bits per block (63 x 6 bits, plus 2 spare)
FLASHES = 48                                # flashes per block, with the long one
MARGIN = 4                                  # steps between the longest data flash and the long flash
SPARE = 1                                   # parity kept back to confirm a guess
MOST = 7                                    # most flashes lost in a row that can be bridged
_LOSS, _JUMP, _ODD = codec._LOSS, codec._JUMP, 7.0
GRAY = [i ^ i >> 1 for i in range(LEVELS)]  # neighbouring lengths differ in one bit
UNGRAY = [GRAY.index(i) for i in range(LEVELS)]
TOUCHES = [sorted({4 * i // 6, (4 * i + 3) // 6} - {63}) for i in range(PARTS)]     # symbols each length holds


# --- receiver ---
def find_edges(x, rate_mhz):
    """0/1 samples -> (times the light came on, times it went off) in us.

    Counts lit samples up and dark samples down. The count turns around at each
    edge, so its lowest and highest points use every sample near the edge."""
    x = np.asarray(x, np.float32) * 2 - 1
    half = max(1, int(2 * rate_mhz))
    pad = 4 * half
    total = np.concatenate(([0], np.cumsum(np.concatenate((-np.ones(pad), x, -np.ones(pad))), dtype=np.float64)))
    near = total[2 * half:] - total[:-2 * half]                 # lit minus dark within 2 us either side
    lit = np.zeros(len(near), np.int8)
    lit[near > 0.4 * half], lit[near < -0.4 * half] = 1, -1     # must be clear before it counts as a change
    k = np.flatnonzero(lit)
    turn = np.flatnonzero(np.diff(lit[k]))
    if not len(turn):
        return np.zeros(0), np.zeros(0)
    rough = (k[turn] + k[turn + 1]) // 2 + half
    up = lit[k[turn + 1]] == 1
    reach = np.arange(-int(1.5 * half), int(1.5 * half) + 1)
    around = total[np.clip(rough[:, None] + reach, 0, len(total) - 1)]
    around[up] *= -1
    best = around >= around.max(1, keepdims=True) - 1.5         # near ties: take their middle
    at = rough + (best * reach).sum(1) / best.sum(1)
    t = (at - pad) / rate_mhz
    on, off = t[up], t[~up]
    n = min(len(on), len(off))
    return on[:n], off[:n]


def _snap(on, off):
    """Edge times in steps -> (whole steps, how far each was from its grid line), as rows of (on, off).
    Edges going up and going down each get their own offset, so a flash that always looks a little
    long or short does no harm. Allows for a sender's clock up to 100 parts per million off."""
    t0, span = on[0], max(off[-1] - on[0], 1)
    turns = np.arange(-1e-4 * span - 0.25, 1e-4 * span + 0.5, 0.25) if span > 2500 else np.zeros(1)
    turns = np.append(turns, 0)
    sums = [np.exp(2j * np.pi * (t - turns[:, None] * (t - t0) / span)).sum(1) / len(t) for t in (on, off)]
    size = np.abs(sums[0]) + np.abs(sums[1])
    k = int(size.argmax())
    if size[k] < size[-1] + 0.1:
        k = len(turns) - 1
    late = [np.angle(s[k]) / (2 * np.pi) for s in sums]
    late[1] = late[0] + (late[1] - late[0] + 0.5) % 1 - 0.5
    line = np.column_stack([t - turns[k] * (t - t0) / span - l for t, l in zip((on, off), late)])
    whole = np.round(line)
    return whole.astype(int), line - whole


class EdgeCodec:
    def __init__(self, step=5):
        self.step = step                                        # ticks of 0.2 us
        self.base = -(-round(SHORTEST_US / codec.TICK_US) // step)
        self.sync = self.base + LEVELS - 1 + MARGIN
        self._costs()

    @property
    def step_us(self):
        return self.step * codec.TICK_US

    # --- sending ---
    def lengths(self, syms):
        bits = 0
        for s in syms:
            bits = bits << 6 | s
        bits <<= 2
        return [self.base + UNGRAY[bits >> 4 * (PARTS - 1 - i) & 15] for i in range(PARTS)]

    def split(self, message):
        """bytes -> list of blocks. A block is 48 (flash, gap) pairs, in steps."""
        parts = [message[i:i + codec.PAYLOAD] for i in range(0, len(message), codec.PAYLOAD)] or [b""]
        out = []
        for i, p in enumerate(parts):
            a = [self.sync] + self.lengths(codec._block_symbols(i, i == len(parts) - 1, p))
            out.append(list(zip(a[::2], a[1::2])))
        return out

    def burst(self, blocks):
        """Join blocks for sending. One more long flash closes the burst."""
        return [f for b in blocks for f in b] + [(self.sync, self.base)]

    def pulses(self, burst):
        """-> (on, period) in ticks, as the Pico wants them"""
        return [(a * self.step, (a + b) * self.step) for a, b in burst]

    def air_us(self, burst):
        return (sum(a + b for a, b in burst) - self.base) * self.step_us

    # --- receiving ---
    def _costs(self):
        """How likely is a dark time, if n flashes were lost and the next flash seen is at place p?"""
        top = (2 * MOST + 1) * (self.base + LEVELS) + 3 * self.sync
        one, sync = np.zeros(top), np.zeros(top)
        one[self.base:self.base + LEVELS] = 1 / LEVELS
        sync[self.sync] = 1
        kinds = {(1, 0): one}
        self.top = top
        self.cost = np.zeros((MOST + 1, FLASHES, top), np.float32)
        for n in range(MOST + 1):
            for p in range(FLASHES):
                s = int(0 < p <= n)                             # was the long flash among the lost ones?
                d = 2 * n + 1 - s
                for key in ((d, 0), (d, s)):
                    if key not in kinds:
                        kinds[key] = np.convolve(kinds[d, 0], sync)[:top] if key[1] else self._add(kinds, d, one, top)
                self.cost[n, p] = _LOSS * n - np.log(kinds[d, s] + 1e-6)
        self.before = (np.arange(FLASHES) - 1 - np.arange(MOST + 1)[:, None]) % FLASHES

    @staticmethod
    def _add(kinds, d, one, top):
        for k in range(2, d + 1):
            if (k, 0) not in kinds:
                kinds[k, 0] = np.convolve(kinds[k - 1, 0], one)[:top]
        return kinds[d, 0]

    def _place(self, whole):
        """Which place in a block does each flash seen belong to? -> (places, flashes lost before each; -1: lost our place)"""
        n = len(whole)
        lit = whole[:, 1] - whole[:, 0]
        dark = np.clip(whole[1:, 0] - whole[:-1, 1], 0, self.top - 1)
        long = lit > self.sync - MARGIN // 2
        best = np.empty((n, FLASHES))
        lost, came = np.zeros((n, FLASHES), int), np.zeros((n, FLASHES), int)
        kind = np.where(long[:, None] == (np.arange(FLASHES) == 0), 0, _ODD)
        best[0] = np.minimum(_LOSS * np.arange(FLASHES), _JUMP) + kind[0]
        for e in range(1, n):
            tot = best[e - 1][self.before] + self.cost[:, :, dark[e - 1]]
            j = tot.argmin(0)
            best[e] = tot[j, np.arange(FLASHES)]
            lost[e], came[e] = j, self.before[j, np.arange(FLASHES)]
            q = int(best[e - 1].argmin())
            jump = best[e - 1][q] + _JUMP
            worse = best[e] > jump
            best[e][worse], lost[e][worse], came[e][worse] = jump, -1, q
            best[e] += kind[e]
        # a burst ends with the long flash
        p = int((best[-1] + np.minimum(_LOSS * (-np.arange(FLASHES) % FLASHES), _JUMP)).argmin())
        places, gone = np.zeros(n, int), np.zeros(n, int)
        for e in range(n - 1, -1, -1):
            places[e], gone[e] = p, lost[e, p]
            p = came[e, p]
        return places, gone

    def _blocks(self, places, gone):
        """-> for each block: list of (first length, how many, edge it starts at, edge it ends at, whole).
        Edges are numbered 0, 1, 2, ... : flash e comes on at 2e and goes off at 2e + 1."""
        out = [[]]
        for e, p in enumerate(places):
            if e:
                q, n = places[e - 1], gone[e]
                if n < 0:                                       # lost our place
                    out.append([])
                elif q + n + 1 < FLASHES or p == 0:             # this dark time is inside one block
                    out[-1].append((2 * q, 2 * n + 1, 2 * e - 1, 2 * e, True))
                else:                                           # the long flash is missing
                    out[-1].append((2 * q, PARTS - 2 * q, 0, 0, False))
                    out.append([(0, 2 * p - 1, 0, 0, False)])
            if p == 0:
                out.append([])
            else:
                out[-1].append((2 * p - 1, 1, 2 * e, 2 * e + 1, True))
        return out

    def _open(self, parts, edge, guess=False):
        """Lengths of one block -> (index, last, data), or None.
        guess: some edges were moved. Then a block with gaps must leave some parity over to confirm
        the result, because parity that is all used up fits any guess."""
        bits = 0
        known = [False] * PARTS
        values = [0] * PARTS
        checks = []
        for first, count, a, b, whole in parts:
            if not whole:
                continue
            total = int(edge[b] - edge[a])
            if count == 1:
                if 0 <= total - self.base < LEVELS:
                    values[first], known[first] = GRAY[total - self.base], True
            else:
                checks.append((first, count, total))
        for v in values:
            bits = bits << 4 | v
        bits >>= 2
        word = [bits >> 6 * (codec.N - 1 - i) & 63 for i in range(codec.N)]
        erased = sorted({s for i in range(PARTS) if not known[i] for s in TOUCHES[i]})
        fixed = codec.rs_decode(word, erased)
        if fixed is None:
            return None
        if guess and erased:
            changed = sum(a != b for i, (a, b) in enumerate(zip(word, fixed)) if i not in erased)
            if len(erased) + 2 * changed > codec.PARITY - SPARE:
                return None
        if checks:
            sent = self.lengths(fixed)
            if any(abs(sum(sent[f:f + n]) - t) > 1 for f, n, t in checks):
                return None
        return codec._open_block(fixed)

    def decode(self, on, off):
        """Edge times in us -> ({index: (last, data)}, flashes rebuilt)"""
        out, rebuilt = {}, 0
        on, off = np.asarray(on, float), np.asarray(off, float)
        real = off - on > 0.75 * SHORTEST_US                    # anything shorter was never sent
        on, off = on[real] / self.step_us, off[real] / self.step_us
        if len(on) < 2:
            return out, rebuilt
        whole, away = _snap(on, off)
        # flashes may always look some whole steps long: pick the shift that puts most lengths in range
        lit, dark = whole[:, 1] - whole[:, 0] - self.base, whole[1:, 0] - whole[:-1, 1] - self.base
        def fits(s):
            a, d = lit - s, dark + s
            return ((a >= 0) & (a < LEVELS)).sum() + 3 * (a == LEVELS - 1 + MARGIN).sum() + ((d >= 0) & (d < LEVELS)).sum()
        reach = int(2 / self.step_us)
        whole[:, 1] -= max(sorted(range(-reach, reach + 1), key=abs), key=fits)
        edge, away = whole.ravel(), away.ravel()
        for parts in self._blocks(*self._place(whole)):
            lost = sum(n // 2 for _, n, _, _, w in parts if w)
            if len(parts) < PARTS // 2:
                continue
            got = self._open(parts, edge)
            if not got:
                ends = sorted({i for _, _, a, b, w in parts if w for i in (a, b)}, key=lambda i: -abs(away[i]))
                def open_with(moved):
                    other = edge.copy()
                    for i in moved:
                        other[i] += 1 if away[i] > 0 else -1
                    return self._open(parts, other, True)
                got = codec.second_choice(open_with, ends)
            if got:
                index, last, data = got
                out[index] = last, data
                rebuilt += lost
        return out, rebuilt


@lru_cache(None)
def get(step):
    return EdgeCodec(step)
