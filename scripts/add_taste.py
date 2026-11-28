#!/usr/bin/env python3
"""Append a user-confirmed durable aesthetic preference into %USERPROFILE%\\.photo-grade\\tastes\\."""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path


TASTE_ROOT = (Path.home() / ".photo-grade" / "tastes").resolve()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--taste-file", required=True, help="Target markdown filename, e.g. _default.md or portrait.md")
    p.add_argument("--entry", required=True, help="Single durable aesthetic preference sentence")
    args = p.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_-]+\.md", args.taste_file):
        raise SystemExit(f"Invalid taste-file name (must match ^[A-Za-z0-9_-]+\\.md$): {args.taste_file}")

    clean_entry = re.sub(r"[\r\n]+", " ", args.entry).strip()
    if not clean_entry:
        raise SystemExit("Taste entry is empty.")

    TASTE_ROOT.mkdir(parents=True, exist_ok=True)
    target = (TASTE_ROOT / args.taste_file).resolve()
    if target.parent != TASTE_ROOT:
        raise SystemExit("Target path escaped taste directory.")

    if not target.exists():
        target.write_text("# Confirmed taste\n\n", encoding="utf-8")

    existing = target.read_text(encoding="utf-8")
    if clean_entry in existing:
        print(f"Already present: {target}")
        return

    dated_line = f"- {datetime.now().strftime('%Y-%m-%d')}: {clean_entry}\n"
    if existing and not existing.endswith("\n"):
        dated_line = "\n" + dated_line
    target.write_text(existing + dated_line, encoding="utf-8")
    print(f"Appended confirmed taste: {target}")


if __name__ == "__main__":
    main()
