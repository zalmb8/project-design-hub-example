#!/usr/bin/env python3
"""Scaffold a new design hub entity from .hub/templates/ and refresh the index.

Thin CLI wrapper around `design_hub.new_entity` kept for backwards compatibility with
`make new` and direct `python3 scripts/new_entity.py` invocations.

Usage: python3 scripts/new_entity.py --type cmp --title "Billing Service" [--owner @handle]
           [--parent SYS-001] [--target CMP-001] [--implements CMP-004,CTR-002]
           [--altitude logical] [--root PATH] [--no-index]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.new_entity import (
    ALTITUDES,
    CONTROL_CHARS,
    COUNTERS_REL,
    DELIMITER_LINE,
    ID_PATTERN,
    TEMPLATES,
    derive_altitude,
    escape_yaml_double_quoted,
    find_entity_file,
    frontmatter_errors,
    load_counters,
    next_id,
    parse_ids,
    record_counter,
    render_template,
    replace_link,
    set_altitude,
    slugify,
    split_template,
)
from design_hub.new_entity import main as _main

__all__ = [
    "ALTITUDES",
    "CONTROL_CHARS",
    "COUNTERS_REL",
    "DELIMITER_LINE",
    "ID_PATTERN",
    "ROOT",
    "TEMPLATES",
    "derive_altitude",
    "escape_yaml_double_quoted",
    "find_entity_file",
    "frontmatter_errors",
    "load_counters",
    "main",
    "next_id",
    "parse_ids",
    "record_counter",
    "render_template",
    "replace_link",
    "set_altitude",
    "slugify",
    "split_template",
]


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
