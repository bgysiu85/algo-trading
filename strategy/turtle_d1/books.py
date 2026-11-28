#!/usr/bin/env python3
"""Trade lists and daily marks assembled into books, and the sec 12 measures read off them."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from strategy.tl_v0.report import max_drawdown
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S

VEHICLES = ("micro", "full")


def trade_rows(trades: list, s) -> list[dict]:
    """One row per trade: real (held-contract) prices and the money at every cost level, per ONE
    micro and ONE full contract."""
    mk = S.MARKETS[s.market]
    rows = []
    for t in trades:
        r = dict(market=s.market, side=t.side, entry_date=s.dates[t.entry_i], exit_date=s.dates[t.exit_i],
                 entry_i=t.entry_i, exit_i=t.exit_i, days_held=t.exit_i - t.entry_i,
                 contract=str(s.contract[t.entry_i]), exit_contract=str(s.contract[t.exit_i]),
                 entry_px=s.raw(t.entry_i, t.entry_px), exit_px=s.raw(t.exit_i, t.exit_px),
                 stop_fix_px=s.raw(t.entry_i, t.stop_fix) if np.isfinite(t.stop_fix) else np.nan,
                 stop_usd=abs(t.entry_px - t.stop_fix) * mk.micro.mult,
                 fill_type=t.fill_type, reason=t.reason, open=t.is_open)
        for veh in VEHICLES:
            k = getattr(mk, veh)
            for lv in S.LEVELS:
                m = E.money(t, s, k, lv)
                for key in ("gross", "fee", "slip", "roll_cost", "net"):
                    r[f"{veh}_{lv}_{key}"] = m[key]
                r["n_rolls"] = m["n_rolls"]
        rows.append(r)
    return rows


@dataclass
class Book:
    name: str
    trades: pd.DataFrame
    daily: dict                    # (vehicle, level) -> DataFrame(date x market)

    def series(self, level: str = S.SCORED, vehicle: str = "micro", markets=None) -> pd.Series:
        d = self.daily[(vehicle, level)]
        if markets is not None:
            d = d[[m for m in d.columns if m in markets]]
        return d.sum(axis=1)

    def net(self, level: str = S.SCORED, vehicle: str = "micro", markets=None) -> float:
        return float(self.series(level, vehicle, markets).sum())

    def rows(self, markets=None) -> pd.DataFrame:
        if markets is None or not len(self.trades):
            return self.trades
        return self.trades[self.trades["market"].isin(markets)]


def calendar_of(series: dict) -> pd.DatetimeIndex:
    cal = pd.DatetimeIndex([])
    for s in series.values():
        cal = cal.union(s.dates)
    return cal


def make_book(name: str, trades: dict, series: dict) -> Book:
    """`trades`: market -> list of engine.Trade, for the markets in `trades`."""
    cal = calendar_of(series)
    rows = []
    for m, tr in trades.items():
        rows.extend(trade_rows(tr, series[m]))
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values(["entry_date", "market"]).reset_index(drop=True)
    daily = {}
    for veh in VEHICLES:
        for lv in S.LEVELS:
            cols = {m: pd.Series(E.daily_marks(tr, series[m], getattr(S.MARKETS[m], veh), lv),
                                 index=series[m].dates) for m, tr in trades.items()}
            daily[(veh, lv)] = pd.DataFrame(cols).reindex(cal).fillna(0.0)
    return Book(name, df, daily)


def ratio(net: float, dd: float) -> float:
    if dd > 0:
        return float(net / dd)
    return float("inf") if net > 0 else 0.0


def losing_run(t: pd.DataFrame, col: str) -> tuple[int, float]:
    """The longest run of consecutive non-winning trades in exit order, and the worst $ of any run."""
    worst_n, worst_usd, n, usd = 0, 0.0, 0, 0.0
    for v in t.sort_values(["exit_date", "entry_date"])[col]:
        if v > 0:
            n, usd = 0, 0.0
            continue
        n, usd = n + 1, usd + v
        worst_n, worst_usd = max(worst_n, n), min(worst_usd, usd)
    return worst_n, float(worst_usd)


def stats(book: Book, level: str = S.SCORED, vehicle: str = "micro", markets=None) -> dict:
    t = book.rows(markets)
    d = book.series(level, vehicle, markets)
    net_total = float(d.sum())
    dd = max_drawdown(d.to_numpy())
    monthly = d.groupby(d.index.to_period("M")).sum()
    out = dict(trades=int(len(t)), net=net_total, max_dd=dd, net_over_dd=ratio(net_total, dd),
               worst_month=float(monthly.min()) if len(monthly) else 0.0,
               worst_month_label=str(monthly.idxmin()) if len(monthly) else "")
    p = f"{vehicle}_{level}_"
    if not len(t):
        out.update(closed=0, open=0, wins=0, losses=0, win_rate=None, gross=0.0, fee=0.0, slip=0.0, roll_cost=0.0,
                   avg_win=None, avg_loss=None, largest_win=None, largest_loss=None, losing_run=0,
                   losing_run_usd=0.0, avg_days=None, profit_factor=None, reasons={}, rolls=0, open_net=0.0)
        return out
    net = t[p + "net"]
    wins, losses = net[net > 0], net[net <= 0]
    run_n, run_usd = losing_run(t, p + "net")
    closed = t[~t["open"]]
    cn = closed[p + "net"]
    lost = -float(cn[cn <= 0].sum())
    out.update(closed=int(len(closed)), open=int(t["open"].sum()), wins=int(len(wins)), losses=int(len(losses)),
               win_rate=float(len(wins) / len(t)), gross=float(t[p + "gross"].sum()), fee=float(t[p + "fee"].sum()),
               slip=float(t[p + "slip"].sum()), roll_cost=float(t[p + "roll_cost"].sum()),
               avg_win=float(wins.mean()) if len(wins) else None,
               avg_loss=float(losses.mean()) if len(losses) else None,
               largest_win=float(wins.max()) if len(wins) else None,
               largest_loss=float(losses.min()) if len(losses) else None,
               losing_run=run_n, losing_run_usd=run_usd, avg_days=float(t["days_held"].mean()),
               profit_factor=(float(cn[cn > 0].sum()) / lost) if lost > 0 else None,
               reasons={str(k): int(v) for k, v in t["reason"].value_counts().items()},
               rolls=int(t["n_rolls"].sum()), open_net=float(t.loc[t["open"], p + "net"].sum()))
    return out


def by_year(book: Book, level: str = S.SCORED, markets=None) -> dict:
    d = book.series(level, "micro", markets)
    return {int(y): float(v) for y, v in d.groupby(d.index.year).sum().items()}


def halves(book: Book, level: str = S.SCORED, markets=None) -> tuple[float, float]:
    d = book.series(level, "micro", markets)
    cut = pd.Timestamp(S.SECOND_HALF_FROM)
    return float(d[d.index < cut].sum()), float(d[d.index >= cut].sum())


def sample_trades(t: pd.DataFrame, k: int = 20) -> pd.DataFrame:
    """Every 1/k-th trade of the book in entry order (sec 12): not chosen, not ranked."""
    if len(t) <= k:
        return t
    return t.iloc[[int(i * len(t) / k) for i in range(k)]]


# ---------------------------------------------------------------------------
# account view (sec 12, reported only)
# ---------------------------------------------------------------------------

def account_view(book: Book, series: dict, start: float, risk: float, level: str = S.SCORED) -> dict:
    """Whole micros sized at `risk` x the high-water mark (as of the prior session) on the S_fix
    distance; zero contracts = skipped. The trade list is the one-micro book's: skipping a trade does
    not create another."""
    cal = book.daily[("micro", level)].index
    pnl = np.zeros(len(cal))
    t = book.trades
    entries: dict = {}
    for row in (t.itertuples(index=False) if len(t) else ()):
        entries.setdefault(row.entry_date, []).append(row)
    pos = {m: cal.get_indexer(s.dates) for m, s in series.items()}
    equity, peak, max_dd, taken, skipped = start, start, 0.0, 0, 0
    sizes = []
    for i, day in enumerate(cal):
        for row in entries.get(day, ()):
            n = int(np.floor(risk * peak / row.stop_usd + 1e-12)) if row.stop_usd > 0 else 0
            if n < 1:
                skipped += 1
                continue
            taken += 1
            sizes.append(n)
            s = series[row.market]
            tr = E.Trade(row.market, row.side, row.entry_i, row.exit_i, row.entry_px + s.off[row.entry_i],
                         row.exit_px + s.off[row.exit_i], np.nan, row.reason, row.fill_type, row.open)
            marks = E.daily_marks([tr], s, S.MARKETS[row.market].micro, level)
            pnl[pos[row.market]] += n * marks
        equity += pnl[i]
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)
    return dict(start=start, risk=risk, ending=float(equity), max_dd_pct=float(max_dd), taken=taken,
                skipped=skipped, max_contracts=max(sizes) if sizes else 0)
