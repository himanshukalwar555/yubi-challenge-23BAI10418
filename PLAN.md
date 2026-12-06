# PLAN.md — Step-by-step build plan (single source of truth for progress)

Rules: do steps **in order**. A step is done only when `make check` is green. Tick the box, add note + short SHA.
Priority: **M** = MUST · **S** = SHOULD · **X** = STRETCH. Time budget in minutes (stop and report at 2x).

**Cut line:** if S10 (batch engine) is not done by 13:00 IST, drop X items and the S11 optimiser, and go straight to S12.
**Hard stops:** 15:00 IST start S16 (docs) no matter what · 16:15 IST freeze · 17:00 IST deadline.

---

- [x] **S0 — Scaffold & reproducible env** (M, 20m)
  Deliver: `uv lock` succeeds with the pins in `pyproject.toml` (fix any pin that does not resolve, keep exact `==`), commit `uv.lock`; `make check` runs green on the smoke test; `docker build` works; `.vscode` picks `.venv`.
  Accept: clean clone -> `make setup && make check` passes.
  _Partial (1c584ba): uv.lock committed, lint+mypy+pytest green via uv. BLOCKED: make + Docker not installed -> `make check` / `docker build` unverified._
  _Done (verified on the same tree as 4de4763): `make check` green; fresh clone `make setup && make check` green in 17.9 s; `make docker-build` OK, cold cache 133.3 s (image 654 MB). GitHub remote `origin` added (empty repo; history rewritten pre-push to the noreply email, SHAs updated)._

- [x] **S1 — Schema & errors** (M, 20m) — `schema.py`, `errors.py`
  Deliver: frozen pydantic models `TermSheet`, `Settlement`, enums (DayCount, Freq, BDC, Compounding, CouponType); typed exceptions; strict validation (maturity > issue, rate bounds, face > 0, etc.). JSON load/dump.
  Tests: invalid-input table (every rule has a test). Invariants: PR-10.
  _Done (3ff0178): 44 tests green; 29-row PR-10 table asserting rule codes; JSON parsed with parse_float=Decimal (see DEFENSE_NOTES F-1/F-2). Open question D-001 (settlement == maturity) for S6._

- [x] **S2 — Day counts** (M, 30m) — `daycount.py`
  Deliver: ACT/360, ACT/365F, 30/360 US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA (needs period context). `year_fraction(d1, d2, dc, ctx)`.
  Tests: DC-1..DC-5 incl. leap years, Feb end-of-month cases.
  _Done (27958fb): + `dates.py` (add_months, EOM), `numeric.py` (explicit Decimal context). 15-row golden table (ISDA memo + hand), property tests DC-2/3/5, DC-4 table. Hypothesis derandomized._

- [x] **S3 — Calendars & business-day adjustment** (M, 25m) — `calendars.py`
  Deliver: `Calendar` protocol; weekends-only + explicit-holiday-set calendars (holidays are *input data*, not hardcoded in logic); Following / Modified Following / Preceding / None.
  Tests: SCH-3, adjust is idempotent.
  _Done (478c3c4): `HolidayCalendar` (weekend set + holiday set from term sheet), `adjust()`; SCH-3 property + per-BDC tables; 91 tests green._

- [x] **S4 — Schedule generation** (M, 40m) — `schedule.py`
  Deliver: backward generation from maturity, EOM rule, short/long first & last stubs, unadjusted + adjusted dates, accrual period list.
  Tests: SCH-1..SCH-5, stub edge cases, Feb-29 maturity, 31st-of-month.
  _Done (e3f4aea): `generate_schedule(ts) -> Schedule(dates, periods)`; periods carry pay_date, regular flag, ICMA context (explicit anchor). Short first stub implicit; long first / any last stub via explicit dates. 125 tests green._

- [x] **S5 — Cash flows** (M, 30m) — `cashflows.py`
  Deliver: fixed, zero-coupon, amortizing (with balloon) flows; outstanding-principal tracking. Floating/step-up = X.
  Tests: CF-1..CF-3.
  _Done (aaa20c7): `build_cashflows(ts) -> CashFlowSet(schedule, flows)`; unrounded Decimal amounts; amortization must fall on coupon dates. 135 tests green._

- [x] **S6 — Scalar reference pricer (Decimal)** (M, 40m) — `pricing.py`
  Deliver: dirty/clean/accrued from yield, per DESIGN §3 (street/periodic, simple, annual, continuous). Explicit rounding rules.
  Tests: PR-2..PR-7, PR-9; hand-computed textbook bonds in `tests/golden/`.
  _Done (b99956e) with 2 open items: PR-7 test skipped (reason: D-001 pending; S == M currently rejected); stub exponents per D-002 (provisional). `prepare()` -> `Prepared` (amounts, exponents) is reused by solver/risk/engine. 156 passed, 1 skipped._

- [x] **S7 — Yield solver** (M, 30m) — `solver.py`
  Deliver: safeguarded Newton (rtsafe) with bisection fallback; bracketed; max 60 iterations; raises `SolverError` loudly.
  Tests: PR-1, SV-1..SV-3, price extremes, negative yields.
  _Done (b975fe6): `solve_decreasing` (generic, reused for z-spread), `yield_from_price`, `yield_bracket`; `pricing.dirty_and_derivative`. Tol 1e-15 (D-003). AI-003 fixed here. 171 passed, 1 skipped (PR-7)._

- [x] **S8 — Risk measures** (M, 25m) — `risk.py`
  Deliver: Macaulay & modified duration, convexity, DV01, analytic; bump-and-reprice cross-check helper.
  Tests: RK-1..RK-4.
  _Done (63111e7): `risk()`, `risk_from_prepared()`, `bump_risk(h=1bp)`; all 4 compounding modes. 179 passed, 1 skipped (PR-7). `make check` now ~45 s (Decimal Hypothesis tests)._

- [x] **S9 — Curve, z-spread, price-from-curve** (S, 30m) — `curve.py`
  Deliver: zero curve from tenor/rate CSV, linear-on-zero & log-linear-on-DF interpolation, DF, price-from-curve(+spread), z-spread solver.
  Tests: CV-1..CV-3.
  _Done (134a0f3): `ZeroCurve`, `load_curve_csv`, `price_from_curve`, `z_spread`. CV-1 holds for linear-on-zero only on non-inverted segments (counterexample test, DEFENSE F-17). 197 passed, 1 skipped._

- [x] **S10 — Vectorised batch engine** (M, 45m) — `engine.py`
  Deliver: pads cash flows to (N x Kmax) arrays + mask; vectorised price, yield (masked Newton/bisect), duration, convexity; chunking; optional `ProcessPoolExecutor`.
  Tests: BT-1..BT-4, PR-8 parity vs Decimal reference.
  _Done (4eadfee): `engine.run_batch` / `price_batch` + `vector.py` kernels. PR-8 on 10,000 bonds green. Probe (2,000 bonds, not a benchmark): Decimal `prepare` ~2.1 ms/bond dominates, so schedule caching (X3) is the 10x lever. `make check` ~96 s. 208 passed, 1 skipped._

- [x] **S11 — Demand elasticity** (S, 40m) — `elasticity.py`
  Deliver: log-log OLS fit of demand vs price with seeded bootstrap CI; `demand_at(price)`; point elasticity w.r.t. yield; guarded markup-optimal quote (only if eps > 1). See DESIGN §6.
  Tests: EL-1..EL-3 on synthetic data with known eps.
  _Done (0a9d0cb): `fit_elasticity`, `demand_at`, `yield_elasticity`, `optimal_quote`, `load_demand_csv`. 27 tests; all 5 seeds x 3 eps pass EL-1 (none dropped)._

- [x] **S12 — CLI, demo, report** (M, 40m) — `cli.py`, `demo.py`, `report.py`
  Deliver: `python -m yubi_pricing.demo` : generates seeded sample portfolio (`data/sample/` produced by a generator script, not hand-typed), prices it, solves yields, risk, elasticity, runs a self-check of invariants, writes `out/results.csv`, `out/report.html` (static, no server), prints a summary. `make run` < 180 s.
  Tests: E2E-1, E2E-2.
  _Done (24d5208): `cli.py` (run/generate), `demo.py`, `report.py`, `sample.py`; `data/sample/` committed (generator reproduces it byte for byte). `make run` via Docker = 13.6 s with cached deps (cold build was 133 s in S0: re-time in S15). 239 passed, 1 skipped; `make check` ~2 min._

- [x] **S13 — Invariant & adversarial suite + oracle** (M, 40m) — `tests/`
  Deliver: Hypothesis property tests for every INVARIANTS ID; adversarial/edge table; QuantLib oracle tests (`tests/oracle/`, skipped if not installed) on >= 2,000 random bonds; coverage report.
  Accept: every ID in INVARIANTS.md maps to a `test_<ID>_*`; `make check` green.
  _Done (94d0613): `test_traceability.py` enforces ID + adversarial-row mapping; QuantLib oracle on 2,000 ICMA bullets (price < 1e-8, accrued < 1e-9; 1 documented convention divergence, F-26); `make coverage` = 97% (docs/benchmarks/coverage_2026-12-06.txt). 242 passed, 1 skipped. QuantLib installed locally via `uv sync --frozen --group oracle` (a plain `make setup` removes it; the oracle test then skips)._

- [x] **S14 — Benchmarks** (M, 25m) — `scripts/bench.py`
  Deliver: throughput (bonds/s) scalar vs vectorised vs multiprocess, p50/p95/p99 single-bond latency, solver iteration histogram, QuantLib parity stats. Raw output in `docs/benchmarks/`, summary in `docs/BENCHMARKS.md` **with environment parameters** (CPU, RAM, Python/NumPy versions, seed, N).
  _Done (fb26fa2): `scripts/bench.py`, raw `docs/benchmarks/bench_n2000_seed99.json`, `docs/BENCHMARKS.md`. Scalar 64/s; batch 616/s (1 proc), 800/s (4 procs); vector kernels 4,558/s; prepare = 72% of batch time; max solver iterations 49 (investigate). QuantLib parity in the S13 oracle test. `make check` green (242 passed, 1 skipped)._

- [x] **S15 — Docker/repro hardening** (M, 20m)
  Deliver: `make run` verified from a **fresh clone** in a clean directory, timed < 180 s; no network needed at run time; `.dockerignore`; `make freeze-check` green.
  _In progress (514f50e): fresh clone + ALL Docker caches/images removed -> cold `make run` = **111.7 s** (EXIT 0; image 419 MB with `uv sync --no-dev`, was 654 MB); results.csv byte-identical across runs; raw notes docs/benchmarks/make_run_cold_2026-12-06.txt. `make freeze-check`: all PASS except "SUBMISSION.md header placeholders filled" (needs the user's name/college/roll). Tick when that passes._
  _Done (6cfe6b9): header filled (name/institution/roll; SHA line -> submission tag per YOUR_CHECKLIST D.2). `make check` green (242 passed, 1 skipped PR-7); freeze-check all PASS on a clean tree._

- [ ] **S16 — Documentation** (M, 45m) — `README.md`, `SUBMISSION.md`, `AI_LOG.md`
  Deliver: README with architecture flow + the single run command; SUBMISSION.md in the required 8-section template, <= 800 words, numbers copied from `docs/benchmarks/`; AI_LOG finalised with >= 1 real flawed-AI instance.
  Hard start: 15:00 IST.
  _Partial (see git log): README done; SUBMISSION.md 8 sections, 698 words, every quoted number tied to raw output by `tests/test_docs.py`; coverage re-run after D-001 (97%, 332 passed). AI_LOG has 3 real entries. BLOCKED on the user: AI_LOG §2 "Where AI was NOT trusted" + the `_other_` tools row, and rewriting the SUBMISSION draft in their own words (then delete the DRAFT comment). Tick when those are done._

- [ ] **S17 — Freeze** (M, 20m)
  Deliver: `make freeze-check` green; fresh-clone test again; `git tag submission`; record SHA in SUBMISSION.md header (commit that, then SHA of **that** commit is the submitted one — see `docs/YOUR_CHECKLIST.md`); stop committing.

---

## Stretch (only after all M and S are done)
- [ ] X1 Floating-rate & step-up coupons (projected from curve)
- [ ] X2 Yield-to-worst for callable/puttable bonds
- [ ] X3 Numba/Rust-free speedup of schedule generation via schedule caching keyed by term-sheet signature
- [ ] X4 Key-rate durations

## Progress log (append one line per session)
| Date/time IST | Step | Result | Commit |
|---|---|---|---|
| 2026-12-06 01:06 | S0 | PARTIAL: uv.lock + check green via uv; make/docker build blocked (tools not installed) | 1c584ba |
| 2026-12-06 02:30 | S0 | DONE: make check green (fresh clone too); docker build OK, cold 133 s (risk vs 180 s make run, revisit in S15) | 4de4763 |
| 2026-12-06 03:00 | S1 | DONE: schema + errors + JSON; PR-10 table (29 rules) green; D-001 opened | 3ff0178 |
| 2026-12-06 03:04 | S2 | DONE: 6 day counts, ICMA stubs via anchored reference periods; 76 tests green | 27958fb |
| 2026-12-06 03:05 | S3 | DONE: calendars + BDC adjust, SCH-3 property test | 478c3c4 |
| 2026-12-06 03:08 | S4 | DONE: schedule + stubs + EOM; ICMA anchor fix; SCH-1..5 green | e3f4aea |
| 2026-12-06 03:09 | S5 | DONE: fixed/zero/amortizing cash flows; CF-1..3 property tests | aaa20c7 |
| 2026-12-06 03:13 | S6 | DONE*: Decimal pricer; PR-2..6, PR-9 green; PR-7 skipped (D-001); D-002 provisional | b99956e |
| 2026-12-06 03:17 | S7 | DONE: rtsafe solver; PR-1, SV-1..3 green; AI-003 (zero-length 30/360 period) found by Hypothesis + fixed | b975fe6 |
| 2026-12-06 03:20 | S8 | DONE: analytic risk + bump check; RK-1..4 green | 63111e7 |
| 2026-12-06 03:23 | S9 | DONE: curve + z-spread; CV-1..3 green; linear-zero negative-forward caveat documented | 134a0f3 |
| 2026-12-06 03:30 | S10 | DONE: batch engine; PR-8 (10k), BT-1..4 green. Cut line (13:00) met early | 4eadfee |
| 2026-12-06 03:33 | S11 | DONE: elasticity + bootstrap CI + guarded quote; EL-1..3 green | 0a9d0cb |
| 2026-12-06 03:41 | S12 | DONE: demo + report + CLI; make run (Docker) works in 13.6 s cached; E2E-1/2 green | 24d5208 |
| 2026-12-06 03:48 | S13 | DONE: traceability + QuantLib oracle (2,000) + coverage 97% | 94d0613 |
| 2026-12-06 03:53 | S14 | DONE: benchmarks with env params; prepare is the bottleneck (72%) | fb26fa2 |
| 2026-12-06 03:56 | S15 | PARTIAL: cold fresh-clone make run 111.7 s (<180); freeze-check blocked only on SUBMISSION header (user) | 514f50e |
| 2026-12-06 03:57 | S16 | STARTED early (S15 blocked on user): README architecture + SUBMISSION.md DRAFT (691 words, header = user) | see git log |
| 2026-12-06 05:10 | S15 | DONE: SUBMISSION header filled; freeze-check green; make check 242 passed, 1 skipped | 6cfe6b9 |
| 2026-12-06 05:20 | S6/D-001 | D-001 decided (S == M priced), D-002 approved; PR-7 unskipped; 321 passed, 0 skipped | see git log |
| 2026-12-06 05:45 | S16 | PARTIAL: doc-consistency tests, coverage refreshed (97%), SUBMISSION edge list; waiting on user for AI_LOG §2 + own-words rewrite | see git log |
