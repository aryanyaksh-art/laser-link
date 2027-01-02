"""Spare parts for a whole message: any of them can stand in for any part that went missing.

Nobody can tell the sender which parts arrived, so it has to send more than the message. Sending everything again helps only if
a repeat happens to hold just the part that is missing. A spare part is worked out from many parts at once (a Reed-Solomon code
in GF(256), as in blocks.py, but across blocks). If 3 parts are missing, any 3 spares bring them back.

Parts are dealt out to groups in turn, like cards, so a hand in the beam costs every group a little. Each group has at most 85
parts and 170 spares. A message of one part gets spares that hold just that part, which is the same as sending it again.
"""
import numpy as np

from blocks import EXP, LOG

GROUP = 85                                                      # most parts in a group
SPARES = 2 * GROUP                                              # most spares in a group: 255 numbers are all there are
_a = np.arange(256)
TIMES = np.where((_a[:, None] == 0) | (_a == 0), 0, EXP[LOG[_a][:, None] + LOG[_a]]).astype(np.uint8)       # every product
OVER = np.append(0, EXP[255 - LOG[_a[1:]]]).astype(np.uint8)                                                # 1 / x


def groups(total):
    return -(-total // GROUP)


def most(total):
    """How many spares a message of this many parts can have"""
    return groups(total) * SPARES


def _share(rows, columns):
    """How much of each part goes into each spare. Every square piece of this table can be solved (a Cauchy matrix)"""
    return OVER[(GROUP + np.asarray(rows))[:, None] ^ np.asarray(columns)]


def _mix(table, parts):
    return np.array([np.bitwise_xor.reduce(TIMES[row[:, None], parts], 0) for row in table])


def make(parts):
    """All parts of a message, the last one may be shorter -> a function that gives spare number 0, 1, 2 and so on"""
    size, total, n = len(parts[0]), len(parts), groups(len(parts))
    whole = np.frombuffer(b"".join(parts).ljust(size * total, b"\0"), np.uint8).reshape(total, size)
    def one(number):
        mine = whole[number % n::n]
        return _mix(_share([number // n], np.arange(len(mine))), mine)[0].tobytes()
    return one


class Holes:
    """Collects the spares of one message, and fills holes as soon as it can"""

    def __init__(self, total):
        self.total, self.n = total, groups(total)
        self.spares = [{} for _ in range(self.n)]
        self.left = [len(range(g, total, self.n)) for g in range(self.n)]      # parts still missing in each group

    def have(self, part):
        """This part has arrived, for the first time"""
        self.left[part % self.n] -= 1

    def add(self, number, data):
        g = number % self.n
        if self.left[g]:
            self.spares[g].setdefault(number // self.n, data)

    def share(self):
        """How much of what the whole message takes has arrived, 0 to 1"""
        return 1 - sum(max(0, left - len(s)) for left, s in zip(self.left, self.spares)) / self.total

    def fill(self, group, parts):
        """parts: {number: data} of what is there -> the same for what was missing in this group, padded with zeros, or {} if it takes more spares"""
        rows = sorted(self.spares[group])[:self.left[group]]
        if not rows or len(rows) < self.left[group]:
            return {}
        size = len(self.spares[group][rows[0]])
        mine = range(group, self.total, self.n)
        gone = [c for c, i in enumerate(mine) if i not in parts]
        here = [c for c, i in enumerate(mine) if i in parts]
        right = np.frombuffer(b"".join(self.spares[group][r] for r in rows), np.uint8).reshape(len(rows), size).copy()
        if here:
            known = np.frombuffer(b"".join(parts[group + c * self.n].ljust(size, b"\0") for c in here), np.uint8).reshape(len(here), size)
            right ^= _mix(_share(rows, here), known)
        both = np.concatenate((_share(rows, gone), right), 1)
        for k in range(len(rows)):                              # every pivot of a Cauchy matrix is there without swapping rows
            both[k] = TIMES[OVER[both[k, k]], both[k]]
            by = both[:, k].copy()
            by[k] = 0
            both ^= TIMES[by[:, None], both[k]]
        self.spares[group], self.left[group] = {}, 0
        return {group + c * self.n: row.tobytes() for c, row in zip(gone, both[:, len(rows):])}
