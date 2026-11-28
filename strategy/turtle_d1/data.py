#!/usr/bin/env python3
"""Load the five training-side series (Ben's machine only: reads E:\\Databento).

ES / CL / GC / SI: strategy.tl_v0.bars (TSMOM roll rule incl. Amendment C; it cuts 2022-01-01 onward
before any bar is built). NQ: rebuilt from the W16 1-minute archive (strategy.turtle_d1.minutes).
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from strategy.turtle_d1 import holdout as HO
from strategy.turtle_d1 import minutes as M
from strategy.turtle_d1 import spec as S
from strategy.turtle_d1.series import Series, from_tl_bars


class DataRefused(SystemExit):
    pass


@dataclass
class Data:
    series: dict                                   # market -> Series (training side)
    parity: dict                                   # the G1 ES check
    minutes: dict = field(default_factory=dict)    # market -> 1-minute frame (NQ, ES), training side
    v0_keys: dict = field(default_factory=dict)    # market -> {UTC date: contract key of the 1-minute bars}


def paths(archive: str | None = None) -> tuple[Path, Path]:
    """(the archive root, the GLBX.MDP3 dataset folder). `--archive` may name either."""
    from common.tsmom_data_price import DATASET
    from common.tsmom_fetch import default_archive
    root = Path(archive) if archive else Path(default_archive())
    if root.name == DATASET:
        root = root.parent
    return root, root / DATASET


def check_training(s: Series) -> Series:
    """Gate G3, enforced on what every consumer receives: no session outside the training window."""
    locked = [d for d in s.dates if HO.H.is_locked(d.date())]
    if locked or (len(s.dates) and s.dates[0] < pd.Timestamp(S.TRAIN_FIRST)):
        raise DataRefused(f"{s.market}: a session outside the training window reached the study "
                          f"({len(locked)} locked)")
    return s


def tsmom_series(dataset: Path, name: str) -> tuple[Series, pd.DataFrame]:
    from strategy.tl_v0 import bars as B
    from strategy.tl_v0.spec import MARKETS as TL
    m = TL[name]
    rows, contracts, _c0, note = B.load_rows(dataset, m.signal_root)
    with warnings.catch_warnings():                        # numpy's timedelta notice from strategy.tsmom.roll
        warnings.simplefilter("ignore", DeprecationWarning)
        mb = B.build_bars(rows, contracts, m.root, name)
    mb.notes.update(note)
    return from_tl_bars(name, mb, rows), rows


def load(archive: str | None = None, *, log=print) -> Data:
    from strategy.tsmom import archive as A
    root, dataset = paths(archive)
    A.read_manifest(dataset)
    series, minutes, keys = {}, {}, {}
    es_rows = None
    for name in S.ORDER:
        if S.MARKETS[name].source == "tsmom":
            s, rows = tsmom_series(dataset, name)
            if name == "ES":
                es_rows = rows
            series[name] = check_training(s)
            log(f"{name}: {s.n} sessions {s.dates[0].date()} .. {s.dates[-1].date()}, {int(s.roll.sum())} rolls")
    for name in S.MINUTE_MARKETS:
        minutes[name] = M.load_minutes(root, name)
        log(f"{name} 1-minute: {len(minutes[name]):,} bars")
    s = check_training(M.series_from_minutes("NQ", minutes["NQ"]))
    series["NQ"] = s
    log(f"NQ: {s.n} sessions {s.dates[0].date()} .. {s.dates[-1].date()}, {int(s.roll.sum())} rolls (from 1-minute)")
    es_def, _ = A.load_definitions(dataset, "ES")
    par = M.es_parity(minutes["ES"], es_rows, es_def)
    for name in S.MINUTE_MARKETS:
        daily = M.utc_rows(minutes[name])
        k = (daily["instrument_id"].astype(str) if name == "NQ" else M.minute_contract_keys(daily, es_def))
        keys[name] = dict(zip(daily["date"], k))
    return Data({n: series[n] for n in S.ORDER}, par, minutes, keys)
