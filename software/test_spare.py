"""Checks the spare parts: any of them fill any hole. Run: python test_spare.py"""
import binascii
import random

import oneway as ow
import spare


def test_every_product():
    for a, b in ((0, 7), (1, 200), (2, 128), (83, 202)):
        want, x, y = 0, a, b
        while y:
            want, x, y = want ^ (x if y & 1 else 0), (x << 1) ^ (0x11D if x & 128 else 0), y >> 1
        assert spare.TIMES[a, b] == want
    assert all(spare.TIMES[x, spare.OVER[x]] == 1 for x in range(1, 256))


def test_any_parts_will_do():
    """As soon as a group has as many parts and spares as it has parts, it is whole. In any order, with every part right"""
    for total in (1, 2, 3, 84, 85, 86, 171, 400):
        r = random.Random(total)
        parts = [r.randbytes(150) for _ in range(total - 1)] + [r.randbytes(77)]
        one, most = spare.make(parts), min(spare.most(total), 3 * total)
        spares = [one(i) for i in range(most)]
        for _ in range(10):
            holes, got, order = spare.Holes(total), {}, r.sample(range(total + most), total + most)
            seen = [0] * holes.n
            for n in order:
                g = (n if n < total else n - total) % holes.n
                if n in got:
                    continue
                seen[g] += 1
                if n < total:
                    got[n] = parts[n]
                    holes.have(n)
                else:
                    holes.add(n - total, spares[n - total])
                got.update(holes.fill(g, got))
                size = len(range(g, total, holes.n))
                assert (sum(i % holes.n == g for i in got) == size) == (seen[g] >= size), (total, g)
                if len(got) == total:
                    break
            assert len(got) == total and all(got[i][:len(p)] == p for i, p in enumerate(parts)) and holes.share() == 1


def test_messages_of_every_length():
    """Also when the last part came out of spares, and when the message ends in zeros"""
    size = ow.room("safe")
    for n in (0, 1, size - 1, size, size + 1, 3 * size, 5000):
        for seed in range(8):
            r = random.Random(seed)
            m = (r.randbytes(n), bytes(n), r.randbytes(n // 2) + bytes(n - n // 2))[seed % 3]
            parts = [m[i:i + size] for i in range(0, n, size)] or [b""]
            one, total, got = spare.make(parts), len(parts), []
            head = (7).to_bytes(2, "big") + total.to_bytes(2, "big") + binascii.crc32(m).to_bytes(4, "big")
            ear = ow.Listener(lambda data, st: got.append(data))
            for i in r.sample(range(3 * total), 3 * total):
                ear._block(i, i == total - 1, head + (parts[i] if i < total else one(i - total)))
            assert got == [m] and not ear.open, (n, seed)


def test_a_wrong_spare_is_never_shown():
    m, got = random.Random(1).randbytes(1000), []
    parts = [m[i:i + 153] for i in range(0, 1000, 153)]
    one, head = spare.make(parts), (7).to_bytes(2, "big") + (7).to_bytes(2, "big") + binascii.crc32(m).to_bytes(4, "big")
    ear = ow.Listener(lambda data, st: got.append(data))
    ear._block(7, False, head + bytes(153))
    for i in range(1, 7):
        ear._block(i, i == 6, head + parts[i])
    assert not got and not ear.open


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
