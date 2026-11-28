"""Rolls, costs, daily marks, books and the account view (sec 2, sec 5, sec 12)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategy.turtle_d1 import books as B
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.report import usd
from tests.strategy.turtle_d1.synth import breakout_arrays, random_walk, series


def test_registered_cost_table():
    want = {"NQ": (0.62, 1.12, 1.62), "ES": (0.62, 1.87, 3.12), "CL": (0.77, 1.77, 2.77),
            "GC": (0.97, 1.97, 2.97), "SI": (1.37, 6.37, 11.37)}
    for m, row in want.items():
        got = tuple(round(sum(S.MARKETS[m].micro.cost_per_side(lv)), 2) for lv in ("L1", "L2", "L3"))
        assert got == row, m
        assert sum(S.MARKETS[m].micro.cost_per_side("L0")) == 0
    assert {m: S.MARKETS[m].micro.mult for m in S.ORDER} == {"NQ": 2, "ES": 5, "CL": 100, "GC": 10, "SI": 1000}
    assert {m: S.MARKETS[m].full.fee for m in S.ORDER} == {"NQ": 2.26, "ES": 2.26, "CL": 2.37, "GC": 2.52, "SI": 2.52}
    assert {m: round(S.MARKETS[m].micro.tick, 4) for m in S.ORDER} == {"NQ": .25, "ES": .25, "CL": .01,
                                                                      "GC": .1, "SI": .005}
    for m in S.MARKETS.values():
        assert m.full.tick == pytest.approx(m.micro.tick)


def test_registration_doc_matches_the_fees():
    text = (Path(__file__).resolve().parents[3] / S.REGISTRATION).read_text(encoding="utf-8")
    assert "| MGC | $0.97 | $1.00 | $0.97 | **$1.97** | $2.97 |" in text
    assert "| SIL | $1.37 | $5.00 | $1.37 | **$6.37** | $11.37 |" in text
    assert "Amendment A (PRE-RUN" in text


def _rolled(old_open=None):
    """A level entry at 101 on bar 30, one roll at the open of bar 40 (new = old + 3 at the prior
    close), position still open at the end."""
    o, h, l, c = breakout_arrays(n=50)
    o, h, l, c = o.copy(), h.copy(), l.copy(), c.copy()
    for x in (o, h, l, c):
        x[40:] += 3.0                                                  # the new contract trades 3 higher
    kw = dict(contract=["A"] * 40 + ["B"] * 10, gaps={40: 3.0})
    if old_open is not None:
        kw["old_open"] = {40: old_open}
    return series(o, h, l, c, **kw), (o, c)


def test_roll_pnl_is_the_two_held_legs_and_costs_a_round_trip():
    s, (o, c) = _rolled(old_open=104.0)
    t = E.simulate(s)[0]
    assert t.is_open and t.entry_i == 30 and t.exit_i == 49
    k = S.MARKETS["ES"].micro
    m = E.money(t, s, k, "L2")
    legs = (104.0 - 101.0) + (c[49] - o[40])                           # old: 101 -> 104; new: its open -> close
    assert m["gross"] == pytest.approx(legs * 5)
    assert m["n_rolls"] == 1
    side = 0.62 + 1.25
    assert (m["fee"] + m["slip"], m["roll_cost"]) == (pytest.approx(2 * side), pytest.approx(2 * side))
    assert m["net"] == pytest.approx(legs * 5 - 4 * side)
    assert s.raw(30, t.entry_px) == pytest.approx(101.0) and s.raw(49, t.exit_px) == pytest.approx(c[49])


def test_roll_default_books_both_contracts_at_the_same_moment():
    s, (o, c) = _rolled()
    t = E.simulate(s)[0]
    assert s.roll_adj[40] == pytest.approx(0.0)
    assert E.money(t, s, S.MARKETS["ES"].micro, "L0")["gross"] == pytest.approx(((o[40] - 3 - 101) + (c[49] - o[40])) * 5)


def test_entry_on_a_roll_day_is_not_rolled():
    o, h, l, c = breakout_arrays(n=45)
    s = series(o, h, l, c, contract=["A"] * 30 + ["B"] * 15, gaps={30: 0.0})
    t = E.simulate(s)[0]
    assert t.entry_i == 30 and E.money(t, s, S.MARKETS["ES"].micro, "L2")["n_rolls"] == 0


def test_stop_at_the_roll_open_rolls_then_exits():
    o, h, l, c = (x.copy() for x in breakout_arrays(n=45))
    o[35], h[35], l[35], c[35] = 90.0, 91.0, 89.0, 90.0
    s = series(o, h, l, c, contract=["A"] * 35 + ["B"] * 10, gaps={35: 0.0})
    t = E.simulate(s)[0]
    assert (t.exit_i, t.exit_px - s.off[35]) == (35, pytest.approx(90.0))
    assert E.money(t, s, S.MARKETS["ES"].micro, "L2")["n_rolls"] == 1


@pytest.mark.parametrize("level", S.LEVELS)
@pytest.mark.parametrize("market", ["ES", "SI"])
def test_daily_marks_sum_to_the_trade_list(level, market):
    s = random_walk(1500, seed=5, market=market, roll_every=63)
    for sides in ((1,), (1, -1)):
        trades = E.simulate(s, sides=sides)
        assert trades
        for veh in B.VEHICLES:
            k = getattr(S.MARKETS[market], veh)
            marks = E.daily_marks(trades, s, k, level)
            assert marks.sum() == pytest.approx(sum(E.money(t, s, k, level)["net"] for t in trades), abs=0.01)
            for t in trades[:15]:
                assert E.daily_marks([t], s, k, level).sum() == pytest.approx(E.money(t, s, k, level)["net"], abs=0.01)


def test_book_stats_and_samples():
    ser = {"ES": random_walk(1500, seed=5, roll_every=63), "CL": random_walk(1500, seed=6, market="CL", price=60,
                                                                             step=0.8, tick=0.01)}
    book = B.make_book("x", {m: E.simulate(s) for m, s in ser.items()}, ser)
    st = B.stats(book)
    assert st["trades"] == len(book.trades) == st["wins"] + st["losses"]
    assert st["net"] == pytest.approx(st["gross"] - st["fee"] - st["slip"] - st["roll_cost"])
    assert st["net"] == pytest.approx(book.trades["micro_L2_net"].sum())
    assert st["net"] == pytest.approx(sum(B.stats(book, markets=[m])["net"] for m in ser))
    assert sum(B.by_year(book).values()) == pytest.approx(st["net"])
    assert sum(B.halves(book)) == pytest.approx(st["net"])
    assert sum(st["reasons"].values()) == st["trades"] and st["max_dd"] >= 0
    sm = B.sample_trades(book.trades)
    assert len(sm) == 20 and sm.index[0] == 0 and list(sm.index) == sorted(set(sm.index))


def test_losing_run_counts_consecutive_losers_in_exit_order():
    d = pd.to_datetime(["2012-01-01", "2012-01-02", "2012-01-03", "2012-01-04", "2012-01-05"])
    t = pd.DataFrame({"entry_date": d, "exit_date": d, "n": [-1.0, -2.0, 5.0, -4.0, 1.0]})
    assert B.losing_run(t, "n") == (2, -4.0)


def test_account_view_sizes_in_whole_micros_and_counts_skips():
    s = series(*breakout_arrays())
    ser = {"ES": s}
    book = B.make_book("x", {"ES": E.simulate(s)}, ser)
    risk_usd = book.trades["stop_usd"].iloc[0]
    assert risk_usd == pytest.approx((101.0 - 97.75) * 5)
    a = B.account_view(book, ser, 100_000.0, 0.01)
    n = int(1000 // risk_usd)
    assert (a["taken"], a["skipped"], a["max_contracts"]) == (1, 0, n)
    assert a["ending"] == pytest.approx(100_000 + n * book.trades["micro_L2_net"].iloc[0])
    b = B.account_view(book, ser, 100.0, 0.01)
    assert (b["taken"], b["skipped"], b["ending"]) == (0, 1, 100.0)


def test_negative_dollars_in_brackets():
    assert usd(-1234.4) == "($1,234)" and usd(5) == "$5" and usd(-0.0001) == "$0" and usd(None) == "n/a"
