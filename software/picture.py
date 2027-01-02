"""Cuts a picture into pieces that can each be shown as soon as they arrive, in any order.

A JPEG picture is a row of 16 x 16 pixel tiles. Normally each tile only makes sense after all the ones before it. With a restart
mark after every tile they no longer depend on each other. So each block that crosses the light holds a few whole tiles and says
where they belong, and the receiver builds a JPEG from the tiles it has, with a dark tile wherever one is missing.

Neighbouring blocks hold tiles from different places. So the picture fills in everywhere at once, and a gap in the beam
leaves small holes instead of a missing strip.
"""
import io
import math
from functools import lru_cache

import numpy as np

TILE, MOST = 16, 60_000             # pixels across a tile, and the bytes a picture may take
HEAD = 6                            # bytes before the tiles in each piece: quality, width and height in tiles, first tile (2), where it starts
NONE = 255                          # "where it starts" when no tile starts in this piece
DARK = (22, 23, 26)
KINDS = "JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF"
QUALITIES = (85, 78, 70, 62, 54, 46, 38, 30)


class NotAPicture(ValueError):
    pass


def _jpeg(im, quality):
    """-> (everything before the tiles, [each tile])"""
    f = io.BytesIO()
    im.save(f, "JPEG", quality=quality, subsampling=2, optimize=False, progressive=False, restart_marker_blocks=1)
    raw = f.getvalue()
    at = raw.index(b"\xff\xda")
    at += 2 + int.from_bytes(raw[at + 2:at + 4], "big")
    tiles, start, first = [], at, at
    while True:
        end = raw.index(b"\xff", start)
        while raw[end + 1] == 0:                    # an ordinary 255 in the data is written as 255, 0
            end = raw.index(b"\xff", end + 2)
        tiles.append(raw[at:end])
        if raw[end + 1] == 0xD9:
            return raw[:first], tiles
        at = start = end + 2


def _stride(n):
    """Piece i of n carries part i * stride % n of the picture"""
    return next(s for s in range(max(1, round(0.618 * n)), 2 * n + 2) if math.gcd(s, n) == 1)


def pack(source, room, most=MOST, wide=800, high=608):
    """source: a file name, what is in a file, or an image. room: bytes in each piece -> the message, a whole number of pieces"""
    from PIL import Image, ImageOps
    Image.init()                                    # or Pillow does not know all of KINDS yet
    try:
        im = source if isinstance(source, Image.Image) else Image.open(io.BytesIO(source) if isinstance(source, bytes) else source, formats=KINDS)
        kind = im.format
        im = ImageOps.exif_transpose(im)
        im.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise NotAPicture(str(e))
    if im.mode == "F" or im.mode == "I" and kind != "PNG":
        raise NotAPicture("nothing says which number is white")
    if im.mode[0] == "I":                           # 16 bits of grey. Pillow would cut them off at 255
        im = Image.fromarray((np.asarray(im).astype(int).clip(0, 65535) / 257).round().astype(np.uint8))
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, DARK + (255,)), im)
    im = im.convert("RGB")
    size = min(1, wide / im.width, high / im.height)
    while True:
        want = [max(1, round(n * size)) for n in im.size]
        w, h = (min(255, round(n / TILE) if n % TILE < 0.03 * n else -(-n // TILE)) for n in want)
        fitted = Image.new("RGB", (w * TILE, h * TILE), DARK)           # whole tiles. A few pixels may go at the edges, or dark ones be added
        fitted.paste(im.resize(want, Image.LANCZOS), ((w * TILE - want[0]) // 2, (h * TILE - want[1]) // 2))
        for quality in QUALITIES:
            _, tiles = _jpeg(fitted, quality)
            if max(map(len, tiles)) < 256 and sum(map(len, tiles)) + len(tiles) < most * (1 - HEAD / room):
                return _pieces(tiles, quality, w, h, room)
        size *= 0.8


def _pieces(tiles, quality, w, h, room):
    stream, starts = b"", []
    for t in tiles:
        starts.append(len(stream))
        stream += bytes([len(t)]) + t
    size = room - HEAD
    n = -(-len(stream) // size)
    parts, tile = [], 0
    for c in range(n):
        while tile < len(starts) and starts[tile] < c * size:
            tile += 1
        here = tile < len(starts) and starts[tile] < (c + 1) * size
        parts.append(bytes([quality, w, h]) + tile.to_bytes(2, "big") + bytes([starts[tile] - c * size if here else NONE])
                     + stream[c * size:(c + 1) * size].ljust(size, b"\0"))
    step = _stride(n)
    return b"".join(parts[i * step % n] for i in range(n))


@lru_cache(4)
def _empty(quality, w, h):
    """-> (the start of a JPEG like this one, one dark tile)"""
    from PIL import Image
    start, tiles = _jpeg(Image.new("RGB", (w * TILE, h * TILE), DARK), quality)
    return start, tiles[0]


def draw(parts, total):
    """parts: {number: piece}, as many as have arrived of total -> (JPEG, share of the tiles that are there), or None if it is not a picture"""
    step, order, looks = _stride(total), {}, None
    for i, piece in parts.items():
        if len(piece) <= HEAD or looks not in (None, piece[:3]):
            return None
        looks = piece[:3]
        order[i * step % total] = piece
    if not looks or not looks[1] * looks[2] or not 1 <= looks[0] <= 95:
        return None
    quality, w, h = looks
    have, left, last = {}, b"", None
    for c in sorted(order):
        piece = order[c]
        if last != c - 1:                           # the piece before is missing, so start at the first whole tile
            if piece[5] == NONE:
                continue
            left, tile = piece[HEAD + piece[5]:], int.from_bytes(piece[3:5], "big")
        else:
            left += piece[HEAD:]
        last = c
        while left and tile < w * h and len(left) > left[0]:
            have[tile] = left[1:1 + left[0]]
            left, tile = left[1 + left[0]:], tile + 1
    start, dark = _empty(quality, w, h)
    out = [start]
    for t in range(w * h):
        out += [have.get(t, dark), bytes([0xFF, 0xD0 + t % 8])]
    out[-1] = b"\xff\xd9"
    return b"".join(out), len(have) / (w * h)
