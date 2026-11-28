#!/usr/bin/env python3
"""G2: the count-only pre-flight (REGISTERED_turtle_d1.md sec 7.1, Amendment A). Training side only.

NO EXIT PRICE IS READ AND NO P&L IS COMPUTED HERE. This module uses engine.levels and
engine.entry_signal and nothing that walks a trade.

"One at a time" without an exit (Amendment A): after a counted trigger the next PREFLIGHT_LOCKOUT (10)
sessions of that market are not counted. It is a counting convention, not the strategy's holding time;
rolls "while in a trade" are the rolls inside those same windows. Raw trigger days are shown beside it.
"""
from __future__ import annotations

import numpy as np

from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S


def market_report(s) -> dict:
    lv = E.levels(s)
    signals = {t: g for t in range(s.n) if (g := E.entry_signal(s, lv, t)) is not None}
    counted, free_from = [], 0
    for t in sorted(signals):
        if t >= free_from:
            counted.append(t)
            free_from = t + S.PREFLIGHT_LOCKOUT + 1
    years = s.dates.year.to_numpy()
    mult = S.MARKETS[s.market].micro.mult
    per_year = {}
    for y in sorted({int(v) for v in years}):
        ct = [t for t in counted if years[t] == y]
        per_year[y] = dict(
            tradable=int(sum(1 for t in range(lv.warm, s.n) if years[t] == y)),
            trigger_days=sum(1 for t in signals if years[t] == y),
            triggers=len(ct),
            gap=sum(1 for t in ct if signals[t].fill_type == "gap"),
            level=sum(1 for t in ct if signals[t].fill_type == "level"),
            rolls_in_window=int(sum(int(s.roll[t + 1:t + 1 + S.PREFLIGHT_LOCKOUT].sum()) for t in ct)))
    stop = {}
    for y in S.STOP_DIST_YEARS:
        v = [(g.fill - g.stop_fix) * mult for t, g in signals.items() if years[t] == y]
        stop[y] = (dict(n=len(v), median=float(np.median(v)), p90=float(np.percentile(v, 90)), max=float(max(v)))
                   if v else dict(n=0, median=None, p90=None, max=None))
    return dict(market=s.market, micro=S.MARKETS[s.market].micro.name, sessions=s.n,
                warm_start=str(s.dates[lv.warm].date()) if s.n > lv.warm else None, per_year=per_year,
                stop_usd=stop, triggers=len(counted), trigger_days=len(signals),
                dates=[s.dates[t] for t in signals])


def run(series: dict) -> dict:
    markets = {m: market_report(s) for m, s in series.items()}
    days: dict = {}
    for r in markets.values():
        for d in r.pop("dates"):
            days[d] = days.get(d, 0) + 1
    calendar = set()
    for s in series.values():
        calendar |= set(s.dates[E.levels(s).warm:])
    total = sum(r["triggers"] for r in markets.values())
    return dict(markets=markets, triggers=total, trigger_days=sum(r["trigger_days"] for r in markets.values()),
                sessions=len(calendar), days_with_one=sum(1 for d in days if d in calendar),
                days_with_more=sum(1 for d, n in days.items() if n > 1 and d in calendar),
                not_read=total < S.MIN_TRIGGERS)


def parity_lines(par: dict, max_misses: int | None = None) -> list[str]:
    L = ["G1 -- ES PARITY: ES daily rebuilt from the 1-minute archive vs ES ohlcv-1d, same contract, same day",
         f"  {par['days']} days {par.get('first')} .. {par.get('last')}, tolerance 1 tick ({par['tick']})",
         f"  closes {100 * par['pct_close']:.2f}% (need >= {100 * S.PARITY_CLOSE_PCT:.0f}%)   "
         f"highs {100 * par['pct_high']:.2f}%   lows {100 * par['pct_low']:.2f}% "
         f"(need >= {100 * S.PARITY_HILO_PCT:.0f}% each)",
         f"  {'PASS' if par['passed'] else 'FAIL'}   misses {len(par['misses'])}, of which on a contract-switch day "
         f"{par['n_switch_day_misses']} (the 1-minute file has no Sunday stub for the new contract there)"]
    shown = par["misses"] if max_misses is None else par["misses"][:max_misses]
    for e in shown:
        vals = "  ".join(f"{k} {e[k + '_1m']}/{e[k + '_1d']}" for k in e["off"])
        L.append(f"    {e['date']} {e['contract']:<12} " + ("[switch day] " if e["switch_day"] else "")
                 + ("[no archive row] " if e["no_archive_row"] else "") + f"1m/1d: {vals}")
    return L


def render(rep: dict, par: dict, notes: dict) -> str:
    L: list[str] = []
    p = L.append
    p("TURTLE-D1 G2 PRE-FLIGHT -- REGISTERED_turtle_d1.md sec 7.1 (W15-0072)")
    p("TRAINING SIDE ONLY (2010-06-06 .. 2021-12-31), COUNTS ONLY: no exit price is read and no P&L is computed.")
    p("'triggers' = one at a time: a counted trigger blocks the next 10 sessions of that market (Amendment A).")
    p("Real trade counts will differ.")
    p("")
    L.extend(parity_lines(par))
    p("")
    p(f"BOOK: {rep['triggers']} triggers (raw trigger days {rep['trigger_days']}). "
      f"Stop rule: fewer than {S.MIN_TRIGGERS} -> NOT READ.")
    p("  -> " + ("NOT READ -- STOP. Back to Ben before any P&L." if rep["not_read"]
                 else f"at or above {S.MIN_TRIGGERS}: the training run may follow once Ben has read this."))
    n = max(rep["sessions"], 1)
    p(f"Concentration: of {rep['sessions']} tradable sessions, a trigger in at least one market on "
      f"{rep['days_with_one']} ({100 * rep['days_with_one'] / n:.1f}%), in more than one on "
      f"{rep['days_with_more']} ({100 * rep['days_with_more'] / n:.1f}%).")
    for m, r in rep["markets"].items():
        p(f"\n{m} ({r['micro']}): {r['sessions']} sessions, tradable from {r['warm_start']}; "
          f"{r['triggers']} triggers ({r['trigger_days']} trigger days)")
        p(f"  {'year':<6}{'tradable':>9}{'trig days':>10}{'triggers':>9}{'gap':>6}{'level':>7}{'rolls in window':>17}")
        for y, v in r["per_year"].items():
            p(f"  {y:<6}{v['tradable']:>9}{v['trigger_days']:>10}{v['triggers']:>9}{v['gap']:>6}{v['level']:>7}"
              f"{v['rolls_in_window']:>17}")
        p(f"  fixed-stop distance, $ per {r['micro']}, over trigger days:")
        for y, v in r["stop_usd"].items():
            if v["n"]:
                p(f"    {y}: median ${v['median']:,.0f}, p90 ${v['p90']:,.0f}, max ${v['max']:,.0f} ({v['n']} days)")
            else:
                p(f"    {y}: no trigger days")
        nt = notes.get(m, {})
        p(f"  data: rolls {nt.get('rolls_in_series')}, rolls booked at the prior close {nt.get('roll_at_prior_close')}, "
          f"Sunday rows folded {nt.get('sunday_rows_folded')}, dropped {nt.get('sunday_rows_dropped')}")
    return "\n".join(L) + "\n"
