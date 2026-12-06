"""Audit F-04 (duplicate bond_id) and F-07 (results.csv must be valid CSV for any bond_id)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from yubi_pricing.cli import main

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample"


def _write(d: Path, sheets: list[dict[str, object]], quotes: list[list[str]]) -> list[str]:
    d.mkdir()
    (d / "portfolio.json").write_text(json.dumps(sheets), "utf-8")
    with (d / "quotes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["bond_id", "settlement_date", "clean_price"])
        w.writerows(quotes)
    for name in ("curve.csv", "demand.csv"):
        (d / name).write_bytes((SAMPLE / name).read_bytes())
    names = ("portfolio", "quotes", "curve", "demand")
    files = ("portfolio.json", "quotes.csv", "curve.csv", "demand.csv")
    return ["run"] + [x for n, f in zip(names, files, strict=True) for x in (f"--{n}", str(d / f))]


def _sample(n: int) -> tuple[list[dict[str, object]], dict[str, list[str]]]:
    sheets = json.loads((SAMPLE / "portfolio.json").read_text("utf-8"))[:n]
    lines = list(csv.reader((SAMPLE / "quotes.csv").open(encoding="utf-8")))[1:]
    first = {}
    for row in lines:
        first.setdefault(row[0], row)
    return sheets, {str(s["bond_id"]): first[str(s["bond_id"])] for s in sheets}


def test_F04_duplicate_bond_id_flags_every_quote_for_it(tmp_path: Path) -> None:
    sheets, quotes = _sample(4)
    dup = dict(sheets[2])
    dup["coupon_rate"] = "0.2"  # a conflicting second definition
    dup_id = str(dup["bond_id"])
    rows = [*quotes.values(), quotes[dup_id]]
    argv = _write(tmp_path / "in", [*sheets, dup], rows)
    assert main([*argv, "--out", str(tmp_path / "out")]) == 0
    out = list(csv.DictReader((tmp_path / "out" / "results.csv").open(encoding="utf-8")))
    assert len(out) == 5
    flagged = [r for r in out if r["bond_id"] == dup_id]
    assert len(flagged) == 2
    assert all(r["error"] == "duplicate bond_id in portfolio" and r["yield"] == "" for r in flagged)
    assert all(r["error"] == "" for r in out if r["bond_id"] != dup_id)


def test_F07_results_csv_round_trips_any_bond_id(tmp_path: Path) -> None:
    sheets, quotes = _sample(5)
    ids = ["comma,id", "line\nbreak", '"><img src=x>', 'quote"id', "plain-id"]
    rows = []
    for s, new in zip(sheets, ids, strict=True):
        q = quotes[str(s["bond_id"])]
        s["bond_id"] = new
        rows.append([new, q[1], q[2]])
    rows.append(["bad,date", "2026-13-45", "1,5"])  # echoed input with commas
    argv = _write(tmp_path / "in", sheets, rows)
    assert main([*argv, "--out", str(tmp_path / "out")]) == 0
    parsed = list(csv.reader((tmp_path / "out" / "results.csv").open(encoding="utf-8", newline="")))
    assert len(parsed) == 1 + len(rows)
    assert {len(r) for r in parsed} == {12}
    assert [r[0] for r in parsed[1:]] == [*ids, "bad,date"]
    assert all(r[11] == "" for r in parsed[1:6])
    html = (tmp_path / "out" / "report.html").read_text("utf-8")
    assert "<td class='l'>comma,id</td>" in html
