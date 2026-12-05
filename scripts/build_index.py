#!/usr/bin/env python3
"""Generate .hub/graph.json and INDEX.md from design/ frontmatter.

Thin CLI wrapper around `design_hub.build_index` kept for backwards compatibility with
`make index` and direct `python3 scripts/build_index.py` invocations.

Usage: python3 scripts/build_index.py [--check] [--root PATH] [--schema PATH]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from design_hub.build_index import (
    ALTITUDE_HEADINGS,
    ID_RE,
    REVERSE_LINK_NAMES,
    build_project_metadata,
    clean_links,
    escape_cell,
    format_links,
    id_key,
    layer_order,
    sort_ids,
    spec_path,
)
from design_hub.build_index import build_graph as _build_graph
from design_hub.build_index import main as _main
from design_hub.build_index import render_index_md as _render_index_md
from design_hub.validate import load_schema as _load_schema

__all__ = [
    "ALTITUDE_HEADINGS",
    "ID_RE",
    "REVERSE_LINK_NAMES",
    "ROOT",
    "build_graph",
    "build_project_metadata",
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


def build_graph(
    root: Path,
    schema: dict[str, Any] | None = None,
    schema_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    return _build_graph(root, schema=schema, schema_path=schema_path, allow_bundled_fallback=False)


def render_index_md(
    nodes: dict[str, dict[str, Any]],
    schema: dict[str, Any] | None = None,
    schema_path: Path | None = None,
) -> str:
    if schema is None:
        schema = _load_schema(ROOT, schema_path, allow_bundled_fallback=False)
    return _render_index_md(nodes, schema=schema)


def main(argv: list[str] | None = None) -> int:
    return _main(argv, default_root=ROOT, allow_bundled_fallback=False)


if __name__ == "__main__":
    raise SystemExit(main())
