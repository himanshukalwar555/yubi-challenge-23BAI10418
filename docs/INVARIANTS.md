# INVARIANTS.md — Test specification (every ID needs a `test_<ID>_*`)

Tolerances unless stated: price per 100 face abs 1e-9 (float path), 1e-12 (Decimal path); yield abs 1e-10.

## Day count
- **DC-1** Known textbook values for each convention (golden table in `tests/golden/`).
- **DC-2** `DCF(a,a) = 0`; `DCF(a,b) >= 0` for `a <= b`.
- **DC-3** Additivity for ACT/360 and ACT/365F: `DCF(a,b)+DCF(b,c) = DCF(a,c)`.
- **DC-4** Leap-year & Feb-end cases for 30/360 US vs 30E/360 differ exactly where the standards say.
- **DC-5** ACT/ACT ICMA: a regular period has `DCF = 1/f` exactly.

## Schedule
- **SCH-1** Dates strictly increasing.
- **SCH-2** Last unadjusted date == maturity.
- **SCH-3** Every adjusted pay date is a business day in the calendar; adjustment is idempotent.
- **SCH-4** Unadjusted dates lie on the month-step grid backward from maturity (property test).
- **SCH-5** EOM rule: if maturity is month-end and EOM=True, all dates are month-end.

## Cash flows
- **CF-1** Sum of principal repayments == face (non-callable).
- **CF-2** Outstanding never negative; amortization never exceeds outstanding.
- **CF-3** Coupon amount == outstanding · rate · DCF for each period.

## Pricing
- **PR-1** Round trip: `yield(price(y)) == y`; `price(yield(p)) == p`.
- **PR-2** Price strictly decreasing in yield (positive cash flows).
- **PR-3** Yield == coupon on a coupon date (ICMA/regular) => clean price == 100.
- **PR-4** `clean + accrued == dirty` exactly (Decimal path).
- **PR-5** `0 <= accrued <= next coupon amount`.
- **PR-6** Zero-coupon matches closed form `100 / (1+y/f)^(f·T)`.
- **PR-7** Settlement == maturity => dirty = final cash flow, clean = 100 (if no accrual left).
- **PR-8** Decimal reference vs float64 batch parity: relative error <= 1e-9 on >= 10,000 random bonds.
- **PR-9** Determinism: two runs -> byte-identical output.
- **PR-10** Valid inputs never yield NaN/inf; invalid inputs raise a typed error (table-driven, one test per rule).

## Solver
- **SV-1** Converges for any price in the bracket's price range.
- **SV-2** Price outside bracket range -> `SolverError`, never a garbage number.
- **SV-3** Iterations <= 60 (and histogram recorded in benchmarks).

## Risk
- **RK-1** Analytic modified duration == central-bump duration (rel 1e-6).
- **RK-2** DV01 > 0 for plain bonds; DV01 == ModDur·Dirty·1e-4 where the yield is defined (D-004); 0 otherwise.
- **RK-3** Convexity > 0 for plain bonds.
- **RK-4** First/second-order Taylor: `ΔP ≈ −D·P·Δy + ½·C·P·Δy²` within tolerance for |Δy| <= 25bp.

## Curve (SHOULD)
- **CV-1** `DF(0) = 1`; DFs decreasing for positive rates.
- **CV-2** Interpolation reproduces knot values exactly.
- **CV-3** Z-spread round trip; zero spread on curve-implied price.

## Elasticity (SHOULD)
- **EL-1** Recovers known ε on synthetic data within bootstrap CI (several seeds).
- **EL-2** Same seed -> identical CI.
- **EL-3** ε <= 1 -> no interior optimum returned.

## Batch engine
- **BT-1** Batch == scalar for every bond.
- **BT-2** Permutation invariance (shuffling input shuffles output identically).
- **BT-3** Chunk-size invariance (chunk=1, 7, 1024, N give identical results).
- **BT-4** Thread/process safety: concurrent runs give identical results; no shared mutable state.

## End to end
- **E2E-1** `make run` completes < 180 s on sample data from a fresh clone.
- **E2E-2** Two consecutive runs produce identical `results.csv`.

## Adversarial / edge table (each is a named test)
Feb-29 maturity · maturity on 31st with EOM on/off · settlement exactly on coupon date · settlement on the day after coupon · one coupon left · zero coupon (<1y and >1y) · negative yield · y ≈ 0 (division safety) · very high yield (500%) · price very low/high · zero or negative face (rejected) · maturity <= settlement (rejected) · holiday/weekend on pay date (each BDC) · long and short first/last stub · 30/360 end-of-Feb · ACT/ACT ICMA irregular period · amortizing with balloon · duplicate dates in holiday list · huge batch with one invalid bond (error isolation: per-row error, batch survives).
