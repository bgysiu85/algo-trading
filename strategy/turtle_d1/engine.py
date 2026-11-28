#!/usr/bin/env python3
"""The rule (REGISTERED_turtle_d1.md sec 3), one market at a time, and its booking.

Everything used on session t comes from sessions <= t-1 (levels, ATR); the only things read from
session t itself are the open, high and low that decide whether and where an order fills.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.series import Series

LONG, SHORT = 1, -1


# ---------------------------------------------------------------------------
# levels
# ---------------------------------------------------------------------------

def ceil_tick(x, tick: float):
    return np.ceil(np.asarray(x, float) / tick - 1e-6) * tick


def floor_tick(x, tick: float):
    return np.floor(np.asarray(x, float) / tick + 1e-6) * tick


def wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = S.ATR_LEN) -> np.ndarray:
    """Pine ta.atr(n): Wilder average (weight 1/n) of true range, seeded with the mean of the first n."""
    prev = np.r_[np.nan, c[:-1]]
    tr = np.fmax(h - l, np.fmax(np.abs(h - prev), np.abs(l - prev)))      # first bar: high - low
    out = np.full(len(c), np.nan)
    if len(c) >= n:
        out[n - 1] = tr[:n].mean()
        for i in range(n, len(c)):
            out[i] = out[i - 1] + (tr[i] - out[i - 1]) / n
    return out


@dataclass
class Levels:
    long_entry: np.ndarray         # highest high of the prior N sessions, on tick
    short_entry: np.ndarray        # lowest low of the prior N sessions, on tick
    long_trail: np.ndarray         # lowest low of the prior M sessions
    short_trail: np.ndarray        # highest high of the prior M sessions
    atr: np.ndarray                # ATR as of t-1
    warm: int                      # first session a market may trade


def levels(s: Series, entry_len: int = S.ENTRY_LEN, trail_len: int = S.TRAIL_LEN) -> Levels:
    h, l = pd.Series(s.h), pd.Series(s.l)

    def prior(x: pd.Series, n: int, how: str) -> np.ndarray:
        return getattr(x.rolling(n, min_periods=n), how)().shift(1).to_numpy()

    atr = np.r_[np.nan, wilder_atr(s.h, s.l, s.c)[:-1]]
    return Levels(ceil_tick(prior(h, entry_len, "max"), s.tick), floor_tick(prior(l, entry_len, "min"), s.tick),
                  prior(l, trail_len, "min"), prior(h, trail_len, "max"), atr,
                  max(S.MIN_PRIOR_BARS, entry_len, trail_len, S.ATR_LEN + 1))


# ---------------------------------------------------------------------------
# entry side (the pre-flight reads this and nothing below it)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Signal:
    side: int
    fill: float                    # adjusted
    fill_type: str                 # "gap" (opened through the level) or "level"
    stop_fix: float                # adjusted
    level: float


def stop_for(side: int, fill: float, atr: float, tick: float) -> float:
    raw = fill - side * S.STOP_ATR * atr
    return float(floor_tick(raw, tick) if side == LONG else ceil_tick(raw, tick))


def entry_signal(s: Series, lv: Levels, t: int, side: int = LONG) -> Signal | None:
    if t < lv.warm:
        return None
    eps = s.tick * 1e-6
    level = lv.long_entry[t] if side == LONG else lv.short_entry[t]
    atr = lv.atr[t]
    if not (np.isfinite(level) and np.isfinite(atr)):
        return None
    if side == LONG:
        if not s.h[t] >= level - eps:
            return None
        gap = s.o[t] >= level - eps
    else:
        if not s.l[t] <= level + eps:
            return None
        gap = s.o[t] <= level + eps
    fill = float(s.o[t] if gap else level)
    return Signal(side, fill, "gap" if gap else "level", stop_for(side, fill, atr, s.tick), float(level))


def pick_signal(s: Series, lv: Levels, t: int, sides) -> Signal | None:
    """One position per market. With both sides triggered on one bar (long + short, reported only):
    the side whose level the bar opened through, else the level nearer the open, else long."""
    found = [g for g in (entry_signal(s, lv, t, sd) for sd in sides) if g is not None]
    if len(found) < 2:
        return found[0] if found else None
    gaps = [g for g in found if g.fill_type == "gap"]
    if gaps:
        return gaps[0]
    return min(found, key=lambda g: (abs(g.level - s.o[t]), -g.side))


# ---------------------------------------------------------------------------
# exits
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Trade:
    market: str
    side: int
    entry_i: int
    exit_i: int
    entry_px: float                # adjusted
    exit_px: float                 # adjusted
    stop_fix: float                # adjusted
    reason: str                    # entry_day / S_fix / L10 / H10 / open
    fill_type: str                 # gap / level / open
    is_open: bool = False


def active_stop(lv: Levels, d: int, side: int, stop_fix: float) -> float:
    """sec 3.3: max(S_fix, L10_d) for a long, set from sessions <= d-1."""
    return float(max(stop_fix, lv.long_trail[d]) if side == LONG else min(stop_fix, lv.short_trail[d]))


def walk(s: Series, lv: Levels, t: int, side: int, fill: float, stop_fix: float, fill_type: str,
         resolver=None) -> tuple[int, float, str, bool]:
    """(exit session, exit price, reason, still open). `resolver(t, fill, stop_fix, fill_type)` may
    settle the entry-day order from finer bars: True = stopped, False = survived, None = unknown
    (kept as the registered worst case)."""
    eps = s.tick * 1e-6
    touched = s.l[t] <= stop_fix + eps if side == LONG else s.h[t] >= stop_fix - eps
    if touched and (resolver is None or resolver(t, fill, stop_fix, fill_type) is not False):
        return t, stop_fix, "entry_day", False
    for d in range(t + 1, s.n):
        stop = active_stop(lv, d, side, stop_fix)
        if side == LONG:
            if s.o[d] <= stop + eps:
                px = float(s.o[d])
            elif s.l[d] <= stop + eps:
                px = stop
            else:
                continue
            reason = "S_fix" if stop <= stop_fix + eps else "L10"
        else:
            if s.o[d] >= stop - eps:
                px = float(s.o[d])
            elif s.h[d] >= stop - eps:
                px = stop
            else:
                continue
            reason = "S_fix" if stop >= stop_fix - eps else "H10"
        return d, px, reason, False
    return s.n - 1, float(s.c[-1]), "open", True


def simulate(s: Series, *, entry_len: int = S.ENTRY_LEN, trail_len: int = S.TRAIL_LEN, sides=(LONG,),
             resolver=None, lv: Levels | None = None) -> list[Trade]:
    """The one-position state machine. Flat again from the session AFTER an exit (sec 3.2)."""
    lv = lv or levels(s, entry_len, trail_len)
    out: list[Trade] = []
    t = lv.warm
    while t < s.n:
        g = pick_signal(s, lv, t, sides)
        if g is None:
            t += 1
            continue
        x, px, reason, is_open = walk(s, lv, t, g.side, g.fill, g.stop_fix, g.fill_type, resolver)
        out.append(Trade(s.market, g.side, t, x, g.fill, px, g.stop_fix, reason, g.fill_type, is_open))
        t = x + 1
    return out


# ---------------------------------------------------------------------------
# money
# ---------------------------------------------------------------------------

def roll_days(s: Series, e: int, x: int) -> np.ndarray:
    """Sessions at whose open a position entered on e and exited on x is moved to the next contract."""
    return np.nonzero(s.roll[e + 1:x + 1])[0] + e + 1


def money(t: Trade, s: Series, k: S.Contract, level: str) -> dict:
    """gross (held-contract legs) and costs in $, one contract. sides = 2 + 2 per roll."""
    fee, slip = k.cost_per_side(level)
    rolls = roll_days(s, t.entry_i, t.exit_i)
    move = (t.exit_px - t.entry_px) + float(s.roll_adj[rolls].sum())
    gross = t.side * move * k.mult
    out = dict(gross=float(gross), fee=2 * fee, slip=2 * slip, roll_cost=2 * len(rolls) * (fee + slip),
               n_rolls=int(len(rolls)))
    out["net"] = out["gross"] - out["fee"] - out["slip"] - out["roll_cost"]
    return out


def daily_marks(trades, s: Series, k: S.Contract, level: str) -> np.ndarray:
    """Daily net $ marked on the adjusted closes (plus the roll adjustment); costs on the session paid.
    Sums to the trade list to the cent (tested)."""
    out = np.zeros(s.n)
    fee, slip = k.cost_per_side(level)
    side_cost = fee + slip
    c = s.c
    for t in trades:
        e, x, m = t.entry_i, t.exit_i, t.side * k.mult
        if x == e:
            out[e] += m * (t.exit_px - t.entry_px)
        else:
            out[e] += m * (c[e] - t.entry_px)
            if x - e > 1:
                out[e + 1:x] += m * (c[e + 1:x] - c[e:x - 1] + s.roll_adj[e + 1:x])
            out[x] += m * (t.exit_px - c[x - 1] + s.roll_adj[x])
        out[e] -= side_cost
        out[x] -= side_cost
        out[roll_days(s, e, x)] -= 2 * side_cost
    return out
