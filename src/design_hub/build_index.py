"""Generate .hub/graph.json and INDEX.md from design/ frontmatter."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from design_hub.validate import (
    entity_files,
    iter_link_targets,
    load_schema,
    parse_frontmatter,
    parse_project_config,
)

REVERSE_LINK_NAMES = {
    "parent": "children",
    "implements": "implemented_by",
    "consumes": "consumed_by",
    "exposes": "exposed_by",
    "involves": "involved_in",
    "governed_by": "governs",
    "verified_by": "verifies",
    "blocked_by": "blocks",
    "informed_by": "informs",
    "affects": "affected_by",
    "answers": "answered_by",
    "supersedes": "superseded_by",
}

# INDEX.md sections, in order, keyed by the altitude each type declares in x-hub.types.
ALTITUDE_HEADINGS = {
    "foundation": "Foundations",
    "context": "10,000' Context",
    "logical": "1,000' Logical",
    "execution": "Ground Level Execution",
    "any": "Governance",
}

ID_RE = re.compile(r"([A-Za-z]+)-([0-9]+)")


def id_key(entity_id: str) -> tuple[str, int, str]:
    """Natural sort key: CMP-002 < CMP-010 < CMP-101 < CMP-1000. Odd ids sort by text."""
    m = ID_RE.fullmatch(entity_id)
    if m:
        return (m.group(1), int(m.group(2)), entity_id)
    return (entity_id, -1, entity_id)


def sort_ids(ids: list[str]) -> list[str]:
    return sorted(ids, key=id_key)


def _xhub(schema: dict[str, Any]) -> dict[str, Any]:
    """Accept either the whole schema or its x-hub block."""
    return schema.get("x-hub", schema)


def layer_order(schema: dict[str, Any]) -> list[tuple[str, set[str]]]:
    """(heading, entity types) per INDEX.md section, derived from x-hub.types."""
    sections: dict[str, set[str]] = {alt: set() for alt in ALTITUDE_HEADINGS}
    for prefix, info in _xhub(schema).get("types", {}).items():
        alt = info.get("altitude")
        if alt not in sections:
            raise ValueError(f"type {prefix} has altitude {alt!r}, which no INDEX.md section covers")
        sections[alt].add(info["type"])
    return [(ALTITUDE_HEADINGS[alt], types) for alt, types in sections.items()]


def _link_key_order(schema: dict[str, Any]) -> dict[str, int]:
    rules = list(_xhub(schema).get("links", {}).get("rules", {}))
    return {k: i for i, k in enumerate(rules or REVERSE_LINK_NAMES)}


def clean_links(links: dict[str, Any], key_order: dict[str, int]) -> dict[str, Any]:
    """Drop null links, sort list targets naturally, and order keys as the schema lists them."""
    out: dict[str, Any] = {}
    for key in sorted(
        (k for k, v in links.items() if v is not None),
        key=lambda k: (key_order.get(k, len(key_order)), k),
    ):
        val = links[key]
        out[key] = sort_ids(val) if isinstance(val, list) and all(isinstance(x, str) for x in val) else val
    return out


def spec_path(path: Path, spec: str, root: Path) -> str:
    """A CTR's spec as a repo-relative POSIX path; raise if it points outside the hub."""
    target = Path(os.path.normpath(path.parent / spec))
    try:
        return target.relative_to(Path(os.path.normpath(root))).as_posix()
    except ValueError:
        raise ValueError(
            f"{path.relative_to(root).as_posix()}: spec '{spec}' resolves outside the hub root"
        ) from None


def build_graph(
    root: Path,
    schema: dict[str, Any] | None = None,
    schema_path: Path | None = None,
    *,
    allow_bundled_fallback: bool = True,
) -> dict[str, dict[str, Any]]:
    schema = (
        schema
        if schema is not None
        else load_schema(root, schema_path, allow_bundled_fallback=allow_bundled_fallback)
    )
    key_order = _link_key_order(schema)
    nodes: dict[str, dict[str, Any]] = {}
    reverse_map: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

    for path in entity_files(root, _xhub(schema)):
        rel = path.relative_to(root).as_posix()
        data, err = parse_frontmatter(path)
        if err or data is None:
            raise ValueError(f"{rel}: {err}")
        entity_id = data["id"]
        if entity_id in nodes:
            raise ValueError(f"duplicate id {entity_id} in {nodes[entity_id]['path']} and {rel}")
        links = clean_links(data.get("links") or {}, key_order)

        node: dict[str, Any] = {
            "id": entity_id,
            "type": data["type"],
            "title": data["title"],
            "altitude": data["altitude"],
            "status": data["status"],
            "owner": data["owner"],
            "updated": data["updated"],
            "path": rel,
            "links": links,
            "reverse_links": {},
        }
        if "verdict" in data:
            node["verdict"] = data["verdict"]
        if "spec" in data and isinstance(data["spec"], str):
            node["spec"] = spec_path(path, data["spec"], root)
        if "repos" in data and isinstance(data["repos"], list):
            node["repos"] = list(data["repos"])
        nodes[entity_id] = node

        for link_key, dst_id in iter_link_targets(links):
            rev_key = REVERSE_LINK_NAMES.get(link_key, f"rev_{link_key}")
            reverse_map[dst_id][rev_key].append(entity_id)

    for entity_id, node in nodes.items():
        rev = reverse_map.get(entity_id, {})
        node["reverse_links"] = {k: sort_ids(v) for k, v in sorted(rev.items())}

    return {k: nodes[k] for k in sort_ids(list(nodes))}


def build_project_metadata(root: Path) -> dict[str, Any]:
    """Return top-level project/repos metadata for graph.json, or {} if .hub/project.yaml is absent."""
    data, err = parse_project_config(root)
    if err is not None:
        raise ValueError(f".hub/project.yaml: {err}")
    if data is None:
        return {}
    meta: dict[str, Any] = {}
    if "project" in data:
        if not isinstance(data["project"], str):
            raise TypeError(".hub/project.yaml: 'project' must be a string")
        meta["project"] = data["project"]
    repos = data.get("repos")
    if not isinstance(repos, dict):
        raise TypeError(".hub/project.yaml: 'repos' must be a mapping")
    if not all(isinstance(k, str) for k in repos):
        raise ValueError(".hub/project.yaml: repo aliases must be strings")
    cleaned_repos: dict[str, dict[str, Any]] = {}
    for alias, entry in sorted(repos.items()):
        if not isinstance(entry, dict) or not all(isinstance(k, str) for k in entry):
            raise ValueError(f".hub/project.yaml: repo '{alias}' must be a string-keyed mapping")
        cleaned_repos[alias] = dict(entry)
    meta["repos"] = cleaned_repos
    return meta


def escape_cell(text: str) -> str:
    """Make text safe in a GFM table cell: backslashes and pipes become HTML entities."""
    return text.replace("\\", "&#92;").replace("|", "&#124;").replace("\n", " ")


def format_links(links: dict[str, Any]) -> str:
    parts = []
    for key, val in links.items():
        if isinstance(val, list):
            if val:
                parts.append(f"{key}: {', '.join(str(v) for v in val)}")
        else:
            parts.append(f"{key}: {val}")
    return escape_cell("; ".join(parts)) if parts else "—"


def render_index_md(
    nodes: dict[str, dict[str, Any]],
    schema: dict[str, Any] | None = None,
    schema_path: Path | None = None,
) -> str:
    schema = schema if schema is not None else load_schema(None, schema_path)
    sections = layer_order(schema)

    unplaced = [n["id"] for n in nodes.values() if sum(n["type"] in types for _, types in sections) != 1]
    if unplaced:
        raise ValueError(
            f"entities with a type outside x-hub.types or in several INDEX.md sections: "
            f"{', '.join(sort_ids(unplaced))}"
        )

    lines: list[str] = [
        "# Design Hub Index",
        "",
        "<!-- Auto-generated by scripts/build_index.py. Do not edit manually. -->",
        "",
        f"Total entities: **{len(nodes)}**",
        "",
    ]

    rendered = 0
    for heading, types in sections:
        section_nodes = [n for n in nodes.values() if n["type"] in types]
        lines.append(f"## {heading}")
        lines.append("")
        if not section_nodes:
            lines.append("_No entities yet._")
            lines.append("")
            continue

        lines.append("| ID | Type | Title | Status | Owner | Links | Reverse Links |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for n in section_nodes:
            id_link = f"[{n['id']}]({n['path']})"
            status_cell = f"`{n['status']}`"
            if "verdict" in n:
                status_cell += f" (`{n['verdict']}`)"
            rev_cell = format_links(n["reverse_links"])
            lines.append(
                f"| {id_link} | `{n['type']}` | {escape_cell(n['title'])} | {status_cell} | "
                f"{escape_cell(n['owner'])} | {format_links(n['links'])} | {rev_cell} |"
            )
            rendered += 1
        lines.append("")

    if rendered != len(nodes):
        raise ValueError(f"INDEX.md rendered {rendered} entities but the graph has {len(nodes)}")
    return "\n".join(lines).rstrip() + "\n"


def main(
    argv: list[str] | None = None,
    *,
    default_root: Path | None = None,
    allow_bundled_fallback: bool = True,
) -> int:
    root_default = default_root if default_root is not None else Path.cwd()
    parser = argparse.ArgumentParser(description="Build .hub/graph.json and INDEX.md.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if INDEX.md or .hub/graph.json is out of date.",
    )
    parser.add_argument("--root", type=Path, default=root_default, help="Hub root (default: current directory).")
    parser.add_argument(
        "--schema",
        type=Path,
        default=None,
        help="Schema JSON path (default: <root>/.hub/schema.json, or bundled schema for design-hub CLI).",
    )
    args = parser.parse_args(argv)
    root = args.root
    if args.schema is not None:
        schema_path: Path | None = args.schema
        if not schema_path.is_file():
            print(f"ERROR: Schema not found at {schema_path}. Run 'make validate' first.", file=sys.stderr)
            return 1
    else:
        local_schema = root / ".hub" / "schema.json"
        if local_schema.is_file():
            schema_path = local_schema
        elif allow_bundled_fallback:
            schema_path = None
        else:
            print(f"ERROR: Schema not found at {local_schema}. Run 'make validate' first.", file=sys.stderr)
            return 1

    graph_path = root / ".hub" / "graph.json"
    index_path = root / "INDEX.md"

    try:
        schema = load_schema(root, schema_path, allow_bundled_fallback=allow_bundled_fallback)
        project_meta = build_project_metadata(root)
        nodes = build_graph(root, schema)
        index_text = render_index_md(nodes, schema)
        graph_doc: dict[str, Any] = {**project_meta, "entities": nodes}
        graph_text = json.dumps(graph_doc, indent=2, ensure_ascii=False) + "\n"
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"ERROR: {exc}. Run 'make validate' first.", file=sys.stderr)
        return 1

    if args.check:
        stale = [
            str(p.relative_to(root))
            for p, text in ((graph_path, graph_text), (index_path, index_text))
            if not p.exists() or p.read_text(encoding="utf-8") != text
        ]
        if stale:
            print(f"ERROR: Index out of date ({', '.join(stale)}). Run 'make index'.", file=sys.stderr)
            return 1
        print("OK: INDEX.md and .hub/graph.json are up to date.")
        return 0

    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph_text, encoding="utf-8")
    index_path.write_text(index_text, encoding="utf-8")
    print(f"Generated {graph_path.relative_to(root)} and {index_path.relative_to(root)} ({len(nodes)} entities).")
    return 0
