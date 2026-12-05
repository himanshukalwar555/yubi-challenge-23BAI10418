---
description: Do the next unchecked step in PLAN.md, test-first, following CLAUDE.md
---
Follow the Session protocol in CLAUDE.md exactly:
1. Read CLAUDE.md, PLAN.md, docs/DESIGN.md, docs/INVARIANTS.md, docs/DECISIONS.md (if present).
2. Identify the first unchecked step in PLAN.md and state it in one sentence.
3. Write the tests first (map to INVARIANTS IDs), confirm they fail, then implement.
4. Run `make check` until green. Do not weaken tests.
5. Tick the step in PLAN.md with a note and commit `S<id>: <summary>`. Append a line to the Progress log.
6. If any AI-generated code was wrong this session, add a truthful AI_LOG.md entry.
7. Finish with the 5-line report (done / tests / deviations / risks / next step). Do not start the next step.
