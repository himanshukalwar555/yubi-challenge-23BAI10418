# DECISIONS.md — design deviations / new decisions (short ADRs)

Template: **D-00N · date · title** — Context · Options · Choice · Consequence.
(Claude Code: add an entry here BEFORE deviating from DESIGN.md, and tell the user.)

**D-001 · 2026-12-06 · Settlement on the maturity date — DECIDED 05:15 IST: option (a)/(c), S == M is priced**
- Context: INVARIANTS PR-7 defines pricing when settlement == maturity (dirty = final cash flow, clean = 100). The adversarial table says "maturity <= settlement (rejected)". Both cannot hold.
- Options: (a) allow S == M (PR-7 behaviour), reject only S > M; (b) reject S >= M and drop PR-7; (c) allow S == M and test that S > M is rejected, reading the adversarial line as a typo for `<`.
- Proposed: (a)/(c), the same thing: PR-7 is the more specific rule, and a bond settling on its redemption date still has a cash flow to price. Nothing implemented yet: settlement-vs-term-sheet checks belong to S6 (`pricing.py`).
- Decision (2026-12-06; the user delegated this choice to Claude Code): (a)/(c). PR-7 is the explicit invariant; the adversarial row's "<=" is read as "<".
- Implementation: `pricing._on_maturity` (flows due on M get e = 0, accrued = full last coupon, so clean = outstanding principal = 100 for a bullet); rule code renamed `settlement_after_maturity` (S > M only). At S == M the price does not depend on y, so `solver.yield_defined` is False: `yield_from_price` raises `SolverError` and `run_batch` flags the row; risk measures are 0. `curve.py` still requires S < M (a z-spread is undefined at maturity).
- Tests: `test_PR_7_*` in test_pricing (all day counts x compounding modes, zero coupon, Hypothesis on random bonds), test_solver, test_risk, test_engine; `test_settlement_out_of_range_rejected` (S > M).


**D-002 · 2026-12-06 · Discount exponents for stub (irregular) periods — DECIDED 05:15 IST: option (b)**
- Context: DESIGN §3 sets `w = DCF(S,N)/DCF(P,N)` and `e_k = w + (k-1)`. For regular periods this is the street convention. For an irregular period it is wrong: at the issue date of a long first stub (about 1.4 notional periods) it gives `e_1 = 1.0`, and a final stub of length 0.3 periods would still count as a full period.
- Options: (a) keep DESIGN (wrong for stubs); (b) exponents = notional coupon periods from S to each pay date: `L_j = f * DCF_ICMA(period_j)` (exactly 1 for a regular period), `w = [DCF(S,N)/DCF(P,N)] * L_1`, `e_k = w + L_2 + ... + L_k`.
- Choice (2026-12-06; the user delegated this choice to Claude Code, which kept (b)): (b). It equals DESIGN exactly whenever all periods are regular (L = 1), so PR-3/PR-6/RK tests are unaffected, and it matches the market (ICMA) treatment of odd coupons. Reverting means setting every `L_j = 1` in `pricing.py::prepare`.
- Also in S6, documented in `pricing.py`: SIMPLE compounding is defined only when one cash flow remains (DESIGN says "n = 1"); otherwise `TermSheetError("simple_compounding_multiple_flows")`. ANNUAL and CONTINUOUS use `t_k = e_k / f` years.
- Consequence: tests `test_D002_long_first_stub_exponent` and `test_D002_short_last_stub_exponent` pin the behaviour.

**D-003 · 2026-12-06 · Solver yield tolerance 1e-15 instead of 1e-12 — minor, tighter than DESIGN**
- Context: DESIGN §3 sets the solver tolerance at 1e-12 on y. INVARIANTS PR-1 needs `price(yield(p)) == p` within the Decimal-path tolerance 1e-12 per 100, and dPrice/dy can exceed 1000 for long bonds, so a 1e-12 yield error could cost ~1e-9 in price.
- Choice: `solver.TOL = 1e-15`. Newton converges quadratically, so this costs about one extra iteration; SV-3 (<= 60 iterations) is unaffected. The float batch engine (S10) may keep 1e-12 against its 1e-9 tolerance.

**D-004 · 2026-12-06 · Zero 30/360 day-count time: one rule for the whole period vs the time to the next flow — DECIDED by the user (audit F-04, F-21)**
- Context: 30/360 is not strictly monotone in calendar days: `DCF(30th, 31st) = 0` (the 31st counts as the 30th). That produces two different situations, which earlier code (AI-003, then the first F-04 commit 9d4a244) treated inconsistently: a ZERO bond and a FIXED 0 % bond with identical dates could get different answers.
- **Rule (the whole rule, in one place):**
  1. **The whole period has zero 30/360 length** (a coupon period `P..N`, or `issue..maturity` for a ZERO, e.g. 2000-01-30 -> 2000-01-31): **actual-days fallback** (AI-003 for coupon periods, `pricing.prepare`; F-04 for zeros, `pricing._zero_time`). The remaining time is measured in actual days (ACT/ACT ICMA over the schedule's periods), so the price stays yield-sensitive and the yield is defined.
  2. **Only `DCF(S, next flow)` is 0** (the period itself is normal; e.g. S = 2002-07-30, N = M = 2002-07-31): **the convention result stands**. Every exponent is 0, the price is the final cash flow for any yield, the yield is undefined, and `yield_from_price` raises a typed `SolverError("every cash flow is at time 0 from settlement ... under <day count>: price is independent of yield")`; the batch engine puts the same message in the row's `error` column. Risk measures are 0, consistent with PR-7 at settlement == maturity (D-001). The "maturity date" wording is used only when S == M.
- **QuantLib 1.36 comparison** (`audit_tmp/f21_quantlib.py`, `audit_tmp/zero_period_quantlib.py`; dirty = `cleanPrice` + `accruedAmount`, `Thirty360.USA` and `Thirty360.BondBasis` give identical numbers):

| Case (annual, 30/360 US) | Rule | Ours, y = 1 % / 50 % | QuantLib, y = 1 % / 50 % |
|---|---|---|---|
| Coupon 5 %, 2000-01-30 -> 2000-01-31, S = 2000-01-30 (AI-003) | 1 | 99.9972739191 / 99.8889753470 | 100.0000000000 / 100.0000000000 |
| ZERO, same dates (F-04) | 1 | 99.9972739191 / 99.8889753470 | 100.0000000000 / 100.0000000000 |
| Coupon 5 %, issue 2000-01-05, M = 2002-07-31, S = 2002-07-30 (F-21) | 2 | 105.000000000000 / 105.000000000000 | 105.000000000000 / 105.000000000000 |
| ZERO and FIXED 0 %, issue 2000-04-28, M = 2004-12-31, S = 2004-12-30 | 2 | 100.0000000000 / 100.0000000000 | 100.0000000000 / 100.0000000000 |

- **Rule 1 is a deliberate divergence from QuantLib.** QuantLib applies the convention literally (time 0, price independent of yield), so a valid term sheet whose only period has zero 30/360 length has no yield and no risk at all. We keep the price yield-sensitive so the term sheet stays priceable, per AI-003 ("can't happen" guards on valid input are bugs). The divergence is confined to bonds whose whole period has zero day-count length; rule 2 agrees with QuantLib exactly.
- Tests: rule 1: `test_zero_length_30_360_period_is_priced` (AI-003), `test_zero_coupon_zero_length_30_360_is_priced` (F-04). Rule 2: `test_D004_yield_undefined_when_30_360_time_to_last_flow_is_zero` (scalar + batch), `test_D004_zero_coupon_settling_day_before_31st_maturity_has_undefined_yield`. Consistency: `test_zero_and_fixed_zero_coupon_consistent` (ZERO vs FIXED 0 %, both date sets, scalar + batch). The shared Hypothesis fixtures in `test_solver.py` and `test_risk.py` skip cases where `solver.yield_defined()` is False, the same predicate `yield_from_price` and the batch engine check before solving; INVARIANTS RK-2 says DV01 > 0 only where the yield is defined.

**D-005 · 2026-12-06 · Quote input rule: clean price must be finite and > 0 — DECIDED by the user (audit F-18, commit 81ae34e)**
- Context: per-row validation of raw quotes in `cli.run` (audit F-01/F-02/F-03/F-18). A NaN quote used to reach the solver and be reported as "no convergence".
- Choice: a quote whose clean price is not a number, not finite, or <= 0 is rejected at validation with `invalid clean_price '<text>': ...` in its `error` column; it never reaches the solver, and the rest of the batch is unaffected.
- Known limitation: a negative clean price is theoretically possible (accrued > dirty, e.g. on an extreme long stub; the audit found one on a 56-year final period). This engine treats such quotes as bad input. The library API (`solver.yield_from_price`) still accepts them and only requires a positive dirty price.

**D-006 · 2026-12-06 · 30/360 remaining fraction "E - A" (audit F-09) — DECIDED by the user; one OPEN sub-question**
- Context: 30/360 is not additive. Annual bond, P = 2040-09-01, N = M = 2041-09-01, S = 2041-07-31: `DCF(P,S) = 330/360` but `DCF(S,N) = 31/360`, so the old `w = DCF(S,N)/DCF(P,N)` made accrued + remaining = 361/360 of a period. QuantLib 1.36 (`Thirty360.USA`) and Excel (`COUPDAYSNC` = E - A for basis 0) use `w = 1 - DCF(P,S)/DCF(P,N)`.
- Choice: for `30/360 US` and `30E/360` only, `w = (1 - DCF(P,S)/DCF(P,N)) * L_1` (`pricing.prepare`). Unchanged: the AI-003 actual-days fallback when `DCF(P,N) = 0`, D-004 rule 2 (exponents 0 -> undefined yield), SIMPLE's `DCF(S,N)`, every other day count.
- Numbers (audit OOS set, seed 424242, 300 QuantLib-priced bonds, `audit_tmp/analyze_oos.py`): before, 3 of 150 30/360 bonds differed from QuantLib (max |dy| 8.711e-03, OOS/424242/00175) and 00001 by 1.1e-07; after, 148/150 30/360 bonds and 150/150 ACT/ACT ICMA match exactly. ICMA, ISDA, ACT/360, ACT/365F and 30E/360 rows are byte-identical to before; 5 of 183 30/360 US rows changed. The sample generator's `quotes.csv` changed in one row (SAMPLE-0157, period starting 2026-10-31) and was regenerated.
- OPEN (not changed, needs a decision): the 2 remaining gaps (00253: 3.095e-04, 00053: 3.365e-05) are the February end-of-month rule. QuantLib `Thirty360.USA` applies it even when `eom` is false; we apply it only when `eom` is true (SIA). With QuantLib `Thirty360.BondBasis` (no February rule) both match to < 5e-15. Pinned by `test_F09_feb_end_without_eom_matches_quantlib_bond_basis` and a strict xfail `test_F09_feb_end_without_eom_vs_quantlib_usa`.
