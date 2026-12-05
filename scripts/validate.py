#!/usr/bin/env python3
"""Validate all design/ entities against .hub/schema.json and the cross-file rules in x-hub.graph_rules.

Thin CLI wrapper around `design_hub.validate` kept for backwards compatibility with
`make validate` and direct `python3 scripts/validate.py` invocations.

Usage: python3 scripts/validate.py [--root PATH] [--strict]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.validate import (
    DATE_RE,
    DELIMITER,
    IMPLEMENTED_RULES,
    UniqueKeyLoader,
    enabled_rules,
    entity_files,
    iter_link_targets,
    load_schema,
    parse_frontmatter,
    spec_problem,
    updated_error,
    validate,
)
from design_hub.validate import main as _main

__all__ = [
    "DATE_RE",
    "DELIMITER",
    "IMPLEMENTED_RULES",
    "ROOT",
    "UniqueKeyLoader",
    "enabled_rules",
    "entity_files",
    "iter_link_targets",
    "load_schema",
    "main",
    "parse_frontmatter",
    "spec_problem",
    "updated_error",
    "validate",
]


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
