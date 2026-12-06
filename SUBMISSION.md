# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Himanshu Kalwar
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BAI10418
**GitHub Repository Link:** https://github.com/himanshukalwar555/yubi-challenge-23BAI10418
**Target Commit Hash:** c86aaa2 (code and docs frozen; final commit tagged submission)

## 1. Problem Definition
Price fixed-income instruments exactly from term sheets: schedules, day counts, business days, accrued interest,
price-yield both ways, risk, z-spreads and demand elasticity. Results must be convention-exact, deterministic,
and robust on large, messy portfolios.

## 2. Solution Approach with Use Case
**User flow:**
1. Provide term sheets (JSON), quotes (CSV), a zero curve and demand data, or use the seeded sample.
2. `make run`: validate → schedules and cash flows → batch yields, prices and risk → z-spreads → elasticity → invariant self-check.
3. Read `out/results.csv` (one row per quote; invalid rows flagged with a reason, never dropped) and `out/report.html`.

**Decision trade-offs:**
- An exact `Decimal` reference path plus a float64 vectorised path, proven to agree (PR-8).
- Own safeguarded Newton instead of SciPy: controlled failure modes, typed errors.
- "Price elasticity of demand" is modelled as constant-elasticity RFQ demand against price (OLS with a bootstrap
  CI). Bond price-yield elasticity (−ModDur·y) is also implemented.

## 3. User Interface Design
One-command CLI plus a static HTML report (summary, invariant PASS/FAIL table, results, error rows). No server.

## 4. System Architecture & Technical Approach
**Formulation:** Street convention `Dirty = Σ CF_k (1+y/f)^-e_k`. The exponents are notional coupon periods from
settlement (`e_k = w + k - 1` for regular bonds; stub periods are weighted by their ICMA length, D-002).
Annual, continuous and simple compounding are also supported. Accrued = `O·c·DCF(P,S)`, clean = dirty − accrued.
**Data structures / algorithms:** Frozen pydantic term sheets. Month arithmetic runs from the schedule anchor,
so month-end clamping cannot drift. The batch uses padded (N×K) arrays, where every mode is
`DF = exp(−p·L(y))`, so price, P′ and P″ come in one pass. A masked rtsafe solver runs per row. Accumulation is
column-wise, so results are identical for any chunk size or worker count.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed invariants:** all 42 INVARIANTS IDs map to tests; 342 tests pass. Examples: price↔yield round trip,
`clean+accrued==dirty` exactly, monotonicity, par at coupon, batch==scalar, chunk, permutation and process
invariance, byte-identical output across hash seeds.
**Edge / adversarial cases tested:** Feb-29 and 31st maturities, stubs, settlement on/after coupon dates and on
maturity, extreme yields, holidays on pay dates, amortizing bonds, and CLI-level bad rows (bad price, bad date,
NaN, unknown bond, invalid term sheet), which are flagged without affecting any other row.
**Zero-length 30/360 periods (D-004):** a whole period of length 0 is discounted in actual days (deliberate
QuantLib divergence). If only settlement→next flow is 0, the convention stands, as in QuantLib: yield
undefined (typed error), risk 0.
**Oracle:** QuantLib 1.36 on 2,000 ICMA bonds: price < 1e-8, accrued < 1e-9; 1 documented convention
difference. Run with `make test-oracle`.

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

Audit re-runs measured higher throughput on every metric; the table keeps committed, conservative figures.

## 7. Trade-Off Analysis & Scalability Limits
**Trade-offs:** Python over a compiled language (delivery risk vs latency); a static report over a live UI;
`Decimal` exactness bounded by a parity test rather than assumed.
**Bottlenecks at 10x & remediation:** Decimal `prepare` is 72% of batch time. Remedies: cache schedules by
term-sheet signature, parallelise `prepare`, bucket rows by cash-flow count, compile schedule code if needed.
**Known limitations:** CI property tests are derandomized (fresh seeds run in audit); base images pinned by tag,
not digest; the solver accepts extreme negative yields; the report's isolation check counts engine errors only. End-to-end ≈9 ms/row because the self-check re-prices the batch; container runs as root; spreadsheet formula prefixes in ids are not neutralised.

## 8. AI Assistance Audit Log
**Tools:** Claude (chat) and Claude Code (Opus 5.5). Full log: `AI_LOG.md` (AI-001 to AI-008).
**Flawed-AI instance (diagnosis & fix):** AI-008. Fixing a zero-coupon 30/360 bug (AI-004), the AI applied the
actual-days fallback whenever settlement→maturity had zero day-count length, contradicting the whole-period
rule of AI-003, so a zero and an identical fixed 0% bond priced differently. A widened property test surfaced the dates;
a zero-vs-fixed QuantLib comparison exposed it; the rule was narrowed and a consistency test added.
