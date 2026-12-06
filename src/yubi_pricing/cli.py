"""Command line: ``python -m yubi_pricing.cli run ...`` and ``... generate ...``.

``run`` pipeline: load term sheets + quotes -> batch engine (yield, price, risk)
-> z-spread over the curve (Decimal path) -> demand elasticity -> invariant self-check
-> ``results.csv`` + ``report.html``. Returns exit code 1 if any self-check fails.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np

from yubi_pricing.curve import ZeroCurve, load_curve_csv, z_spread
from yubi_pricing.elasticity import ElasticityFit, fit_elasticity, load_demand_csv, optimal_quote
from yubi_pricing.engine import BatchResult, price_batch, run_batch
from yubi_pricing.errors import InputFileError, NoInteriorOptimum, PricingError, TermSheetError
from yubi_pricing.report import Row, to_csv, to_html
from yubi_pricing.sample import generate
from yubi_pricing.schema import (
    TermSheet,
    load_portfolio_entries,
    parse_settlement,
    parse_term_sheet,
)
from yubi_pricing.solver import yield_from_price

NAN = float("nan")


def describe(exc: BaseException) -> str:
    """One-line reason: exception type and message (decimal signals carry no message)."""
    if isinstance(exc, InputFileError):
        return exc.reason
    if isinstance(exc, ArithmeticError) and not isinstance(exc, PricingError):
        return f"{type(exc).__name__} in Decimal arithmetic (values out of range)"
    text = str(exc).splitlines()[0] if str(exc) else ""
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _load[T](path: Path, parse: Callable[[str], T], encoding: str = "utf-8") -> T:
    """Read and parse one whole input file; any failure becomes InputFileError naming the file."""
    try:
        return parse(path.read_text(encoding))
    except Exception as exc:  # file boundary: unreadable / undecodable / malformed / rejected
        raise InputFileError(str(path), describe(exc)) from exc


def fail(exc: Exception) -> int:
    """Top-level handler: one line on stderr, exit code 2, no traceback."""
    where = f"{exc.path}: " if isinstance(exc, InputFileError) else ""
    reason = exc.reason if isinstance(exc, InputFileError) else describe(exc)
    print(f"error: {where}{reason}", file=sys.stderr)
    return 2


@dataclass(frozen=True, slots=True)
class Quote:
    bond_id: str
    settlement: str
    clean: str  # kept as text: Decimal path parses it exactly
    columns: int  # fields in the raw CSV row (a short row is flagged, not an IndexError)


def _quote(row: list[str]) -> Quote:
    bond_id, settlement, clean = ([v.strip() for v in row] + ["", ""])[:3]
    return Quote(bond_id, settlement, clean, len(row))


def _load_quotes(text: str) -> list[Quote]:
    rows = list(csv.reader(io.StringIO(text)))[1:]
    return [_quote(r) for r in rows if r]


def _load_portfolio(text: str) -> tuple[dict[str, TermSheet], dict[str, str]]:
    """Valid term sheets by id, and the validation message of each invalid entry by id."""
    sheets: dict[str, TermSheet] = {}
    invalid: dict[str, str] = {}
    items = load_portfolio_entries(text)
    ids = [i.get("bond_id") for i in items if isinstance(i, dict)]
    seen = Counter(b.strip() for b in ids if isinstance(b, str) and b.strip())
    for item in items:
        try:
            ts = parse_term_sheet(item)
        except TermSheetError as exc:
            bond_id = item.get("bond_id") if isinstance(item, dict) else None
            if isinstance(bond_id, str) and bond_id.strip():
                invalid[bond_id.strip()] = f"TermSheetError: {exc}"
            continue
        sheets[ts.bond_id] = ts
    for bond_id in sorted(b for b, n in seen.items() if n > 1):  # F-04: ambiguous definition
        sheets.pop(bond_id, None)
        invalid[bond_id] = "duplicate bond_id in portfolio"
    return sheets, invalid


def _check_quote(
    q: Quote, sheets: dict[str, TermSheet], invalid: dict[str, str]
) -> tuple[TermSheet, dt.date, float] | str:
    """Validated (term sheet, settlement, clean price), or the row's error message."""
    if q.columns < 3:
        return f"malformed row: expected 3 columns, got {q.columns}"
    ts = sheets.get(q.bond_id)
    if ts is None:
        return invalid.get(q.bond_id, "unknown bond_id")
    try:
        settlement = parse_settlement({"settlement_date": q.settlement}).settlement_date
    except TermSheetError as exc:
        return f"TermSheetError: {exc}"
    try:
        clean = Decimal(q.clean)
    except InvalidOperation:
        return f"invalid clean_price {q.clean!r}: not a number"
    if not clean.is_finite() or clean <= 0:
        return f"invalid clean_price {q.clean!r}: must be finite and > 0"
    return ts, settlement, float(clean)


def _as_float(text: str) -> float:
    try:
        return float(Decimal(text))
    except InvalidOperation:
        return NAN


def _z_spread_bp(
    ts: TermSheet, q: Quote, curve: ZeroCurve, accrued: float
) -> tuple[float, str | None]:
    try:
        s = parse_settlement({"settlement_date": q.settlement}).settlement_date
        dirty = Decimal(q.clean) + Decimal(repr(accrued))
        return float(z_spread(ts, s, curve, dirty).value) * 1e4, None
    except PricingError as exc:
        return NAN, f"z-spread {type(exc).__name__}: {exc}"


def _self_check(
    sheets: list[TermSheet], quotes: list[Quote], res: BatchResult, fit: ElasticityFit
) -> list[tuple[str, bool, str]]:
    ok = np.asarray([e is None for e in res.error])
    idx = np.flatnonzero(ok)
    checks: list[tuple[str, bool, str]] = []
    pr4 = float(np.max(np.abs(res.clean[idx] + res.accrued[idx] - res.dirty[idx]), initial=0.0))
    checks.append(
        ("PR-4 clean + accrued == dirty (float path)", pr4 < 1e-9, f"max |diff| = {pr4:.3e}")
    )
    worst = 0.0
    for i in idx[:40]:
        s = parse_settlement({"settlement_date": quotes[i].settlement}).settlement_date
        ref = yield_from_price(sheets[i], s, Decimal(quotes[i].clean), clean=True).value
        worst = max(worst, abs(res.yield_[i] - float(ref)))
    checks.append(
        ("PR-8 batch yield vs Decimal reference (40 rows)", worst < 1e-9, f"max |dy| = {worst:.3e}")
    )
    setts = [
        parse_settlement({"settlement_date": quotes[i].settlement}).settlement_date for i in idx
    ]
    rows = [sheets[i] for i in idx]
    p0 = price_batch(rows, setts, list(res.yield_[idx]))
    p1 = price_batch(rows, setts, list(res.yield_[idx] + 1e-4))
    checks.append(
        ("PR-2 price falls when yield rises 1 bp", bool(np.all(p1 < p0)), f"{idx.size} bonds")
    )
    it = int(res.iterations.max(initial=0))
    checks.append(("SV-3 solver iterations <= 60", it <= 60, f"max = {it}"))
    checks.append(
        (
            "RK-2 DV01 > 0",
            bool(np.all(res.dv01[idx] > 0)),
            f"min = {float(np.min(res.dv01[idx], initial=np.inf)):.3e}",
        )
    )
    finite = bool(np.all(np.isfinite(res.yield_[idx])))
    checks.append(
        (
            "Error isolation: failing rows flagged, others finite",
            finite,
            f"{len(res) - idx.size} error rows",
        )
    )
    checks.append(
        (
            "EL bootstrap CI contains the point estimate",
            fit.ci_low <= fit.epsilon <= fit.ci_high,
            f"[{fit.ci_low:.4f}, {fit.ci_high:.4f}]",
        )
    )
    return checks


def run(
    portfolio: Path,
    quotes_path: Path,
    curve_path: Path,
    demand_path: Path,
    out: Path,
    *,
    workers: int = 1,
    seed: int = 7,
) -> int:
    by_id, invalid = _load(portfolio, _load_portfolio, "utf-8-sig")  # tolerate a BOM
    all_quotes = _load(quotes_path, _load_quotes)
    checked = [_check_quote(q, by_id, invalid) for q in all_quotes]
    quotes: list[Quote] = []  # rows that passed input validation, in input order
    sheets: list[TermSheet] = []
    setts: list[dt.date] = []
    prices: list[float] = []
    for q, c in zip(all_quotes, checked, strict=True):
        if not isinstance(c, str):
            quotes.append(q)
            sheets.append(c[0])
            setts.append(c[1])
            prices.append(c[2])
    res = run_batch(sheets, setts, prices, workers=workers)
    curve = _load(curve_path, load_curve_csv)
    rows: list[Row] = []
    i = -1  # index into the batch result (valid rows only)
    for q, c in zip(all_quotes, checked, strict=True):
        if isinstance(c, str):  # every input row yields one output row, flagged here
            price = _as_float(q.clean)
            rows.append(
                Row(q.bond_id, q.settlement, price, NAN, NAN, NAN, NAN, NAN, NAN, NAN, 0, c)
            )
            continue
        i += 1
        ts = c[0]
        err = res.error[i]
        z, z_err = (NAN, None) if err else _z_spread_bp(ts, q, curve, float(res.accrued[i]))
        nums = [res.yield_, res.dirty, res.accrued, res.mod_duration, res.convexity, res.dv01]
        y, dirty, acc, mod, conv, dv01 = (float(col[i]) for col in nums)
        it = int(res.iterations[i])
        rows.append(
            Row(
                q.bond_id,
                q.settlement,
                c[2],
                y,
                dirty,
                acc,
                mod,
                conv,
                dv01,
                z,
                it,
                err or z_err,
            )
        )
    fit = _load(demand_path, lambda text: fit_elasticity(*load_demand_csv(text), seed=seed))
    try:
        best = optimal_quote(fit, cost=99.5, min_spread=0.05)
        inside = fit.price_min <= best <= fit.price_max
        note = (
            "" if inside else " - OUTSIDE observed prices: model extrapolation, not a usable quote"
        )
        quote = f"{best:.4f} (observed {fit.price_min:.2f}..{fit.price_max:.2f}){note}"
    except NoInteriorOptimum as exc:
        quote = f"none ({exc})"
    checks = _self_check(sheets, quotes, res, fit)
    n_err = sum(r.error is not None for r in rows)
    summary = [
        ("bonds priced", f"{len(rows) - n_err} ok / {n_err} flagged errors / {len(rows)} quotes"),
        (
            "demand elasticity eps",
            f"{fit.epsilon:.4f} (95% bootstrap CI {fit.ci_low:.4f}..{fit.ci_high:.4f}, n={fit.n})",
        ),
        ("revenue-optimal quote at cost 99.5", quote),
        ("self-check", "ALL PASS" if all(c[1] for c in checks) else "FAILURES - see table"),
    ]
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.csv").write_text(to_csv(rows), encoding="utf-8", newline="\n")
    (out / "report.html").write_text(
        to_html("Bond pricing run", summary, checks, rows), encoding="utf-8", newline="\n"
    )
    for k, v in summary:
        print(f"{k:>36}: {v}")
    for name, passed, detail in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}: {detail}")
    print(f"wrote {out / 'results.csv'} and {out / 'report.html'}")
    return 0 if all(c[1] for c in checks) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yubi_pricing")
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="price a portfolio from quotes")
    for name in ("portfolio", "quotes", "curve", "demand"):
        r.add_argument(f"--{name}", type=Path, required=True)
    r.add_argument("--out", type=Path, default=Path("out"))
    r.add_argument("--workers", type=int, default=1)
    g = sub.add_parser("generate", help="write the seeded sample data set")
    g.add_argument("--out", type=Path, default=Path("data/sample"))
    g.add_argument("--seed", type=int, default=20261206)
    g.add_argument("--n", type=int, default=400)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "generate":
            generate(args.out, seed=args.seed, n_bonds=args.n)
            return 0
        return run(
            args.portfolio, args.quotes, args.curve, args.demand, args.out, workers=args.workers
        )
    except Exception as exc:  # top level: one clear line instead of a traceback
        return fail(exc)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
