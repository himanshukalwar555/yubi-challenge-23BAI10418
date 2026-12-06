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

---

**ID:** AI-009
**Date/time IST:** 2026-12-06 ~14:30 (detected), 15:29 (fixed)
**Tool:** Claude Code (Opus 5.5)
**Step / file:** S7 / `src/yubi_pricing/pricing.py::prepare` (line from commit b975fe6)
**What the AI generated:** The remaining fraction of the current coupon period as `w = DCF(S,N)/DCF(P,N)` for every day count, including 30/360.
**How it was detected:** Pre-evaluation audit F-09. 300 out-of-sample bonds were priced by QuantLib 1.36 from hidden yields (`audit_tmp/gen_oos.py oos 424242 300 200`), run through the CLI, and compared with `python -I audit_tmp/analyze_oos.py oos_out/results.csv oos/expected.csv`. 30/360 US bond OOS/424242/00175, settling 2041-07-31, had |dy| = 8.711e-03.
**Technical diagnosis (root cause):** 30/360 is not additive. `DCF(P,S) = 330/360` but `DCF(S,N) = 31/360`, so accrued plus remaining time came to 361/360 of a period. QuantLib and Excel (`COUPDAYSNC`) use E - A: `w = 1 - DCF(P,S)/DCF(P,N)`.
**Fix:** Commit 782a4d3 (D-006): E - A for 30/360 US and 30E/360. The AI-003/D-004 rules are unchanged. 298/300 oracle bonds now match exactly; ICMA and the other day counts are byte-identical. The remaining 2 gaps are the February end-of-month rule and are left OPEN in D-006.
**Regression test:** `test_F09_settlement_on_31st_matches_quantlib_usa` (failed before, passes after); `test_F09_feb_end_without_eom_matches_quantlib_bond_basis`; strict xfail `test_F09_feb_end_without_eom_vs_quantlib_usa`.
**Lesson:** Oracle tests must include settlement dates on the 31st and at the end of February; regular mid-month dates hide day-count non-additivity.

---

**ID:** AI-010
**Date/time IST:** 2026-12-06 ~14:35 (detected), 15:33 (fixed)
**Tool:** Claude Code (Opus 5.5)
**Step / file:** S10 / `src/yubi_pricing/engine.py::_prepare_rows` (commit 4eadfee)
**What the AI generated:** Per-row isolation that caught only `PricingError`. A `decimal.Overflow` raised while building cash flows escaped and aborted the whole batch.
**How it was detected:** Audit F-03. A sample portfolio with `"face": 1e999999999` (a JSON number literal) passes schema validation. Run with `audit_tmp/run_measured.sh h_hugeexp_json ...`, it died with `decimal.Overflow: [<class 'decimal.Overflow'>]` in `cashflows.py:64`, exit 1 and no results.csv.
**Technical diagnosis (root cause):** The Decimal context traps Overflow/InvalidOperation, and those are `ArithmeticError` subclasses, not `PricingError`. The isolation boundary assumed every failure was a typed library error.
**Fix:** Commit 7d46809: `_prepare_rows` also catches `ArithmeticError` and flags the row "ArithmeticError: Overflow in Decimal arithmetic (values out of range)".
**Regression test:** `test_F03_huge_face_flags_that_row_and_prices_the_rest` (failed before, passes after).
**Lesson:** An isolation boundary must catch what the arithmetic can raise, not only the library's own exception types.

---

**ID:** AI-011
**Date/time IST:** 2026-12-06 ~14:35 (detected), 15:33 (fixed)
**Tool:** Claude Code (Opus 5.5)
**Step / file:** `src/yubi_pricing/cli.py::run`, `demo.py::main` (commit 81ae34e)
**What the AI generated:** Input files read with `read_text("utf-8")` and no top-level handling. A BOM in portfolio.json, one non-UTF-8 byte, 10,000-deep JSON, a 100,000-digit integer, or an empty curve or demand file each ended in a raw traceback, with no output.
**How it was detected:** Audit F-06, the hostile-file suite (`audit_tmp/gen_hostile.py`, each case run in Docker with `run_measured.sh`). For example, bom_portfolio printed `TermSheetError: invalid JSON: Unexpected UTF-8 BOM`, and deep_json printed `RecursionError`.
**Technical diagnosis (root cause):** Only row-level failures were designed for. File-level failures, including four untyped ones (UnicodeDecodeError, RecursionError, ValueError, decimal.Overflow), had no boundary.
**Fix:** Commit 7d46809: each file is loaded through `_load`, which raises a typed `InputFileError` naming the file. `cli.main`/`demo.main` print `error: <file>: <reason>` and exit 2. portfolio.json is read as `utf-8-sig`.
**Regression test:** `test_F06_bom_portfolio_is_accepted` and `test_F06_bad_input_file_is_one_line_exit_2` (non-UTF-8 quotes, deep JSON, header-only curve); all failed before.
**Lesson:** Test whole-file hostile inputs, not just bad rows.

---

**ID:** AI-012
**Date/time IST:** 2026-12-06 ~14:35 (detected), 15:37 (fixed)
**Tool:** Claude Code (Opus 5.5)
**Step / file:** `src/yubi_pricing/cli.py::_load_portfolio` (commit 81ae34e)
**What the AI generated:** `sheets[ts.bond_id] = ts`, so a bond_id defined twice was silently priced with the last definition.
**How it was detected:** Audit F-04. The sample portfolio plus a second SAMPLE-0002 entry with coupon 0.2 (`audit_tmp/hostile/dup_portfolio`) returned `self-check: ALL PASS`, and SAMPLE-0002's yield moved from 0.1054000005 to 0.3245960497 with no flag.
**Technical diagnosis (root cause):** A dict keyed by id was used without checking for uniqueness. An ambiguous input was resolved silently instead of being rejected.
**Fix:** Commit 371ce9e: duplicate ids are removed from the priced set, and every quote for them is flagged "duplicate bond_id in portfolio".
**Regression test:** `test_F04_duplicate_bond_id_flags_every_quote_for_it` (failed before, passes after).
**Lesson:** Building a map from input data needs an explicit uniqueness rule.

---

**ID:** AI-013
**Date/time IST:** 2026-12-06 ~14:30 (detected), 15:37 (fixed)
**Tool:** Claude Code (Opus 5.5)
**Step / file:** S12 / `src/yubi_pricing/report.py::to_csv` (commit 24d5208)
**What the AI generated:** results.csv built with `",".join(values)` and no quoting. Only the error column had commas replaced. `to_html` re-split each line on `,`.
**How it was detected:** Audit F-07. Ids containing `,`, a newline or a leading `"` (`audit_tmp/gen_inj.py`) produced `csv.reader rows 14 lens [1, 12, 13]` where 16 rows of 12 fields were expected.
**Technical diagnosis (root cause):** A hand-rolled CSV writer assumed text fields never contain delimiters. bond_id and settlement_date are echoed from input.
**Fix:** Commit 371ce9e: `csv.writer` with QUOTE_MINIMAL and `"\n"`; `to_html` reads rows back with `csv.reader`. Sample and OOS outputs are byte-identical to before.
**Regression test:** `test_F07_results_csv_round_trips_any_bond_id` (failed before, passes after).
**Lesson:** Use the standard CSV writer for any field that echoes input.
