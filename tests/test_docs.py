"""S16: SUBMISSION.md follows the 8-section template and quotes only measured numbers.

CLAUDE.md section 4: every number in the docs comes from a command that was run, with raw
output in ``docs/benchmarks/``. This test ties each quoted figure to its source file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUBMISSION = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

SECTIONS = [
    "Problem Definition",
    "Solution Approach with Use Case",
    "User Interface Design",
    "System Architecture & Technical Approach",
    "Invariants, Concurrency & Edge Conditions",
    "Empirical Benchmarks & Performance Metrics",
    "Trade-Off Analysis & Scalability Limits",
    "AI Assistance Audit Log",
]

# number quoted in SUBMISSION.md -> file that holds the measurement
MEASURED = {
    "64 bonds/s": "docs/BENCHMARKS.md",
    "p50 5.7 ms": "docs/BENCHMARKS.md",
    "p99 117 ms": "docs/BENCHMARKS.md",
    "616 / 800 bonds/s": "docs/BENCHMARKS.md",
    "4,558 bonds/s": "docs/BENCHMARKS.md",
    "38.7 flows/bond": "docs/BENCHMARKS.md",
    "72%": "docs/BENCHMARKS.md",
    "111.7 s": "docs/benchmarks/make_run_cold_2026-12-06.txt",
    "97%": "docs/benchmarks/coverage_2026-12-06.txt",
}


def test_submission_has_the_eight_sections_in_order() -> None:
    found = re.findall(r"^## (\d)\. (.+)$", SUBMISSION, flags=re.MULTILINE)
    assert [(int(n), title.strip()) for n, title in found] == list(enumerate(SECTIONS, start=1))


@pytest.mark.parametrize(("quoted", "source"), sorted(MEASURED.items()))
def test_submission_numbers_come_from_raw_output(quoted: str, source: str) -> None:
    assert quoted in SUBMISSION, f"{quoted!r} no longer quoted: update MEASURED"
    number = re.search(r"\d[\d,]*(?:\.\d+)?", quoted)
    assert number is not None
    raw = (ROOT / source).read_text(encoding="utf-8")
    assert number.group(0).replace(",", "") in raw.replace(",", ""), f"{quoted!r} not in {source}"


def test_submission_mentions_a_logged_ai_instance() -> None:
    ids = set(re.findall(r"AI-\d{3}", SUBMISSION))
    log = (ROOT / "AI_LOG.md").read_text(encoding="utf-8")
    assert ids and all(f"**ID:** {i}" in log for i in ids)
