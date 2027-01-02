"""Blocks of 190 bytes with one short header and Reed-Solomon repair in GF(256).

Used by the edge code, on-off keying and pulse-position modulation, so none of
them gets better repair here than another. Longer blocks share one header over
more data, and a longer repair code needs a smaller share of spare bytes. At
0.2 us steps the edge code uses 210 or 232 bytes, to fit the extra data it
carries, and repairs its finest bit with a code of its own (finebit.py).
"""
import binascii
from functools import lru_cache

import numpy as np

import codec

SIZE = 190                  # bytes in a block, repair included
HEADER = 5                  # block number and "last" (2), data size (1), check (2)
PARITY = 16                 # repair bytes on a clean beam. Fixes this many bytes known to be missing, or half as many wrong ones
MORE = 24                   # for beams that lose some flashes
STRONG = 40                 # for beams that lose many
SPARE = 2                   # repair bytes left over to confirm a guess

# --- arithmetic in GF(256) ---
_exp, _log, _x = [0] * 1024, [0] * 256, 1
for _i in range(255):
    for _j in range(_i, 1024, 255):
        _exp[_j] = _x
    _log[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)
EXP, LOG = np.array(_exp), np.array(_log)


def _mul(a, b):
    return _exp[_log[a] + _log[b]] if a and b else 0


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


def _open_body(body, payload):
    """Header and data -> (index, last, data), or None if the check fails"""
    if body[2] > payload or binascii.crc_hqx(body[:-2], 0xFFFF) != int.from_bytes(body[-2:], "big"):
        return None
    first = body[0] << 8 | body[1]
    return first >> 1, bool(first & 1), body[3:3 + body[2]]


class Blocks:
    def __init__(self, parity, size=SIZE):
        self.parity, self.size, self.payload = parity, size, size - HEADER - parity
        power = size - 1 - np.arange(size)                          # byte i is the coefficient of x**(size - 1 - i)
        self._up = np.arange(parity)[:, None] * power % 255
        self._down = -np.arange(parity + 1)[:, None] * power % 255
        gen = [1]
        for i in range(parity):
            gen = _polymul(gen, [_exp[i], 1])
        self._gen = LOG[gen[-2::-1]]

    # --- sending ---
    def make(self, index, last, data):
        body = (index << 1 | last).to_bytes(2, "big") + bytes([len(data)]) + data.ljust(self.payload, b"\0")
        body += binascii.crc_hqx(body, 0xFFFF).to_bytes(2, "big")
        rem = np.array(list(body) + [0] * self.parity)
        for i in range(len(body)):
            if rem[i]:
                rem[i + 1:i + 1 + self.parity] ^= EXP[self._gen + LOG[rem[i]]]
        return body + bytes(rem[len(body):].tolist())

    def split(self, message):
        """bytes -> list of blocks"""
        parts = [message[i:i + self.payload] for i in range(0, len(message), self.payload)] or [b""]
        return [self.make(i, i == len(parts) - 1, p) for i, p in enumerate(parts)]

    # --- repair ---
    def _syndromes(self, word):
        k = np.flatnonzero(word)
        return np.bitwise_xor.reduce(EXP[LOG[word[k]] + self._up[:, k]], axis=1) if len(k) else np.zeros(self.parity, int)

    def repair(self, word, missing=()):
        """A block, some known to be missing -> the bytes as sent, or None. Finds wrong bytes with the parity left over."""
        e = len(missing)
        if e > self.parity:
            return None
        word = np.array(word)
        word[list(missing)] = 0
        synd = self._syndromes(word).tolist()
        if not any(synd):
            return word
        gamma = [1]
        for i in missing:
            gamma = _polymul(gamma, [1, _exp[self.size - 1 - i]])
        # Berlekamp-Massey, started from the missing bytes
        loc, prev, length = gamma[:], gamma[:], e
        for r in range(e, self.parity):
            d = 0
            for j, c in enumerate(loc[:r + 1]):
                if c and synd[r - j]:
                    d ^= _exp[_log[c] + _log[synd[r - j]]]
            prev = [0] + prev
            if d:
                size = max(len(loc), len(prev))
                new = [(loc[j] if j < len(loc) else 0) ^ _mul(d, prev[j] if j < len(prev) else 0) for j in range(size)]
                if 2 * length <= r + e:
                    length = r + 1 + e - length
                    back = 255 - _log[d]
                    prev = [_exp[_log[c] + back] if c else 0 for c in loc]
                loc = new
        while loc and loc[-1] == 0:
            loc.pop()
        wrong = len(loc) - 1 - e
        if wrong < 0 or 2 * wrong + e > self.parity:
            return None
        j = np.flatnonzero(loc)
        where = np.flatnonzero(np.bitwise_xor.reduce(EXP[LOG[np.array(loc)[j]][:, None] + self._down[j]], axis=0) == 0).tolist()
        if len(where) != len(loc) - 1:
            return None
        omega = _polymul(synd, loc)[:self.parity]
        slope = [loc[j] if j % 2 else 0 for j in range(1, len(loc))]
        for i in where:
            x = self.size - 1 - i
            inv = _exp[255 - x]
            den = _eval(slope, inv)
            if not den:
                return None
            word[i] ^= _mul(_exp[x], _mul(_eval(omega, inv), _exp[255 - _log[den]]))
        return None if self._syndromes(word).any() else word

    # --- receiving ---
    def _try(self, word, missing, spare):
        """-> ((index, last, data), bytes as sent), or None. With bytes missing, some parity must be left
        over to confirm the result, because parity that is all used up fits anything."""
        fixed = self.repair(word, missing)
        if fixed is None:
            return None
        if missing:
            changed = fixed != word
            changed[missing] = False
            if len(missing) + 2 * int(changed.sum()) > self.parity - spare:
                return None
        got = _open_body(bytes(fixed[:self.size - self.parity].tolist()), self.payload)
        return got and (got, fixed)

    def open(self, word, missing=(), doubts=()):
        """Read a block. doubts: other ways to read it, as {byte number: other value, or None if it cannot be read},
        the most doubtful first."""
        word, missing = np.array(word), sorted(missing)
        got = self._try(word, missing, 1)
        if got or not doubts:
            return got
        # treat the most doubtful bytes as missing: that costs half as much parity as a wrong byte
        gone, tried = set(missing), len(missing)
        for d in doubts:
            gone |= set(d)
            if len(gone) > self.parity - SPARE:
                break
            if len(gone) >= tried + 2:
                tried = len(gone)
                got = self._try(word, sorted(gone), SPARE)
                if got:
                    return got
        # or read a few of them the other way
        def open_with(some):
            other, gaps = word.copy(), set(missing)
            for d in some:
                for i, v in d.items():
                    if v is None:
                        gaps.add(i)
                    else:
                        other[i] = v
                        gaps.discard(i)
            return self._try(other, sorted(gaps), SPARE)
        return codec.second_choice(open_with, list(doubts))


@lru_cache(None)
def get(parity=None, size=SIZE):
    return Blocks(PARITY if parity is None else parity, size)


def mix(blocks):
    """The blocks of a burst take turns, one byte each, so a blocked beam costs every block a little"""
    return np.array([list(b) for b in blocks]).T.ravel()
