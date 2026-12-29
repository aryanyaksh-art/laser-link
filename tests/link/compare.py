"""Compare ways of sending data on identical laser, sensor, amplifier and noise.

Every scheme uses the same 10 us flash (the laser is rated for 50 kHz). Each
sends the same random 48-byte packets with a 4-byte check. On-off keying and PPM
get a perfect clock for free; gap coding recovers its own timing.
"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.signal import butter, lfilter

FS = 20e6
SLOT = 10e-6
RESP = 0.49             # A/W at 650 nm
RF, C_IN = 10e3, 29e-12
AMBIENT = 20e-6         # room light current
LASER_TAU = 0.3e-6
LASER_JITTER = 20e-9    # rms, per flash
COUNTER = 24e-9         # Pico timing resolution
SYMS = {"ook": 1, "ppm": None, "gap": None}
PACKET_BITS = 52 * 8
Q, K4T = 1.602e-19, 1.656e-20

def noise(n, i_sig, rng):
    white = np.sqrt(2 * Q * (AMBIENT + i_sig / 2) + K4T / RF + (8.7e-9 / RF) ** 2)
    x = rng.standard_normal(n) * white * np.sqrt(FS / 2)
    v = rng.standard_normal(n + 1) * 8.7e-9 * np.sqrt(FS / 2)
    return x + np.diff(v) * FS * C_IN

B1, A1 = [1 - np.exp(-1 / (FS * LASER_TAU))], [1, -np.exp(-1 / (FS * LASER_TAU))]
B2, A2 = butter(1, 723e3, fs=FS)
B3, A3 = butter(1, 2.34e6, fs=FS)

def waveform(starts, ends, total, i_peak, rng):
    """Light pulses -> amplifier output in amps, with sub-sample edges."""
    n = int(total * FS) + 400
    d = np.zeros(n + 2)
    for t, s in ((starts, 1.0), (ends, -1.0)):
        k = t * FS
        i = k.astype(int)
        f = k - i
        np.add.at(d, i, s * (1 - f))
        np.add.at(d, i + 1, s * f)
    light = lfilter(B1, A1, np.cumsum(d)[:n]) * i_peak
    y = light + noise(n, i_peak, rng)
    return lfilter(B3, A3, lfilter(B2, A2, y))

def ook(p, bits, packets, rng):
    b = rng.integers(0, 2, packets * PACKET_BITS)
    e = np.diff(np.concatenate(([0], b, [0])))
    s, f = np.flatnonzero(e == 1) * SLOT, np.flatnonzero(e == -1) * SLOT
    y = waveform(s + 1e-6, f + 1e-6, len(b) * SLOT, RESP * p, rng)
    at = ((np.arange(len(b)) + 0.95) * SLOT * FS + 1e-6 * FS).astype(int)
    ok = ((y[at] > RESP * p / 2) == b).reshape(packets, -1).all(1)
    return ok, len(b) * SLOT, b.sum()

def ppm(p, bits, packets, rng):
    m, ns = 1 << bits, -(-PACKET_BITS // bits)
    v = rng.integers(0, m, packets * ns)
    s = (np.arange(len(v)) * m + v) * SLOT + 1e-6
    total = len(v) * m * SLOT
    ok = np.ones(len(v), bool)
    chunk = max(1, int(4e6 / (m * SLOT * FS)))
    for a in range(0, len(v), chunk):
        w = v[a:a + chunk]
        t = (np.arange(len(w)) * m + w) * SLOT + 1e-6
        y = waveform(t, t + SLOT, len(w) * m * SLOT, RESP * p, rng)
        at = ((np.arange(len(w) * m) + 0.95) * SLOT * FS + 1e-6 * FS).astype(int)
        ok[a:a + chunk] = y[at].reshape(-1, m).argmax(1) == w
    return ok.reshape(packets, ns).all(1), total, len(v)

def gap(p, bits, packets, rng, step):
    m, ns = 1 << bits, -(-PACKET_BITS // bits)
    good, total, flashes = [], 0.0, 0
    for _ in range(packets):
        v = rng.integers(0, m, ns)
        t = 5e-6 + np.concatenate(([0], np.cumsum(2 * SLOT + v * step)))
        t = t + rng.normal(0, LASER_JITTER, len(t))
        y = waveform(t, t + SLOT, t[-1] + 20e-6, RESP * p, rng)
        hi, lo = RESP * p * 0.55, RESP * p * 0.45      # comparator with hysteresis
        up = np.flatnonzero((y[:-1] < hi) & (y[1:] >= hi))
        dn = np.flatnonzero((y[:-1] >= lo) & (y[1:] < lo))
        keep, last = [], -1
        for u in up:                                   # re-arm only after falling below lo
            if last < 0 or np.searchsorted(dn, u) > np.searchsorted(dn, last):
                keep.append(u); last = u
        k = np.array(keep, int)
        total += (t[-1] - t[0]); flashes += len(t)
        if len(k) != len(t):
            good.append(False); continue
        edge = (k + (hi - y[k]) / (y[k + 1] - y[k])) / FS
        iv = np.round(np.diff(edge) / COUNTER) * COUNTER
        good.append(bool((np.round((iv - 2 * SLOT) / step) == v).all()))
    return np.array(good), total, flashes

SCHEMES = {
    "On-off keying": (ook, 1, {}),
    "4-PPM": (ppm, 2, {}),
    "16-PPM": (ppm, 4, {}),
    "64-PPM": (ppm, 6, {}),
    "Gap code 5 bit, 0.6 us": (gap, 5, {"step": 0.6e-6}),
    "Gap code 6 bit, 0.4 us": (gap, 6, {"step": 0.4e-6}),
    "Gap code 7 bit, 0.2 us": (gap, 7, {"step": 0.2e-6}),
}
POWERS_NW = [30, 45, 60, 80, 110, 150, 220, 350, 600, 1000, 2000, 4000]

def job(a):
    name, p, packets, seed = a
    f, bits, kw = SCHEMES[name]
    ok, total, on = f(p * 1e-9, bits, packets, np.random.default_rng(seed), **kw)
    return name, p, ok.mean(), 384 * len(ok) / total / 1e3, on * SLOT / len(ok)

if __name__ == "__main__":
    packets = {"64-PPM": 60}
    jobs = [(n, p, packets.get(n, 200), i) for i, (n, p) in enumerate((n, p) for n in SCHEMES for p in POWERS_NW)]
    with ProcessPoolExecutor(6) as ex:
        rows = list(ex.map(job, jobs))
    out = {}
    for n, p, ok, rate, on in rows:
        out.setdefault(n, []).append((p, ok, rate, on))
    print(f"{'scheme':24} {'kbit/s':>7} {'99% ok at':>10} {'bits per flash':>14} {'light per bit':>13}")
    for n, r in out.items():
        need = next((p for p, ok, _, _ in r if ok >= 0.99), None)
        rate, on = r[0][2], r[0][3]
        e = need * 1e-9 * on / 384 if need else float("nan")
        print(f"{n:24} {rate:7.1f} {str(need) + ' nW':>10} {384 / (on / SLOT):14.2f} {e * 1e15:10.0f} fJ")
        print("   packets ok:", " ".join(f"{p}:{ok:.2f}" for p, ok, _, _ in r))
    json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else "compare.json", "w"))
