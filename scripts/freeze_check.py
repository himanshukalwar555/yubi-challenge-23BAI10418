"""Pre-submission gate. Run `make freeze-check` before submitting. Exit code 1 on any failure."""

from __future__ import annotations

import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DEADLINE = datetime(2026, 12, 6, 17, 0, tzinfo=IST)
ROOT = Path(__file__).resolve().parent.parent
failures: list[str] = []


def run(*cmd: str) -> str:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def check(ok: bool, msg: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        failures.append(msg)


# Required files
for f in [
    "README.md",
    "SUBMISSION.md",
    "AI_LOG.md",
    "Dockerfile",
    "Makefile",
    "pyproject.toml",
    "uv.lock",
    "src",
    "tests",
]:
    check((ROOT / f).exists(), f"exists: {f}")

# Pinning
pyproj = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
deps = re.findall(r'^\s+"([^"]+)",?\s*$', pyproj, flags=re.M)
unpinned = [d for d in deps if re.search(r"[A-Za-z]", d) and "==" not in d]
check(not unpinned, f"all dependencies pinned with == (unpinned: {unpinned})")

# Git state
check(run("git", "status", "--porcelain") == "", "git working tree clean")
sha = run("git", "rev-parse", "HEAD")
print(f"INFO  HEAD = {sha}")
commit_time = run("git", "log", "-1", "--format=%cI")
if commit_time:
    ts = datetime.fromisoformat(commit_time)
    check(ts <= DEADLINE, f"last commit {ts.astimezone(IST):%Y-%m-%d %H:%M} IST is before deadline")
check(datetime.now(IST) <= DEADLINE, "current time is before the 17:00 IST deadline")

# Write-up
sub = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
words = len(re.findall(r"\S+", re.sub(r"<!--.*?-->", "", sub, flags=re.S)))
check(words <= 800, f"SUBMISSION.md words = {words} (<= 800)")
check("[Full Name]" not in sub and "[SHA]" not in sub, "SUBMISSION.md header placeholders filled")

# AI log has at least one real entry
ai = (ROOT / "AI_LOG.md").read_text(encoding="utf-8")
check(
    len(re.findall(r"\*\*ID:\*\* AI-\d+", ai)) >= 2,
    "AI_LOG.md has >= 1 real entry (beyond template)",
)

print()
print("FREEZE CHECK:", "ALL GOOD" if not failures else f"{len(failures)} FAILURE(S)")
sys.exit(1 if failures else 0)
