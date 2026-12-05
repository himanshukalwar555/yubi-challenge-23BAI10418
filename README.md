# Yubi Challenge — Problem 1: High-Precision Bond Pricing Engine

Deterministic, term-sheet-driven bond pricing: schedules, day-counts, price/yield, risk, curve pricing, and demand elasticity.

## Run (one command, < 3 minutes)
```bash
make run
```
This builds the Docker image, prices a seeded sample portfolio end to end, and writes `out/results.csv` and `out/report.html`.

## Develop
```bash
make setup     # uv sync (pinned)
make check     # ruff + mypy --strict + pytest
make bench     # benchmarks -> docs/benchmarks/
```

## Architecture
_(fill in at S16: the flow diagram from docs/DESIGN.md §4, 6-8 lines)_

## Repo layout
```
README.md  SUBMISSION.md  AI_LOG.md  Dockerfile  Makefile  pyproject.toml  uv.lock
src/yubi_pricing/   modular engine      tests/   unit, property, invariant, oracle
docs/               design, invariants, benchmarks      scripts/  bench, freeze-check, wordcount
```
