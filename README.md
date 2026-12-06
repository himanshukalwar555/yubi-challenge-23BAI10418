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
```
term sheet JSON ─► schema (frozen, validated, exact Decimal) ─► schedule (backward from maturity, EOM, stubs)
   calendars (holidays = input data) + daycount (ACT/360, ACT/365F, 30/360 US, 30E/360, ACT/ACT ISDA/ICMA)
        ─► cashflows (fixed / zero / amortizing + balloon) ─► pricing.prepare (exponents, accrued)
              ├─► Decimal reference: price, solver (safeguarded Newton), risk, curve z-spread
              └─► engine + vector: float64 (N x K) batch: masked Newton, closed-form risk, chunks, processes
   elasticity (log-log OLS, seeded bootstrap) ─► cli / demo ─► out/results.csv + out/report.html
```
The float batch and the Decimal reference consume the *same* `prepare()` output, so their agreement (PR-8,
<= 1e-9 relative on 10,000 bonds) measures arithmetic only. QuantLib 1.36 is an independent oracle (tests only).
Docs: `docs/DESIGN.md` (formulation), `docs/INVARIANTS.md` (test spec), `docs/DECISIONS.md` (deviations),
`docs/BENCHMARKS.md` (measured numbers), `docs/DEFENSE_NOTES.md` (findings worth discussing).

## Run your own data
Put four files with exactly these names in one directory: `portfolio.json`, `quotes.csv`, `curve.csv`,
`demand.csv`. Then either:
```bash
make run DATA=/path/to/dir          # Docker; <dir> is mounted read-only in place of data/sample; output -> out/
```
or the CLI inside the image (any file names):
```bash
docker run --rm -v "/path/to/dir:/in:ro" -v "$PWD/out:/app/out" yubi-pricing:0.1.0   python -m yubi_pricing.cli run --portfolio /in/portfolio.json --quotes /in/quotes.csv   --curve /in/curve.csv --demand /in/demand.csv --out /app/out
```
or without Docker (after `make setup`; bash syntax):
```bash
PYTHONPATH=src uv run python -m yubi_pricing.cli run --portfolio my.json --quotes quotes.csv --curve curve.csv --demand demand.csv --out out
PYTHONPATH=src uv run python -m yubi_pricing.cli generate --out data/sample   # regenerate the seeded sample
```
Invalid rows are flagged per row in `results.csv` (`error` column); the rest of the batch is priced.

### Input schema
Examples of every file: `data/sample/`. The authoritative term-sheet model is `src/yubi_pricing/schema.py`.
- `portfolio.json`: a JSON array of term sheets. Required: `bond_id`, `issue_date`, `maturity_date` (ISO
  dates), `coupon_rate` (annual fraction, string, e.g. `"0.05"`), `frequency` (1, 2, 4, 12), `day_count`
  (`ACT/360`, `ACT/365F`, `30/360 US`, `30E/360`, `ACT/ACT ISDA`, `ACT/ACT ICMA`). Optional: `face` (default
  `"100"`), `coupon_type` (`FIXED`/`ZERO`), `compounding` (`PERIODIC`/`ANNUAL`/`SIMPLE`/`CONTINUOUS`), `bdc`
  (`UNADJUSTED`/`FOLLOWING`/`MODIFIED_FOLLOWING`/`PRECEDING`), `eom`, `first_coupon_date`,
  `penultimate_coupon_date`, `holidays` (list of dates), `amortization` (list of `{date, amount}`).
  Money and rates as strings or JSON numbers (parsed exactly as Decimal); unknown fields are rejected.
- `quotes.csv`: header `bond_id,settlement_date,clean_price` (clean price per 100 face). One output row per quote.
- `curve.csv`: header `tenor,zero_rate`; tenor like `1W`, `30D`, `3M`, `2Y` or years; zero rate as a fraction
  (continuous compounding).
- `demand.csv`: header `price,quantity`; at least 3 rows, both positive, prices must vary.

## Repo layout
```
README.md  SUBMISSION.md  AI_LOG.md  Dockerfile  Makefile  pyproject.toml  uv.lock
src/yubi_pricing/   modular engine      tests/   unit, property, invariant, oracle
docs/               design, invariants, benchmarks      scripts/  bench, freeze-check, wordcount
```
