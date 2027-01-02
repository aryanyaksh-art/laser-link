"""Checks docs/light-format.md: a second sender, written only from that page, must make the same flashes. Run: python test_light_format.py"""
import binascii
import os

import finebit
import oneway as ow

# setting: (step in ticks of 0.2 us, places, shortest, long flash, blocks in a burst, frames for each, bytes in a block, of the message)
TABLE = {"safe": (5, 16, 10, 29, 3, 4, 190, 153), "quick": (2, 16, 25, 44, 3, 4, 190, 153), "fast": (1, 32, 50, 86, 3, 4, 232, 195),
         "faster": (0.5, 64, 100, 173, 4, 3, 205, 168), "fastest": (0.25, 128, 200, 347, 4, 3, 237, 200)}
ROWS = [[int(v) for v in row.nonzero()[0]] for row in finebit.get(1140, 1008).sums]


def times(a, b):
    """Product in GF(256) with 0x11D"""
    out = 0
    while b:
        out, a, b = out ^ a * (b & 1), a << 1 ^ 0x11D * (a >> 7), b >> 1
    return out


def crc16(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte << 8
        for _ in range(8):
            c = (c << 1 ^ 0x1021 * (c >> 15)) & 0xFFFF
    return c


ROOTS = [1]                                                 # the repair code's own polynomial, highest power first
for root in range(24):
    x = 1
    for _ in range(root):
        x = times(x, 2)
    ROOTS = [a ^ times(b, x) for a, b in zip(ROOTS + [0], [0] + ROOTS)]


def block(number, last, data, size):
    out = (2 * number + last).to_bytes(2, "big") + bytes([len(data)]) + data.ljust(size - 29, b"\0")
    out += crc16(out).to_bytes(2, "big")
    rest = list(out) + [0] * 24
    for i in range(len(out)):
        for j, g in enumerate(ROOTS[1:], 1):
            rest[i + j] ^= times(rest[i], g)
    return out + bytes(rest[-24:])


def flashes(some, setting):
    """Blocks of one burst -> [(light, light + dark)] in steps, without the pause"""
    step, places, shortest, long, most, each, size, _ = TABLE[setting]
    if places > 16:
        some = [some[i % len(some)] for i in range(most)]
    frames = each * len(some)
    stream = [b[k] for k in range(size) for b in some] + ([0, 0] if setting == "faster" else [])
    place = {p ^ p >> 1: p for p in range(16)}
    half = [place[v] for byte in stream[:47 * frames + frames // 2] for v in (byte >> 4, byte & 15)]
    at = [p for f in range(frames) for p in half[94 * f:94 * f + 94] + [half[94 * frames + f]]]
    bits = [byte >> k & 1 for byte in stream[47 * frames + frames // 2:] for k in range(7, -1, -1)]
    for start in range(len(bits) - 1008, -1, -1008):
        piece, before = bits[start:start + 1008], 0
        for row in ROWS:
            before = (before + sum(piece[v] for v in row)) % 2
            piece.append(before)
        at = [2 * p + b for p, b in zip(at, piece)]
    length = [shortest + (p - q) % places for p, q in zip(at, [0] + at)]
    line = [t for f in range(frames) for t in [long] + length[95 * f:95 * f + 95]] + [long, 0]
    return [(a, a + b) for a, b in zip(line[::2], line[1::2])]


def spares(parts, s):
    groups = -(-len(parts) // 85)
    out, r = [0] * len(parts[0]), s // groups
    for c, part in enumerate(parts[s % groups::groups]):
        over = next(x for x in range(1, 256) if times(x, 85 + r ^ c) == 1)
        out = [a ^ times(over, b) for a, b in zip(out, part.ljust(len(out), b"\0"))]
    return bytes(out)


def check(message, setting, kind, size, rounds):
    """rounds: [(setting, its block numbers)] in turn. -> how many training bursts there were"""
    parts = [message[i:i + size] for i in range(0, len(message), size)]
    head = (7).to_bytes(2, "big") + (["text", "file", "picture"].index(kind) << 14 | len(parts)).to_bytes(2, "big") + binascii.crc32(message).to_bytes(4, "big")
    got = ow.bursts(message, 7, setting, kind=kind)
    sent = [light for what, light, _ in got if what == "message"]
    want = [(s, numbers[i:i + TABLE[s][4]]) for s, numbers in rounds for i in range(0, len(numbers), TABLE[s][4])]
    assert len(sent) == len(want)
    for light, (s, some) in zip(sent, want):
        step, whole = TABLE[s][0], TABLE[s][6]
        mine = flashes([block(n, n == len(parts) - 1, head + (parts[n] if n < len(parts) else spares(parts, n - len(parts))), whole) for n in some], s)
        mine = [(a * step, b * step) for a, b in mine]
        assert light[:-1] == mine[:-1] and light[-1][0] == mine[-1][0] and light[-1][1] - light[-1][0] >= 5000, (setting, some)
    return len(got) - len(sent)


def test_every_setting():
    for setting, row in TABLE.items():
        message = os.urandom(row[-1] * 5 + 33)
        t = check(message, setting, "file", row[-1], [(setting, range(at, at + 6)) for at in (0, 6, 12)])
        assert t == (0 if setting == "safe" else 8)


def test_two_groups():
    message = os.urandom(153 * 86 + 2)
    check(message, "safe", "text", 153, [("safe", range(at, at + 87)) for at in (0, 87, 174)])


def test_auto():
    for parts in (29, 30, 40):
        message = os.urandom(153 * parts - 20)
        spare = [("safe", range(at, at + parts)) for at in (parts, 2 * parts)]
        check(message, "auto", "picture", 153, [("safe", range(parts))] + spare if parts < 30 else
              [("faster", range(parts))] + spare + [("safe", range(int(0.42 * parts) - 10))])


def test_training():
    for setting in TABLE:
        for i, (what, pulses, _) in enumerate(ow.bursts(b"hello", 7, setting)[:8 if setting != "safe" else 0]):
            data = bytes([0, 0, 0, 0, list(TABLE).index(setting), 0, 0, 0])
            k = ow.code("safe")
            r = ow.edgecode.np.array([x for p in pulses for x in (p[0], p[1] - p[0])][:-1]) * 0.2
            t = ow.edgecode.np.append(0, ow.edgecode.np.cumsum(r))
            (number, (last, said)), = k.decode(t[::2], t[1::2])[0].items()
            assert what == "training" and number == i and last and said[:8] == data and len(said) == 161


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
