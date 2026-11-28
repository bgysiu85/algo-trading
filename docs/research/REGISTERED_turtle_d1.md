# REGISTERED — W15 TURTLE-D1: Turtle 20-day breakout, long only, daily bars (NQ, ES, CL, GC, SI)

**Written before any code for these rules exists, and before any return from them has been seen on our data.**
`PROGRAM_INDEX` §2.4: a hypothesis is registered before it is run. Amendments are marked **PRE-RUN** or
**POST-RUN**. A rule or threshold changed after seeing a result is a new hypothesis and spends from §11.

**Board:** Algo Trading `5031413876`, item **W15-0072** (`2923073775`). Subitems on `5031415830`: **1 = this file**;
2 = build + count-only pre-flight; 3 = Ben runs; 4 = Result doc; 5 = Bitcoin only if it passes.
**Source:** W15-0071 review of Revelio, "He turned $400 into $200M, so I stole his Strategy"
(`claude/w15_0071_turtle_breakout_review_RESULT_20261128.md`). The rules are his simplification of Curtis Faith's
published Turtle System 1.
**Engine:** the W15 daily plumbing used by TL-v0 / TL-v1 / Crudele / Breit-cap (`strategy/futbt/`: loading, TSMOM roll
rule with Amendment C, difference back-adjustment, held-contract P&L), plus the NQ daily series §2 adds.
**Chat:** registered by Claude Code (Opus); build in the Build & test chat.

**Ben's decisions (his multiple-choice picks):**
- 2026-11-28, W15-0071: **"A · Staged test (Recommended)"**: owned data first, against buy-and-hold and random long
  entries; Bitcoin only if it passes.
- 2026-11-28, this file: **"NQ, ES, CL, GC, SI (Recommended)"**: one five-market scored book. Gold and silver are
  already in the owned daily archive; Bitcoin is not and stays in sub 5.

---

## In plain terms

Every evening, for five futures markets (Nasdaq, S&P 500, crude oil, gold, silver), we note the highest high of the
last 20 days. If price trades above it the next day, we buy one micro contract. We get out at whichever comes first:
a fixed stop 2 "average daily ranges" (ATR) below the entry, or the lowest low of the last 10 days, which moves up as
the trend runs. There is no target and no shorting. We charge IBKR's real fees plus slippage on every fill, and roll
costs when a contract expires. The test runs on mid-2010 to 2021 data. To pass, it has to make money in both halves of
that period and beat **random long entries using the same stops**. That checks whether the breakout timing adds
anything beyond just being long in markets that went up. It also has to give more profit per dollar of drawdown than
simply holding the five markets. If it passes everything, it gets one look at the locked 2022–2025 data.

---

## Prior evidence on our own data (disclosed before the run)

- **Donchian 20/10 has already been run here, on daily bars**, as the C1 control of TL-v0 and TL-v1. Those runs used
  12 markets (ES, RTY, CL, NG, 6A, 6B, 6E, 6J, GC, SI, HG, MTN), **both sides**, close-based entry and exit, 1% risk
  per trade. In TL-v0 (`claude/w15_0014_tl_v0_RESULT_20260928.md`) it was small and positive overall but **lost
  ($2,612) from 2016-03-22 to 2021-12**, after +$1,765 before. In TL-v1 it was **($847) at mid on 1,175 trades**.
- **Long-only NQ entries have been beaten by random long entries before** (W16-0008, TMB-NQ: random longs beat it in
  95% of 1,000 draws).
- **What differs here:** long only; five markets, three of which rose strongly in 2010–2021 (NQ, ES, GC early);
  intrabar stop entry and stop exits instead of closes; a 2-ATR fixed stop alongside the 10-day low. **None of these
  differences has been tested on our data.**
- The video's own test (≈2015–2026, CFDs) overlaps our holdout years. Its headline numbers are on record in the W15-0071
  review. Nothing in this file is set from them.

---

## 0. PRE-RUN GATES — no P&L is computed until every row is true

| # | Gate | Why it blocks |
|---|---|---|
| **G1** | **Data.** ES, CL, GC, SI from the TSMOM daily archive (GLBX.MDP3 `ohlcv-1d`, passed for TL-v0). **NQ is not in that archive:** build NQ daily bars from the W16 NQ `ohlcv-1m` archive (`NQ.v.0`, 2010-06-06 →) on the **same UTC-day convention as `ohlcv-1d`, Sunday stubs folded into Monday** (as TL-v0's caveat records). **Parity check:** rebuild **ES** daily from the W16 ES 1-min archive the same way and compare with ES `ohlcv-1d` on the training side. Pass = closes within 1 tick on ≥ 99% of days, and highs/lows within 1 tick on ≥ 98%, every miss listed. Below that, stop until the mismatch is explained. | NQ comes from a different source than the other four. The ES check proves the rebuild matches the archive. |
| **G2** | **Pre-flight, no P&L** (§7.1). The runner refuses P&L in this mode. | Enough trades to read before any profit is seen. |
| **G3** | **Holdout cut and enforced in code** (§9): own ledger `holdout_turtle_d1.json`, mutation-tested. | `PROGRAM_INDEX` §2.5. |
| **G4** | **Look-ahead guards tested** (§7.2), each by a test that a one-bar shift breaks. | Levels for day *t* must use bars ≤ *t* − 1 only. |
| **G5** | **Costs:** the IBKR micro rows in §5. **MGC and SIL fees are read live from IBKR's futures commission and exchange-fee pages and written into §5 as a PRE-RUN amendment** before any P&L. The other three rows are as W15-0033 / OWA-v0. | Two fee rows are not yet confirmed. |

---

## 1. The hypothesis, in one sentence

**On daily bars of NQ, ES, CL, GC and SI, buying one micro contract on a stop at the prior 20-day high and exiting at
the higher of a fixed 2 × ATR(20) stop and the prior 10-day low makes money after IBKR fees plus one tick per fill and
roll costs on 2010-06 → 2021-12, in both halves; beats the p95 of random long entries with the same exits; and earns
more net per dollar of maximum drawdown than holding one micro of each market throughout.**

---

## 2. Markets, bars, contracts

| Element | Registered rule |
|---|---|
| Markets | **NQ, ES, CL, GC, SI**: one book, five sleeves, at most one position per market. |
| Scored vehicle | **1 micro per signal**: MNQ ($2/pt), MES ($5/pt), MCL ($100/$1), MGC ($10/$1), SIL ($1,000/$1). P&L = held full contract's point move × micro multiplier, so a micro's history exists before it listed (MNQ/MES 2019, MCL 2021, MGC/SIL earlier). Full-contract figures are reported beside it. |
| Bars | Daily, UTC-day convention (§G1). A daily bar is knowable at its close. All levels for day *t* are computed from bars ≤ *t* − 1. |
| Signal series | Difference back-adjusted series (as TL-v0). Highs, lows and ATR come from it, so a roll gap cannot create a false breakout. |
| Trade prices | Always the **held contract's real prices**. Roll rule: **TSMOM roll rule incl. Amendment C** for ES/CL/GC/SI (GC/SI hold only traded months and exit before first notice day). For NQ: the contract held by `NQ.v.0`. **A position open across a roll is closed on the old contract and reopened on the new one at that day's open, charged a full round trip.** The stop levels carry over in back-adjusted terms. |
| Warm-up | A market is tradable once it has ≥ 21 prior daily bars (20-day high, ATR(20), 10-day low). |
| Account | Headline is fixed 1 micro, no compounding. Account view (§12) is reported only. |

---

## 3. The rule (long only)

### 3.1 Levels, computed after the close of day *t* − 1 and used on day *t*

| Name | Definition |
|---|---|
| **H20** | highest high of days *t*−20 … *t*−1 |
| **L10** | lowest low of days *t*−10 … *t*−1 |
| **ATR20** | Wilder average (weight 1/20) of true range, through day *t*−1 (as Pine `ta.atr(20)`) |

### 3.2 Entry

| # | Rule |
|---|---|
| Trigger | Flat in that market, and day *t*'s high ≥ H20 (rounded up to the market's tick). |
| Fill | If day *t* opens ≥ H20: fill at the **open** (gap). Otherwise fill at **H20**. |
| Fixed stop | **S_fix = fill − 2 × ATR20** (ATR20 as of *t*−1), rounded down to a tick. **Never moves.** |
| Re-entry | After an exit on day *x*, the market may enter again from day *x* + 1 on any new trigger. No skip rule. |

### 3.3 Exit

| # | Rule |
|---|---|
| Active stop | On each day *d* after the entry day: **stop_d = max(S_fix, L10_d)**. It may rise or fall with L10, but never sits below S_fix. (This is the video's "whichever is closer". It is the original Turtle exit, not a ratchet.) |
| Entry day | Only S_fix applies (L10 on the entry day is below the breakout by construction). **A daily bar cannot show whether its low came before or after the fill.** If the entry day's low ≤ S_fix, the trade is **stopped at S_fix that day (worst case)**, and the count is reported. For NQ and ES, the 1-min archive resolves the order; the resolved figure is reported beside it, never scored. |
| Stop fill | Day opens ≤ stop → fill at the **open**. Otherwise low ≤ stop → fill at the **stop**. |
| No target | No target, no time stop. Open trades at the end of training are marked at the last close and counted as open. |

---

## 4. What the build adds

`strategy/turtle_d1/` (new): the NQ daily rebuild and the ES parity check (G1); H20/L10/ATR20 on the back-adjusted
series; the entry/exit state machine per market; roll handling per §2; the IBKR micro cost table (G5); controls (§8);
grid (§8.3); pre-flight mode; `holdout_turtle_d1.json`. Reuse `strategy/futbt` loading and roll code unchanged. Its
existing tests must stay green.

---

## 5. Costs (IBKR, per side, 1 micro; every fill is a stop, open or roll fill, so every side pays ticks)

| Micro | All-in fee | Tick value | L1 (fee) | **L2 (fee + 1 tick)** | L3 (fee + 2 ticks) |
|---|---|---|---|---|---|
| MNQ | $0.62 | $0.50 | $0.62 | **$1.12** | $1.62 |
| MES | $0.62 | $1.25 | $0.62 | **$1.87** | $3.12 |
| MCL | $0.77 | $1.00 | $0.77 | **$1.77** | $2.77 |
| MGC | $0.97 | $1.00 | $0.97 | **$1.97** | $2.97 |
| SIL | $1.37 | $5.00 | $1.37 | **$6.37** | $11.37 |

A roll is two extra sides (close old, open new) at the same rate. **L2 is the scoring level.** L0 (no costs) is
printed for reference only. Full-contract rows (reported): NQ $2.26 / ES $2.26 / CL $2.37 / GC $2.52 / SI $2.52 fee.
MGC, SIL, GC and SI: Amendment A.

---

## 6. Scored and reported books

**One scored book: TURTLE-D1** (five markets, long only, 1 micro, L2).

Reported, never scored:
- each market alone;
- **long + short** (the original Turtle; short = mirror with L20/H10 swapped);
- **System 1 skip rule** (skip a breakout if the previous breakout signal in that market would have been a winner,
  tracked on paper);
- **flat 16:30 → re-enter 18:00 New York** on **NQ and ES only** (1-min archive). Re-entry only if price is still
  above the active stop. Expected to cost more on futures, which have no swap to save.
- the **entry-day order resolved by 1-min** on NQ/ES (§3.3);
- **index pair only** (NQ + ES) and **metals pair only** (GC + SI).

---

## 7. Before the backtest — no P&L in this section

### 7.1 Pre-flight (G2), training side only

Per market and year: tradable days, triggers, gap fills vs level fills, roll events while in a trade (estimated from
the trigger dates and the roll calendar, no exit read), and **S_fix distance in $ per micro** (median, p90, max) in
2010, 2016 and 2021. Also the share of days with a trigger pending in more than one market at once (concentration),
the warm-up start per market, and the G1 parity table. **No exit price is read**; trade counts are trigger counts
under "one at a time" and will differ from the real count.
**Stop rule:** fewer than **150** training triggers across the book → NOT READ, back to Ben before any P&L.

### 7.2 Look-ahead guards (G4) — each proven by a test that a one-bar shift breaks

- H20, L10 and ATR20 used on day *t* contain no value from day *t*. A test that includes day *t*'s high in H20 must
  break.
- S_fix uses ATR20 as of *t* − 1, fixed at entry.
- The stop used on day *d* is set from bars ≤ *d* − 1.
- Back-adjustment at day *t* uses only rolls ≤ *t*. A test adds a later roll, and earlier signals must not change.
- Gap rules: a test bar opening above H20 fills at the open; a test bar opening below the stop fills at the open.
- Holdout refusal (§9) mutation-tested, incl. `--limit` and every narrowing flag; every other line's holdout file is
  refused by name.

---

## 8. Controls and grid

### 8.1 Scored control — C-RL random long entries (1,000 seeded draws)

Seed `np.random.default_rng([zlib.crc32(str(d).encode()), zlib.crc32(b"TURTLE-D1")])`. For each market and calendar
year, the same number of entries as TURTLE-D1 made there. Each entry is at the **open of a uniformly random day on
which that market is flat** (in the draw's own book), with S_fix = open − 2 × ATR20, the same L10 trail, the same
fills, rolls and costs. Report p5 / p50 / p95 of net at L2. **TURTLE-D1 must beat p95.** This holds the markets,
side, count and exits fixed, so the only difference is breakout timing.

### 8.2 Scored comparison — B&H buy and hold

1 micro of each market held long through the whole training side, rolled per §2, with costs. **Criterion: TURTLE-D1's
net ÷ its max drawdown > B&H's net ÷ B&H's max drawdown** (both in $, at L2). Also reported: **exposure-matched B&H**
= B&H net × TURTLE-D1's share of market-days in a position, per market.

### 8.3 Neighbour grid — 9 cells, net at L2, training side

Entry lookback {15, **20**, 25} × trail lookback {7, **10**, 13}. The 2 × ATR stop is held at 2. Registered values
in bold. This is a robustness check, not a search, and no grid cell can replace the registered rule.

---

## 9. The holdout

- **Training: 2010-06-06 → 2021-12-31** (the W15 daily cut, as TL-v0 / Crudele / Breit-cap).
- **Holdout: 2022-01-03 → 2025-09-22** (the daily archive's common end). NQ 1-min bars after 2025-09-22 are not used.
- Own ledger **`holdout_turtle_d1.json`**. **Spent once, only if TURTLE-D1 passes §10**, in one run.
- **Holdout bar** (L2, 1 micro): net > $0; net ÷ max drawdown ≥ one third of training's; beats C-RL p95 re-run on the
  holdout; net > $0 at L3.
- **Disclosed:** the video's claimed results cover 2015–2026, which includes our holdout years. No daily bar from 2022
  on has been read by this study.

---

## 10. The bar to clear — TURTLE-D1, training side, 1 micro, L2

Passes only if all hold:

1. Net > $0.
2. **Both halves net > $0: 2010-06 → 2015-12 and 2016-01 → 2021-12.**
3. Net > $0 after dropping the best calendar year.
4. No single calendar year supplies more than 50% of net, and **no single market supplies more than 60%**.
5. **Bootstrap by calendar month** (2,000 seeded resamples): net > 0 in ≥ 95% (one scored book).
6. Net > **C-RL p95** (§8.1).
7. Net ÷ max drawdown > **B&H's** (§8.2).
8. Net > $0 at **L3**.
9. At least **6 of 9** grid cells (§8.3) net > $0.
10. At least **150** closed trades. Fewer → NOT READ, not failed.

**Failing 6 or 7 closes the study, whatever else passes.** A trend-follower lives on a few large winners, so there is
deliberately no "drop the best 1% of trades" test. Criterion 3 does that job by calendar year.
**Profit-factor alarm** (W11-0034): a training profit factor above 3 is treated as a likely bug and audited before
the Result doc.

---

## 11. Multiplicity budget

**One scored book.** After the result, this line may register **two** further hypotheses (e.g. long + short, the skip
rule, a different market set). A third needs a reason that does not begin with a result. Its own budget, not charged
to TL, CHOCH-4H or any W16 line.

---

## 12. What every run must emit — in dollars and actual trades

At L1 / L2 / L3, per 1 micro (full contract beside it), for the book and each market: trades, wins / losses, win rate,
gross, costs (fees, slippage, rolls shown apart), net, average win, average loss, largest win, largest loss, worst
losing run, worst month, max drawdown $, average days held, exit reasons (S_fix / L10 / entry-day worst case / roll
re-entry), every calendar year, both halves; C-RL p5/p50/p95; B&H and exposure-matched B&H; the 9-cell grid; bootstrap
share; all reported books (§6); **20 sample trades** (every 1/20th: market, contract, entry date and price, fill type,
S_fix, exit date and price, reason, days held, net $). Negatives in brackets.
**Account view (reported only):** start $22,129 and $100,000, risk **1% and 2% of the high-water mark** per trade on
S_fix distance, whole micros (zero = skip, counted). Show ending equity, max drawdown % and skipped trades.
**Nothing is ranked.**

---

## 13. Ways this could go wrong — and a prediction

- **Drift.** NQ and ES rose for most of 2010–2021. Any long rule makes money there. C-RL and B&H exist to catch exactly
  this.
- **Few trades per market** (on the order of 5–10 a year each). The result rests on a handful of trends. Criteria 3
  and 4 guard this.
- **Daily-bar order on the entry day.** The worst-case rule understates results a little. The NQ/ES 1-min resolution
  shows by how much.
- **Rolls on multi-week holds** add costs and re-entry gaps, mostly on CL (monthly) and GC/SI.
- **Correlation:** NQ with ES, GC with SI. The book is closer to three bets than five.
- **Prior record** (above): Donchian 20/10 both ways lost after 2016 on our 12-market archive.

**Prediction, written now:** TURTLE-D1 is net positive at L2 (driven by NQ and ES), but it **fails criterion 6**:
random long entries with the same exits do about as well. It probably also fails criterion 2 (CL and SI drag the
2016–2021 half). Gold carries 2010–2011 and gives it back. If it passes C-RL, that would be the first breakout-timing
edge this project has measured on daily bars.

---

## 14. Registered as NOT to be done

- Promoting a reported book (long + short, skip rule, flat-overnight, a single market, a pair) or a grid cell after a
  result.
- Changing 20 / 10 / 2 × ATR(20), the market list, the roll rule or the entry-day worst case after a result.
- Adding a trend filter, volatility filter, pyramiding or a target after a result. That spends from §11.
- Quoting gross, L1, full-contract figures, the account view, profit factor or win rate alone as the headline.
- Reading the holdout for a failed book, twice, or with `--limit` or any narrowing flag.

---

## Amendment A (PRE-RUN, 2026-11-28, build step) — fees (G5) and the choices the text above leaves open

Written with the build, **before the parity report, the pre-flight or any P&L was produced on real data**.

### A.1 Fees (G5), read 2026-11-28

| Contract | IBKR commission (≤ 1,000 / month) | Exchange fee, non-member | Regulatory + NFA | All-in per side |
|---|---|---|---|---|
| MGC | $0.25 | $0.70 | $0.02 | **$0.97** |
| SIL | $0.25 | **$1.10** | $0.02 | **$1.37** |
| GC | $0.85 | $1.65 | $0.02 | **$2.52** |
| SI | $0.85 | $1.65 | $0.02 | **$2.52** |

- Commission: `interactivebrokers.com/en/pricing/commissions-futures.php` (US, USD; MGC and SIL are listed with the
  micros). MGC, GC, SI exchange fees: `interactivebrokers.com/en/accounts/fees/COMEX.php`.
- **SIL is not listed on IBKR's COMEX fee page.** Its $1.10 is CME Group's Non-Member Fee Finder (SIL, Globex).
  `strategy/futbt/costs_ibkr.py` assumed $0.97 all-in for SIL in W15-0033; that file is not changed here.
- Regulatory: IBKR's COMEX page prints $0.01; $0.02 is kept so all five rows follow the W15-0033 convention
  ($0.01 higher per side than the page).

### A.2 Bars and rolls

1. **Roll day** = the first session on which the new contract is the one held. The old contract is sold at its open
   that day and the new one bought at its open. If the old contract printed no bar that day, or the new one's bar is
   carried, the roll is booked at the previous close (TL-v0's way) and counted.
2. If the stop is also reached at that open, the position is rolled and then closed: all sides are charged.
3. **NQ** (`NQ.v.0` holds one contract at a time): the roll gap is the new contract's first 1-minute open minus the old
   contract's last 1-minute close. On a Monday switch the old contract's Sunday stub is dropped by the fold rule and
   the new contract has none, so a stop reached only in that stub is not seen.
4. **G1** compares the ES rebuild with `ohlcv-1d` on the same contract and the same day, both folded. A rebuilt day
   with no archive row for its contract counts as a miss.

### A.3 Counting and controls

1. **Pre-flight "one at a time" without an exit:** a counted trigger blocks the next **10 sessions** of that market.
   The 150 stop rule applies to this count. Rolls "while in a trade" are the rolls inside those windows. Raw trigger
   days are shown beside it.
2. **C-RL:** per market, years in order. With *m* entries still to place in a year, *m* distinct flat sessions are
   drawn and the earliest is taken; after its exit the rest are drawn again. A draw places fewer only when a year runs
   out of flat sessions, and the average shortfall is printed.
3. **B&H** is bought at the first training session's open (before the 21-bar warm-up) and marked at the last close.
4. A trade open at the end of training (and B&H) is marked at the last close **and charged the closing side**.
5. **Bootstrap** seed: `crc32(b"TURTLE-D1")`, months of the whole training calendar.

### A.4 Reported books

1. **Long + short:** one position per market. If both sides trigger on one bar: the side the bar opened through,
   else the level nearer the open, else long.
2. **Skip rule:** a trade of the take-every-breakout book is skipped when the previous one in that market was positive
   before costs.
3. **Entry-day order by 1-minute:** stopped if a low reaches S_fix in the entry minute or later. A gap fill needs no
   check. ES days where the minute contract is not the held one stay worst case ("unresolved").
4. **Flat overnight:** an overlay on the scored trades (entries unchanged). Sell at the last minute before 16:30, buy
   back at the first minute from 18:00 if that price is above the active stop, otherwise the trade ends at the 16:30
   price. Two extra sides per night. Nights without usable minutes are left as held, and counted.
5. **Account view:** size from the high-water mark as of the previous session; zero micros = skipped.

---

## Next steps (board, W15-0072)

- **Sub 1 — Claude Code (Opus · Medium):** this file. Done 2026-11-28.
- **Sub 2 — Build & test chat (Sonnet · High):** `strategy/turtle_d1/` per §4; G1 NQ rebuild and ES parity; G5 fee
  amendment (MGC, SIL); controls C-RL and B&H; grid; pre-flight mode; `holdout_turtle_d1.json`; a test for every §7.2
  guard. It then posts Ben's run commands on sub 3. Ben commits this file with the build.
- **Sub 3 — Ben (PC):** tests, the G1 parity report, the pre-flight (G2); then the training backtest once the
  pre-flight has been read.
- **Sub 4 — Research & spec chat (Sonnet · Medium):** Result doc and artifact page against §10.
- **Sub 5:** Bitcoin (MBT) only if TURTLE-D1 passes. Note that CME bitcoin futures start in Dec 2017 (micro in May
  2021), so Bitcoin can only be added on a shorter history and needs its own registration.
- Related: W15-0071 (review), W15-0014 / W15-0020 (Donchian C1 on daily), W16-0008 (random-long lesson), W15-0068
  (CHOCH-4H).
