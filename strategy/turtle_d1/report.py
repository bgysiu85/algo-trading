#!/usr/bin/env python3
"""Plain-text report of the training run: dollars and actual trades, negatives in brackets (sec 12).
Nothing is ranked."""
from __future__ import annotations

import numpy as np

from strategy.turtle_d1 import spec as S


def usd(v, cents: bool = False) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "n/a"
    if isinstance(v, float) and np.isinf(v):
        return "inf"
    s = f"${abs(v):,.2f}" if cents else f"${abs(v):,.0f}"
    return f"({s})" if v < 0 and s.strip("$0.,") else s


def num(v, d: int = 2) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "n/a"
    if np.isinf(v):
        return "inf"
    return f"({abs(v):.{d}f})" if v < 0 else f"{v:.{d}f}"


def pct(v, d: int = 0) -> str:
    return "n/a" if v is None else f"{100 * v:.{d}f}%"


def _row(label: str, cells: list, w0: int = 28, w: int = 14) -> str:
    return f"{label:<{w0}}" + "".join(f"{c:>{w}}" for c in cells)


STAT_ROWS = (
    ("trades (open at end)", lambda s: f"{s['trades']} ({s['open']})"),
    ("wins / losses", lambda s: f"{s['wins']} / {s['losses']}"),
    ("win rate", lambda s: pct(s["win_rate"])),
    ("gross", lambda s: usd(s["gross"])),
    ("fees (entry + exit)", lambda s: usd(-s["fee"])),
    ("slippage (entry + exit)", lambda s: usd(-s["slip"])),
    ("roll costs", lambda s: usd(-s["roll_cost"])),
    ("NET", lambda s: usd(s["net"])),
    ("average win", lambda s: usd(s["avg_win"])),
    ("average loss", lambda s: usd(s["avg_loss"])),
    ("largest win", lambda s: usd(s["largest_win"])),
    ("largest loss", lambda s: usd(s["largest_loss"])),
    ("worst losing run (trades)", lambda s: str(s["losing_run"])),
    ("worst losing run ($)", lambda s: usd(s["losing_run_usd"])),
    ("worst month", lambda s: usd(s["worst_month"])),
    ("max drawdown", lambda s: usd(s["max_dd"])),
    ("net / max drawdown", lambda s: num(s["net_over_dd"])),
    ("average sessions held", lambda s: num(s["avg_days"], 1)),
    ("rolls while in a trade", lambda s: str(s["rolls"])),
    ("exit: fixed stop", lambda s: str(s["reasons"].get("S_fix", 0))),
    ("exit: 10-day low", lambda s: str(s["reasons"].get("L10", 0))),
    ("exit: entry-day stop", lambda s: str(s["reasons"].get("entry_day", 0))),
    ("still open (marked)", lambda s: str(s["reasons"].get("open", 0))),
)


def stat_table(p, tables: dict, vehicle: str, level: str, scopes: list) -> None:
    mk = {"micro": "1 MICRO", "full": "1 FULL contract"}[vehicle]
    p(f"\n{level}, {mk} per signal" + ("   <== SCORED" if (vehicle, level) == ("micro", S.SCORED) else ""))
    p(_row("", scopes))
    for label, f in STAT_ROWS:
        p(_row(label, [f(tables[(vehicle, level, sc)]) for sc in scopes]))


def _criterion_value(r: dict) -> str:
    n, v = r["n"], r["value"]
    if n in (1, 3, 8):
        return usd(v)
    if n == 2:
        return f"{usd(v[0])} | {usd(v[1])}"
    if n == 4:
        return f"best year {pct(v[0])} | best market {pct(v[1])}"
    if n == 5:
        return pct(v, 1)
    if n == 6:
        return f"{usd(v[0])} vs p95 {usd(v[1])}"
    if n == 7:
        return f"{num(v[0])} vs {num(v[1])}"
    return str(v)


def render(res: dict, header: list[str] = ()) -> str:
    L: list[str] = []
    p = L.append
    markets = res["markets"]
    scopes = ["ALL"] + markets
    p("TURTLE-D1 -- TRAINING RUN (W15-0072), REGISTERED_turtle_d1.md")
    p("Long only, 20-day high buy stop, exit at max(2 x ATR20 fixed stop, 10-day low). Training 2010-06-06 .. 2021-12-31.")
    p("The holdout (2022 on) is not read. L1 = IBKR fee, L2 = fee + 1 tick per side (SCORED), L3 = fee + 2 ticks.")
    for h in header:
        p(h)

    p("\n" + "=" * 100)
    p(f"VERDICT (sec 10, 1 micro, L2): {res['verdict']}")
    if res["closes_study"]:
        p(f"  criterion {', '.join(map(str, res['closes_study']))} failed: THIS CLOSES THE STUDY whatever else passes.")
    if res["pf_alarm"]:
        p(f"  PROFIT-FACTOR ALARM (> {S.PF_ALARM}): audit for a bug before the Result doc.")
    p("=" * 100)
    for r in res["criteria"]:
        p(f"  {r['n']:>2}. {'pass' if r['passed'] else 'FAIL'}  {r['text']:<60} {_criterion_value(r)}")

    for lv in ("L2", "L1", "L3"):
        stat_table(p, res["tables"], "micro", lv, scopes)
    p("\nL0 (no costs, reference only): " + ", ".join(f"{sc} {usd(res['tables'][('micro', 'L0', sc)]['net'])}"
                                                    for sc in scopes))
    p("\nFULL contracts, reported beside the micros (same signals):")
    for lv in ("L1", "L2", "L3"):
        stat_table(p, res["tables"], "full", lv, scopes)

    p("\nEVERY CALENDAR YEAR (1 micro, daily marks)")
    for lv in ("L1", "L2", "L3"):
        p(f"\n{lv}")
        p(_row("year", scopes))
        for y in sorted(res["years"][lv]["ALL"]):
            p(_row(str(y), [usd(res["years"][lv][sc].get(y, 0.0)) for sc in scopes]))
        p(_row("2010-06 .. 2015-12", [usd(res["halves"][lv][sc][0]) for sc in scopes]))
        p(_row("2016-01 .. 2021-12", [usd(res["halves"][lv][sc][1]) for sc in scopes]))

    c = res["crl"]
    p("\nC-RL RANDOM LONG ENTRIES (sec 8.1), L2, one micro: same entries per market and year, same exits")
    p(f"  {c['draws']} draws: p5 {usd(c['p5'])}   p50 {usd(c['p50'])}   p95 {usd(c['p95'])}   mean {usd(c['mean'])}")
    p(f"  TURTLE-D1 {usd(res['values']['net'])}; it beats {pct(float(np.mean(c['totals'] < res['values']['net'])), 1)} of draws")
    p(f"  entries per draw: {c['entries_placed_mean']:.1f} placed of {c['entries_wanted']} wanted "
      "(a draw falls short only when a year runs out of flat sessions)")

    p("\nBUY AND HOLD (sec 8.2), one micro per market, L2, rolled")
    p(_row("", scopes))
    p(_row("B&H net", [usd(res["bh"][sc]["net"]) for sc in scopes]))
    p(_row("B&H max drawdown", [usd(res["bh"][sc]["max_dd"]) for sc in scopes]))
    p(_row("B&H net / max drawdown", [num(res["bh"][sc]["net_over_dd"]) for sc in scopes]))
    p(_row("B&H rolls", [str(res["bh"][sc]["rolls"]) for sc in scopes]))
    ex = res["exposure"]
    p(_row("share of sessions in", ["-"] + [pct(ex[m]["share"]) for m in markets]))
    p(_row("exposure-matched B&H", [usd(sum(ex[m]["matched_net"] for m in markets))]
           + [usd(ex[m]["matched_net"]) for m in markets]))
    p("  B&H net by level: " + ", ".join(f"{lv} {usd(v)}" for lv, v in res["bh_levels"].items()))

    p("\nNEIGHBOUR GRID (sec 8.3), L2 net, stop 2 x ATR held; no cell replaces the registered rule")
    p(_row("entry \\ trail", [str(t) for t in S.GRID_TRAIL]))
    for e in S.GRID_ENTRY:
        cells = {g["trail"]: g for g in res["grid"] if g["entry"] == e}
        p(_row(str(e), [usd(cells[t]["net"]) + ("*" if cells[t]["registered"] else "") for t in S.GRID_TRAIL]))
    p(f"  * registered; centre cell minus the scored book: {usd(res['grid_centre_diff'], True)}")
    p("  trades per cell: " + ", ".join(f"{g['entry']}/{g['trail']} {g['trades']}" for g in res["grid"]))

    b = res["boot"]
    p(f"\nBOOTSTRAP by calendar month: {b['units']} months, {S.N_BOOT} resamples: net > 0 in {pct(b['share_pos'], 1)}; "
      f"p5 {usd(b['p05'])}, p50 {usd(b['p50'])}, p95 {usd(b['p95'])}")

    p("\nREPORTED BOOKS (sec 6), one micro. Reported, never scored.")
    p(_row("", ["level", "trades", "win rate", "net", "max DD", "net/DD"], 34))
    for name, per in res["reported"].items():
        for lv, s in per.items():
            p(_row(name, [lv, str(s["trades"]), pct(s["win_rate"]), usd(s["net"]), usd(s["max_dd"]),
                          num(s["net_over_dd"])], 34))
    mn = res["minute"]
    if mn:
        r = mn["resolved"]
        p(f"\nENTRY-DAY ORDER RESOLVED BY 1-MINUTE ({' + '.join(r['markets'])}), reported beside the worst case")
        for m, cnt in r["counts"].items():
            p(f"  {m}: entry-day stop touches: {cnt['confirmed_stopped']} confirmed after the fill, {cnt['survived']} "
              f"low came first (trade survives), {cnt['gap_order_known']} gap fills (order known), "
              f"{cnt['unresolved']} unresolved (kept worst case)")
        p(_row("", ["level", "trades", "win rate", "net", "max DD", "net/DD"], 34))
        for label, per in (("registered (worst case)", r["scored"]), ("resolved by 1-minute", r["resolved"])):
            for lv, s in per.items():
                p(_row(label, [lv, str(s["trades"]), pct(s["win_rate"]), usd(s["net"]), usd(s["max_dd"]),
                               num(s["net_over_dd"])], 34))
        f = mn["flat"]
        p(f"\nFLAT 16:30 -> BACK IN 18:00 NEW YORK ({' + '.join(f['markets'])}), an overlay on the scored trades")
        p(_row("", ["level", "trades", "wins", "net", "max DD", "nights", "ended 16:30"], 34))
        for lv, s in f["levels"].items():
            base = f["scored"][lv]
            p(_row("held overnight (as scored)", [lv, str(base["trades"]), str(base["wins"]), usd(base["net"]),
                                                  usd(base["max_dd"]), "-", "-"], 34))
            p(_row("flat overnight", [lv, str(s["trades"]), str(s["wins"]), usd(s["net"]), usd(s["max_dd"]),
                                      str(s["counts"]["nights"]), str(s["counts"]["ended_at_1630"])], 34))
        p(f"  nights with no usable 1-minute prices (left as held): {f['levels']['L2']['counts']['skipped_nights']}")

    p("\n20 SAMPLE TRADES (every 1/20th in entry order), 1 micro, L2, real held-contract prices")
    p(f"  {'mkt':<4}{'contract':<14}{'entry':<12}{'price':>11} {'fill':<6}{'fixed stop':>11}  {'exit':<12}"
      f"{'price':>11} {'reason':<10}{'held':>5}{'rolls':>6}{'net':>11}")
    for t in res["samples"].itertuples(index=False):
        p(f"  {t.market:<4}{t.contract:<14}{str(t.entry_date.date()):<12}{t.entry_px:>11.3f} {t.fill_type:<6}"
          f"{t.stop_fix_px:>11.3f}  {str(t.exit_date.date()):<12}{t.exit_px:>11.3f} {t.reason:<10}{t.days_held:>5}"
          f"{t.n_rolls:>6}{usd(t.micro_L2_net):>11}")
    p("  (a trade that rolled shows two contracts' prices: its net includes every roll leg, so it is not exit - entry)")

    p("\nACCOUNT VIEW (reported only): whole micros, risk % of the high-water mark on the fixed-stop distance, L2")
    p(_row("start / risk", ["ending", "max DD %", "taken", "skipped", "max micros"], 28))
    for a in res["account"]:
        p(_row(f"{usd(a['start'])} / {pct(a['risk'])}", [usd(a["ending"]), pct(a["max_dd_pct"], 1), str(a["taken"]),
                                                         str(a["skipped"]), str(a["max_contracts"])]))

    p("\nDATA")
    for m in markets:
        n = res["notes"][m]
        p(f"  {m}: {n.get('sessions')} sessions {n.get('first')} .. {n.get('last')}; rolls {n.get('rolls_in_series')}, "
          f"booked at the prior close {n.get('roll_at_prior_close')}; Sunday rows folded {n.get('sunday_rows_folded')}, "
          f"dropped {n.get('sunday_rows_dropped')}")
    p("Open trades at the end are marked at the last close and charged the closing side.")
    return "\n".join(L) + "\n"
