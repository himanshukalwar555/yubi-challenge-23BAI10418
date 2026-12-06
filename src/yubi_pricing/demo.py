"""End-to-end demo (what ``make run`` executes inside Docker).

Generates the seeded sample data set if it is missing, then runs the full pipeline on
it. Wall-clock time goes to stdout only, never into output files (determinism, E2E-2).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from yubi_pricing.cli import fail, run
from yubi_pricing.sample import generate

DATA = Path("data/sample")
FILES = ("portfolio.json", "quotes.csv", "curve.csv", "demand.csv")


def main(data: Path = DATA, out: Path = Path("out")) -> int:
    start = time.perf_counter()
    try:
        if not all((data / f).exists() for f in FILES):
            generate(data)
        code = run(
            data / "portfolio.json",
            data / "quotes.csv",
            data / "curve.csv",
            data / "demand.csv",
            out,
        )
    except Exception as exc:  # top level: one clear line instead of a traceback
        return fail(exc)
    print(f"demo finished in {time.perf_counter() - start:.1f} s (exit code {code})")
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
