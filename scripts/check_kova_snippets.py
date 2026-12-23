#!/usr/bin/env python3
"""Check Kova code blocks embedded in the documentation."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


KOVA_BLOCK = re.compile(r"^```kova\s*$", re.MULTILINE)
BANNED_PATTERNS = (
    (re.compile(r"Duration\.from_ms\b"), "use Duration.from_millis"),
    (re.compile(r"defer\s+(?:err\.)?(?:drop|destroy)\(\)"),
     "AnyError cleanup is automatic through Drop"),
)


def extract_kova_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    lines = text.splitlines()
    in_block = False
    current: list[str] = []
    for line in lines:
        if not in_block and line.strip() == "```kova":
            in_block = True
            current = []
        elif in_block and line.strip() == "```":
            blocks.append("\n".join(current) + "\n")
            in_block = False
        elif in_block:
            current.append(line)
    return blocks


def check_document(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    errors = [f"{path}: {message}" for pattern, message in BANNED_PATTERNS
              if pattern.search(text)]
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path, default=Path("src/content/docs"))
    args = parser.parse_args()
    errors: list[str] = []
    for path in sorted(args.root.rglob("*.md")) + sorted(args.root.rglob("*.mdx")):
        errors.extend(check_document(path))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Kova documentation checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
