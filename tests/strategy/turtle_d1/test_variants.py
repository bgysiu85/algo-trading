"""The reported books (sec 6, sec 3.3, Amendment A.4)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import minutes as M
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1 import study as ST
from strategy.turtle_d1 import variants as V
from strategy.turtle_d1.series import from_arrays
from tests.strategy.turtle_d1.synth import breakout_arrays, flat_bars, minutes, random_walk, series, set_bar


def test_short_mirrors_the_long_rule():
    a = list(flat_bars(40))
    set_bar(a, 30, 100.0, 100.5, 98.0, 98.5)
    for i in range(31, 40):
        set_bar(a, i, 98.0, 98.5, 97.0, 97.5)
    s = series(*a)
    assert E.simulate(s) == []
    t = V.long_short({"ES": s})["ES"][0]
    assert (t.side, t.entry_i, t.entry_px) == (-1, 30, 99.0)
    assert t.stop_fix == E.ceil_tick(99.0 + 2 * E.levels(s).atr[30], s.tick) > 99.0
    assert E.money(t, s, S.MARKETS["ES"].micro, "L0")["gross"] == pytest.approx((99.0 - 97.5) * 5)


@pytest.mark.parametrize("open_px,side", [(100.5, 1), (99.5, -1), (100.0, 1), (101.5, 1), (98.5, -1)])
def test_both_sides_on_one_bar(open_px, side):
    a = list(flat_bars(40))
    set_bar(a, 30, open_px, 102.0, 98.0, 100.0)
    s = series(*a)
    assert E.pick_signal(s, E.levels(s), 30, (1, -1)).side == side


def test_skip_rule_skips_the_breakout_after_a_winner():
    s = random_walk(2500, seed=12, roll_every=63)
    all_ = E.simulate(s)
    kept = V.skip_rule({"ES": all_}, {"ES": s})["ES"]
    k = S.MARKETS["ES"].micro
    won = [E.money(t, s, k, "L0")["gross"] > 0 for t in all_]
    assert any(won) and not all(won)
    assert kept == [t for i, t in enumerate(all_) if i == 0 or not won[i - 1]]
    assert len(kept) < len(all_)


# --- the 1-minute books --------------------------------------------------------

def nq_world(entry_minutes, n=40, entry=30, after=None):
    """Quiet NQ days (one minute bar each at 14:00 UTC = 10:00 NY in January), an entry day given by
    `entry_minutes`, then `after(i, date)` minute rows."""
    days = pd.bdate_range("2012-01-02", periods=n)
    rows = []
    for i, d in enumerate(days):
        ds = d.strftime("%Y-%m-%d")
        if i < entry:
            wide = 1.0 if i == 20 else 0.75
            rows.append((f"{ds} 14:00", 100, 100 + wide, 100 - wide, 100, 7))
        elif i == entry:
            rows += [(f"{ds} {t}", *bar, 7) for t, *bar in entry_minutes]
        else:
            rows += (after or _calm)(i, ds)
    df = minutes(rows)
    s = M.series_from_minutes("NQ", df)
    keys = dict(zip(M.utc_rows(df)["date"], M.utc_rows(df)["instrument_id"].astype(str)))
    return s, V.Minutes(s, df, keys)


def _calm(i, ds):
    return [(f"{ds} 14:00", 103, 104, 102.5, 103.5, 7)]


def test_low_before_the_fill_survives_when_resolved():
    s, m = nq_world([("14:00", 100, 100.5, 96, 100), ("15:00", 100, 102, 99.5, 101.5)])
    scored = E.simulate(s)[0]
    assert (scored.reason, scored.exit_i, scored.exit_px) == ("entry_day", 30, scored.stop_fix)
    assert 97.0 < scored.stop_fix < 98.5
    trades, counts = V.resolved_trades(s, m)
    assert counts["survived"] == 1 and trades[0].exit_i > 30


@pytest.mark.parametrize("mins", [
    [("14:00", 100, 102, 99.5, 101.5), ("15:00", 101, 101.5, 96, 100)],     # low after the fill
    [("14:00", 100, 102, 96, 101.5)]])                                      # same minute: worst case
def test_low_after_or_inside_the_fill_minute_stays_stopped(mins):
    s, m = nq_world(mins)
    trades, counts = V.resolved_trades(s, m)
    assert counts["confirmed_stopped"] == 1 and trades[0].reason == "entry_day"


def test_gap_fill_needs_no_resolution():
    s, m = nq_world([("14:00", 102, 103, 102, 102.5), ("15:00", 102, 102.5, 90, 92)])
    trades, counts = V.resolved_trades(s, m)
    assert counts["gap_order_known"] == 1 and trades[0].reason == "entry_day"


def _flat_day(sell, buy):
    def after(i, ds):
        return [(f"{ds} 14:00", 103, 104, 102.5, 103.5, 7), (f"{ds} 21:29", 103.5, 103.75, 103.25, sell, 7),
                (f"{ds} 23:00", buy, buy + .25, buy - .25, buy, 7)]          # 16:29 and 18:00 New York
    return after


def _entry_with_evening(sell, buy):
    return [("14:00", 100, 102, 99.5, 101.5), ("21:29", 101.5, 101.75, 101.25, sell),
            ("23:00", buy, buy + .25, buy - .25, buy)]


def test_flat_overnight_adds_two_sides_and_the_missed_move():
    s, m = nq_world(_entry_with_evening(103.5, 104.0), after=_flat_day(103.5, 104.0))
    trades = E.simulate(s)
    marks, nets, c = V.flat_overnight(trades, m, "L2")
    k = S.MARKETS["NQ"].micro
    base = E.money(trades[0], s, k, "L2")["net"]
    assert trades[0].is_open and trades[0].entry_i == 30 and trades[0].exit_i == 39
    assert c["nights"] == 10 and c["ended_at_1630"] == 0         # days 30..39, once each
    side = sum(k.cost_per_side("L2"))
    assert nets[0] == pytest.approx(base + c["nights"] * ((103.5 - 104.0) * 2 - 2 * side))
    assert marks.sum() == pytest.approx(sum(nets))


def test_entry_after_1630_is_not_flattened_that_day():
    s, m = nq_world([("14:00", 100, 100.5, 99.5, 100), ("23:00", 100, 102, 99.75, 101.5)], n=31)
    trades = E.simulate(s)
    _marks, nets, c = V.flat_overnight(trades, m, "L2")
    assert c["nights"] == 0 and nets[0] == pytest.approx(E.money(trades[0], s, S.MARKETS["NQ"].micro, "L2")["net"])


def test_flat_overnight_does_not_buy_back_below_the_stop():
    def after(i, ds):
        if i == 33:
            return [(f"{ds} 14:00", 103, 104, 102.5, 103.5, 7), (f"{ds} 21:29", 103.5, 103.75, 103.25, 103.0, 7),
                    (f"{ds} 23:00", 95.0, 95.25, 94.75, 95.0, 7)]
        return _flat_day(103.5, 103.5)(i, ds)
    s, m = nq_world(_entry_with_evening(101.5, 101.5), after=after)
    trades = E.simulate(s)
    assert trades[0].exit_i == 33                                    # the daily bar stopped it that day
    marks, nets, c = V.flat_overnight(trades[:1], m, "L2")
    assert c["ended_at_1630"] == 1 and c["nights"] == 3              # days 30, 31, 32 round trips at no move
    k = S.MARKETS["NQ"].micro
    side = sum(k.cost_per_side("L2"))
    want = (103.0 - 101.0) * 2 - 2 * side - 3 * 2 * side
    assert nets[0] == pytest.approx(want)


def test_study_runs_the_minute_books():
    s, m = nq_world([("14:00", 100, 102, 96, 101.5)], n=60, after=_flat_day(103.5, 103.5))
    df = pd.DataFrame({"open": m.o, "high": m.h, "low": m.l, "close": m.c, "volume": 1, "instrument_id": m.iid},
                      index=pd.DatetimeIndex(m.ts).tz_localize("UTC"))
    res = ST.run({"NQ": s}, minutes={"NQ": df}, v0_keys={"NQ": m.keys}, draws=5, log=lambda *_: None)
    assert res["minute"]["resolved"]["counts"]["NQ"]["confirmed_stopped"] >= 1
    assert set(res["minute"]["flat"]["levels"]) == {"L1", "L2", "L3"}
    from strategy.turtle_d1 import report as R
    text = R.render(res)
    assert "ENTRY-DAY ORDER RESOLVED" in text and "FLAT 16:30" in text
