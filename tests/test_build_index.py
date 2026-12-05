#!/usr/bin/env python3
"""Check scripts/build_index.py against small hubs built in a temp folder.

Each case writes entity files next to the real .hub/schema.json and checks .hub/graph.json,
INDEX.md or the CLI exit code. build_index.py does not validate, so cases may hold entities
the validator would reject (duplicate ids, unknown types) to prove the indexer fails cleanly.

Needs requirements-dev.txt. Run: python3 tests/test_build_index.py
Exits 1 if any case does not give the expected result.
"""
import contextlib
import html
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_index
from build_index import (
    REVERSE_LINK_NAMES,
    build_graph,
    layer_order,
    main,
    render_index_md,
    sort_ids,
)

SCHEMA = json.loads((ROOT / ".hub" / "schema.json").read_text())
TYPES = SCHEMA["x-hub"]["types"]
SCRIPT = [sys.executable, str(ROOT / "scripts" / "build_index.py")]


def ent(eid, links=None, path=None, status="draft", **extra):
    """An entity as (relative path, frontmatter)."""
    prefix = eid.split("-")[0]
    info = TYPES.get(prefix, {"type": prefix.lower(), "altitude": "logical", "path": "design/02-logical/other"})
    alt = info["altitude"] if info["altitude"] != "any" else "logical"
    fm = {"id": eid, "type": info["type"], "title": f"{eid} title", "altitude": alt,
          "status": status, "owner": "@team", "updated": "2026-12-04"}
    if links is not None:
        fm["links"] = links
    fm.update(extra)
    return (path or info.get("file") or f"{info['path']}/{eid}-example.md"), fm


def build(tmp, entities, extra_files=()):
    """Reset tmp to a hub holding only the given entities and the real schema."""
    shutil.rmtree(tmp / "design", ignore_errors=True)
    for p in (tmp / "INDEX.md", tmp / ".hub" / "graph.json"):
        p.unlink(missing_ok=True)
    (tmp / ".hub").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / ".hub" / "schema.json", tmp / ".hub" / "schema.json")
    for rel, fm in entities:
        f = tmp / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True) + "---\n\nBody.\n",
                     encoding="utf-8")
    for rel, text in extra_files:
        f = tmp / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")


def run(tmp, *args):
    return subprocess.run(SCRIPT + ["--root", str(tmp), *args], check=False, capture_output=True, text=True)


def raises(fn, *args, match=""):
    try:
        fn(*args)
    except ValueError as exc:
        return match in str(exc)
    return False


def rows(index, eid):
    return [line for line in index.splitlines() if line.startswith(f"| [{eid}](")]


def cells(row):
    """Split a GFM table row on unescaped pipes, as a GFM parser does."""
    parts = re.split(r"(?<!\\)\|", row)
    return [c.strip() for c in parts[1:-1]]


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok or not detail else f"\n      {detail}"))
    return ok


def main_quiet(argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return main(argv)


def cases(tmp):
    results = []

    def case(name, ok, detail=""):
        results.append(check(name, ok, detail))

    sys_ = ent("SYS-001")

    # Duplicate ids fail in build_graph() and in the CLI, naming both files.
    build(tmp, [sys_, ent("CMP-001", {"parent": ["SYS-001"]}),
                ent("CMP-001", {"parent": ["SYS-001"]}, path="design/02-logical/components/CMP-001-copy.md")])
    try:
        build_graph(tmp)
        case("duplicate id: build_graph raises", False, "no error")
    except ValueError as exc:
        msg = str(exc)
        case("duplicate id: build_graph raises naming both paths",
             "CMP-001-example.md" in msg and "CMP-001-copy.md" in msg, msg)
    proc = run(tmp)
    case("duplicate id: CLI exits 1 and writes nothing",
         proc.returncode == 1 and "duplicate id CMP-001" in proc.stderr and not (tmp / "INDEX.md").exists(),
         proc.stderr.strip())
    case("duplicate id: main() returns 1", main_quiet(["--root", str(tmp)]) == 1)

    # verdict, CTR.spec, null links.
    build(tmp, [sys_,
                ent("CTR-001", {"parent": ["SYS-001"]}, path="design/02-logical/contracts/CTR-001-api.md",
                    spec="CTR-001-api.openapi.yaml"),
                ent("CMP-001", {"parent": ["SYS-001"], "supersedes": None, "consumes": None}),
                ent("REV-001", {"affects": ["CMP-001"]}, status="open", verdict="changes_requested")],
          extra_files=[("design/02-logical/contracts/CTR-001-api.openapi.yaml", "openapi: 3.1.0\n")])
    proc = run(tmp)
    graph = json.loads((tmp / ".hub" / "graph.json").read_text()) if proc.returncode == 0 else {"entities": {}}
    index = (tmp / "INDEX.md").read_text() if proc.returncode == 0 else ""
    e = graph["entities"]
    case("generates", proc.returncode == 0, proc.stderr.strip())
    case("verdict in graph.json", e.get("REV-001", {}).get("verdict") == "changes_requested")
    case("verdict in INDEX.md as status (verdict)",
         any("`open` (`changes_requested`)" in r for r in rows(index, "REV-001")))
    case("CTR.spec is a repo-relative POSIX path",
         e.get("CTR-001", {}).get("spec") == "design/02-logical/contracts/CTR-001-api.openapi.yaml",
         str(e.get("CTR-001", {}).get("spec")))
    case("non-CTR nodes carry no spec", "spec" not in e.get("CMP-001", {}))
    case("null links are dropped", e.get("CMP-001", {}).get("links") == {"parent": ["SYS-001"]},
         str(e.get("CMP-001", {}).get("links")))
    case("no null anywhere in links",
         all(v is not None for n in e.values() for v in n["links"].values()))
    build(tmp, [sys_, ent("CTR-001", {"parent": ["SYS-001"]}, spec="../../../../outside.openapi.yaml")])
    case("CTR.spec outside the hub raises", raises(build_graph, tmp, match="outside the hub root"))

    # Title escaping keeps the column count.
    titles = {"CMP-001": "A|B", "CMP-002": "A\\|B", "CMP-003": "Trailing \\", "CMP-004": "Pipes || and \\\\|"}
    build(tmp, [sys_] + [ent(i, {"parent": ["SYS-001"]}, title=t) for i, t in titles.items()])
    proc = run(tmp)
    index = (tmp / "INDEX.md").read_text() if proc.returncode == 0 else ""
    for eid, title in titles.items():
        r = rows(index, eid)
        c = cells(r[0]) if r else []
        case(f"title {title!r}: 7 columns and round-trips",
             len(c) == 7 and html.unescape(c[2]) == title, r[0] if r else "row missing")
    case("INDEX.md has no trailing spaces", all(line == line.rstrip() for line in index.splitlines()))

    # Natural sorting of nodes, outbound links and reverse links.
    nums = ["CMP-1000", "CMP-101", "CMP-010", "CMP-002"]
    want = ["CMP-002", "CMP-010", "CMP-101", "CMP-1000"]
    build(tmp, [sys_] + [ent(i, {"parent": ["SYS-001"]}) for i in nums]
          + [ent("EPC-001", {"implements": nums}), ent("EPC-002", {"implements": nums})]
          + [ent(f"EPC-{n}", {"implements": ["CMP-002"]}) for n in ("1000", "010")])
    g = build_graph(tmp)
    case("sort_ids is natural", sort_ids(nums) == want, str(sort_ids(nums)))
    case("nodes sorted naturally", [k for k in g if k.startswith("CMP")] == want, str(list(g)))
    case("EPC nodes sorted naturally",
         [k for k in g if k.startswith("EPC")] == ["EPC-001", "EPC-002", "EPC-010", "EPC-1000"])
    case("outbound links sorted naturally", g["EPC-001"]["links"]["implements"] == want,
         str(g["EPC-001"]["links"]))
    case("reverse links sorted naturally",
         g["CMP-002"]["reverse_links"]["implemented_by"] == ["EPC-001", "EPC-002", "EPC-010", "EPC-1000"],
         str(g["CMP-002"]["reverse_links"]))
    idx = render_index_md(g, SCHEMA)
    order = [m for m in re.findall(r"^\| \[(CMP-\d+)\]", idx, re.MULTILINE)]
    case("INDEX.md rows sorted naturally", order == want, str(order))

    # Outbound Links column, including a leaf STR.
    build(tmp, [sys_, ent("CMP-001", {"parent": ["SYS-001"]}), ent("DOM-001", {"parent": ["CMP-001"]}),
                ent("EPC-001", {"implements": ["CMP-001"]}),
                ent("STR-001", {"parent": ["EPC-001"], "implements": ["DOM-001", "CMP-001"]}),
                ent("CMP-002", {"parent": ["SYS-001"], "supersedes": "CMP-001"})])
    idx = render_index_md(build_graph(tmp), SCHEMA)
    header = "| ID | Type | Title | Status | Owner | Links | Reverse Links |"
    case("header has Links and Reverse Links", header in idx)
    str_row = cells(rows(idx, "STR-001")[0])
    case("STR row shows parent and implements",
         str_row[5] == "parent: EPC-001; implements: CMP-001, DOM-001" and str_row[6] == "—", str(str_row))
    case("scalar link renders", cells(rows(idx, "CMP-002")[0])[5] == "parent: SYS-001; supersedes: CMP-001")
    case("no outbound links renders —", cells(rows(idx, "SYS-001")[0])[5] == "—")

    # Sections come from x-hub.types.
    sections = layer_order(SCHEMA)
    covered = [t for _, types in sections for t in types]
    case("every x-hub type lands in exactly one section",
         sorted(covered) == sorted(info["type"] for info in TYPES.values()), str(sections))
    case("section headings in altitude order",
         [h for h, _ in sections] == ["Foundations", "10,000' Context", "1,000' Logical",
                                      "Ground Level Execution", "Governance"])
    schema_new = json.loads(json.dumps(SCHEMA))
    schema_new["x-hub"]["types"]["XYZ"] = {"type": "xyz", "altitude": "logical", "path": "design/02-logical/xyz"}
    case("a new schema type joins its altitude's section",
         "xyz" in dict(layer_order(schema_new))["1,000' Logical"])
    schema_bad = json.loads(json.dumps(SCHEMA))
    schema_bad["x-hub"]["types"]["XYZ"] = {"type": "xyz", "altitude": "orbit"}
    case("an unknown altitude raises", raises(layer_order, schema_bad, match="orbit"))
    build(tmp, [sys_, ent("XYZ-001")])
    case("an entity of unknown type raises in render_index_md",
         raises(render_index_md, build_graph(tmp), SCHEMA, match="XYZ-001"))
    case("an entity of unknown type fails the CLI", run(tmp).returncode == 1)
    case("render_index_md(nodes) loads the repo schema by default",
         "## Foundations" in render_index_md({}))

    # Reverse link names cover the schema's link keys.
    case("REVERSE_LINK_NAMES matches x-hub.links.rules",
         set(REVERSE_LINK_NAMES) == set(SCHEMA["x-hub"]["links"]["rules"]),
         str(set(REVERSE_LINK_NAMES) ^ set(SCHEMA["x-hub"]["links"]["rules"])))

    # --check.
    build(tmp, [sys_, ent("CMP-001", {"parent": ["SYS-001"]})])
    missing = run(tmp, "--check")
    run(tmp)
    fresh = run(tmp, "--check")
    (tmp / "INDEX.md").write_text((tmp / "INDEX.md").read_text() + "\n")
    stale_index = run(tmp, "--check")
    run(tmp)
    (tmp / ".hub" / "graph.json").write_text("{}\n")
    stale_graph = run(tmp, "--check")
    case("--check exits 1 when outputs are missing", missing.returncode == 1)
    case("--check exits 0 when up to date", fresh.returncode == 0, fresh.stderr.strip())
    case("--check exits 1 when INDEX.md is stale",
         stale_index.returncode == 1 and "INDEX.md" in stale_index.stderr, stale_index.stderr.strip())
    case("--check exits 1 when graph.json is stale",
         stale_graph.returncode == 1 and "graph.json" in stale_graph.stderr, stale_graph.stderr.strip())
    run(tmp)
    (tmp / "design/02-logical/components/CMP-002-example.md").write_text(
        (tmp / "design/02-logical/components/CMP-001-example.md").read_text().replace("CMP-001", "CMP-002"))
    new_entity = run(tmp, "--check")
    case("--check exits 1 after a new entity is added",
         new_entity.returncode == 1 and "INDEX.md" in new_entity.stderr and "graph.json" in new_entity.stderr,
         new_entity.stderr.strip())

    # --schema PATH: index a hub that has no local .hub/schema.json (or .hub/ directory yet).
    build(tmp, [sys_, ent("CMP-001", {"parent": ["SYS-001"]})])
    shutil.rmtree(tmp / ".hub")
    ext_schema = ROOT / ".hub" / "schema.json"
    g_ext = build_graph(tmp, schema_path=ext_schema)
    case("build_graph() accepts external schema_path", "CMP-001" in g_ext and "SYS-001" in g_ext, str(list(g_ext)))
    no_schema = run(tmp)
    gen_ext = run(tmp, "--schema", str(ext_schema))
    fresh_ext = run(tmp, "--check", "--schema", str(ext_schema))
    bad_schema = run(tmp, "--schema", str(tmp / "missing.json"))
    case("--schema omitted fails when local schema is missing", no_schema.returncode == 1, no_schema.stderr.strip())
    case("--schema generates INDEX.md and .hub/graph.json without local schema",
         gen_ext.returncode == 0 and (tmp / "INDEX.md").exists() and (tmp / ".hub" / "graph.json").exists(),
         gen_ext.stderr.strip())
    case("--check with --schema passes when up to date", fresh_ext.returncode == 0, fresh_ext.stderr.strip())
    case("missing --schema path exits 1", bad_schema.returncode == 1, bad_schema.stderr.strip())

    # The committed repo and example indexes are current.
    case("repo INDEX.md and graph.json are current", main_quiet(["--check"]) == 0)
    case("examples/billing-mvp INDEX.md and graph.json are current",
         main_quiet(["--check", "--root", str(ROOT / "examples" / "billing-mvp"),
                     "--schema", str(ROOT / ".hub" / "schema.json")]) == 0)
    return results


def main_tests():
    assert build_index.ALTITUDE_HEADINGS  # module imported from this checkout
    with tempfile.TemporaryDirectory() as d:
        results = cases(Path(d))
    passed = sum(results)
    print(f"\n{passed}/{len(results)} as expected")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main_tests())
