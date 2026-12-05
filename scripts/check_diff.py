#!/usr/bin/env python3
"""Protected-design diff guard: refuse in-place edits to approved, active or accepted entities.

Thin CLI wrapper around `design_hub.check_diff` kept for backwards compatibility with
`make check-diff` and direct `python3 scripts/check_diff.py` invocations.

Examples:
    python3 scripts/check_diff.py                          # main...HEAD
    python3 scripts/check_diff.py --base origin/main       # what CI runs on a pull request
    python3 scripts/check_diff.py --working-tree           # main vs uncommitted working tree
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.check_diff import (
    DEFAULT_CONTRACT_EXTS,
    OVERRIDE_ENV,
    PROTECTED,
    REMEDY,
    RETIRED,
    RETIREMENT_FIELDS,
    GitError,
    changed_files,
    check,
    env_override,
    git,
    load_xhub,
    resolve_commit,
    retirement_ok,
    show,
    split_frontmatter,
)
from design_hub.check_diff import main as _main

__all__ = [
    "DEFAULT_CONTRACT_EXTS",
    "OVERRIDE_ENV",
    "PROTECTED",
    "REMEDY",
    "RETIRED",
    "RETIREMENT_FIELDS",
    "ROOT",
    "GitError",
    "changed_files",
    "check",
    "env_override",
    "git",
    "load_xhub",
    "main",
    "resolve_commit",
    "retirement_ok",
    "show",
    "split_frontmatter",
]


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
