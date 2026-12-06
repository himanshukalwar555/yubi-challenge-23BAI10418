# AI_LOG.md — AI assistance audit log (mandatory deliverable)

> Honesty rule: log only things that really happened. Do not fabricate entries. Update during the build, not at the end.

## 1. Tools used
| Tool | Version / model | Used for |
|---|---|---|
| Claude (claude.ai chat) | Claude Sonnet 5.5 | Architecture, design, invariant list, plan, review |
| Claude Code (VS Code extension) | Claude Opus 5.5 (claude-opus-5-5) | Implementation, tests, refactors |
| _other (Copilot, etc.)_ | | |

## 2. Where AI was NOT trusted (human-owned decisions)
<!-- DRAFT by Claude Code (2026-12-06 ~06:00 IST) from what the repo records. The author must check each line,
     rephrase it, delete anything untrue, and add their own items, then delete this comment. -->
- **Privacy of my identity.** The AI's first commits used my personal email. I refused to publish it in a public repo:
  history was rewritten to my GitHub noreply address before the first push, and I recreated the GitHub repo empty so no
  force-push was needed (DEFENSE_NOTES C-2).
- **Attribution.** I chose to keep the `Co-Authored-By: Claude` trailer on every commit, so AI involvement is visible in
  the history rather than hidden.
- **Submission text and defense narrative.** The AI drafted SUBMISSION.md from measured numbers; I rewrote it in my own
  words and checked every number against `docs/benchmarks/` (also enforced by `tests/test_docs.py`).
- _[Add your own: e.g. diffs you read and pushed back on, design choices from the planning chat you changed, anything
  you verified by hand. Only real ones.]_
- Transparency: D-001 (settlement on maturity) and D-002 (stub exponents) were **not** human-owned. I delegated both
  to Claude Code; its reasoning is in `docs/DECISIONS.md`, and I must be able to defend it.

## 3. Flawed-AI instances (need >= 1 real one)

### Entry template — copy for every instance
**ID:** AI-001
**Date/time IST:** 
**Tool:** 
**Step / file:** 
**What the AI generated:** (the flawed logic / assumption, 1-3 lines)
**How it was detected:** (which test / invariant ID / manual check)
**Technical diagnosis (root cause):** 
**Fix:** (what changed, commit SHA)
**Regression test:** (test name that now guards it)
**Lesson:** 

---
<!-- Entries go below -->

**ID:** AI-001
**Date/time IST:** 2026-12-06 01:05
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S0 / `Makefile`, `Dockerfile`, `AI_LOG.md`, `.vscode/settings.json`
**What the AI generated:** A Python one-off edit script using `Path.write_text()` on Windows, which silently rewrote LF line endings as CRLF in every touched file (and one of its string replacements did not match, so the Dockerfile change was silently skipped).
**How it was detected:** Manual review of `git diff --stat`: a 3-line change showed as whole-file rewrites (84 lines changed in `Makefile`); the Dockerfile diff was missing the intended `UV_PYTHON_DOWNLOADS` line.
**Technical diagnosis (root cause):** On Windows, text-mode writes translate `\n` to `os.linesep` (`\r\n`) unless `newline="\n"` is passed. CRLF in Makefile recipes / Dockerfile continuation lines can break GNU make and `\` line continuations inside Linux containers. The skipped replacement was not checked because the script didn't assert that each replace changed anything.
**Fix:** Converted files back to LF; applied the Dockerfile edit explicitly and verified the diff; added `.gitattributes` (`* text=auto eol=lf`) so git normalises line endings regardless of editor/tool.
**Regression test:** No automated test yet. Guard is `.gitattributes`. The Docker build (S0/S15) will exercise the Dockerfile in Linux.
**Lesson:** On Windows, never write repo files with default text-mode newline handling. Review `git diff --stat` for unexpectedly large diffs, and assert that scripted replacements actually matched.

**ID:** AI-002
**Date/time IST:** 2026-12-06 03:03
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S2 / `tests/test_daycount.py::test_DC_3_additivity`
**What the AI generated:** An additivity property test `DCF(a,b) + DCF(b,c) == DCF(a,c)` with a fixed *absolute* tolerance of `1e-25`, assuming 28-digit Decimal results are accurate to ~1e-28 in absolute terms.
**How it was detected:** Hypothesis found a falsifying example (DC-3): 1971-01-01 .. 1971-01-02 .. 2070-01-01 under ACT/360. The difference was exactly `1E-25`.
**Technical diagnosis (root cause):** Decimal precision is in *significant digits*, not decimal places. A 99-year ACT/360 fraction is ~100.4, so its last digit sits near 1e-26. Each of the two rounded terms carries up to half an ulp of error, and their sum can differ from the single rounded total by ~1e-25. The implementation was right; the test's error model was wrong.
**Fix:** Tolerance made relative to the context precision: `|sum - whole| <= 1e-26 * (1 + whole)`. That is still about 10^14 times tighter than the INVARIANTS Decimal tolerance (1e-12). Commit 27958fb.
**Regression test:** `test_DC_3_additivity` (Hypothesis, derandomized via `tests/conftest.py`, so this example is now replayed on every run).
**Lesson:** For Decimal/float tolerances, reason in significant digits (relative error), not absolute decimal places.

**ID:** AI-003
**Date/time IST:** 2026-12-06 03:17
**Tool:** Claude Code (Claude Opus 5.5)
**Step / file:** S6 / `src/yubi_pricing/pricing.py::prepare`
**What the AI generated:** The remaining-period fraction `w = DCF(S,N) / DCF(P,N)` with a guard that *raised* `DayCountError` when `DCF(P,N) == 0`, on the assumption that a real coupon period never has zero day-count length.
**How it was detected:** Hypothesis (S7 test `test_PR_1_yield_of_price_round_trip`) generated a valid 1-day bond, issued 2000-01-30 and maturing 2000-01-31, under 30/360 US. Its only period has 30/360 length 0 (the 31st counts as the 30th), so a valid term sheet could not be priced.
**Technical diagnosis (root cause):** 30/360 conventions are not strictly monotone in calendar days: `DCF(30th, 31st) = 0`. The S6 tests drew bonds of 1 day to 40 years but never hit this pair; the solver tests' extra draws did.
**Fix:** When the period's day-count length is 0, the remaining fraction is measured in actual days: `days(S,N)/days(P,N)`. Accrued stays `O*c*DCF(P,S)` = 0, consistent with the convention.
**Regression test:** `tests/test_pricing.py::test_zero_length_30_360_period_is_priced`, plus the derandomized Hypothesis example database replays it.
**Lesson:** "Can't happen" guards on valid input are bugs. Property tests with wide date ranges find convention corners that hand-written tables miss.
