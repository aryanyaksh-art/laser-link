# How the laptop talks to the Pico

Over the Pico's USB serial port, in lines of text. The Pico's side is [`main.py`](../software/pico/main.py) and the laptop's side is `class Pico` in [`link.py`](../software/link.py). **Any change to either one is written down here.**

## Lines

- The laptop ends each line with `\n`. The Pico ends its lines with `\r\n`.
- Send one command, then wait for its reply. The reply starts with the same letter as the command, except `S`, which answers `R`.
- `E <reason>` instead means it could not do it. Nothing was sent, except with `E recording did not finish`, where the light did go out.
- On opening the port, send `\n?\n` and wait for `READY`. Throw away everything before it. Any line that ends in `?` gets this answer, even one that starts with half an old command.
- Numbers inside commands are hexadecimal, with a fixed number of digits.

## Commands

| Laptop sends | Pico answers | What it does |
|---|---|---|
| `?` | `READY` | Nothing. Shows the program is there |
| `N` | `N4` | Version of the two files on the Pico. Files from before two Picos do not answer |
| `V` | `V<millivolts>` | Reads GP26 (pin 31) |
| `B` | `B`, then blinks for 1.5 s | Shows which Pico this is |
| `S<rate:4><halvings:1><us:5><words>` | `R<recording>` | Sends flashes and records the sensor at the same time (one Pico) |
| `T<halvings:1><count:3><words>` | `T`, once it is being sent | Only sends |
| `L` | A stream of lines, see below | Only listens, until the next line arrives |

**`S`:** `rate` is in units of 100 kHz, `us` is how long to record, in microseconds. Each word is 8 hexadecimal digits. The recording is base64 of 32-bit little-endian words. Each bit is one look at the sensor, the lowest bit first.

**`T`:** the words are base64 of 32-bit little-endian words, 1 to 800 of them. One burst can wait while another is in the air, so send the next as soon as `T` comes back.

## Flashes

Each word is one flash and the dark after it: `(dark - 4) << 16 | (light - 3)`, both counted in ticks. So light is at least 3 ticks and dark at least 4.

A tick is 0.2 us. `halvings` makes it shorter: 0 is 0.2 us, 1 is 0.1 us and 2 is 0.05 us.

The laser may flash 50,000 times a second at most, so keep light and dark to 10 us or more each. The Pico does not check this.

## Laser on for aiming

There is no command for it. Send this line again every few hundredths of a second, waiting for `R` each time. It is 12 flashes of 13 ms with almost no dark between them, so the laser goes off by itself within 0.25 s when the lines stop.

```text
S000a000001 followed by 0000ffff twelve times
```

## Listening

| Line | Meaning |
|---|---|
| `F<base64>` | Light and dark times, in order, 16-bit little-endian. Top bit: 1 is light, 0 is dark. The other 15 bits are `n` |
| `Q` | Nothing changed for 2 ms, and everything before it was sent |
| `O` | Some times were lost, because the laptop read too slowly |
| `V<millivolts>` | GP26, about 10 times a second |
| `L` | It stopped. Then comes the answer to the line that stopped it |

Light lasted `(2n + 3) × 8 ns` and dark `(2n + 4) × 8 ns`. `n` = 32767 means 0.52 ms or longer, which also marks the end of a burst.

An empty line stops the listening. Keep reading all the time: a slow reader gets `O`.

## Versions

| Version | Changed |
|---|---|
| no answer | One Pico only: `?`, `V` and `S` |
| `N2` | Added `N`, `T` and `L` |
| `N3` | Added `B`, and the answer to any line that ends in `?` |
| `N4` | `halvings`: the first digit of what used to be 6 digits of `us` in `S`, and 4 digits of `count` in `T`. It was always 0 before, so a program written for N3 works with N4 unchanged. A burst sent with `T` is no longer cut off by an `S` right after it |
