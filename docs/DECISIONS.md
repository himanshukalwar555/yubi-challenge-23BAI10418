# DECISIONS.md — design deviations / new decisions (short ADRs)

Template: **D-00N · date · title** — Context · Options · Choice · Consequence.
(Claude Code: add an entry here BEFORE deviating from DESIGN.md, and tell the user.)

**D-001 · 2026-12-06 · Settlement on the maturity date — OPEN, needs user decision before S6**
- Context: INVARIANTS PR-7 defines pricing when settlement == maturity (dirty = final cash flow, clean = 100). The adversarial table says "maturity <= settlement (rejected)". Both cannot hold.
- Options: (a) allow S == M (PR-7 behaviour), reject only S > M; (b) reject S >= M and drop PR-7; (c) allow S == M and test that S > M is rejected, reading the adversarial line as a typo for `<`.
- Proposed: (a)/(c), the same thing: PR-7 is the more specific rule, and a bond settling on its redemption date still has a cash flow to price. Nothing implemented yet: settlement-vs-term-sheet checks belong to S6 (`pricing.py`).
- Consequence: S6 tests will include `test_PR_7_*` (S == M) and an adversarial `S > M -> TermSheetError` test.

