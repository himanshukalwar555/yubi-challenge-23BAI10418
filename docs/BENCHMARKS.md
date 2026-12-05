# BENCHMARKS.md

Every number below is copied from `docs/benchmarks/bench_n2000_seed99.json`, produced by
`uv run python scripts/bench.py` (defaults `--n 2000 --scalar 200 --seed 99`) on 2026-12-06.
Re-run `make bench` to reproduce. Timings vary run to run; the seed fixes the workload, not the clock.

## Environment
| Parameter | Value |
|---|---|
| OS | Windows-11-10.0.26300-SP0 (host, not Docker) |
| CPU | AMD64 Family 25 Model 80 (AuthenticAMD), 12 logical cores |
| RAM | 7.3 GB |
| Python / NumPy | 3.12.7 / 2.1.3 |
| Workload | 2,000 seeded bonds (`sample.make_portfolio`, seed 99), avg 38.7 cash flows/bond, mixed day counts / frequencies / zeros / amortizers |

## Results
| Path | Throughput | Notes |
|---|---|---|
| Scalar Decimal reference (prepare + yield solve), 200 bonds | 64 bonds/s | latency p50 5.7 ms, p95 67.0 ms, p99 117.0 ms |
| Vectorised batch, 1 process (`run_batch`, chunk 256) | 616 bonds/s | median of 3 runs: 3.24 s |
| Vectorised batch, 4 processes | 800 bonds/s | median of 3 runs: 2.50 s (Windows process spawn overhead at this N) |
| Vector kernels only (build arrays + masked solve), 1 process | 4,558 bonds/s | 0.44 s for 2,000 bonds |

Stage breakdown (1 process, 2,000 bonds): Decimal `prepare` (schedule, day counts, ICMA reference periods)
2.34 s vs vector build + solve 0.44 s. **`prepare` is about 72% of batch time.**

## Solver iterations (vectorised rtsafe, 2,000 bonds, all converged)
| Iterations | 1 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 11 | 12 | 13 | 14 | 15 | 20 | 49 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Bonds | 1 | 10 | 351 | 906 | 431 | 56 | 40 | 4 | 5 | 9 | 109 | 71 | 5 | 1 | 1 |

Max 49 <= 60 (SV-3). The 13–14 cluster and the single 49 are rows where Newton steps were rejected and
bisection took over. To investigate (better initial guess, e.g. a current-yield approximation).

## Parity and correctness numbers (from tests and the demo, not this script)
- PR-8: float batch vs Decimal on 10,000 random bonds, relative error <= 1e-9 (`test_PR_8_*`).
- QuantLib 1.36 oracle, 2,000 ACT/ACT ICMA bonds: clean price diff < 1e-8, accrued diff < 1e-9, schedules identical;
  1 row is a documented convention difference (DEFENSE_NOTES F-26).
- Demo self-check (Docker): PR-8 max |dy| = 1.18e-16 on 40 rows.

## What breaks at 10x and the remediation (DESIGN section 8)
1. Decimal `prepare` dominates (72%). Remedy: cache schedules/cash flows by term-sheet signature (X3; term sheets are
   frozen and hashable), and run `prepare` in worker processes (already supported, `workers=N`).
2. Process-pool overhead outweighs the gain at 2,000 bonds on Windows (800 vs 616 bonds/s). It amortises at larger N.
3. Padding waste for mixed maturities (K = longest bond): bucket rows by cash-flow count before building arrays.
