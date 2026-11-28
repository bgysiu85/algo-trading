"""Controls, grid, criteria, pre-flight (no P&L), holdout refusals, runner and report."""
from __future__ import annotations

import json
import zlib

import numpy as np
import pandas as pd
import pytest

from strategy.futbt import holdout as FH
from strategy.turtle_d1 import books as B
from strategy.turtle_d1 import controls as C
from strategy.turtle_d1 import data as D
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import holdout as HO
from strategy.turtle_d1 import preflight as PF
from strategy.turtle_d1 import report as R
from strategy.turtle_d1 import run as RUN
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1 import study as ST
from tests.strategy.turtle_d1.synth import random_walk

PARITY_OK = dict(passed=True, days=100, first="a", last="b", tick=0.25, pct_close=1.0, pct_high=1.0, pct_low=1.0,
                 misses=[], n_switch_day_misses=0)


def five(n=3000):
    cfg = {"NQ": (3000, 25, .25), "ES": (2000, 12, .25), "CL": (200, 1.0, .01), "GC": (1500, 8, .1),
           "SI": (40, .3, .005)}
    return {m: random_walk(n, seed=i + 1, market=m, price=p, step=st, tick=tk, roll_every=63,
                           start="2010-07-01") for i, (m, (p, st, tk)) in enumerate(cfg.items())}


@pytest.fixture(scope="module")
def ser():
    return five()


@pytest.fixture(scope="module")
def result(ser):
    return ST.run(ser, draws=40, log=lambda *_: None)


# --- B&H ---------------------------------------------------------------------

def test_buy_and_hold_is_one_micro_all_the_way(ser):
    s = ser["ES"]
    t = C.hold_trade(s)
    m = E.money(t, s, S.MARKETS["ES"].micro, "L2")
    rolls = int(s.roll[1:].sum())
    assert m["n_rolls"] == rolls > 10
    assert m["gross"] == pytest.approx((s.c[-1] - s.o[0] + s.roll_adj[1:].sum()) * 5)
    assert m["net"] == pytest.approx(m["gross"] - (2 + 2 * rolls) * 1.87)


def test_exposure_share(ser):
    s = ser["ES"]
    tr = E.simulate(s)
    held = np.zeros(s.n, bool)
    for t in tr:
        held[t.entry_i:t.exit_i + 1] = True
    assert C.exposure_share(tr, s) == pytest.approx(held.mean())


# --- C-RL --------------------------------------------------------------------

def test_crl_seed_is_the_registered_one():
    want = np.random.default_rng([zlib.crc32(b"7"), zlib.crc32(b"TURTLE-D1")]).integers(0, 10**9, 5)
    assert (C.rng_for(7).integers(0, 10**9, 5) == want).all()


def test_crl_draw_keeps_counts_per_year_and_is_flat_in_its_own_book(ser):
    s = ser["ES"]
    exits, net = C.random_outcomes(s)
    book = B.make_book("x", {"ES": E.simulate(s)}, {"ES": s})
    counts = C.real_counts(book.trades, "ES")
    years = s.dates.year.to_numpy()
    for d in range(25):
        picked = C.draw_market(C.rng_for(d), years, exits, counts)
        assert picked == sorted(picked)
        for a, b in zip(picked, picked[1:]):
            assert b > exits[a]
        got = pd.Series(years[picked]).value_counts().to_dict()
        assert all(got.get(y, 0) <= n for y, n in counts.items())
        assert len(picked) >= 0.9 * sum(counts.values())
        assert min(picked) >= E.levels(s).warm


def test_crl_random_trade_enters_at_the_open_with_the_same_exits(ser):
    s = ser["ES"]
    lv = E.levels(s)
    exits, net = C.random_outcomes(s)
    for t in (50, 500, 1234):
        stop = E.floor_tick(s.o[t] - 2 * lv.atr[t], s.tick)
        x, px, reason, op = E.walk(s, lv, t, 1, float(s.o[t]), float(stop), "open")
        tr = E.Trade("ES", 1, t, x, float(s.o[t]), px, float(stop), reason, "open", op)
        assert exits[t] == x and net[t] == pytest.approx(E.money(tr, s, S.MARKETS["ES"].micro, "L2")["net"])
    assert (exits[:lv.warm] == -1).all()


def test_crl_is_reproducible(ser):
    book = B.make_book("x", {m: E.simulate(s) for m, s in ser.items()}, ser)
    a = C.random_long(ser, book.trades, draws=20)
    b = C.random_long(ser, book.trades, draws=20)
    assert (a["totals"] == b["totals"]).all() and a["p5"] <= a["p50"] <= a["p95"]
    assert a["entries_wanted"] == len(book.trades)


# --- grid and criteria --------------------------------------------------------

def test_grid_is_nine_cells_and_the_centre_is_the_scored_book(result):
    g = result["grid"]
    assert sorted({(c["entry"], c["trail"]) for c in g}) == [(e, t) for e in (15, 20, 25) for t in (7, 10, 13)]
    assert result["grid_centre_diff"] == pytest.approx(0.0, abs=0.01)
    assert len({c["net"] for c in g}) > 1


GOOD = dict(net=1000.0, h1=500.0, h2=500.0, best_year=300.0, best_market=500.0, boot_share=0.97, crl_p95=900.0,
            ratio=3.0, bh_ratio=2.0, net_l3=800.0, grid_positive=6, closed=150)


def test_all_ten_pass():
    rows, verdict = ST.criteria(GOOD)
    assert verdict == "PASS" and [r["n"] for r in rows] == list(range(1, 11)) and all(r["passed"] for r in rows)


@pytest.mark.parametrize("change,n", [
    (dict(net=-1.0), 1), (dict(h2=0.0), 2), (dict(best_year=1000.0), 3), (dict(best_year=501.0), 4),
    (dict(best_market=601.0), 4), (dict(boot_share=0.949), 5), (dict(crl_p95=1000.0), 6), (dict(ratio=2.0), 7),
    (dict(net_l3=0.0), 8), (dict(grid_positive=5), 9)])
def test_each_criterion_can_fail(change, n):
    rows, verdict = ST.criteria({**GOOD, **change})
    assert verdict == "FAIL" and not next(r for r in rows if r["n"] == n)["passed"]


def test_too_few_closed_trades_is_not_read():
    assert ST.criteria({**GOOD, "closed": 149})[1] == "NOT READ"


# --- pre-flight ----------------------------------------------------------------

def test_preflight_never_walks_a_trade_or_books_money(ser, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the pre-flight must not read an exit or compute P&L")
    for name in ("walk", "simulate", "money", "daily_marks", "active_stop"):
        monkeypatch.setattr(E, name, boom)
    rep = PF.run(ser)
    text = PF.render(rep, PARITY_OK, {m: s.notes for m, s in ser.items()})
    assert rep["triggers"] >= S.MIN_TRIGGERS and "COUNTS ONLY" in text
    for word in ("NET", "net $", "gross", "win rate", "drawdown"):
        assert word not in text, word


def test_preflight_trigger_counts_ignore_everything_that_only_moves_exits():
    a, b = five(800), five(800)
    for s in b.values():
        s.l[:] = s.l - 500.0                                   # every trade now stops out on its entry day
    ra, rb = PF.run(a), PF.run(b)
    assert [r["triggers"] for r in ra["markets"].values()] == [r["triggers"] for r in rb["markets"].values()]
    assert len(E.simulate(a["ES"])) != len(E.simulate(b["ES"]))


def test_preflight_counts_one_at_a_time_with_a_ten_session_block(ser):
    s = ser["ES"]
    r = PF.market_report(s)
    lv = E.levels(s)
    days = [t for t in range(s.n) if E.entry_signal(s, lv, t)]
    kept, free = [], 0
    for t in days:
        if t >= free:
            kept.append(t)
            free = t + 11
    assert r["triggers"] == len(kept) < r["trigger_days"] == len(days)
    assert sum(v["triggers"] for v in r["per_year"].values()) == len(kept)
    assert all(v["triggers"] == v["gap"] + v["level"] for v in r["per_year"].values())
    assert r["warm_start"] == str(s.dates[21].date())
    assert r["stop_usd"][2010]["n"] and r["stop_usd"][2010]["median"] > 0


def test_preflight_stop_rule():
    rep = PF.run({"ES": random_walk(200, seed=2)})
    assert rep["not_read"] and "NOT READ" in PF.render(rep, PARITY_OK, {})


# --- holdout (G3) ----------------------------------------------------------------

DATES = ["2021-12-30", "2021-12-31", "2022-01-03", "2025-09-22", "2025-09-23"]


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(HO.H, "ledger_path", tmp_path / "ledger.json")
    return tmp_path / "ledger.json"


def test_ledger_name_and_training_side():
    assert HO.H.ledger_name == "holdout_turtle_d1.json" and HO.H.candidate == "TURTLE-D1"
    assert HO.training_only(DATES) == DATES[:2]


@pytest.mark.parametrize("kw", [dict(limit=5), dict(markets=["ES"]), dict(years=[2022]), dict(start="2022-06-01")])
def test_limit_and_every_narrowing_flag_refused(ledger, kw):
    for spend in (False, True):
        with pytest.raises(FH.HoldoutRefused):
            HO.split_dates(DATES, spend=spend, candidate="TURTLE-D1", verdict="PASS", **kw)
    assert not ledger.exists()


def test_every_other_ledger_is_refused_by_name():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    names = set()
    for p in [*root.glob("strategy/**/*.py"), *root.glob("common/*.py")]:
        names |= set(re.findall(r'"([A-Za-z0-9_]*holdout[A-Za-z0-9_]*\.json)"', p.read_text(encoding="utf-8")))
    names.discard("holdout_turtle_d1.json")
    assert len(names) > 25
    for n in sorted(names):
        with pytest.raises(FH.HoldoutRefused):
            HO.load_for(n)
    HO.load_for("holdout_turtle_d1.json")


def test_the_other_lines_refuse_this_ledger():
    from strategy.breit_cap import holdout as BH
    with pytest.raises(FH.HoldoutRefused):
        BH.load_for("holdout_turtle_d1.json")


def test_spend_once_needs_the_candidate_and_a_pass(ledger):
    with pytest.raises(FH.HoldoutRefused):
        HO.split_dates(DATES, spend=True, candidate="TURTLE-D1", verdict="FAIL")
    with pytest.raises(FH.HoldoutRefused):
        HO.split_dates(DATES, spend=True, candidate="OTHER", verdict="PASS")
    assert not ledger.exists()
    keep, _, _ = HO.split_dates(DATES, spend=True, candidate="TURTLE-D1", verdict="PASS")
    assert keep == ["2022-01-03", "2025-09-22"]
    assert json.loads(ledger.read_text(encoding="utf-8"))["candidate"] == "TURTLE-D1"
    with pytest.raises(FH.HoldoutRefused):
        HO.split_dates(DATES, spend=True, candidate="TURTLE-D1", verdict="PASS")


# --- the runner -------------------------------------------------------------------

def never(*a, **k):
    raise AssertionError("data must not be loaded")


NARROW = ["--limit", "--markets", "--market", "--holdout", "--spend", "--seen", "--from", "--to", "--start", "--end",
          "--years", "--year", "--first", "--last", "--symbols", "--draws"]


@pytest.mark.parametrize("flag", NARROW)
@pytest.mark.parametrize("mode", ["--preflight", "--backtest"])
def test_runner_refuses_every_narrowing_flag(flag, mode, capsys):
    with pytest.raises(SystemExit) as e:
        RUN.main([mode, "--preflight-read", f"{flag}=1"], loader=never)
    assert e.value.code == 2
    assert "REFUSED" in capsys.readouterr().err                # named refusal, not just an unknown argument


@pytest.mark.parametrize("flag", ["--pnl", "--net", "--backtest", "--run"])
def test_preflight_refuses_pnl_flags(flag):
    with pytest.raises(SystemExit) as e:
        RUN.main(["--preflight", flag], loader=never)
    assert e.value.code == 2


@pytest.mark.parametrize("flag", ["--lim", "--market-list", "--holdou"])
def test_runner_refuses_abbreviations_and_unknown_flags(flag):
    with pytest.raises(SystemExit) as e:
        RUN.main(["--preflight", flag], loader=never)
    assert e.value.code == 2


def test_backtest_waits_for_the_preflight_to_be_read():
    assert RUN.main(["--backtest"], loader=never) == 2


@pytest.mark.parametrize("mode", [["--preflight"], ["--backtest", "--preflight-read"]])
def test_failed_parity_stops_before_anything(tmp_path, monkeypatch, mode, ser):
    bad = {**PARITY_OK, "passed": False}
    monkeypatch.setattr(PF, "run", never)
    monkeypatch.setattr(E, "simulate", never)
    assert RUN.main([*mode, "--out", str(tmp_path)], loader=lambda a: D.Data(ser, bad)) == 3
    assert not list(tmp_path.iterdir())


def test_preflight_mode_computes_no_pnl_and_writes_files(tmp_path, monkeypatch, ser):
    for name in ("walk", "simulate", "money", "daily_marks"):
        monkeypatch.setattr(E, name, never)
    assert RUN.main(["--preflight", "--out", str(tmp_path)], loader=lambda a: D.Data(ser, PARITY_OK)) == 0
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".json", ".txt"]


def test_backtest_under_150_triggers_computes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "simulate", never)
    data = D.Data({"ES": random_walk(200, seed=2)}, PARITY_OK)
    assert RUN.main(["--backtest", "--preflight-read", "--out", str(tmp_path)], loader=lambda a: data) == 4
    assert not list(tmp_path.iterdir())


# --- the report -------------------------------------------------------------------

def test_report_has_every_section(result):
    text = R.render(result)
    for need in ("VERDICT", "10. ", "<== SCORED", "L1, 1 MICRO", "L3, 1 MICRO", "FULL contract", "EVERY CALENDAR YEAR",
                 "2016-01 .. 2021-12", "C-RL RANDOM LONG ENTRIES", "BUY AND HOLD", "exposure-matched",
                 "NEIGHBOUR GRID", "BOOTSTRAP", "long + short", "System 1 skip rule", "index pair", "metals pair",
                 "20 SAMPLE TRADES", "ACCOUNT VIEW", "$22,129", "$100,000", "($"):
        assert need in text, need
    assert result["verdict"] in ("PASS", "FAIL", "NOT READ")
    assert len(result["samples"]) == 20 and len(result["account"]) == 4


def test_result_serialises(result):
    json.dumps(ST.payload(result), default=str)


def test_whole_backtest_through_the_runner(tmp_path, monkeypatch, ser):
    real = ST.run
    monkeypatch.setattr(ST, "run", lambda s, **kw: real(s, draws=10, log=lambda *_: None))
    assert RUN.main(["--backtest", "--preflight-read", "--out", str(tmp_path)],
                    loader=lambda a: D.Data(ser, PARITY_OK)) == 0
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".csv", ".json", ".txt"]
