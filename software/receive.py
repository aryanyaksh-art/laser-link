"""Find the flashes in a recording of the sensor's on/off output.

The Pico records the comparator many times per flash. Sliding a window the
length of one flash over the recording gives a peak where each flash starts.
That uses the whole flash, not one edge, so noise matters less.
"""
import numpy as np

FLASH_US = 10
LEVEL = 0.6         # share of the window that must be lit
NEAR = 0.05         # how far below each peak to measure its middle


def find_flashes(x, rate_mhz):
    """x: 0/1 samples. -> (start times, widths) in us"""
    n = int(round(FLASH_US * rate_mhz))
    level = (int(LEVEL * n) + 0.5) / n              # between two counts, so there are no ties
    x = np.asarray(x, np.float32)
    total = np.concatenate(([0], np.cumsum(np.concatenate((np.zeros(n), x, np.zeros(2 * n))), dtype=np.float64)))
    m = (total[n:] - total[:-n]) / n                # m[i]: share lit in the window starting at sample i - n
    up = np.flatnonzero((m[:-1] < level) & (m[1:] >= level)) + 1
    down = np.flatnonzero((m[:-1] >= level) & (m[1:] < level)) + 1
    if not len(up):
        return np.zeros(0), np.zeros(0)
    # noise can make the level wobble: join crossings closer than half a flash
    new = np.concatenate(([True], up[1:] - down[:-1] > n / 2))
    first, last = up[new], down[np.concatenate((new[1:], [True]))]
    cross = lambda i: i - 1 + (level - m[i - 1]) / (m[i] - m[i - 1])
    a, b = cross(first), cross(last)
    # Noise that both sides of the peak share cancels out near the top, so take the middle there
    middle = np.empty(len(a))
    for k, (i, j) in enumerate(zip(first, last)):
        top = m[i:j]
        high = np.flatnonzero(top >= top.max() - NEAR)
        middle[k] = i + (high[0] + high[-1]) / 2
    start = middle - n
    width = (b - a) + (2 * level - 1) * n           # a clean flash of n samples gives n
    return start / rate_mhz, width / rate_mhz
