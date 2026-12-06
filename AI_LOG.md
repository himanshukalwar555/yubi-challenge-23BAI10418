# AI_LOG.md — AI assistance audit log (mandatory deliverable)

> Honesty rule: log only things that really happened. Do not fabricate entries.

## 1. Tools used
| Tool | Version / model | Used for |
|---|---|---|
| Claude (claude.ai chat) | Claude Sonnet 5.5 | Architecture, design, invariant list, plan, review |
| Claude (claude.ai chat) | Claude Opus 5.5 | Pre-submission test protocol, audit prompt, fix triage, documentation |
| Claude Code (VS Code extension) | Claude Opus 5.5 (claude-opus-5-5) | Implementation, tests, refactors, independent audit (fresh session), audit fixes |

## 2. Where AI was NOT trusted (human-owned decisions)
- **Privacy of my identity.** The AI's first commits used my personal email. I refused to publish it in a public repo:
  history was rewritten to my GitHub noreply address before the first push, and I recreated the GitHub repo empty so no
  force-push was needed (DEFENSE_NOTES C-2).
- **Attribution.** I chose to keep the `Co-Authored-By: Claude` trailer on every commit, so AI involvement is visible in
  the history rather than hidden.
- **Independent audit before freeze.** I did not trust the AI-written test suite because it was green. I ran a separate,
  fresh Claude Code session as an adversarial auditor (read-only, no commits). It reported 20 findings (F-01 to F-20)
  with reproduction commands; outputs are in the local `audit_tmp/`.
- **Fix gating.** Every fix had to come with a regression test that failed before and passed after, and work stopped
  whenever a previously passing test failed. This stopped work twice and exposed F-21 and AI-008.
- **No pricing change without an oracle.** F-21 (yield undefined when only settlement→next flow is 0 under 30/360) was
  classified as a convention only after QuantLib 1.36 gave the same yield-independent price. The deliberate divergence
  for whole-zero-length periods (D-004) was accepted knowingly and documented.
- **Scope freeze.** After D-004, I froze pricing semantics. Remaining findings (F-07, F-10, F-11, F-19, F-20) are listed
  as known limitations instead of being rushed in.
- **Input rule (D-005).** Quotes with a non-finite or ≤ 0 clean price are rejected at validation, although negative
  clean prices are theoretically possible on extreme stubs. This was a deliberate choice, documented.
- **Numbers in the write-up.** Every number in SUBMISSION.md is checked against `docs/benchmarks/` by
  `tests/test_docs.py`, and the audit re-measured them before freeze.
- Transparency: D-001 (settlement on maturity) and D-002 (stub exponents) were **not** human-owned. I delegated both
  to Claude Code; its reasoning is in `docs/DECISIONS.md`. Several audit-fix decisions (F-21, D-004 narrowing) followed
  recommendations from Claude chat, which I approved.

## 3. Flawed-AI instances

### Entry template
**ID:** AI-XXX
**Date/time IST:**
**Tool:**
**Step / file:**
**What the AI generated:**
**How it was detected:**
**Technical diagnosis (root cause):**
**Fix:**
**Regression test:**
**Lesson:**

---

**ID:** AI-001
**Date/time IST:** 2026-12-06 01:05
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S0 / `Makefile`, `Dockerfile`, `AI_LOG.md`, `.vscode/settings.json`
**What the AI generated:** A Python one-off edit script using `Path.write_text()` on Windows, which silently rewrote LF line endings as CRLF in every touched file (and one of its string replacements did not match, so the Dockerfile change was silently skipped).
**How it was detected:** Manual review of `git diff --stat`: a 3-line change showed as whole-file rewrites (84 lines changed in `Makefile`); the Dockerfile diff was missing the intended `UV_PYTHON_DOWNLOADS` line.
**Technical diagnosis (root cause):** On Windows, text-mode writes translate `\n` to `os.linesep` (`\r\n`) unless `newline="\n"` is passed. CRLF in Makefile recipes / Dockerfile continuation lines can break GNU make and `\` line continuations inside Linux containers. The skipped replacement was not checked because the script didn't assert that each replace changed anything.
**Fix:** Converted files back to LF; applied the Dockerfile edit explicitly and verified the diff; added `.gitattributes` (`* text=auto eol=lf`).
**Regression test:** No automated test. Pre-freeze audit: `git ls-files --eol` shows no CRLF in the index (Makefile and Dockerfile `i/lf w/lf`), and a fresh-clone Docker `make run` exits 0.
**Lesson:** On Windows, never write repo files with default text-mode newline handling. Review `git diff --stat` for unexpectedly large diffs, and assert that scripted replacements actually matched.

**ID:** AI-002
**Date/time IST:** 2026-12-06 03:03
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S2 / `tests/test_daycount.py::test_DC_3_additivity`
**What the AI generated:** An additivity property test `DCF(a,b) + DCF(b,c) == DCF(a,c)` with a fixed *absolute* tolerance of `1e-25`, assuming 28-digit Decimal results are accurate to ~1e-28 in absolute terms.
**How it was detected:** Hypothesis found a falsifying example (DC-3): 1971-01-01 .. 1971-01-02 .. 2070-01-01 under ACT/360. The difference was exactly `1E-25`.
**Technical diagnosis (root cause):** Decimal precision is in *significant digits*, not decimal places. A 99-year ACT/360 fraction is ~100.4, so its last digit sits near 1e-26. Each of the two rounded terms carries up to half an ulp of error, and their sum can differ from the single rounded total by ~1e-25. The implementation was right; the test's error model was wrong.
**Fix:** Tolerance made relative to the context precision: `|sum - whole| <= 1e-26 * (1 + whole)`. Commit 27958fb.
**Regression test:** `test_DC_3_additivity`. Correction after the audit: Hypothesis runs derandomized with `database=None`, so this falsifying example is **not** guaranteed to be replayed; it is not pinned with `@example`.
**Lesson:** For Decimal/float tolerances, reason in significant digits (relative error), not absolute decimal places.

**ID:** AI-003
**Date/time IST:** 2026-12-06 03:17
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S6 / `src/yubi_pricing/pricing.py::prepare`
**What the AI generated:** The remaining-period fraction `w = DCF(S,N) / DCF(P,N)` with a guard that *raised* `DayCountError` when `DCF(P,N) == 0`, on the assumption that a real coupon period never has zero day-count length.
**How it was detected:** Hypothesis (S7 test `test_PR_1_yield_of_price_round_trip`) generated a valid 1-day bond, issued 2000-01-30 and maturing 2000-01-31, under 30/360 US. Its only period has 30/360 length 0, so a valid term sheet could not be priced.
**Technical diagnosis (root cause):** 30/360 conventions are not strictly monotone in calendar days: `DCF(30th, 31st) = 0`.
**Fix:** When the period's day-count length is 0, the remaining fraction is measured in actual days: `days(S,N)/days(P,N)`. Accrued stays `O*c*DCF(P,S)` = 0. (Later found to diverge from QuantLib 1.36, which prices this bond at 100 for any yield; kept deliberately, see D-004.)
**Regression test:** `tests/test_pricing.py::test_zero_length_30_360_period_is_priced`. (An earlier version of this entry also claimed the Hypothesis example database replays the case; that was false, since `database=None`; audit finding F-12.)
**Lesson:** "Can't happen" guards on valid input are bugs. Property tests with wide date ranges find convention corners that hand-written tables miss.

**ID:** AI-004
**Date/time IST:** 2026-12-06 ~12:45 (found in audit; code from S6/S7)
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** `src/yubi_pricing/pricing.py::_zero_time`, `solver.py::yield_defined`
**What the AI generated:** The AI-003 fix covered only the coupon branch of `prepare`. For a ZERO bond issued 2000-01-30 and maturing 2000-01-31 under 30/360 US, `t = 0`, so the price was 100 at every yield and the solver reported "settlement … is the maturity date", which was false.
**How it was detected:** Audit property P3 (price strictly decreasing in yield), fresh non-derandomized Hypothesis seed 910011741, shrunk to the case above.
**Technical diagnosis (root cause):** The fix for a convention corner was not applied to the other code path computing the same quantity. `yield_defined` equated "all exponents 0" with S == M.
**Fix:** Commit 9d4a244: actual-days fallback in `_zero_time`; the error message now says "every cash flow is at time 0 … under <day count>". (Condition later narrowed: AI-008.)
**Regression test:** `test_zero_coupon_zero_length_30_360_is_priced` (scalar and batch). Failed before, passes after.
**Lesson:** When fixing a convention corner, search for every place the same quantity is computed. Derandomized property tests replay the same examples forever, so run fresh seeds before freeze.

**ID:** AI-005
**Date/time IST:** 2026-12-06 ~12:45 (found in audit; code from S12)
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** `src/yubi_pricing/cli.py::run`
**What the AI generated:** The CLI parsed the portfolio, settlement dates and prices for all rows at once, outside the per-row error handling, and silently filtered out quotes with an unknown `bond_id`. README and SUBMISSION claimed invalid rows were "flagged, never dropped".
**How it was detected:** Audit run of `cli.run` on 10,000 quotes with one bad row each time: price `abc` → `ValueError` aborted the run; date `07/12/2026` → `TermSheetError` aborted the run; one invalid term sheet aborted the run; unknown `bond_id` → 9,999 rows out with no error and self-check ALL PASS. A NaN price got the misleading error "no convergence".
**Technical diagnosis (root cause):** Error isolation was implemented and tested only in `engine.run_batch`, using typed objects. The text-parsing layer above it was never tested with bad input.
**Fix:** Commit 81ae34e: per-row parsing and per-entry term-sheet validation; bad rows stay in `results.csv` with an error reason; non-finite or ≤ 0 prices rejected at validation (D-005).
**Regression test:** `tests/test_cli.py::test_cli_bad_rows_flagged_not_dropped_or_fatal` (bad price, bad date, NaN, short row, unknown id, invalid term sheet; rows out == rows in; good rows byte-identical). Failed before, passes after.
**Lesson:** Test error isolation at the system boundary (raw CSV/JSON), not only at the typed engine API.

**ID:** AI-006
**Date/time IST:** 2026-12-06 ~12:45 (found in audit; code from S4/S6)
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** `tests/factories.py::term_sheets`, `assume(compounding != SIMPLE)` guards in test_pricing, test_solver, test_risk
**What the AI generated:** A Hypothesis strategy that never drew `compounding`, plus guards written as if it did. All property tests silently covered PERIODIC only. The guard in `test_risk.py` was also broken: it called `prepare()`, which itself raises for SIMPLE with several flows.
**How it was detected:** Audit code review (`grep compounding tests/factories.py` → no match). After widening the strategy, five risk tests failed on the broken guard.
**Technical diagnosis (root cause):** The guards made the tests look mode-aware, but nothing checked that the excluded case was ever generated, so the guard code never ran.
**Fix:** Commit af43195 (strategy draws all four modes), commit f728f70 (risk guard skips the SIMPLE multi-flow case instead of erroring).
**Regression test:** `test_term_sheets_strategy_draws_every_compounding_mode` (ANNUAL, SIMPLE, CONTINUOUS failed before; all pass after).
**Lesson:** For every `assume`, confirm the strategy can produce the excluded value. Otherwise it documents coverage that does not exist.

**ID:** AI-007
**Date/time IST:** 2026-12-06 11:42 (generated), ~12:45 (detected)
**Tool:** Claude (claude.ai chat, Claude Opus 5.5)
**Step / file:** Pre-submission test protocol (reference values)
**What the AI generated:** Reference values for the audit: ACT/ACT ISDA 2023-12-15 → 2024-01-15 = 16/365 + 15/366, and the claim that QuantLib `Thirty360.USA` gives 180 days for 2023-02-28 → 2023-08-31.
**How it was detected:** The audit compared repo output with QuantLib 1.36: the repo gave 0.0848267086, identical to QuantLib. QuantLib `Thirty360.USA` returns 181.
**Technical diagnosis (root cause):** Off-by-one day count across the year boundary (2023-12-15 → 2024-01-01 is 17 days, so the value is 17/365 + 14/366), and a QuantLib behaviour stated from memory rather than run.
**Fix:** No code change: the repo was right. The reference values were corrected. The `eom`-dependent 30/360 US rule is recorded for the defense (audit F-17).
**Regression test:** Existing golden tests and the QuantLib oracle.
**Lesson:** AI-generated "expected" values need an independent oracle too. A mismatch can mean the reference is wrong.

**ID:** AI-008
**Date/time IST:** 2026-12-06 ~13:00
**Tool:** Claude (claude.ai chat, Opus 5.5) wrote the fix instruction; Claude Code (Opus 5.5) implemented it
**Step / file:** `src/yubi_pricing/pricing.py::_zero_time` (commit 9d4a244)
**What the AI generated:** The AI-004 fix applied the actual-days fallback whenever settlement→maturity had zero 30/360 length (`if t > 0 or S == M: return t`). AI-003 applies it only when the *whole* period has zero length.
**How it was detected:** After the strategy was widened (AI-006), Hypothesis found a FIXED 0%-coupon bond (issued 2000-04-28, maturing 2004-12-31, settling 2004-12-30) with an undefined yield, breaking RK-2. A ZERO with the same dates was then built for a QuantLib side-by-side check, and that comparison exposed the inconsistency. QuantLib 1.36 showed the zero got a yield (99.99728 at 1%, 99.88928 at 50%), while a fixed 0%-coupon bond with identical dates and cash flows was yield-undefined (100 at both), as in QuantLib.
**Technical diagnosis (root cause):** The fix instruction stated the condition too broadly, and the implementation followed it literally. Two instruments with identical cash flows followed different rules.
**Fix:** Commit 0e3a875: fallback only when the whole issue→maturity period has zero length, the same rule as AI-003. D-004 states the full rule and the QuantLib comparison.
**Regression test:** `test_D004_zero_coupon_settling_day_before_31st_maturity_has_undefined_yield` (failed before, passes after) and `test_zero_and_fixed_zero_coupon_consistent` (F-04 and 2004 dates, scalar and batch; the 2004 case failed before).
**Lesson:** A fix for an edge case must use the same rule as earlier fixes for similar cases. Add a consistency invariant: identical cash flows → identical price and yield definition.
