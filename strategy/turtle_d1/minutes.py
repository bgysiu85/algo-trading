#!/usr/bin/env python3
"""The W16 1-minute archive (NQ.v.0, ES.v.0): daily rebuild on UTC days, the NQ daily series, and the
ES parity check (gate G1). REGISTERED_turtle_d1.md sec 0 G1 and sec 2; Amendment A.

Every loader here cuts to the training side FIRST (strategy.turtle_d1.holdout), before a day is
rebuilt, folded or compared.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from strategy.tl_v0.bars import fold_weekend
from strategy.turtle_d1 import holdout as HO
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.series import Series

EPS = 1e-9
COLS = ("open", "high", "low", "close", "volume", "instrument_id")


class MinutesRefused(SystemExit):
    pass


def utc_index(df: pd.DataFrame) -> pd.DatetimeIndex:
    idx = df.index
    if idx.tz is None:
        raise MinutesRefused("1-minute bars must carry a time zone")
    return idx.tz_convert("UTC")


def cut_training(df: pd.DataFrame) -> pd.DataFrame:
    """Bars on training-side UTC dates only, sorted."""
    df = df.sort_index()
    day = utc_index(df).tz_localize(None).normalize()
    days = [d.strftime("%Y-%m-%d") for d in day.unique()]
    keep = pd.DatetimeIndex(pd.to_datetime([d for d in HO.training_only(days) if d >= S.TRAIN_FIRST]))
    return df[np.asarray(day.isin(keep))]


def read_minutes(root_dir: Path, root: str) -> pd.DataFrame:
    """The archive's `<root>.v.0` 1-minute bars (Ben's machine only). NOT cut: use load_minutes."""
    from common.dbn_io import read_dbn
    from strategy.w16.fetch import bar_path
    p = bar_path(root_dir, root, "ohlcv-1m")
    if not p.exists():
        raise MinutesRefused(f"missing {p} (is the E: drive connected?)")
    df = read_dbn(p)
    return df[df["symbol"] == f"{root}.v.0"][list(COLS)]


def load_minutes(root_dir: Path, root: str, *, reader=read_minutes) -> pd.DataFrame:
    return cut_training(reader(root_dir, root))


def utc_rows(df: pd.DataFrame) -> pd.DataFrame:
    """One row per UTC date: date, instrument_id, open, high, low, close, volume."""
    day = utc_index(df).tz_localize(None).normalize()
    g = df.groupby(np.asarray(day), sort=True)
    if (g["instrument_id"].nunique() > 1).any():
        bad = g["instrument_id"].nunique()
        raise MinutesRefused(f"more than one contract inside a UTC day: {list(bad[bad > 1].index[:5])}")
    out = pd.DataFrame({"instrument_id": g["instrument_id"].first(), "open": g["open"].first(),
                        "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last(),
                        "volume": g["volume"].sum()})
    out.index.name = "date"
    out = out.reset_index()
    out["date"] = pd.to_datetime(out["date"]).astype("datetime64[ns]")
    return out


def folded_rows(daily: pd.DataFrame, contract: pd.Series) -> tuple[pd.DataFrame, dict]:
    """Sunday stubs folded into Monday, exactly as the ohlcv-1d side is (strategy.tl_v0.bars)."""
    r = daily.copy()
    r["contract"] = contract.to_numpy()
    return fold_weekend(r)


def switches(df: pd.DataFrame) -> pd.DataFrame:
    """Each change of contract in the minute stream: the new contract's first open and the old
    contract's last close, one minute (or one closed market) apart."""
    d = df.sort_index()
    iid = d["instrument_id"].to_numpy()
    i = np.nonzero(iid[1:] != iid[:-1])[0] + 1
    day = utc_index(d).tz_localize(None).normalize()
    return pd.DataFrame({"date": day[i], "new_open": d["open"].to_numpy(float)[i],
                         "old_last": d["close"].to_numpy(float)[i - 1],
                         "old_id": iid[i - 1], "new_id": iid[i]})


def series_from_minutes(market: str, df: pd.DataFrame) -> Series:
    """The daily series of a volume-led continuous contract from its (already training-cut) minutes."""
    daily = utc_rows(df)
    rows, note = folded_rows(daily, daily["instrument_id"].astype(str))
    rows = rows.sort_values("date").reset_index(drop=True)
    sw = switches(df)
    n = len(rows)
    dates = pd.DatetimeIndex(rows["date"])
    contract = rows["contract"].to_numpy(dtype=object)
    roll = np.zeros(n, bool)
    roll[1:] = contract[1:] != contract[:-1]
    gap = np.zeros(n)
    adj = np.zeros(n)
    oo = np.full(n, np.nan)
    ro = rows["open"].to_numpy(float)
    spans = []
    for t in np.nonzero(roll)[0]:
        t = int(t)
        m = sw[(sw["date"] > dates[t - 1]) & (sw["date"] <= dates[t])]
        if not len(m):
            raise MinutesRefused(f"{market}: contract changes into {dates[t].date()} with no switch in the minutes")
        gap[t] = float((m["new_open"] - m["old_last"]).sum())
        new_first = float(m["new_open"].iloc[-1])
        oo[t] = new_first - gap[t]
        adj[t] = gap[t] + oo[t] - ro[t]
        spans.append(dict(date=str(dates[t].date()), gap=round(gap[t], 4)))
    off = np.r_[np.cumsum(gap[::-1])[::-1][1:], 0.0]
    note.update(source=f"{market}.v.0 ohlcv-1m, UTC days", sessions=n, first=str(dates[0].date()),
                last=str(dates[-1].date()), rolls_in_series=int(roll.sum()), roll_at_prior_close=0, roll_gaps=spans)
    px = {k: rows[k].to_numpy(float) + off for k in ("open", "high", "low", "close")}
    return Series(market, dates, px["open"], px["high"], px["low"], px["close"], off, contract, roll, adj, oo, note)


# ---------------------------------------------------------------------------
# G1: ES parity
# ---------------------------------------------------------------------------

def parity(rebuilt: pd.DataFrame, archive_rows: pd.DataFrame, tick: float) -> dict:
    """`rebuilt` and `archive_rows`: folded rows (date, contract, open, high, low, close). Compared on
    (date, contract); a rebuilt day with no archive row for that contract is a miss on all three."""
    r = rebuilt[["date", "contract", "open", "high", "low", "close"]].copy().sort_values("date").reset_index(drop=True)
    switch = r["contract"] != r["contract"].shift(1)
    if len(switch):
        switch.iloc[0] = False
    r["switch_day"] = switch
    a = archive_rows[["date", "contract", "open", "high", "low", "close"]]
    m = r.merge(a, on=["date", "contract"], how="left", suffixes=("_1m", "_1d"))
    ok = {}
    for k in ("close", "high", "low"):
        diff = (m[f"{k}_1m"] - m[f"{k}_1d"]).abs()
        ok[k] = (diff <= tick + EPS).to_numpy()            # NaN (no archive row) compares False
    n = len(m)
    pct = {k: (float(v.mean()) if n else 0.0) for k, v in ok.items()}
    bad = ~(ok["close"] & ok["high"] & ok["low"])
    misses = []
    for i in np.nonzero(bad)[0]:
        row = m.iloc[i]
        missing = bool(pd.isna(row["close_1d"]))
        e = dict(date=str(row["date"].date()), contract=str(row["contract"]), switch_day=bool(row["switch_day"]),
                 no_archive_row=missing, off=[k for k in ("close", "high", "low") if not ok[k][i]])
        for k in ("close", "high", "low"):
            e[f"{k}_1m"] = float(row[f"{k}_1m"])
            e[f"{k}_1d"] = None if missing else float(row[f"{k}_1d"])
        misses.append(e)
    passed = bool(n) and (pct["close"] >= S.PARITY_CLOSE_PCT and pct["high"] >= S.PARITY_HILO_PCT
                          and pct["low"] >= S.PARITY_HILO_PCT)
    return dict(days=n, tick=tick, pct_close=pct["close"], pct_high=pct["high"], pct_low=pct["low"],
                passed=passed, misses=misses, n_switch_day_misses=sum(1 for e in misses if e["switch_day"]),
                days_only_in_archive=int(len(set(a["date"]) - set(r["date"]))))


def minute_contract_keys(daily: pd.DataFrame, definitions: pd.DataFrame) -> pd.Series:
    """The archive's contract key for each rebuilt UTC day (from its instrument id)."""
    from strategy.tsmom import archive as A
    return A.map_ids(daily[["date", "instrument_id"]], definitions)


def es_parity(es_minutes: pd.DataFrame, archive_rows: pd.DataFrame, definitions: pd.DataFrame) -> dict:
    daily = utc_rows(es_minutes)
    keys = minute_contract_keys(daily, definitions).fillna("unmapped")
    rows, note = folded_rows(daily, keys)
    lo, hi = rows["date"].min(), rows["date"].max()
    a = archive_rows[(archive_rows["date"] >= lo) & (archive_rows["date"] <= hi)]
    out = parity(rows, a, S.MARKETS["ES"].micro.tick)
    out.update(first=str(lo.date()), last=str(hi.date()), fold_note=note)
    return out
