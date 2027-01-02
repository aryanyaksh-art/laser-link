"""The (2,7) run-length code from hard disks: a stronger opponent than plain on-off keying, under the same rule.

Time is cut into cells of a third of the shortest flash, 3.33 us when that is 10 us. The light only changes at the start of a cell, and never
twice within 3 cells. Every 2 cells carry one bit, so it is 1.5 times as fast as plain on-off keying. The code for DVDs, EFMPlus, has the same speed.
It uses the same blocks and repair as on-off keying and the edge code. Like PPM, it gets what the edge code learned about the laser.
Only for comparison, with one clock for both ends.
"""
import itertools

import numpy as np

import blocks
import codec
import onoff

WORDS = {"10": "0100", "11": "1000", "000": "000100", "010": "100100", "011": "001000", "0010": "00100100", "0011": "00001000"}     # 1: the light changes
SYNC, START, END = 11, 25, 12       # cells: the long flash at both ends, where the data starts, and from the end of the data to the last flash
LOOK = 4, 8                         # a bit can be read from 4 cells before it to 8 after


def _cells(bits):
    """data bits -> 0 or 1 for every cell. One bit is two cells. Ones are added until the last word is whole"""
    out, word = [], ""
    for b in itertools.chain(bits, itertools.repeat(1)):
        word += str(b)
        if word in WORDS:
            out += WORDS[word]
            word = ""
        if len(out) >= 2 * len(bits):
            return np.array(out, int)


def _table():
    """For every look at 12 cells: the bit in it. Looks that are never sent get the bit of the nearest one that is"""
    bits = np.random.default_rng(1).integers(0, 2, 60000)
    cells, size = np.concatenate((np.zeros(LOOK[0], int), _cells(bits), np.zeros(LOOK[1], int))), sum(LOOK)
    look = np.lib.stride_tricks.sliding_window_view(cells, size)[:2 * len(bits):2] @ (1 << np.arange(size))
    table = np.full(1 << size, -1)
    table[look] = bits
    assert (table[look] == bits).all()                      # one look never means both
    known = np.flatnonzero(table >= 0)
    far = np.array([bin(i).count("1") for i in range(1 << size)])
    for i in np.flatnonzero(table < 0):
        table[i] = table[known[far[known ^ i].argmin()]]
    return table


TABLE = _table()


def _count(n_blocks):
    return n_blocks * blocks.SIZE * 8


def pulses(some):
    """list of blocks -> (on, period) in 0.2 us ticks"""
    data = START + np.flatnonzero(_cells(np.unpackbits(blocks.mix(some).astype(np.uint8)).tolist()))
    last = START + 2 * _count(len(some)) + END
    change = [0, SYNC, 2 * SYNC, *data]
    if len(change) % 2:                                     # the light is still on
        change.append(max(change[-1] + 3, last - 4))
    at = np.round(np.array([*change, last, last + SYNC]) * onoff.SLOT_US / 3 / codec.TICK_US).astype(int)
    on, off = at[::2], at[1::2]
    return [(int(b - a), int(c - a)) for a, b, c in zip(on, off, np.append(on[1:], off[-1] + 1))]


def decode(on, off, n_blocks, parity=None):
    """Edge times in us -> {index: (last, data)}"""
    cell, n = onoff.SLOT_US / 3, _count(n_blocks)
    on, off = np.asarray(on, float) / cell, np.asarray(off, float) / cell
    if len(on) < 10:
        return {}
    long = np.abs(off - on - SYNC) < 1
    first, final = [i for i in range(3) if long[i]], [i for i in range(len(on) - 3, len(on)) if long[i]]
    if not first and not final:
        return {}
    start = on[first[0]] if first else on[final[-1]] - (START + 2 * n + END)
    def whole(t):                                           # edges that always come late do no harm
        t = t - start
        return np.round(t - np.angle(np.exp(2j * np.pi * t).mean()) / (2 * np.pi)).astype(int)
    change = np.sort(np.concatenate((whole(on), whole(off)))) - START
    apart = np.diff(change)
    cells, strange = np.zeros(2 * n + sum(LOOK), int), np.zeros(2 * n + sum(LOOK), bool)
    inside = change[(change >= 0) & (change < 2 * n)]
    cells[inside + LOOK[0]] = 1
    for i in np.flatnonzero((apart < 3) | (apart > 8)):     # never sent: a flash is missing, or one is false. Repair does more when it knows where
        a, b = np.clip((change[i], change[i + 1] + 1), 0, 2 * n)
        strange[a + LOOK[0]:b + LOOK[0]] = True
    look = np.lib.stride_tricks.sliding_window_view(cells, sum(LOOK))[:2 * n:2] @ (1 << np.arange(sum(LOOK)))
    word = np.packbits(TABLE[look].astype(np.uint8)).reshape(-1, n_blocks)
    lost = strange[LOOK[0]:LOOK[0] + 2 * n].reshape(-1, n_blocks, 16).any(2)
    out = {}
    for c in range(n_blocks):
        missing = np.flatnonzero(lost[:, c]).tolist()
        book = blocks.get(parity)
        got = book.open(word[:, c], missing if len(missing) <= book.parity else ())
        if got:
            (index, last, data), _ = got
            out[index] = last, data
    return out
