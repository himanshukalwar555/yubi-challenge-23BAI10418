"""Benchmarks (S14): scalar Decimal vs vectorised vs multi-process, latency, solver stats.

Usage: ``make bench`` (or ``python scripts/bench.py [--n N] [--seed S]``).
Writes raw JSON to ``docs/benchmarks/bench_n<N>_seed<S>.json`` and prints a summary.
Every number in docs/BENCHMARKS.md must come from such a file.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from yubi_pricing.engine import build_arrays, run_batch  # noqa: E402
from yubi_pricing.pricing import prepare, price  # noqa: E402
from yubi_pricing.sample import SETTLEMENT, make_portfolio  # noqa: E402
from yubi_pricing.solver import yield_from_price  # noqa: E402
from yubi_pricing.vector import solve_yields  # noqa: E402


def ram_gb() -> float | None:
    if sys.platform == "win32":

        class MemStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")
            ]

        m = MemStatus()
        m.dwLength = ctypes.sizeof(MemStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
        return round(m.total / 2**30, 1)
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            return round(int(fh.readline().split()[1]) / 2**20, 1)
    except OSError:
        return None


def pct(values: list[float], q: float) -> float:
    return float(np.percentile(np.asarray(values), q))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--scalar", type=int, default=200)
    ap.add_argument("--seed", type=int, default=99)
    args = ap.parse_args()
    sheets = make_portfolio(args.seed, args.n)
    setts = [SETTLEMENT] * args.n
    rng = np.random.default_rng(args.seed)
    ys = [Decimal(int(b)) / Decimal(10000) for b in rng.integers(-50, 1500, args.n)]
    cleans = [price(ts, SETTLEMENT, y).clean for ts, y in zip(sheets, ys, strict=True)]
    clean_f = [float(c) for c in cleans]

    lat: list[float] = []  # scalar Decimal: prepare + solve + price, per bond
    for ts, c in list(zip(sheets, cleans, strict=True))[: args.scalar]:
        t0 = time.perf_counter()
        yield_from_price(ts, SETTLEMENT, c, clean=True)
        lat.append(time.perf_counter() - t0)

    t0 = time.perf_counter()
    preps = [prepare(ts, SETTLEMENT) for ts in sheets]
    t_prepare = time.perf_counter() - t0
    t0 = time.perf_counter()
    arr = build_arrays(preps)
    target = np.asarray(clean_f) + arr.accrued
    solved = solve_yields(arr, target, np.asarray([float(ts.coupon_rate) for ts in sheets]))
    t_vector = time.perf_counter() - t0

    runs = {}
    workers = min(4, os.cpu_count() or 1)
    for label, w in (("batch_1_process", 1), (f"batch_{workers}_processes", workers)):
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            res = run_batch(sheets, setts, clean_f, chunk_size=256, workers=w)
            times.append(time.perf_counter() - t0)
        runs[label] = {
            "median_s": statistics.median(times),
            "bonds_per_s": args.n / statistics.median(times),
        }
    hist = {
        int(k): int(v) for k, v in zip(*np.unique(res.iterations, return_counts=True), strict=True)
    }
    out = {
        "env": {
            "platform": platform.platform(),
            "cpu": platform.processor() or platform.machine(),
            "cpu_count": os.cpu_count(),
            "ram_gb": ram_gb(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "seed": args.seed,
            "n_bonds": args.n,
            "n_scalar": args.scalar,
            "avg_cash_flows_per_bond": round(sum(len(p.amounts) for p in preps) / len(preps), 1),
        },
        "scalar_decimal": {
            "bonds_per_s": len(lat) / sum(lat),
            "latency_ms_p50": pct(lat, 50) * 1e3,
            "latency_ms_p95": pct(lat, 95) * 1e3,
            "latency_ms_p99": pct(lat, 99) * 1e3,
        },
        "stages_single_process": {
            "decimal_prepare_s": t_prepare,
            "vector_build_and_solve_s": t_vector,
            "vector_bonds_per_s_excluding_prepare": args.n / t_vector,
        },
        "batch": runs,
        "solver_iterations_histogram": hist,
        "solver_status_counts": {
            int(k): int(v)
            for k, v in zip(*np.unique(solved.status, return_counts=True), strict=True)
        },
        "errors_in_batch": sum(e is not None for e in res.error),
    }
    dest = ROOT / "docs" / "benchmarks" / f"bench_n{args.n}_seed{args.seed}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2))
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
