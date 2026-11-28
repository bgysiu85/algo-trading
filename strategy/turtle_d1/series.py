#!/usr/bin/env python3
"""One market's daily series, ready for the rule: difference back-adjusted bars (signals and fills),
the offset back to the held contract's real prices, and what a roll at the open does to P&L.

THE ROLL (REGISTERED_turtle_d1.md sec 2, and Amendment A)
---------------------------------------------------------
A position open into the first session of a new contract is sold on the OLD contract and bought back on
the NEW one at that day's open, charged a full round trip. The signal series is back-adjusted with the
gap measured where TL-v0 measures it (ES / CL / GC / SI: the two closes of the roll session; NQ: the
last minute of the old contract against the first minute of the new one). So on a roll day t

    real P&L of a long  = adjusted move + roll_adj[t]
    roll_adj[t]         = gap + old_open[t] - new_open[t]

where old_open is the price the old contract is sold at. If the old contract printed no bar that day,
or the new one's bar is carried, the roll is booked at the previous close instead (roll_adj = 0,
TL-v0's way) and counted in notes["roll_at_prior_close"].
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategy.turtle_d1 import spec as S


@dataclass
class Series:
    market: str
    dates: pd.DatetimeIndex
    o: np.ndarray                  # adjusted
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    off: np.ndarray                # adjusted = raw (held contract) + off
    contract: np.ndarray           # the contract held during session t
    roll: np.ndarray               # bool: a position from t-1 is moved into contract[t] at t's open
    roll_adj: np.ndarray           # price units added to a long's adjusted move on a roll day
    old_open: np.ndarray           # raw price the old contract is sold at (NaN off roll days)
    notes: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.c)

    @property
    def tick(self) -> float:
        return S.MARKETS[self.market].micro.tick

    def raw(self, i: int, adj_px: float) -> float:
        """The held contract's real price for an adjusted price on session i."""
        return float(adj_px - self.off[i])

    def cut(self, first: str) -> "Series":
        """Drop sessions before `first` (offsets are sums of LATER gaps, so this changes nothing)."""
        keep = np.asarray(self.dates >= pd.Timestamp(first))
        if keep.all():
            return self
        k = int(np.argmax(keep))
        out = Series(self.market, self.dates[k:], self.o[k:], self.h[k:], self.l[k:], self.c[k:], self.off[k:],
                     self.contract[k:], self.roll[k:].copy(), self.roll_adj[k:].copy(), self.old_open[k:].copy(),
                     dict(self.notes))
        out.roll[0], out.roll_adj[0], out.old_open[0] = False, 0.0, np.nan
        return out


def from_arrays(market: str, dates, o, h, l, c, *, contract=None, gaps: dict | None = None,
                old_open: dict | None = None) -> Series:
    """Build a Series from RAW held-contract bars. `contract` labels each session; `gaps[t]` is
    (new - old) at the switch into session t; `old_open[t]` the price the old contract is sold at
    (default: new open - gap, i.e. the same moment on both contracts)."""
    dates = pd.DatetimeIndex(dates)
    o, h, l, c = (np.asarray(x, float) for x in (o, h, l, c))
    n = len(c)
    contract = np.array(["A"] * n if contract is None else contract, dtype=object)
    roll = np.zeros(n, bool)
    roll[1:] = contract[1:] != contract[:-1]
    gap = np.zeros(n)
    adj = np.zeros(n)
    oo = np.full(n, np.nan)
    gaps = gaps or {}
    old_open = old_open or {}
    for t in np.nonzero(roll)[0]:
        t = int(t)
        gap[t] = float(gaps.get(t, 0.0))
        oo[t] = float(old_open.get(t, o[t] - gap[t]))
        adj[t] = gap[t] + oo[t] - o[t]
    off = np.r_[np.cumsum(gap[::-1])[::-1][1:], 0.0]            # gaps of rolls AFTER t
    return Series(market, dates, o + off, h + off, l + off, c + off, off, contract, roll, adj, oo)


def from_tl_bars(market: str, mb, rows: pd.DataFrame) -> Series:
    """From the TL-v0 daily loader (TSMOM roll rule incl. Amendment C). `mb` is
    strategy.tl_v0.bars.build_bars output; `rows` the folded per-contract rows it was built from."""
    f = mb.frame.reset_index(drop=True)
    n = len(f)
    dates = pd.DatetimeIndex(f["date"])
    contract = f["contract"].to_numpy(dtype=object)
    roll = np.zeros(n, bool)
    roll[1:] = contract[1:] != contract[:-1]
    opens = rows.pivot(index="date", columns="contract", values="open")
    ro = f["ro"].to_numpy(float)
    stale = f["stale"].to_numpy(bool)
    gap_after = f["gap"].to_numpy(float)                        # gap measured at the close of the roll session
    adj = np.zeros(n)
    oo = np.full(n, np.nan)
    fallback = []
    for t in np.nonzero(roll)[0]:
        t = int(t)
        old = contract[t - 1]
        px = opens[old].get(dates[t], np.nan) if old in opens.columns else np.nan
        if np.isfinite(px) and not stale[t]:
            oo[t] = float(px)
            adj[t] = gap_after[t - 1] + float(px) - ro[t]
        else:
            fallback.append(str(dates[t].date()))
    notes = dict(mb.notes)
    notes.update(rolls_in_series=int(roll.sum()), roll_at_prior_close=len(fallback),
                 roll_at_prior_close_dates=fallback)
    s = Series(market, dates, f["open"].to_numpy(float), f["high"].to_numpy(float), f["low"].to_numpy(float),
               f["close"].to_numpy(float), f["off"].to_numpy(float), contract, roll, adj, oo, notes)
    return s.cut(S.TRAIN_FIRST)
