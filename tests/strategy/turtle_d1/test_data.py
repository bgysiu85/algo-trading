"""The NQ rebuild from 1-minute bars, the ES parity gate (G1) and the training cut on every loader."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategy.turtle_d1 import data as D
from strategy.turtle_d1 import minutes as M
from tests.strategy.turtle_d1.synth import minutes, series, flat_bars


def week():
    """Thu, Fri (contract 1); Sunday stub (1); Monday onward contract 2, 10 points higher."""
    return minutes([
        ("2012-03-08 14:00", 100, 101, 99, 100.5, 1), ("2012-03-08 20:00", 100.5, 103, 100, 102, 1),
        ("2012-03-09 14:00", 102, 104, 101, 103, 1), ("2012-03-09 21:00", 103, 103.5, 102, 102.5, 1),
        ("2012-03-11 22:00", 103, 106, 102.75, 105, 1), ("2012-03-11 23:59", 105, 105.25, 104.5, 105, 1),
        ("2012-03-12 00:00", 115, 116, 114, 115.5, 2), ("2012-03-12 14:00", 115.5, 118, 112, 117, 2),
        ("2012-03-13 14:00", 117, 119, 116, 118, 2),
    ])


def test_utc_days_ohlcv():
    d = M.utc_rows(week())
    assert list(d["date"].dt.strftime("%a")) == ["Thu", "Fri", "Sun", "Mon", "Tue"]
    thu = d.iloc[0]
    assert (thu["open"], thu["high"], thu["low"], thu["close"], thu["volume"]) == (100, 103, 99, 102, 20)


def test_two_contracts_in_one_utc_day_is_refused():
    df = week()
    df.iloc[1, df.columns.get_loc("instrument_id")] = 9
    with pytest.raises(M.MinutesRefused):
        M.utc_rows(df)


def test_nq_series_roll_gap_back_adjustment_and_dropped_stub():
    s = M.series_from_minutes("NQ", week())
    assert list(s.dates.strftime("%a")) == ["Thu", "Fri", "Mon", "Tue"]
    assert list(s.roll) == [False, False, True, False]
    # gap = new first open (115) - old last close (105, in the dropped Sunday stub)
    assert list(s.off) == [10.0, 10.0, 0.0, 0.0]
    assert s.c[1] == 102.5 + 10 and s.c[2] == 117
    assert s.old_open[2] == pytest.approx(105.0) and s.roll_adj[2] == pytest.approx(0.0)
    assert s.o[2] == 115 and s.notes["sunday_rows_dropped"] == 1


def test_sunday_stub_of_the_same_contract_is_folded_into_monday():
    df = week()
    df["instrument_id"] = 1
    s = M.series_from_minutes("NQ", df)
    assert s.n == 4 and not s.roll.any()
    assert (s.o[2], s.h[2], s.l[2], s.c[2]) == (103, 118, 102.75, 117)
    assert s.notes["sunday_rows_folded"] == 1


def _rows(n=200):
    d = pd.bdate_range("2012-01-02", periods=n)
    px = 1300 + np.arange(n) * 0.25
    return pd.DataFrame({"date": d, "contract": "ESH2_2012", "open": px, "high": px + 2, "low": px - 2,
                         "close": px + 0.5})


def test_parity_passes_within_one_tick():
    a = _rows()
    r = a.copy()
    r[["high", "low", "close"]] += 0.25
    p = M.parity(r, a, 0.25)
    assert p["passed"] and p["pct_close"] == 1.0 and p["misses"] == []


@pytest.mark.parametrize("column,n_bad,passes", [("close", 2, True), ("close", 3, False), ("high", 4, True),
                                                 ("high", 5, False), ("low", 5, False)])
def test_parity_thresholds(column, n_bad, passes):
    a = _rows(200)
    r = a.copy()
    r.loc[: n_bad - 1, column] += 0.5                                  # two ticks
    p = M.parity(r, a, 0.25)
    assert p["passed"] is passes and len(p["misses"]) == n_bad and p["misses"][0]["off"] == [column]


def test_parity_counts_a_missing_archive_row_and_flags_the_switch_day():
    a = _rows(50)
    r = a.copy()
    r.loc[10:, "contract"] = "ESM2_2012"
    p = M.parity(r, a, 0.25)
    assert not p["passed"] and len(p["misses"]) == 40 and p["misses"][0]["no_archive_row"]
    assert p["misses"][0]["switch_day"] and p["n_switch_day_misses"] == 1


def test_minute_loader_cuts_the_holdout_before_anything_else():
    df = minutes([("2010-06-05 12:00", 1, 1, 1, 1, 1), ("2010-06-07 12:00", 1, 1, 1, 1, 1),
                  ("2021-12-31 23:59", 1, 1, 1, 1, 1), ("2022-01-01 00:00", 9, 9, 9, 9, 1),
                  ("2022-01-03 15:00", 9, 9, 9, 9, 1), ("2025-12-01 15:00", 9, 9, 9, 9, 1)])
    got = M.load_minutes(None, "NQ", reader=lambda root_dir, root: df)
    assert list(got.index.strftime("%Y-%m-%d")) == ["2010-06-07", "2021-12-31"]
    assert (got["open"] == 1).all()


def test_a_locked_session_cannot_reach_the_study():
    s = series(*flat_bars(30), start="2021-12-20")
    with pytest.raises(D.DataRefused):
        D.check_training(s)
    D.check_training(series(*flat_bars(30)))


def test_archive_path_accepts_either_spelling(tmp_path):
    assert D.paths(str(tmp_path / "GLBX.MDP3")) == D.paths(str(tmp_path))
