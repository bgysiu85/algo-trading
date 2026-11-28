#!/usr/bin/env python3
"""TURTLE-D1 runner (W15-0072). Training side only; reads E:\\Databento; writes to Claude outputs.

    python -m strategy.turtle_d1.run --parity       G1: the ES daily rebuild against ohlcv-1d
    python -m strategy.turtle_d1.run --preflight    G1 + G2: counts only, no P&L
    python -m strategy.turtle_d1.run --backtest --preflight-read
                                                    the training run, after Ben has read the pre-flight

Exit codes: 0 done | 2 refused flag | 3 G1 parity failed | 4 fewer than 150 triggers (NOT READ).
There is no holdout, --limit or market-narrowing option, and any attempt at one is refused.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from datetime import date
from pathlib import Path

from strategy.futbt import runner_common as RC
from strategy.turtle_d1 import data as D
from strategy.turtle_d1 import preflight as PF
from strategy.turtle_d1 import report as R
from strategy.turtle_d1 import spec as S

NARROWING = ("--limit", "--markets", "--market", "--holdout", "--spend", "--seen", "--from", "--to", "--start",
             "--end", "--years", "--year", "--first", "--last", "--symbols", "--draws")
PNL_FLAGS = ("--pnl", "--net", "--gross", "--run", "--backtest")


def refuse(argv) -> None:
    flags = [a.split("=")[0] for a in argv if a.startswith("--")]
    bad = [f for f in flags if f in NARROWING]
    if bad:
        sys.stderr.write(f"REFUSED: {bad} -- TURTLE-D1 runs on the whole training side, all five markets; there "
                         f"is no holdout, --limit or narrowing option ({S.REGISTRATION} sec 9, sec 14).\n")
        raise SystemExit(2)
    if "--preflight" in flags or "--parity" in flags:
        bad = [f for f in flags if f in PNL_FLAGS]
        if bad:
            sys.stderr.write(f"REFUSED: {bad} -- the pre-flight is counts only (sec 7.1).\n")
            raise SystemExit(2)


def main(argv=None, *, loader=D.load) -> int:
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    argv = list(sys.argv[1:] if argv is None else argv)
    refuse(argv)
    ap = argparse.ArgumentParser(description="TURTLE-D1 (training side only)", allow_abbrev=False)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--parity", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--backtest", action="store_true")
    ap.add_argument("--preflight-read", action="store_true", help="state that Ben has read the pre-flight")
    ap.add_argument("--archive", help="archive path (default: the program's futures archive)")
    ap.add_argument("--out", default=str(RC.OUT_DIR), help="output folder")
    a = ap.parse_args(argv)
    if a.backtest and not a.preflight_read:
        sys.stderr.write("REFUSED: the training run follows the pre-flight: run --preflight, read it, then add "
                         "--preflight-read.\n")
        return 2

    data = loader(a.archive)
    out = Path(a.out)
    today = f"{date.today():%Y%m%d}"

    if a.parity:
        text = "\n".join(PF.parity_lines(data.parity)) + "\n"
        t, j = RC.write_outputs(out, f"w15_0072_parity_{today}", text, data.parity)
        print(text)
        print(f"wrote {t}\nwrote {j}")
        return 0 if data.parity["passed"] else 3

    if not data.parity["passed"]:
        print("\n".join(PF.parity_lines(data.parity, max_misses=40)))
        print("STOP (exit 3): G1 parity failed. Explain the mismatch before anything else is read (sec 0 G1).")
        return 3

    rep = PF.run(data.series)
    if a.preflight:
        notes = {m: s.notes for m, s in data.series.items()}
        text = PF.render(rep, data.parity, notes)
        t, j = RC.write_outputs(out, f"w15_0072_preflight_{today}", text,
                                dict(preflight=rep, parity=data.parity, notes=notes))
        print(text)
        print(f"wrote {t}\nwrote {j}")
        return 4 if rep["not_read"] else 0

    if rep["not_read"]:
        print(f"NOT READ: {rep['triggers']} training triggers, fewer than {S.MIN_TRIGGERS} (sec 7.1). No P&L is computed.")
        return 4
    from strategy.turtle_d1 import study as ST
    res = ST.run(data.series, minutes=data.minutes, v0_keys=data.v0_keys)
    header = ["G1 ES parity: PASS (" + f"closes {100 * data.parity['pct_close']:.2f}%, "
              f"highs {100 * data.parity['pct_high']:.2f}%, lows {100 * data.parity['pct_low']:.2f}%)",
              f"G2 pre-flight: {rep['triggers']} triggers"]
    text = R.render(res, header)
    t, j = RC.write_outputs(out, f"w15_0072_backtest_{today}", text, ST.payload(res))
    csv = out / f"w15_0072_backtest_trades_{today}.csv"
    res["book"].trades.to_csv(csv, index=False)
    print(text)
    print(f"wrote {t}\nwrote {j}\nwrote {csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
