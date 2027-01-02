# What is in the light

How the two-Pico link packs a message. For anyone writing another sender or receiver. The code is [`oneway.py`](../software/oneway.py) and [`spare.py`](../software/spare.py). The commands between laptop and Pico are in [How the laptop talks to the Pico](pico-protocol.md).

## Blocks

A message is cut into parts. Each part travels in one block, and 3 blocks travel in one burst (4 in the two finest settings).

Every block carries its own number, a mark on the last part, its own check, and 8 bytes in front of the part:

| Bytes | What |
|---|---|
| 0 and 1 | Message number |
| 2 and 3 | Top 2 bits: 0 text, 1 file, 2 picture. Other 14 bits: how many parts the message has |
| 4 to 7 | CRC-32 of the whole message |

All parts are the same length, except the last one.

**Training:** every setting but `safe` starts with 8 bursts of one block at the `safe` setting. They say "0 parts", and byte 4 is the setting that follows: 0 safe, 1 quick, 2 fast, 3 faster, 4 fastest. They come again after every 250 bursts of a long message.

**Two settings in one message:** `auto` sends the parts once at `faster` and the spare parts at `safe`. All of them are 153 bytes long then, so a `faster` block is not quite full. Every block says how long its data is. A receiver needs nothing new for this, if it goes by the block numbers and not by the setting.

## Text, files and pictures

- **Text:** UTF-8.
- **File:** one byte with the length of the name, the name in UTF-8, then what is in the file. The name has at most 120 bytes and no folders. A receiver must clean it again before saving.
- **Picture:** a JPEG cut up so that every part can be shown by itself. The code is [`picture.py`](../software/picture.py).

A picture is always a whole number of parts, all the same length. Each part starts with 6 bytes:

| Bytes | What |
|---|---|
| 0 | JPEG quality, as Pillow counts it |
| 1 and 2 | Width and height, in tiles of 16 x 16 pixels |
| 3 and 4 | Number of the first tile that starts in this part, counted row by row |
| 5 | Where that tile starts in the rest of this part. 255: none starts here |

The rest is a piece of one long row of tiles, each with its length (1 byte) in front. A length of 0 is filling at the end.

- **Order:** part `i` of `n` holds piece `i * s mod n` of that row. `s` is the first number from `round(0.618 n)` up, and at least 1, that shares no factor with `n`.
- **To show it:** make a dark JPEG of this size and quality with a restart mark after every tile, and keep everything before its first tile. Then put the tiles there, with the marks `FF D0` to `FF D7` in turn between them and `FF D9` at the end. A missing tile becomes the dark one.
- **JPEG details:** standard Huffman tables, 4:2:0 colour, not progressive.

## Spare parts

After the parts come spares, with the numbers after the last part. With `T` parts, spare `s` is block number `T + s`. Any spare can replace any missing part of its group.

- **Groups:** there are `G = ceil(T / 85)` groups. Part `i` is in group `i mod G`, as its number `c = i div G`. Spare `s` is in group `s mod G`, as its number `r = s div G`.
- **Sum:** a spare is the sum of all parts `c` of its group, each multiplied by `1 / ((85 + r) xor c)`. The last part is filled up with zeros first.
- **Numbers:** sums and products are in GF(256) with the polynomial `0x11D`, as in [`blocks.py`](../software/blocks.py). A sum is an xor.
- **Most:** 170 spares per group, and block numbers below 32,768.
- **Getting a part back:** if a group misses `n` parts and has `n` spares, take the parts that are there out of the spares and solve for the rest.
- **The last part's length:** a last part that came out of spares has zeros after it. The right length is the one that makes the CRC-32 fit.

A message of one part is sent again instead. Its spares would all be the same.

A receiver that ignores block numbers from `T` up still works, but it gets only one chance at each part. A receiver that knows spares also reads senders that repeat everything.
