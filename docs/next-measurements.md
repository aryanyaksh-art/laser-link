# What to measure next

In order of how much each one would strengthen the result. All commands run in the `software` folder. None of this has been measured yet.

| | Measurement | Commands | How much | What it settles |
|---|---|---|---|---|
| 1 | The comparison again, in 6 sessions on at least 2 days. Aim again each time | `python compare_codes.py --rounds 50 --note "___ cm, no film, room light, session 1"` | 50 rounds × 6 | Today's result is one session. 300 bursts without a loss would mean more than 98.7% arrive, instead of 92.9%. It also gives the first real numbers for PPM |
| 2 | Shorter flashes, if you choose to run the laser past its 50 kHz rating | `python compare_codes.py --shortest 10 8 5 4 3 --rounds 50 --note "___ cm, no film"` | 50 rounds at each length | Every method now keeps to 10 µs. This shows what the edge code gains when the laser can go faster |
| 3 | Two Picos, each with its own clock, at 5 distances. Do the first distance again at the end | `python check_parts.py pair`, then `python distance.py both --passes 15 --note "room light, no film"` | 15 passes, 900 blocks a setting, at each distance | Today one Pico and one clock do both ends, over a few cm |
| 4 | A dimmer beam: 4 light levels with film, each done twice | `python check_parts.py volts`, then `python compare_codes.py --rounds 50 --note "film 1, ___ V"` | 50 rounds × 8 | How much light each method needs, which is only simulated so far |
| 5 | The demonstrations, with the output saved | `python check_parts.py block` ten times, and `python photo.py --file ../docs/images/planet.png` five times | 15 runs | The card test and the first messages were only written in the log |

1, 2, 4 and 5 need the laser and the sensor on the **same** Pico. Do them before the laser gets its own board.

Fill in the real distance and voltage at the `___`. Each comparison saves its numbers and some raw recordings in `measurements/`. To save what number 5 prints, add `| Tee-Object block-1.txt` to the command, with a new name each time.

## Shorter flashes, in simulation

20 bursts of each code at each length, 14 ns of wobble, nothing lost. Every block arrived.

| Nothing on or off for less than | On-off keying | Edge code | Times as fast |
|---|---|---|---|
| 10 µs, as now | 89 kbit/s | 334 kbit/s | 3.8 |
| 8 µs | 111 | 395 | 3.6 |
| 5 µs | 177 | 539 | 3.0 |
| 4 µs | 222 | 617 | 2.8 |
| 3 µs | 296 | 715 | 2.4 |
| 2 µs | 444 | 857 | 1.9 |

So a faster laser helps both, and on-off keying gains more. With a laser that takes 2 µs to switch, the numbers are the same down to 2.4 µs. At 2 µs the edge code falls back to a gentler setting and is 1.1 times as fast.

Run it yourself: `python tests/link/shorter_flashes.py` (about 5 minutes).
