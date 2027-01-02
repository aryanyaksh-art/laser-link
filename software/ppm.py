"""Pulse-position modulation: every flash is 10 us, and where it falls in its frame is the data. For a fair comparison.

The laser needs 20 us from one flash to the next, so a frame is 20 us plus the room to move in. With fine positions this is
far faster than the textbook kind with positions 10 us apart. It uses the same blocks, repair, recording and timing fix as the
edge code. It is also told when the burst starts, which the edge code has to find out by itself. With steps of 0.2 us or finer
the edge code has one more repair code, for the last bit of each step (finebit.py), which PPM has not.
"""
import numpy as np

import blocks
import codec

FLASH, SPACE = 50, 100                  # ticks of 0.2 us: 10 us of light, and 20 us from flash to flash


class PPM:
    def __init__(self, bits=5, step=1):
        """step: ticks between positions. Halves and quarters are allowed, as in finer.py"""
        self.bits, self.step, self.places = bits, step, 1 << bits
        self.frame = SPACE + (self.places - 1) * step
        self.name = f"{self.places}-PPM {step * codec.TICK_US:.1f} us"
        self.gray = np.arange(self.places) ^ np.arange(self.places) >> 1        # neighbours differ in one bit
        self.ungray = np.argsort(self.gray)

    def burst(self, some):
        """Blocks -> when each flash starts, in ticks"""
        bits = np.unpackbits(blocks.mix(some).astype(np.uint8))
        bits = np.pad(bits, (0, -len(bits) % self.bits)).reshape(-1, self.bits)
        place = self.ungray[bits @ (1 << np.arange(self.bits)[::-1])]
        return np.arange(len(place)) * self.frame + place * self.step

    @staticmethod
    def pulses(starts):
        return [(FLASH, p) for p in np.append(np.diff(starts), SPACE).tolist()]

    def decode(self, on, off, starts, count):
        """on, off: edge times in us. starts: what was sent, used only to learn when the burst started.
        -> {index: (last, data)}"""
        real = off - on > 0.75 * FLASH * codec.TICK_US
        t = ((on + off)[real] / codec.TICK_US - FLASH) / 2
        if len(t) < len(starts) / 4:
            return {}
        apart = (t[:, None] - starts[None]).ravel()
        many, edges = np.histogram(apart, np.arange(apart.min() - 1, apart.max() + 11, 10))
        rough = edges[many.argmax()] + 5
        t = t - np.median(apart[np.abs(apart - rough) < 10])
        k = np.floor((t + (SPACE - FLASH) / 2) / self.frame).astype(int)        # which frame is each flash in?
        place = np.full(len(starts), np.nan)
        good = (k >= 0) & (k < len(starts))
        place[k[good]] = (t[good] - k[good] * self.frame) / self.step
        seen = ~np.isnan(place)
        place = np.nan_to_num(place)
        near = np.clip(np.round(place), 0, self.places - 1).astype(int)
        other = np.clip(near + np.where(place > near, 1, -1), 0, self.places - 1)
        size = len(blocks.mix([bytes(blocks.SIZE)] * count))

        def read(x):
            return np.packbits((self.gray[x][:, None] >> np.arange(self.bits)[::-1] & 1).astype(np.uint8).ravel()[:8 * size])
        word = read(near).astype(int)
        gone = np.zeros(size, bool)
        for e in np.flatnonzero(~seen):
            gone[e * self.bits // 8:((e + 1) * self.bits - 1) // 8 + 1] = True
        doubts = [[] for _ in range(count)]
        for e in np.argsort(-np.abs(place - near) * seen, kind="stable")[:32 * count]:      # the least certain ones, read the other way
            flip = int(self.gray[near[e]] ^ self.gray[other[e]])
            if not flip:
                continue
            bit = e * self.bits + self.bits - flip.bit_length()
            if bit < 8 * size:
                doubts[bit // 8 % count].append({int(bit // 8 // count): int(word[bit // 8]) ^ 128 >> int(bit % 8)})
        out = {}
        for c in range(count):
            got = blocks.get().open(word[c::count], np.flatnonzero(gone[c::count]).tolist(), doubts[c][:32])
            if got:
                index, last, data = got[0]
                out[index] = last, data
        return out
