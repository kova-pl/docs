#!/usr/bin/env python3
"""Check Kova code blocks embedded in the documentation."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


KOVA_BLOCK = re.compile(r"^```kova\s*$", re.MULTILINE)
BANNED_PATTERNS = (
    (re.compile(r"Duration\.from_ms\b"), "use Duration.from_millis"),
    (re.compile(r"defer\s+err\.(?:drop|destroy)\(\)"),
     "AnyError cleanup is automatic through Drop"),
    (re.compile(r"import\s+std\.task\.\{[^}]*\bDeadline\b"),
     "import Deadline from std.time"),
    (re.compile(r"defer\s+(?:scope|results)\.destroy\(\)"),
     "TaskScope cleanup is automatic through Drop"),
    (re.compile(r"SimUniverse\.(?:new|create)\([^,\n]+,\s*\d"),
     "SimUniverse max_drift must be a Duration"),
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
    if in_block:
        raise ValueError("unterminated ```kova fence")
    return blocks


def check_document(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    errors = [f"{path}: {message}" for pattern, message in BANNED_PATTERNS
              if pattern.search(text)]
    try:
        extract_kova_blocks(text)
    except ValueError as error:
        errors.append(f"{path}: {error}")
    return errors


def check_kova_blocks(path: Path, kova_bin: str | None) -> list[str]:
    if not kova_bin:
        return []
    errors: list[str] = []
    try:
        blocks = extract_kova_blocks(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    for index, block in enumerate(blocks, 1):
        with tempfile.NamedTemporaryFile("w", suffix=".kova", encoding="utf-8") as source:
            source.write(block)
            source.flush()
            result = subprocess.run(
                [kova_bin, "check", source.name],
                capture_output=True,
                text=True,
                check=False,
            )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()[-1]
            errors.append(f"{path}: Kova block {index} failed: {detail}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path, default=Path("src/content/docs"))
    parser.add_argument("--kova-bin", default=os.environ.get("KOVA_BIN"))
    parser.add_argument("--kova-check", action="store_true",
                        help="run kova check for each fenced block")
    args = parser.parse_args()
    if args.kova_check:
        kova_bin = args.kova_bin or shutil.which("kova")
        if not kova_bin or not shutil.which(kova_bin):
            print(
                "--kova-check requires an executable Kova compiler. "
                "Set KOVA_BIN or install kova on PATH.",
                file=sys.stderr,
            )
            return 2
    else:
        kova_bin = args.kova_bin
    errors: list[str] = []
    for path in sorted(args.root.rglob("*.md")) + sorted(args.root.rglob("*.mdx")):
        errors.extend(check_document(path))
        if args.kova_check:
            errors.extend(check_kova_blocks(path, kova_bin))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Kova documentation checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
