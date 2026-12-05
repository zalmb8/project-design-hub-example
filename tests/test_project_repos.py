#!/usr/bin/env python3
"""Check external code repository linking (.hub/project.yaml, repos frontmatter, graph.json).

Tests:
  - .hub/project.schema.json validity and .hub/templates/project.yaml conformance
  - scripts/validate.py validation of .hub/project.yaml (valid, invalid alias, missing URL,
    duplicate YAML keys, unknown fields, non-string keys, missing project.schema.json)
  - repos_must_be_declared (valid aliases, unknown alias, missing .hub/project.yaml)
  - child_repos_within_epic warning rule (subset OK, extra repo warns, unknown repo no duplicate warn)
  - scripts/build_index.py surfacing entity repos and top-level project/repos in .hub/graph.json,
    and omitting them when .hub/project.yaml / repos are absent

Needs requirements-dev.txt. Run: python3 tests/test_project_repos.py
Exits 1 if any case does not give the expected result.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate import UniqueKeyLoader, validate

SCHEMA = json.loads((ROOT / ".hub" / "schema.json").read_text(encoding="utf-8"))
PROJECT_SCHEMA = json.loads((ROOT / ".hub" / "project.schema.json").read_text(encoding="utf-8"))
TYPES = SCHEMA["x-hub"]["types"]
ALTITUDE = {
    "nfr": "foundation", "sys": "context", "act": "context", "ext": "context", "flw": "context",
    "cmp": "logical", "ctr": "logical", "dom": "logical",
    "epc": "execution", "str": "execution", "ver": "execution",
}
BUILD_INDEX_CMD = [sys.executable, str(ROOT / "scripts" / "build_index.py")]
VALIDATE_CMD = [sys.executable, str(ROOT / "scripts" / "validate.py")]

VALID_PROJECT_YAML = (
    'project: "Billing Platform"\n'
    "repos:\n"
    "  web-app:\n"
    '    url: "https://github.com/org/web-app"\n'
    '    default_branch: "main"\n'
    '    description: "Customer portal"\n'
    "  billing-api:\n"
    '    url: "https://github.com/org/billing-api"\n'
    '    default_branch: "main"\n'
    '    description: "Billing HTTP service and ledger"\n'
)


def ent(eid, status="draft", links=None, **extra):
    prefix = eid.split("-")[0]
    t = prefix.lower()
    fm = {
        "id": eid,
        "type": t,
        "title": f"{eid} title",
        "altitude": ALTITUDE.get(t, "logical"),
        "status": status,
        "owner": "@team",
        "updated": "2026-12-04",
    }
    if links is not None:
        fm["links"] = links
    fm.update(extra)
    info = TYPES[prefix]
    path = info.get("file") or f"{info['path']}/{eid}-example.md"
    return path, fm


def rev_ok(n, target, altitude):
    return ent(f"REV-{n:03d}", "resolved", {"affects": [target]}, verdict="approved", altitude=altitude)


def build_hub(tmp, entities, project_yaml=None, include_project_schema=True):
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / ".hub").mkdir(parents=True)
    shutil.copy(ROOT / ".hub" / "schema.json", tmp / ".hub" / "schema.json")
    if include_project_schema:
        shutil.copy(ROOT / ".hub" / "project.schema.json", tmp / ".hub" / "project.schema.json")
    for anchor in SCHEMA["x-hub"]["exempt_files"]:
        p = tmp / anchor
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Prose anchor\n\nNo frontmatter here.\n", encoding="utf-8")
    for rel, content in entities:
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, dict):
            content = "---\n" + yaml.safe_dump(content, sort_keys=False) + "---\n\n# Body\n"
        p.write_text(content, encoding="utf-8")
    if project_yaml is not None:
        (tmp / ".hub" / "project.yaml").write_text(project_yaml, encoding="utf-8")


def base_entities(cmp_extra=None, epc_extra=None, str_extra=None, ver_extra=None):
    return [
        ent("SYS-001", "approved"),
        rev_ok(900, "SYS-001", "context"),
        ent("CMP-001", "approved", {"parent": ["SYS-001"]}, **(cmp_extra or {})),
        rev_ok(901, "CMP-001", "logical"),
        ent("EPC-001", "ready", {"implements": ["CMP-001"]}, **(epc_extra or {})),
        rev_ok(902, "EPC-001", "execution"),
        ent("STR-001", "ready", {"parent": ["EPC-001"], "implements": ["CMP-001"]}, **(str_extra or {})),
        rev_ok(903, "STR-001", "execution"),
        ent("VER-001", "ready", {"parent": ["EPC-001"]}, **(ver_extra or {})),
        rev_ok(904, "VER-001", "execution"),
    ]


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok or not detail else f"\n      {detail}"))
    return ok


def run_cmd(cmd, tmp, *args):
    return subprocess.run([*cmd, "--root", str(tmp), *args], check=False, capture_output=True, text=True)


def main():
    results = []

    def case(name, ok, detail=""):
        results.append(check(name, ok, detail))

    # 1. project.schema.json is valid Draft 2020-12 JSON Schema
    try:
        Draft202012Validator.check_schema(PROJECT_SCHEMA)
        case("project.schema.json is a valid Draft 2020-12 schema", True)
    except SchemaError as exc:
        case("project.schema.json is a valid Draft 2020-12 schema", False, str(exc))

    # 2. .hub/templates/project.yaml is valid YAML, clean whitespace, and passes project.schema.json
    tmpl_path = ROOT / ".hub" / "templates" / "project.yaml"
    tmpl_text = tmpl_path.read_text(encoding="utf-8")
    no_trailing = all(line == line.rstrip(" \t") for line in tmpl_text.splitlines())
    ends_nl = tmpl_text.endswith("\n")
    tmpl_doc = yaml.load(tmpl_text, Loader=UniqueKeyLoader)
    tmpl_errs = list(Draft202012Validator(PROJECT_SCHEMA).iter_errors(tmpl_doc))
    case(
        ".hub/templates/project.yaml is valid YAML and passes project.schema.json",
        no_trailing and ends_nl and isinstance(tmpl_doc, dict) and not tmpl_errs,
        f"trailing={not no_trailing} ends_nl={ends_nl} errs={[e.message for e in tmpl_errs]}",
    )

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "hub"

        # 3. Valid .hub/project.yaml + entities declaring repos pass validate.py (normal & --strict)
        entities = base_entities(
            cmp_extra={"repos": ["billing-api"]},
            epc_extra={"repos": ["billing-api", "web-app"]},
            str_extra={"repos": ["billing-api"]},
            ver_extra={"repos": ["billing-api"]},
        )
        build_hub(tmp, entities, project_yaml=VALID_PROJECT_YAML)
        errs, warns, _ = validate(tmp)
        case("valid project.yaml + entity repos passes validate()", not errs and not warns, f"errs={errs} warns={warns}")
        proc_strict = run_cmd(VALIDATE_CMD, tmp, "--strict")
        case("valid project.yaml + entity repos passes validate.py --strict", proc_strict.returncode == 0, proc_strict.stderr)

        # 4. build_index.py surfaces entity repos and top-level project/repos in .hub/graph.json
        gen = run_cmd(BUILD_INDEX_CMD, tmp)
        graph = json.loads((tmp / ".hub" / "graph.json").read_text(encoding="utf-8")) if gen.returncode == 0 else {}
        case("build_index.py succeeds with project.yaml", gen.returncode == 0, gen.stderr)
        case(
            "graph.json includes top-level project and sorted repos",
            graph.get("project") == "Billing Platform"
            and list(graph.get("repos", {}).keys()) == ["billing-api", "web-app"]
            and graph["repos"]["billing-api"]["url"] == "https://github.com/org/billing-api",
            str(graph.get("repos")),
        )
        case(
            "graph.json surfaces repos on CMP/EPC/STR/VER and omits on SYS",
            graph.get("entities", {}).get("CMP-001", {}).get("repos") == ["billing-api"]
            and graph.get("entities", {}).get("EPC-001", {}).get("repos") == ["billing-api", "web-app"]
            and graph.get("entities", {}).get("STR-001", {}).get("repos") == ["billing-api"]
            and graph.get("entities", {}).get("VER-001", {}).get("repos") == ["billing-api"]
            and "repos" not in graph.get("entities", {}).get("SYS-001", {}),
            str({k: v.get("repos") for k, v in graph.get("entities", {}).items()}),
        )
        fresh = run_cmd(BUILD_INDEX_CMD, tmp, "--check")
        case("build_index.py --check passes when project.yaml and graph.json match", fresh.returncode == 0, fresh.stderr)
        (tmp / ".hub" / "project.yaml").write_text(
            VALID_PROJECT_YAML.replace("Billing Platform", "Billing Platform v2"), encoding="utf-8"
        )
        stale = run_cmd(BUILD_INDEX_CMD, tmp, "--check")
        case("build_index.py --check detects project.yaml change", stale.returncode == 1 and "graph.json" in stale.stderr, stale.stderr)

        # 5. Minimal project.yaml (no optional project/default_branch/description, SSH url)
        minimal_yaml = 'repos:\n  core-1:\n    url: "git@github.com:org/core-1.git"\n'
        build_hub(tmp, base_entities(cmp_extra={"repos": ["core-1"]}), project_yaml=minimal_yaml)
        errs, warns, _ = validate(tmp)
        case("minimal project.yaml with SSH URL passes validate()", not errs and not warns, f"errs={errs} warns={warns}")
        gen = run_cmd(BUILD_INDEX_CMD, tmp)
        graph = json.loads((tmp / ".hub" / "graph.json").read_text(encoding="utf-8")) if gen.returncode == 0 else {}
        case(
            "minimal project.yaml omits top-level project key in graph.json",
            gen.returncode == 0 and "project" not in graph and list(graph.get("repos", {}).keys()) == ["core-1"],
            str(list(graph.keys())),
        )

        # 6. Hub without .hub/project.yaml and without repos: passes with unchanged graph.json structure
        build_hub(tmp, base_entities(), project_yaml=None)
        errs, warns, _ = validate(tmp)
        case("hub without project.yaml or repos passes validate()", not errs and not warns, f"errs={errs} warns={warns}")
        gen = run_cmd(BUILD_INDEX_CMD, tmp)
        graph = json.loads((tmp / ".hub" / "graph.json").read_text(encoding="utf-8")) if gen.returncode == 0 else {}
        case(
            "graph.json without project.yaml has only top-level entities and no node repos",
            gen.returncode == 0
            and list(graph.keys()) == ["entities"]
            and all("repos" not in node for node in graph["entities"].values()),
            str(list(graph.keys())),
        )

        # 7. Entity declaring repos when .hub/project.yaml does not exist fails validation
        build_hub(tmp, base_entities(cmp_extra={"repos": ["billing-api"]}), project_yaml=None)
        errs, warns, _ = validate(tmp)
        case(
            "entity repos without project.yaml fails validation",
            len(errs) == 1 and ".hub/project.yaml does not exist" in errs[0] and not warns,
            f"errs={errs} warns={warns}",
        )

        # 8. Entity declaring unknown repo alias fails validation
        build_hub(tmp, base_entities(str_extra={"repos": ["unknown-repo"]}), project_yaml=VALID_PROJECT_YAML)
        errs, warns, _ = validate(tmp)
        case(
            "entity with unknown repo alias fails validation",
            len(errs) == 1 and "Unknown repo alias 'unknown-repo'" in errs[0] and not warns,
            f"errs={errs} warns={warns}",
        )

        # 9. child_repos_within_epic warning rule
        build_hub(
            tmp,
            base_entities(epc_extra={"repos": ["billing-api"]}, str_extra={"repos": ["web-app"]}),
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, warns, _ = validate(tmp)
        case(
            "STR repo outside parent EPC repos produces warning only",
            not errs and len(warns) == 1 and "'web-app'" in warns[0] and "EPC-001" in warns[0],
            f"errs={errs} warns={warns}",
        )
        proc_norm = run_cmd(VALIDATE_CMD, tmp)
        proc_strict = run_cmd(VALIDATE_CMD, tmp, "--strict")
        case(
            "child_repos_within_epic warning exits 0 normally and 1 with --strict",
            proc_norm.returncode == 0 and proc_strict.returncode == 1,
            f"norm={proc_norm.returncode} strict={proc_strict.returncode}",
        )

        # Unknown repo on STR under EPC with repos: only error, no redundant child_repos_within_epic warning
        build_hub(
            tmp,
            base_entities(epc_extra={"repos": ["billing-api"]}, str_extra={"repos": ["unknown-repo"]}),
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, warns, _ = validate(tmp)
        case(
            "unknown STR repo does not emit redundant child_repos_within_epic warning",
            len(errs) == 1 and "Unknown repo alias 'unknown-repo'" in errs[0] and not warns,
            f"errs={errs} warns={warns}",
        )

        # VER repo outside parent EPC repos also warns
        build_hub(
            tmp,
            base_entities(epc_extra={"repos": ["billing-api"]}, ver_extra={"repos": ["web-app"]}),
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, warns, _ = validate(tmp)
        case(
            "VER repo outside parent EPC repos produces warning",
            not errs and len(warns) == 1 and "'web-app'" in warns[0] and "EPC-001" in warns[0],
            f"errs={errs} warns={warns}",
        )

        # Retired child STR/VER with repo dropped from parent EPC emits 0 warnings
        retired_child_entities = [
            ent("SYS-001", "approved"),
            rev_ok(900, "SYS-001", "context"),
            ent("CMP-001", "approved", {"parent": ["SYS-001"]}, repos=["billing-api"]),
            rev_ok(901, "CMP-001", "logical"),
            ent("EPC-001", "ready", {"implements": ["CMP-001"]}, repos=["billing-api"]),
            rev_ok(902, "EPC-001", "execution"),
            ent("STR-001", "deprecated", {"parent": ["EPC-001"], "implements": ["CMP-001"]}, repos=["web-app"]),
            ent("VER-001", "deprecated", {"parent": ["EPC-001"]}, repos=["web-app"]),
        ]
        build_hub(tmp, retired_child_entities, project_yaml=VALID_PROJECT_YAML)
        errs, warns, _ = validate(tmp)
        case(
            "retired child STR/VER with dropped repo produces 0 warnings",
            not errs and not warns,
            f"errs={errs} warns={warns}",
        )

        # Retired parent EPC with draft child STR naming another repo emits no child_repos_within_epic warning
        retired_epc_entities = [
            ent("SYS-001", "approved"),
            rev_ok(900, "SYS-001", "context"),
            ent("CMP-001", "approved", {"parent": ["SYS-001"]}, repos=["billing-api"]),
            rev_ok(901, "CMP-001", "logical"),
            ent("EPC-001", "deprecated", {"implements": ["CMP-001"]}, repos=["billing-api"]),
            ent("STR-001", "draft", {"parent": ["EPC-001"], "implements": ["CMP-001"]}, repos=["web-app"]),
        ]
        build_hub(tmp, retired_epc_entities, project_yaml=VALID_PROJECT_YAML)
        errs, warns, _ = validate(tmp)
        case(
            "retired parent EPC exempts child_repos_within_epic warning",
            not errs and not any("not listed on parent" in w for w in warns),
            f"errs={errs} warns={warns}",
        )

        # Partial declaration: EPC omits repos while child STR/VER declares repos -> 0 warnings
        build_hub(
            tmp,
            base_entities(str_extra={"repos": ["web-app"]}, ver_extra={"repos": ["billing-api"]}),
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, warns, _ = validate(tmp)
        case(
            "EPC omitting repos while child STR/VER declare repos produces 0 warnings",
            not errs and not warns,
            f"errs={errs} warns={warns}",
        )

        # Partial declaration: EPC declares repos while child STR/VER omit repos -> 0 warnings
        build_hub(
            tmp,
            base_entities(epc_extra={"repos": ["billing-api"]}),
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, warns, _ = validate(tmp)
        case(
            "EPC declaring repos while child STR/VER omit repos produces 0 warnings",
            not errs and not warns,
            f"errs={errs} warns={warns}",
        )

        # 10. Invalid .hub/project.yaml cases
        invalid_projects = [
            (
                "bad repo alias (uppercase & underscore)",
                'repos:\n  Billing_API:\n    url: "https://github.com/org/billing-api"\n',
                "Billing_API",
            ),
            (
                "bad repo alias (leading hyphen)",
                'repos:\n  -billing:\n    url: "https://github.com/org/billing-api"\n',
                "-billing",
            ),
            (
                "missing required url",
                'repos:\n  billing-api:\n    default_branch: "main"\n',
                "'url' is a required property",
            ),
            (
                "url containing whitespace",
                'repos:\n  billing-api:\n    url: "https://github.com/org/my repo"\n',
                "billing-api.url",
            ),
            (
                "placeholder url (TODO)",
                'repos:\n  billing-api:\n    url: "TODO"\n',
                "billing-api.url",
            ),
            (
                "non-URL string (not-a-url)",
                'repos:\n  billing-api:\n    url: "not-a-url"\n',
                "billing-api.url",
            ),
            (
                "incomplete scheme url",
                'repos:\n  billing-api:\n    url: "https://"\n',
                "billing-api.url",
            ),
            (
                "incomplete SCP SSH url",
                'repos:\n  billing-api:\n    url: "git@github.com:"\n',
                "billing-api.url",
            ),
            (
                "unknown property on repo entry",
                'repos:\n  billing-api:\n    url: "https://github.com/org/billing-api"\n    owner: "@team"\n',
                "owner",
            ),
            (
                "unknown top-level property",
                'project: "Billing"\nrepos: {}\nextra: 1\n',
                "extra",
            ),
            (
                "missing required repos key",
                'project: "Billing"\n',
                "'repos' is a required property",
            ),
            (
                "repos is null",
                'project: "Billing"\nrepos:\n',
                "None is not of type 'object'",
            ),
            (
                "empty project.yaml (not a mapping)",
                "# comment only\n",
                "Must be a YAML mapping",
            ),
            (
                "duplicate top-level YAML key",
                'project: "A"\nproject: "B"\nrepos: {}\n',
                "found duplicate key 'project'",
            ),
            (
                "duplicate repo alias YAML key",
                'repos:\n  billing-api:\n    url: "https://github.com/org/a"\n  billing-api:\n    url: "https://github.com/org/b"\n',
                "found duplicate key 'billing-api'",
            ),
            (
                "non-string repo alias key",
                'repos:\n  123:\n    url: "https://github.com/org/a"\n',
                "must be a string",
            ),
            (
                "invalid YAML syntax",
                "repos:\n  billing-api: [unclosed\n",
                "YAML parse error",
            ),
        ]
        for label, bad_yaml, needle in invalid_projects:
            build_hub(tmp, base_entities(), project_yaml=bad_yaml)
            errs, warns, _ = validate(tmp)
            case(
                f"invalid project.yaml ({label}) fails validation",
                len(errs) >= 1 and any(needle in e for e in errs) and not warns,
                f"wanted {needle!r}; errs={errs} warns={warns}",
            )

        # Missing project.schema.json when project.yaml exists fails clearly
        build_hub(tmp, base_entities(), project_yaml=VALID_PROJECT_YAML, include_project_schema=False)
        errs, warns, _ = validate(tmp)
        case(
            "missing project.schema.json when project.yaml exists fails clearly",
            len(errs) == 1 and ".hub/project.schema.json" in errs[0],
            f"errs={errs}",
        )

        # External root using --schema resolves project.schema.json beside --schema without duplicating schemas
        ext = Path(d) / "external-hub"
        build_hub(
            ext,
            base_entities(cmp_extra={"repos": ["billing-api"]}, epc_extra={"repos": ["billing-api"]}),
            project_yaml=VALID_PROJECT_YAML,
            include_project_schema=False,
        )
        (ext / ".hub" / "schema.json").unlink()
        root_schema = ROOT / ".hub" / "schema.json"
        proc_ext_ok = run_cmd(VALIDATE_CMD, ext, "--strict", "--schema", str(root_schema))
        case(
            "external root with --schema resolves project.schema.json beside --schema",
            proc_ext_ok.returncode == 0,
            proc_ext_ok.stderr,
        )
        proc_ext_idx = run_cmd(BUILD_INDEX_CMD, ext, "--schema", str(root_schema))
        ext_graph = json.loads((ext / ".hub" / "graph.json").read_text(encoding="utf-8")) if proc_ext_idx.returncode == 0 else {}
        case(
            "build_index.py with --schema surfaces project/repos for external root",
            proc_ext_idx.returncode == 0
            and ext_graph.get("project") == "Billing Platform"
            and ext_graph.get("entities", {}).get("CMP-001", {}).get("repos") == ["billing-api"],
            proc_ext_idx.stderr,
        )
        (ext / ".hub" / "project.yaml").write_text('repos:\n  billing-api:\n    url: "TODO"\n', encoding="utf-8")
        proc_ext_bad = run_cmd(VALIDATE_CMD, ext, "--schema", str(root_schema))
        case(
            "external root with --schema enforces project.schema.json on invalid project.yaml",
            proc_ext_bad.returncode == 1 and "billing-api.url" in proc_ext_bad.stderr,
            proc_ext_bad.stderr,
        )

        # build_index.py exits 1 cleanly when project.yaml has duplicate keys
        build_hub(
            tmp,
            base_entities(),
            project_yaml='project: "A"\nproject: "B"\nrepos: {}\n',
        )
        proc_idx = run_cmd(BUILD_INDEX_CMD, tmp)
        case(
            "build_index.py exits 1 on duplicate keys in project.yaml",
            proc_idx.returncode == 1 and "found duplicate key" in proc_idx.stderr,
            proc_idx.stderr,
        )

        # build_index.py exits 1 cleanly when project.yaml omits repos or has invalid repo entry
        build_hub(tmp, base_entities(), project_yaml='project: "Billing"\n')
        proc_idx = run_cmd(BUILD_INDEX_CMD, tmp)
        case(
            "build_index.py exits 1 when project.yaml omits repos",
            proc_idx.returncode == 1 and "'repos' must be a mapping" in proc_idx.stderr,
            proc_idx.stderr,
        )

        build_hub(tmp, base_entities(), project_yaml='repos:\n  billing-api: "https://github.com/org/a"\n')
        proc_idx = run_cmd(BUILD_INDEX_CMD, tmp)
        case(
            "build_index.py exits 1 when repo entry is not a mapping",
            proc_idx.returncode == 1 and "must be a string-keyed mapping" in proc_idx.stderr,
            proc_idx.stderr,
        )

        # build_index.py exits 1 cleanly without traceback on unquoted YAML date in project.yaml
        build_hub(
            tmp,
            base_entities(),
            project_yaml='repos:\n  billing-api:\n    url: "https://github.com/org/a"\n    default_branch: 2026-12-04\n',
        )
        proc_idx = run_cmd(BUILD_INDEX_CMD, tmp)
        case(
            "build_index.py exits 1 cleanly on unquoted YAML date in project.yaml",
            proc_idx.returncode == 1
            and "ERROR:" in proc_idx.stderr
            and "Traceback" not in proc_idx.stderr,
            proc_idx.stderr,
        )

        # 11. Frontmatter schema rejects empty repos and repos on disallowed types via validate.py
        build_hub(tmp, base_entities(cmp_extra={"repos": []}), project_yaml=VALID_PROJECT_YAML)
        errs, _, _ = validate(tmp)
        case(
            "validate.py rejects empty repos array on CMP without unevaluatedProperties echo",
            len(errs) == 1 and "[repos]" in errs[0] and "non-empty" in errs[0],
            f"errs={errs}",
        )

        # Valid repos + invalid status on CMP reports only [status], no misleading repos unexpected echo
        bad_status_entities = [
            ent("SYS-001", "approved"),
            rev_ok(900, "SYS-001", "context"),
            ent("CMP-001", "bogus", {"parent": ["SYS-001"]}, repos=["billing-api"]),
        ]
        build_hub(tmp, bad_status_entities, project_yaml=VALID_PROJECT_YAML)
        errs, _, _ = validate(tmp)
        case(
            "validate.py suppresses spurious unevaluatedProperties echo for valid repos on invalid CMP",
            len(errs) == 1 and "[status]" in errs[0] and "repos" not in errs[0],
            f"errs={errs}",
        )

        # Valid repos + invalid status + real unknown property still reports the unknown property
        bad_status_and_unknown = [
            ent("SYS-001", "approved"),
            rev_ok(900, "SYS-001", "context"),
            ent("CMP-001", "bogus", {"parent": ["SYS-001"]}, repos=["billing-api"], priority="high"),
        ]
        build_hub(tmp, bad_status_and_unknown, project_yaml=VALID_PROJECT_YAML)
        errs, _, _ = validate(tmp)
        case(
            "validate.py still reports real unknown property alongside valid repos and invalid status",
            len(errs) == 2 and any("[status]" in e for e in errs) and any("priority" in e for e in errs),
            f"errs={errs}",
        )

        build_hub(
            tmp,
            base_entities() + [ent("NFR-001", "draft", repos=["billing-api"])],
            project_yaml=VALID_PROJECT_YAML,
        )
        errs, _, _ = validate(tmp)
        case(
            "validate.py rejects repos on disallowed entity type (NFR)",
            len(errs) == 1 and "repos" in errs[0],
            f"errs={errs}",
        )

    passed = sum(results)
    print(f"\n{passed}/{len(results)} as expected")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
