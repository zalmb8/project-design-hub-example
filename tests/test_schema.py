#!/usr/bin/env python3
"""Check .hub/schema.json against valid and invalid frontmatter samples, and gen_schema.py --check.

Every case starts from a baseline entity of its type that is known to be valid and changes one
thing, so an invalid case can only fail for the reason it names. For invalid cases the error
must also mention the expected field (its JSON path or message), so a case cannot pass by
failing somewhere else.

Needs the jsonschema package. Run: python3 tests/test_schema.py [path/to/schema.json]
Exits 1 if any case does not give the expected result.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
path = sys.argv[1] if len(sys.argv) > 1 else ROOT / ".hub" / "schema.json"
s = json.loads(Path(path).read_text(encoding="utf-8")); Draft202012Validator.check_schema(s); v = Draft202012Validator(s)

ALT = {"NFR": "foundation", "SYS": "context", "ACT": "context", "EXT": "context", "FLW": "context",
       "CMP": "logical", "CTR": "logical", "DOM": "logical", "EPC": "execution", "STR": "execution",
       "VER": "execution"}
STATUS = {"NFR": "active", "SYS": "approved", "EPC": "ready", "STR": "ready", "VER": "ready",
          "QST": "open", "SPK": "open", "RFC": "open", "ADR": "accepted", "ASM": "open", "REV": "open"}
BASE_LINKS = {"ACT": {"parent": ["SYS-001"]}, "EXT": {"parent": ["SYS-001"]}, "FLW": {"parent": ["SYS-001"]},
              "CMP": {"parent": ["SYS-001"]}, "CTR": {"parent": ["SYS-001"]}, "DOM": {"parent": ["CMP-001"]},
              "EPC": {"implements": ["CMP-001"]}, "STR": {"parent": ["EPC-001"], "implements": ["CMP-001"]},
              "VER": {"parent": ["EPC-001"]}, "QST": {"affects": ["CMP-001"]}, "ASM": {"affects": ["CMP-001"]},
              "REV": {"affects": ["CMP-001"]}}
DROP = object()


def e(eid, links=None, **kw):
    """A valid baseline for eid's type, then: links merged into links (DROP removes a key; links=DROP
    leaves a bare `links:`, i.e. null), then kw over the top (DROP removes a field)."""
    p = eid.split("-")[0]
    d = {"id": eid, "type": p.lower(), "title": "T", "altitude": ALT.get(p, "logical"),
         "status": STATUS.get(p, "approved"), "owner": "@zach", "updated": "2026-11-30"}
    if p in BASE_LINKS:
        d["links"] = dict(BASE_LINKS[p])
    if p == "REV":
        d["verdict"] = "changes_requested"
    if links is DROP:
        d["links"] = None
    elif links is not None:
        d.setdefault("links", {})
        for k, val in links.items():
            if val is DROP:
                d["links"].pop(k, None)
            else:
                d["links"][k] = val
    for k, val in kw.items():
        if val is DROP:
            d.pop(k, None)
        else:
            d[k] = val
    return d


# (want valid?, name, doc, for invalid: text that must appear in some error's path or message)
cases = [(True, f"baseline {p}", e(f"{p}-001" if p != "SYS" else "SYS-001"), None) for p in
         ["NFR", "SYS", "ACT", "EXT", "FLW", "CMP", "CTR", "DOM", "EPC", "STR", "VER",
          "QST", "SPK", "RFC", "ADR", "ASM", "REV"]]
cases += [
 # Required links (Decision 1, C1.1, C2.4)
 *[(False, f"{p} without parent", e(f"{p}-002", {"parent": DROP}), "parent")
   for p in ["ACT", "EXT", "FLW", "CMP", "CTR", "DOM", "STR", "VER"]],
 *[(False, f"{p} with null links (needs parent)", e(f"{p}-002", links=DROP), "links")
   for p in ["ACT", "CMP", "STR"]],
 *[(False, f"{p} without implements", e(f"{p}-002", {"implements": DROP}), "implements") for p in ["EPC", "STR"]],
 *[(False, f"{p} without affects", e(f"{p}-002", {"affects": DROP}), "affects") for p in ["REV", "QST", "ASM"]],
 *[(False, f"{p} with null links (needs affects)", e(f"{p}-002", links=DROP), "links") for p in ["REV", "QST", "ASM"]],
 (True,  "null links on an NFR", e("NFR-002", links=DROP), None),
 (True,  "null links on an ADR", e("ADR-002", links=DROP), None),
 (True,  "null links on the system context", e("SYS-001", links=DROP), None),
 (False, "story with two parents", e("STR-003", {"parent": ["EPC-001", "EPC-002"]}), "parent"),
 (False, "story parent is a component", e("STR-004", {"parent": ["CMP-001"]}), "parent"),
 (False, "story uses affects", e("STR-005", {"affects": ["CMP-001"]}), "affects"),
 (False, "empty list left in", e("STR-006", {"governed_by": []}), "governed_by"),
 (False, "type does not match id", e("STR-007", type="epc"), "type"),
 (False, "altitude does not match type", e("CMP-001", altitude="context"), "altitude"),
 (False, "verification under story", e("VER-002", {"parent": ["STR-001"]}), "parent"),
 (True,  "domain model under system", e("DOM-002", {"parent": ["SYS-001"]}), None),
 # Link directions (C1.2)
 (True,  "component consumes a contract and an external", e("CMP-002", {"consumes": ["CTR-002", "EXT-001"], "exposes": ["CTR-001"]}), None),
 (False, "flow consumes a contract", e("FLW-002", {"consumes": ["CTR-001"]}), "consumes"),
 (True,  "flow consumes an external", e("FLW-003", {"consumes": ["EXT-001"], "involves": ["ACT-001"]}), None),
 (False, "external exposes a contract", e("EXT-002", {"exposes": ["CTR-001"]}), "exposes"),
 (True,  "contract under an external", e("CTR-002", {"parent": ["EXT-001"]}), None),
 (False, "contract under component", e("CTR-003", {"parent": ["CMP-001"]}), "parent"),
 (False, "flow involves a component", e("FLW-004", {"involves": ["CMP-001"]}), "involves"),
 (False, "only flows use involves", e("CMP-004", {"involves": ["ACT-001"]}), "involves"),
 # Governance targets (C5.3, I5.2, I5.3)
 (True,  "proposal may affect a design entity", e("RFC-002", {"affects": ["CMP-001"]}), None),
 (False, "proposal cannot affect a decision", e("RFC-003", {"affects": ["ADR-001"]}), "affects"),
 (True,  "review affects a decision", e("REV-002", {"affects": ["ADR-001"]}), None),
 (True,  "review affects a proposal", e("REV-003", {"affects": ["RFC-001"]}), None),
 (True,  "question affects a decision", e("QST-002", {"affects": ["ADR-001"]}), None),
 (False, "assumption cannot affect a decision", e("ASM-002", {"affects": ["ADR-001"]}), "affects"),
 (False, "review cannot affect a question", e("REV-004", {"affects": ["QST-001"]}), "affects"),
 (True,  "review informed_by the question and ADR it spawned", e("REV-005", {"informed_by": ["QST-001", "ADR-001", "SPK-001"]}), None),
 (False, "component informed_by a question", e("CMP-005", {"informed_by": ["QST-001"]}), "informed_by"),
 (False, "ADR cannot use affects", e("ADR-004", {"affects": ["CMP-001"]}), "affects"),
 (True,  "proposal answers a question", e("RFC-001", {"answers": ["QST-001"]}), None),
 (False, "story cannot answer", e("STR-008", {"answers": ["QST-001"]}), "answers"),
 (False, "answers must target a question", e("SPK-001", {"answers": ["ADR-001"]}), "answers"),
 # supersedes (C2.4, C4.5)
 (True,  "story supersedes story", e("STR-011", {"supersedes": "STR-010"}), None),
 (False, "supersedes a different type", e("ADR-002", {"supersedes": "RFC-001"}), "supersedes"),
 (False, "null supersedes", e("ADR-002", {"supersedes": None}), "supersedes"),
 (False, "list supersedes", e("ADR-002", {"supersedes": ["ADR-001"]}), "supersedes"),
 (False, "review cannot supersede", e("REV-006", {"supersedes": "REV-001"}), "supersedes"),
 (False, "system context cannot supersede", e("SYS-001", {"supersedes": "SYS-001"}), "supersedes"),
 (False, "superseded_by no longer allowed", e("ADR-001", {"superseded_by": "ADR-002"}, status="superseded"), "superseded_by"),
 (False, "reviewed_by no longer exists", e("CMP-003", {"reviewed_by": ["REV-001"]}), "reviewed_by"),
 # Statuses (Decision 2, I4.4)
 (True,  "superseded story", e("STR-010", status="superseded"), None),
 (True,  "superseded status alone (successor checked across files)", e("ADR-001", status="superseded"), None),
 *[(True, f"{p} can be deprecated", e(f"{p}-009", status="deprecated"), None)
   for p in ["NFR", "ACT", "CMP", "STR", "ADR", "QST"]],
 (False, "review cannot be deprecated", e("REV-007", status="deprecated"), "status"),
 (False, "system context cannot be deprecated", e("SYS-001", status="deprecated"), "status"),
 (False, "system context cannot be superseded", e("SYS-001", status="superseded"), "status"),
 (False, "NFR cannot be superseded", e("NFR-002", status="superseded"), "status"),
 (True,  "NFR can be in review", e("NFR-003", status="in_review"), None),
 (True,  "story can be in review", e("STR-012", status="in_review"), None),
 (False, "question cannot be accepted", e("QST-005", status="accepted"), "status"),
 (False, "question cannot be in_review", e("QST-006", status="in_review"), "status"),
 (True,  "resolved question", e("QST-003", status="resolved"), None),
 (False, "status from wrong set", e("ACT-001", status="done"), "status"),
 (False, "blocked without blocker", e("EPC-001", status="blocked"), "blocked_by"),
 (True,  "blocked with blocker", e("EPC-001", {"blocked_by": ["QST-001"]}, status="blocked"), None),
 # Reviews
 (True,  "resolved approving review", e("REV-008", status="resolved", verdict="approved"), None),
 (False, "review without verdict", e("REV-009", verdict=DROP), "verdict"),
 (False, "review with unknown verdict", e("REV-010", verdict="lgtm"), "verdict"),
 (False, "review status outside open|resolved", e("REV-011", status="accepted"), "status"),
 (False, "verdict on a non-review", e("ADR-005", verdict="approved"), "verdict"),
 (False, "governance altitude 'governance'", e("REV-012", altitude="governance"), "altitude"),
 # Scalar fields
 (False, "owner without @", e("ACT-001", owner="zach"), "owner"),
 (True,  "team owner", e("ACT-001", owner="@acme/platform"), None),
 (False, "missing updated", e("ACT-001", updated=DROP), "updated"),
 (False, "updated in the wrong shape", e("ACT-001", updated="2026-1-30"), "updated"),
 (False, "updated as a timestamp string", e("ACT-001", updated="2026-11-30T10:00:00"), "updated"),
 (False, "empty title", e("ACT-001", title=""), "title"),
 (False, "whitespace-only title", e("ACT-001", title=" \t "), "title"),
 (False, "non-string title", e("ACT-001", title=20261130), "title"),
 (False, "second system context", e("SYS-002"), "id"),
 (False, "unknown field", e("ADR-003", priority="high"), "priority"),
 # CTR.spec (C2.3)
 (True,  "contract with an OpenAPI YAML spec", e("CTR-001", spec="CTR-001-invoice-api.openapi.yaml"), None),
 (True,  "contract with an AsyncAPI JSON spec", e("CTR-001", spec="CTR-001-events.asyncapi.json"), None),
 (True,  "contract with an .yml spec", e("CTR-001", spec="CTR-001-x.openapi.yml"), None),
 (False, "spec path traversal", e("CTR-001", spec="../../../.hub/schema.json"), "spec"),
 (False, "spec with a traversing name", e("CTR-001", spec="..openapi.yaml"), "spec"),
 (False, "spec in a subfolder", e("CTR-001", spec="specs/CTR-001-x.openapi.yaml"), "spec"),
 (False, "spec without openapi/asyncapi marker", e("CTR-001", spec="CTR-001-x.yaml"), "spec"),
 (False, "spec with another extension", e("CTR-001", spec="CTR-001-x.openapi.txt"), "spec"),
 (False, "spec on non-contract", e("CMP-002", spec="CMP-002-x.openapi.yaml"), "spec"),
 # repos (optional external repo aliases on CMP, EPC, STR, VER)
 *[(True, f"repos accepted on {p}", e(f"{p}-001", repos=["billing-api", "web-app-2"]), None)
   for p in ["CMP", "EPC", "STR", "VER"]],
 (False, "empty repos array on CMP", e("CMP-001", repos=[]), "repos"),
 (False, "empty repos array on STR", e("STR-001", repos=[]), "repos"),
 (False, "duplicate repo aliases", e("STR-001", repos=["billing-api", "billing-api"]), "repos"),
 (False, "uppercase repo alias", e("CMP-001", repos=["Billing-API"]), "repos"),
 (False, "underscore repo alias", e("EPC-001", repos=["billing_api"]), "repos"),
 (False, "leading hyphen repo alias", e("VER-001", repos=["-billing"]), "repos"),
 (False, "empty string repo alias", e("STR-001", repos=[""]), "repos"),
 (False, "scalar repos instead of list", e("CMP-001", repos="billing-api"), "repos"),
 *[(False, f"repos disallowed on {p}", e(f"{p}-001", repos=["billing-api"]), "repos")
   for p in ["NFR", "SYS", "ACT", "EXT", "FLW", "CTR", "DOM", "QST", "SPK", "RFC", "ADR", "ASM", "REV"]],
]


def mentions(err, needle):
    return needle in ".".join(str(p) for p in err.absolute_path) or needle in err.message or any(
        mentions(c, needle) for c in (err.context or []))


fails = 0
for want, name, doc, needle in cases:
    errs = list(v.iter_errors(doc)); ok = not errs
    bad = ok != want or (not want and not any(mentions(x, needle) for x in errs))
    fails += bad
    print(f"{'FAIL' if bad else 'PASS'}  {'valid  ' if want else 'invalid'}  {name}" + ("" if ok else f"  -> {errs[0].message[:75]}"))

# The rule tables the brief locks in.
X = s["x-hub"]
checks = {
    "every graph rule is switched on": all(X["graph_rules"].values()),
    "REV has no supersedes": "supersedes" not in s["$defs"]["entity"]["REV"]["properties"]["links"]["properties"],
    "supersedes is a non-null string": all(
        ent["properties"]["links"]["properties"].get("supersedes", {"type": "string"})["type"] == "string"
        for ent in s["$defs"]["entity"].values()),
    "deprecated is inactive wherever it exists": all(
        "deprecated" in X["status_sets"][k]["inactive"] for k in X["status_sets"] if "deprecated" in X["status_sets"][k]["statuses"]),
    "system and review sets are unchanged": X["status_sets"]["system"] == {"statuses": ["draft", "in_review", "approved"], "inactive": []}
        and X["status_sets"]["review"] == {"statuses": ["open", "resolved"], "inactive": []},
    "placeholder owner is an error": X["graph_rules"]["disallow_placeholder_owner"]["severity"] == "error",
    "approved_requires_review excludes NFR": "NFR" not in X["graph_rules"]["approved_requires_review"]["types"],
    "upstream_must_be_live covers active and accepted": {"active", "accepted"}.issubset(
        set(X["graph_rules"]["upstream_must_be_live"]["source_statuses"])),
    "unresolved_blockers treats retired blockers as closed": {"superseded", "deprecated", "rejected"}.issubset(
        set(X["graph_rules"]["unresolved_blockers"]["resolved_statuses"])),
    "open_governance_on_live_target covers accepted": "accepted" in X["graph_rules"]["open_governance_on_live_target"]["target_statuses"],
}
for name, ok in checks.items():
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}")

# gen_schema.py --check: passes on a fresh copy, fails on a stale one, and the repo copy is fresh.
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    (tmp / "scripts").mkdir(); (tmp / ".hub").mkdir()
    shutil.copy(ROOT / "scripts" / "gen_schema.py", tmp / "scripts" / "gen_schema.py")
    run = lambda *a: subprocess.run([sys.executable, str(tmp / "scripts" / "gen_schema.py"), *a], check=False, capture_output=True, text=True)
    missing = run("--check")
    gen = run()
    fresh = run("--check")
    (tmp / ".hub" / "schema.json").write_text((tmp / ".hub" / "schema.json").read_text().replace(f'"version": {X["version"]}', '"version": 1'))
    stale = run("--check")
    run()
    (tmp / ".hub" / "project.schema.json").write_text("{}\n")
    stale_project = run("--check")
    repo = subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_schema.py"), "--check"], check=False, capture_output=True, text=True)
    for name, ok in {
        "gen_schema.py --check fails when schemas are missing": missing.returncode == 1,
        "gen_schema.py writes schema.json and project.schema.json": gen.returncode == 0
            and (tmp / ".hub" / "project.schema.json").is_file(),
        "gen_schema.py --check passes when fresh": fresh.returncode == 0,
        "gen_schema.py --check fails when schema.json is stale": stale.returncode == 1 and "out of date" in stale.stderr,
        "gen_schema.py --check fails when project.schema.json is stale": stale_project.returncode == 1
            and "out of date" in stale_project.stderr,
        "repo .hub/schema.json and .hub/project.schema.json match gen_schema.py": repo.returncode == 0,
    }.items():
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

total = len(cases) + len(checks) + 6
print(f"\n{total-fails}/{total} as expected")
sys.exit(1 if fails else 0)
