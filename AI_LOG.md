# AI_LOG.md — AI assistance audit log (mandatory deliverable)

> Honesty rule: log only things that really happened. Do not fabricate entries. Update during the build, not at the end.

## 1. Tools used
| Tool | Version / model | Used for |
|---|---|---|
| Claude (claude.ai chat) | Claude Sonnet 5.5 | Architecture, design, invariant list, plan, review |
| Claude Code (VS Code extension) | Claude Opus 5.5 (claude-opus-5-5) | Implementation, tests, refactors |
| _other (Copilot, etc.)_ | | |

## 2. Where AI was NOT trusted (human-owned decisions)
- _e.g. final choice of rounding convention, benchmark interpretation, trade-off narrative_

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
