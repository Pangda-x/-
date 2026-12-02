"""Trim the excess silence around a take, retaining its natural attack and release."""
import numpy as np


def trim(y, sr):
    hop = max(1, int(.01 * sr))
    count = len(y) // hop
    if count == 0:
        return y
    blocks = y[:count * hop].reshape(count, hop)
    db = 20 * np.log10(np.sqrt(np.mean(blocks ** 2, axis=1)) + 1e-6)
    active = np.flatnonzero(db > max(db.max() - 45, -55))
    if not len(active):
        return y
    start = max(0, active[0] * hop - int(.04 * sr))
    end = min(len(y), (active[-1] + 1) * hop + int(.08 * sr))
    return y[start:end]
