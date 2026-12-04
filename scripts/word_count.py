"""Count prose words in SUBMISSION.md for the PDF's 800-word limit."""

from __future__ import annotations

from pathlib import Path
import re
import sys


def count_words(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    return len(re.findall(r"\b[\w'-]+\b", text))


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("SUBMISSION.md")
    total = count_words(target)
    print(f"{target}: {total} words")
    raise SystemExit(0 if total <= 800 else 1)
