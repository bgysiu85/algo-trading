#!/usr/bin/env python3
"""The reported books of REGISTERED_turtle_d1.md sec 6 and sec 3.3. Reported, never scored.

The two that need finer bars (the entry-day order, flat 16:30 -> 18:00 New York) read the W16
1-minute archive for NQ and ES. ES's minutes are the volume-led contract; the daily series holds the
TSMOM-rule contract, which differs for a few sessions each quarter (Amendment A).
"""
from __future__ import annotations

from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.minutes import utc_index

ET = ZoneInfo("America/New_York")
FLAT_AT = pd.Timedelta(hours=16, minutes=30)
BACK_AT = pd.Timedelta(hours=18)
MAX_CLOSED = pd.Timedelta(days=4)          # a longer wait for the next bar: no flat trade that night


def long_short(series: dict) -> dict:
    return {m: E.simulate(s, sides=(E.LONG, E.SHORT)) for m, s in series.items()}


def skip_rule(trades: dict, series: dict) -> dict:
    """System 1: skip a breakout if the PREVIOUS breakout in that market (the book that takes every
    one, tracked on paper) was a winner before costs."""
    out = {}
    for m, tr in trades.items():
        s, k = series[m], S.MARKETS[m].micro
        out[m] = [t for i, t in enumerate(tr)
                  if i == 0 or E.money(tr[i - 1], s, k, "L0")["gross"] <= 0]
    return out


class Minutes:
    """The minute bars behind one daily series."""

    def __init__(self, s, df: pd.DataFrame, keys: dict):
        df = df.sort_index()
        self.s = s
        utc = utc_index(df)
        self.ts = utc.tz_localize(None).to_numpy().astype("datetime64[ns]")
        self.ny = utc.tz_convert(ET).tz_localize(None).to_numpy().astype("datetime64[ns]")
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.iid = df["instrument_id"].to_numpy()
        day = utc.tz_localize(None).normalize()
        pos = pd.Series(np.arange(len(df)), index=day).groupby(level=0).agg(["min", "max"])
        self.days = {d: (int(r["min"]), int(r["max"]) + 1) for d, r in pos.iterrows()}
        self.keys = keys

    def session_slice(self, i: int) -> tuple[int, int] | None:
        """[a, b) of session i's minutes, including a folded Sunday stub of the same contract."""
        d = self.s.dates[i]
        if d not in self.days:
            return None
        a, b = self.days[d]
        sun = d - pd.Timedelta(days=1)
        if sun.dayofweek == 6 and sun in self.days and self.iid[self.days[sun][0]] == self.iid[a]:
            a = self.days[sun][0]
        return a, b

    def matches(self, i: int) -> bool:
        return self.keys.get(self.s.dates[i]) == self.s.contract[i]

    def offset(self, i: int) -> float:
        """adjusted = minute price + offset. Where the minutes are another contract (ES near a roll),
        the day's two closes give the difference."""
        if self.matches(i):
            return float(self.s.off[i])
        a, b = self.days[self.s.dates[i]]
        return float(self.s.c[i] - self.c[b - 1])

    def first_at_or_through(self, i: int, price: float, up: bool, start: int | None = None) -> int | None:
        sl = self.session_slice(i)
        if sl is None:
            return None
        a, b = sl
        a = max(a, start) if start is not None else a
        off, eps = self.offset(i), self.s.tick * 1e-6
        hit = (self.h[a:b] + off >= price - eps) if up else (self.l[a:b] + off <= price + eps)
        return int(a + np.argmax(hit)) if hit.any() else None


def entry_resolver(m: Minutes, counts: dict):
    """sec 3.3: did the entry day's low come before or after the fill? Only asked when the daily bar
    touched S_fix. The entry minute itself cannot be ordered, so it counts as stopped."""
    def resolve(t: int, fill: float, stop_fix: float, fill_type: str):
        if fill_type == "gap":                      # filled at the first print: everything came after
            counts["gap_order_known"] += 1
            return True
        k = m.first_at_or_through(t, fill, up=True) if m.matches(t) else None
        if k is None:
            counts["unresolved"] += 1
            return None
        stopped = m.first_at_or_through(t, stop_fix, up=False, start=k) is not None
        counts["confirmed_stopped" if stopped else "survived"] += 1
        return stopped
    return resolve


def resolved_trades(s, minutes: Minutes) -> tuple[list, dict]:
    counts = dict(gap_order_known=0, confirmed_stopped=0, survived=0, unresolved=0)
    return E.simulate(s, resolver=entry_resolver(minutes, counts)), counts


def flat_overnight(trades: list, m: Minutes, level: str = S.SCORED, lv: E.Levels | None = None):
    """sec 6: sell at 16:30 New York, buy back at 18:00 only if the price is still above the active
    stop. An overlay on TURTLE-D1's own trades (entries unchanged). Returns (daily net $ one micro,
    net per trade, counts)."""
    s = m.s
    lv = lv or E.levels(s)
    k = S.MARKETS[s.market].micro
    side_cost = sum(k.cost_per_side(level))
    day_marks = np.zeros(s.n)
    nets = []
    counts = dict(nights=0, ended_at_1630=0, skipped_nights=0)
    eps = s.tick * 1e-6
    date_pos = {d: i for i, d in enumerate(s.dates)}
    for t in trades:
        extra = np.zeros(s.n)
        final = t
        # when the position was opened and closed, in minute positions
        k_in = m.first_at_or_through(t.entry_i, t.entry_px, up=True)
        k_out = None
        if not t.is_open:
            start = k_in if t.exit_i == t.entry_i else None
            k_out = m.first_at_or_through(t.exit_i, t.exit_px, up=False, start=start)
        for i in range(t.entry_i, t.exit_i + 1):
            sl = m.session_slice(i)
            if sl is None or (i == t.entry_i and k_in is None) or (i == t.exit_i and not t.is_open and k_out is None):
                counts["skipped_nights"] += 1
                continue
            a, b = sl
            day = np.datetime64(s.dates[i], "ns")
            same_day = np.nonzero((m.ny[a:b] >= day) & (m.ny[a:b] < day + FLAT_AT.to_timedelta64()))[0]
            if not len(same_day):
                counts["skipped_nights"] += 1
                continue
            p1 = int(a + same_day[-1])
            if i == t.entry_i and k_in > p1:
                continue                                   # entered after 16:30: nothing to flatten
            if i == t.exit_i and k_out is not None and k_out <= p1:
                continue                                   # already out before 16:30
            p2 = int(np.searchsorted(m.ny, day + BACK_AT.to_timedelta64(), side="left"))
            if p2 >= len(m.ts) or m.ts[p2] - m.ts[p1] > MAX_CLOSED.to_timedelta64() or m.iid[p2] != m.iid[p1]:
                counts["skipped_nights"] += 1
                continue
            d2 = pd.Timestamp(m.ts[p2]).normalize()
            if d2.dayofweek == 6:
                d2 = d2 + pd.Timedelta(days=1)
            j = date_pos.get(d2)
            if j is None or j > t.exit_i + 1:
                counts["skipped_nights"] += 1
                continue
            j = min(j, t.exit_i)
            off = m.offset(i)
            sell, buy = float(m.c[p1]), float(m.o[p2])
            stop = t.stop_fix if j == t.entry_i else E.active_stop(lv, j, t.side, t.stop_fix)
            gone = i == t.exit_i and k_out is not None and k_out < p2       # the stop traded while we were out
            if buy + off <= stop + eps or gone:
                final = E.Trade(t.market, t.side, t.entry_i, i, t.entry_px, sell + off, t.stop_fix,
                                "flat1630", t.fill_type, False)
                counts["ended_at_1630"] += 1
                break
            extra[i] += t.side * (sell - buy) * k.mult - 2 * side_cost
            counts["nights"] += 1
        marks = E.daily_marks([final], s, k, level) + extra
        day_marks += marks
        nets.append(float(marks.sum()))
    return day_marks, nets, counts
