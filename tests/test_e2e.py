"""S12 tests: end-to-end demo (INVARIANTS E2E-1, E2E-2) and CLI behaviour."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run_demo(workdir: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONHASHSEED": "0"}
    return subprocess.run(
        [sys.executable, "-m", "yubi_pricing.demo"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, float, str]:
    work = tmp_path_factory.mktemp("e2e")
    shutil.copytree(ROOT / "data" / "sample", work / "data" / "sample")
    start = time.perf_counter()
    first = _run_demo(work)
    elapsed = time.perf_counter() - start
    assert first.returncode == 0, first.stdout + first.stderr
    a = work / "out_a"
    shutil.move(work / "out", a)
    second = _run_demo(work)
    assert second.returncode == 0, second.stdout + second.stderr
    return a, work / "out", elapsed, first.stdout


def test_E2E_1_demo_completes_well_under_budget(two_runs: tuple[Path, Path, float, str]) -> None:
    # Docker build + run (< 180 s) is timed in S15; the in-process demo must leave most of it
    _, _, elapsed, stdout = two_runs
    assert elapsed < 60, elapsed
    assert "self-check: ALL PASS" in stdout


def test_E2E_2_two_runs_identical_results(two_runs: tuple[Path, Path, float, str]) -> None:
    a, b, _, _ = two_runs
    assert (a / "results.csv").read_bytes() == (b / "results.csv").read_bytes()
    assert (a / "report.html").read_bytes() == (b / "report.html").read_bytes()


def test_results_have_error_rows_and_valid_rows(two_runs: tuple[Path, Path, float, str]) -> None:
    lines = (two_runs[0] / "results.csv").read_text("utf-8").splitlines()
    assert lines[0].startswith("bond_id,settlement_date,clean_price,yield")
    errors = [ln for ln in lines[1:] if not ln.endswith(",")]
    assert len(errors) == 2  # the two deliberately bad quotes in the sample
    assert len(lines) - 1 == 402


def test_sample_generator_is_deterministic(tmp_path: Path) -> None:
    from yubi_pricing.sample import generate

    generate(tmp_path / "a")
    for name in ("portfolio.json", "quotes.csv", "curve.csv", "demand.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (
            ROOT / "data" / "sample" / name
        ).read_bytes(), name
