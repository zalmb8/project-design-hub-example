#!/usr/bin/env python3
"""Generate .hub/graph.json and INDEX.md from design/ frontmatter.

Thin CLI wrapper around `design_hub.build_index` kept for backwards compatibility with
`make index` and direct `python3 scripts/build_index.py` invocations.

Usage: python3 scripts/build_index.py [--check] [--root PATH]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.build_index import (
    ALTITUDE_HEADINGS,
    ID_RE,
    REVERSE_LINK_NAMES,
    build_graph,
    clean_links,
    escape_cell,
    format_links,
    id_key,
    layer_order,
    render_index_md,
    sort_ids,
    spec_path,
)
from design_hub.build_index import main as _main

__all__ = [
    "ALTITUDE_HEADINGS",
    "ID_RE",
    "REVERSE_LINK_NAMES",
    "ROOT",
    "build_graph",
    "clean_links",
    "escape_cell",
    "format_links",
    "id_key",
    "layer_order",
    "main",
    "render_index_md",
    "sort_ids",
    "spec_path",
]


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
