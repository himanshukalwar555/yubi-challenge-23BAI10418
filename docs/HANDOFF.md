# HANDOFF.md — state for the next session (overwrite at the end of every session)

Last updated: 2026-12-06 ~03:00 IST, by Claude Code (overnight autonomous session, user asleep until morning).

## Start here
1. Follow CLAUDE.md §0 (read CLAUDE → PLAN → DESIGN → INVARIANTS → DECISIONS → this file).
2. Next step = first unchecked box in `PLAN.md`.
3. Environment works: uv 0.5.5, GNU make 4.4.1, Docker Desktop (engine 29.10.1, WSL2). `make check` green.
   In PowerShell, a shell started before the installs may not see them on PATH. Fix with
   `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`.
   Read UTF-8 files with Bash `cat` or the Read tool, **not** PowerShell 5.1 `Get-Content`: it shows mojibake (DEFENSE_NOTES C-1).
4. Git: remote `origin` = github.com/himanshukalwar555/yubi-challenge-23BAI10418 (public). Commit email must be the
   GitHub noreply address (repo-local config is set). Keep the `Co-Authored-By: Claude` trailer (user decided). Never force-push.
   Pushing works (credentials cached); push after each finished step.

## Waiting on the user
- **D-001** (docs/DECISIONS.md): settlement == maturity allowed (PR-7) or rejected? Needed before S6.
- `SUBMISSION.md` header: full name, college, roll number.
- Was the starter kit AI-generated? If yes, its `scripts/freeze_check.py` lint failure = a real AI_LOG entry.
- `AI_LOG.md` §2 "Where AI was NOT trusted": the user writes it.

## Conventions decided so far (code)
- All errors derive from `errors.PricingError`; `TermSheetError.rules` carries rule codes, and tests assert the code.
- Public parse API: `schema.parse_term_sheet / load_term_sheet(s) / dump_term_sheet / parse_settlement`. Direct
  `TermSheet(...)` construction raises pydantic's `ValidationError`, so use the parse functions at boundaries.
- Decimals: never from float. JSON goes through `json.loads(parse_float=Decimal)`.
- Accrual dates are unadjusted; `bdc` + `holidays` adjust payment dates only.
- Amortization entries are strictly inside (issue, maturity), sum < face, and the remainder (balloon) is paid at maturity.
  Whether amortization dates must coincide with coupon dates is checked in S5 (cashflows), not in the schema.
- Live-defense material goes in `docs/DEFENSE_NOTES.md` (findings + user corrections). Flawed-AI code goes in `AI_LOG.md`.

## Known risks
- Cold `docker build` = 133 s of the 180 s `make run` budget. Fix in S15 (drop dev deps from the image).
- Docker's disk image is on C: (about 23 GB free). Moving it to D:\DockerData via Docker Desktop settings is optional.
