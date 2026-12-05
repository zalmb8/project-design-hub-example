#!/usr/bin/env python3
"""Give a design hub entity a new ID and rewrite every reference to it.

Thin CLI wrapper around `design_hub.renumber` kept for backwards compatibility with
`make renumber` and direct `python3 scripts/renumber.py` invocations.

Usage: python3 scripts/renumber.py --old CMP-002 --new CMP-003 [--root PATH] [--no-index] [--dry-run]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.renumber import (
    DEFAULT_SPEC_EXTENSIONS,
    ID_PATTERN,
    files_for_id,
    plan,
    rewrite,
    spec_extensions,
    token_pattern,
)
from design_hub.renumber import main as _main

__all__ = [
    "DEFAULT_SPEC_EXTENSIONS",
    "ID_PATTERN",
    "ROOT",
    "files_for_id",
    "main",
    "plan",
    "rewrite",
    "spec_extensions",
    "token_pattern",
]


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
