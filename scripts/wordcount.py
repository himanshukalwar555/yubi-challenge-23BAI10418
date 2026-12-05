"""Count words in SUBMISSION.md (HTML comments excluded). Fails if > 800."""

from __future__ import annotations

import re
import sys
from pathlib import Path

LIMIT = 800


def count_words(text: str) -> int:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return len(re.findall(r"\S+", text))


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "SUBMISSION.md")
    n = count_words(path.read_text(encoding="utf-8"))
    status = "OK" if n <= LIMIT else "OVER LIMIT"
    print(f"{path}: {n} words (limit {LIMIT}) -> {status}")
    return 0 if n <= LIMIT else 1


if __name__ == "__main__":
    raise SystemExit(main())
