#!/usr/bin/env python3
"""Check scripts/validate.py and scripts/build_index.py against small hubs built in a temp folder.

Each case writes a few entity files next to the real .hub/schema.json and states the exact
errors and warnings it expects, as substrings. Matching is one-to-one: every expected substring
must match a different message, and there must be exactly as many messages as expectations, so
a duplicate or extra error (or warning) fails the case.

Needs requirements-dev.txt. Run: python3 tests/test_validate.py
Exits 1 if any case does not give the expected result.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate import IMPLEMENTED_RULES, validate

SCHEMA = json.loads((ROOT / ".hub" / "schema.json").read_text())
TYPES = SCHEMA["x-hub"]["types"]
RULES = SCHEMA["x-hub"]["graph_rules"]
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


def rev_ok(n, target, altitude):
    """A resolved, approving review of target, so an approved/ready target raises no review warning."""
    return ent(f"REV-{n:03d}", "resolved", {"affects": [target]}, verdict="approved", altitude=altitude)


def norev(eid):
    """The approved_requires_review warning for eid."""
    return f"verdict approved affects '{eid}'"


def raw(rel, text):
    return (rel, text)


SYS = ent("SYS-001", "approved")
BASE = [SYS, rev_ok(900, "SYS-001", "context")]
# An approved component and a ready epic implementing it, both reviewed.
SLICE = BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}), rev_ok(901, "CMP-001", "logical"),
                ent("EPC-001", "ready", {"implements": ["CMP-001"]}), rev_ok(902, "EPC-001", "execution")]
ACT_DRAFT = ent("ACT-001", "draft", {"parent": ["SYS-001"]})
ACT_MD = "design/01-context/actors/ACT-001-admin.md"
CTR_MD = "design/02-logical/contracts/CTR-001-example.md"
CTR_DIR = "design/02-logical/contracts/"


def act_text(updated="2026-11-30", title='"Admin"', extra=""):
    return (f"---\nid: ACT-001\ntype: act\ntitle: {title}\naltitude: context\nstatus: draft\nowner: \"@team\"\n"
            f"updated: {updated}\n{extra}links:\n  parent: [SYS-001]\n---\n\n# Admin\n")


def ctr(spec):
    return ent("CTR-001", "draft", {"parent": ["SYS-001"]}, spec=spec)


def loose_spec_schema():
    """The real schema with the CTR.spec pattern opened up, to reach validate.py's own spec checks."""
    s = json.loads(json.dumps(SCHEMA))
    s["$defs"]["entity"]["CTR"]["properties"]["spec"]["pattern"] = ".*"
    return s


def with_rule(name, value):
    s = json.loads(json.dumps(SCHEMA))
    s["x-hub"]["graph_rules"][name] = value
    return s


def symlink_out(tmp):
    (tmp / "outside.openapi.yaml").write_text("openapi: 3.1.0\n")
    os.symlink(tmp / "outside.openapi.yaml", tmp / CTR_DIR / "CTR-001-example.openapi.yaml")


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
        p.write_bytes(content.encode())


CASES = [
    # (name, files, expected error substrings, expected warning substrings[, options])
    # options: {"schema": <override>, "post": <fn(tmp)>}

    # --- Parsing (C2.1, C2.2, I2.3) ---
    ("minimal valid hub", BASE + [ACT_DRAFT], [], []),
    ("unquoted YAML date is accepted", BASE + [raw(ACT_MD, act_text())], [], []),
    ("CRLF frontmatter is accepted", BASE + [raw(ACT_MD, act_text().replace("\n", "\r\n"))], [], []),
    ("delimiter with trailing spaces is accepted", BASE + [raw(ACT_MD, act_text().replace("---\n", "--- \t\n"))], [], []),
    ("missing frontmatter", BASE + [raw(ACT_MD, "# No frontmatter\n")], ["Missing opening '---'"], []),
    ("missing closing delimiter", BASE + [raw(ACT_MD, act_text().replace("\n---\n", "\n"))],
        ["Missing closing '---'"], []),
    ("duplicate top-level YAML key", BASE + [raw(ACT_MD, act_text(extra="status: approved\n"))],
        ["found duplicate key 'status'"], []),
    ("duplicate nested YAML key", BASE + [raw(ACT_MD, act_text().replace("  parent: [SYS-001]\n",
        "  parent: [SYS-001]\n  parent: [SYS-001]\n"))], ["found duplicate key 'parent'"], []),
    ("impossible calendar date (unquoted)", BASE + [raw(ACT_MD, act_text(updated="2026-02-31"))],
        ["[updated]: '2026-02-31' is not a real calendar date"], []),
    ("impossible calendar date (quoted)", BASE + [raw(ACT_MD, act_text(updated='"9999-99-99"'))],
        ["[updated]: '9999-99-99' is not a real calendar date"], []),
    ("impossible calendar date (unquoted 9999-99-99)", BASE + [raw(ACT_MD, act_text(updated="9999-99-99"))],
        ["[updated]: '9999-99-99' is not a real calendar date"], []),
    ("timestamp instead of a date", BASE + [raw(ACT_MD, act_text(updated="2026-11-30 10:00:00"))],
        ["[updated]: '2026-11-30T10:00:00' is a timestamp"], []),
    ("updated in the wrong shape", BASE + [raw(ACT_MD, act_text(updated='"2026-1-30"'))],
        ["[updated]: '2026-1-30' does not match"], []),
    ("unquoted date as title is not a string", BASE + [raw(ACT_MD, act_text(title="2026-11-30"))],
        ["[title]: datetime.date(2026, 11, 30) is not of type 'string'"], []),

    # --- Per-file schema and placement ---
    ("schema error is reported once, without follow-on broken links",
        BASE + [ent("ACT-001", "done", {"parent": ["SYS-001"]}),
                ent("FLW-001", "draft", {"parent": ["SYS-001"], "involves": ["ACT-001"]})],
        ["[status]: 'done' is not one of"], []),
    ("missing required parent", BASE + [ent("ACT-001", "draft", {})], ["[links]: 'parent' is a required property"], []),
    ("duplicate ID", BASE + [ACT_DRAFT, ent("ACT-001", "draft", {"parent": ["SYS-001"]},
        path="design/01-context/actors/ACT-001-other.md")], ["Duplicate ID 'ACT-001'"], []),
    ("file_must_match_type_path", BASE + [ent("ACT-001", "draft", {"parent": ["SYS-001"]},
        path="design/01-context/flows/ACT-001-admin.md")], ["'ACT-001' must live in design/01-context/actors/"], []),
    ("id_must_match_filename (wrong ID)", BASE + [ent("ACT-001", "draft", {"parent": ["SYS-001"]},
        path="design/01-context/actors/ACT-002-admin.md")], ["Filename must be 'ACT-001-<slug>.md'"], []),
    ("id_must_match_filename (bad slug)", BASE + [ent("ACT-001", "draft", {"parent": ["SYS-001"]},
        path="design/01-context/actors/ACT-001-Admin_User.md")], ["Filename must be 'ACT-001-<slug>.md'"], []),

    # --- CTR.spec (C2.3, I6.2) ---
    ("spec file present is fine", BASE + [ctr("CTR-001-example.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.openapi.yaml", "openapi: 3.1.0\n")], [], []),
    ("AsyncAPI JSON spec is fine", BASE + [ctr("CTR-001-example.asyncapi.json"),
        raw(CTR_DIR + "CTR-001-example.asyncapi.json", '{"asyncapi": "3.0.0"}')], [], []),
    ("spec_file_must_exist", BASE + [ctr("CTR-001-example.openapi.yaml")],
        ["spec file 'CTR-001-example.openapi.yaml' does not exist"], []),
    ("spec path traversal is a schema error", BASE + [ctr("../../../.hub/schema.json")],
        ["[spec]: '../../../.hub/schema.json' does not match"], []),
    ("unknown field is still reported next to a bad spec", BASE + [ent("CTR-001", "draft", {"parent": ["SYS-001"]},
        spec="../x.openapi.yaml", priority="high")],
        ["[spec]: '../x.openapi.yaml' does not match", "('priority', 'spec' were unexpected)"], []),
    ("spec path traversal past a loose schema", BASE + [ctr("../../../.hub/schema.json")],
        ["spec '../../../.hub/schema.json' must end with one of"], [], {"schema": loose_spec_schema()}),
    ("spec with the wrong extension past a loose schema", BASE + [ctr("CTR-001-example.yaml"),
        raw(CTR_DIR + "CTR-001-example.yaml", "openapi: 3.1.0\n")],
        ["spec 'CTR-001-example.yaml' must end with one of"], [], {"schema": loose_spec_schema()}),
    ("spec with the wrong basename", BASE + [ctr("CTR-001-other.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-other.openapi.yaml", "openapi: 3.1.0\n")],
        ["must be named 'CTR-001-example.openapi.yaml'"], []),
    ("spec symlinked out of the folder", BASE + [ctr("CTR-001-example.openapi.yaml")],
        ["must resolve to a file in this file's folder"], [], {"post": symlink_out}),
    ("spec with invalid YAML", BASE + [ctr("CTR-001-example.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.openapi.yaml", "openapi: [3.1.0\n")],
        ["spec file 'CTR-001-example.openapi.yaml' is not valid YAML"], []),
    ("spec with duplicate YAML keys", BASE + [ctr("CTR-001-example.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.openapi.yaml", "openapi: 3.1.0\nopenapi: 3.0.0\n")],
        ["is not valid YAML: found duplicate key 'openapi'"], []),
    ("spec with invalid JSON", BASE + [ctr("CTR-001-example.openapi.json"),
        raw(CTR_DIR + "CTR-001-example.openapi.json", '{"openapi": ')],
        ["spec file 'CTR-001-example.openapi.json' is not valid JSON"], []),
    ("spec with duplicate JSON keys", BASE + [ctr("CTR-001-example.openapi.json"),
        raw(CTR_DIR + "CTR-001-example.openapi.json", '{"openapi": "3.1.0", "openapi": "3.0.0"}')],
        ["is not valid JSON: duplicate key 'openapi'"], []),
    ("spec that is an empty file", BASE + [ctr("CTR-001-example.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.openapi.yaml", "")], ["must hold a non-empty YAML mapping"], []),
    ("spec that is an empty JSON object", BASE + [ctr("CTR-001-example.openapi.json"),
        raw(CTR_DIR + "CTR-001-example.openapi.json", "{}")], ["must hold a non-empty JSON mapping"], []),
    ("spec without its openapi key", BASE + [ctr("CTR-001-example.openapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.openapi.yaml", "info: {title: x}\n")], ["has no top-level 'openapi' key"], []),
    ("AsyncAPI spec with only an openapi key", BASE + [ctr("CTR-001-example.asyncapi.yaml"),
        raw(CTR_DIR + "CTR-001-example.asyncapi.yaml", "openapi: 3.1.0\n")], ["has no top-level 'asyncapi' key"], []),

    # --- Links and cycles (C3.1) ---
    ("targets_must_exist", BASE + [ACT_DRAFT, ent("FLW-001", "draft", {"parent": ["SYS-001"], "involves": ["ACT-009"]})],
        ["Broken link 'involves' -> 'ACT-009'"], []),
    ("no_self_links", BASE + [ent("CMP-001", "draft", {"parent": ["CMP-001"]})], ["'parent' links to itself"], []),
    ("no_parent_cycles", BASE + [ent("CMP-001", "draft", {"parent": ["CMP-002"]}), ent("CMP-002", "draft", {"parent": ["CMP-001"]})],
        ["CMP-001-example.md: parent chain loops back", "CMP-002-example.md: parent chain loops back"], []),
    ("no_supersedes_cycles", BASE + [ent("ACT-001", "draft", {"parent": ["SYS-001"], "supersedes": "ACT-002"}),
        ent("ACT-002", "draft", {"parent": ["SYS-001"], "supersedes": "ACT-001"})],
        ["ACT-001-example.md: supersedes chain loops back", "ACT-002-example.md: supersedes chain loops back"], []),
    ("no_informed_by_cycles", BASE + [ent("SPK-001", "open", {"informed_by": ["RFC-001"]}),
        ent("RFC-001", "open", {"informed_by": ["SPK-001"]}), ent("ADR-001", "open", {"informed_by": ["SPK-001"]})],
        ["SPK-001-example.md: informed_by chain loops back", "RFC-001-example.md: informed_by chain loops back"], []),
    ("informed_by fan-in without a loop is fine", BASE + [ent("SPK-001", "open"),
        ent("RFC-001", "open", {"informed_by": ["SPK-001"]}), ent("ADR-001", "open", {"informed_by": ["SPK-001", "RFC-001"]})],
        [], []),
    ("no_self_expose_consume", BASE + [ent("CTR-001", "draft", {"parent": ["SYS-001"]}),
        ent("CMP-001", "draft", {"parent": ["SYS-001"], "exposes": ["CTR-001"], "consumes": ["CTR-001"]})],
        ["Both exposes and consumes 'CTR-001'"], []),

    # --- Supersession (C4.1) ---
    ("superseded_status_requires_inbound", BASE + [ent("ACT-001", "superseded", {"parent": ["SYS-001"]})],
        ["Status is 'superseded' but no entity lists 'supersedes: ACT-001'"], []),
    ("deprecated needs no successor", BASE + [ent("ACT-001", "deprecated", {"parent": ["SYS-001"]})], [], []),
    ("superseded with successor is fine", BASE + [ent("ACT-001", "superseded", {"parent": ["SYS-001"]}),
        ent("ACT-002", "draft", {"parent": ["SYS-001"], "supersedes": "ACT-001"})], [], []),
    ("max_inbound supersedes", BASE + [ent("ACT-001", "superseded", {"parent": ["SYS-001"]}),
        ent("ACT-002", "draft", {"parent": ["SYS-001"], "supersedes": "ACT-001"}),
        ent("ACT-003", "draft", {"parent": ["SYS-001"], "supersedes": "ACT-001"})],
        ["At most 1 entity may use 'supersedes: ACT-001'"], []),
    ("supersedes_target_must_be_retired", BASE + [ent("ADR-001", "accepted"), ent("ADR-002", "accepted", {"supersedes": "ADR-001"})],
        ["Is 'accepted' and supersedes 'ADR-001', which is still 'accepted'"], []),
    ("live successor of a deprecated entity is fine", BASE + [ent("ADR-001", "deprecated"),
        ent("ADR-002", "accepted", {"supersedes": "ADR-001"})], [], []),
    ("draft successor need not retire its target yet", BASE + [ent("ADR-001", "accepted"),
        ent("ADR-002", "open", {"supersedes": "ADR-001"})], [], []),
    ("superseded_successor_must_not_be_rejected", BASE + [ent("ADR-001", "superseded"),
        ent("ADR-002", "rejected", {"supersedes": "ADR-001"})],
        ["Is 'superseded' but its successor 'ADR-002' is 'rejected'"], []),

    # --- Questions (C4.4) ---
    ("resolved_question_requires_inbound", BASE + [ACT_DRAFT, ent("QST-001", "resolved", {"affects": ["ACT-001"]})],
        ["Question is 'resolved' but no ADR/SPK/RFC links via 'answers: [QST-001]'"], []),
    ("resolved question answered only by an open ADR", BASE + [ACT_DRAFT,
        ent("QST-001", "resolved", {"affects": ["ACT-001"]}), ent("ADR-001", "open", {"answers": ["QST-001"]})],
        ["none of its answers (ADR-001) is accepted or resolved"], []),
    ("resolved question answered only by a rejected RFC", BASE + [ACT_DRAFT,
        ent("QST-001", "resolved", {"affects": ["ACT-001"]}), ent("RFC-001", "rejected", {"answers": ["QST-001"]})],
        ["none of its answers (RFC-001) is accepted or resolved"], []),
    ("resolved question with an accepted answer is fine", BASE + [ACT_DRAFT,
        ent("QST-001", "resolved", {"affects": ["ACT-001"]}), ent("ADR-001", "accepted", {"answers": ["QST-001"]})], [], []),

    # --- Reviews (C5.2, I1.1, I5.2) ---
    ("blocking_reviews", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "open", {"affects": ["CMP-001"]}, verdict="changes_requested")],
        ["Cannot be 'approved' while review 'REV-001' is open with verdict 'changes_requested'"], [norev("CMP-001")]),
    ("blocking review keeps an ADR from accepted", BASE + [ent("ADR-001", "accepted"),
        ent("REV-001", "open", {"affects": ["ADR-001"]}, verdict="blocked")],
        ["Cannot be 'accepted' while review 'REV-001' is open with verdict 'blocked'"], []),
    ("blocking review keeps an NFR from active", BASE + [ent("NFR-001", "active"),
        ent("REV-001", "open", {"affects": ["NFR-001"]}, verdict="changes_requested", altitude="foundation")],
        ["Cannot be 'active' while review 'REV-001' is open"], []),
    ("blocking review keeps a story from done", SLICE + [
        ent("STR-001", "done", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
        ent("REV-001", "open", {"affects": ["STR-001"]}, verdict="blocked", altitude="execution")],
        ["Cannot be 'done' while review 'REV-001' is open"], []),
    ("open review with approved verdict does not block", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "open", {"affects": ["CMP-001"]}, verdict="approved")], [], [norev("CMP-001")]),
    ("resolved blocking review does not block", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        ent("REV-001", "resolved", {"affects": ["CMP-001"]}, verdict="blocked")], [], [norev("CMP-001")]),
    ("approved_requires_review is satisfied by a resolved approving review", BASE + [
        ent("CMP-001", "approved", {"parent": ["SYS-001"]}), rev_ok(1, "CMP-001", "logical")], [], []),
    ("approved_requires_review can be an error", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]})],
        [norev("CMP-001")], [], {"schema": with_rule("approved_requires_review",
                                                      dict(RULES["approved_requires_review"], severity="error"))}),
    ("review_altitude_matches_target", BASE + [ent("CMP-001", "draft", {"parent": ["SYS-001"]}),
        ent("REV-001", "open", {"affects": ["CMP-001"]}, verdict="approved", altitude="context")],
        [], ["Review altitude 'context' does not match 'CMP-001' altitude 'logical'"]),

    # --- Open governance and owners (I5.1, I2.1) ---
    ("open_governance_on_live_target", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        rev_ok(1, "CMP-001", "logical"), ent("QST-001", "open", {"affects": ["CMP-001"]}),
        ent("ASM-001", "open", {"affects": ["CMP-001"]})],
        [], ["'open' QST affects 'CMP-001', which is already 'approved'",
             "'open' ASM affects 'CMP-001', which is already 'approved'"]),
    ("open_governance_on_live_target covers accepted ADR", BASE + [
        ent("ADR-001", "accepted"), ent("QST-001", "open", {"affects": ["ADR-001"]})],
        [], ["'open' QST affects 'ADR-001', which is already 'accepted'"]),
    ("open question on a draft target is fine", BASE + [ACT_DRAFT, ent("QST-001", "open", {"affects": ["ACT-001"]})], [], []),
    ("disallow_placeholder_owner", BASE + [
        ent("ACT-001", "approved", {"parent": ["SYS-001"]}, owner="@handle"), rev_ok(1, "ACT-001", "context")],
        ["'approved' entity still has placeholder owner '@handle'"], []),
    ("placeholder owner on a draft is fine", BASE + [ent("ACT-001", "draft", {"parent": ["SYS-001"]}, owner="@handle")], [], []),
    ("disallow_placeholder_owner can be a warning", BASE + [ent("ADR-001", "accepted", owner="@handle")],
        [], ["'accepted' entity still has placeholder owner '@handle'"],
        {"schema": with_rule("disallow_placeholder_owner", dict(RULES["disallow_placeholder_owner"], severity="warning"))}),

    # --- Blockers (C4.3) ---
    ("unresolved_blockers", SLICE + [ent("QST-001", "open", {"affects": ["STR-001"]}),
        ent("STR-001", "in_progress", {"parent": ["EPC-001"], "implements": ["CMP-001"], "blocked_by": ["QST-001"]})],
        ["Cannot be 'in_progress' while blocker 'QST-001' is 'open'"],
        ["'open' QST affects 'STR-001', which is already 'in_progress'"]),
    ("unresolved blocker on a done story", SLICE + [ent("QST-001", "open", {"affects": ["STR-001"]}),
        ent("STR-001", "done", {"parent": ["EPC-001"], "implements": ["CMP-001"], "blocked_by": ["QST-001"]})],
        ["Cannot be 'done' while blocker 'QST-001' is 'open'"], []),
    ("unresolved blocker on an accepted ADR", BASE + [ent("SPK-001", "open"), ent("ADR-001", "accepted", {"blocked_by": ["SPK-001"]})],
        ["Cannot be 'accepted' while blocker 'SPK-001' is 'open'"], []),
    ("resolved blocker keeps link as history", SLICE + [ent("QST-001", "resolved", {"affects": ["STR-001"]}),
        ent("ADR-001", "accepted", {"answers": ["QST-001"]}),
        ent("STR-001", "ready", {"parent": ["EPC-001"], "implements": ["CMP-001"], "blocked_by": ["QST-001"]})],
        [], [norev("STR-001")]),
    ("retired blocker (deprecated/rejected/superseded) does not block forever", SLICE + [
        ent("QST-001", "deprecated", {"affects": ["STR-001"]}),
        ent("SPK-001", "rejected"),
        ent("STR-001", "ready", {"parent": ["EPC-001"], "implements": ["CMP-001"], "blocked_by": ["QST-001", "SPK-001"]}),
        rev_ok(903, "STR-001", "execution")],
        [], ["'blocked_by' links to deprecated 'QST-001'", "'blocked_by' links to rejected 'SPK-001'"]),

    # --- Inactive targets (C4.2) ---
    ("no_dependency_on_inactive", BASE + [ent("CMP-001", "superseded", {"parent": ["SYS-001"]}),
        ent("CMP-002", "draft", {"parent": ["SYS-001"], "supersedes": "CMP-001"}),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]})],
        ["'ready' entity links via 'implements' to superseded 'CMP-001'"], [norev("EPC-001")]),
    ("no_dependency_on_inactive covers in_progress", BASE + [ent("CMP-001", "deprecated", {"parent": ["SYS-001"]}),
        ent("EPC-001", "in_progress", {"implements": ["CMP-001"]})],
        ["'in_progress' entity links via 'implements' to deprecated 'CMP-001'"], []),
    ("done work may keep a link to a retired target (warning)", BASE + [ent("CMP-001", "deprecated", {"parent": ["SYS-001"]}),
        ent("EPC-001", "done", {"implements": ["CMP-001"]})], [], ["'implements' links to deprecated 'CMP-001'"]),
    ("warn_on_link_to_inactive (draft source is a warning)", BASE + [ent("CMP-001", "superseded", {"parent": ["SYS-001"]}),
        ent("CMP-002", "draft", {"parent": ["SYS-001"], "supersedes": "CMP-001"}), ent("EPC-001", "draft", {"implements": ["CMP-001"]})],
        [], ["'implements' links to superseded 'CMP-001'"]),
    ("warning covers rejected governance", BASE + [ent("RFC-001", "rejected"),
        ent("ACT-001", "draft", {"parent": ["SYS-001"], "informed_by": ["RFC-001"]})],
        [], ["'informed_by' links to rejected 'RFC-001'"]),

    # --- Top-down approval (C1.1) ---
    ("upstream_must_be_live (parent still draft)", [ent("SYS-001", "draft"), ent("CMP-001", "approved", {"parent": ["SYS-001"]})],
        ["Cannot be 'approved' while its parent 'SYS-001' is 'draft'"], [norev("CMP-001")]),
    ("upstream_must_be_live (implements still in review)", BASE + [ent("CMP-001", "in_review", {"parent": ["SYS-001"]}),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]})],
        ["Cannot be 'ready' while its implements 'CMP-001' is 'in_review'"], [norev("EPC-001")]),
    ("upstream_must_be_live (story under draft epic)", BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]}),
        rev_ok(1, "CMP-001", "logical"), ent("EPC-001", "draft", {"implements": ["CMP-001"]}),
        ent("STR-001", "in_progress", {"parent": ["EPC-001"], "implements": ["CMP-001"]})],
        ["Cannot be 'in_progress' while its parent 'EPC-001' is 'draft'"], []),
    ("upstream_must_be_live (governed by an open ADR)", BASE + [ent("ADR-001", "open"),
        ent("CMP-001", "approved", {"parent": ["SYS-001"], "governed_by": ["ADR-001"]}), rev_ok(1, "CMP-001", "logical")],
        ["Cannot be 'approved' while its governed_by 'ADR-001' is 'open'"], []),
    ("upstream_must_be_live (consumes a draft contract)", BASE + [ent("CTR-001", "draft", {"parent": ["SYS-001"]}),
        ent("CMP-001", "approved", {"parent": ["SYS-001"], "consumes": ["CTR-001"]}), rev_ok(1, "CMP-001", "logical")],
        ["Cannot be 'approved' while its consumes 'CTR-001' is 'draft'"], []),
    ("upstream_must_be_live (verified by a blocked VER)", SLICE[:4] + [ent("SPK-001", "open"),
        ent("EPC-001", "ready", {"implements": ["CMP-001"], "verified_by": ["VER-001"]}), rev_ok(902, "EPC-001", "execution"),
        ent("VER-001", "blocked", {"parent": ["EPC-001"], "blocked_by": ["SPK-001"]})],
        ["Cannot be 'ready' while its verified_by 'VER-001' is 'blocked'"], []),
    ("upstream_must_be_live (active NFR governed by open ADR)", BASE + [ent("ADR-001", "open"),
        ent("NFR-001", "active", {"governed_by": ["ADR-001"]})],
        ["Cannot be 'active' while its governed_by 'ADR-001' is 'open'"], []),
    ("draft entity may sit under a draft parent", [ent("SYS-001", "draft"), ent("CMP-001", "draft", {"parent": ["SYS-001"]})],
        [], []),
    ("ready epic implementing an approved component is fine", SLICE, [], []),

    # --- Epic completion (I4.3) ---
    ("epic_done_requires_children_done", SLICE[:4] + [
        ent("EPC-001", "done", {"implements": ["CMP-001"]}),
        ent("STR-001", "ready", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
        ent("STR-002", "superseded", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
        ent("STR-003", "done", {"parent": ["EPC-001"], "implements": ["CMP-001"], "supersedes": "STR-002"}),
        ent("VER-001", "draft", {"parent": ["EPC-001"]})],
        ["Cannot be 'done' while child story 'STR-001' is 'ready'", "Cannot be 'done' while child verification 'VER-001' is 'draft'"],
        [norev("STR-001")]),
    ("done epic with finished children is fine", SLICE[:4] + [
        ent("EPC-001", "done", {"implements": ["CMP-001"]}),
        ent("STR-001", "done", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
        ent("STR-002", "deprecated", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
        ent("VER-001", "done", {"parent": ["EPC-001"]})], [], []),

    # --- Rule bookkeeping (I6.1) ---
    ("unknown graph rule is an error", BASE, ["graph rule 'made_up_rule' is not implemented"], [],
        {"schema": with_rule("made_up_rule", True)}),
    ("disabled graph rule is a warning", BASE, [], ["graph rule 'no_self_links' is disabled"],
        {"schema": with_rule("no_self_links", False)}),
]


def matches(got, want):
    """True if got and want are the same size and each want substring matches a different message."""
    if len(got) != len(want):
        return False

    def assign(i, used):
        if i == len(want):
            return True
        for j, g in enumerate(got):
            if j not in used and want[i] in g and assign(i + 1, used | {j}):
                return True
        return False
    return assign(0, frozenset())


def run_case(tmp, name, files, want_errors, want_warnings, opts=None):
    opts = opts or {}
    build(tmp, files)
    if "schema" in opts:
        (tmp / ".hub" / "schema.json").write_text(json.dumps(opts["schema"]))
    if "post" in opts:
        opts["post"](tmp)
    errors, warnings, _ = validate(tmp)
    problems = []
    for got, want, kind in ((errors, want_errors, "error"), (warnings, want_warnings, "warning")):
        if not matches(got, want):
            problems.append(f"{kind}s do not match one-to-one; expected {len(want)}, got {len(got)}:")
            problems += [f"  want: {w}" for w in want] + [f"  got:  {g}" for g in got]
    print(f"{'FAIL' if problems else 'PASS'}  {name}")
    for p in problems:
        print(f"      {p}")
    return not problems


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"      {detail}")
    return ok


def main():
    passed = total = 0
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "hub"
        for name, files, errs, warns, *opts in CASES:
            total += 1
            passed += run_case(tmp, name, files, errs, warns, *opts)

        # The matcher itself: a duplicate or extra message must fail.
        total += 1
        passed += check("matcher rejects duplicates and extras",
                        matches(["a x", "b"], ["a", "b"]) and not matches(["a", "a"], ["a"])
                        and not matches(["a"], ["a", "a"]) and not matches(["ab"], ["a", "b"]))

        # Every rule in x-hub.graph_rules must be implemented and switched on.
        total += 1
        rules = set(RULES)
        passed += check("graph_rules in schema match IMPLEMENTED_RULES", rules == IMPLEMENTED_RULES,
                        f"only in schema: {sorted(rules - IMPLEMENTED_RULES)}; "
                        f"only in validate.py: {sorted(IMPLEMENTED_RULES - rules)}")
        total += 1
        passed += check("every graph rule is enabled", all(RULES.values()),
                        f"disabled: {sorted(k for k, v in RULES.items() if not v)}")

        # validate.py CLI exit codes, normal and --strict.
        cli = [sys.executable, str(ROOT / "scripts" / "validate.py"), "--root", str(tmp)]
        build(tmp, BASE + [ACT_DRAFT])
        clean, clean_strict = subprocess.run(cli, check=False, capture_output=True, text=True), \
            subprocess.run(cli + ["--strict"], check=False, capture_output=True, text=True)
        build(tmp, BASE + [ent("CMP-001", "approved", {"parent": ["SYS-001"]})])
        warned, warned_strict = subprocess.run(cli, check=False, capture_output=True, text=True), \
            subprocess.run(cli + ["--strict"], check=False, capture_output=True, text=True)
        build(tmp, BASE + [ent("ACT-001", "draft", {})])
        broken = subprocess.run(cli, check=False, capture_output=True, text=True)
        for name, ok, proc in [
            ("CLI: clean hub exits 0", clean.returncode == 0, clean),
            ("CLI: counts enabled rules", f"schema + {len(RULES)} cross-file rules, 0 warning(s)" in clean.stdout, clean),
            ("CLI: clean hub exits 0 with --strict", clean_strict.returncode == 0, clean_strict),
            ("CLI: warnings alone exit 0", warned.returncode == 0 and "warning:" in warned.stderr, warned),
            ("CLI: warnings exit 1 with --strict", warned_strict.returncode == 1 and "--strict" in warned_strict.stderr,
             warned_strict),
            ("CLI: errors exit 1", broken.returncode == 1 and "Validation failed with 1 error(s)" in broken.stderr, broken),
        ]:
            total += 1
            passed += check(name, ok, (proc.stdout + proc.stderr).strip())

        # --schema PATH: validate a hub that has no local .hub/schema.json.
        build(tmp, BASE + [ACT_DRAFT])
        (tmp / ".hub" / "schema.json").unlink()
        ext_schema = ROOT / ".hub" / "schema.json"
        api_errs, api_warns, api_ents = validate(tmp, schema_path=ext_schema)
        total += 1
        passed += check("validate() accepts external schema_path",
                        api_errs == [] and api_warns == [] and "ACT-001" in api_ents,
                        f"errs={api_errs} warns={api_warns}")
        no_schema = subprocess.run(cli, check=False, capture_output=True, text=True)
        with_schema = subprocess.run(cli + ["--schema", str(ext_schema)], check=False, capture_output=True, text=True)
        with_schema_strict = subprocess.run(
            cli + ["--schema", str(ext_schema), "--strict"], check=False, capture_output=True, text=True)
        bad_schema = subprocess.run(
            cli + ["--schema", str(tmp / "missing.json")], check=False, capture_output=True, text=True)
        dir_schema = subprocess.run(
            cli + ["--schema", str(tmp / ".hub")], check=False, capture_output=True, text=True)
        malformed_path = tmp / "malformed-schema.json"
        malformed_path.write_text("{not valid json", encoding="utf-8")
        malformed_schema = subprocess.run(
            cli + ["--schema", str(malformed_path)], check=False, capture_output=True, text=True)
        custom_disabled = Path(d) / "custom-disabled.json"
        custom_disabled.write_text(json.dumps(with_rule("no_self_links", False)), encoding="utf-8")
        disabled_diag = subprocess.run(
            cli + ["--schema", str(custom_disabled)], check=False, capture_output=True, text=True)
        for name, ok, proc in [
            ("CLI: missing default schema exits 1",
             no_schema.returncode == 1 and "Schema not found" in no_schema.stderr, no_schema),
            ("CLI: --schema validates hub without local schema",
             with_schema.returncode == 0 and f"schema + {len(RULES)} cross-file rules" in with_schema.stdout,
             with_schema),
            ("CLI: --schema works with --strict", with_schema_strict.returncode == 0, with_schema_strict),
            ("CLI: missing --schema path exits 1",
             bad_schema.returncode == 1 and "Schema not found" in bad_schema.stderr, bad_schema),
            ("CLI: directory --schema exits 1 cleanly",
             dir_schema.returncode == 1 and "ERROR: Schema not found" in dir_schema.stderr
             and "Traceback" not in dir_schema.stderr, dir_schema),
            ("CLI: malformed --schema JSON exits 1 cleanly",
             malformed_schema.returncode == 1 and "ERROR: Could not load schema" in malformed_schema.stderr
             and "Traceback" not in malformed_schema.stderr, malformed_schema),
            ("CLI: custom --schema path appears in rule diagnostics",
             disabled_diag.returncode == 0 and f"{custom_disabled}: graph rule 'no_self_links' is disabled."
             in disabled_diag.stderr, disabled_diag),
        ]:
            total += 1
            passed += check(name, ok, (proc.stdout + proc.stderr).strip())

        # build_index.py: reverse links, then --check before and after a change.
        total += 1
        cmp = ent("CMP-001", "draft", {"parent": ["SYS-001"]})
        build(tmp, [SYS, cmp, ent("EPC-001", "ready", {"implements": ["CMP-001"]}),
                    ent("STR-001", "ready", {"parent": ["EPC-001"], "implements": ["CMP-001"]}),
                    ent("REV-001", "open", {"affects": ["EPC-001"]}, verdict="approved")])
        script = [sys.executable, str(ROOT / "scripts" / "build_index.py"), "--root", str(tmp)]
        gen = subprocess.run(script, check=False, capture_output=True, text=True)
        fresh = subprocess.run(script + ["--check"], check=False, capture_output=True, text=True)
        graph = json.loads((tmp / ".hub" / "graph.json").read_text()) if gen.returncode == 0 else {}
        epic = graph.get("entities", {}).get("EPC-001", {})
        index = (tmp / "INDEX.md").read_text() if gen.returncode == 0 else ""
        build(tmp, [SYS, cmp, ent("EPC-001", "ready", {"implements": ["CMP-001"]})])
        (tmp / ".hub" / "graph.json").write_text(json.dumps(graph))
        stale = subprocess.run(script + ["--check"], check=False, capture_output=True, text=True)
        checks = {
            "generates": gen.returncode == 0,
            "reverse links": epic.get("reverse_links") == {"affected_by": ["REV-001"], "children": ["STR-001"]},
            "INDEX.md lists entities": "[STR-001](design/03-execution/stories/STR-001-example.md)" in index,
            "--check passes when fresh": fresh.returncode == 0,
            "--check fails when stale": stale.returncode == 1,
        }
        bad = [k for k, v in checks.items() if not v]
        passed += check("build_index.py", not bad, "failed: " + ", ".join(bad) + (" " + gen.stderr.strip() if gen.returncode else ""))

    print(f"\n{passed}/{total} as expected")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
