# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Himanshu Kalwar
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BAI10418
**GitHub Repository Link:** https://github.com/himanshukalwar555/yubi-challenge-23BAI10418
**Target Commit Hash:** see submission message / tag `submission`

<!-- DRAFT written by Claude Code overnight (2026-12-06 ~04:00 IST) from measured numbers; the author must review,
     edit into their own words before submitting (D-001/D-002 decided 2026-12-06). HARD LIMIT: 800 words (make wordcount). -->

## 1. Problem Definition
Price fixed-income instruments exactly from their term sheets: schedules, day counts, business days, accrued
interest, price-yield in both directions, and risk. Also price off a zero curve (z-spread) and model demand
elasticity. Results must be correct to the last convention, deterministic, and fast on large, messy portfolios.

## 2. Solution Approach with Use Case
**User flow:**
1. Provide term sheets (JSON), quotes (CSV), a zero curve and demand data, or use the seeded sample.
2. `make run`: validate → schedules and cash flows → batch yields, prices and risk → z-spreads → elasticity → invariant self-check.
3. Read `out/results.csv` (one row per quote; invalid rows flagged, never dropped) and `out/report.html`.

**Decision trade-offs:**
- An exact `Decimal` reference path plus a float64 vectorised path, proven to agree (PR-8).
- Our own safeguarded Newton instead of SciPy: full control of failure modes, typed errors.

## 3. User Interface Design
A one-command CLI with a static HTML report (summary, invariant PASS/FAIL table, results, every error row).
No server, so nothing can crash at evaluation.

## 4. System Architecture & Technical Approach
**Formulation:** Street convention `Dirty = Σ CF_k (1+y/f)^-e_k`. The exponents are notional coupon periods from
settlement (`e_k = w + k - 1` for regular bonds; stub periods are weighted by their ICMA length, D-002).
Annual, continuous and simple compounding are also supported. Accrued = `O·c·DCF(P,S)`, clean = dirty − accrued.
**Data structures / algorithms:** Frozen pydantic term sheets. Month arithmetic is always computed from the
schedule anchor, so month-end clamping cannot drift. ICMA reference periods lie on the bond's own grid. The batch
uses padded (N×K) arrays, where every mode is `DF = exp(−p·L(y))`, so price, P′ and P″ come in one pass. A masked
rtsafe solver runs per row. Accumulation is column-wise, so results are identical for any chunk size or worker count.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed invariants:** all 42 INVARIANTS IDs map to tests (all run, none skipped). A traceability test
fails if any ID or adversarial row loses its test. Examples: price↔yield round trip (1e-12), `clean+accrued==dirty` exactly
(20-dp quantisation), monotonicity, par at coupon, batch==scalar, chunk, permutation and process invariance,
and output identical under different PYTHONHASHSEED values.
**Edge / adversarial cases tested:** Feb-29 and 31st maturities, stubs, settlement on/after coupon dates and on maturity,
yields −2%…950%, zero-length 30/360 periods, holidays on pay dates, amortizing bonds with a balloon, and one bad
row in a large batch. QuantLib 1.36 oracle on 2,000 ICMA bonds: price < 1e-8, accrued < 1e-9; 1 documented
convention difference.

## 6. Empirical Benchmarks & Performance Metrics
Environment: AMD Family 25, 12 logical cores, 7.3 GB RAM, Windows 11, Python 3.12.7, NumPy 2.1.3, seed 99, N = 2,000
(avg 38.7 flows/bond). Source: `docs/benchmarks/`.
| Metric | Value |
|---|---|
| Scalar Decimal (yield solve) | 64 bonds/s; p50 5.7 ms, p99 117 ms |
| Batch, 1 / 4 processes | 616 / 800 bonds/s |
| Vector kernels only | 4,558 bonds/s |
| Float vs Decimal (10,000 bonds) | rel ≤ 1e-9 |
| Cold `make run`, fresh clone | 111.7 s |
| Test coverage | 97% |

## 7. Trade-Off Analysis & Scalability Limits
**Trade-offs:** Python over a compiled language (delivery risk vs latency); a static report over a live UI;
`Decimal` exactness bounded by a parity test rather than assumed.
**Bottlenecks at 10x & remediation:** Decimal `prepare` is 72% of batch time. Remedies: cache schedules by
term-sheet signature, run `prepare` in worker processes, bucket rows by cash-flow count to cut padding, and move
the schedule code to a compiled kernel if needed.

## 8. AI Assistance Audit Log
**Tools:** Claude (chat) for design; Claude Code (Opus 5.5) for implementation and tests. See `AI_LOG.md`.
**Flawed-AI instance (diagnosis & fix):** AI-003. The pricer raised an error on a valid 1-day 30/360 bond
because its period has day-count length 0 (Jan-30..Jan-31). Hypothesis found it. The remaining fraction now
falls back to actual days, and a regression test guards it.
