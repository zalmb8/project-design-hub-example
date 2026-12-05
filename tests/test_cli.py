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

from design_hub import __version__
from design_hub.assets import load_schema, managed_files, read_asset_bytes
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
    expected_cmds = ("init", "sync", "validate", "index", "new", "renumber", "check-diff")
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
            "thin hub CI caller workflow targets pinned reusable workflow",
            caller_wf["jobs"]["validate"]["uses"]
            == "acme-org/design-hub-framework/.github/workflows/validate-hub.yml@v1.2.3",
            caller_wf_text,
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

        # Refuses overwriting non-design target files (e.g. Makefile, AGENTS.md) when design/ does not exist
        preexisting_dir = Path(tmpdir) / "preexisting-files"
        preexisting_dir.mkdir()
        (preexisting_dir / "Makefile").write_text("# custom makefile\n", encoding="utf-8")
        (preexisting_dir / "AGENTS.md").write_text("# custom agents\n", encoding="utf-8")
        refused_files = run_cli("init", str(preexisting_dir), "--project", "Collision Test")
        check(
            "init refuses to overwrite existing Makefile/AGENTS.md without --force",
            refused_files.returncode == 1
            and "Makefile" in refused_files.stderr
            and "AGENTS.md" in refused_files.stderr
            and (preexisting_dir / "Makefile").read_text(encoding="utf-8") == "# custom makefile\n"
            and (preexisting_dir / "AGENTS.md").read_text(encoding="utf-8") == "# custom agents\n",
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

        # Also test default --root (cwd) when invoked inside the thin hub
        v_cwd = run_cli("validate", cwd=hub)
        check("design-hub validate defaults --root to cwd", v_cwd.returncode == 0, v_cwd.stdout + v_cwd.stderr)

        # Markdown lint the freshly initialized thin hub if markdownlint-cli2 is installed
        if shutil.which("markdownlint-cli2"):
            ml = subprocess.run(
                ["markdownlint-cli2", "--config", ".markdownlint.json", "*.md", "design/**/*.md", "skills/**/*.md"],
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

        # 8. `design-hub sync` restores managed files without touching design/ or generated hub state
        protected = ["design", "INDEX.md", ".hub/graph.json", ".hub/counters.json"]
        before_sync = snapshot_paths(hub, protected)
        agents_path = hub / "AGENTS.md"
        agents_path.write_text("# Drifted AGENTS\n", encoding="utf-8")

        sync_check_fail = run_cli("sync", "--root", str(hub), "--check")
        check("design-hub sync --check exits 1 when AGENTS.md is modified",
              sync_check_fail.returncode == 1 and "AGENTS.md" in sync_check_fail.stderr,
              sync_check_fail.stdout + sync_check_fail.stderr)

        sync_dry = run_cli("sync", "--root", str(hub), "--dry-run")
        check("design-hub sync --dry-run reports update without writing",
              sync_dry.returncode == 0
              and "Would update AGENTS.md" in sync_dry.stdout
              and agents_path.read_text(encoding="utf-8") == "# Drifted AGENTS\n",
              sync_dry.stdout + sync_dry.stderr)

        sync_apply = run_cli("sync", "--root", str(hub))
        after_sync = snapshot_paths(hub, protected)
        check(
            "design-hub sync restores managed file and never touches design/ or hub state",
            sync_apply.returncode == 0
            and agents_path.read_bytes() == read_asset_bytes("AGENTS.md")
            and run_cli("sync", "--root", str(hub), "--check").returncode == 0
            and after_sync == before_sync,
            sync_apply.stdout + sync_apply.stderr,
        )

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

        # 10. Verify setup.py bundles all required assets (pure AST, works without setuptools on Python 3.12)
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
            "AGENTS.md",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            ".markdownlint.json",
            ".gitattributes",
            *(f".hub/templates/{p.name}" for p in (ROOT / ".hub" / "templates").glob("*.md")),
            *(f"skills/{p.name}" for p in (ROOT / "skills").glob("*.md")),
        }
        check(
            "setup.py bundles schema, project schema, all templates, managed docs, and skills",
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
                and (build_lib / "design_hub" / "assets" / ".hub" / "templates" / "project.yaml").is_file(),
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
