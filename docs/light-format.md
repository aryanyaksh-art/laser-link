# What is in the light

How the two-Pico link packs a message. For anyone writing another sender or receiver. The code is [`oneway.py`](../software/oneway.py) and [`spare.py`](../software/spare.py). [`test_light_format.py`](../software/test_light_format.py) holds a second sender written only from this page, and checks that its flashes are the same. The commands between laptop and Pico are in [How the laptop talks to the Pico](pico-protocol.md).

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

**Two settings in one message:** `auto` sends the parts once at `faster` and the spare parts at `safe`. Then it sends the first `floor(0.42 T) - 10` of its `T` parts again at `safe`. All parts are 153 bytes long then, so a `faster` block is not quite full. Every block says how long its data is. A receiver needs nothing new for this, if it goes by the block numbers and not by the setting. A message of fewer than 30 parts is sent at `safe` only, and so is one that is sent again.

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
- **The last part's length:** a last part that came out of spares has zeros after it. The right length is the one that makes the CRC-32 fit. If more than one length fits, wait for the last part itself.
- **Asked for more light than that:** after its last spare, the sender starts again with part 0.

A message of one part is sent again instead. Its spares would all be the same.

A receiver that ignores block numbers from `T` up still works, but it gets only one chance at each part. A receiver that knows spares also reads senders that repeat everything.

## From a block to flashes

| Setting | Step | Places | Shortest time | Long flash | Blocks in a burst | Frames for each | Bytes in a block | Of the message |
|---|---|---|---|---|---|---|---|---|
| `safe` | 1 us | 16 | 10 steps | 29 steps | 1 to 3 | 4 | 190 | 153 |
| `quick` | 0.4 us | 16 | 25 | 44 | 1 to 3 | 4 | 190 | 153 |
| `fast` | 0.2 us | 32 | 50 | 86 | 3 | 4 | 232 | 195 |
| `faster` | 0.1 us | 64 | 100 | 173 | 4 | 3 | 205 | 168 |
| `fastest` | 0.05 us | 128 | 200 | 347 | 4 | 3 | 237 | 200 |

**1. The block.** All numbers are big-endian.

| Bytes | What |
|---|---|
| 0 and 1 | Block number times 2, plus 1 if this is the last part |
| 2 | How many bytes of data follow |
| 3 and on | The 8 bytes in front of the part, then the part, filled up with zeros |
| The next 2 | CRC-16 of everything before (polynomial `0x1021`, starts at `0xFFFF`) |
| The last 24 | Reed-Solomon repair bytes, in GF(256) with `0x11D`. The roots are 2^0 to 2^23, and the first byte has the highest power |

**2. The stream.** The blocks of a burst take turns, one byte each. The `T` parts, and every `T` spares after them, start with a new burst. If the burst before has too few blocks for its setting, fill it with its own blocks again, from the first one. With `F` frames in the burst, the stream is used like this:

- The first `47 F` bytes: 47 for each frame, in order. Each byte gives two values, the high 4 bits first. They are the frame's lengths 0 to 93.
- The next `F / 2` bytes: one value for each frame, its length 94.
- What is left: the fine bits, see step 4. In `faster` two zero bytes fill the end.

**3. Places.** Value `v` becomes the place `p` from 0 to 15 for which `p xor (p >> 1) = v` (a Gray code). So a place that is misread by one step spoils one bit.

**4. Fine bits** (not in `safe` and `quick`). Take the bits of the bytes that are left, the highest bit of each byte first, in pieces of 1,008. Each piece gets 132 repair bits behind it, which makes one fine bit for each of the burst's 1,140 lengths.

- `fast` has one piece, `faster` two and `fastest` three. Start with the **last** piece: new place = 2 x place + fine bit. Then the piece before it, and so on.
- Repair bit `c` is repair bit `c - 1` xor the data bits in row `c` of a fixed table. The table is made by [`finebit.py`](../software/finebit.py). To see it as JSON, run this in `software`:

```powershell
python -c "import finebit, json; print(json.dumps([[int(v) for v in row.nonzero()[0]] for row in finebit.get(1140, 1008).sums]))"
```

**5. Lengths.** Each length is the shortest time plus `(this place - the place before) mod Places`, in steps. The places run on through the whole burst, and the first one is counted from 0.

**6. Frames.** A frame is the long flash, then its 95 lengths: dark, light, dark and so on, ending with dark. After the last frame comes one more long flash, and then at least 1 ms of dark.
