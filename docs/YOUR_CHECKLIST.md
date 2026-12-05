# YOUR_CHECKLIST.md — what YOU (the human) must do

## A. Before you start (tonight, ~20 min)
- [ ] Install: **VS Code**, **Git**, **Docker Desktop** (start it, confirm `docker run hello-world`), **uv** (`pip install uv` or the official installer), **Python 3.12**.
- [ ] Install the **Claude Code extension** in VS Code and sign in.
- [ ] Unzip this kit into a folder named `yubi-challenge-<YOURROLLNO>`, open that folder in VS Code.
- [ ] `git init` -> create a **public** GitHub repo with the same name -> `git remote add origin ...`.
- [ ] First commit: `git add -A && git commit -m "chore: starter kit" && git push -u origin main`.
- [ ] Open Claude Code in VS Code and send exactly: **`/next`** (it will start Step S0).
- [ ] Write down: Full name, college, roll number (needed for the submission).

## B. During the build (the loop)
1. Type `/next` in Claude Code. It reads CLAUDE.md + PLAN.md and does the next step test-first.
2. When it reports, **read the diff**. You must be able to explain it in the live defense. Ask it "why" if unclear.
3. Run `make check` yourself. Green? `git push`.
4. If the AI got something wrong at any point, run `/log-ai` (or tell it) — **real entries only**.
5. Bring design questions or surprises back to the planning chat (claude.ai), not into ad-hoc code changes.
6. If you open a fresh Claude Code session/context gets long: just type `/status` then `/next`. Nothing is lost — PLAN.md is the memory.

## C. Time gates (IST)
| Time | Gate |
|---|---|
| 13:00 | S10 (batch engine) done, else cut X items and S11 optimiser |
| 15:00 | Start S16 (docs) no matter what |
| 15:45 | `make run` from a **fresh clone** works, timed |
| 16:15 | **FREEZE**: `make freeze-check` green, stop coding |
| 16:30 | Submit to coordinator (30 min buffer before the 17:00 hard cutoff) |

## D. Freeze & submit procedure
1. `make wordcount` <= 800; fill SUBMISSION.md header (name, roll, repo URL).
2. The header needs a commit SHA but committing changes the SHA. Do this: commit all work -> note that SHA (`git rev-parse HEAD`) -> put it in SUBMISSION.md as **the SHA of the code commit** (write "Target commit: <that SHA> (code; docs-only commit follows)") -> commit docs -> **submit the SHA of the final docs commit** in your message to the coordinator. Simplest and safest alternative: submit the final HEAD SHA in the email and keep the header line as "see submission message / tag `submission`".
3. `git tag submission && git push origin main --tags`.
4. Fresh-clone test: `git clone <url> /tmp/verify && cd /tmp/verify && time make run`.
5. Send the coordinator: (1) Full name & roll number, (2) "Problem 1 – High-Precision Bond Pricing Engine", (3) repo URL, (4) frozen commit SHA.
6. **Do not push anything afterwards.**

## E. Live-defense prep (20% of grade) — be able to explain
- Why Decimal reference + float fast path, and how parity is proven (PR-8).
- Day-count/ICMA street convention and `w` fractional period.
- Why safeguarded Newton, and what happens when price is out of range.
- What breaks at 10x and your remediation (schedule caching, multiprocessing, compiled kernel).
- Your AI_LOG instance: the bug, the diagnosis, the test.
- Be ready to change a constraint live (e.g. a new day-count, different compounding) — know where in the code it plugs in.
