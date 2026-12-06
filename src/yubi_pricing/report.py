"""Deterministic output writers: ``results.csv`` and a static ``report.html`` (no server)."""

from __future__ import annotations

import csv
import html
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass

COLUMNS = (
    "bond_id", "settlement_date", "clean_price", "yield", "dirty", "accrued",
    "mod_duration", "convexity", "dv01", "z_spread_bp", "iterations", "error",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Row:
    bond_id: str
    settlement_date: str
    clean_price: float
    yield_: float
    dirty: float
    accrued: float
    mod_duration: float
    convexity: float
    dv01: float
    z_spread_bp: float
    iterations: int
    error: str | None


def _num(x: float, places: int = 10) -> str:
    return "" if math.isnan(x) else f"{x:.{places}f}"


def to_csv(rows: Sequence[Row]) -> str:
    """Fixed-format RFC 4180 CSV: same inputs -> byte-identical text (E2E-2).

    QUOTE_MINIMAL (F-07): only fields containing ``,``, ``"`` or a newline are quoted, so an
    ordinary row is unchanged and any ``bond_id`` round-trips through a CSV reader.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(COLUMNS)
    for r in rows:
        values = [
            r.bond_id, r.settlement_date, _num(r.clean_price, 6), _num(r.yield_), _num(r.dirty),
            _num(r.accrued), _num(r.mod_duration), _num(r.convexity), _num(r.dv01),
            _num(r.z_spread_bp, 6), str(r.iterations), (r.error or "").replace(",", ";"),
        ]  # fmt: skip
        writer.writerow(values)
    return buf.getvalue()


_STYLE = (
    "body{font-family:system-ui,sans-serif;margin:24px;color:#1b1f24;background:#fff}"
    "table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #d0d7de;padding:3px 8px;"
    "text-align:right}th{background:#f6f8fa}td.l{text-align:left}.ok{color:#1a7f37}.bad{color:#cf222e}"
)


def to_html(
    title: str,
    summary: Sequence[tuple[str, str]],
    checks: Sequence[tuple[str, bool, str]],
    rows: Sequence[Row],
    max_rows: int = 60,
) -> str:
    """Static HTML report: summary, invariant self-check, first rows and every error row."""
    esc = html.escape
    out = [f"<!doctype html><html><head><meta charset='utf-8'><title>{esc(title)}</title>"]
    out.append(f"<style>{_STYLE}</style></head><body><h1>{esc(title)}</h1><h2>Summary</h2><table>")
    out += [f"<tr><th>{esc(k)}</th><td class='l'>{esc(v)}</td></tr>" for k, v in summary]
    out.append(
        "</table><h2>Invariant self-check</h2><table>"
        "<tr><th>check</th><th>result</th><th>detail</th></tr>"
    )
    for name, passed, detail in checks:
        cls, word = ("ok", "PASS") if passed else ("bad", "FAIL")
        out.append(
            f"<tr><td class='l'>{esc(name)}</td><td class='{cls}'>{word}</td>"
            f"<td class='l'>{esc(detail)}</td></tr>"
        )
    shown = list(rows[:max_rows]) + [r for r in rows[max_rows:] if r.error]
    out.append(f"<h2>Results (first {max_rows} rows + all error rows)</h2><table><tr>")
    out += [f"<th>{c}</th>" for c in COLUMNS] + ["</tr>"]
    for r in shown:
        cells = list(csv.reader(io.StringIO(to_csv([r]))))[1]
        out.append(
            "<tr>"
            + "".join(
                f"<td class='l'>{esc(c)}</td>" if j in (0, 1, 11) else f"<td>{esc(c)}</td>"
                for j, c in enumerate(cells)
            )
            + "</tr>"
        )
    out.append("</table></body></html>\n")
    return "".join(out)
