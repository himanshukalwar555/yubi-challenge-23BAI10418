# HANDOFF.md — state for the next session (overwrite at the end of every session)

Last updated: 2026-12-06 03:57 IST, by Claude Code (overnight autonomous session while the user slept).

## Start here
1. Follow CLAUDE.md §0 (read CLAUDE → PLAN → DESIGN → INVARIANTS → DECISIONS → this file).
2. **Next step = finish S15**: only `make freeze-check` is left, and it fails solely on the SUBMISSION.md header (needs the
   user's name/college/roll). Then **S16 docs**: README architecture is done; SUBMISSION.md is a DRAFT (691 words), and the user must review,
   rewrite into their own words, fill the header, and confirm D-001/D-002 wording; AI_LOG §2 is the user's and **S17 freeze**. S0–S14 are done. Optional before S16: solver initial guess (max 49 iterations seen) and X3 caching.
3. Environment works: uv 0.5.5, GNU make 4.4.1, Docker Desktop (engine 29.10.1, WSL2).
   - In PowerShell, refresh PATH first: `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`
   - Read UTF-8 files with Bash `cat` or the Read tool, **not** PowerShell 5.1 `Get-Content` (mojibake; DEFENSE_NOTES C-1).
   - Run modules locally with `PYTHONPATH=src` (`package = false`; Docker sets PYTHONPATH itself).
4. Git: `origin` = github.com/himanshukalwar555/yubi-challenge-23BAI10418 (public). Commit email = GitHub noreply (repo-local
   config). Keep the `Co-Authored-By: Claude` trailer (user decided). Never force-push. Push after every step (credentials cached).

## Waiting on the user (ask at the start of the next session)
- **D-001** (DECISIONS): settlement == maturity → price it (PR-7) or reject? Currently REJECTED; `test_PR_7_*` is skipped with reason.
  If the user says "price it": in `pricing.prepare`, allow S == M (one remaining flow on M with e = 0, so dirty = final flow and
  clean = 100 when accrual is complete), unskip the test, add `S > M -> TermSheetError`.
- **D-002** (DECISIONS): stub-period exponents (notional periods). Implemented provisionally; needs approval.
- **D-003**: solver tol 1e-15 on the Decimal path (tighter than DESIGN). FYI only.
- `SUBMISSION.md` header: full name, college, roll number.
- Was the starter kit AI-generated? Its `freeze_check.py` lint failure and the `mkdir -p out` Makefile bug (C-6) would then be AI_LOG entries.
- `AI_LOG.md` §2 "Where AI was NOT trusted": the user writes it.

## Module map (src/yubi_pricing)
schema (term sheet, JSON) → dates/daycount/calendars → schedule → cashflows → pricing (Decimal: `prepare`, `price`,
`dirty_and_derivative`) → solver (rtsafe) → risk → curve (z-spread) → vector + engine (float64 batch) → elasticity →
sample/cli/report/demo. Errors: `errors.py` (all derive from `PricingError`; `TermSheetError.rules` has rule codes).

## Facts and numbers so far (all from commands actually run)
- Tests: 242 passed, 1 skipped (PR-7). `make check` ~2 min, ~4 min with QuantLib installed (oracle 2,000 bonds).
- Coverage 97% (`make coverage`; raw: docs/benchmarks/coverage_2026-12-06.txt).
- QuantLib oracle: 1,999/2,000 match; 1 documented ICMA convention difference (DEFENSE F-26).
- `make run` COLD (fresh clone, all Docker caches/images removed): **111.7 s**, EXIT 0 (image 419 MB, `--no-dev`). Cached: ~14 s.
- Benchmarks (docs/BENCHMARKS.md): scalar 64 bonds/s (p99 117 ms); batch 616/s (1 proc), 800/s (4 procs); prepare = 72%.
- Solver: max 49 iterations on 1 of 2,000 bonds (<= 60, but close). Investigate a better initial guess (current-yield approx).

## Remaining plan
S15 fresh-clone timing + `--no-dev` image → S16 docs (hard start 15:00) →
S17 freeze (16:15). Stretch X1–X4 only after S16 is safe.

## Known risks
- Cold `make run` = 111.7 s on this machine and network; a slower grader network eats into the 68 s margin.
- `make check` is now ~2 min; if it slows the loop, mark the 10k PR-8 test `slow` and run it in `make check` only. Don't drop it.
- Docker's disk image is on C: (~23 GB free). Optional: move it to D:\DockerData in Docker Desktop settings.
