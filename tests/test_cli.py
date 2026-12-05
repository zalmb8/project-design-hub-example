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

import json
import os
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

    # 2. Reusable workflow YAML validity and required inputs
    reusable_path = ROOT / ".github" / "workflows" / "validate-hub.yml"
    reusable = yaml.safe_load(reusable_path.read_text(encoding="utf-8"))
    # PyYAML 1.1 loads bare `on:` as boolean True
    on_block = reusable.get("on", reusable.get(True, {}))
    wc_inputs = on_block.get("workflow_call", {}).get("inputs", {})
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

        # 10. Verify setup.py build hook collects all required bundled assets
        sys.path.insert(0, str(ROOT))
        import setup as setup_mod

        bundled_list = set(setup_mod._iter_asset_relpaths())
        expected_bundled = {
            ".hub/schema.json",
            "AGENTS.md",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            ".markdownlint.json",
            ".gitattributes",
            *(f".hub/templates/{p.name}" for p in (ROOT / ".hub" / "templates").glob("*.md")),
            *(f"skills/{p.name}" for p in (ROOT / "skills").glob("*.md")),
        }
        check(
            "setup.py bundles schema, all templates, managed docs, and skills",
            expected_bundled.issubset(bundled_list),
            f"missing: {sorted(expected_bundled - bundled_list)}",
        )

    print(f"\n{sum(results)}/{len(results)} as expected")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
