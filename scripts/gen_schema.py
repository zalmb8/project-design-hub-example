#!/usr/bin/env python3
"""Generate .hub/schema.json and .hub/project.schema.json from a single source of truth.

Edit the tables below, then run:
    python3 scripts/gen_schema.py           # rewrite .hub/schema.json and .hub/project.schema.json
    python3 scripts/gen_schema.py --check   # exit 1 if either schema file is stale (for CI)
"""
import json
import sys
from pathlib import Path

HUB_DIR = Path(__file__).resolve().parent.parent / ".hub"
OUT = HUB_DIR / "schema.json"
PROJECT_OUT = HUB_DIR / "project.schema.json"

NUM = "[0-9]{3,}"
# "deprecated" retires an entity with no replacement; "superseded" retires it in favour of a successor.
STATUS_SETS = {
  "foundation": ["draft","in_review","active","deprecated"],
  "context":    ["draft","in_review","approved","superseded","deprecated"],
  "logical":    ["draft","in_review","approved","superseded","deprecated"],
  "execution":  ["draft","in_review","ready","in_progress","done","blocked","superseded","deprecated"],
  "governance": ["open","in_review","accepted","rejected","resolved","superseded","deprecated"],
  "system":     ["draft","in_review","approved"],  # SYS-001 is revised in place, never retired
  "review":     ["open","resolved"],               # a review closes as resolved, never superseded
  "question":   ["open","resolved","superseded","deprecated"],
}
INACTIVE = {"foundation": ["deprecated"], "context": ["superseded","deprecated"], "logical": ["superseded","deprecated"],
            "execution": ["superseded","deprecated"], "governance": ["rejected","superseded","deprecated"],
            "system": [], "review": [], "question": ["superseded","deprecated"]}
RETIRED = ["superseded","deprecated"]
# Statuses that count as authoritative truth (AGENTS.md section 2), used by cross-file rules.
LIVE = ["approved","active","ready","in_progress","done","accepted","resolved"]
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
      "CMP": ["SYS","CMP"], "CTR": ["SYS","EXT"], "DOM": ["CMP","SYS"],
      "STR": ["EPC"], "VER": ["EPC"]}),
  "implements": ("Execution work builds or changes this logical entity.", {
      p: ["CMP","CTR","DOM"] for p in ["EPC","STR"]}),
  # A flow is a 10,000' node: it may consume external systems, never 1,000' contracts.
  "consumes": ("Inbound contracts or external dependencies this entity uses.", {
      "FLW": ["EXT"], "CMP": ["CTR","EXT"]}),
  "involves": ("Actors that take part in this flow.", {
      "FLW": ["ACT"]}),
  # An external system's contract points up at it with CTR.parent instead.
  "exposes": ("Outbound contracts this entity provides.", {
      "CMP": ["CTR"]}),
  "governed_by": ("Guardrails and decisions this entity must respect.", {
      p: ["NFR","ADR"] for p in DESIGN}),
  "verified_by": ("Verification specs that check this entity.", {
      p: ["VER"] for p in DESIGN if p != "VER"}),
  "blocked_by": ("Open questions or spikes that must close before this can proceed.", {
      p: ["QST","SPK"] for p in DESIGN + ["RFC","ADR"]}),
  # A review may also point at the questions and decisions it spawned.
  "informed_by": ("Research, proposals and assumptions this entity draws on.", {
      p: (["SPK","RFC","ASM","QST","ADR"] if p == "REV" else ["SPK","RFC","ASM"]) for p in ALL}),
  "answers": ("Open questions this entity closes.", {
      p: ["QST"] for p in ["ADR","SPK","RFC"]}),
  "affects": ("Design nodes a review, question, assumption or proposal targets.", {
      "REV": DESIGN + ["RFC","ADR"], "QST": DESIGN + ["RFC","ADR"], "ASM": DESIGN, "RFC": DESIGN}),
}
SCALAR_SAME_TYPE = {
  "supersedes": "The older entity of the same type that this one replaces (newer points to older).",
}
EXACTLY_ONE_PARENT = ["ACT","EXT","FLW","CMP","CTR","DOM","STR","VER"]
# Links that must be present (link -> prefixes). parent also has maxItems 1.
REQUIRED_LINKS = {"parent": EXACTLY_ONE_PARENT, "implements": ["EPC","STR"], "affects": ["REV","QST","ASM"]}
NO_SUPERSEDES = ["SYS","REV"]  # SYS-001 is revised in place; a review closes as resolved
SPEC_EXTENSIONS = [".openapi.yaml",".openapi.yml",".openapi.json",".asyncapi.yaml",".asyncapi.yml",".asyncapi.json"]
# A bare filename (no folder, no "..") ending in one of SPEC_EXTENSIONS.
SPEC_PATTERN = "^(?!.*\\.\\.)[A-Za-z0-9._-]+\\.(openapi|asyncapi)\\.(ya?ml|json)$"
REVIEW_VERDICTS = ["approved","changes_requested","blocked"]
# Repo aliases declared in .hub/project.yaml and referenced by entity frontmatter `repos`.
REPO_ALIAS_PATTERN = "^[a-z0-9][a-z0-9-]*$"
REPO_ENTITIES = ["CMP","EPC","STR","VER"]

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
    if p not in NO_SUPERSEDES:
        for link, desc in SCALAR_SAME_TYPE.items():
            links[link] = {"description": desc, "type": "string", "pattern": id_pattern([p])}
    # null = a bare "links:" whose keys are all commented out, which templates rely on.
    links_schema = {"type": ["object","null"], "properties": links, "additionalProperties": False}
    ent = {"title": name, "properties": {
        "type": {"const": tval},
        "altitude": {"const": alt} if alt else {"enum": ALTITUDES, "description": "The altitude this governance item works at."},
        "status": {"$ref": f"#/$defs/status/{sset}"},
        "links": links_schema}}
    conds = []
    req_links = [link for link, prefixes in REQUIRED_LINKS.items() if p in prefixes]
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
                                     "type": "string", "pattern": SPEC_PATTERN}
    if p in REPO_ENTITIES:
        ent["properties"]["repos"] = {
            "description": "Implementation repository aliases (declared in .hub/project.yaml) that this entity maps to.",
            "type": "array", "minItems": 1, "uniqueItems": True,
            "items": {"type": "string", "pattern": REPO_ALIAS_PATTERN}}
    defs["entity"][p] = ent

schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:design-hub:entity-frontmatter",
  "title": "Design hub entity frontmatter",
  "description": "Validates the YAML frontmatter of every entity file under design/. The ID prefix selects the entity rules. Links are stored one way only. Rules that need more than one file live under x-hub and are checked by the hub's graph check. Only the top-level updated field may be a YAML date: serialize it to an ISO YYYY-MM-DD string (and check it is a real calendar date) before validating. Any other YAML date, such as an unquoted title, must fail as a non-string.",
  "type": "object",
  "required": ["id","type","title","altitude","status","owner","updated"],
  "properties": {
    "id": {"type": "string", "pattern": id_pattern(ALL)},
    "type": {"enum": [t[0] for t in TYPES.values()]},
    "title": {"type": "string", "minLength": 1, "pattern": "\\S"},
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
    "version": 12,
    "id": {"format": "{prefix}-{number}", "number_width": 3,
           "allocation": "next unused number per prefix; numbers are never reused, even after deletion"},
    "filename": {"pattern": "{id}-{slug}.md", "slug_pattern": "^[a-z0-9]+(-[a-z0-9]+)*$"},
    "status_sets": {k: {"statuses": v, "inactive": INACTIVE[k]} for k, v in STATUS_SETS.items()},
    "types": {p: dict({"type": t, "name": n, "status_set": s, "altitude": a or "any"},
                      **({"file": path, "singleton": True} if path.endswith(".md") else {"path": path}))
              for p, (t, n, s, a, path) in TYPES.items()},
    "exempt_files": ["design/00-foundations/glossary.md", "design/01-context/conceptual-domain.md"],
    "project_config": {
      "file": ".hub/project.yaml",
      "schema": ".hub/project.schema.json",
      "repo_alias_pattern": REPO_ALIAS_PATTERN,
      "repo_entities": REPO_ENTITIES},
    "contract_specs": {
      "rule": "An OpenAPI or AsyncAPI document sits beside its CTR markdown file with the same basename, e.g. CTR-001-invoice-api.md and CTR-001-invoice-api.openapi.yaml. The .md file carries the frontmatter and names the document in spec.",
      "extensions": SPEC_EXTENSIONS},
    "links": {
      "storage": "one-way only; reverse edges are derived by tooling, never written by hand",
      "rules": {**{l: rules for l, (d, rules) in LIST_LINKS.items()},
                **{l: "same type as source" for l in SCALAR_SAME_TYPE}}},
    # Every key here is implemented by scripts/validate.py, which fails on any key it does not know
    # and warns on any key that is switched off. A rule with "severity" reports a warning or an error;
    # validate.py --strict turns every warning into a failure.
    "graph_rules": {
      "targets_must_exist": True,
      "no_self_links": True,
      "no_parent_cycles": True,
      "no_supersedes_cycles": True,
      "no_informed_by_cycles": True,
      "no_self_expose_consume": {
        "description": "A component cannot both expose and consume the same contract."},
      "superseded_status_requires_inbound": "supersedes",
      "supersedes_target_must_be_retired": {
        "description": "A live entity that supersedes another must find it retired; the two must not both claim to be the truth.",
        "source_statuses": LIVE, "retired_statuses": RETIRED},
      "superseded_successor_must_not_be_rejected": {
        "description": "A superseded entity cannot be replaced by a rejected successor; un-supersede it instead.",
        "rejected_statuses": ["rejected"]},
      "resolved_question_requires_inbound": {
        "description": "A resolved question needs an accepted or resolved ADR, SPK or RFC that answers it.",
        "link": "answers", "answer_statuses": ["accepted","resolved"]},
      "max_inbound": {"supersedes": 1},
      "blocking_reviews": {
        "description": "An open review with a blocking verdict keeps each affects target from being approved, ready, active, in progress, done or accepted.",
        "review_statuses": ["open"], "verdicts": ["changes_requested","blocked"],
        "target_statuses": ["approved","ready","active","in_progress","done","accepted"]},
      "approved_requires_review": {
        "description": "An approved or ready design entity should have a resolved review with verdict approved.",
        "severity": "warning", "types": [t for t in DESIGN if t != "NFR"], "source_statuses": ["approved","ready"],
        "review_statuses": ["resolved"], "verdicts": ["approved"]},
      "review_altitude_matches_target": {
        "description": "A review should work at the same altitude as each entity it affects.",
        "severity": "warning"},
      "open_governance_on_live_target": {
        "description": "An open question or assumption against an entity that is already live means that entity's truth is in doubt.",
        "severity": "warning", "types": ["QST","ASM"], "source_statuses": ["open"],
        "target_statuses": ["approved","ready","active","in_progress","accepted"]},
      "disallow_placeholder_owner": {
        "description": "A live entity must name a real owner, not the template placeholder.",
        "placeholder": "@handle", "severity": "error", "source_statuses": LIVE},
      "unresolved_blockers": {
        "description": "An entity cannot be approved, ready, in progress, done, active or accepted while any blocked_by target is still unresolved.",
        "source_statuses": ["approved","ready","in_progress","done","active","accepted"],
        "resolved_statuses": ["resolved","accepted","superseded","deprecated","rejected"]},
      "upstream_must_be_live": {
        "description": "Approval flows top-down: a live entity cannot sit under, implement, depend on or be verified by an entity that is still draft, in review, blocked or open.",
        "source_statuses": ["approved","ready","active","in_progress","done","accepted"],
        "links": ["parent","implements","governed_by","consumes","exposes","involves","verified_by"],
        "target_statuses": ["draft","in_review","blocked","open"]},
      "no_dependency_on_inactive": {
        "description": "An approved, ready, active or in-progress entity cannot depend on an inactive (retired or rejected) entity. done is exempt: it is a historical record.",
        "source_statuses": ["approved","ready","active","in_progress"],
        "links": ["parent","implements","consumes","exposes","involves","governed_by","verified_by"]},
      "warn_on_link_to_inactive": {
        "description": "Any other link to an inactive entity is a warning, not an error. supersedes is exempt because it always points at a retired entity.",
        "exempt_links": ["supersedes"]},
      "epic_done_requires_children_done": {
        "description": "An epic cannot be done while a non-retired child story is not done or a non-retired child verification is unfinished.",
        "retired_statuses": RETIRED, "story_done_statuses": ["done"],
        "verification_unfinished_statuses": ["draft","in_review","blocked"]},
      "file_must_match_type_path": True,
      "id_must_match_filename": True,
      "spec_file_must_exist": {
        "description": "A CTR spec names a file beside it with the CTR's own basename and an allowed extension, holding a non-empty OpenAPI or AsyncAPI mapping.",
        "top_level_keys": {".openapi.": "openapi", ".asyncapi.": "asyncapi"}},
      "repos_must_be_declared": {
        "description": "Every repo alias in an entity's repos frontmatter must be declared under repos in .hub/project.yaml."},
      "child_repos_within_epic": {
        "description": "When both an active epic and an active child story or verification declare repos, every repo on the child should also be listed on the parent epic. Inactive (retired) epics and children are exempt.",
        "severity": "warning"}},
  },
}

project_schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:design-hub:project-config",
  "title": "Design hub project configuration",
  "description": "Validates .hub/project.yaml, an optional hub-level registry connecting an independent design hub to one or more external implementation repositories.",
  "type": "object",
  "required": ["repos"],
  "additionalProperties": False,
  "properties": {
    "project": {
      "description": "Human-readable name of the project or product this hub designs.",
      "type": "string", "minLength": 1, "pattern": "\\S"},
    "repos": {
      "description": "Mapping of short repo aliases to external implementation repository metadata.",
      "type": "object",
      "patternProperties": {
        REPO_ALIAS_PATTERN: {
          "type": "object",
          "required": ["url"],
          "additionalProperties": False,
          "properties": {
            "url": {
              "description": "Git remote URL (scheme-based URL such as https:// or ssh://, or SCP-style SSH remote such as git@host:org/repo.git).",
              "type": "string", "minLength": 1,
              "pattern": "^([a-zA-Z][a-zA-Z0-9+.-]*://\\S+|[^\\s:@/]+@[^\\s:@/]+:\\S+)$"},
            "default_branch": {
              "description": "Default branch name of the repository (e.g. main).",
              "type": "string", "minLength": 1, "pattern": "^\\S+$"},
            "description": {
              "description": "Short summary of what this repository implements.",
              "type": "string", "minLength": 1, "pattern": "\\S"},
          },
        },
      },
      "additionalProperties": False,
    },
  },
}

OUTPUTS = [
  (OUT, json.dumps(schema, indent=2, ensure_ascii=False) + "\n"),
  (PROJECT_OUT, json.dumps(project_schema, indent=2, ensure_ascii=False) + "\n"),
]
if "--check" in sys.argv[1:]:
    stale = [out for out, text in OUTPUTS if not out.exists() or out.read_text(encoding="utf-8") != text]
    if stale:
        joined = ", ".join(str(p) for p in stale)
        sys.exit(f"{joined} is out of date; run python3 scripts/gen_schema.py")
    for out, _ in OUTPUTS:
        print(f"{out} is up to date")
else:
    for out, text in OUTPUTS:
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out}")
