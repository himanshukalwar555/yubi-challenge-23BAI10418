"""Audit F-03 / F-06: hostile inputs flag a row or fail with one clear line, never a traceback."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from yubi_pricing.cli import main

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample"
N = 6


def _small_set(d: Path) -> Path:
    """First N sample bonds with their quotes, plus the sample curve and demand."""
    d.mkdir()
    port = json.loads((SAMPLE / "portfolio.json").read_text("utf-8"))[:N]
    ids = {b["bond_id"] for b in port}
    lines = (SAMPLE / "quotes.csv").read_text("utf-8").splitlines()
    quotes = [lines[0]] + [ln for ln in lines[1:] if ln.split(",")[0] in ids]
    (d / "portfolio.json").write_text(json.dumps(port), "utf-8")
    (d / "quotes.csv").write_text("\n".join(quotes) + "\n", "utf-8")
    for name in ("curve.csv", "demand.csv"):
        (d / name).write_bytes((SAMPLE / name).read_bytes())
    return d


def _run(d: Path, out: Path) -> int:
    names = ("portfolio.json", "quotes.csv", "curve.csv", "demand.csv")
    flags = ("--portfolio", "--quotes", "--curve", "--demand")
    argv = ["run"] + [x for f, n in zip(flags, names, strict=True) for x in (f, str(d / n))]
    return main([*argv, "--out", str(out)])


def _rows(out: Path) -> list[dict[str, str]]:
    return list(csv.DictReader((out / "results.csv").open(encoding="utf-8")))


def test_F03_huge_face_flags_that_row_and_prices_the_rest(tmp_path: Path) -> None:
    d = _small_set(tmp_path / "in")
    port = json.loads((d / "portfolio.json").read_text("utf-8"))
    bad_id = port[0]["bond_id"]
    port[0]["face"] = "__F__"
    text = json.dumps(port).replace('"__F__"', "1e999999999")  # a JSON number literal
    (d / "portfolio.json").write_text(text, "utf-8")
    assert _run(d, tmp_path / "out") == 0
    rows = _rows(tmp_path / "out")
    bad = [r for r in rows if r["bond_id"] == bad_id]
    good = [r for r in rows if r["bond_id"] != bad_id]
    # the sample also quotes SAMPLE-0000 at -5 (flagged for the price before any pricing)
    assert any(r["error"].startswith("ArithmeticError: Overflow") for r in bad)
    assert all(r["error"] for r in bad)
    priced = [r for r in good if r["error"] == ""]
    assert len(priced) == N - 1 and all(r["yield"] for r in priced)


def test_F06_bom_portfolio_is_accepted(tmp_path: Path) -> None:
    d = _small_set(tmp_path / "in")
    assert _run(d, tmp_path / "plain") == 0
    raw = (d / "portfolio.json").read_bytes()
    (d / "portfolio.json").write_bytes(b"\xef\xbb\xbf" + raw)
    assert _run(d, tmp_path / "bom") == 0
    plain = (tmp_path / "plain" / "results.csv").read_bytes()
    assert (tmp_path / "bom" / "results.csv").read_bytes() == plain


@pytest.mark.parametrize(
    ("name", "payload", "reason"),
    [
        ("quotes.csv", b"bond_id,settlement_date,clean_price\n\xff\xfe,2026-12-07,99\n", "Unicode"),
        ("portfolio.json", b"[" * 10000 + b"]" * 10000, "RecursionError"),
        ("curve.csv", b"tenor,zero_rate\n", "CurveError"),
    ],
)
def test_F06_bad_input_file_is_one_line_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, payload: bytes, reason: str
) -> None:
    d = _small_set(tmp_path / "in")
    (d / name).write_bytes(payload)
    assert _run(d, tmp_path / "out") == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1, err
    assert err[0].startswith(f"error: {d / name}: ") and reason in err[0]
    assert "Traceback" not in err[0]
