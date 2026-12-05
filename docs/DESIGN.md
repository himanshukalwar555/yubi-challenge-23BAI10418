# DESIGN.md — Architecture, formulation, tech stack

## 1. Goal
A deterministic, high-throughput bond pricing engine driven entirely by a **term-sheet schema**: dates/conventions in -> cash-flow schedule -> price/yield/risk out, plus market-data (curve) pricing and a demand-elasticity module. Correctness first (exact conventions), then throughput.

## 2. Tech stack (and why)
| Choice | Why | Alternative rejected |
|---|---|---|
| **Python 3.12** | 16-hour build window; NumPy vectorisation gives high throughput; easiest to defend live | Rust/C++: faster runtime but too slow to build safely in the window |
| **NumPy 2.1.3** | Vectorised (N x K) batch pricing; the only heavy numeric dep | pandas (not needed), SciPy (own safeguarded Newton is ~40 lines and fully defensible) |
| **Pydantic v2** | Strict, fast validation of term sheets and adversarial input; JSON schema for free | dataclasses + hand validation (more bugs) |
| **`decimal.Decimal`** | Exact reference path for money amounts and rounding conventions | float-only (cannot prove exact parity) |
| **pytest + Hypothesis** | Property-based testing = empirical proof of invariants | example-only tests |
| **ruff + mypy --strict** | Enterprise-grade maintainability signal | none |
| **uv + `uv.lock` + Docker (python:3.12.7-slim-bookworm)** | Fully reproducible build; one command | pip + requirements (weaker pinning) |
| **argparse CLI + static HTML report** | No server = nothing to crash at evaluation; UI is a readable report | Streamlit/FastAPI (extra deps, runtime risk) |
| **QuantLib (dev-only oracle)** | Independent reference to prove numerical parity | using it in engine (kills the "built it" story) |

## 3. Domain formulation
Notation: settlement `S`; future cash flows `CF_k` on dates `d_k > S` (k=1..n); previous coupon date `P <= S`, next `N = d_1`; frequency `f`; coupon rate `c`; outstanding `O`; day-count fraction `DCF(a,b)`.

**Remaining-fraction of current period** `w = DCF(S,N) / DCF(P,N)` (for ACT/ACT ICMA: `days(S,N)/days(P,N)`).

**Street (periodic) convention — default.** Exponent `e_k = w + (k-1)`.
`Dirty(y) = Σ_k CF_k / (1 + y/f)^{e_k}`
`Accrued = O · c · DCF(P,S)` ; `Clean = Dirty − Accrued`. Prices quoted per 100 face.
Last-period special case (n = 1): money-market simple yield `Dirty = CF_1 / (1 + y·DCF(S,N))` when `compounding = SIMPLE`.
Other `Compounding` modes: ANNUAL (`f=1`), CONTINUOUS (`exp(-y·t_k)`), SIMPLE (zero-coupon < 1 period). Zero-coupon (periodic): `e = f · DCF(S,M)`.

**Risk (analytic).** `dDirty/dy = −Σ CF_k e_k / (f (1+y/f)^{e_k+1})`
`ModDur = −(1/Dirty)·dDirty/dy` ; `MacDur = ModDur·(1+y/f)` ; `Conv = (1/Dirty) Σ CF_k e_k(e_k+1) / (f² (1+y/f)^{e_k+2})` ; `DV01 = ModDur·Dirty·1e-4`. Cross-checked against central bump `±1bp`.

**Yield solver.** Price is strictly decreasing & convex in `y` on `(−f, ∞)` for positive cash flows -> unique root. Safeguarded Newton (rtsafe): bracket `[−0.99f, 10]`, Newton step with analytic derivative, fall back to bisection whenever the step leaves the bracket or fails to halve the interval. Tolerance `1e-12` on y, max 60 iterations, else `SolverError`. The vectorised version runs the same algorithm with per-row masks.

**Curve pricing.** Zero curve from tenor/rate knots; interpolation: linear-on-zero (default) or log-linear-on-DF; `Price = Σ CF_k · DF(t_k) · exp(−z·t_k)`; **z-spread** solved with the same safeguarded solver.

## 4. Architecture
```
 term sheet (JSON) ──► schema.py (validate, frozen)
                           │
        calendars.py ──► schedule.py ──► cashflows.py ──► CashFlowSet (dates, amounts, accrual periods)
        daycount.py ───────┘                                   │
                                                               ▼
                       ┌───────────── pricing.py (Decimal reference, scalar) ◄── parity (PR-8) ──┐
                       │                  │                                                       │
                       │          solver.py (yield) , risk.py (dur/conv/DV01)                     │
                       │                                                                          │
   curve.py (z-spread) ┘                                                                          │
                                                                                                  │
   engine.py: pad -> (N x K) arrays + mask -> vectorised price/yield/risk (float64), chunked ─────┘
                           │
   elasticity.py (demand fit, guarded quote)        cli.py / demo.py ──► out/results.csv, out/report.html
```
Layering rule: lower layers never import upper layers. `engine.py` and `pricing.py` share `schedule/cashflows` only; no shared mutable state (thread/process safe).

## 5. Data structures & complexity
- Term sheet: frozen pydantic model (hashable signature -> schedule cache key).
- Cash flows: parallel NumPy arrays (`dates_ord:int32`, `t:float64`, `amount:float64`) + Decimal list for the reference path.
- Batch: padded `(N, Kmax)` arrays with boolean mask; pricing is `O(N·K)` vectorised; solver `O(iters·N·K)` with converged-row masking.
- Schedule generation is `O(K)` per bond in pure Python — it is the bottleneck at scale (see §8).

## 6. Demand elasticity (module scope — keep small, keep defensible)
Model: `Q(P) = Q0 · (P/P0)^(−ε)`; fit `ln Q = a − ε ln P` by OLS on RFQ/order data (columns: price, quantity); `ε` CI via **seeded** bootstrap (B=1000). Point elasticity w.r.t. yield: `ε_y = ε · (dP/dy)(y/P)` using duration. Quote optimisation: maximise `(P − c)·Q(P)`; interior optimum `P* = c·ε/(ε−1)` exists **only if ε > 1**, otherwise return `NoInteriorOptimum` (never a nonsense number). Clamp by a min-spread guard-rail.

## 7. Invariants (summary — full list in `docs/INVARIANTS.md`)
Round-trip price↔yield, monotonicity, par-at-coupon, clean+accrued=dirty, accrued bounds, schedule ordering/maturity/business-day, scalar==batch parity, determinism, typed errors on invalid input, bounded solver iterations.

## 8. Scalability & 10x bottlenecks (for the write-up and the defense)
1. **Schedule generation** (pure-Python date arithmetic) dominates at 10x -> cache by term-sheet signature; precompute per-series; multiprocess chunks; long-term: Rust/PyO3 or Numba kernel for schedule + day-count.
2. **Padding waste** for mixed maturities (Kmax from the longest bond) -> bucket bonds by cash-flow count.
3. **Memory** `N·Kmax·8B·arrays` -> chunked streaming (chunk size tunable, results invariant to chunking: BT-3).
4. **Python overhead per bond** in Decimal path is fine: it is the *reference*, not the hot path.

## 9. Key trade-offs to be ready to defend
- Decimal reference vs float fast path (exactness vs speed; bounded by parity test).
- Own solver vs SciPy (fewer deps, full control of failure modes).
- Static HTML report vs live UI (robustness over polish).
- Python vs compiled language (delivery risk vs raw latency).
