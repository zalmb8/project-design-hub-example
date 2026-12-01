#!/usr/bin/env python3
"""Validate all design/ entities against .hub/schema.json and the cross-file rules in x-hub.graph_rules.

Every key in x-hub.graph_rules is implemented here; an unknown key is an error, so the
schema and this script cannot drift apart silently.

Usage: python3 scripts/validate.py [--root PATH]
Exits 1 on any error. Warnings are printed but do not fail the run.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent

IMPLEMENTED_RULES = {
    "targets_must_exist",
    "no_self_links",
    "no_parent_cycles",
    "superseded_status_requires_inbound",
    "resolved_question_requires_inbound",
    "max_inbound",
    "blocking_reviews",
    "unresolved_blockers",
    "upstream_must_be_live",
    "no_dependency_on_inactive",
    "warn_on_link_to_inactive",
    "file_must_match_type_path",
    "id_must_match_filename",
    "spec_file_must_exist",
}


def coerce_dates(obj: Any) -> Any:
    """Recursively convert YAML date/datetime objects to YYYY-MM-DD strings."""
    if isinstance(obj, (datetime.date, datetime.datetime)):
        return obj.strftime("%Y-%m-%d")
    if isinstance(obj, dict):
        return {k: coerce_dates(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [coerce_dates(v) for v in obj]
    return obj


def parse_frontmatter(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Extract and parse YAML frontmatter from a Markdown file."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None, "Missing opening '---' YAML frontmatter delimiter."
    end = text.find("\n---\n", 4)
    if end == -1:
        if text.endswith("\n---"):
            end = len(text) - 4
        else:
            return None, "Missing closing '---' YAML frontmatter delimiter."
    raw_yaml = text[4:end]
    try:
        data = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return None, f"YAML parse error: {exc}"
    if not isinstance(data, dict):
        return None, "Frontmatter must be a YAML mapping."
    return coerce_dates(data), None


def iter_link_targets(links: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Return (link_key, target_id) pairs from a frontmatter links mapping."""
    if not links:
        return []
    pairs: list[tuple[str, str]] = []
    for key, val in links.items():
        if isinstance(val, str):
            pairs.append((key, val))
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    pairs.append((key, item))
    return pairs


def load_schema(root: Path) -> dict[str, Any]:
    return json.loads((root / ".hub" / "schema.json").read_text(encoding="utf-8"))


def entity_files(root: Path, xhub: dict[str, Any]) -> list[Path]:
    """Every .md file under design/ except the frontmatter-free prose anchors in x-hub.exempt_files."""
    exempt = {root / p for p in xhub.get("exempt_files", [])}
    return sorted(p for p in (root / "design").rglob("*.md") if p not in exempt)


def validate(root: Path) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
    """Return (errors, warnings, valid entities by ID) for the hub at root."""
    schema = load_schema(root)
    xhub = schema.get("x-hub", {})
    rules = {k: v for k, v in xhub.get("graph_rules", {}).items() if v}
    types = xhub.get("types", {})
    status_sets = xhub.get("status_sets", {})
    validator = Draft202012Validator(schema)

    errors: list[str] = []
    warnings: list[str] = []
    for name in sorted(set(rules) - IMPLEMENTED_RULES):
        errors.append(f".hub/schema.json: graph rule '{name}' is not implemented by scripts/validate.py.")

    entities: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    known_ids: dict[str, Path] = {}  # every ID seen, even on schema-invalid files, so links to them are not "broken"

    # Pass 1: parse frontmatter and run per-file JSON Schema validation
    for path in entity_files(root, xhub):
        rel = path.relative_to(root)
        data, err = parse_frontmatter(path)
        if err or data is None:
            errors.append(f"{rel}: {err}")
            continue

        entity_id = data.get("id")
        if isinstance(entity_id, str):
            if entity_id in known_ids:
                prev = known_ids[entity_id].relative_to(root)
                errors.append(f"{rel}: Duplicate ID '{entity_id}' (already defined in {prev}).")
                continue
            known_ids[entity_id] = path

        schema_errs = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        if schema_errs:
            for e in schema_errs:
                loc = ".".join(str(p) for p in e.path) or "<root>"
                errors.append(f"{rel} [{loc}]: {e.message}")
            continue

        entities[entity_id] = data
        paths[entity_id] = path

    def type_info(entity_id: str) -> dict[str, Any]:
        return types.get(entity_id.split("-")[0], {})

    def is_inactive(entity_id: str) -> bool:
        status_set = status_sets.get(type_info(entity_id).get("status_set"), {})
        return entities[entity_id]["status"] in status_set.get("inactive", [])

    # Pass 2: per-file placement rules
    slug_pattern = xhub.get("filename", {}).get("slug_pattern", r"^[a-z0-9]+(-[a-z0-9]+)*$")
    for entity_id, data in entities.items():
        path = paths[entity_id]
        rel = path.relative_to(root)
        info = type_info(entity_id)

        if "file_must_match_type_path" in rules:
            if "file" in info:
                if path != root / info["file"]:
                    errors.append(f"{rel}: '{entity_id}' must live at {info['file']}.")
            elif path.parent != root / info["path"]:
                errors.append(f"{rel}: '{entity_id}' must live in {info['path']}/.")

        if "id_must_match_filename" in rules and "file" not in info:
            m = re.fullmatch(re.escape(entity_id) + r"-(.+)", path.stem)
            if not m or not re.fullmatch(slug_pattern, m.group(1)):
                errors.append(f"{rel}: Filename must be '{entity_id}-<slug>.md' with a lowercase, hyphenated slug.")

        if "spec_file_must_exist" in rules and "spec" in data:
            if not (path.parent / data["spec"]).is_file():
                errors.append(f"{rel}: spec file '{data['spec']}' does not exist next to this file.")

    # Reverse-link index for cross-file checks
    incoming: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for src_id, data in entities.items():
        for link_key, dst_id in iter_link_targets(data.get("links")):
            incoming[dst_id].append((link_key, src_id))

    def parent_of(entity_id: str) -> str | None:
        parents = (entities[entity_id].get("links") or {}).get("parent") or []
        return parents[0] if parents else None

    # Pass 3: cross-file graph rules
    for src_id, data in entities.items():
        rel = paths[src_id].relative_to(root)
        status = data["status"]
        links = data.get("links") or {}

        for link_key, dst_id in iter_link_targets(links):
            if "no_self_links" in rules and dst_id == src_id:
                errors.append(f"{rel}: '{link_key}' links to itself.")
                continue
            if dst_id not in known_ids:
                if "targets_must_exist" in rules:
                    errors.append(f"{rel}: Broken link '{link_key}' -> '{dst_id}' does not exist.")
                continue
            if dst_id not in entities:
                continue  # target exists but failed schema validation; already reported
            if not is_inactive(dst_id):
                continue
            dst_status = entities[dst_id]["status"]
            rule = rules.get("no_dependency_on_inactive")
            if rule and status in rule["source_statuses"] and link_key in rule["links"]:
                errors.append(f"{rel}: '{status}' entity links via '{link_key}' to {dst_status} '{dst_id}'.")
                continue
            rule = rules.get("warn_on_link_to_inactive")
            if rule and link_key not in rule.get("exempt_links", []):
                warnings.append(f"{rel}: '{link_key}' links to {dst_status} '{dst_id}'.")

        if "no_parent_cycles" in rules and parent_of(src_id) != src_id:  # a self-parent is reported as a self link
            seen, cur = {src_id}, parent_of(src_id)
            while cur in entities:
                if cur == src_id:
                    errors.append(f"{rel}: parent chain loops back to '{src_id}'.")
                    break
                if cur in seen:
                    break
                seen.add(cur)
                cur = parent_of(cur)

        link = rules.get("superseded_status_requires_inbound")
        if link and status == "superseded":
            if not any(k == link for k, _ in incoming[src_id]):
                errors.append(f"{rel}: Status is 'superseded' but no entity lists '{link}: {src_id}'.")

        link = rules.get("resolved_question_requires_inbound")
        if link and data["type"] == "qst" and status == "resolved":
            if not any(k == link for k, _ in incoming[src_id]):
                errors.append(f"{rel}: Question is 'resolved' but no ADR/SPK/RFC links via '{link}: [{src_id}]'.")

        for link, limit in rules.get("max_inbound", {}).items():
            sources = sorted(s for k, s in incoming[src_id] if k == link)
            if len(sources) > limit:
                errors.append(f"{rel}: At most {limit} entity may use '{link}: {src_id}'; found {', '.join(sources)}.")

        rule = rules.get("blocking_reviews")
        if rule and status in rule["target_statuses"]:
            for k, rev_id in incoming[src_id]:
                rev = entities[rev_id]
                if (k == "affects" and rev["type"] == "rev" and rev["status"] in rule["review_statuses"]
                        and rev.get("verdict") in rule["verdicts"]):
                    errors.append(f"{rel}: Cannot be '{status}' while review '{rev_id}' is "
                                  f"{rev['status']} with verdict '{rev['verdict']}'.")

        rule = rules.get("upstream_must_be_live")
        if rule and status in rule["source_statuses"]:
            for link_key, dst_id in iter_link_targets(links):
                if (link_key in rule["links"] and dst_id in entities and dst_id != src_id
                        and entities[dst_id]["status"] in rule["target_statuses"]):
                    errors.append(f"{rel}: Cannot be '{status}' while its {link_key} '{dst_id}' is "
                                  f"'{entities[dst_id]['status']}'.")

        rule = rules.get("unresolved_blockers")
        if rule and status in rule["source_statuses"]:
            for blocker_id in links.get("blocked_by") or []:
                if blocker_id in entities and entities[blocker_id]["status"] not in rule["resolved_statuses"]:
                    errors.append(f"{rel}: Cannot be '{status}' while blocker '{blocker_id}' is "
                                  f"'{entities[blocker_id]['status']}'.")

    return errors, warnings, entities


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate design/ against .hub/schema.json.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Hub root (default: this repo).")
    args = parser.parse_args()

    if not (args.root / ".hub" / "schema.json").exists():
        print(f"ERROR: Schema not found at {args.root / '.hub' / 'schema.json'}", file=sys.stderr)
        return 1

    errors, warnings, entities = validate(args.root)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        print(f"Validation failed with {len(errors)} error(s):\n", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"OK: Validated {len(entities)} entity file(s) "
          f"(schema + {len(IMPLEMENTED_RULES)} cross-file rules, {len(warnings)} warning(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
