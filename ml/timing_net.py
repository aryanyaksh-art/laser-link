"""A small neural network that corrects flash timing.

For each flash it looks at how long the flash looked, how long the one before
looked, and the gaps on both sides. It predicts how late the flash was seen.
Training needs only a known pattern sent over the link, so a real laser and
sensor can teach it their own quirks. 4 inputs -> 16 -> 16 -> 1, 369 weights.
"""
import numpy as np


def features(rise, fall):
    """Edge times in us -> one row per flash"""
    width = np.clip((fall - rise - 10) / 0.3, -4, 4)
    before = np.concatenate(([0], width[:-1]))
    gap = np.minimum(np.diff(rise), 200)
    last = np.concatenate(([200], gap)) / 50 - 1
    following = np.concatenate((gap, [200])) / 50 - 1
    return np.column_stack((width, before, last, following))


class Net:
    def __init__(self, sizes=(4, 16, 16, 1), seed=0):
        r = np.random.default_rng(seed)
        self.p = []
        for a, b in zip(sizes, sizes[1:]):
            self.p += [r.normal(0, a ** -0.5, (a, b)), np.zeros(b)]
        self.p[-2] *= 0.1

    def forward(self, x):
        self.h = [x]
        for i in range(0, len(self.p), 2):
            x = x @ self.p[i] + self.p[i + 1]
            if i < len(self.p) - 2:
                x = np.tanh(x)
            self.h.append(x)
        return x[:, 0]

    def backward(self, g):
        g, out = g[:, None], []
        for i in range(len(self.p) - 2, -1, -2):
            if i < len(self.p) - 2:
                g = g * (1 - self.h[i // 2 + 1] ** 2)
            out[:0] = [self.h[i // 2].T @ g, g.sum(0)]
            g = g @ self.p[i].T
        return out

    def correct(self, rise, fall):
        """-> corrected flash times in us"""
        return rise - self.forward(features(rise, fall))


class Line(Net):
    """The same inputs with a straight-line fit: the simple rival."""
    def __init__(self):
        super().__init__(sizes=(4, 1))


def train(net, runs, epochs=60, seed=1):
    """runs: list of (rise, fall, sent gaps), all in us. Learns to make the gaps right."""
    r = np.random.default_rng(seed)
    data = [(features(a, b), np.diff(a) - g) for a, b, g in runs]
    m, v, t = [np.zeros_like(p) for p in net.p], [np.zeros_like(p) for p in net.p], 0
    for e in range(epochs):
        rate = 0.01 * 0.5 * (1 + np.cos(np.pi * e / epochs)) + 1e-5
        for k in r.permutation(len(data)):
            x, err = data[k]
            d = net.forward(x)
            miss = np.clip(np.diff(d) - err, -0.5, 0.5)      # a wild edge must not dominate
            g = np.zeros(len(d))
            g[1:] += miss
            g[:-1] -= miss
            t += 1
            for i, q in enumerate(net.backward(g / len(d))):
                m[i] = 0.9 * m[i] + 0.1 * q
                v[i] = 0.999 * v[i] + 0.001 * q * q
                net.p[i] -= rate * m[i] / (1 - 0.9 ** t) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)
    return net
