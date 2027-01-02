"""Checks pictures in pieces. No hardware needed. Run: python test_picture.py"""
import io
import os
import random

import numpy as np
from PIL import Image

import oneway as ow
import picture as pic

HERE = os.path.dirname(os.path.abspath(__file__))
PLANET = os.path.join(HERE, "..", "docs", "images", "planet.png")


def noisy(w, h, seed=0):
    return Image.fromarray(np.random.default_rng(seed).integers(0, 256, (h, w, 3), np.uint8))


def cut(message, room):
    assert len(message) % room == 0
    return dict(enumerate(message[i:i + room] for i in range(0, len(message), room)))


def pixels(jpeg):
    im = Image.open(io.BytesIO(jpeg))
    im.load()
    return np.asarray(im.convert("RGB")).astype(int)


def test_whole_pictures():
    for im in (PLANET, noisy(640, 480), noisy(10, 3000), noisy(1, 1), Image.new("RGBA", (300, 200), (255, 0, 0, 0)), Image.new("P", (50, 90))):
        for room in map(ow.room, ow.SETTINGS):
            m = pic.pack(im, room)
            parts = cut(m, room)
            jpeg, share = pic.draw(parts, len(parts))
            assert share == 1 and len(m) <= pic.MOST + room
            pixels(jpeg)


def test_it_still_looks_like_the_picture():
    im = Image.open(PLANET).convert("RGB")
    parts = cut(pic.pack(im, 150), 150)
    got = pixels(pic.draw(parts, len(parts))[0])
    want = np.asarray(im.resize(got.shape[1::-1], Image.LANCZOS)).astype(int)
    assert np.abs(got - want).mean() < 4, np.abs(got - want).mean()


def test_every_part_is_right_or_dark():
    """With pieces missing, each tile is exactly as in the whole picture, or dark"""
    r = random.Random(1)
    for im in (PLANET, noisy(320, 240)):
        parts = cut(pic.pack(im, 150), 150)
        full = pixels(pic.draw(parts, len(parts))[0])
        for keep in (1, 2, len(parts) // 4, len(parts) // 2, len(parts) - 1):
            some = dict(r.sample(sorted(parts.items()), keep))
            jpeg, share = pic.draw(some, len(parts))
            now, right = pixels(jpeg), 0
            for y in range(0, full.shape[0], 16):
                for x in range(0, full.shape[1], 16):
                    a, b = now[y + 2:y + 14, x + 2:x + 14], full[y + 2:y + 14, x + 2:x + 14]    # the edges blend with the next tile
                    same = np.abs(a - b).max() <= 2
                    right += same
                    assert same or np.abs(a - a[6, 6]).max() <= 1, (keep, x, y)
            assert right >= share * full.shape[0] * full.shape[1] / 256 - 1e-6 and share > (0.5 if im is PLANET else 0.2) * keep / len(parts) - 0.05, (share, keep, len(parts))


def test_nothing_is_cut_off():
    """Every edge of a picture is still there, whatever its shape: a white frame on red stays whole"""
    for w, h in ((40, 24), (100, 24), (600, 20), (120, 40), (600, 20000), (1000, 3000), (4000, 3000), (5, 5), (17, 300)):
        edge = max(1, round(0.08 * min(w, h)))
        a = np.full((h, w, 3), 255, np.uint8)
        a[edge:h - edge, edge:w - edge] = 255, 0, 0
        parts = cut(pic.pack(Image.fromarray(a), 150), 150)
        got = pixels(pic.draw(parts, len(parts))[0])
        white = got.min(2) > 110
        rows, columns = np.flatnonzero(white.any(1)), np.flatnonzero(white.any(0))
        size = min(1, 800 / w, 608 / h)
        assert abs(np.ptp(columns) + 1 - w * size) <= 0.03 * w * size + 3 and abs(np.ptp(rows) + 1 - h * size) <= 0.03 * h * size + 3, (w, h, got.shape)


def test_16_bit_grey():
    ramp = np.tile(np.linspace(0, 65535, 320), (160, 1))
    for kind, made in (("PNG", Image.fromarray(ramp.astype(np.uint16))), ("TIFF", Image.fromarray(ramp.astype(np.uint16)))):
        f = io.BytesIO()
        made.save(f, kind)
        parts = cut(pic.pack(f.getvalue(), 150), 150)
        got = pixels(pic.draw(parts, len(parts))[0]).mean((0, 2))
        assert np.abs(got - np.linspace(0, 255, 320)).max() < 6, kind
    for made in (Image.fromarray(ramp.astype(np.int32)), Image.fromarray((ramp / 65535).astype(np.float32))):
        f = io.BytesIO()
        made.save(f, "TIFF")
        try:
            pic.pack(f.getvalue(), 150)
            assert False, "nobody can know how bright this is"
        except pic.NotAPicture:
            pass


def test_other_files_are_not_pictures():
    f = io.BytesIO()
    noisy(50, 50).save(f, "PNG")
    assert pic.pack(f.getvalue(), 150)
    for data in (b"", b"hello", f.getvalue()[:200], b"%PDF-1.4", open(__file__, "rb").read()):
        try:
            pic.pack(data, 150)
            raise AssertionError(data[:10])
        except pic.NotAPicture:
            pass


def test_garbage_is_not_a_picture():
    r = np.random.default_rng(2)
    for _ in range(300):
        n = int(r.integers(1, 9))
        parts = {i: r.bytes(int(r.integers(0, 150))) for i in range(n)}
        got = pic.draw(parts, n)
        assert got is None or pixels(got[0]).size
    for _ in range(200):                            # a real one with damaged pieces must not crash either
        parts = cut(pic.pack(noisy(64, 64), 150), 150)
        i = int(r.integers(len(parts)))
        parts[i] = parts[i][:3] + r.bytes(147)
        pic.draw(parts, len(parts))


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name, flush=True)
