"""Edge code: the length of every flash carries data, and so does every dark gap.

The gap code (codec.py) keeps every flash at 10 us, so only one edge per flash
carries data. Here both edges do. Each flash and each gap lasts 10 us plus 0 to
15 steps, which is 4 bits. Flashes still start at least 20 us apart, and the
light is never on or off for less than 10 us, the same limits as on-off keying.

The blocks and their repair are in blocks.py. A burst is made of frames: one
extra long flash, then 95 lengths. Each flash and the gap after it hold one byte.
The blocks take turns, one byte each, so a blocked stretch costs every block a
little. A lost flash can never look like the long flash, because losing light
only makes gaps longer.

A lost flash joins gap + flash + gap into one long gap. The decoder works out
how many flashes are missing, and the repair rebuilds them.
"""
from functools import lru_cache

import numpy as np

import blocks
import codec

SHORTEST_US = 10
LEVELS = 16
PARTS = 95                                  # lengths of 4 bits per frame
FLASHES = 48                                # flashes per frame, with the long one
FRAMES = 4                                  # frames per block
PAIRS = 47                                  # bytes per frame held by a flash and the gap after it
MARGIN = 4                                  # steps between the longest data flash and the long flash
MOVES = 40                                  # other places to try for a lost flash
MOST = 7                                    # most flashes lost in a row that can be bridged
_LOSS, _JUMP, _ODD = codec._LOSS, codec._JUMP, 7.0
STEPS = (1,) + codec.STEPS                  # step sizes to choose from, fastest first
KNOWN = (2, 3, 5)                           # step sizes of the known bursts that teach the timing fix
GRAY = [i ^ i >> 1 for i in range(LEVELS)]  # neighbouring lengths differ in one bit
UNGRAY = [GRAY.index(i) for i in range(LEVELS)]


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


def _delay(since, level, now, before):
    """How late an edge is seen, in us, with a laser that switches slowly.
    since: seen time from the edge before. level: the threshold, as a share of the full swing of this edge
    measured from where it ends up. now, before: time constants of this edge and the one before.

    The light was at the threshold at the last edge, so everything since then follows from the seen times alone."""
    low, high = np.zeros(len(since)), since.copy()
    for _ in range(26):
        d = (low + high) / 2
        early = level * np.exp(np.minimum(d / now, 500)) + (1 - level) * np.exp(-(since - d) / before) < 1
        low, high = np.where(early, d, low), np.where(early, high, d)
    return (low + high) / 2


class EdgeFix:
    """Moves each edge back to when the laser was told to switch. Learned from known bursts.

    First it undoes slow switching (rise time, fall time, threshold). Then a straight line in the
    two times before each edge takes out what is left."""

    def __init__(self, slow=None):
        self.slow, self.line = slow, None                       # slow: (rise, fall, level)
        self.longer = 0.0                                       # how much too long every flash still looks, in us

    @staticmethod
    def _switching(on, off, slow):
        rise, fall, level = slow
        dark = np.concatenate(([500], np.minimum(on[1:] - off[:-1], 500)))
        return (on - _delay(np.maximum(dark, 0), 1 - level, rise, fall),
                off - _delay(np.minimum(off - on, 500), level, fall, rise))

    @staticmethod
    def _look(on, off):
        lit = np.minimum(off - on, 100)
        dark = np.concatenate(([100], np.minimum(on[1:] - off[:-1], 100)))
        lit_before = np.concatenate(([100], lit[:-1]))
        see = lambda a, b: np.column_stack((np.exp(-a / 10), a / 100, np.exp(-b / 10), b / 100))
        return see(dark, lit_before), see(lit, dark)

    def __call__(self, on, off):
        if not len(on):
            return on, off
        a, b = (on, off) if self.slow is None else self._switching(on, off, self.slow)
        if self.line is not None:
            looks = self._look(on, off)
            a, b = (t - (x - mean) @ w for t, x, (w, mean) in zip((a, b), looks, self.line))
        return a, b - self.longer

    def _errors(self, runs):
        """-> errors of the on edges and of the off edges, one array per run, without the average"""
        out = ([], [])
        for on, off, sent_on, sent_off in runs:
            seen = self(on, off)
            for o, t, s in zip(out, seen, (sent_on, sent_off)):
                o.append(t - s)
        shift = [np.median(np.concatenate(p)) for p in zip(*out)]     # each run starts at its own time
        out = [[e - m for e, m in zip(o, shift)] for o in out]
        return [[e - np.median(np.concatenate(o)) for e in o] for o in out]

    def spread(self, runs):
        """Typical error of an edge in us. Wild errors count for no more than 2 us."""
        return float(np.sqrt(np.mean(np.concatenate([np.clip(e, -2, 2) for o in self._errors(runs) for e in o]) ** 2)))

    @staticmethod
    def _fit(runs, start=None):
        """-> the (rise, fall, level) that explain the runs best: a coarse search, then least squares"""
        best = start or min(((t, t, h) for t in (0.3, 1, 2, 3, 4, 5, 7, 9) for h in (0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9)),
                            key=lambda q: EdgeFix(q).spread(runs))
        away = lambda v: np.concatenate([np.clip(e, -2, 2) for o in EdgeFix(real(v))._errors(runs) for e in o])
        real = lambda v: (np.exp(v[0]), np.exp(v[1]), 1 / (1 + np.exp(-v[2])))
        v = np.array([np.log(best[0]), np.log(best[1]), np.log(best[2] / (1 - best[2]))])
        low, high = np.array([-3, -3, -3.5]), np.array([3, 3, 3.5])
        e, damp = away(v), 0.01
        for _ in range(25):
            tilt = np.column_stack([(away(v + d) - e) / 1e-3 for d in np.eye(3) * 1e-3])
            step = np.linalg.solve(tilt.T @ tilt + damp * np.eye(3), -tilt.T @ e)
            new = np.clip(v + np.clip(step, -0.5, 0.5), low, high)
            got = away(new)
            if got @ got < e @ e:
                small = np.abs(new - v).max() < 1e-4
                v, e, damp = new, got, damp / 5
                if small:
                    break
            else:
                damp *= 10
        return tuple(float(x) for x in real(v))

    def learn(self, runs):
        """runs: list of (on, off, sent on, sent off) in us. Keeps each part only if it helps on runs it has not seen."""
        if len(runs) < 4:
            return self
        train, test = runs[::2], runs[1::2]
        slow = self._fit(train)
        if EdgeFix(slow).spread(test) < 0.95 * self.spread(test):
            self.slow = self._fit(runs, slow)
        now = self.spread(test)
        errors = self._errors(train)
        line = []
        for k in (0, 1):
            x = np.concatenate([self._look(on, off)[k] for on, off, _, _ in train])
            y = np.concatenate(errors[k])
            mean = x.mean(0)
            x = x - mean
            ok = np.abs(y) < 4 * np.median(np.abs(y)) + 0.05
            line.append((np.linalg.solve(x[ok].T @ x[ok] + 0.01 * np.eye(4), x[ok].T @ y[ok]), mean))
        self.line = line
        if self.spread(test) >= 0.95 * now:
            self.line = None
        lit = []
        for on, off, sent_on, sent_off in runs:
            a, b = self(on, off)
            lit.append(b - a - (sent_off - sent_on))
        self.longer = float(np.median(np.concatenate(lit)))
        return self


def match(on, off, sent_on, sent_off):
    """Pair the flashes seen with the ones sent. -> (on, off, sent on, sent off) without the lost ones,
    or None if flashes were seen that were never sent"""
    if len(on) < len(sent_on) / 2:
        return None
    best = None
    for first in range(min(6, len(sent_on))):
        late = on[0] - sent_on[first]
        k = np.abs(on[:, None] - late - sent_on).argmin(1)
        near = np.abs(on - late - sent_on[k]) < 6
        if near.all() and (np.diff(k) > 0).all() and (np.abs(off - late - sent_off[k]) < 25).all():
            wrong = np.abs(on - late - sent_on[k]).sum()
            if best is None or wrong < best[0]:
                best = wrong, k
    return best and (on, off, sent_on[best[1]], sent_off[best[1]])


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
    def __init__(self, step=5, parity=None):
        self.blocks = blocks.get(parity)
        self.payload = self.blocks.payload                      # data bytes per block
        self.step = step                                        # ticks of 0.2 us
        self.base = -(-round(SHORTEST_US / codec.TICK_US) // step)
        self.sync = self.base + LEVELS - 1 + MARGIN
        self._costs()

    @property
    def step_us(self):
        return self.step * codec.TICK_US

    # --- sending ---
    def split(self, message):
        """bytes -> list of blocks, repair included"""
        return self.blocks.split(message)

    def burst(self, some):
        """Blocks -> list of (flash, gap) in steps. One more long flash closes the burst."""
        stream = blocks.mix(some)
        frames = FRAMES * len(some)
        size = self.base + np.array(UNGRAY)
        pairs = size[np.column_stack((stream >> 4, stream & 15))]
        first = pairs[PAIRS * frames:].ravel()                  # the gap after each long flash holds half a byte
        out = []
        for f in range(frames):
            out.append((self.sync, int(first[f])))
            out += map(tuple, pairs[PAIRS * f:PAIRS * (f + 1)].tolist())
        return out + [(self.sync, self.base)]

    def pulses(self, burst):
        """-> (on, period) in ticks, as the Pico wants them"""
        return [(a * self.step, (a + b) * self.step) for a, b in burst]

    def times(self, burst):
        """-> when each flash starts and ends, in us from the first"""
        b = np.array(burst) * self.step_us
        on = np.concatenate(([0], np.cumsum(b.sum(1))[:-1]))
        return on, on + b[:, 0]

    def air_us(self, burst):
        return (sum(a + b for a, b in burst) - self.base) * self.step_us

    # --- receiving ---
    def _costs(self):
        """How likely is a dark time, if n flashes were lost and the next flash seen is at place p?"""
        top = (2 * MOST + 1) * (self.base + LEVELS) + 3 * self.sync + 2 * LEVELS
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
                longest = d * (self.base + LEVELS) + s * self.sync
                self.cost[n, p, longest + LEVELS:] = 2 * _JUMP      # far too long for this: we lost our place
        self.before = (np.arange(FLASHES) - 1 - np.arange(MOST + 1)[:, None]) % FLASHES

    @staticmethod
    def _add(kinds, d, one, top):
        for k in range(2, d + 1):
            if (k, 0) not in kinds:
                kinds[k, 0] = np.convolve(kinds[k - 1, 0], one)[:top]
        return kinds[d, 0]

    def _place(self, whole):
        """Which place in a frame does each flash seen belong to? -> (places, flashes lost before each; -1: lost our place).
        The place is -1 for a flash that was never sent."""
        n = len(whole)
        lit = whole[:, 1] - whole[:, 0]
        dark = np.clip(whole[1:, 0] - whole[:-1, 1], 0, self.top - 1)
        dark2 = np.clip(whole[2:, 0] - whole[:-2, 1], 0, self.top - 1)          # if the flash between is false
        long = lit > self.sync - MARGIN // 2
        odd = ~long & ((lit < self.base - 1) | (lit > self.base + LEVELS))
        best = np.empty((n, FLASHES))
        lost, came = np.zeros((n, FLASHES), int), np.zeros((n, FLASHES), int)
        first = np.arange(FLASHES) == 0
        kind = np.where(long[:, None] == first, 0, np.where(first, _ODD, 2 * _ODD))     # nothing else looks as long
        kind = kind + _ODD * odd[:, None]
        every = np.arange(FLASHES)
        skip = np.zeros((n, FLASHES), bool)
        best[0] = np.minimum(_LOSS * np.arange(FLASHES), _JUMP) + kind[0]
        for e in range(1, n):
            tot = best[e - 1][self.before] + self.cost[:, :, dark[e - 1]]
            j = tot.argmin(0)
            best[e] = tot[j, np.arange(FLASHES)]
            lost[e], came[e] = j, self.before[j, np.arange(FLASHES)]
            if e == 1:                                          # the very first flash may be false
                other = np.minimum(_LOSS * every, _JUMP) + codec._FALSE
                use = other < best[e]
                best[e][use], skip[e][use], lost[e][use] = other[use], True, 0
            else:
                tot = best[e - 2][self.before] + self.cost[:, :, dark2[e - 2]] + codec._FALSE
                j = tot.argmin(0)
                other = tot[j, every]
                use = other < best[e]
                best[e][use], skip[e][use] = other[use], True
                lost[e][use], came[e][use] = j[use], self.before[j, every][use]
            q = int(best[e - 1].argmin())
            jump = best[e - 1][q] + _JUMP
            worse = best[e] > jump
            best[e][worse], lost[e][worse], came[e][worse], skip[e][worse] = jump, -1, q, False
            best[e] += kind[e]
        # a burst ends with the long flash
        p = int((best[-1] + np.minimum(_LOSS * (-np.arange(FLASHES) % FLASHES), _JUMP)).argmin())
        places, gone = np.full(n, -1), np.zeros(n, int)
        e = n - 1
        while e >= 0:
            places[e], gone[e] = p, lost[e, p]
            p, e = came[e, p], e - 1 - skip[e, p]
        return places, gone

    def _number(self, whole, places, gone):
        """-> the number of each flash in the burst, or -1 for a few stray ones.
        Each stretch without a jump is counted. Where it starts comes from the clock."""
        flash = 2 * self.base + LEVELS - 1                      # average time per flash
        frame = flash * FLASHES + self.sync - self.base - (LEVELS - 1) / 2
        n, number = len(places), np.zeros(len(places), int)
        starts = np.flatnonzero(gone < 0).tolist()
        for a, b in zip([0] + starts, starts + [n]):
            steps = np.concatenate(([0], gone[a + 1:b] + 1)).cumsum()
            f = 0
            if a:
                f = round((whole[a, 0] - whole[0, 0] + places[0] * flash - places[a] * flash) / frame)
            number[a:b] = max(f, 0) * FLASHES + places[a] + steps if b - a > 2 or n < 4 else -1
        return number

    def _moves(self, whole, number, gone):
        """With coarse steps, a gap that hides a lost flash can look like a normal gap, so the loss may be
        put in the wrong place. -> other ways to number the flashes, the most likely first"""
        dark = np.append(0, whole[1:, 0] - whole[:-1, 1])
        found = []
        for e in np.flatnonzero((gone == 1) & (dark < self.base + LEVELS)):
            for way in (-1, 1):
                f = e
                while True:
                    if number[f if way > 0 else f - 1] % FLASHES == 0:      # a long flash shows its place
                        break
                    f += way
                    if not 0 < f < len(number) or gone[f] < 0:
                        break
                    if gone[f] == 0 and 3 * self.base <= dark[f]:
                        found.append((self.cost[1, FLASHES // 2, dark[f]], int(min(e, f)), int(max(e, f)), -way))
        for _, a, b, by in sorted(found)[:MOVES]:
            other = number.copy()
            other[a:b] += by
            yield other

    def _open(self, number, edge, away, gone, frames, guesses=(False, True)):
        """Try to read a burst of this many frames. -> {place in the burst: (index, last, data)}"""
        n, end = frames // FRAMES, frames * FLASHES
        # which edges bound each length? Flash g has two: 2g is its light, 2g + 1 the dark after it.
        ends = np.full((2 * end, 2), -1)
        e = np.flatnonzero((number >= 0) & (number < end))
        ends[2 * number[e]] = np.column_stack((2 * e, 2 * e + 1))
        e = np.flatnonzero((number[:-1] >= 0) & (number[1:] <= end) & (gone[1:] >= 0) & (np.diff(number) == 1)) + 1
        ends[2 * number[e - 1] + 1] = np.column_stack((2 * e - 1, 2 * e))
        # two lengths a byte, in the order that burst() wrote them
        ends = ends.reshape(frames, 2 * FLASHES, 2)
        ends = np.concatenate((ends[:, 2:].reshape(-1, 2), ends[:, 1]))
        def read():
            size = edge[ends[:, 1]] - edge[ends[:, 0]] - self.base
            known = (ends[:, 0] >= 0) & (size >= 0) & (size < LEVELS)
            half = np.where(known, np.array(GRAY)[np.clip(size, 0, LEVELS - 1)], 0)
            return size, known, half[::2] << 4 | half[1::2], known[::2] & known[1::2]
        size, known, value, sure = read()
        # what would change if a doubtful edge were moved to its second choice?
        where = {}
        for i in np.flatnonzero(ends[:, 0] >= 0).tolist():
            where.setdefault(int(ends[i, 0]), []).append((i, -1))
            where.setdefault(int(ends[i, 1]), []).append((i, 1))
        def moved(e):
            """-> {byte number: new value or None} if edge e moves"""
            to = 1 if away[e] > 0 else -1
            new, out = {i: size[i] + sign * to for i, sign in where[e]}, {}
            for k in {i // 2 for i in new}:
                a, b = (new.get(i, size[i] if known[i] else -1) for i in (2 * k, 2 * k + 1))
                out[k] = GRAY[a] << 4 | GRAY[b] if 0 <= a < LEVELS and 0 <= b < LEVELS else None
            return out
        doubts = sorted((e for e in where if abs(away[e]) > 0.2), key=lambda e: -abs(away[e]))
        out, truth = {}, {}
        for guess in guesses:
            again = True
            while again:
                again = False
                for c in range(n):
                    if c in out:
                        continue
                    others = []
                    if guess:
                        for e in doubts:
                            d = {k // n: v for k, v in moved(e).items() if k % n == c and (not sure[k] or v != value[k])}
                            if d:
                                others.append(d)
                                if len(others) == 2 * self.blocks.parity:
                                    break
                    got = self.blocks.open(value[c::n], np.flatnonzero(~sure[c::n]).tolist(), others)
                    if not got:
                        continue
                    out[c], fixed = got
                    truth.update((j * n + c, v) for j, v in enumerate(fixed.tolist()))
                    again = True
                    # what this block really said may show that an edge was misread, which helps its neighbours
                    if len(out) == n:
                        break
                    for e in doubts[:]:
                        new = {k: v for k, v in moved(e).items() if k in truth}
                        if new and all(v == truth[k] for k, v in new.items()) and any(not sure[k] or value[k] != truth[k] for k in new):
                            edge[e] += 1 if away[e] > 0 else -1
                            doubts.remove(e)
                            size, known, value, sure = read()
        return out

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
        places, gone = self._place(whole)
        real = places >= 0
        whole, away, places, gone = whole[real], away[real], places[real], gone[real]
        edge, away = whole.ravel(), away.ravel()
        number = self._number(whole, places, gone)
        last = number.max()
        if last < 1:
            return out, rebuilt
        seen = -(-int(last) // FLASHES)
        frames = -(-seen // FRAMES) * FRAMES
        # usually the first and last flash were seen. If not, the burst was longer than it looks.
        best = {}
        for early in range(frames - seen + 1):
            shifted = np.where(number >= 0, number + early * FLASHES, -1)
            best = self._open(shifted, edge.copy(), away, gone, frames)
            if best:
                break
        n = frames // FRAMES
        if len(best) < n:
            for other in self._moves(whole, number, gone):
                if len(self._open(other, edge.copy(), away, gone, frames, (False,))) > len(best):
                    best = self._open(other, edge.copy(), away, gone, frames)
                    number = other
                    break
        for index, final, data in best.values():
            out[index] = final, data
        if len(best) == n:
            rebuilt = int(np.maximum(np.diff(number[number >= 0]) - 1, 0).sum())
        return out, rebuilt


@lru_cache(None)
def get(step, parity=None):
    return EdgeCodec(step, parity)
