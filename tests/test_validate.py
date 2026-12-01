#!/usr/bin/env python3
"""Check scripts/validate.py and scripts/build_index.py against small hubs built in a temp folder.

Each case writes a few entity files next to the real .hub/schema.json and states the
exact errors and warnings it expects (as substrings). A case fails if an expected
message is missing or if any unexpected message appears.

Needs requirements-dev.txt. Run: python3 tests/test_validate.py
Exits 1 if any case does not give the expected result.
"""
import json, shutil, subprocess, sys, tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate import validate, IMPLEMENTED_RULES  # noqa: E402

SCHEMA = json.loads((ROOT / ".hub" / "schema.json").read_text())
TYPES = SCHEMA["x-hub"]["types"]
ALTITUDE = {"nfr": "foundation", "sys": "context", "act": "context", "ext": "context", "flw": "context",
            "cmp": "logical", "ctr": "logical", "dom": "logical", "epc": "execution", "str": "execution",
            "ver": "execution"}


def ent(eid, status, links=None, path=None, **extra):
    """An entity as (relative path, frontmatter)."""
    prefix = eid.split("-")[0]
    t = prefix.lower()
    fm = {"id": eid, "type": t, "title": f"{eid} title", "altitude": ALTITUDE.get(t, "logical"),
          "status": status, "owner": "@team", "updated": "2026-11-30"}
    if links is not None:
        fm["links"] = links
    fm.update(extra)
    info = TYPES[prefix]
    return (path or info.get("file") or f"{info['path']}/{eid}-example.md"), fm


SYS = ent("SYS-001", "approved")


def build(tmp, files):
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / ".hub").mkdir(parents=True)
    shutil.copy(ROOT / ".hub" / "schema.json", tmp / ".hub" / "schema.json")
    for anchor in SCHEMA["x-hub"]["exempt_files"]:
        p = tmp / anchor
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Prose anchor\n\nNo frontmatter here.\n")
    for rel, content in files:
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, dict):
            content = "---\n" + yaml.safe_dump(content, sort_keys=False) + "---\n\n# Body\n"
        p.write_text(content)


CASES = [
    # (name, files, expected error substrings, expected warning substrings)
    ("minimal valid hub", [SYS, ent("ACT-001", "approved", {"parent": ["SYS-001"]})], [], []),
    ("unquoted YAML date is accepted", [SYS, ("design/01-context/actors/ACT-001-admin.md",
        "---\nid: ACT-001\ntype: act\ntitle: \"Admin\"\naltitude: context\nstatus: draft\nowner: \"@team\"\n"
        "updated: 2026-11-30\nlinks:\n---\n")], [], []),
    ("missing frontmatter", [SYS, ("design/01-context/actors/ACT-001-admin.md", "# No frontmatter\n")],
        ["Missing opening '---'"], []),
    ("schema error is reported once, without follow-on broken links",
        [SYS, ent("ACT-001", "done"), ent("FLW-001", "draft", {"involves": ["ACT-001"]})],
        ["[status]: 'done' is not one of"], []),
    ("duplicate ID", [SYS, ent("ACT-001", "draft"), ent("ACT-001", "draft", path="design/01-context/actors/ACT-001-other.md")],
        ["Duplicate ID 'ACT-001'"], []),
    ("targets_must_exist", [SYS, ent("ACT-001", "draft", {"parent": ["SYS-001"]}),
        ent("FLW-001", "draft", {"involves": ["ACT-009"]})], ["Broken link 'involves' -> 'ACT-009'"], []),
    ("no_self_links", [SYS, ent("CMP-001", "draft", {"parent": ["CMP-001"]})], ["'parent' links to itself"], []),
    ("no_parent_cycles", [SYS, ent("CMP-001", "draft", {"parent": ["CMP-002"]}), ent("CMP-002", "draft", {"parent": ["CMP-001"]})],
        ["CMP-001-example.md: parent chain loops back", "CMP-002-example.md: parent chain loops back"], []),
    ("superseded_status_requires_inbound", [SYS, ent("ACT-001", "superseded")],
        ["Status is 'superseded' but no entity lists 'supersedes: ACT-001'"], []),
    ("superseded with successor is fine", [SYS, ent("ACT-001", "superseded"), ent("ACT-002", "draft", {"supersedes": "ACT-001"})],
        [], []),
    ("max_inbound supersedes", [SYS, ent("ACT-001", "superseded"), ent("ACT-002", "draft", {"supersedes": "ACT-001"}),
        ent("ACT-003", "draft", {"supersedes": "ACT-001"})], ["At most 1 entity may use 'supersedes: ACT-001'"], []),
    ("resolved_question_requires_inbound", [SYS, ent("QST-001", "resolved")],
        ["Question is 'resolved' but no ADR/SPK/RFC links via 'answers: [QST-001]'"], []),
    ("resolved question with answer is fine", [SYS, ent("QST-001", "resolved"), ent("ADR-001", "accepted", {"answers": ["QST-001"]})],
        [], []),
    ("blocking_reviews", [SYS, ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "open", {"affects": ["CMP-001"]}, verdict="changes_requested")],
        ["Cannot be 'approved' while review 'REV-001' is open with verdict 'changes_requested'"], []),
    ("open review with approved verdict does not block", [SYS, ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "open", {"affects": ["CMP-001"]}, verdict="approved")], [], []),
    ("resolved blocking review does not block", [SYS, ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "resolved", {"affects": ["CMP-001"]}, verdict="blocked")], [], []),
    ("unresolved_blockers", [SYS, ent("EPC-001", "ready"), ent("QST-001", "open"),
        ent("STR-001", "in_progress", {"parent": ["EPC-001"], "blocked_by": ["QST-001"]})],
        ["Cannot be 'in_progress' while blocker 'QST-001' is 'open'"], []),
    ("resolved blocker keeps link as history", [SYS, ent("EPC-001", "ready"), ent("QST-001", "resolved"),
        ent("ADR-001", "accepted", {"answers": ["QST-001"]}),
        ent("STR-001", "ready", {"parent": ["EPC-001"], "blocked_by": ["QST-001"]})], [], []),
    ("no_dependency_on_inactive", [SYS, ent("CMP-001", "superseded"), ent("CMP-002", "approved", {"supersedes": "CMP-001"}),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]})],
        ["'ready' entity links via 'implements' to superseded 'CMP-001'"], []),
    ("warn_on_link_to_inactive (draft source is a warning)", [SYS, ent("CMP-001", "superseded"),
        ent("CMP-002", "approved", {"supersedes": "CMP-001"}), ent("EPC-001", "draft", {"implements": ["CMP-001"]})],
        [], ["'implements' links to superseded 'CMP-001'"]),
    ("warning covers rejected governance", [SYS, ent("RFC-001", "rejected"), ent("ACT-001", "draft", {"informed_by": ["RFC-001"]})],
        [], ["'informed_by' links to rejected 'RFC-001'"]),
    ("file_must_match_type_path", [SYS, ent("ACT-001", "draft", path="design/01-context/flows/ACT-001-admin.md")],
        ["'ACT-001' must live in design/01-context/actors/"], []),
    ("id_must_match_filename (wrong ID)", [SYS, ent("ACT-001", "draft", path="design/01-context/actors/ACT-002-admin.md")],
        ["Filename must be 'ACT-001-<slug>.md'"], []),
    ("id_must_match_filename (bad slug)", [SYS, ent("ACT-001", "draft", path="design/01-context/actors/ACT-001-Admin_User.md")],
        ["Filename must be 'ACT-001-<slug>.md'"], []),
    ("spec_file_must_exist", [SYS, ent("CTR-001", "draft", spec="CTR-001-example.openapi.yaml")],
        ["spec file 'CTR-001-example.openapi.yaml' does not exist"], []),
    ("upstream_must_be_live (parent still draft)", [ent("SYS-001", "draft"), ent("CMP-001", "approved", {"parent": ["SYS-001"]})],
        ["Cannot be 'approved' while its parent 'SYS-001' is 'draft'"], []),
    ("upstream_must_be_live (implements still in review)", [SYS, ent("CMP-001", "in_review", {"parent": ["SYS-001"]}),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]})],
        ["Cannot be 'ready' while its implements 'CMP-001' is 'in_review'"], []),
    ("upstream_must_be_live (story under draft epic)", [SYS, ent("EPC-001", "draft"),
        ent("STR-001", "ready", {"parent": ["EPC-001"]})],
        ["Cannot be 'ready' while its parent 'EPC-001' is 'draft'"], []),
    ("draft entity may sit under a draft parent", [ent("SYS-001", "draft"), ent("CMP-001", "draft", {"parent": ["SYS-001"]})],
        [], []),
    ("ready epic implementing an approved component is fine", [SYS, ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]})], [], []),
    ("spec file present is fine", [SYS, ent("CTR-001", "draft", spec="CTR-001-example.openapi.yaml"),
        ("design/02-logical/contracts/CTR-001-example.openapi.yaml", "openapi: 3.1.0\n")], [], []),
]


def run_case(tmp, name, files, want_errors, want_warnings, schema_override=None):
    build(tmp, files)
    if schema_override:
        (tmp / ".hub" / "schema.json").write_text(json.dumps(schema_override))
    errors, warnings, _ = validate(tmp)
    problems = []
    for got, want, kind in ((errors, want_errors, "error"), (warnings, want_warnings, "warning")):
        for w in want:
            if not any(w in g for g in got):
                problems.append(f"missing {kind}: {w}")
        for g in got:
            if not any(w in g for w in want):
                problems.append(f"unexpected {kind}: {g}")
    print(f"{'FAIL' if problems else 'PASS'}  {name}")
    for p in problems:
        print(f"      {p}")
    return not problems


def main():
    passed = total = 0
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "hub"
        for name, files, errs, warns in CASES:
            total += 1
            passed += run_case(tmp, name, files, errs, warns)

        # Every rule in x-hub.graph_rules must be implemented, and an unknown rule must fail.
        total += 1
        rules = set(SCHEMA["x-hub"]["graph_rules"])
        ok = rules == IMPLEMENTED_RULES
        print(f"{'PASS' if ok else 'FAIL'}  graph_rules in schema match IMPLEMENTED_RULES")
        if not ok:
            print(f"      only in schema: {sorted(rules - IMPLEMENTED_RULES)}; "
                  f"only in validate.py: {sorted(IMPLEMENTED_RULES - rules)}")
        passed += ok
        total += 1
        override = json.loads(json.dumps(SCHEMA))
        override["x-hub"]["graph_rules"]["made_up_rule"] = True
        passed += run_case(tmp, "unknown graph rule is an error", [SYS], ["graph rule 'made_up_rule' is not implemented"], [],
                           schema_override=override)

        # build_index.py: reverse links, then --check before and after a change.
        total += 1
        build(tmp, [SYS, ent("EPC-001", "ready"), ent("STR-001", "ready", {"parent": ["EPC-001"]}),
                    ent("REV-001", "open", {"affects": ["EPC-001"]}, verdict="approved")])
        script = [sys.executable, str(ROOT / "scripts" / "build_index.py"), "--root", str(tmp)]
        gen = subprocess.run(script, capture_output=True, text=True)
        fresh = subprocess.run(script + ["--check"], capture_output=True, text=True)
        graph = json.loads((tmp / ".hub" / "graph.json").read_text()) if gen.returncode == 0 else {}
        epic = graph.get("entities", {}).get("EPC-001", {})
        index = (tmp / "INDEX.md").read_text() if gen.returncode == 0 else ""
        build(tmp, [SYS, ent("EPC-001", "ready")])
        (tmp / ".hub" / "graph.json").write_text(json.dumps(graph))
        stale = subprocess.run(script + ["--check"], capture_output=True, text=True)
        checks = {
            "generates": gen.returncode == 0,
            "reverse links": epic.get("reverse_links") == {"affected_by": ["REV-001"], "children": ["STR-001"]},
            "INDEX.md lists entities": "[STR-001](design/03-execution/stories/STR-001-example.md)" in index,
            "--check passes when fresh": fresh.returncode == 0,
            "--check fails when stale": stale.returncode == 1,
        }
        bad = [k for k, v in checks.items() if not v]
        print(f"{'FAIL' if bad else 'PASS'}  build_index.py")
        for k in bad:
            print(f"      failed: {k}")
        if not checks["generates"]:
            print("      " + gen.stderr.strip())
        passed += not bad

    print(f"\n{passed}/{total} as expected")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
