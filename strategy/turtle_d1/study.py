#!/usr/bin/env python3
"""The training run: the scored book, its controls, the sec 10 bar and everything sec 12 asks for."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategy.tl_v0.report import cluster_boot, max_drawdown
from strategy.turtle_d1 import books as B
from strategy.turtle_d1 import controls as C
from strategy.turtle_d1 import engine as E
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1 import variants as V


def criteria(v: dict) -> tuple[list[dict], str]:
    """sec 10, in order. `v` holds the measured numbers. Returns (rows, verdict)."""
    net = v["net"]
    year_share = (v["best_year"] / net) if net > 0 else None
    market_share = (v["best_market"] / net) if net > 0 else None
    rows = [
        (1, "net > 0 at L2", net, net > 0),
        (2, "both halves net > 0 (2010-06..2015-12, 2016-01..2021-12)", (v["h1"], v["h2"]), v["h1"] > 0 and v["h2"] > 0),
        (3, "net > 0 without the best calendar year", net - v["best_year"], net - v["best_year"] > 0),
        (4, "no year > 50% of net and no market > 60%", (year_share, market_share),
         net > 0 and year_share <= S.MAX_YEAR_SHARE and market_share <= S.MAX_MARKET_SHARE),
        (5, "month bootstrap: net > 0 in >= 95% of 2,000", v["boot_share"], v["boot_share"] >= S.BOOT_SHARE),
        (6, "net > C-RL p95 (random long entries)", (net, v["crl_p95"]), net > v["crl_p95"]),
        (7, "net / max drawdown > buy-and-hold's", (v["ratio"], v["bh_ratio"]), v["ratio"] > v["bh_ratio"]),
        (8, "net > 0 at L3", v["net_l3"], v["net_l3"] > 0),
        (9, "at least 6 of 9 grid cells net > 0", v["grid_positive"], v["grid_positive"] >= S.GRID_MIN_POSITIVE),
        (10, "at least 150 closed trades", v["closed"], v["closed"] >= S.MIN_CLOSED),
    ]
    out = [dict(n=n, text=t, value=val, passed=bool(p)) for n, t, val, p in rows]
    if v["closed"] < S.MIN_CLOSED:
        return out, "NOT READ"
    return out, "PASS" if all(r["passed"] for r in out) else "FAIL"


def book_summary(book: B.Book, markets=None) -> dict:
    return {lv: B.stats(book, lv, "micro", markets) for lv in ("L1", "L2", "L3")}


def run(series: dict, *, minutes: dict | None = None, v0_keys: dict | None = None, draws: int = S.N_DRAWS,
        log=print) -> dict:
    markets = list(series)
    trades = {m: E.simulate(s) for m, s in series.items()}
    book = B.make_book(S.CANDIDATE, trades, series)
    log(f"TURTLE-D1: {len(book.trades)} trades")

    scopes = ["ALL"] + markets
    tables = {}
    for veh in B.VEHICLES:
        for lv in S.LEVELS:
            for sc in scopes:
                tables[(veh, lv, sc)] = B.stats(book, lv, veh, None if sc == "ALL" else [sc])
    main = tables[("micro", S.SCORED, "ALL")]
    years = {lv: {sc: B.by_year(book, lv, None if sc == "ALL" else [sc]) for sc in scopes} for lv in S.LEVELS}
    halves = {lv: {sc: B.halves(book, lv, None if sc == "ALL" else [sc]) for sc in scopes} for lv in S.LEVELS}

    d = book.series()
    boot = cluster_boot(d.groupby(d.index.to_period("M")).sum(), n_boot=S.N_BOOT, seed=S.BOOT_SEED)

    log("buy and hold ...")
    bh_book = C.buy_and_hold(series)
    bh = {sc: B.stats(bh_book, S.SCORED, "micro", None if sc == "ALL" else [sc]) for sc in scopes}
    bh_levels = {lv: bh_book.net(lv) for lv in S.LEVELS}
    exposure = {}
    for m, s in series.items():
        share = C.exposure_share(trades[m], s)
        exposure[m] = dict(share=share, matched_net=share * bh[m]["net"])

    log(f"C-RL: {draws} draws ...")
    crl = C.random_long(series, book.trades, draws=draws, progress=lambda i: log(f"  draw {i}"))

    log("grid ...")
    grid = C.grid(series)
    centre = next(c for c in grid if c["registered"])

    best_year = max(years[S.SCORED]["ALL"].values())
    values = dict(net=main["net"], h1=halves[S.SCORED]["ALL"][0], h2=halves[S.SCORED]["ALL"][1], best_year=best_year,
                  best_market=max(tables[("micro", S.SCORED, m)]["net"] for m in markets),
                  boot_share=boot["share_pos"], crl_p95=crl["p95"], ratio=main["net_over_dd"],
                  bh_ratio=bh["ALL"]["net_over_dd"], net_l3=tables[("micro", "L3", "ALL")]["net"],
                  grid_positive=sum(1 for c in grid if c["net"] > 0), closed=main["closed"])
    crit, verdict = criteria(values)
    closes = [r["n"] for r in crit if r["n"] in (6, 7) and not r["passed"]]

    log("reported books ...")
    reported = {}
    ls = B.make_book("long + short", V.long_short(series), series)
    reported["long + short"] = book_summary(ls)
    skip = B.make_book("System 1 skip rule", V.skip_rule(trades, series), series)
    reported["System 1 skip rule"] = book_summary(skip)
    for label, pair in (("index pair (NQ + ES)", S.INDEX_PAIR), ("metals pair (GC + SI)", S.METALS_PAIR)):
        if all(m in series for m in pair):
            reported[label] = book_summary(book, list(pair))
    minute = {}
    if minutes:
        res_trades, res_counts, flat = {}, {}, {}
        for m in [m for m in S.MINUTE_MARKETS if m in minutes and m in series]:
            log(f"  1-minute books: {m} ...")
            mm = V.Minutes(series[m], minutes[m], v0_keys[m])
            res_trades[m], res_counts[m] = V.resolved_trades(series[m], mm)
            flat[m] = {}
            for lv in ("L1", "L2", "L3"):
                marks, nets, cnt = V.flat_overnight(trades[m], mm, lv)
                flat[m][lv] = dict(daily=pd.Series(marks, index=series[m].dates), nets=nets, counts=cnt)
        names = list(res_trades)
        if names:
            rb = B.make_book("entry-day order by 1-minute", res_trades, series)
            minute["resolved"] = dict(markets=names, counts=res_counts, resolved=book_summary(rb),
                                      scored=book_summary(book, names))
            minute["flat"] = dict(markets=names, scored=book_summary(book, names), levels={})
            for lv in ("L1", "L2", "L3"):
                total = pd.concat([flat[m][lv]["daily"] for m in names], axis=1).fillna(0.0).sum(axis=1).sort_index()
                nets = [x for m in names for x in flat[m][lv]["nets"]]
                minute["flat"]["levels"][lv] = dict(
                    net=float(total.sum()), max_dd=max_drawdown(total.to_numpy()), trades=len(nets),
                    wins=sum(1 for x in nets if x > 0),
                    counts={k: sum(flat[m][lv]["counts"][k] for m in names) for k in flat[names[0]][lv]["counts"]})

    account = [B.account_view(book, series, start, risk) for start in S.ACCOUNT_STARTS for risk in S.ACCOUNT_RISKS]

    return dict(markets=markets, notes={m: s.notes for m, s in series.items()}, book=book, tables=tables,
                years=years, halves=halves, boot=boot, bh=bh, bh_levels=bh_levels, exposure=exposure, crl=crl,
                grid=grid, grid_centre_diff=float(centre["net"] - main["net"]), values=values, criteria=crit,
                verdict=verdict, closes_study=closes,
                pf_alarm=bool(main["profit_factor"] is not None and main["profit_factor"] > S.PF_ALARM),
                reported=reported, minute=minute, samples=B.sample_trades(book.trades), account=account)


def payload(res: dict) -> dict:
    """The JSON-safe part of the result."""
    def clean(x):
        if isinstance(x, dict):
            return {("|".join(k) if isinstance(k, tuple) else str(k)): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        if isinstance(x, (np.floating, float)):
            return float(x) if np.isfinite(x) else str(x)
        if isinstance(x, np.integer):
            return int(x)
        if isinstance(x, np.bool_):
            return bool(x)
        return x
    out = {k: v for k, v in res.items() if k not in ("book", "samples", "crl")}
    out["crl"] = {k: v for k, v in res["crl"].items() if k != "totals"}
    return clean(out)
