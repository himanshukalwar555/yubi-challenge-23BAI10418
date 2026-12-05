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
