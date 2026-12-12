#!/usr/bin/env python3
"""End-to-end tests for the installable `design-hub` CLI and thin external design hubs.

Exercises init, validate, validate --strict, index --check, new, renumber, check-diff,
and sync inside fresh temporary hubs that have NO scripts/, NO .hub/schema.json, and NO
.hub/templates/. Also checks local override precedence, reusable workflow YAML validity,
and setuptools asset bundling.

Run: python3 tests/test_cli.py
Exits 1 if any case does not give the expected result.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from design_hub import __version__, github_setup
from design_hub import assets as assets_mod
from design_hub.assets import (
    list_template_assets,
    load_schema,
    managed_files,
    read_asset_bytes,
)
from design_hub.sync import template_override_drift
from design_hub.validate import parse_frontmatter

results: list[bool] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"      {detail}")


def _cli_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "DESIGN_HUB_ALLOW_APPROVED_EDIT"}
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{SRC}{os.pathsep}{existing}" if existing else str(SRC)
    return env


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "design_hub", *args],
        cwd=cwd,
        env=_cli_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        [
            "git",
            "-c",
            "user.name=tester",
            "-c",
            "user.email=tester@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc


def snapshot_paths(root: Path, rels: list[str]) -> dict[str, bytes]:
    snap: dict[str, bytes] = {}
    for rel in rels:
        p = root / rel
        if p.is_file():
            snap[rel] = p.read_bytes()
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file():
                    snap[child.relative_to(root).as_posix()] = child.read_bytes()
    return snap


def main() -> int:
    # 1. Version and help output
    ver = run_cli("--version")
    check("CLI --version prints design-hub version", ver.returncode == 0 and f"design-hub {__version__}" in ver.stdout,
          ver.stdout + ver.stderr)
    hlp = run_cli("--help")
    expected_cmds = ("init", "sync", "github-setup", "validate", "index", "new", "renumber", "check-diff")
    check("CLI --help lists all subcommands", hlp.returncode == 0 and all(c in hlp.stdout for c in expected_cmds),
          hlp.stdout + hlp.stderr)

    # Check installed console script entrypoint if present in this interpreter's bin dir
    console_script = Path(sys.executable).parent / "design-hub"
    if console_script.is_file():
        cs_ver = subprocess.run([str(console_script), "--version"], capture_output=True, text=True, check=False)
        check("installed console script `design-hub --version` works",
              cs_ver.returncode == 0 and f"design-hub {__version__}" in cs_ver.stdout,
              cs_ver.stdout + cs_ver.stderr)

    # 1b. Version parity across pyproject.toml, setup.py, and design_hub.__version__
    pyproject_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    setup_text = (ROOT / "setup.py").read_text(encoding="utf-8")
    pyproject_ver = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE)
    setup_ver = re.search(r'^\s*version\s*=\s*"([^"]+)"', setup_text, re.MULTILINE)
    check(
        "version parity across pyproject.toml, setup.py, and design_hub.__version__",
        pyproject_ver is not None
        and setup_ver is not None
        and pyproject_ver.group(1) == __version__
        and setup_ver.group(1) == __version__,
        f"pyproject={pyproject_ver and pyproject_ver.group(1)!r} "
        f"setup={setup_ver and setup_ver.group(1)!r} __version__={__version__!r}",
    )

    # 2. Reusable workflow YAML validity, required inputs, and fail-fast install step
    reusable_path = ROOT / ".github" / "workflows" / "validate-hub.yml"
    reusable = yaml.safe_load(reusable_path.read_text(encoding="utf-8"))
    # PyYAML 1.1 loads bare `on:` as boolean True
    on_block = reusable.get("on", reusable.get(True, {}))
    wc_inputs = on_block.get("workflow_call", {}).get("inputs", {})
    install_step = next(
        s for s in reusable["jobs"]["validate"]["steps"] if s.get("name") == "Install design-hub CLI"
    )
    check(
        "reusable workflow defines required workflow_call inputs",
        {"python-version", "strict", "framework-ref", "allow-approved-edit-label", "run-diff-guard"}.issubset(
            set(wc_inputs)
        )
        and wc_inputs["python-version"]["default"] == "3.12"
        and wc_inputs["strict"]["default"] is False
        and wc_inputs["framework-ref"]["default"] == "main"
        and wc_inputs["allow-approved-edit-label"]["default"] == "allow-approved-edit"
        and wc_inputs["run-diff-guard"]["default"] is True,
        str(wc_inputs),
    )
    check(
        "reusable workflow install step fails fast without GITHUB_REPOSITORY fallback",
        "GITHUB_REPOSITORY" not in install_step["run"] and "exit 1" in install_step["run"],
        install_step["run"],
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        hub = Path(tmpdir) / "acme-hub"

        # 3. `design-hub init` creates a thin hub with NO scripts/, NO .hub/schema.json, NO .hub/templates/
        init_proc = run_cli(
            "init",
            str(hub),
            "--project",
            "Acme Commerce",
            "--owner",
            "@acme/arch",
            "--framework-repo",
            "acme-org/design-hub-framework",
            "--ref",
            "v1.2.3",
        )
        check("design-hub init succeeds", init_proc.returncode == 0, init_proc.stdout + init_proc.stderr)
        check("thin hub has NO scripts/ directory", not (hub / "scripts").exists())
        check("thin hub has NO .hub/schema.json", not (hub / ".hub" / "schema.json").exists())
        check("thin hub has NO .hub/templates/ directory", not (hub / ".hub" / "templates").exists())

        schema = load_schema(None)
        expected_dirs = [info["path"] for info in schema["x-hub"]["types"].values() if "path" in info]
        missing_dirs = [d for d in expected_dirs if not (hub / d / ".gitkeep").is_file()]
        check("thin hub creates all canonical design/ folders with .gitkeep", not missing_dirs, str(missing_dirs))

        glossary = (hub / "design" / "00-foundations" / "glossary.md").read_text(encoding="utf-8")
        conceptual = (hub / "design" / "01-context" / "conceptual-domain.md").read_text(encoding="utf-8")
        sys_doc = hub / "design" / "01-context" / "system-context.md"
        sys_fm, sys_err = parse_frontmatter(sys_doc)
        check(
            "starter docs are domain-neutral and use --project/--owner",
            "Acme Commerce" in glossary
            and "Invoice" not in glossary
            and "Acme Commerce" in conceptual
            and "Invoice" not in conceptual
            and sys_err is None
            and sys_fm is not None
            and sys_fm["id"] == "SYS-001"
            and sys_fm["title"] == "Acme Commerce"
            and sys_fm["status"] == "draft"
            and sys_fm["owner"] == "@acme/arch",
            f"err={sys_err} fm={sys_fm}",
        )

        counters = json.loads((hub / ".hub" / "counters.json").read_text(encoding="utf-8"))
        check("thin hub initializes empty .hub/counters.json", counters == {}, str(counters))

        meta = json.loads((hub / ".hub" / "framework.json").read_text(encoding="utf-8"))
        check(
            "thin hub writes .hub/framework.json with version, ref, and managed_files",
            meta["version"] == __version__
            and meta["framework_repo"] == "acme-org/design-hub-framework"
            and meta["framework_ref"] == "v1.2.3"
            and meta["managed_files"] == managed_files(),
            str(meta),
        )

        caller_wf_text = (hub / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        caller_wf = yaml.safe_load(caller_wf_text)
        check(
            "thin hub CI caller workflow targets pinned reusable workflow without strict by default",
            caller_wf["jobs"]["validate"]["uses"]
            == "acme-org/design-hub-framework/.github/workflows/validate-hub.yml@v1.2.3"
            and "strict" not in caller_wf["jobs"]["validate"]["with"],
            caller_wf_text,
        )

        # Verify init --strict renders strict: true in generated workflow
        strict_hub = Path(tmpdir) / "strict-hub"
        strict_init = run_cli(
            "init",
            str(strict_hub),
            "--project",
            "Strict Project",
            "--owner",
            "@strict/team",
            "--framework-repo",
            "acme-org/design-hub-framework",
            "--ref",
            "v1.2.3",
            "--strict",
        )
        strict_wf = yaml.safe_load((strict_hub / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
        check(
            "design-hub init --strict renders strict: true in CI workflow",
            strict_init.returncode == 0 and strict_wf["jobs"]["validate"]["with"].get("strict") is True,
            strict_init.stdout + strict_init.stderr + str(strict_wf),
        )

        # Verify init creates .github/CODEOWNERS (with --owner) and .github/PULL_REQUEST_TEMPLATE.md
        codeowners_text = (hub / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        expected_codeowners_lines = (
            "/design/00-foundations/ @acme/arch",
            "/design/01-context/ @acme/arch",
            "/.hub/project.yaml @acme/arch",
            "/.github/ @acme/arch",
            "/AGENTS.md @acme/arch",
            "/CLAUDE.md @acme/arch",
            "/skills/ @acme/arch",
        )
        check(
            "design-hub init creates .github/CODEOWNERS with --owner on protected paths",
            all(line in codeowners_text for line in expected_codeowners_lines) and "TODO:" not in codeowners_text,
            codeowners_text,
        )
        default_owner_hub = Path(tmpdir) / "default-owner-hub"
        def_init = run_cli("init", str(default_owner_hub), "--project", "Default Owner")
        def_codeowners = (default_owner_hub / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        check(
            "design-hub init with default @handle adds placeholder reminder in .github/CODEOWNERS",
            def_init.returncode == 0 and "/design/00-foundations/ @handle" in def_codeowners and "@handle" in def_codeowners and "TODO:" in def_codeowners,
            def_codeowners,
        )
        pr_tpl_path = hub / ".github" / "PULL_REQUEST_TEMPLATE.md"
        check(
            "design-hub init bundles .github/PULL_REQUEST_TEMPLATE.md matching framework asset",
            pr_tpl_path.is_file() and pr_tpl_path.read_bytes() == read_asset_bytes(".github/PULL_REQUEST_TEMPLATE.md"),
        )

        req_text = (hub / "requirements-hub.txt").read_text(encoding="utf-8")
        check(
            "thin hub requirements-hub.txt pins framework git ref",
            "design-hub @ git+https://github.com/acme-org/design-hub-framework.git@v1.2.3" in req_text,
            req_text,
        )

        gitattrs = (hub / ".gitattributes").read_text(encoding="utf-8")
        check(
            "thin hub .gitattributes marks generated files linguist-generated",
            "INDEX.md linguist-generated=true" in gitattrs
            and ".hub/graph.json linguist-generated=true" in gitattrs
            and ".hub/counters.json linguist-generated=true" in gitattrs,
            gitattrs,
        )

        makefile_text = (hub / "Makefile").read_text(encoding="utf-8")
        check(
            "thin hub Makefile delegates to design-hub CLI",
            all(
                tok in makefile_text
                for tok in (
                    "$(DESIGN_HUB) validate",
                    "$(DESIGN_HUB) index",
                    "$(DESIGN_HUB) new",
                    "$(DESIGN_HUB) renumber",
                    "$(DESIGN_HUB) check-diff",
                    "$(DESIGN_HUB) sync",
                    "--templates",
                    "--strict-templates",
                    "$(DESIGN_HUB) github-setup",
                    ".github/PULL_REQUEST_TEMPLATE.md",
                )
            ),
            makefile_text,
        )

        # Refuses overwrite without --force, succeeds with --force
        refused = run_cli("init", str(hub), "--project", "Overwrite Attempt")
        check("init refuses existing design/ without --force",
              refused.returncode == 1 and "--force" in refused.stderr,
              refused.stdout + refused.stderr)
        forced = run_cli("init", str(hub), "--project", "Acme Commerce", "--owner", "@acme/arch", "--force")
        check("init succeeds on existing design/ with --force", forced.returncode == 0, forced.stdout + forced.stderr)

        # Refuses overwriting non-design target files (including .github/CODEOWNERS and PR template)
        preexisting_dir = Path(tmpdir) / "preexisting-files"
        (preexisting_dir / ".github").mkdir(parents=True)
        (preexisting_dir / "Makefile").write_text("# custom makefile\n", encoding="utf-8")
        (preexisting_dir / "AGENTS.md").write_text("# custom agents\n", encoding="utf-8")
        (preexisting_dir / ".github" / "CODEOWNERS").write_text("* @custom-owner\n", encoding="utf-8")
        (preexisting_dir / ".github" / "PULL_REQUEST_TEMPLATE.md").write_text("## Custom PR\n", encoding="utf-8")
        refused_files = run_cli("init", str(preexisting_dir), "--project", "Collision Test")
        check(
            "init refuses to overwrite existing Makefile/AGENTS.md/CODEOWNERS/PR template without --force",
            refused_files.returncode == 1
            and "Makefile" in refused_files.stderr
            and "AGENTS.md" in refused_files.stderr
            and ".github/CODEOWNERS" in refused_files.stderr
            and ".github/PULL_REQUEST_TEMPLATE.md" in refused_files.stderr
            and (preexisting_dir / "Makefile").read_text(encoding="utf-8") == "# custom makefile\n"
            and (preexisting_dir / "AGENTS.md").read_text(encoding="utf-8") == "# custom agents\n"
            and (preexisting_dir / ".github" / "CODEOWNERS").read_text(encoding="utf-8") == "* @custom-owner\n"
            and (preexisting_dir / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8") == "## Custom PR\n",
            refused_files.stdout + refused_files.stderr,
        )

        # Input validation for --framework-repo and --ref
        for bad_repo in ("not-a-repo", "owner/repo;echo", "a/b/c", "../evil", "owner/.."):
            r = run_cli("init", str(Path(tmpdir) / "bad-repo-hub"), "--framework-repo", bad_repo)
            check(f"init rejects invalid --framework-repo {bad_repo!r}",
                  r.returncode == 1 and "--framework-repo" in r.stderr,
                  r.stdout + r.stderr)
        for bad_ref in ('v1.0"evil', "v1.0'evil", "v1 0", "v1\n0", "v1\\0"):
            r = run_cli("init", str(Path(tmpdir) / "bad-ref-hub"), "--ref", bad_ref)
            check(f"init rejects invalid --ref {bad_ref!r}",
                  r.returncode == 1 and "--ref" in r.stderr,
                  r.stdout + r.stderr)

        # 4. Validate, validate --strict, index --check, sync --check on fresh thin hub
        v = run_cli("validate", "--root", str(hub))
        vs = run_cli("validate", "--root", str(hub), "--strict")
        ic = run_cli("index", "--root", str(hub), "--check")
        sc = run_cli("sync", "--root", str(hub), "--check")
        check("fresh thin hub passes design-hub validate", v.returncode == 0, v.stdout + v.stderr)
        check("fresh thin hub passes design-hub validate --strict", vs.returncode == 0, vs.stdout + vs.stderr)
        check("fresh thin hub passes design-hub index --check", ic.returncode == 0, ic.stdout + ic.stderr)
        check("fresh thin hub passes design-hub sync --check", sc.returncode == 0, sc.stdout + sc.stderr)
        check("fresh thin hub (no .hub/templates/) reports no template override drift",
              "NOTE:" not in sc.stderr and template_override_drift(hub) == ([], []), sc.stderr)

        # Also test default --root (cwd) when invoked inside the thin hub
        v_cwd = run_cli("validate", cwd=hub)
        check("design-hub validate defaults --root to cwd", v_cwd.returncode == 0, v_cwd.stdout + v_cwd.stderr)

        # Markdown lint the freshly initialized thin hub if markdownlint-cli2 is installed
        if shutil.which("markdownlint-cli2"):
            ml = subprocess.run(
                [
                    "markdownlint-cli2",
                    "--config",
                    ".markdownlint.json",
                    "*.md",
                    "design/**/*.md",
                    "skills/**/*.md",
                    ".github/PULL_REQUEST_TEMPLATE.md",
                ],
                cwd=hub,
                capture_output=True,
                text=True,
                check=False,
            )
            check("fresh thin hub passes markdownlint-cli2", ml.returncode == 0, ml.stdout + ml.stderr)

        # 5. `design-hub new` on thin hub (no local schema or templates)
        n1 = run_cli("new", "--root", str(hub), "--type", "cmp", "--title", "Order Service", "--owner", "@orders", "--parent", "SYS-001")
        n2 = run_cli("new", "--root", str(hub), "--type", "ctr", "--title", "Order API", "--owner", "@orders", "--parent", "SYS-001")
        n3 = run_cli("new", "--root", str(hub), "--type", "rev", "--title", "Review Order Service", "--target", "CMP-001")
        check("design-hub new scaffolds CMP/CTR/REV on thin hub",
              n1.returncode == 0 and n2.returncode == 0 and n3.returncode == 0
              and (hub / "design/02-logical/components/CMP-001-order-service.md").is_file()
              and (hub / "design/02-logical/contracts/CTR-001-order-api.md").is_file()
              and (hub / "design/governance/reviews/REV-001-review-order-service.md").is_file(),
              n1.stderr + n2.stderr + n3.stderr)
        rev_fm, _ = parse_frontmatter(hub / "design/governance/reviews/REV-001-review-order-service.md")
        rev_text = (hub / "design/governance/reviews/REV-001-review-order-service.md").read_text(encoding="utf-8")
        check("thin hub REV scaffold comes from the bundled template, with Deferred to Lower Altitude",
              "## Deferred to Lower Altitude" in rev_text
              and "- **[D1]**" in rev_text
              and "| D1 | Deferred |" in rev_text,
              rev_text)
        check("design-hub new derives REV altitude from target on thin hub",
              rev_fm is not None and rev_fm["altitude"] == "logical", str(rev_fm))
        check("thin hub validates and index is fresh after `design-hub new`",
              run_cli("validate", "--root", str(hub)).returncode == 0
              and run_cli("index", "--root", str(hub), "--check").returncode == 0)

        # 6. `design-hub renumber` on thin hub
        dry = run_cli("renumber", "--root", str(hub), "--old", "CMP-001", "--new", "CMP-005", "--dry-run")
        check("design-hub renumber --dry-run succeeds without changing files",
              dry.returncode == 0
              and (hub / "design/02-logical/components/CMP-001-order-service.md").is_file()
              and not (hub / "design/02-logical/components/CMP-005-order-service.md").exists(),
              dry.stdout + dry.stderr)

        ren = run_cli("renumber", "--root", str(hub), "--old", "CMP-001", "--new", "CMP-005")
        rev_after, _ = parse_frontmatter(hub / "design/governance/reviews/REV-001-review-order-service.md")
        check(
            "design-hub renumber renames entity, rewrites references, and refreshes index",
            ren.returncode == 0
            and (hub / "design/02-logical/components/CMP-005-order-service.md").is_file()
            and not (hub / "design/02-logical/components/CMP-001-order-service.md").exists()
            and rev_after is not None
            and rev_after["links"]["affects"] == ["CMP-005"]
            and run_cli("validate", "--root", str(hub)).returncode == 0
            and run_cli("index", "--root", str(hub), "--check").returncode == 0,
            ren.stdout + ren.stderr,
        )

        # 7. `design-hub check-diff` in a temp git repo on the thin hub (still NO .hub/schema.json)
        cmp5 = hub / "design/02-logical/components/CMP-005-order-service.md"
        cmp5.write_text(cmp5.read_text(encoding="utf-8").replace("status: draft", "status: approved"), encoding="utf-8")
        git(hub, "init", "-q", "-b", "main")
        git(hub, "add", "-A")
        git(hub, "commit", "-q", "-m", "initial hub")
        git(hub, "checkout", "-q", "-b", "feature")

        # Editing exempt glossary should pass (proving bundled schema exempt_files is loaded!)
        (hub / "design/00-foundations/glossary.md").write_text(glossary + "| **Order** | A purchase. |\n", encoding="utf-8")
        git(hub, "add", "-A")
        git(hub, "commit", "-q", "-m", "update glossary")
        cd_ok = run_cli("check-diff", "--root", str(hub), "--base", "main")
        check("check-diff on thin hub allows exempt glossary edit", cd_ok.returncode == 0, cd_ok.stdout + cd_ok.stderr)

        # Editing approved CMP-005 in place should fail
        cmp5.write_text(cmp5.read_text(encoding="utf-8") + "\nUnauthorized edit.\n", encoding="utf-8")
        git(hub, "add", "-A")
        git(hub, "commit", "-q", "-m", "edit approved cmp")
        cd_fail = run_cli("check-diff", "--root", str(hub), "--base", "main")
        check("check-diff on thin hub blocks in-place edit to approved entity",
              cd_fail.returncode == 1 and "CMP-005 (status 'approved') was modified in place" in cd_fail.stdout,
              cd_fail.stdout + cd_fail.stderr)
        cd_override = run_cli("check-diff", "--root", str(hub), "--base", "main", "--allow-approved-edit")
        check("check-diff --allow-approved-edit overrides violation on thin hub",
              cd_override.returncode == 0 and "WARNING:" in cd_override.stdout,
              cd_override.stdout + cd_override.stderr)

        # Self-exemption regression test: PR adding .hub/schema.json to exempt CMP-005 must NOT bypass check-diff
        evil_schema = json.loads(json.dumps(schema))
        evil_schema["x-hub"]["exempt_files"].append("design/02-logical/components/CMP-005-order-service.md")
        pr_schema_path = hub / ".hub" / "schema.json"
        pr_schema_path.write_text(json.dumps(evil_schema, indent=2) + "\n", encoding="utf-8")
        cd_untracked = run_cli("check-diff", "--root", str(hub), "--base", "main")
        check(
            "check-diff ignores untracked PR .hub/schema.json self-exemption on thin hub",
            cd_untracked.returncode == 1 and "CMP-005 (status 'approved') was modified in place" in cd_untracked.stdout,
            cd_untracked.stdout + cd_untracked.stderr,
        )
        git(hub, "add", ".hub/schema.json")
        git(hub, "commit", "-q", "-m", "attempt self-exemption via PR schema")
        cd_committed = run_cli("check-diff", "--root", str(hub), "--base", "main")
        check(
            "check-diff ignores committed PR .hub/schema.json self-exemption on thin hub",
            cd_committed.returncode == 1 and "CMP-005 (status 'approved') was modified in place" in cd_committed.stdout,
            cd_committed.stdout + cd_committed.stderr,
        )
        pr_schema_path.unlink()
        git(hub, "add", "-A")
        git(hub, "commit", "-q", "-m", "remove PR schema")

        # 8. `design-hub sync` restores managed files without touching design/, CODEOWNERS, project.yaml, or hub state
        custom_codeowners = "# Team customized CODEOWNERS\n/design/00-foundations/ @custom/team\n"
        custom_project_yaml = 'project: "Acme Commerce"\nrepos:\n  app:\n    url: "https://github.com/acme/app"\n'
        (hub / ".github" / "CODEOWNERS").write_text(custom_codeowners, encoding="utf-8")
        (hub / ".hub" / "project.yaml").write_text(custom_project_yaml, encoding="utf-8")
        protected = ["design", "INDEX.md", ".hub/graph.json", ".hub/counters.json", ".github/CODEOWNERS", ".hub/project.yaml"]
        before_sync = snapshot_paths(hub, protected)
        agents_path = hub / "AGENTS.md"
        agents_path.write_text("# Drifted AGENTS\n", encoding="utf-8")
        pr_tpl = hub / ".github" / "PULL_REQUEST_TEMPLATE.md"
        pr_tpl.write_text("## Drifted PR template\n", encoding="utf-8")

        sync_check_fail = run_cli("sync", "--root", str(hub), "--check")
        check("design-hub sync --check exits 1 when AGENTS.md and PR template are modified",
              sync_check_fail.returncode == 1
              and "AGENTS.md" in sync_check_fail.stderr
              and ".github/PULL_REQUEST_TEMPLATE.md" in sync_check_fail.stderr,
              sync_check_fail.stdout + sync_check_fail.stderr)

        sync_dry = run_cli("sync", "--root", str(hub), "--dry-run")
        check("design-hub sync --dry-run reports update without writing",
              sync_dry.returncode == 0
              and "Would update AGENTS.md" in sync_dry.stdout
              and "Would update .github/PULL_REQUEST_TEMPLATE.md" in sync_dry.stdout
              and agents_path.read_text(encoding="utf-8") == "# Drifted AGENTS\n"
              and pr_tpl.read_text(encoding="utf-8") == "## Drifted PR template\n",
              sync_dry.stdout + sync_dry.stderr)

        sync_apply = run_cli("sync", "--root", str(hub))
        after_sync = snapshot_paths(hub, protected)
        check(
            "design-hub sync restores managed files (incl. PR template) and never touches design/, CODEOWNERS, or project.yaml",
            sync_apply.returncode == 0
            and agents_path.read_bytes() == read_asset_bytes("AGENTS.md")
            and pr_tpl.read_bytes() == read_asset_bytes(".github/PULL_REQUEST_TEMPLATE.md")
            and run_cli("sync", "--root", str(hub), "--check").returncode == 0
            and after_sync == before_sync,
            sync_apply.stdout + sync_apply.stderr,
        )
        (hub / ".hub" / "project.yaml").unlink()

        # 8b. `design-hub sync` edge cases: deleted managed files, missing/malformed framework.json, non-hub root
        claude_path = hub / "CLAUDE.md"
        skill_path = hub / "skills" / "advisory-review.md"
        claude_path.unlink()
        skill_path.unlink()
        sync_del_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync --check flags deleted managed files",
            sync_del_chk.returncode == 1
            and "CLAUDE.md" in sync_del_chk.stderr
            and "skills/advisory-review.md" in sync_del_chk.stderr,
            sync_del_chk.stdout + sync_del_chk.stderr,
        )
        sync_del_fix = run_cli("sync", "--root", str(hub))
        check(
            "design-hub sync recreates deleted managed files",
            sync_del_fix.returncode == 0
            and claude_path.read_bytes() == read_asset_bytes("CLAUDE.md")
            and skill_path.read_bytes() == read_asset_bytes("skills/advisory-review.md"),
            sync_del_fix.stdout + sync_del_fix.stderr,
        )

        fw_path = hub / ".hub" / "framework.json"
        fw_path.unlink()
        sync_missing_fw_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync --check flags missing .hub/framework.json",
            sync_missing_fw_chk.returncode == 1 and ".hub/framework.json" in sync_missing_fw_chk.stderr,
            sync_missing_fw_chk.stdout + sync_missing_fw_chk.stderr,
        )
        sync_missing_fw_fix = run_cli("sync", "--root", str(hub))
        check(
            "design-hub sync recreates missing .hub/framework.json",
            sync_missing_fw_fix.returncode == 0 and fw_path.is_file()
            and run_cli("sync", "--root", str(hub), "--check").returncode == 0,
            sync_missing_fw_fix.stdout + sync_missing_fw_fix.stderr,
        )

        for label, bad_fw in (("invalid JSON", "{not valid json"), ("non-object JSON", "[]\n")):
            fw_path.write_text(bad_fw, encoding="utf-8")
            bad_chk = run_cli("sync", "--root", str(hub), "--check")
            bad_apply = run_cli("sync", "--root", str(hub))
            check(
                f"design-hub sync refuses malformed .hub/framework.json ({label}) without overwriting",
                bad_chk.returncode == 1
                and bad_apply.returncode == 1
                and ".hub/framework.json" in bad_apply.stderr
                and fw_path.read_text(encoding="utf-8") == bad_fw,
                bad_apply.stdout + bad_apply.stderr,
            )
        # Restore valid framework.json
        fw_path.unlink()
        run_cli("sync", "--root", str(hub))

        non_hub = Path(tmpdir) / "empty-non-hub"
        non_hub.mkdir()
        non_hub_chk = run_cli("sync", "--root", str(non_hub), "--check")
        non_hub_apply = run_cli("sync", "--root", str(non_hub))
        check(
            "design-hub sync rejects non-hub root without design/ and writes nothing",
            non_hub_chk.returncode == 1
            and non_hub_apply.returncode == 1
            and "design/" in non_hub_apply.stderr
            and not any(non_hub.iterdir()),
            non_hub_apply.stdout + non_hub_apply.stderr,
        )

        # 9. Local override precedence: local .hub/templates/component.md overrides bundled template
        override_tpl = hub / ".hub" / "templates" / "component.md"
        override_tpl.parent.mkdir(parents=True, exist_ok=True)
        override_tpl.write_text(
            read_asset_bytes(".hub/templates/component.md").decode("utf-8") + "\n<!-- LOCAL OVERRIDE MARKER -->\n",
            encoding="utf-8",
        )
        n_override = run_cli(
            "new",
            "--root",
            str(hub),
            "--type",
            "cmp",
            "--title",
            "Override Service",
            "--owner",
            "@orders",
            "--parent",
            "SYS-001",
            "--no-index",
        )
        created_override = hub / "design/02-logical/components/CMP-006-override-service.md"
        check(
            "local .hub/templates/ overrides bundled template when present",
            n_override.returncode == 0
            and created_override.is_file()
            and "<!-- LOCAL OVERRIDE MARKER -->" in created_override.read_text(encoding="utf-8"),
            n_override.stdout + n_override.stderr,
        )

        # 9a. `design-hub sync` reports (but never overwrites) local template overrides that drift from bundled
        same_tpl = hub / ".hub" / "templates" / "review.md"
        same_tpl.write_bytes(read_asset_bytes(".hub/templates/review.md"))
        drift_chk = run_cli("sync", "--root", str(hub), "--check")
        drift_dry = run_cli("sync", "--root", str(hub), "--dry-run")
        drift_apply = run_cli("sync", "--root", str(hub))
        check(
            "design-hub sync notes a drifted local template override without failing or overwriting it",
            drift_chk.returncode == 0
            and drift_dry.returncode == 0
            and drift_apply.returncode == 0
            and all(
                "NOTE: 1 local template override(s)" in r.stderr
                and ".hub/templates/component.md" in r.stderr
                and ".hub/templates/review.md" not in r.stderr
                for r in (drift_chk, drift_dry, drift_apply)
            )
            and template_override_drift(hub) == ([".hub/templates/component.md"], [])
            and "<!-- LOCAL OVERRIDE MARKER -->" in override_tpl.read_text(encoding="utf-8"),
            drift_chk.stdout + drift_chk.stderr + drift_apply.stdout + drift_apply.stderr,
        )

        # A CRLF copy of the bundled template is the same template, not drift.
        same_tpl.write_bytes(read_asset_bytes(".hub/templates/review.md").replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        crlf_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync ignores a local template override that differs only in CRLF line endings",
            crlf_chk.returncode == 0
            and ".hub/templates/review.md" not in crlf_chk.stderr
            and template_override_drift(hub) == ([".hub/templates/component.md"], []),
            crlf_chk.stdout + crlf_chk.stderr,
        )

        # An override frozen at an older framework version (e.g. a review.md with no Deferred section) is flagged.
        old_review = read_asset_bytes(".hub/templates/review.md").decode("utf-8")
        old_review = old_review.split("## Deferred to Lower Altitude")[0] + "## Resolution Log\n"
        same_tpl.write_text(old_review, encoding="utf-8")
        stale_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync flags a stale local review.md override (pre-Deferred section) as drifted",
            stale_chk.returncode == 0
            and "NOTE: 2 local template override(s)" in stale_chk.stderr
            and ".hub/templates/review.md" in stale_chk.stderr,
            stale_chk.stdout + stale_chk.stderr,
        )

        # Managed-file drift and template drift together: --check fails on the managed file and still notes the template.
        agents_md = hub / "AGENTS.md"
        agents_bytes = agents_md.read_bytes()
        agents_md.write_text("# Drifted AGENTS.md\n", encoding="utf-8")
        both_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync --check with managed and template drift exits 1 with both ERROR and NOTE",
            both_chk.returncode == 1
            and "ERROR:" in both_chk.stderr
            and "AGENTS.md" in both_chk.stderr
            and "NOTE: 2 local template override(s)" in both_chk.stderr,
            both_chk.stdout + both_chk.stderr,
        )
        agents_md.write_bytes(agents_bytes)

        # One unreadable override warns without hiding drift in another override.
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            os.chmod(same_tpl, 0)
            try:
                unread_drift = template_override_drift(hub)
                unread_chk = run_cli("sync", "--root", str(hub), "--check")
            finally:
                os.chmod(same_tpl, 0o644)
            check(
                "design-hub sync warns on an unreadable template override and still reports drift in others",
                unread_drift[0] == [".hub/templates/component.md"]
                and [rel for rel, _ in unread_drift[1]] == [".hub/templates/review.md"]
                and unread_chk.returncode == 0
                and "WARNING: could not compare local template override .hub/templates/review.md" in unread_chk.stderr
                and "NOTE: 1 local template override(s)" in unread_chk.stderr
                and ".hub/templates/component.md" in unread_chk.stderr,
                unread_chk.stdout + unread_chk.stderr,
            )

        # Opt-in template flags: --strict-templates / --templates enforce or refresh existing overrides only.
        tpl_dir = hub / ".hub" / "templates"
        tpl_before = snapshot_paths(hub, [".hub/templates"])
        strict_chk = run_cli("sync", "--root", str(hub), "--check", "--strict-templates")
        tpl_chk = run_cli("sync", "--root", str(hub), "--check", "--templates")
        tpl_dry = run_cli("sync", "--root", str(hub), "--dry-run", "--templates")
        strict_plain = run_cli("sync", "--root", str(hub), "--strict-templates")
        default_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync --check without template flags keeps drift a non-fatal NOTE (exit 0)",
            default_chk.returncode == 0 and "NOTE: 2 local template override(s)" in default_chk.stderr
            and "ERROR" not in default_chk.stderr,
            default_chk.stdout + default_chk.stderr,
        )
        check(
            "design-hub sync --check --strict-templates exits 1 on drifted overrides without writing",
            strict_chk.returncode == 1
            and "ERROR: 2 local template override(s)" in strict_chk.stderr
            and ".hub/templates/review.md" in strict_chk.stderr
            and ".hub/templates/component.md" in strict_chk.stderr,
            strict_chk.stdout + strict_chk.stderr,
        )
        check(
            "design-hub sync --check --templates exits 1 on drifted overrides without writing",
            tpl_chk.returncode == 1 and "ERROR: 2 local template override(s)" in tpl_chk.stderr,
            tpl_chk.stdout + tpl_chk.stderr,
        )
        check(
            "design-hub sync --dry-run --templates previews refreshes without writing",
            tpl_dry.returncode == 0
            and "Would refresh .hub/templates/review.md" in tpl_dry.stdout
            and "Would refresh .hub/templates/component.md" in tpl_dry.stdout,
            tpl_dry.stdout + tpl_dry.stderr,
        )
        check(
            "design-hub sync --strict-templates (no --templates) exits 1 on drift without touching overrides",
            strict_plain.returncode == 1 and "ERROR: 2 local template override(s)" in strict_plain.stderr,
            strict_plain.stdout + strict_plain.stderr,
        )
        check("template flags in check/dry-run/strict modes never modify .hub/templates/",
              snapshot_paths(hub, [".hub/templates"]) == tpl_before)

        tpl_names_before = sorted(p.name for p in tpl_dir.iterdir())
        refresh = run_cli("sync", "--root", str(hub), "--templates")
        strict_after = run_cli("sync", "--root", str(hub), "--check", "--strict-templates")
        check(
            "design-hub sync --templates refreshes existing drifted overrides in place and creates no new templates",
            refresh.returncode == 0
            and "Refreshed .hub/templates/review.md" in refresh.stdout
            and "Refreshed .hub/templates/component.md" in refresh.stdout
            and same_tpl.read_bytes() == read_asset_bytes(".hub/templates/review.md")
            and override_tpl.read_bytes() == read_asset_bytes(".hub/templates/component.md")
            and sorted(p.name for p in tpl_dir.iterdir()) == tpl_names_before
            and strict_after.returncode == 0
            and "NOTE:" not in strict_after.stderr,
            refresh.stdout + refresh.stderr + strict_after.stdout + strict_after.stderr,
        )

        same_tpl.unlink()
        override_tpl.unlink()
        tpl_dir.rmdir()
        thin_refresh = run_cli("sync", "--root", str(hub), "--templates")
        thin_strict = run_cli("sync", "--root", str(hub), "--check", "--strict-templates")
        check(
            "design-hub sync --templates / --strict-templates on a thin hub create nothing and pass",
            thin_refresh.returncode == 0
            and "OK: No local template overrides needed refreshing." in thin_refresh.stdout
            and thin_strict.returncode == 0
            and not tpl_dir.exists(),
            thin_refresh.stdout + thin_refresh.stderr + thin_strict.stdout + thin_strict.stderr,
        )
        clean_chk = run_cli("sync", "--root", str(hub), "--check")
        check(
            "design-hub sync reports no drift once local template overrides are removed",
            clean_chk.returncode == 0 and "NOTE:" not in clean_chk.stderr and template_override_drift(hub) == ([], []),
            clean_chk.stdout + clean_chk.stderr,
        )

        # list_template_assets() mirrors setup.py (*.md + project.yaml) for bundled and checkout layouts.
        expected_templates = sorted(
            f".hub/templates/{p.name}"
            for p in (ROOT / ".hub" / "templates").iterdir()
            if p.is_file() and (p.name.endswith(".md") or p.name == "project.yaml")
        )
        fake_assets = Path(tmpdir) / "fake-installed" / "assets"
        shutil.copytree(ROOT / ".hub" / "templates", fake_assets / ".hub" / "templates")
        shutil.copy2(ROOT / ".hub" / "schema.json", fake_assets / ".hub" / "schema.json")
        (fake_assets / ".hub" / "templates" / ".DS_Store").write_bytes(b"\x00junk")
        (fake_assets / ".hub" / "templates" / "notes.txt").write_text("stray\n", encoding="utf-8")
        fake_checkout = Path(tmpdir) / "fake-checkout"
        shutil.copytree(fake_assets / ".hub", fake_checkout / ".hub")
        real_bundled, real_checkout = assets_mod._bundled_assets_root, assets_mod._repo_checkout_root
        try:
            assets_mod._bundled_assets_root = lambda: fake_assets
            bundled_listing = list_template_assets()
            # Drift is measured against the active bundled copy: change it and an exact local copy drifts.
            (fake_assets / ".hub" / "templates" / "review.md").write_text("# newer bundled review\n", encoding="utf-8")
            (hub / ".hub" / "templates").mkdir(parents=True, exist_ok=True)
            (hub / ".hub" / "templates" / "review.md").write_bytes((ROOT / ".hub" / "templates" / "review.md").read_bytes())
            bundled_drift = template_override_drift(hub)
            (hub / ".hub" / "templates" / "review.md").unlink()
            (hub / ".hub" / "templates").rmdir()
            assets_mod._bundled_assets_root = lambda: None
            assets_mod._repo_checkout_root = lambda: fake_checkout
            checkout_listing = list_template_assets()
        finally:
            assets_mod._bundled_assets_root, assets_mod._repo_checkout_root = real_bundled, real_checkout
        check(
            "list_template_assets() lists only *.md + project.yaml (no .DS_Store) from bundled assets and checkouts",
            bundled_listing == expected_templates and checkout_listing == expected_templates,
            f"bundled={bundled_listing} checkout={checkout_listing}",
        )
        check(
            "template_override_drift compares against the installed (bundled) templates when present",
            bundled_drift == ([".hub/templates/review.md"], []),
            str(bundled_drift),
        )

        # 9b. Thin-hub + multi-repo (.hub/project.yaml) with ZERO local schemas
        mr_hub = Path(tmpdir) / "multi-repo-hub"
        mr_init = run_cli("init", str(mr_hub), "--project", "Multi-Repo Demo", "--owner", "@platform")
        check("multi-repo thin hub init succeeds without local schemas",
              mr_init.returncode == 0
              and not (mr_hub / ".hub" / "schema.json").exists()
              and not (mr_hub / ".hub" / "project.schema.json").exists(),
              mr_init.stdout + mr_init.stderr)

        (mr_hub / ".hub" / "project.yaml").write_text(
            'project: "Multi-Repo Demo"\n'
            "repos:\n"
            "  billing-api:\n"
            '    url: "https://github.com/acme/billing-api"\n'
            '    default_branch: "main"\n'
            '    description: "Billing HTTP API"\n',
            encoding="utf-8",
        )
        mr_new = run_cli(
            "new",
            "--root",
            str(mr_hub),
            "--type",
            "cmp",
            "--title",
            "Billing API",
            "--owner",
            "@billing",
            "--parent",
            "SYS-001",
            "--no-index",
        )
        mr_cmp = mr_hub / "design/02-logical/components/CMP-001-billing-api.md"
        mr_cmp.write_text(
            mr_cmp.read_text(encoding="utf-8").replace("# repos: [service-repo]", "repos: [billing-api]"),
            encoding="utf-8",
        )
        mr_val = run_cli("validate", "--root", str(mr_hub), "--strict")
        mr_idx = run_cli("index", "--root", str(mr_hub))
        mr_graph = json.loads((mr_hub / ".hub" / "graph.json").read_text(encoding="utf-8")) if mr_idx.returncode == 0 else {}
        check(
            "thin hub validates .hub/project.yaml + entity repos and surfaces project/repos in graph.json",
            mr_new.returncode == 0
            and mr_val.returncode == 0
            and mr_idx.returncode == 0
            and mr_graph.get("project") == "Multi-Repo Demo"
            and "billing-api" in mr_graph.get("repos", {})
            and mr_graph.get("entities", {}).get("CMP-001", {}).get("repos") == ["billing-api"],
            mr_val.stdout + mr_val.stderr + mr_idx.stdout + mr_idx.stderr,
        )

        # Undeclared repo alias must fail validation on thin hub
        mr_cmp.write_text(
            mr_cmp.read_text(encoding="utf-8").replace("repos: [billing-api]", "repos: [unknown-repo]"),
            encoding="utf-8",
        )
        mr_bad_val = run_cli("validate", "--root", str(mr_hub))
        check(
            "thin hub rejects undeclared repo alias in frontmatter",
            mr_bad_val.returncode == 1 and "unknown-repo" in mr_bad_val.stderr,
            mr_bad_val.stdout + mr_bad_val.stderr,
        )

        # Explicit --schema flag support (and fail-fast on missing explicit --schema)
        ex_val = run_cli(
            "validate",
            "--strict",
            "--root",
            str(ROOT / "examples" / "billing-mvp"),
            "--schema",
            str(ROOT / ".hub" / "schema.json"),
        )
        check("design-hub validate --schema validates examples/billing-mvp strictly",
              ex_val.returncode == 0, ex_val.stdout + ex_val.stderr)
        ex_idx = run_cli(
            "index",
            "--check",
            "--root",
            str(ROOT / "examples" / "billing-mvp"),
            "--schema",
            str(ROOT / ".hub" / "schema.json"),
        )
        check("design-hub index --check --schema verifies examples/billing-mvp index",
              ex_idx.returncode == 0, ex_idx.stdout + ex_idx.stderr)
        bad_cli_schema = run_cli("validate", "--root", str(mr_hub), "--schema", str(mr_hub / "nope.json"))
        check("design-hub validate rejects missing explicit --schema instead of falling back",
              bad_cli_schema.returncode == 1 and "Schema not found" in bad_cli_schema.stderr,
              bad_cli_schema.stdout + bad_cli_schema.stderr)

        # 10. Verify `design-hub github-setup` (auto-detection, --dry-run, --team, idempotent create/update, errors)
        gh_repo_https = Path(tmpdir) / "gh-https"
        gh_repo_https.mkdir()
        git(gh_repo_https, "init", "-q", "-b", "main")
        git(gh_repo_https, "remote", "add", "origin", "https://github.com/acme-org/billing-hub.git")

        gh_repo_ssh = Path(tmpdir) / "gh-ssh"
        gh_repo_ssh.mkdir()
        git(gh_repo_ssh, "init", "-q", "-b", "main")
        git(gh_repo_ssh, "remote", "add", "origin", "git@github.com:acme-org/orders.hub.git")

        gh_repo_no_origin = Path(tmpdir) / "gh-no-origin"
        gh_repo_no_origin.mkdir()
        git(gh_repo_no_origin, "init", "-q", "-b", "main")

        # Auto-detection from HTTPS and SSH remotes via CLI --dry-run --json
        dry_https = run_cli("github-setup", "--root", str(gh_repo_https), "--dry-run", "--json")
        dry_https_data = json.loads(dry_https.stdout) if dry_https.returncode == 0 else {}
        pr_rule_solo = next(
            (r for r in dry_https_data.get("ruleset", {}).get("rules", []) if r.get("type") == "pull_request"),
            {},
        )
        checks_rule_solo = next(
            (r for r in dry_https_data.get("ruleset", {}).get("rules", []) if r.get("type") == "required_status_checks"),
            {},
        )
        check(
            "github-setup --dry-run --json auto-detects HTTPS origin and renders solo ruleset",
            dry_https.returncode == 0
            and dry_https_data.get("repo") == "acme-org/billing-hub"
            and dry_https_data.get("mode") == "solo"
            and dry_https_data.get("dry_run") is True
            and dry_https_data.get("ruleset", {}).get("name") == "Protect main"
            and dry_https_data.get("ruleset", {}).get("target") == "branch"
            and dry_https_data.get("ruleset", {}).get("enforcement") == "active"
            and dry_https_data.get("ruleset", {}).get("conditions", {}).get("ref_name", {}).get("include")
            == ["~DEFAULT_BRANCH"]
            and pr_rule_solo.get("parameters", {}).get("required_approving_review_count") == 0
            and pr_rule_solo.get("parameters", {}).get("require_code_owner_review") is False
            and pr_rule_solo.get("parameters", {}).get("dismiss_stale_reviews_on_push") is True
            and pr_rule_solo.get("parameters", {}).get("required_review_thread_resolution") is True
            and checks_rule_solo.get("parameters", {}).get("strict_required_status_checks_policy") is True
            and checks_rule_solo.get("parameters", {}).get("do_not_enforce_on_create") is False
            and checks_rule_solo.get("parameters", {}).get("required_status_checks")
            == [{"context": "validate / validate", "integration_id": 15368}]
            and dry_https_data.get("label", {}).get("name") == "allow-approved-edit"
            and dry_https_data.get("repo_settings", {}).get("delete_branch_on_merge") is True,
            dry_https.stdout + dry_https.stderr,
        )

        dry_ssh_team = run_cli("github-setup", "--root", str(gh_repo_ssh), "--team", "--dry-run", "--json")
        dry_ssh_data = json.loads(dry_ssh_team.stdout) if dry_ssh_team.returncode == 0 else {}
        pr_rule_team = next(
            (r for r in dry_ssh_data.get("ruleset", {}).get("rules", []) if r.get("type") == "pull_request"),
            {},
        )
        check(
            "github-setup --team --dry-run --json auto-detects SSH origin and enables team approvals/CODEOWNERS",
            dry_ssh_team.returncode == 0
            and dry_ssh_data.get("repo") == "acme-org/orders.hub"
            and dry_ssh_data.get("mode") == "team"
            and pr_rule_team.get("parameters", {}).get("required_approving_review_count") == 1
            and pr_rule_team.get("parameters", {}).get("require_code_owner_review") is True,
            dry_ssh_team.stdout + dry_ssh_team.stderr,
        )

        # Human-readable --dry-run works without gh on PATH and prints JSON + manual reminders
        dry_human = run_cli("github-setup", "--repo", "acme-org/demo-hub", "--dry-run")
        check(
            "github-setup --dry-run prints ruleset JSON, label, repo settings, and manual reminders",
            dry_human.returncode == 0
            and "[DRY RUN]" in dry_human.stdout
            and '"validate / validate"' in dry_human.stdout
            and "allow-approved-edit" in dry_human.stdout
            and "delete_branch_on_merge=true" in dry_human.stdout
            and "Collaborator permissions" in dry_human.stdout
            and "Framework tag immutability" in dry_human.stdout
            and "Org-level" not in dry_human.stdout
            and "Merge Queue" not in dry_human.stdout,
            dry_human.stdout + dry_human.stderr,
        )

        # Remote parsing edge cases and invalid --repo / --allow-label errors (no raw tracebacks)
        check(
            "parse_github_remote handles https without .git, ssh://, and ssh:// with explicit port",
            github_setup.parse_github_remote("https://github.com/acme/hub") == "acme/hub"
            and github_setup.parse_github_remote("ssh://git@github.com/acme/hub.git") == "acme/hub"
            and github_setup.parse_github_remote("ssh://git@github.com:22/acme/hub.git") == "acme/hub",
        )
        for non_gh_remote in ("https://gitlab.com/org/repo.git", "git@gitlab.com:org/repo.git"):
            non_gh_err = ""
            try:
                github_setup.parse_github_remote(non_gh_remote)
            except github_setup.GitHubSetupError as exc:
                non_gh_err = str(exc)
            check(
                f"parse_github_remote rejects non-GitHub remote {non_gh_remote!r}",
                "Could not parse a GitHub owner/repo" in non_gh_err,
                non_gh_err,
            )
        missing_origin = run_cli("github-setup", "--root", str(gh_repo_no_origin), "--dry-run")
        check(
            "github-setup fails cleanly when origin remote is missing",
            missing_origin.returncode == 1
            and "ERROR:" in missing_origin.stderr
            and "Traceback" not in missing_origin.stderr,
            missing_origin.stdout + missing_origin.stderr,
        )
        for bad_gh_repo in ("not-a-repo", "owner/repo;evil", "a/b/c", "owner/..", "./repo", "owner/.", "./."):
            bad_gh = run_cli("github-setup", "--repo", bad_gh_repo, "--dry-run")
            check(
                f"github-setup rejects invalid --repo {bad_gh_repo!r}",
                bad_gh.returncode == 1
                and "--repo" in bad_gh.stderr
                and "Traceback" not in bad_gh.stderr,
                bad_gh.stdout + bad_gh.stderr,
            )
        for bad_label in ("-f", "--evil", "   "):
            bad_lbl_proc = run_cli("github-setup", "--repo", "acme/hub", f"--allow-label={bad_label}", "--dry-run")
            check(
                f"github-setup rejects invalid --allow-label {bad_label!r}",
                bad_lbl_proc.returncode == 1
                and "--allow-label" in bad_lbl_proc.stderr
                and "Traceback" not in bad_lbl_proc.stderr,
                bad_lbl_proc.stdout + bad_lbl_proc.stderr,
            )

        # Idempotent apply via mocked runner: POST when absent (ignoring tag & Org rulesets), PUT when repo ruleset exists
        recorded_create: list[tuple[list[str], str | None]] = []

        def fake_runner_create(cmd: list[str], input_text: str | None) -> subprocess.CompletedProcess[str]:
            recorded_create.append((cmd, input_text))
            if cmd == ["gh", "api", "repos/acme/hub/rulesets?includes_parents=false"]:
                # Include a tag ruleset and an inherited Organization ruleset with the same name
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps(
                        [
                            {"id": 99, "name": "Protect main", "target": "tag", "source_type": "Repository"},
                            {"id": 77, "name": "Protect main", "target": "branch", "source_type": "Organization"},
                        ]
                    ),
                    stderr="",
                )
            if cmd[:4] == ["gh", "api", "-X", "POST"]:
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"id": 101}), stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

        created_summary = github_setup.apply_github_setup(
            repo="acme/hub",
            team=False,
            dry_run=False,
            runner=fake_runner_create,
            which_gh=lambda _name: "/usr/local/bin/gh",
        )
        create_cmds = [c for c, _ in recorded_create]
        post_payload = json.loads(recorded_create[1][1] or "{}")
        check(
            "github-setup ignores tag/Organization rulesets, queries includes_parents=false, and creates via POST with -- label guard",
            created_summary["ruleset_action"] == "created"
            and created_summary["ruleset_id"] == 101
            and create_cmds
            == [
                ["gh", "api", "repos/acme/hub/rulesets?includes_parents=false"],
                ["gh", "api", "-X", "POST", "repos/acme/hub/rulesets", "--input", "-"],
                [
                    "gh",
                    "label",
                    "create",
                    "--repo",
                    "acme/hub",
                    "--color",
                    "d93f0b",
                    "--description",
                    github_setup.ALLOW_LABEL_DESCRIPTION,
                    "--force",
                    "--",
                    "allow-approved-edit",
                ],
                ["gh", "api", "-X", "PATCH", "repos/acme/hub", "-F", "delete_branch_on_merge=true"],
            ]
            and post_payload["name"] == "Protect main",
            str(create_cmds),
        )

        recorded_update: list[tuple[list[str], str | None]] = []

        def fake_runner_update(cmd: list[str], input_text: str | None) -> subprocess.CompletedProcess[str]:
            recorded_update.append((cmd, input_text))
            if cmd == ["gh", "api", "repos/acme/hub/rulesets?includes_parents=false"]:
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps(
                        [{"id": 42, "name": "Protect main", "target": "branch", "source_type": "Repository"}]
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"id": 42}), stderr="")

        updated_summary = github_setup.apply_github_setup(
            repo="acme/hub",
            team=True,
            dry_run=False,
            runner=fake_runner_update,
            which_gh=lambda _name: "/usr/local/bin/gh",
        )
        update_cmds = [c for c, _ in recorded_update]
        put_payload = json.loads(recorded_update[1][1] or "{}")
        put_pr_rule = next(r for r in put_payload["rules"] if r["type"] == "pull_request")
        check(
            "github-setup updates existing branch ruleset idempotently via PUT /rulesets/<id>",
            updated_summary["ruleset_action"] == "updated"
            and updated_summary["ruleset_id"] == 42
            and update_cmds[1] == ["gh", "api", "-X", "PUT", "repos/acme/hub/rulesets/42", "--input", "-"]
            and put_pr_rule["parameters"]["required_approving_review_count"] == 1
            and put_pr_rule["parameters"]["require_code_owner_review"] is True,
            str(update_cmds),
        )

        # Clean error when gh is missing
        missing_gh_err = ""
        try:
            github_setup.apply_github_setup(
                repo="acme/hub",
                dry_run=False,
                runner=fake_runner_create,
                which_gh=lambda _name: None,
            )
        except github_setup.GitHubSetupError as exc:
            missing_gh_err = str(exc)
        check(
            "github-setup fails cleanly with actionable error when gh is missing",
            "GitHub CLI ('gh')" in missing_gh_err and "--dry-run" in missing_gh_err,
            missing_gh_err,
        )

        # Clean error when gh returns non-zero
        def fake_runner_fail(cmd: list[str], _input_text: str | None) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 403: Must have admin rights")

        gh_fail_err = ""
        try:
            github_setup.apply_github_setup(
                repo="acme/hub",
                dry_run=False,
                runner=fake_runner_fail,
                which_gh=lambda _name: "/usr/local/bin/gh",
            )
        except github_setup.GitHubSetupError as exc:
            gh_fail_err = str(exc)
        check(
            "github-setup fails cleanly when gh command exits non-zero",
            "HTTP 403" in gh_fail_err and "repos/acme/hub/rulesets" in gh_fail_err,
            gh_fail_err,
        )

        # 11. Verify setup.py bundles all required assets (pure AST, works without setuptools on Python 3.12)
        setup_tree = ast.parse((ROOT / "setup.py").read_text(encoding="utf-8"))
        setup_consts: dict[str, tuple[str, ...]] = {}
        for node in setup_tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in ("SINGLE_ASSETS", "GLOB_ASSETS"):
                    setup_consts[name] = ast.literal_eval(node.value)
        bundled_list: set[str] = set()
        for rel in setup_consts.get("SINGLE_ASSETS", ()):
            if (ROOT / rel).is_file():
                bundled_list.add(rel)
        for pattern in setup_consts.get("GLOB_ASSETS", ()):
            for p in sorted(ROOT.glob(pattern)):
                if p.is_file():
                    bundled_list.add(p.relative_to(ROOT).as_posix())
        expected_bundled = {
            ".hub/schema.json",
            ".hub/project.schema.json",
            ".hub/templates/project.yaml",
            ".github/PULL_REQUEST_TEMPLATE.md",
            "AGENTS.md",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            ".markdownlint.json",
            ".gitattributes",
            *(f".hub/templates/{p.name}" for p in (ROOT / ".hub" / "templates").glob("*.md")),
            *(f"skills/{p.name}" for p in (ROOT / "skills").glob("*.md")),
        }
        check(
            "setup.py bundles schema, project schema, PR template, all templates, managed docs, and skills",
            expected_bundled.issubset(bundled_list),
            f"missing: {sorted(expected_bundled - bundled_list)}",
        )

        # Runtime BuildPyWithAssets checks when setuptools is installed (skipped on bare Python 3.12 CI)
        if importlib.util.find_spec("setuptools") is not None:
            sys.path.insert(0, str(ROOT))
            from setuptools import Distribution

            import setup as setup_mod

            build_lib = Path(tmpdir) / "fake-build-lib"
            stale_file = build_lib / "design_hub" / "assets" / "skills" / "stale-removed-skill.md"
            stale_file.parent.mkdir(parents=True, exist_ok=True)
            stale_file.write_text("# stale\n", encoding="utf-8")

            dist = Distribution({"name": "design-hub", "packages": []})
            cmd = setup_mod.BuildPyWithAssets(dist)
            cmd.build_lib = str(build_lib)
            cmd.editable_mode = False
            cmd._copy_framework_assets()
            check(
                "BuildPyWithAssets removes stale assets before copying fresh ones",
                not stale_file.exists()
                and (build_lib / "design_hub" / "assets" / ".hub" / "schema.json").is_file()
                and (build_lib / "design_hub" / "assets" / ".hub" / "project.schema.json").is_file()
                and (build_lib / "design_hub" / "assets" / ".hub" / "templates" / "project.yaml").is_file()
                and (build_lib / "design_hub" / "assets" / ".github" / "PULL_REQUEST_TEMPLATE.md").is_file(),
            )

            editable_lib = Path(tmpdir) / "fake-editable-lib"
            cmd_ed = setup_mod.BuildPyWithAssets(dist)
            cmd_ed.build_lib = str(editable_lib)
            cmd_ed.editable_mode = True
            cmd_ed.initialize_options()
            cmd_ed.finalize_options()
            cmd_ed.build_lib = str(editable_lib)
            cmd_ed.run()
            check(
                "BuildPyWithAssets skips asset copy and outputs in editable_mode",
                not (editable_lib / "design_hub" / "assets").exists()
                and not any("design_hub/assets" in o for o in cmd_ed.get_outputs()),
            )

    print(f"\n{sum(results)}/{len(results)} as expected")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
