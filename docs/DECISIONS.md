# DECISIONS.md — design deviations / new decisions (short ADRs)

Template: **D-00N · date · title** — Context · Options · Choice · Consequence.
(Claude Code: add an entry here BEFORE deviating from DESIGN.md, and tell the user.)

**D-001 · 2026-12-06 · Settlement on the maturity date — OPEN, needs user decision before S6**
- Context: INVARIANTS PR-7 defines pricing when settlement == maturity (dirty = final cash flow, clean = 100). The adversarial table says "maturity <= settlement (rejected)". Both cannot hold.
- Options: (a) allow S == M (PR-7 behaviour), reject only S > M; (b) reject S >= M and drop PR-7; (c) allow S == M and test that S > M is rejected, reading the adversarial line as a typo for `<`.
- Proposed: (a)/(c), the same thing: PR-7 is the more specific rule, and a bond settling on its redemption date still has a cash flow to price. Nothing implemented yet: settlement-vs-term-sheet checks belong to S6 (`pricing.py`).
- Consequence: S6 tests will include `test_PR_7_*` (S == M) and an adversarial `S > M -> TermSheetError` test.


**D-002 · 2026-12-06 · Discount exponents for stub (irregular) periods — IMPLEMENTED PROVISIONALLY, needs user approval**
- Context: DESIGN §3 sets `w = DCF(S,N)/DCF(P,N)` and `e_k = w + (k-1)`. For regular periods this is the street convention. For an irregular period it is wrong: at the issue date of a long first stub (about 1.4 notional periods) it gives `e_1 = 1.0`, and a final stub of length 0.3 periods would still count as a full period.
- Options: (a) keep DESIGN (wrong for stubs); (b) exponents = notional coupon periods from S to each pay date: `L_j = f * DCF_ICMA(period_j)` (exactly 1 for a regular period), `w = [DCF(S,N)/DCF(P,N)] * L_1`, `e_k = w + L_2 + ... + L_k`.
- Choice (provisional): (b). It equals DESIGN exactly whenever all periods are regular (L = 1), so PR-3/PR-6/RK tests are unaffected, and it matches the market (ICMA) treatment of odd coupons. Reverting means setting every `L_j = 1` in `pricing.py::prepare`.
- Also in S6, documented in `pricing.py`: SIMPLE compounding is defined only when one cash flow remains (DESIGN says "n = 1"); otherwise `TermSheetError("simple_compounding_multiple_flows")`. ANNUAL and CONTINUOUS use `t_k = e_k / f` years.
- Consequence: tests `test_D002_long_first_stub_exponent` and `test_D002_short_last_stub_exponent` pin the behaviour.

**D-003 · 2026-12-06 · Solver yield tolerance 1e-15 instead of 1e-12 — minor, tighter than DESIGN**
- Context: DESIGN §3 sets the solver tolerance at 1e-12 on y. INVARIANTS PR-1 needs `price(yield(p)) == p` within the Decimal-path tolerance 1e-12 per 100, and dPrice/dy can exceed 1000 for long bonds, so a 1e-12 yield error could cost ~1e-9 in price.
- Choice: `solver.TOL = 1e-15`. Newton converges quadratically, so this costs about one extra iteration; SV-3 (<= 60 iterations) is unaffected. The float batch engine (S10) may keep 1e-12 against its 1e-9 tolerance.
