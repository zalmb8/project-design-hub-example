"""Validate all design/ entities against the hub schema and x-hub.graph_rules.

Every key in x-hub.graph_rules is implemented here; an unknown key is an error and a switched-off
key is a warning, so the schema and this validator cannot drift apart silently. A rule whose config
has "severity": "warning" reports warnings; every other rule reports errors.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

try:
    import yaml
    from jsonschema import Draft202012Validator
except ImportError as exc:  # pragma: no cover - exercised by hand
    sys.exit(
        f"ERROR: missing Python dependency ({exc.name}). "
        "Run: pip install -r requirements-dev.txt  (or: make setup)"
    )

from design_hub.assets import (
    load_project_schema as _load_project_schema,
)
from design_hub.assets import (
    load_schema as _load_schema,
)
from design_hub.assets import (
    resolve_project_schema_path as _resolve_project_schema_path,
)

PROJECT_CONFIG_REL = Path(".hub") / "project.yaml"
PROJECT_SCHEMA_REL = Path(".hub") / "project.schema.json"

IMPLEMENTED_RULES = {
    "targets_must_exist",
    "no_self_links",
    "no_parent_cycles",
    "no_supersedes_cycles",
    "no_informed_by_cycles",
    "no_self_expose_consume",
    "superseded_status_requires_inbound",
    "supersedes_target_must_be_retired",
    "superseded_successor_must_not_be_rejected",
    "resolved_question_requires_inbound",
    "max_inbound",
    "blocking_reviews",
    "approved_requires_review",
    "review_altitude_matches_target",
    "open_governance_on_live_target",
    "disallow_placeholder_owner",
    "unresolved_blockers",
    "upstream_must_be_live",
    "no_dependency_on_inactive",
    "warn_on_link_to_inactive",
    "epic_done_requires_children_done",
    "file_must_match_type_path",
    "id_must_match_filename",
    "spec_file_must_exist",
    "repos_must_be_declared",
    "child_repos_within_epic",
}

DELIMITER = re.compile(r"---[ \t]*")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys and never crashes on an impossible date.

    PyYAML silently keeps the last of two equal keys, so `status: draft` followed by
    `status: approved` would pass unnoticed. Here it is a parse error. An unquoted value that
    looks like a date but is not a real one (2026-02-31) loads as a plain string instead of
    raising, so the field's own check can report it.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in seen
            except TypeError:  # unhashable key; let SafeLoader report it
                continue
            if duplicate:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)

    def construct_lenient_timestamp(self, node: yaml.ScalarNode) -> Any:
        try:
            return self.construct_yaml_timestamp(node)
        except ValueError:
            return self.construct_scalar(node)


UniqueKeyLoader.add_constructor(
    "tag:yaml.org,2002:timestamp",
    UniqueKeyLoader.construct_lenient_timestamp,
)


def parse_frontmatter(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Extract and parse YAML frontmatter from a Markdown file.

    Delimiters are matched line by line, so LF and CRLF files both work. Only the top-level
    `updated` field is converted from a YAML date to an ISO string; any other date stays a
    date object and fails the schema's string checks.
    """
    lines = path.read_bytes().decode("utf-8").splitlines()
    if not lines or not DELIMITER.fullmatch(lines[0]):
        return None, "Missing opening '---' YAML frontmatter delimiter."
    end = next((i for i in range(1, len(lines)) if DELIMITER.fullmatch(lines[i])), None)
    if end is None:
        return None, "Missing closing '---' YAML frontmatter delimiter."
    raw_yaml = "\n".join(lines[1:end]) + "\n"
    try:
        data = yaml.load(raw_yaml, Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        return None, f"YAML parse error: {exc}"
    if not isinstance(data, dict):
        return None, "Frontmatter must be a YAML mapping."
    if type(data.get("updated")) is datetime.date:  # datetime.datetime is a date subclass: excluded on purpose
        data["updated"] = data["updated"].isoformat()
    return data, None


def updated_error(value: Any) -> str | None:
    """Why `updated` is not a real YYYY-MM-DD calendar date, or None if it is.

    Shape errors on strings are left to the schema pattern so each problem is reported once.
    """
    if isinstance(value, datetime.datetime):
        return f"'{value.isoformat()}' is a timestamp; use a plain YYYY-MM-DD date."
    if isinstance(value, str) and DATE_RE.fullmatch(value):
        try:
            datetime.date.fromisoformat(value)
        except ValueError as exc:
            return f"'{value}' is not a real calendar date ({exc})."
    return None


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


def load_schema(
    root: Path | None = None,
    schema_path: Path | None = None,
    *,
    allow_bundled_fallback: bool = True,
) -> dict[str, Any]:
    """Load `.hub/schema.json` from `schema_path`, `root`, or bundled package assets."""
    return _load_schema(root, schema_path, allow_bundled_fallback=allow_bundled_fallback)


def parse_project_config(root: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Parse optional .hub/project.yaml with UniqueKeyLoader.

    Returns (None, None) when the file does not exist, (data, None) on success,
    or (None, error_message) on a YAML or top-level structure error.
    """
    path = root / PROJECT_CONFIG_REL
    if not path.is_file():
        return None, None
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        return None, f"YAML parse error: {exc}"
    if not isinstance(data, dict):
        return None, "Must be a YAML mapping."
    return data, None


def _non_string_keys(obj: Any, prefix: str = "") -> list[str]:
    errs: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                loc = prefix or "<root>"
                errs.append(f"{PROJECT_CONFIG_REL.as_posix()} [{loc}]: Key {k!r} must be a string.")
            else:
                child = f"{prefix}.{k}" if prefix else k
                errs.extend(_non_string_keys(v, child))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            errs.extend(_non_string_keys(item, f"{prefix}.{idx}" if prefix else str(idx)))
    return errs


def resolve_project_schema_path(root: Path, schema_path: Path | None = None) -> Path:
    """Locate project.schema.json beside schema_path (when --schema is passed), else under root."""
    return _resolve_project_schema_path(root, schema_path)


def validate_project_config(
    root: Path,
    schema_path: Path | None = None,
    *,
    allow_bundled_fallback: bool = True,
) -> tuple[bool, bool, set[str], list[str]]:
    """Validate optional .hub/project.yaml against project.schema.json.

    Returns (exists, valid, declared_repos, errors).
    """
    path = root / PROJECT_CONFIG_REL
    if not path.is_file():
        return False, False, set(), []
    data, err = parse_project_config(root)
    if err or data is None:
        return True, False, set(), [f"{PROJECT_CONFIG_REL.as_posix()}: {err}"]
    key_errs = _non_string_keys(data)
    if key_errs:
        return True, False, set(), key_errs
    try:
        proj_schema = _load_project_schema(
            root,
            schema_path=schema_path,
            allow_bundled_fallback=allow_bundled_fallback,
        )
    except FileNotFoundError:
        return True, False, set(), [
            f"{PROJECT_SCHEMA_REL.as_posix()}: Schema not found; run python3 scripts/gen_schema.py."
        ]
    except (OSError, ValueError, TypeError) as exc:
        return True, False, set(), [f"{PROJECT_SCHEMA_REL.as_posix()}: Could not load schema: {exc}"]
    proj_validator = Draft202012Validator(proj_schema)
    errs: list[str] = []
    for e in sorted(proj_validator.iter_errors(data), key=lambda err_item: list(err_item.path)):
        loc = ".".join(str(p) for p in e.path) or "<root>"
        errs.append(f"{PROJECT_CONFIG_REL.as_posix()} [{loc}]: {e.message}")
    if errs:
        return True, False, set(), errs
    repos = data.get("repos") or {}
    return True, True, set(repos.keys()), []


def enabled_rules(schema: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in schema.get("x-hub", {}).get("graph_rules", {}).items() if v}


def entity_files(root: Path, xhub: dict[str, Any]) -> list[Path]:
    """Every .md file under design/ except the frontmatter-free prose anchors in x-hub.exempt_files."""
    exempt = {root / p for p in xhub.get("exempt_files", [])}
    return sorted(p for p in (root / "design").rglob("*.md") if p not in exempt)


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key {k!r}")
        out[k] = v
    return out


def spec_problem(
    path: Path,
    spec: str,
    extensions: list[str],
    top_level_keys: dict[str, str],
) -> str | None:
    """Why a CTR's spec field does not name a valid OpenAPI/AsyncAPI file beside it, or None."""
    ext = next((e for e in extensions if spec.endswith(e)), None)
    if ext is None:
        return f"spec '{spec}' must end with one of {', '.join(extensions)}."
    if spec != path.stem + ext:
        return f"spec '{spec}' must be named '{path.stem}{ext}' (this file's basename plus the extension)."
    resolved = (path.parent / spec).resolve()
    if resolved.parent != path.parent.resolve():
        return f"spec '{spec}' must resolve to a file in this file's folder."
    if not resolved.is_file():
        return f"spec file '{spec}' does not exist next to this file."
    kind = "JSON" if ext.endswith(".json") else "YAML"
    try:
        text = resolved.read_text(encoding="utf-8")
        if kind == "JSON":
            doc = json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
        else:
            doc = yaml.load(text, Loader=UniqueKeyLoader)
    except (ValueError, yaml.YAMLError) as exc:
        reason = (
            exc.problem
            if isinstance(exc, yaml.MarkedYAMLError) and exc.problem
            else str(exc).splitlines()[0]
        )
        return f"spec file '{spec}' is not valid {kind}: {reason}"
    if not isinstance(doc, dict) or not doc:
        return f"spec file '{spec}' must hold a non-empty {kind} mapping."
    key = next((k for marker, k in top_level_keys.items() if marker in ext), None)
    if key and key not in doc:
        return f"spec file '{spec}' has no top-level '{key}' key."
    return None


def validate(
    root: Path,
    schema_path: Path | None = None,
    schema: dict[str, Any] | None = None,
    *,
    allow_bundled_fallback: bool = True,
) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
    """Return (errors, warnings, valid entities by ID) for the hub at root."""
    schema = (
        schema
        if schema is not None
        else load_schema(root, schema_path, allow_bundled_fallback=allow_bundled_fallback)
    )
    if schema_path is not None:
        try:
            schema_label = str(schema_path.relative_to(root))
        except ValueError:
            schema_label = str(schema_path)
    else:
        schema_label = ".hub/schema.json"

    xhub = schema.get("x-hub", {})
    rules = enabled_rules(schema)
    types = xhub.get("types", {})
    status_sets = xhub.get("status_sets", {})
    entity_defs = schema.get("$defs", {}).get("entity", {})
    validator = Draft202012Validator(schema)

    errors: list[str] = []
    warnings: list[str] = []
    for name in sorted(set(rules) - IMPLEMENTED_RULES):
        errors.append(f"{schema_label}: graph rule '{name}' is not implemented by scripts/validate.py.")
    for name, value in sorted(xhub.get("graph_rules", {}).items()):
        if not value:
            warnings.append(f"{schema_label}: graph rule '{name}' is disabled.")

    def report(rule: Any, message: str) -> None:
        """Record message as a warning or an error, per the rule's severity (default error)."""
        severity = rule.get("severity", "error") if isinstance(rule, dict) else "error"
        (warnings if severity == "warning" else errors).append(message)

    entities: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    known_ids: dict[str, Path] = {}  # every ID seen, even on schema-invalid files, so links to them are not "broken"

    project_exists, project_valid, declared_repos, project_errors = validate_project_config(
        root,
        schema_path=schema_path,
        allow_bundled_fallback=allow_bundled_fallback,
    )
    errors.extend(project_errors)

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

        file_errors = []
        date_err = updated_error(data.get("updated"))
        schema_errs = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        failed_fields = {e.path[0] for e in schema_errs if e.path}
        prefix = entity_id.split("-")[0] if isinstance(entity_id, str) else ""
        known_type_fields = set(entity_defs.get(prefix, {}).get("properties", ()))
        has_other_schema_err = any(err_item.validator != "unevaluatedProperties" for err_item in schema_errs)
        for e in schema_errs:
            if date_err and list(e.path) == ["updated"]:
                continue  # the date check below says the same thing more precisely
            if e.validator == "unevaluatedProperties":
                # When an entity's $defs/entity/<TYPE> branch fails on another field (or on a type-only
                # field itself), Draft 2020-12 drops annotations from the failing branch so valid
                # type-only fields (spec, verdict, repos) also show up as "unexpected". Drop that echo
                # when every named field already failed or is declared on this entity type's schema.
                names = re.findall(r"'([^']*)'", e.message.partition("(")[2])
                allowed_echo = failed_fields | (known_type_fields if has_other_schema_err else set())
                if names and all(n in allowed_echo for n in names):
                    continue
            loc = ".".join(str(p) for p in e.path) or "<root>"
            file_errors.append(f"{rel} [{loc}]: {e.message}")
        if date_err:
            file_errors.append(f"{rel} [updated]: {date_err}")
        if file_errors:
            errors.extend(file_errors)
            continue

        entities[entity_id] = data
        paths[entity_id] = path

    def type_info(entity_id: str) -> dict[str, Any]:
        return types.get(entity_id.split("-")[0], {})

    def is_inactive(entity_id: str) -> bool:
        status_set = status_sets.get(type_info(entity_id).get("status_set"), {})
        return entities[entity_id]["status"] in status_set.get("inactive", [])

    def targets(entity_id: str, link_key: str) -> list[str]:
        val = (entities[entity_id].get("links") or {}).get(link_key)
        if isinstance(val, str):
            return [val]
        return [v for v in val if isinstance(v, str)] if isinstance(val, list) else []

    def status_of(entity_id: str) -> str:
        return entities[entity_id]["status"]

    # Pass 2: per-file placement rules
    slug_pattern = xhub.get("filename", {}).get("slug_pattern", r"^[a-z0-9]+(-[a-z0-9]+)*$")
    spec_rule = rules.get("spec_file_must_exist")
    spec_exts = xhub.get("contract_specs", {}).get("extensions", [])
    spec_keys = spec_rule.get("top_level_keys", {}) if isinstance(spec_rule, dict) else {}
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

        if spec_rule and "spec" in data:
            problem = spec_problem(path, data["spec"], spec_exts, spec_keys)
            if problem:
                errors.append(f"{rel}: {problem}")

    # Reverse-link index for cross-file checks
    incoming: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for src_id, data in entities.items():
        for link_key, dst_id in iter_link_targets(data.get("links")):
            incoming[dst_id].append((link_key, src_id))

    def inbound(entity_id: str, link_key: str) -> list[str]:
        return sorted(s for k, s in incoming[entity_id] if k == link_key)

    def chain_loops(start: str, link_key: str) -> bool:
        """Following the first link_key target from start comes back to start (a single-target chain)."""
        first = targets(start, link_key)[:1]
        if first == [start]:
            return False  # a self link is reported by no_self_links
        seen, cur = {start}, (first[0] if first else None)
        while cur in entities:
            if cur == start:
                return True
            if cur in seen:
                return False
            seen.add(cur)
            nxt = targets(cur, link_key)[:1]
            cur = nxt[0] if nxt else None
        return False

    def reaches_self(start: str, link_key: str) -> bool:
        """Some path of link_key edges (each with several targets) leads from start back to start."""
        stack = [t for t in targets(start, link_key) if t != start]
        seen: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == start:
                return True
            if cur in seen or cur not in entities:
                continue
            seen.add(cur)
            stack.extend(targets(cur, link_key))
        return False

    cycle_rules: list[tuple[str, str, Callable[[str, str], bool]]] = [
        ("no_parent_cycles", "parent", chain_loops),
        ("no_supersedes_cycles", "supersedes", chain_loops),
        ("no_informed_by_cycles", "informed_by", reaches_self),
    ]

    # Pass 3: cross-file graph rules
    for src_id, data in entities.items():
        rel = paths[src_id].relative_to(root)
        status = data["status"]
        prefix = src_id.split("-")[0]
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
            dst_status = status_of(dst_id)
            rule = rules.get("no_dependency_on_inactive")
            if rule and status in rule["source_statuses"] and link_key in rule["links"]:
                errors.append(f"{rel}: '{status}' entity links via '{link_key}' to {dst_status} '{dst_id}'.")
                continue
            rule = rules.get("warn_on_link_to_inactive")
            if rule and link_key not in rule.get("exempt_links", []):
                warnings.append(f"{rel}: '{link_key}' links to {dst_status} '{dst_id}'.")

        for rule_name, link_key, loops in cycle_rules:
            if rule_name in rules and loops(src_id, link_key):
                errors.append(f"{rel}: {link_key} chain loops back to '{src_id}'.")

        if "no_self_expose_consume" in rules:
            for ctr_id in sorted(set(targets(src_id, "exposes")) & set(targets(src_id, "consumes"))):
                errors.append(f"{rel}: Both exposes and consumes '{ctr_id}'.")

        link = rules.get("superseded_status_requires_inbound")
        if link and status == "superseded" and not inbound(src_id, link):
            errors.append(f"{rel}: Status is 'superseded' but no entity lists '{link}: {src_id}'.")

        rule = rules.get("supersedes_target_must_be_retired")
        if rule and status in rule["source_statuses"]:
            for old_id in targets(src_id, "supersedes"):
                if old_id in entities and old_id != src_id and status_of(old_id) not in rule["retired_statuses"]:
                    errors.append(
                        f"{rel}: Is '{status}' and supersedes '{old_id}', which is still "
                        f"'{status_of(old_id)}'; retire it as {' or '.join(rule['retired_statuses'])}."
                    )

        rule = rules.get("superseded_successor_must_not_be_rejected")
        if rule and status == "superseded":
            for new_id in inbound(src_id, "supersedes"):
                if status_of(new_id) in rule["rejected_statuses"]:
                    errors.append(f"{rel}: Is 'superseded' but its successor '{new_id}' is '{status_of(new_id)}'.")

        rule = rules.get("resolved_question_requires_inbound")
        if rule and data["type"] == "qst" and status == "resolved":
            answers = inbound(src_id, rule["link"])
            if not answers:
                errors.append(
                    f"{rel}: Question is 'resolved' but no ADR/SPK/RFC links via '{rule['link']}: [{src_id}]'."
                )
            elif not any(status_of(a) in rule["answer_statuses"] for a in answers):
                errors.append(
                    f"{rel}: Question is 'resolved' but none of its answers ({', '.join(answers)}) is "
                    f"{' or '.join(rule['answer_statuses'])}."
                )

        for link, limit in rules.get("max_inbound", {}).items():
            sources = inbound(src_id, link)
            if len(sources) > limit:
                errors.append(
                    f"{rel}: At most {limit} entity may use '{link}: {src_id}'; found {', '.join(sources)}."
                )

        rule = rules.get("blocking_reviews")
        if rule and status in rule["target_statuses"]:
            for rev_id in inbound(src_id, "affects"):
                rev = entities[rev_id]
                if (
                    rev["type"] == "rev"
                    and rev["status"] in rule["review_statuses"]
                    and rev.get("verdict") in rule["verdicts"]
                ):
                    errors.append(
                        f"{rel}: Cannot be '{status}' while review '{rev_id}' is "
                        f"{rev['status']} with verdict '{rev['verdict']}'."
                    )

        rule = rules.get("approved_requires_review")
        if (
            rule
            and prefix in rule["types"]
            and status in rule["source_statuses"]
            and not any(
                entities[r]["type"] == "rev"
                and status_of(r) in rule["review_statuses"]
                and entities[r].get("verdict") in rule["verdicts"]
                for r in inbound(src_id, "affects")
            )
        ):
            report(
                rule,
                f"{rel}: Is '{status}' but no REV with status {'/'.join(rule['review_statuses'])} and "
                f"verdict {'/'.join(rule['verdicts'])} affects '{src_id}'.",
            )

        rule = rules.get("review_altitude_matches_target")
        if rule and data["type"] == "rev":
            for dst_id in targets(src_id, "affects"):
                if dst_id in entities and entities[dst_id]["altitude"] != data["altitude"]:
                    report(
                        rule,
                        f"{rel}: Review altitude '{data['altitude']}' does not match "
                        f"'{dst_id}' altitude '{entities[dst_id]['altitude']}'.",
                    )

        rule = rules.get("open_governance_on_live_target")
        if rule and prefix in rule["types"] and status in rule["source_statuses"]:
            for dst_id in targets(src_id, "affects"):
                if dst_id in entities and status_of(dst_id) in rule["target_statuses"]:
                    report(
                        rule,
                        f"{rel}: '{status}' {prefix} affects '{dst_id}', which is already '{status_of(dst_id)}'.",
                    )

        rule = rules.get("disallow_placeholder_owner")
        if rule and status in rule["source_statuses"] and data["owner"] == rule["placeholder"]:
            report(rule, f"{rel}: '{status}' entity still has placeholder owner '{rule['placeholder']}'.")

        rule = rules.get("upstream_must_be_live")
        if rule and status in rule["source_statuses"]:
            for link_key, dst_id in iter_link_targets(links):
                if (
                    link_key in rule["links"]
                    and dst_id in entities
                    and dst_id != src_id
                    and status_of(dst_id) in rule["target_statuses"]
                ):
                    errors.append(
                        f"{rel}: Cannot be '{status}' while its {link_key} '{dst_id}' is "
                        f"'{status_of(dst_id)}'."
                    )

        rule = rules.get("unresolved_blockers")
        if rule and status in rule["source_statuses"]:
            for blocker_id in targets(src_id, "blocked_by"):
                if blocker_id in entities and status_of(blocker_id) not in rule["resolved_statuses"]:
                    errors.append(
                        f"{rel}: Cannot be '{status}' while blocker '{blocker_id}' is "
                        f"'{status_of(blocker_id)}'."
                    )

        rule = rules.get("epic_done_requires_children_done")
        if rule and data["type"] == "epc" and status == "done":
            for child_id in inbound(src_id, "parent"):
                child = entities[child_id]
                if child["status"] in rule["retired_statuses"]:
                    continue
                if child["type"] == "str" and child["status"] not in rule["story_done_statuses"]:
                    errors.append(f"{rel}: Cannot be 'done' while child story '{child_id}' is '{child['status']}'.")
                elif child["type"] == "ver" and child["status"] in rule["verification_unfinished_statuses"]:
                    errors.append(
                        f"{rel}: Cannot be 'done' while child verification '{child_id}' is "
                        f"'{child['status']}'."
                    )

        if "repos_must_be_declared" in rules and "repos" in data:
            if not project_exists:
                errors.append(
                    f"{rel}: Declares repos ({', '.join(data['repos'])}) but "
                    f"{PROJECT_CONFIG_REL.as_posix()} does not exist."
                )
            elif project_valid:
                for alias in data["repos"]:
                    if alias not in declared_repos:
                        errors.append(
                            f"{rel}: Unknown repo alias '{alias}' (not declared in "
                            f"{PROJECT_CONFIG_REL.as_posix()})."
                        )

        rule = rules.get("child_repos_within_epic")
        if rule and data["type"] in ("str", "ver") and "repos" in data and not is_inactive(src_id):
            for epc_id in targets(src_id, "parent"):
                if (
                    epc_id in entities
                    and entities[epc_id]["type"] == "epc"
                    and "repos" in entities[epc_id]
                    and not is_inactive(epc_id)
                ):
                    epc_repos = set(entities[epc_id]["repos"])
                    extra = [
                        r
                        for r in data["repos"]
                        if r not in epc_repos and (r in declared_repos or "repos_must_be_declared" not in rules)
                    ]
                    if extra:
                        report(
                            rule,
                            f"{rel}: Declares repo(s) {', '.join(repr(r) for r in extra)} not listed on parent "
                            f"'{epc_id}' ({', '.join(entities[epc_id]['repos'])}).",
                        )

    return errors, warnings, entities


def main(
    argv: list[str] | None = None,
    *,
    default_root: Path | None = None,
    allow_bundled_fallback: bool = True,
) -> int:
    root_default = default_root if default_root is not None else Path.cwd()
    parser = argparse.ArgumentParser(description="Validate design/ against the design hub schema.")
    parser.add_argument("--root", type=Path, default=root_default, help="Hub root (default: current directory).")
    parser.add_argument(
        "--schema",
        type=Path,
        default=None,
        help="Schema JSON path (default: <root>/.hub/schema.json, or bundled schema for design-hub CLI).",
    )
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (exit 1 if any).")
    args = parser.parse_args(argv)

    root = args.root
    if args.schema is not None:
        schema_path: Path | None = args.schema
        if not schema_path.is_file():
            print(f"ERROR: Schema not found at {schema_path}", file=sys.stderr)
            return 1
    else:
        local_schema = root / ".hub" / "schema.json"
        if local_schema.is_file():
            schema_path = local_schema
        elif allow_bundled_fallback:
            schema_path = None
        else:
            print(f"ERROR: Schema not found at {local_schema}", file=sys.stderr)
            return 1

    if not (root / "design").is_dir():
        print(f"ERROR: No design/ directory found at {root / 'design'}", file=sys.stderr)
        return 1

    try:
        schema = load_schema(root, schema_path, allow_bundled_fallback=allow_bundled_fallback)
    except (OSError, ValueError, TypeError) as exc:
        loc = schema_path if schema_path is not None else "bundled .hub/schema.json"
        print(f"ERROR: Could not load schema at {loc}: {exc}", file=sys.stderr)
        return 1

    errors, warnings, entities = validate(
        root,
        schema_path=schema_path,
        schema=schema,
        allow_bundled_fallback=allow_bundled_fallback,
    )
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        print(f"Validation failed with {len(errors)} error(s):\n", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    if args.strict and warnings:
        print(f"Validation failed in --strict mode: {len(warnings)} warning(s) treated as errors.", file=sys.stderr)
        return 1

    rule_count = len(enabled_rules(schema))
    print(
        f"OK: Validated {len(entities)} entity file(s) "
        f"(schema + {rule_count} cross-file rules, {len(warnings)} warning(s))."
    )
    return 0
