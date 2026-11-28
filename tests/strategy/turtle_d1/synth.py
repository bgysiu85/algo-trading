"""Synthetic bars for the TURTLE-D1 tests. No archive is read."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategy.turtle_d1.series import from_arrays


def flat_bars(n=40, price=100.0):
    """Quiet bars at `price` (range +/- 0.75) with one wider bar at index 20 (+/- 1), so that from the
    warm-up to bar 40 the 20-day high is price + 1, the low price - 1, and no quiet bar reaches either."""
    o = np.full(n, price)
    h, l = o + 0.75, o - 0.75
    h[20], l[20] = price + 1.0, price - 1.0
    return o.copy(), h, l, o.copy()


def series(o, h, l, c, market="ES", start="2012-01-02", **kw):
    return from_arrays(market, pd.bdate_range(start, periods=len(c)), o, h, l, c, **kw)


def set_bar(a, i, o, h, l, c):
    a[0][i], a[1][i], a[2][i], a[3][i] = o, h, l, c


def breakout_arrays(n=60, entry=30):
    """Quiet bars around 100 (H20 = 101 at `entry`, ATR about 1.5), then a level breakout on `entry`
    and a calm drift higher that stays clear of both stops."""
    a = [x for x in flat_bars(n)]
    set_bar(a, entry, 100.0, 102.0, 99.5, 101.5)
    for i in range(entry + 1, n):
        base = 101.5 + 0.5 * (i - entry)
        set_bar(a, i, base - 0.25, base + 0.5, base - 0.75, base)
    return a


def random_walk(n=1500, seed=1, price=2000.0, step=12.0, market="ES", start="2012-01-02", roll_every=0,
                tick=0.25):
    rng = np.random.default_rng(seed)

    def q(x):
        return np.round(x / tick) * tick

    c = q(price + np.cumsum(rng.normal(0, step, n)))
    o = q(np.r_[c[0], c[:-1]] + rng.normal(0, step / 3, n))
    h = q(np.maximum(o, c) + np.abs(rng.normal(0, step / 2, n)))
    l = q(np.minimum(o, c) - np.abs(rng.normal(0, step / 2, n)))
    contract, gaps, k = [], {}, 0
    for i in range(n):
        if roll_every and i and i % roll_every == 0:
            k += 1
            gaps[i] = float(q(rng.normal(0, step / 4)))
        contract.append(f"C{k}")
    return series(o, h, l, c, market=market, start=start, contract=contract, gaps=gaps)


def minutes(rows, tz="UTC"):
    """rows: (utc timestamp string, open, high, low, close, instrument_id)."""
    idx = pd.DatetimeIndex([pd.Timestamp(r[0], tz=tz) for r in rows])
    return pd.DataFrame({"open": [r[1] for r in rows], "high": [r[2] for r in rows], "low": [r[3] for r in rows],
                         "close": [r[4] for r in rows], "volume": 10, "instrument_id": [r[5] for r in rows]},
                        index=idx)
