# CLAUDE.md — Standing orders (re-read at the START of EVERY session)

Project: **Yubi Engineering Campus Challenge — Problem 1: High-Precision Bond Pricing Engine**
Hard deadline: **Sunday 2026-12-06, 17:00 IST**. No commits after that. Internal freeze target: **16:15 IST**.
Grading: Correctness & invariants 35% · Engineering rigor 25% · Performance/quant depth 20% · Live defense 20%.

## 0. Session protocol (follow literally, every session)
1. Read, in this order: `CLAUDE.md` → `PLAN.md` → `docs/DESIGN.md` → `docs/INVARIANTS.md` → `docs/DECISIONS.md` (if it exists) → `docs/HANDOFF.md` (session-to-session state; overwrite it at session end).
2. Find the **first unchecked step** in `PLAN.md`. Work on that step only. Do not jump ahead, do not start "nice to haves".
3. **Tests first**: write the tests for the step from `docs/INVARIANTS.md`, watch them fail, then implement.
4. Run `make check` (ruff + mypy + pytest). A step is done only when it is green.
5. Tick the box in `PLAN.md`, add a one-line note and the commit short-SHA. Commit as `S<id>: <summary>`.
6. If AI-generated code was wrong at any point this session, append an entry to `AI_LOG.md` (see §5).
7. End the session with a 5-line report: done / tests added / deviations / risks / next step.

If the user says "continue" or "next", that means: run this protocol again from step 1.

## 1. Non-negotiable mandates (disqualification risks)
- **One command**: `make run` builds the Docker image and runs the end-to-end demo on sample data in **< 180 s**.
- **Strict pinning**: every dependency is `==` pinned in `pyproject.toml`, `uv.lock` is committed, Docker base image tag is exact. Never add `>=`, `~=`, `^`, or `latest`. Never add a dependency without asking the user.
- **No hardcoding / lookup tables / over-fitting**: all pricing is driven by the term-sheet schema and formulas. No per-ISIN branches, no embedded expected answers outside `tests/`. The grader uses out-of-sample bonds and stress workloads.
- **Determinism**: no `datetime.now()`, no unseeded randomness, `PYTHONHASHSEED=0`. Same input -> byte-identical output.
- **Invariant tests** are the product. Every ID in `docs/INVARIANTS.md` must map to at least one test (name the test `test_<ID>_...`).
- **Freeze**: nothing is pushed after 17:00 IST. Never rewrite history of the submitted branch.
- **Write-up** `SUBMISSION.md` <= **800 words** (checked by `make wordcount`).

## 2. Engineering standards
- Python **3.12**. Source in `src/yubi_pricing/`. Type hints everywhere; `mypy --strict` clean on `src/`.
- `ruff` clean (lint + format). Functions small and pure; no global mutable state; term sheets are frozen/immutable.
- **Money math**: reference path uses `decimal.Decimal` (context precision 28, explicit rounding mode, never construct Decimal from float). Fast path uses NumPy `float64`. The two must agree (see INVARIANTS PR-8).
- Invalid input raises a **typed exception** from `errors.py` (never a bare `ValueError`/`assert`, never return NaN/inf silently).
- Docstrings state the formula and the convention (cite ISDA/ICMA name) for every pricing/daycount function.
- Public behaviour changes require a test change in the same commit.
- Keep modules <= ~300 lines. Prefer clarity over cleverness: the author must be able to **defend every line live**.

## 3. Scope discipline
- Priorities in `PLAN.md`: **MUST** > **SHOULD** > **STRETCH**. Do not touch STRETCH until all MUST + SHOULD are green.
- If you think the design in `docs/DESIGN.md` is wrong or a better approach exists: **stop**, write a short entry in `docs/DECISIONS.md` (context / options / choice), tell the user, and wait. Do not silently deviate.
- If a step is taking more than 2x its time budget, stop and report; the user will cut scope.

## 4. Things you must NEVER do
- Never fabricate benchmark numbers, test results, or AI-log entries. Every number in docs comes from a command you actually ran (store raw output in `docs/benchmarks/`).
- Never mark a step done with failing/skipped-without-reason tests.
- Never `git push --force`, never commit after the deadline, never commit secrets or large data (> 5 MB).
- Never weaken a test to make it pass; fix the code or raise it with the user.
- Never use QuantLib inside `src/` — it is a **test oracle only** (`tests/oracle/`, skipped if not installed).

## 5. AI audit log (mandatory deliverable — `AI_LOG.md`)
Whenever you (or any AI tool) produce code/logic that turns out **wrong, subtly buggy, or based on a wrong assumption**, append an entry immediately, truthfully, in the template in `AI_LOG.md`: what was generated, how it was detected (which test/invariant), root-cause diagnosis, the fix, and the regression test. The submission needs >= 1 real instance; real ones are expected. **Do not invent entries.** Also keep the "Tools used" table current.

## 6. Commands cheat-sheet
`make setup` · `make check` · `make test` · `make bench` · `make run` · `make wordcount` · `make freeze-check`
Slash commands (VS Code Claude Code): `/next` · `/status` · `/log-ai` · `/freeze-check`
