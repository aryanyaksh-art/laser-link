"""Gap code with repair for lost and false flashes.

Data is carried by the time between flashes, counted in steps. Each block is
two sync gaps, then 63 gaps that carry 6 bits each. 8 of the 63 are
Reed-Solomon parity.

A smaller step is faster but needs steadier timing. Codec(step) sets it in
Pico ticks of 0.2 us, so Codec(5) uses 1 us steps. The shortest gap is always
at least 20 us, because the laser is rated for 50 kHz.

When a flash is lost, two gaps merge into one long gap. The decoder works out
which gaps merged, rebuilds them from the parity, and checks that the rebuilt
gaps add up to the long gap it saw. A false flash splits one gap in two, so
the decoder also tries adding neighbours back together. After a long blockage
it finds its place again from the sync gaps.

Every flash is sent a whole number of steps after the first, so the decoder
rounds each flash's time to that grid. Rounding each gap instead would add up
the timing errors of two flashes. If a block still fails, it moves the flashes
that fell nearest to halfway between two grid lines, and tries again.
"""
import binascii
from itertools import chain, combinations, islice
from functools import lru_cache
from math import log

import numpy as np

N, PARITY = 63, 8
K = N - PARITY
TICK_US = 0.2
STEPS = (2, 3, 4, 5, 10, 20, 50)    # step sizes to choose from, fastest first
PERIOD = N + 2                      # gaps per block, with the two syncs
PAYLOAD = 36                        # data bytes per block
MAX_TRIES = 3000
DOUBTS = 6                          # readings per block that may get a second choice

# --- arithmetic in GF(64) ---
EXP, LOG = [0] * 126, [0] * 64
_x = 1
for _i in range(63):
    EXP[_i] = EXP[_i + 63] = _x
    LOG[_x] = _i
    _x = (_x << 1) ^ (0x43 if _x & 32 else 0)


def _mul(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def _inv(a):
    return EXP[(63 - LOG[a]) % 63]


def _polymul(p, q):                 # lowest power first
    r = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            r[i + j] ^= _mul(a, b)
    return r


def _eval(p, x):
    y = 0
    for c in reversed(p):
        y = _mul(y, x) ^ c
    return y


_GEN = [1]
for _i in range(PARITY):
    _GEN = _polymul(_GEN, [EXP[_i], 1])


def rs_encode(data):
    """55 symbols -> 63 symbols. Symbol i is the coefficient of x**(62 - i)."""
    rem = list(data) + [0] * PARITY
    for i in range(K):
        c = rem[i]
        if c:
            for j in range(1, PARITY + 1):
                rem[i + j] ^= _mul(_GEN[PARITY - j], c)
    return list(data) + rem[K:]


def rs_decode(word, erased):
    """Fix erased positions, plus unknown errors with the parity left over."""
    if len(erased) > PARITY:
        return None
    word = list(word)
    for i in erased:
        word[i] = 0
    synd = [_eval(word[::-1], EXP[i]) for i in range(PARITY)]
    if not any(synd):
        return word
    gamma = [1]
    for i in erased:
        gamma = _polymul(gamma, [1, EXP[N - 1 - i]])
    # Berlekamp-Massey, started from the known erasures
    e = len(erased)
    loc, prev, length = gamma[:], gamma[:], e
    for r in range(e, PARITY):
        d = 0
        for j, c in enumerate(loc):
            if j <= r:
                d ^= _mul(c, synd[r - j])
        prev = [0] + prev
        if d:
            size = max(len(loc), len(prev))
            new = [(loc[j] if j < len(loc) else 0) ^ _mul(d, prev[j] if j < len(prev) else 0)
                   for j in range(size)]
            if 2 * length <= r + e:
                length = r + 1 + e - length
                prev = [_mul(c, _inv(d)) for c in loc]
            loc = new
    while loc and loc[-1] == 0:
        loc.pop()
    where = [i for i in range(N) if _eval(loc, EXP[(63 - (N - 1 - i)) % 63]) == 0]
    if len(where) != len(loc) - 1 or 2 * (len(where) - e) + e > PARITY:
        return None
    omega = _polymul(synd, loc)[:PARITY]
    slope = [loc[j] if j % 2 else 0 for j in range(1, len(loc))]
    for i in where:
        x = EXP[N - 1 - i]
        den = _eval(slope, _inv(x))
        if not den:
            return None
        word[i] ^= _mul(x, _mul(_eval(omega, _inv(x)), _inv(den)))
    if any(_eval(word[::-1], EXP[i]) for i in range(PARITY)):
        return None
    return word


# --- blocks ---
def _block_symbols(index, last, data):
    """Up to 36 bytes -> 63 symbols"""
    body = bytes([index >> 8, index & 255, len(data) | (128 if last else 0)]) + data.ljust(PAYLOAD, b"\0")
    body += binascii.crc_hqx(body, 0xFFFF).to_bytes(2, "big")
    bits = int.from_bytes(body, "big") << 2
    syms = [(bits >> (6 * (K - 1 - i))) & 63 for i in range(K)]
    return rs_encode(syms)


def _open_block(syms):
    bits = 0
    for s in syms[:K]:
        bits = (bits << 6) | s
    if bits & 3:
        return None
    body = (bits >> 2).to_bytes(41, "big")
    size = body[2] & 127
    if size > PAYLOAD or binascii.crc_hqx(body[:-2], 0xFFFF) != int.from_bytes(body[-2:], "big"):
        return None
    return body[0] << 8 | body[1], bool(body[2] & 128), body[3:3 + size]


def second_choice(open_with, doubts):
    """Try the most doubtful readings the other way, a few at a time, until a block opens."""
    for moved in chain.from_iterable(combinations(doubts[:DOUBTS], n) for n in range(1, DOUBTS + 1)):
        got = open_with(moved)
        if got:
            return got
    return None


_LOSS = -log(0.02)                  # cost of believing a flash was lost
_FALSE = 5.0                        # cost of believing a flash was false. It must be more than log(64), what a gap costs,
                                    # or a whole block of short gaps looks like false flashes
_JUMP = 45.0                        # cost of losing our place completely
MOST = 8                            # most sent gaps one seen gap can cover (7 flashes lost in a row)
SPLIT = 3                           # most seen gaps one sent gap can be split into


def _snap(times):
    """Times in steps -> (whole steps, how far each flash was from its grid line).
    Allows for a sender whose clock runs up to 100 parts per million fast or slow."""
    span = max(times[-1] - times[0], 1)
    turns = np.arange(-4e-4 * span, 4e-4 * span + 0.25, 0.25) if span > 2500 else np.zeros(1)
    turns = turns[np.abs(turns) <= 1e-4 * span + 0.25]
    turns = np.append(turns, 0)
    where = (times - times[0]) / span
    wheel = np.exp(2j * np.pi * times)
    sums = np.exp(-2j * np.pi * turns[:, None] * where) @ wheel / len(times)
    size = np.abs(sums)
    k = int(size.argmax())
    if size[k] < size[-1] + 0.1:                                    # no clear drift
        k = -1
    if size[k] < 2.5 / np.sqrt(len(times)):                         # no grid to be seen
        return None
    line = times - turns[k] * where - np.angle(sums[k]) / (2 * np.pi)
    whole = np.round(line)
    return whole.astype(int), line - whole


class Codec:
    def __init__(self, step=5):
        self.step = step                            # ticks of 0.2 us
        self.base = -(-100 // step)                 # shortest gap, in steps (20 us or just over)
        self.sync = self.base + 68                  # sync gap, longer than any data gap
        self.top = (MOST - 2) * (self.base + 63) + 2 * self.sync + 3
        self._costs()

    @property
    def step_us(self):
        return self.step * TICK_US

    def split(self, message):
        """bytes -> list of blocks. A block is 65 gaps, counted in steps."""
        parts = [message[i:i + PAYLOAD] for i in range(0, len(message), PAYLOAD)] or [b""]
        return [[self.sync] * 2 + [self.base + s for s in _block_symbols(i, i == len(parts) - 1, p)]
                for i, p in enumerate(parts)]

    def burst(self, blocks):
        """Join blocks for sending. The last sync protects the end."""
        return [g for b in blocks for g in b] + [self.sync]

    def air_us(self, gaps):
        return sum(gaps) * self.step_us

    def _costs(self):
        """How likely is a total, if it covers j sent gaps ending just before place p in a block?"""
        BASE, SYNC, top = self.base, self.sync, self.top
        one = np.zeros(top)
        one[BASE:BASE + 64] = 1 / 64
        sync = np.zeros(top)
        sync[SYNC - 1:SYNC + 2] = 0.01, 0.98, 0.01
        kinds = {(0, 0): np.eye(1, top)[0]}
        table = np.zeros((MOST, PERIOD, top), np.float32)
        for start in range(PERIOD):
            s = d = 0
            for j in range(MOST):
                before = kinds[s, d]
                if (start + j) % PERIOD < 2:
                    s, step = s + 1, sync
                else:
                    d, step = d + 1, one
                if (s, d) not in kinds:
                    kinds[s, d] = np.convolve(before, step)[:top]
                table[j, (start + j + 1) % PERIOD] = _LOSS * j - np.log(kinds[s, d] + 1e-7)
        self.cost = table
        self.start = (np.arange(PERIOD) - np.arange(1, MOST + 1)[:, None]) % PERIOD      # [j, to]
        # and how likely is it to be j data gaps?
        self.ways = {}
        size = 3 * (BASE + 64)
        w = np.zeros(size)
        w[BASE:BASE + 64] = 1 / 64
        acc = w
        for j in (1, 2, 3):
            self.ways[j] = np.log(acc + 1e-9)
            acc = np.convolve(acc, w)[:size]

    def _align(self, gaps):
        """Match seen gaps to sent ones.
        -> list of (first seen gap, one past the last, place in block, sent gaps covered, lost our place)"""
        n = len(gaps)
        total = np.concatenate(([0], np.cumsum(gaps)))
        place = np.arange(PERIOD)
        best = np.full((n + 1, PERIOD), 1e9)
        back = np.zeros((n + 1, PERIOD, 3), int)                    # seen gaps used, sent gaps used, place before
        opening = np.minimum(_LOSS * place, _JUMP)                  # flashes lost off the front
        for e in range(n + 1):
            if e <= SPLIT:                                          # e false flashes before the first real one
                best[e] = opening + _FALSE * e
            for i in range(1, min(SPLIT, e) + 1):
                t = min(int(total[e] - total[e - i]), self.top - 1)
                tot = best[e - i][self.start] + self.cost[:, :, t] + _FALSE * (i - 1)          # [j, to]
                j = tot.argmin(0)
                cost = tot[j, place]
                better = cost < best[e]
                best[e][better] = cost[better]
                back[e][better] = np.stack((np.full(PERIOD, i), j + 1, self.start[j, place]), 1)[better]
            if e:                                                   # a blockage: carry on from anywhere
                q = int(best[e - 1].argmin())
                cost = best[e - 1][q] + _JUMP
                better = cost < best[e]
                best[e][better] = cost
                back[e][better] = 1, 0, q
        # a burst always ends one gap (the closing sync) into the next block
        closing = np.minimum(_LOSS * ((1 - place) % PERIOD), _JUMP)
        ends = [(float((best[n - x] + closing).min()) + _FALSE * x, n - x) for x in range(min(SPLIT, n) + 1)]
        e = min(ends)[1]
        p = int((best[e] + closing).argmin())
        path = []
        while e and back[e, p, 0]:
            i, j, q = (int(x) for x in back[e, p])
            path.append((e - i, e, q, j, j == 0))
            e, p = e - i, q
        return path[::-1]

    def _solve(self, groups, tries):
        """groups: (total steps or None, likely count) for one block. -> (block, lost)"""
        BASE, ways = self.base, self.ways
        lost = N - len(groups)
        if not 0 <= lost <= PARITY:
            return None
        need = [1 if u is not None and u <= BASE + 63 else 2 if u is not None and u <= 2 * (BASE + 63) else max(2, c)
                for u, c in groups]
        extra = N - sum(need)
        if extra < 0:
            return None
        # places where one more flash could be hiding, most likely first
        gain = []
        for i, (u, c) in enumerate(groups):
            if u is not None and need[i] < 3 and u >= BASE * (need[i] + 1):
                gain.append((ways[need[i] + 1][min(u, len(ways[1]) - 1)] - ways[need[i]][min(u, len(ways[1]) - 1)], i))
        gain = [i for _, i in sorted(gain, reverse=True)]
        guess = tuple(i for i, (u, c) in enumerate(groups) if c > need[i])
        options = [guess] if len(guess) == extra else []
        options += islice(combinations(gain, extra), tries)
        for pick in options:
            count = need[:]
            for i in pick:
                count[i] += 1
            if sum(count) != N:
                continue
            word, erased, checks = [], [], []
            for (u, _), c in zip(groups, count):
                if c == 1 and u is not None and 0 <= u - BASE < 64:
                    word.append(u - BASE)
                    continue
                if c > 1 and u is not None:
                    checks.append((len(word), c, u))
                erased += range(len(word), len(word) + c)
                word += [0] * c
            fixed = rs_decode(word, erased)
            if fixed is None:
                continue
            if any(abs(sum(fixed[a:a + c]) + BASE * c - u) > 1 for a, c, u in checks):
                continue
            block = _open_block(fixed)
            if block:
                return block, lost
        return None

    def _regroup(self, seen, parts):
        """Other ways to undo one false flash, when both halves look like real gaps."""
        BASE = self.base
        doubt = [k for k, (a, b, c) in enumerate(parts) if b - a == 2 and min(seen[a:b]) >= BASE]
        if len(doubt) != 1:
            return
        k = doubt[0]
        a, b, c = parts[k]
        flat = parts[:k] + [(a, a + 1, 1), (a + 1, b, 1)] + parts[k + 1:]
        for i in range(len(flat) - 1):
            (a, m, c), (_, b, d) = flat[i], flat[i + 1]
            if i != k and m - a == b - m == c == d == 1 and seen[a] + seen[m] <= BASE + 63:
                yield flat[:i] + [(a, b, 1)] + flat[i + 2:]

    def _second_choice(self, parts, off):
        """Move the most doubtful flashes one step, a few at a time."""
        ends = {f for a, b, *_ in parts for f in (a, b)}
        def open_with(moved):
            by = {f: 1 if off[f] > 0 else -1 for f in moved}
            return self._solve([(None if u is None else u + by.get(b, 0) - by.get(a, 0), c) for a, b, c, u in parts], 1)
        return second_choice(open_with, sorted(ends, key=lambda f: -abs(off[f])))

    def decode(self, gaps, tries=MAX_TRIES):
        """Seen gaps in steps (fractions allowed) -> ({index: (last, data)}, flashes rebuilt)"""
        out, rebuilt = {}, 0
        if not len(gaps):
            return out, rebuilt
        exact = np.concatenate(([0], np.cumsum(gaps)))
        snapped = _snap(exact)
        if snapped:
            whole, off = snapped
            seen = [int(g) for g in np.diff(whole)]
            total = lambda a, b: int(whole[b] - whole[a])
        else:
            off = None
            seen = [int(round(g)) for g in gaps]
            total = lambda a, b: int(round(exact[b] - exact[a]))
        blocks = [[]]
        for a, b, p, c, lost_place in self._align(seen):
            if lost_place:
                blocks.append([])
                continue
            syncs = sum(q % PERIOD < 2 for q in range(p, p + c))
            before, after = max(0, min(c, PERIOD - p)), max(0, p + c - PERIOD)
            if after:                                               # runs over into the next block
                blocks[-1].append((a, b, before, total(a, b) - self.sync * after if after <= 2 else None))
                blocks.append([])
                if after > 2:
                    blocks[-1].append((a, b, after - 2, None))
            else:
                if c > syncs:
                    blocks[-1].append((a, b, c - syncs, total(a, b) - self.sync * syncs))
                if p + c == PERIOD:
                    blocks.append([])
        for parts in blocks:
            if not parts:
                continue
            got = self._solve([(u, c) for a, b, c, u in parts], tries)
            if not got and all(u is not None for *_, u in parts):
                for other in self._regroup(seen, [(a, b, c) for a, b, c, u in parts]):
                    fixed = dict(((a, b), u) for a, b, c, u in parts)
                    got = self._solve([(fixed.get((a, b), total(a, b)), c) for a, b, c in other], 50)
                    if got:
                        break
            if not got and off is not None:
                got = self._second_choice(parts, off)
            if got:
                (index, last, data), lost = got
                out[index] = last, data
                rebuilt += lost
        return out, rebuilt


@lru_cache(None)
def get(step):
    """Codecs are slow to set up, so keep one per step size."""
    return Codec(step)


def join(blocks):
    """{index: (last, data)} -> (message or None, missing block numbers)"""
    ends = [i for i, (last, _) in blocks.items() if last]
    if not ends:
        return None, None
    missing = [i for i in range(ends[0] + 1) if i not in blocks]
    if missing:
        return None, missing
    return b"".join(blocks[i][1] for i in range(ends[0] + 1)), []
