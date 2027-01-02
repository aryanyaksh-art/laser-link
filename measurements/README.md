# Measurements on the real laser

Each measurement is two files with the same name: `.json` has the settings and results, `.npz` has the first raw recordings. Files with `_demo` in the name are simulated and stay off GitHub.

## Fields

| Field | What |
|---|---|
| `kbps`, `air_us`, `lit_us` | Speed in kbit/s, and time in µs: of the whole burst, and with the laser on |
| `range` | 95% range for the share of blocks that arrive |
| `edge_wobble_ns` | Timing wobble in ns of both ends of every flash. Files from 2027-01-02 on |
| `gap_wobble_ns` | Timing wobble in ns of only the starts of flashes. Files from 2027-01-02 on |
| `wobble_ns` | The old name of `gap_wobble_ns` |
| `shortest_us` | Nothing was on or off for less than this, in µs. Without this field it was 10 |

Files with `_distance` in the name come from `distance.py`. Their `.npz` holds the whole recording.

## 2026-12-31_183018

- **`wobble_ns` is 0.27, and it is in ns.** It is not the 14 ns in the results. It covers only when flashes start. One Pico sent and recorded by the same clock and looked every 40 ns, so a steady start always landed on the right sample: 1,566 of 1,566 saved gaps. It means "less than this recording can show".
- **The 14 ns is the wobble of both ends**, which the edge code uses. The program printed it but did not save it. The raw recordings at 0.2 µs steps give 11 to 14 ns. Almost every start falls on the same one of the 5 looks in a 0.2 µs step, and the ends fall on two neighbouring ones. So the wobble is small, but looks 40 ns apart are too coarse to say how small. At 1.0 µs steps the looks were 80 ns apart, and give 28 ns.
- **`range` counts every block as its own try.** Blocks in a burst mostly get lost together. Counting 50 bursts, 150 of 150 blocks means above 92.9%, not 97.5%.

To check the wobble yourself: `python tests/link/real_wobble.py`.
