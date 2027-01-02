"""Edge code: the moment the light turns on carries data, and so does the moment it turns off.

The gap code (codec.py) keeps every flash at 10 us, so only one edge per flash
carries data. Here both edges do. Each flash and each gap lasts 10 us plus 0 to
15 steps, which is 4 bits. Flashes still start at least 20 us apart, and the
light is never on or off for less than 10 us, the same limits as on-off keying.

The data is where each edge lands on the time grid, counted round and round in
16 places. The length before it is whatever gets there. So one misread edge
spoils one value, where reading the lengths themselves would spoil two.

At 0.2 us steps there are 32 places. The extra bit is often misread, so it has
its own repair (finebit.py), and the rest is as safe as with 0.4 us steps.

The blocks and their repair are in blocks.py. A burst is made of frames: one
extra long flash, then 95 lengths. A gap's end and the flash after it hold one byte.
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
import finebit

SHORTEST_US = 10
LEVELS = 16
PARTS = 95                                  # lengths of 4 bits per frame
FLASHES = 48                                # flashes per frame, with the long one
FRAMES = 4                                  # frames per block
PAIRS = 47                                  # bytes per frame held by a gap's end and the flash after it
MARGIN = 4                                  # steps between the longest data flash and the long flash
MOVES = 40                                  # other places to try for a lost flash
MOST = 7                                    # most flashes lost in a row that can be bridged
FEW = 5                                     # flashes lost in a frame that can be found the quick way
_LOSS, _JUMP, _ODD = codec._LOSS, codec._JUMP, 7.0
_FAR = 12.0                                 # cost of a dark time that should not happen, or more
STEPS = (0, 0.5, 1) + codec.STEPS                # step sizes to choose from, fastest first
# three settings at 0.2 us steps, with 32 lengths: how many of the 1,140 finest bits carry data. The rest repair them.
FINE = {0: 1008, 0.5: 816, 1: 312}          # good up to about 35, 45 and 60 ns of wobble, even if both ends of a flash move together
FINE_BLOCKS = 3                             # blocks that share that repair
KNOWN = (2, 3, 5)                           # step sizes of the known bursts that teach the timing fix
GRAY = [i ^ i >> 1 for i in range(LEVELS)]  # neighbouring lengths differ in one bit
UNGRAY = [GRAY.index(i) for i in range(LEVELS)]


# --- receiver ---
def find_edges(x, rate_mhz):
    """0/1 samples -> (times the light came on, times it went off) in us.

    Counts lit samples up and dark samples down. The count turns around at each
    edge, so its lowest and highest points use every sample near the edge."""
    x = np.asarray(x, np.float32) * 2 - 1
    half = max(1, int(min(2, SHORTEST_US / 2) * rate_mhz))      # a flash must last 1.2 times this to be seen
    pad = 4 * half
    total = np.concatenate(([0], np.cumsum(np.concatenate((-np.ones(pad), x, -np.ones(pad))), dtype=np.float64)))
    near = total[2 * half:] - total[:-2 * half]                 # lit minus dark within 2 us either side (less if flashes are short)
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
    # two rising curves that must add up to 1. Newton's method, from a place that is surely too late, never overshoots
    d = np.minimum(since, -now * np.log(level))
    for _ in range(30):
        a, b = level * np.exp(d / now), (1 - level) * np.exp((d - since) / before)
        step = (a + b - 1) / (a / now + b / before)
        d = d - step
        if np.abs(step).max(initial=0) < 1e-7:
            break
    return np.maximum(d, 0)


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


def _snap(on, off, sure=0.1, level=False):
    """Edge times in steps -> (whole steps, how far each was from its grid line, typical error), as rows of (on, off).
    Edges going up and going down each get their own offset, so a flash that always looks a little
    long or short does no harm. Allows for a sender's clock up to 100 parts per million off, and
    believes it is off only if that lines the edges up better by more than sure. level: the clock was taken care of already."""
    t0, span = on[0], max(off[-1] - on[0], 1)
    turns = np.arange(-1e-4 * span - 0.25, 1e-4 * span + 0.5, 0.25) if span > 2500 and not level else np.zeros(0)
    turns = np.append(turns, 0)
    sums = [np.exp(2j * np.pi * (t - turns[:, None] * (t - t0) / span)).sum(1) / len(t) for t in (on, off)]
    size = np.abs(sums[0]) + np.abs(sums[1])
    k = int(size.argmax())
    if size[k] < size[-1] + sure:
        k = len(turns) - 1
    late = [np.angle(s[k]) / (2 * np.pi) for s in sums]
    late[1] = late[0] + (late[1] - late[0] + 0.5) % 1 - 0.5
    line = np.column_stack([t - turns[k] * (t - t0) / span - l for t, l in zip((on, off), late)])
    whole = np.round(line)
    spread = np.sqrt(-np.log(np.clip(size[k] / 2, 1e-3, 0.999)) / 2) / np.pi
    return whole.astype(int), line - whole, float(spread)


class EdgeCodec:
    each = FRAMES                                               # frames per block

    def __init__(self, step=5, parity=None):
        fine = FINE.get(step)                                   # data bits held by the finest bit of a burst's edges
        self.fine = fine and finebit.get(FINE_BLOCKS * FRAMES * PARTS, fine)
        self.group = FINE_BLOCKS if fine else 1                 # a burst holds a multiple of this many blocks
        self.step = 1 if fine else step                         # ticks of 0.2 us
        self.levels = 2 * LEVELS if fine else LEVELS
        self.margin, self.slack = (5, 3) if fine else (MARGIN, 1)
        size = blocks.SIZE + (fine // (8 * FINE_BLOCKS) if fine else 0)
        self.blocks = blocks.get(parity, size)
        self.payload = self.blocks.payload                      # data bytes per block
        self.base = -(-round(SHORTEST_US / codec.TICK_US) // self.step)
        self.sync = self.base + self.levels - 1 + self.margin
        self._costs()

    @property
    def step_us(self):
        return self.step * codec.TICK_US

    @property
    def name(self):
        return f"{self.step_us:.1f} us" + (f" (finest bit {self.fine.data / self.fine.bits:.0%} data)" if self.fine else "")

    # --- sending ---
    def split(self, message):
        """bytes -> list of blocks, repair included"""
        return self.blocks.split(message)

    def burst(self, some):
        """Blocks -> list of (flash, gap) in steps. One more long flash closes the burst."""
        some = [some[i % len(some)] for i in range(-(-len(some) // self.group) * self.group)]   # fill up with repeats
        stream = blocks.mix(some)
        frames = FRAMES * len(some)
        # where each edge must land, counted within one turn of LEVELS places: a gap's end and the flash after it
        # hold a byte, and the start of each long flash holds half a byte
        half = np.array(UNGRAY)[np.column_stack((stream >> 4, stream & 15))]
        turn = np.concatenate((half[:PAIRS * frames].reshape(frames, 2 * PAIRS),
                               half[PAIRS * frames:][:frames // 2].reshape(frames, 1)), 1).ravel()
        if self.fine:
            extra = np.unpackbits(stream[PAIRS * frames + frames // 2:].astype(np.uint8))
            turn = 2 * turn + np.concatenate([self.fine.encode(e) for e in extra.reshape(-1, self.fine.data)])
        size = (self.base + np.diff(turn, prepend=0) % self.levels).reshape(frames, PARTS)
        out = []
        for f in size.tolist():
            f = [self.sync] + f
            out += zip(f[::2], f[1::2])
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
        top = (2 * MOST + 1) * (self.base + self.levels) + 3 * self.sync + 2 * self.levels
        one, sync = np.zeros(top), np.zeros(top)
        one[self.base:self.base + self.levels] = 1 / self.levels
        sync[self.sync] = 1
        if self.fine:                                           # unsteady edges can look a step off
            one, sync = (np.convolve(x, [0.02, 0.16, 0.64, 0.16, 0.02], "same") for x in (one, sync))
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
                longest = d * (self.base + self.levels) + s * self.sync
                self.cost[n, p, longest + self.levels:] = 2 * _JUMP      # far too long for this: we lost our place
        self.cost = np.ascontiguousarray(self.cost.transpose(2, 1, 0))      # [dark time, place, flashes lost], the order it is read in
        self.before = (np.arange(FLASHES)[:, None] - 1 - np.arange(MOST + 1)) % FLASHES

    @staticmethod
    def _add(kinds, d, one, top):
        for k in range(2, d + 1):
            if (k, 0) not in kinds:
                kinds[k, 0] = np.convolve(kinds[k - 1, 0], one)[:top]
        return kinds[d, 0]

    def _frames(self, dark, long, odd):
        """What _place does, but quick, for frames that kept both their long flashes, lost at most FEW others, and show nothing that
        could be a false flash. All of them are done at once. -> {the long flash before it: (places, flashes lost before each)}"""
        ends = np.flatnonzero(long)
        size, strange = np.diff(ends), np.append(0, np.cumsum(odd))
        good = (size <= FLASHES) & (size >= FLASHES - FEW) & (strange[ends[1:] + 1] == strange[ends[:-1]])
        a, size = ends[:-1][good], size[good]                   # flashes a + 1 to a + size. The last one is long
        if not len(a):
            return {}
        t, ahead = np.arange(FLASHES), np.arange(FEW + 1)       # ahead: flashes lost since the long one
        place = t[:, None] + 1 + ahead
        ok = np.where((t == size[:, None] - 1)[..., None], place == FLASHES, place < FLASHES)
        wait = dark[(a[:, None] + t).clip(max=len(dark) - 1)]
        cost = self.cost[wait[..., None, None], (place % FLASHES)[..., None], ahead]
        # a wait that is too short or too long for that many lost flashes: something may be false here
        cost[~ok[..., None] | (cost > _LOSS * ahead + _FAR)] = np.inf
        before = FEW + 1 + ahead[:, None] - ahead               # the first FEW + 1 columns stand for what is impossible
        row = np.full((FLASHES + 1, len(a), 2 * FEW + 2), np.inf)
        row[0, :, FEW + 1] = 0
        way = np.empty((FLASHES, len(a), FEW + 1), int)
        for i in range(FLASHES):
            tot = row[i][:, before] + cost[:, i]
            way[i], row[i + 1][:, FEW + 1:] = tot.argmin(2), tot.min(2)
        out, way = {}, way.tolist()
        for f, (first, m) in enumerate(zip(a.tolist(), size.tolist())):
            k = FLASHES - m
            if row[m, f, FEW + 1 + k] < np.inf:
                gone = np.zeros(m, int)
                for i in range(m - 1, -1, -1):
                    gone[i] = way[i][f][k]
                    k -= way[i][f][k]
                out[first] = (np.arange(1, m + 1) + gone.cumsum()) % FLASHES, gone
        return out

    def _place(self, whole):
        """Which place in a frame does each flash seen belong to? -> (places, flashes lost before each; -1: lost our place).
        The place is -1 for a flash that was never sent."""
        n = len(whole)
        lit = whole[:, 1] - whole[:, 0]
        dark = np.clip(whole[1:, 0] - whole[:-1, 1], 0, self.top - 1)
        dark2 = np.clip(whole[2:, 0] - whole[:-2, 1], 0, self.top - 1)          # if the flash between is false
        long = lit > self.sync - self.margin // 2
        odd = ~long & ((lit < self.base - self.slack) | (lit > self.base + self.levels - 1 + self.slack))
        # most bursts lose nothing. Then the long flashes are 48 apart, no wait is too long, and there is nothing to work out
        every = np.arange(n) % FLASHES
        if n % FLASHES == 1 and (long == (every == 0)).all() and not odd.any() \
                and (np.abs(whole[1:, 0] - whole[:-1, 1] - self.base - (self.levels - 1) / 2) <= (self.levels - 1) / 2).all():
            return every, np.zeros(n, int)
        frames = self._frames(dark, long, odd | (lit > self.sync + self.slack))
        best = np.empty((n, FLASHES))
        lost, came = np.zeros((n, FLASHES), int), np.zeros((n, FLASHES), int)
        first = np.arange(FLASHES) == 0
        kind = np.where(long[:, None] == first, 0, np.where(first, _ODD, 2 * _ODD))     # nothing else looks as long
        kind = kind + _ODD * odd[:, None]
        every, at = np.arange(FLASHES), np.arange(FLASHES) * (MOST + 1)
        dark, dark2 = dark.tolist(), dark2.tolist()
        skip = np.zeros((n, FLASHES), bool)
        best[0] = np.minimum(_LOSS * np.arange(FLASHES), _JUMP) + kind[0]
        e, solved = 0, {}
        while e < n - 1:
            # the long flash itself must be a sure one: the right place, after a wait that makes sense
            if e in frames and best[e].argmin() == 0 and (e == 0 or e in solved or best[e, 0] < best[e - 1].min() + _FAR):
                done = e + len(frames[e][0])
                best[done - 1:done + 1] = np.inf
                best[done, 0], solved[done] = best[e, 0], e
                e = done
                continue
            e += 1
            jump = float(best[e - 1].min()) + _JUMP
            tot = best[e - 1].take(self.before) + self.cost[dark[e - 1]]
            j = at + tot.argmin(1)                              # for every place, the likeliest number of lost flashes
            now, lost[e], came[e] = tot.take(j), j - at, self.before.take(j)
            if e == 1:                                          # the very first flash may be false
                other = np.minimum(_LOSS * every, _JUMP) + codec._FALSE
                use = other < now
                now[use], skip[e][use], lost[e][use] = other[use], True, 0
            else:
                tot = best[e - 2].take(self.before) + self.cost[dark2[e - 2]]
                j = at + tot.argmin(1)
                other = tot.take(j) + codec._FALSE
                use = other < now
                if use.any():
                    now[use], skip[e][use] = other[use], True
                    lost[e][use], came[e][use] = (j - at)[use], self.before.take(j)[use]
            worse = now > jump
            if worse.any():
                now[worse], lost[e][worse], came[e][worse], skip[e][worse] = jump, -1, best[e - 1].argmin(), False
            best[e] = now + kind[e]
        # a burst ends with the long flash
        p = int((best[-1] + np.minimum(_LOSS * (-np.arange(FLASHES) % FLASHES), _JUMP)).argmin())
        places, gone = np.full(n, -1), np.zeros(n, int)
        e = n - 1
        while e >= 0:
            if p == 0 and e in solved:
                a = solved[e]
                places[a + 1:e + 1], gone[a + 1:e + 1] = frames[a]
                e = a
                continue
            places[e], gone[e] = p, lost[e, p]
            p, e = came[e, p], e - 1 - skip[e, p]
        return places, gone

    def _number(self, whole, places, gone):
        """-> the number of each flash in the burst, or -1 for a few stray ones.
        Each stretch without a jump is counted. Where it starts comes from the clock."""
        flash = 2 * self.base + self.levels - 1                      # average time per flash
        frame = flash * FLASHES + self.sync - self.base - (self.levels - 1) / 2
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
        for e in np.flatnonzero((gone == 1) & (dark < self.base + self.levels)):
            for way in (-1, 1):
                f = e
                while True:
                    if number[f if way > 0 else f - 1] % FLASHES == 0:      # a long flash shows its place
                        break
                    f += way
                    if not 0 < f < len(number) or gone[f] < 0:
                        break
                    if gone[f] == 0 and 3 * self.base <= dark[f]:
                        found.append((self.cost[dark[f], FLASHES // 2, 1], int(min(e, f)), int(max(e, f)), -way))
        for _, a, b, by in sorted(found)[:MOVES]:
            other = number.copy()
            other[a:b] += by
            yield other

    def _open(self, number, place, frames, guesses=(False, True)):
        """Try to read a burst of this many frames. place: where each edge fell, in steps, as rows of (on, off).
        -> {place in the burst: (index, last, data)}"""
        n, end = frames // FRAMES, frames * FLASHES
        e = np.flatnonzero((number >= 0) & (number <= end))
        if not len(e):
            return {}
        seen, first = self._seen(number[e], place[e], frames)
        turns = [0] if first else list(range(LEVELS))
        found = {}
        for way in range(2 if self.fine else 1):
            fine = None
            at = seen - way
            if self.fine:
                belief = np.where(np.isnan(at), 0, finebit.beliefs(np.nan_to_num(at), self.spread))
                bits = [self.fine.decode(b) for b in belief.reshape(-1, self.fine.bits)]
                if any(b is None for b in bits):
                    continue
                fine = np.concatenate([b[:self.fine.data] for b in bits])
                at = (at - np.concatenate(bits)) / 2
            tries = turns if not self.fine or not first else [0, 1, -1]
            for by in tries:
                got = self._read(at - by, fine, frames, guesses if len(tries) < LEVELS else (False,))
                if len(got) > len(found):
                    found = got
                if found:
                    return found
        return found

    def _seen(self, number, place, frames):
        """-> (where each edge fell, in steps after the count started, or nan; was the first flash seen)"""
        # take off the time that every length has anyway. What is left tells the data, once we know where the count started
        frame, flash = number // FLASHES, number % FLASHES
        extra = self.sync - self.base
        start = 2 * self.base * number + extra * (frame + (flash > 0))
        here = place - np.column_stack((start, start + self.base + extra * (flash == 0)))
        # flash 1 to 47 of a frame: its two edges are parts 2g - 2 and 2g - 1. A long flash's edges are both the last part
        # of the frame before.
        part = frame * PARTS + 2 * flash - 2
        part = np.column_stack((part, part + 1))
        part[flash == 0] = (frame[flash == 0] * PARTS - 1)[:, None]
        first = here[number == 0]
        zero = round(float(first.mean())) if len(first) else 0
        told = part >= 0
        seen = np.full(frames * PARTS, np.nan)
        seen[part[told][::-1]] = (here - zero)[told][::-1]
        return seen, len(first) > 0

    def _read(self, at, fine, frames, guesses):
        """at: where each part fell, in places. -> {place in the burst: (index, last, data)}"""
        n = frames // self.each
        sure = ~np.isnan(at)
        near = np.round(np.nan_to_num(at)).astype(int)
        away = np.where(sure, np.nan_to_num(at) - near, 0)
        other = near + np.where(away > 0, 1, -1)
        gray = np.array(GRAY)
        def order(x):                                           # the order that burst() wrote the half bytes in
            x = x.reshape(frames, PARTS)
            return np.concatenate((x[:, :-1].ravel(), x[:, -1])).reshape(-1, 2)
        near, other, away, sure = (order(x) for x in (gray[near % LEVELS], gray[other % LEVELS], away, sure))
        value, sure = near[:, 0] << 4 | near[:, 1], sure.all(1)
        if fine is not None:
            known = np.packbits(fine.astype(np.uint8))
            value, sure = np.append(value, known)[:n * self.blocks.size], np.append(sure, np.ones(len(known), bool))[:n * self.blocks.size]
        changed = np.column_stack((other[:, 0] << 4 | near[:, 1], near[:, 0] << 4 | other[:, 1]))
        doubts = [(k, h) for k, h in zip(*np.unravel_index(np.argsort(-np.abs(away), axis=None, kind="stable"), away.shape))
                  if sure[k] and abs(away[k, h]) > 0.2]
        out = {}
        for guess in guesses:
            for c in range(n):
                if c not in out:
                    others = [{int(k // n): int(changed[k, h])} for k, h in doubts if k % n == c][:2 * self.blocks.parity] if guess else []
                    got = self.blocks.open(value[c::n], np.flatnonzero(~sure[c::n]).tolist(), others)
                    if got:
                        out[c] = got[0]
        return out

    def decode(self, on, off, level=False):
        """Edge times in us -> ({index: (last, data)}, flashes rebuilt). level: the sender's clock was taken care of already"""
        out, rebuilt = {}, 0
        on, off = np.asarray(on, float), np.asarray(off, float)
        real = off - on > 0.75 * SHORTEST_US                    # anything shorter was never sent
        on, off = on[real] / self.step_us, off[real] / self.step_us
        if len(on) < 2:
            return out, rebuilt
        whole, away, self.spread = _snap(on, off, 0.03 if self.fine else 0.1, level)
        # flashes may always look some whole steps long: pick the shift that puts most lengths in range
        lit, dark = whole[:, 1] - whole[:, 0] - self.base, whole[1:, 0] - whole[:-1, 1] - self.base
        reach = int(2 / self.step_us)
        shifts = np.array(sorted(range(-reach, reach + 1), key=abs))
        a, d = lit - shifts[:, None], dark + shifts[:, None]
        fits = ((a >= 0) & (a < self.levels)).sum(1) + 3 * (a == self.levels - 1 + self.margin).sum(1) + ((d >= 0) & (d < self.levels)).sum(1)
        whole[:, 1] -= shifts[fits.argmax()]                    # the smallest of the best
        places, gone = self._place(whole)
        real = places >= 0
        whole, away, places, gone = whole[real], away[real], places[real], gone[real]
        number = self._number(whole, places, gone)
        if self.fine:                                           # every long flash is equally long: a finer look at that shift
            long = (whole + away)[places == 0]
            if len(long) > 3:
                whole[:, 1] -= round(float(np.mean(long[:, 1] - long[:, 0]) - self.sync))
        last = number.max()
        if last < 1:
            return out, rebuilt
        unit = self.each * self.group
        seen = -(-int(last) // FLASHES)
        frames = -(-seen // unit) * unit
        # usually the first and last flash were seen. If not, the burst was longer than it looks.
        best = {}
        for early in range(frames - seen + 1):
            shifted = np.where(number >= 0, number + early * FLASHES, -1)
            best = self._open(shifted, whole + away, frames)
            if best:
                break
        n = frames // self.each
        if len(best) < n and not self.fine:
            for other in self._moves(whole, number, gone):
                if len(self._open(other, whole + away, frames, (False,))) > len(best):
                    best = self._open(other, whole + away, frames)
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
