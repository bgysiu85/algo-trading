#!/usr/bin/env python3
"""The scored controls (REGISTERED_turtle_d1.md sec 8) and the neighbour grid."""
from __future__ import annotations

import zlib

import numpy as np

from strategy.turtle_d1 import books as B
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S

# ---------------------------------------------------------------------------
# 8.2 buy and hold
# ---------------------------------------------------------------------------

def hold_trade(s) -> E.Trade:
    """One micro long from the first training session's open to the last close, rolled per sec 2."""
    return E.Trade(s.market, E.LONG, 0, s.n - 1, float(s.o[0]), float(s.c[-1]), np.nan, "open", "open", True)


def buy_and_hold(series: dict) -> B.Book:
    return B.make_book("B&H", {m: [hold_trade(s)] for m, s in series.items()}, series)


def exposure_share(trades: list, s) -> float:
    """Share of the market's training sessions on which TURTLE-D1 held a position."""
    return sum(t.exit_i - t.entry_i + 1 for t in trades) / s.n if s.n else 0.0


# ---------------------------------------------------------------------------
# 8.1 C-RL random long entries
# ---------------------------------------------------------------------------

def rng_for(d: int):
    return np.random.default_rng([zlib.crc32(str(d).encode()), zlib.crc32(b"TURTLE-D1")])


def random_outcomes(s, level: str = S.SCORED, lv: E.Levels | None = None) -> tuple[np.ndarray, np.ndarray]:
    """For every session a long at the OPEN could be taken: (exit session, net $ one micro). A random
    entry's outcome depends only on its day, so each is walked once. exit = -1 where not eligible."""
    lv = lv or E.levels(s)
    exits = np.full(s.n, -1, int)
    net = np.zeros(s.n)
    k = S.MARKETS[s.market].micro
    for t in range(lv.warm, s.n):
        if not np.isfinite(lv.atr[t]):
            continue
        fill = float(s.o[t])
        stop = E.stop_for(E.LONG, fill, lv.atr[t], s.tick)
        x, px, reason, is_open = E.walk(s, lv, t, E.LONG, fill, stop, "open")
        tr = E.Trade(s.market, E.LONG, t, x, fill, px, stop, reason, "open", is_open)
        exits[t] = x
        net[t] = E.money(tr, s, k, level)["net"]
    return exits, net


def draw_market(rng, years: np.ndarray, exits: np.ndarray, counts: dict) -> list[int]:
    """Entry sessions of one draw on one market: per year (in order), `counts[year]` entries, each on a
    session on which the draw's own book is flat. With m entries still to place, m distinct flat
    sessions of the year are drawn uniformly and the EARLIEST is taken; the rest are drawn again from
    what is flat after that trade's exit. Returns fewer entries only if the year runs out."""
    picked: list[int] = []
    last_exit = -1
    for year in sorted(counts):
        in_year = np.nonzero((years == year) & (exits >= 0))[0]
        left = counts[year]
        while left > 0:
            flat = in_year[in_year > last_exit]
            if not len(flat):
                break
            m = min(left, len(flat))
            t = int(rng.choice(flat, size=m, replace=False).min())
            picked.append(t)
            last_exit = int(exits[t])
            left -= 1
    return picked


def real_counts(rows, market: str) -> dict:
    if not len(rows):
        return {}
    t = rows[rows["market"] == market]
    return {int(y): int(v) for y, v in t["entry_date"].dt.year.value_counts().items()}


def random_long(series: dict, real_rows, draws: int = S.N_DRAWS, level: str = S.SCORED, progress=None) -> dict:
    tables = {m: random_outcomes(s, level) for m, s in series.items()}
    counts = {m: real_counts(real_rows, m) for m in series}
    years = {m: s.dates.year.to_numpy() for m, s in series.items()}
    wanted = sum(sum(c.values()) for c in counts.values())
    totals = np.zeros(draws)
    placed = np.zeros(draws)
    for d in range(draws):
        rng = rng_for(d)
        for m in series:                                   # fixed market order: one generator per draw
            exits, net = tables[m]
            e = draw_market(rng, years[m], exits, counts[m])
            totals[d] += float(net[e].sum()) if e else 0.0
            placed[d] += len(e)
        if progress and (d + 1) % 100 == 0:
            progress(d + 1)
    return dict(draws=draws, level=level, p5=float(np.percentile(totals, 5)), p50=float(np.percentile(totals, 50)),
                p95=float(np.percentile(totals, 95)), mean=float(totals.mean()), entries_wanted=int(wanted),
                entries_placed_mean=float(placed.mean()), totals=totals)


# ---------------------------------------------------------------------------
# 8.3 the nine-cell grid
# ---------------------------------------------------------------------------

def grid(series: dict, level: str = S.SCORED) -> list[dict]:
    out = []
    for entry in S.GRID_ENTRY:
        for trail in S.GRID_TRAIL:
            net, n = 0.0, 0
            for s in series.values():
                trades = E.simulate(s, entry_len=entry, trail_len=trail)
                k = S.MARKETS[s.market].micro
                net += sum(E.money(t, s, k, level)["net"] for t in trades)
                n += len(trades)
            out.append(dict(entry=entry, trail=trail, net=float(net), trades=n,
                            registered=(entry, trail) == (S.ENTRY_LEN, S.TRAIL_LEN)))
    return out
