#!/usr/bin/env python3
"""Check .hub/schema.json against valid and invalid frontmatter samples.

Needs the jsonschema package. Run: python3 tests/test_schema.py [path/to/schema.json]
Exits 1 if any case does not give the expected result.
"""
import json, sys
from pathlib import Path
from jsonschema import Draft202012Validator

path = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / ".hub" / "schema.json"
s = json.load(open(path)); Draft202012Validator.check_schema(s); v = Draft202012Validator(s)
def e(i, t, alt, st, links=None, **kw):
    d = {"id": i, "type": t, "title": "T", "altitude": alt, "status": st, "owner": "@zach", "updated": "2026-11-30"}
    if links is not None: d["links"] = links
    d.update(kw); return d
cases = [
 (True,  "valid story", e("STR-001","str","execution","ready",{"parent":["EPC-001"],"implements":["CTR-001"],"governed_by":["NFR-001","ADR-001"],"verified_by":["VER-001"]})),
 (False, "story without parent", e("STR-002","str","execution","ready",{"implements":["CMP-001"]})),
 (False, "story with no links", e("STR-002","str","execution","ready")),
 (False, "story with two parents", e("STR-003","str","execution","ready",{"parent":["EPC-001","EPC-002"]})),
 (False, "story parent is a component", e("STR-004","str","execution","ready",{"parent":["CMP-001"]})),
 (False, "story uses affects", e("STR-005","str","execution","ready",{"parent":["EPC-001"],"affects":["CMP-001"]})),
 (False, "empty list left in", e("STR-006","str","execution","ready",{"parent":["EPC-001"],"implements":[]})),
 (False, "type does not match id", e("STR-007","epc","execution","ready",{"parent":["EPC-001"]})),
 (False, "altitude does not match type", e("CMP-001","cmp","context","draft")),
 (True,  "component under system", e("CMP-001","cmp","logical","approved",{"parent":["SYS-001"],"exposes":["CTR-001"],"consumes":["EXT-001","CTR-002"]})),
 (True,  "flow involves an actor", e("FLW-001","flw","context","draft",{"parent":["SYS-001"],"involves":["ACT-001","ACT-002"],"consumes":["EXT-001"]})),
 (False, "flow involves a component", e("FLW-002","flw","context","draft",{"parent":["SYS-001"],"involves":["CMP-001"]})),
 (False, "only flows use involves", e("CMP-004","cmp","logical","draft",{"parent":["SYS-001"],"involves":["ACT-001"]})),
 (True,  "superseded story", e("STR-010","str","execution","superseded",{"parent":["EPC-001"]})),
 (True,  "story supersedes story", e("STR-011","str","execution","ready",{"parent":["EPC-001"],"supersedes":"STR-010"})),
 (False, "NFR cannot be superseded", e("NFR-002","nfr","foundation","superseded")),
 (False, "blocked without blocker", e("EPC-001","epc","execution","blocked")),
 (True,  "blocked with blocker", e("EPC-001","epc","execution","blocked",{"blocked_by":["QST-001"]})),
 (True,  "superseded status alone (successor checked across files)", e("ADR-001","adr","logical","superseded")),
 (False, "superseded_by no longer allowed", e("ADR-001","adr","logical","superseded",{"superseded_by":"ADR-002"})),
 (False, "supersedes a different type", e("ADR-002","adr","logical","accepted",{"supersedes":"RFC-001"})),
 (True,  "null supersedes allowed", e("ADR-002","adr","logical","accepted",{"supersedes":None,"answers":["QST-001"],"informed_by":["SPK-001","RFC-001"]})),
 (False, "ADR cannot use affects", e("ADR-004","adr","logical","accepted",{"affects":["CMP-001"]})),
 (True,  "resolved question", e("QST-003","qst","logical","resolved",{"affects":["CMP-001"]})),
 (True,  "superseded question", e("QST-004","qst","logical","superseded",{"supersedes":"QST-001"})),
 (False, "question cannot be accepted", e("QST-005","qst","logical","accepted")),
 (False, "question cannot be in_review", e("QST-006","qst","logical","in_review")),
 (True,  "question affects a story", e("QST-001","qst","execution","open",{"affects":["STR-001"]})),
 (True,  "assumption affects a component", e("ASM-001","asm","context","open",{"affects":["CMP-001"]})),
 (True,  "proposal answers a question", e("RFC-001","rfc","logical","in_review",{"answers":["QST-001"]})),
 (False, "story cannot answer", e("STR-008","str","execution","done",{"parent":["EPC-001"],"answers":["QST-001"]})),
 (False, "answers must target a question", e("SPK-001","spk","logical","resolved",{"answers":["ADR-001"]})),
 (True,  "governance at any altitude", e("REV-001","rev","logical","open",{"affects":["CMP-001"]},verdict="changes_requested")),
 (True,  "resolved review", e("REV-003","rev","context","resolved",{"affects":["FLW-001"]},verdict="approved")),
 (False, "review without verdict", e("REV-004","rev","logical","open",{"affects":["CMP-001"]})),
 (False, "review with unknown verdict", e("REV-005","rev","logical","open",{"affects":["CMP-001"]},verdict="lgtm")),
 (False, "review status outside open|resolved", e("REV-006","rev","logical","accepted",{"affects":["CMP-001"]},verdict="approved")),
 (False, "verdict on a non-review", e("ADR-005","adr","logical","open",verdict="approved")),
 (False, "governance altitude 'governance'", e("REV-001","rev","governance","open")),
 (False, "status from wrong set", e("ACT-001","act","context","done")),
 (False, "owner without @", e("ACT-001","act","context","draft",owner="zach")),
 (True,  "team owner", e("ACT-001","act","context","draft",owner="@acme/platform")),
 (False, "missing updated", {k:v for k,v in e("ACT-001","act","context","draft").items() if k!="updated"}),
 (False, "second system context", e("SYS-002","sys","context","draft")),
 (True,  "approved system context", e("SYS-001","sys","context","approved")),
 (False, "system context cannot be superseded", e("SYS-001","sys","context","superseded")),
 (True,  "contract with spec", e("CTR-001","ctr","logical","draft",{"parent":["SYS-001"]},spec="CTR-001-invoice-api.openapi.yaml")),
 (False, "spec on non-contract", e("CMP-002","cmp","logical","draft",spec="a.yaml")),
 (False, "unknown field", e("ADR-003","adr","logical","open",priority="high")),
 (False, "reviewed_by no longer exists", e("CMP-003","cmp","logical","draft",{"reviewed_by":["REV-001"]})),
 (True,  "domain model under component", e("DOM-001","dom","logical","draft",{"parent":["CMP-001"]})),
 (True,  "domain model under system", e("DOM-002","dom","logical","draft",{"parent":["SYS-001"]})),
 (False, "contract under component", e("CTR-002","ctr","logical","draft",{"parent":["CMP-001"]})),
 (True,  "empty links: on an actor", dict(e("ACT-002","act","context","draft"), links=None)),
 (True,  "empty links: on a question", dict(e("QST-002","qst","context","open"), links=None)),
 (False, "empty links: on a story (needs parent)", dict(e("STR-009","str","execution","draft"), links=None)),
 (False, "empty links: on a blocked epic", dict(e("EPC-002","epc","execution","blocked"), links=None)),
 (False, "verification under story", e("VER-001","ver","execution","draft",{"parent":["STR-001"]})),
]
fails = 0
for want, name, doc in cases:
    errs = list(v.iter_errors(doc)); ok = not errs; bad = ok != want; fails += bad
    print(f"{'FAIL' if bad else 'PASS'}  {'valid  ' if want else 'invalid'}  {name}" + ("" if ok else f"  -> {errs[0].message[:75]}"))
print(f"\n{len(cases)-fails}/{len(cases)} as expected")
sys.exit(1 if fails else 0)
