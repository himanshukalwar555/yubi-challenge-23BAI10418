# DEFENSE_NOTES.md — talking points for the live defense (20% of grade)

Things found while building that are worth saying out loud, plus every time the user
corrected the AI. Real events only, newest last. (Flawed-AI *code* goes in `AI_LOG.md`.)

## A. Engineering findings worth mentioning

| # | Step | Finding | Why it matters / what we did | Where |
|---|---|---|---|---|
| F-1 | S1 | **pydantic routes JSON numbers through `float`.** Probe: JSON `0.1000000000000000055511151231257827` became `Decimal('0.1')`. | Silent precision loss on the input boundary of a "high-precision" engine. We parse JSON ourselves with `json.loads(parse_float=Decimal)` and reject Python floats (`float_not_allowed`). | `schema.py::_json`, `test_json_number_keeps_full_decimal_precision` |
| F-2 | S1 | **`hash(datetime.date)` depends on `PYTHONHASHSEED`.** Seed 0 vs 1 gave different hashes for the same date. | A `set`/`frozenset` of holidays iterates in a different order per process, which can break byte-identical output (PR-9). Holidays are stored as a sorted, de-duplicated tuple. | `schema.py::_holidays`, `test_holidays_sorted_and_deduplicated` |
| F-3 | S1 | Each validation rule has a **machine-readable rule code** on `TermSheetError.rules`, and each test asserts the exact code. | A test cannot pass because a *different* rule happened to fire. Also gives the batch engine clean per-row error reporting. | `errors.py`, `test_PR_10_*` |
| F-4 | S0 | Cold `docker build` takes **133 s** of the 180 s `make run` budget. | Likely cause: dev tools (mypy, ruff, pytest, hypothesis) are installed in the image. Fix planned in S15 (`uv sync --no-dev` or a slimmer group). | `PLAN.md` S0 note |
| F-5 | S1 | Spec conflict: INVARIANTS **PR-7** prices settlement == maturity, but the adversarial table says `maturity <= settlement` is *rejected*. | Logged as **D-001** in `docs/DECISIONS.md`, waiting for the user's call. | `docs/DECISIONS.md` |
| F-6 | S2 | **ICMA reference periods must use the schedule's anchor.** Jan-31 + 1 month = Feb-29, but Feb-29 - 1 month = Jan-29. Measured from the wrong anchor, a regular period stops being regular and DCF != 1/f. | `IcmaPeriod.backward` says which end anchors the reference periods (backward from maturity for first stubs, forward for last stubs). ISDA memo's short-final example only passes with forward anchoring. Caught while writing DC-5, before the test ran. | `daycount.py::_act_act_icma`, `test_DC_5_*`, golden row 2000-01-30 |
| F-7 | S2 | Month arithmetic always computes `add_months(anchor, k*step)`, never repeated single steps. | Repeated steps drift: 31 -> 30 (Apr) -> 30 forever. | `dates.py::add_months` |
| F-8 | S2 | Hypothesis broke the AI's first DC-3 additivity tolerance (absolute 1e-25). Over 99 years DCF ~ 100, and 28 significant digits means ~1e-26 per term. | Tolerance made relative to the context precision (1e-26 * (1+value)), still 10^14x tighter than the spec's 1e-12. Shows *why* the reference path has a declared precision. | `test_DC_3_additivity` |
| F-9 | S4 | F-6 showed up again at schedule level: for a monthly grid anchored on Aug-31 (no EOM), the period [May-31, Jun-30] is regular, but `Jun-30 - 1 month = May-30`. | `IcmaPeriod` now carries the schedule's **anchor**, and both the regular flag and the ICMA reference periods are computed on that one grid. Property test: every regular period has DCF exactly 1/f. | `schedule.py::_is_grid_pair`, `test_DC_5_icma_uses_schedule_anchor_not_period_end`, `test_regular_icma_periods_are_exactly_one_over_f` |
| F-10 | S4 | Stub policy: backward generation gives only a short first stub implicitly. A long first stub or any final stub needs explicit `first_coupon_date` / `penultimate_coupon_date` (same as QuantLib `Schedule` with `firstDate`/`nextToLastDate`). | Defensible, explicit, and matches market term sheets, which state irregular dates. | `schedule.py` docstring |

## B. Times the user corrected the AI / the AI was wrong (non-code)

| # | When (IST) | What happened | Lesson |
|---|---|---|---|
| C-1 | 2026-12-06 01:45 | In `/status` the AI claimed `docs/INVARIANTS.md` and `docs/DECISIONS.md` were corrupted (mojibake like `â€”`). **Wrong:** the files are valid UTF-8. Windows PowerShell 5.1 `Get-Content` decodes BOM-less files as ANSI, so the *display* was garbled, not the files. Caught by the AI itself at 03:00 with `file docs/*.md` and a grep for `â€` (0 hits). | Verify an encoding claim with a byte-level check before reporting it as a risk. |
| C-2 | 2026-12-06 02:40 | The user did not want their personal email in a public repo. AI rewrote the (unpushed) history to the GitHub noreply address; the user recreated the GitHub repo empty, so no force push was needed. | Set the commit identity before the first commit. |
