#!/usr/bin/env python3
"""Generate .hub/schema.json, the JSON Schema for design hub entity frontmatter.

This file is the source of truth. Edit the tables below, then run:
    python3 scripts/gen_schema.py           # rewrite .hub/schema.json
    python3 scripts/gen_schema.py --check   # exit 1 if .hub/schema.json is stale (for CI)
"""
import json, sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / ".hub" / "schema.json"

NUM = "[0-9]{3,}"
STATUS_SETS = {
  "foundation": ["draft","active","deprecated"],
  "context":    ["draft","in_review","approved","superseded"],
  "logical":    ["draft","in_review","approved","superseded"],
  "execution":  ["draft","ready","in_progress","done","blocked","superseded"],
  "governance": ["open","in_review","accepted","rejected","resolved","superseded"],
  "system":     ["draft","in_review","approved"],  # SYS-001 is revised in place, never superseded
  "review":     ["open","resolved"],
  "question":   ["open","resolved","superseded"],
}
INACTIVE = {"foundation": ["deprecated"], "context": ["superseded"], "logical": ["superseded"],
            "execution": ["superseded"], "governance": ["rejected","superseded"], "system": [], "review": [], "question": ["superseded"]}
ALTITUDES = ["foundation","context","logical","execution"]

# prefix: (type value, name, status set, altitude or None for governance, path)
TYPES = {
  "NFR": ("nfr","Non-functional requirement","foundation","foundation","design/00-foundations/guardrails"),
  "SYS": ("sys","System context","system","context","design/01-context/system-context.md"),
  "ACT": ("act","Actor","context","context","design/01-context/actors"),
  "EXT": ("ext","External dependency","context","context","design/01-context/external-dependencies"),
  "FLW": ("flw","Flow","context","context","design/01-context/flows"),
  "CMP": ("cmp","Component","logical","logical","design/02-logical/components"),
  "CTR": ("ctr","Contract","logical","logical","design/02-logical/contracts"),
  "DOM": ("dom","Domain model","logical","logical","design/02-logical/domain-models"),
  "EPC": ("epc","Epic","execution","execution","design/03-execution/epics"),
  "STR": ("str","Story","execution","execution","design/03-execution/stories"),
  "VER": ("ver","Verification","execution","execution","design/03-execution/verification"),
  "QST": ("qst","Question","question",None,"design/governance/questions"),
  "SPK": ("spk","Spike (research)","governance",None,"design/governance/research"),
  "RFC": ("rfc","Proposal","governance",None,"design/governance/proposals"),
  "ADR": ("adr","Architecture decision record","governance",None,"design/governance/decisions"),
  "ASM": ("asm","Assumption","governance",None,"design/governance/assumptions"),
  "REV": ("rev","Review","review",None,"design/governance/reviews"),
}
ALL = list(TYPES)
DESIGN = ["NFR","SYS","ACT","EXT","FLW","CMP","CTR","DOM","EPC","STR","VER"]
GOV = ["QST","SPK","RFC","ADR","ASM","REV"]

# Outbound link rules: link -> {source prefix: allowed target prefixes}
LIST_LINKS = {
  "parent": ("Upward hierarchy: the one node this entity sits under.", {
      "ACT": ["SYS"], "EXT": ["SYS"], "FLW": ["SYS"],
      "CMP": ["SYS","CMP"], "CTR": ["SYS"], "DOM": ["CMP","SYS"],
      "STR": ["EPC"], "VER": ["EPC"]}),
  "implements": ("Execution work builds or changes this logical entity.", {
      p: ["CMP","CTR","DOM"] for p in ["EPC","STR"]}),
  "consumes": ("Inbound contracts or external dependencies this entity uses.", {
      p: ["CTR","EXT"] for p in ["FLW","CMP"]}),
  "involves": ("Actors that take part in this flow.", {
      "FLW": ["ACT"]}),
  "exposes": ("Outbound contracts this entity provides.", {
      p: ["CTR"] for p in ["EXT","CMP"]}),
  "governed_by": ("Guardrails and decisions this entity must respect.", {
      p: ["NFR","ADR"] for p in DESIGN}),
  "verified_by": ("Verification specs that check this entity.", {
      p: ["VER"] for p in DESIGN if p != "VER"}),
  "blocked_by": ("Open questions or spikes that must close before this can proceed.", {
      p: ["QST","SPK"] for p in DESIGN + ["RFC","ADR"]}),
  "informed_by": ("Research, proposals and assumptions this entity draws on.", {
      p: ["SPK","RFC","ASM"] for p in ALL}),
  "answers": ("Open questions this entity closes.", {
      p: ["QST"] for p in ["ADR","SPK","RFC"]}),
  "affects": ("Design nodes a review, question or assumption targets.", {
      p: DESIGN for p in ["REV","QST","ASM"]}),
}
SCALAR_SAME_TYPE = {
  "supersedes": "The older entity of the same type that this one replaces (newer points to older).",
}
EXACTLY_ONE_PARENT = ["STR"]
REVIEW_VERDICTS = ["approved","changes_requested","blocked"]

def id_pattern(prefixes):
    return "^(" + "|".join(prefixes) + ")-" + NUM + "$"

def id_list(targets, desc):
    return {"description": desc, "type": "array", "minItems": 1, "maxItems": None, "uniqueItems": True,
            "items": {"type": "string", "pattern": id_pattern(targets)}}

defs = {"status": {k: {"enum": v} for k, v in STATUS_SETS.items()}, "entity": {}}
for p, (tval, name, sset, alt, path) in TYPES.items():
    links = {}
    for link, (desc, rules) in LIST_LINKS.items():
        if p in rules:
            s = id_list(rules[p], desc)
            if link == "parent":
                s["maxItems"] = 1
            else:
                del s["maxItems"]
            links[link] = s
    if p != "SYS":
        for link, desc in SCALAR_SAME_TYPE.items():
            links[link] = {"description": desc, "type": ["string","null"], "pattern": id_pattern([p])}
    # null = a bare "links:" whose keys are all commented out, which templates rely on.
    links_schema = {"type": ["object","null"], "properties": links, "additionalProperties": False}
    ent = {"title": name, "properties": {
        "type": {"const": tval},
        "altitude": {"const": alt} if alt else {"enum": ALTITUDES, "description": "The altitude this governance item works at."},
        "status": {"$ref": f"#/$defs/status/{sset}"},
        "links": links_schema}}
    req_links, conds = [], []
    if p in EXACTLY_ONE_PARENT:
        req_links.append("parent")
    if "blocked" in STATUS_SETS[sset]:
        conds.append({"if": {"properties": {"status": {"const": "blocked"}}, "required": ["status"]},
                      "then": {"required": ["links"], "properties": {"links": {"type": "object", "required": ["blocked_by"]}}}})
    if req_links:
        links_schema["type"] = "object"  # a null links would skip the required check
        links_schema["required"] = req_links
        ent["required"] = ["links"]
    if conds:
        ent["allOf"] = conds
    if p == "SYS":
        ent["properties"]["id"] = {"const": "SYS-001"}
    if p == "REV":
        ent["properties"]["verdict"] = {"description": "Outcome of the review. status says whether it is still open.",
                                        "enum": REVIEW_VERDICTS}
        ent["required"] = ent.get("required", []) + ["verdict"]
    if p == "CTR":
        ent["properties"]["spec"] = {"description": "Path, relative to this file, of the OpenAPI or AsyncAPI document this contract describes.",
                                     "type": "string", "pattern": "^[A-Za-z0-9._/-]+\\.(ya?ml|json)$"}
    defs["entity"][p] = ent

schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:design-hub:entity-frontmatter",
  "title": "Design hub entity frontmatter",
  "description": "Validates the YAML frontmatter of every entity file under design/. The ID prefix selects the entity rules. Links are stored one way only. Rules that need more than one file live under x-hub and are checked by the hub's graph check. Load YAML dates as strings (or serialize them to ISO strings) before validating.",
  "type": "object",
  "required": ["id","type","title","altitude","status","owner","updated"],
  "properties": {
    "id": {"type": "string", "pattern": id_pattern(ALL)},
    "type": {"enum": [t[0] for t in TYPES.values()]},
    "title": {"type": "string", "minLength": 1},
    "altitude": {"enum": ALTITUDES},
    "status": {"type": "string"},
    "owner": {"type": "string", "pattern": "^@[A-Za-z0-9][A-Za-z0-9-]*(/[A-Za-z0-9._-]+)?$"},
    "updated": {"type": "string", "format": "date", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
    "links": {"type": ["object","null"]},
  },
  "allOf": [{"if": {"properties": {"id": {"pattern": f"^{p}-"}}, "required": ["id"]},
             "then": {"$ref": f"#/$defs/entity/{p}"}} for p in TYPES],
  "unevaluatedProperties": False,
  "$defs": defs,
  "x-hub": {
    "version": 10,
    "id": {"format": "{prefix}-{number}", "number_width": 3,
           "allocation": "next unused number per prefix; numbers are never reused, even after deletion"},
    "filename": {"pattern": "{id}-{slug}.md", "slug_pattern": "^[a-z0-9]+(-[a-z0-9]+)*$"},
    "status_sets": {k: {"statuses": v, "inactive": INACTIVE[k]} for k, v in STATUS_SETS.items()},
    "types": {p: dict({"type": t, "name": n, "status_set": s, "altitude": a or "any"},
                      **({"file": path, "singleton": True} if path.endswith(".md") else {"path": path}))
              for p, (t, n, s, a, path) in TYPES.items()},
    "exempt_files": ["design/00-foundations/glossary.md", "design/01-context/conceptual-domain.md"],
    "contract_specs": {
      "rule": "An OpenAPI or AsyncAPI document sits beside its CTR markdown file with the same basename, e.g. CTR-001-invoice-api.md and CTR-001-invoice-api.openapi.yaml. The .md file carries the frontmatter and names the document in spec.",
      "extensions": [".openapi.yaml",".openapi.yml",".openapi.json",".asyncapi.yaml",".asyncapi.yml",".asyncapi.json"]},
    "links": {
      "storage": "one-way only; reverse edges are derived by tooling, never written by hand",
      "rules": {**{l: rules for l, (d, rules) in LIST_LINKS.items()},
                **{l: "same type as source" for l in SCALAR_SAME_TYPE}}},
    # Every key here is implemented by scripts/validate.py, which fails on any key it does not know.
    "graph_rules": {
      "targets_must_exist": True,
      "no_self_links": True,
      "no_parent_cycles": True,
      "superseded_status_requires_inbound": "supersedes",
      "resolved_question_requires_inbound": "answers",
      "max_inbound": {"supersedes": 1},
      "blocking_reviews": {
        "description": "An open review with a blocking verdict keeps each affects target from being approved or ready.",
        "review_statuses": ["open"], "verdicts": ["changes_requested","blocked"], "target_statuses": ["approved","ready"]},
      "unresolved_blockers": {
        "description": "An entity cannot be approved, ready or in progress while any blocked_by target is still unresolved.",
        "source_statuses": ["approved","ready","in_progress"], "resolved_statuses": ["resolved","accepted"]},
      "upstream_must_be_live": {
        "description": "Approval flows top-down: an approved or ready entity cannot sit under, or implement, an entity that is still draft or in review.",
        "source_statuses": ["approved","ready"], "links": ["parent","implements"],
        "target_statuses": ["draft","in_review"]},
      "no_dependency_on_inactive": {
        "description": "An approved or ready entity cannot depend on an inactive (retired or rejected) entity.",
        "source_statuses": ["approved","ready"],
        "links": ["parent","implements","consumes","exposes","involves","governed_by","verified_by"]},
      "warn_on_link_to_inactive": {
        "description": "Any other link to an inactive entity is a warning, not an error. supersedes is exempt because it always points at a retired entity.",
        "exempt_links": ["supersedes"]},
      "file_must_match_type_path": True,
      "id_must_match_filename": True,
      "spec_file_must_exist": True},
  },
}
text = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
if "--check" in sys.argv[1:]:
    if not OUT.exists() or OUT.read_text() != text:
        sys.exit(f"{OUT} is out of date; run python3 scripts/gen_schema.py")
    print(f"{OUT} is up to date")
else:
    OUT.write_text(text)
    print(f"wrote {OUT}")
