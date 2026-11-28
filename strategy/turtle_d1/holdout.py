#!/usr/bin/env python3
"""TURTLE-D1 holdout (gate G3). REGISTERED_turtle_d1.md sec 9.

    training 2010-06-06 -> 2021-12-31 | holdout 2022-01-03 -> 2025-09-22, own ledger
    holdout_turtle_d1.json, SPENT ONCE, only if TURTLE-D1 passes sec 10, in one run.

    D:\\Trading\\.venv\\Scripts\\python.exe -m strategy.turtle_d1.holdout --status

The shared strategy.futbt.holdout.Holdout refuses --limit / narrowing flags and every other line's
ledger by name. EXTRA_REFUSED adds the ledgers its own lists do not carry.

There is deliberately no holdout RUNNER yet: every loader in this package cuts at the training side.
One is written only if the training run passes, as its own step.
"""
from __future__ import annotations

from strategy.futbt.holdout import Holdout, HoldoutRefused  # noqa: F401
from strategy.turtle_d1 import spec as S

EXTRA_REFUSED = frozenset({"holdout_otf_gate.json", "holdout_va80.json", "holdout_w16_owa.json",
                           "w16_dvp_forward_ledger.json"})

H = Holdout("TURTLE-D1", S.LEDGER, S.CANDIDATE, S.REGISTRATION)
H.refused = H.refused | EXTRA_REFUSED


def split_dates(dates, **kw):
    return H.split_dates(dates, **kw)


def load_for(path) -> None:
    H.load_for(path)


def training_only(dates) -> list[str]:
    """The training side of `dates` (the one split every loader in this package goes through)."""
    return H.split_dates(dates)[0]


def main(argv=None) -> int:
    return H.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
