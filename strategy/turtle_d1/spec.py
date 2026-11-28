#!/usr/bin/env python3
"""Every fixed value of TURTLE-D1, from docs/research/REGISTERED_turtle_d1.md.

A change here is an amendment to that file (PRE-RUN or POST-RUN), or it is a new hypothesis (sec 11).
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass

REGISTRATION = "docs/research/REGISTERED_turtle_d1.md"
BOARD = "W15-0072"
CANDIDATE = "TURTLE-D1"
LEDGER = "holdout_turtle_d1.json"

# --- sec 3: the rule ----------------------------------------------------------
ENTRY_LEN = 20
TRAIL_LEN = 10
ATR_LEN = 20
STOP_ATR = 2.0
MIN_PRIOR_BARS = 21                    # sec 2 "warm-up"

# --- sec 9 / sec 10: windows --------------------------------------------------
TRAIN_FIRST = "2010-06-06"
TRAIN_LAST = "2021-12-31"
SECOND_HALF_FROM = "2016-01-01"

# --- sec 7.1 / sec 10: thresholds ---------------------------------------------
MIN_TRIGGERS = 150                     # pre-flight stop rule
MIN_CLOSED = 150                       # criterion 10
PREFLIGHT_LOCKOUT = TRAIL_LEN          # Amendment A: "one at a time" without reading an exit
STOP_DIST_YEARS = (2010, 2016, 2021)
N_BOOT = 2_000
BOOT_SHARE = 0.95
BOOT_SEED = zlib.crc32(b"TURTLE-D1")
MAX_YEAR_SHARE = 0.50
MAX_MARKET_SHARE = 0.60
GRID_ENTRY = (15, 20, 25)
GRID_TRAIL = (7, 10, 13)
GRID_MIN_POSITIVE = 6
PF_ALARM = 3.0

# --- sec 8.1: random long entries ---------------------------------------------
N_DRAWS = 1_000

# --- sec G1: ES parity ---------------------------------------------------------
PARITY_CLOSE_PCT = 0.99
PARITY_HILO_PCT = 0.98

# --- sec 12: account view (reported only) -------------------------------------
ACCOUNT_STARTS = (22_129.0, 100_000.0)
ACCOUNT_RISKS = (0.01, 0.02)

# --- sec 5: costs. L0 = none (reference), L1 = fee, L2 = fee + 1 tick (SCORED), L3 = fee + 2 ticks
LEVELS = ("L0", "L1", "L2", "L3")
LEVEL_TICKS = {"L0": 0, "L1": 0, "L2": 1, "L3": 2}
LEVEL_CHARGES_FEE = {"L0": False, "L1": True, "L2": True, "L3": True}
SCORED = "L2"


@dataclass(frozen=True)
class Contract:
    name: str
    mult: float                        # $ per 1.00 of quoted price
    tick_usd: float
    fee: float                         # all-in fee per contract per side

    @property
    def tick(self) -> float:
        return self.tick_usd / self.mult

    def cost_per_side(self, level: str) -> tuple[float, float]:
        """(fee, slippage) in $ for one side."""
        fee = self.fee if LEVEL_CHARGES_FEE[level] else 0.0
        return fee, LEVEL_TICKS[level] * self.tick_usd


@dataclass(frozen=True)
class Market:
    name: str
    micro: Contract                    # the scored vehicle (sec 2)
    full: Contract                     # reported beside it
    source: str                        # "tsmom" (ohlcv-1d archive) or "w16_1m" (NQ.v.0 rebuild)


# sec 5 (MGC, SIL, GC, SI: Amendment A, rates read 2026-11-28)
MARKETS: dict[str, Market] = {m.name: m for m in (
    Market("NQ", Contract("MNQ", 2.0, 0.50, 0.62), Contract("NQ", 20.0, 5.00, 2.26), "w16_1m"),
    Market("ES", Contract("MES", 5.0, 1.25, 0.62), Contract("ES", 50.0, 12.50, 2.26), "tsmom"),
    Market("CL", Contract("MCL", 100.0, 1.00, 0.77), Contract("CL", 1_000.0, 10.00, 2.37), "tsmom"),
    Market("GC", Contract("MGC", 10.0, 1.00, 0.97), Contract("GC", 100.0, 10.00, 2.52), "tsmom"),
    Market("SI", Contract("SIL", 1_000.0, 5.00, 1.37), Contract("SI", 5_000.0, 25.00, 2.52), "tsmom"),
)}
ORDER: tuple[str, ...] = tuple(MARKETS)
INDEX_PAIR = ("NQ", "ES")
METALS_PAIR = ("GC", "SI")
MINUTE_MARKETS = ("NQ", "ES")          # sec 3.3 / sec 6: the 1-minute archive covers these
