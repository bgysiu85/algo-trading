"""G4: the look-ahead guards of REGISTERED_turtle_d1.md sec 7.2. Each is a perturbation test: changing
the bar a value must not see leaves it unchanged, and changing the bar before it does not. A one-bar
shift in the code breaks them."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategy.tl_v0 import bars as TLB
from strategy.tsmom.registry import CORE
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.series import from_tl_bars
from tests.strategy.turtle_d1.synth import breakout_arrays, flat_bars, random_walk, series, set_bar

FIXED = 97.75          # breakout_arrays: floor_tick(101 - 2 x ATR20 as of bar 29)


def _bump(s, i, d):
    o, h, l, c = (x.copy() for x in (s.o, s.h, s.l, s.c))
    h[i] += d
    l[i] -= d
    o[i] += d / 4
    c[i] -= d / 4
    return series(o, h, l, c)


@pytest.mark.parametrize("t", [25, 60, 141])
def test_levels_on_day_t_use_only_earlier_bars(t):
    s = random_walk(200, seed=4)
    base = E.levels(s)
    assert base.long_entry[t] == s.h[t - 20:t].max()
    assert base.short_entry[t] == s.l[t - 20:t].min()
    assert base.long_trail[t] == s.l[t - 10:t].min()
    assert base.short_trail[t] == s.h[t - 10:t].max()
    today = E.levels(_bump(s, t, 500.0))
    for k in ("long_entry", "short_entry", "long_trail", "short_trail", "atr"):
        assert getattr(today, k)[t] == getattr(base, k)[t], k
    yesterday = E.levels(_bump(s, t - 1, 500.0))
    for k in ("long_entry", "short_entry", "long_trail", "short_trail", "atr"):
        assert getattr(yesterday, k)[t] != getattr(base, k)[t], k


def test_oldest_bar_of_each_window_counts_and_the_one_before_does_not():
    s = random_walk(200, seed=4)
    t = 100
    base = E.levels(s)
    assert E.levels(_bump(s, t - 20, 5000.0)).long_entry[t] != base.long_entry[t]
    assert E.levels(_bump(s, t - 21, 5000.0)).long_entry[t] == base.long_entry[t]
    assert E.levels(_bump(s, t - 10, 5000.0)).long_trail[t] != base.long_trail[t]
    assert E.levels(_bump(s, t - 11, 5000.0)).long_trail[t] == base.long_trail[t]


def test_atr_is_wilder_seeded_with_the_mean():
    s = random_walk(80, seed=8)
    prev = np.r_[s.c[0], s.c[:-1]]
    tr = np.maximum(s.h - s.l, np.maximum(abs(s.h - prev), abs(s.l - prev)))
    tr[0] = s.h[0] - s.l[0]
    want = tr[:20].mean()
    assert E.wilder_atr(s.h, s.l, s.c)[19] == pytest.approx(want)
    want = (want * 19 + tr[20]) / 20
    assert E.wilder_atr(s.h, s.l, s.c)[20] == pytest.approx(want)
    assert E.levels(s).atr[21] == pytest.approx(want)                 # as of t-1


def test_warm_up_needs_21_prior_bars():
    a = list(flat_bars(40))
    a[1][20] = 200.0                                                  # would trigger on bar 20
    s = series(*a)
    assert E.levels(s).warm == 21
    assert all(t.entry_i >= 21 for t in E.simulate(s))
    assert E.entry_signal(s, E.levels(s), 20) is None


def test_fixed_stop_uses_atr_of_the_day_before_and_never_moves():
    a = breakout_arrays()
    s = series(*a)
    t = E.simulate(s)[0]
    lv = E.levels(s)
    assert (t.entry_i, t.entry_px, t.fill_type) == (30, 101.0, "level")
    assert t.stop_fix == FIXED == E.floor_tick(101.0 - 2 * lv.atr[30], s.tick)
    wild = [x.copy() for x in a]
    set_bar(wild, 30, 100.0, 140.0, 99.5, 101.5)                      # a huge entry-day range
    assert E.simulate(series(*wild))[0].stop_fix == FIXED
    later = [x.copy() for x in a]
    later[1][35] += 80.0                                              # and a later one
    assert E.simulate(series(*later))[0].stop_fix == FIXED


def test_stop_on_day_d_is_set_from_earlier_bars():
    a = breakout_arrays(n=70)
    s = series(*a)
    lv = E.levels(s)
    d = 50
    stop = E.active_stop(lv, d, 1, FIXED)
    assert stop == s.l[d - 10:d].min()
    deep = [x.copy() for x in a]
    deep[2][d] = stop - 3.0                                           # day d trades through it
    tr = E.simulate(series(*deep))[0]
    assert (tr.exit_i, tr.exit_px, tr.reason) == (d, stop, "L10")     # filled at the level set BEFORE d


def test_stop_never_sits_below_the_fixed_stop():
    s = series(*breakout_arrays())
    lv = E.levels(s)
    assert s.l[31 - 10:31].min() == 99.25
    assert E.active_stop(lv, 31, 1, 99.75) == 99.75                   # L10 below S_fix: S_fix
    assert E.active_stop(lv, 31, 1, FIXED) == 99.25                   # L10 above: L10


# --- gap rules -------------------------------------------------------------------

def test_open_above_the_20_day_high_fills_at_the_open():
    a = breakout_arrays()
    set_bar(a, 30, 103.0, 104.0, 102.5, 103.5)
    t = E.simulate(series(*a))[0]
    assert (t.entry_px, t.fill_type) == (103.0, "gap")
    s = series(*a)
    assert t.stop_fix == E.floor_tick(103.0 - 2 * E.levels(s).atr[30], s.tick)


def test_touching_the_20_day_high_exactly_triggers():
    a = list(flat_bars(40))
    set_bar(a, 30, 100.0, 101.0, 99.5, 100.5)
    g = E.entry_signal(series(*a), E.levels(series(*a)), 30)
    assert g is not None and g.fill == 101.0
    a[1][30] = 100.75
    assert E.entry_signal(series(*a), E.levels(series(*a)), 30) is None


def test_open_below_the_stop_fills_at_the_open():
    a = breakout_arrays()
    set_bar(a, 31, 94.0, 95.0, 93.0, 94.5)
    t = E.simulate(series(*a))[0]
    assert (t.exit_i, t.exit_px, t.reason) == (31, 94.0, "L10")


def test_entry_day_low_through_the_fixed_stop_is_the_worst_case():
    a = breakout_arrays()
    set_bar(a, 30, 100.0, 102.0, 96.0, 101.5)                         # low through the stop on the entry day
    t = E.simulate(series(*a))[0]
    assert (t.entry_i, t.exit_i, t.exit_px, t.reason) == (30, 30, FIXED, "entry_day")


def test_only_the_fixed_stop_applies_on_the_entry_day():
    a = breakout_arrays()
    set_bar(a, 30, 100.0, 102.0, 98.25, 101.5)                        # below L10 (99.25), above S_fix
    assert E.simulate(series(*a))[0].exit_i > 30


def test_re_entry_only_from_the_day_after_an_exit():
    s = random_walk(1500, seed=11)
    trades = E.simulate(s)
    assert len(trades) > 10
    for p, n in zip(trades, trades[1:]):
        assert n.entry_i > p.exit_i
    lv = E.levels(s)
    for p, n in zip(trades, trades[1:]):                              # and the first trigger after it is taken
        assert all(E.entry_signal(s, lv, t) is None for t in range(p.exit_i + 1, n.entry_i))


# --- back-adjustment: a later roll changes no earlier trade ----------------------

def _contract_rows(expiries, days):
    rng = np.random.default_rng(2)
    base = np.round((2000 + np.cumsum(rng.normal(0, 10, len(days)))) * 4) / 4
    spread = np.round(np.abs(rng.normal(0, 4, len(days))) * 4) / 4 + 0.25
    rows = []
    for k, sym in enumerate(expiries):
        c = base + 7.5 * k
        for d, px, w in zip(days, c, spread):
            rows.append(dict(date=d, contract=sym, open=px - 1.0, high=px + w + 2, low=px - w - 2, close=px,
                             volume=1000.0))
    return pd.DataFrame(rows)


def _tl_series(expiries: dict, days):
    contracts = pd.DataFrame([dict(symbol=k, expiration=v, year=pd.Timestamp(v).year,
                                   month=pd.Timestamp(v).month) for k, v in expiries.items()])
    rows = _contract_rows(list(expiries), days)
    mb = TLB.build_bars(rows, contracts, CORE["ES"], "ES")
    return from_tl_bars("ES", mb, rows)


def test_a_later_roll_does_not_change_earlier_trades():
    days = pd.bdate_range("2012-01-02", "2012-12-31")
    one = _tl_series({"A": "2012-06-15", "B": "2014-03-21"}, days)
    two = _tl_series({"A": "2012-06-15", "B": "2012-11-16", "C": "2014-03-21"}, days)
    assert int(one.roll.sum()) == 1 and int(two.roll.sum()) == 2
    cut = int(np.nonzero(two.roll)[0][1])
    shift = two.off[0] - one.off[0]
    assert shift != 0                                                 # adjusted levels do move...
    a = [t for t in E.simulate(one) if t.exit_i < cut]
    b = [t for t in E.simulate(two) if t.exit_i < cut]
    assert a and len(a) == len(b)
    k = S.MARKETS["ES"].micro
    for x, y in zip(a, b):                                            # ...real prices and money do not
        assert (x.entry_i, x.exit_i, x.reason, x.fill_type) == (y.entry_i, y.exit_i, y.reason, y.fill_type)
        assert one.raw(x.entry_i, x.entry_px) == pytest.approx(two.raw(y.entry_i, y.entry_px))
        assert one.raw(x.exit_i, x.exit_px) == pytest.approx(two.raw(y.exit_i, y.exit_px))
        assert one.raw(x.entry_i, x.stop_fix) == pytest.approx(two.raw(y.entry_i, y.stop_fix))
        assert E.money(x, one, k, "L2")["net"] == pytest.approx(E.money(y, two, k, "L2")["net"])


def test_a_roll_gap_cannot_make_a_breakout():
    days = pd.bdate_range("2012-01-02", "2012-06-29")
    s = _tl_series({"A": "2012-04-20", "B": "2014-03-21"}, days)
    r = int(np.nonzero(s.roll)[0][0])
    raw_close = s.c - s.off
    assert raw_close[r] - raw_close[r - 1] == pytest.approx((s.c[r] - s.c[r - 1]) + 7.5)
