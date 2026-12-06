"""Audit F-01/F-02/F-03/F-18 (+F-09): CLI-level per-row error isolation on raw input files.

Every quote row comes out as exactly one results.csv row. Malformed rows, unknown bonds and
quotes of an invalid term sheet are flagged in the ``error`` column; they never abort the run
and never change any other row's output.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from yubi_pricing.cli import run

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
INVALID_BOND = "SAMPLE-0005"


def _run(work: Path, portfolio: list[object], quote_rows: list[str]) -> tuple[int, list[str]]:
    work.mkdir()
    for name in ("curve.csv", "demand.csv"):
        shutil.copy(SAMPLE / name, work / name)
    (work / "portfolio.json").write_text(json.dumps(portfolio), encoding="utf-8")
    text = "\n".join(["bond_id,settlement_date,clean_price", *quote_rows]) + "\n"
    (work / "quotes.csv").write_text(text, encoding="utf-8")
    code = run(
        work / "portfolio.json",
        work / "quotes.csv",
        work / "curve.csv",
        work / "demand.csv",
        work / "out",
    )
    return code, (work / "out" / "results.csv").read_text("utf-8").splitlines()[1:]


def _error(line: str) -> str:
    return line.split(",", 11)[11]


def test_cli_bad_rows_flagged_not_dropped_or_fatal(tmp_path: Path) -> None:
    portfolio = json.loads((SAMPLE / "portfolio.json").read_text("utf-8"))
    quotes = (SAMPLE / "quotes.csv").read_text("utf-8").splitlines()[1:-2]  # drop the 2 bad
    good = [q for q in quotes if not q.startswith(f"{INVALID_BOND},")]
    _, clean_out = _run(tmp_path / "clean", portfolio, good)

    broken = [dict(e) | {"face": "-100"} if e["bond_id"] == INVALID_BOND else e for e in portfolio]
    bad = {
        3: ("SAMPLE-0010,2026-12-07,abc", "clean_price"),
        50: ("SAMPLE-0011,07/12/2026,100", "settlement_date"),
        100: ("SAMPLE-0012,2026-12-07,nan", "finite and > 0"),
        150: ("SAMPLE-0013,2026-12-07", "3 columns"),
        200: ("NO-SUCH-BOND,2026-12-07,100", "unknown bond_id"),
        250: (f"{INVALID_BOND},2026-12-07,100", "face must be > 0"),
    }
    rows = list(good)
    for pos in sorted(bad):
        rows.insert(pos, bad[pos][0])
    code, out = _run(tmp_path / "bad", broken, rows)

    assert code == 0
    assert len(out) == len(rows)
    for pos, (_, expected) in bad.items():
        assert expected in _error(out[pos]), (pos, out[pos])
    assert _error(out[200]) == "unknown bond_id"
    assert [line for i, line in enumerate(out) if i not in bad] == clean_out
