"""Initialize a new, thin, independent Project Design Hub repository."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

from design_hub import __version__
from design_hub.assets import (
    load_schema,
    load_template,
    managed_files,
    read_asset_bytes,
)
from design_hub.new_entity import CONTROL_CHARS, frontmatter_errors, render_template

FRAMEWORK_META_REL = Path(".hub") / "framework.json"
DEFAULT_FRAMEWORK_REPO = "owner/project-design-hub"
OWNER_RE = re.compile(r"^@[A-Za-z0-9][A-Za-z0-9-]*(/[A-Za-z0-9._-]+)?$")
FRAMEWORK_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
REF_FORBIDDEN_CHARS = frozenset({"'", '"', "\\"})


def _default_project_name(target: Path) -> str:
    cleaned = re.sub(r"[-_]+", " ", target.name).strip()
    return cleaned.title() if cleaned else "My Project"


def _render_glossary(project: str) -> str:
    return (
        "# Glossary\n\n"
        f"The ubiquitous language for **{project}**. Every design document, story, and verification "
        "spec uses these terms with the meanings defined here. When a term is missing or ambiguous, "
        "add it here before using it elsewhere.\n\n"
        "## Core Terms\n\n"
        "| Term | Definition |\n"
        "| :--- | :--- |\n"
        f"| **{project}** | The system documented by this design hub (`SYS-001`). |\n"
    )


def _render_conceptual_domain(project: str) -> str:
    return (
        "# Conceptual Domain Model\n\n"
        f"The 10,000' view of the **{project}** domain: the core business concepts, how they relate, "
        "and where the domain boundary lies. Keep this file technology-agnostic; component and "
        "interface decisions belong in `design/02-logical/`. Terms follow the "
        "[glossary](../00-foundations/glossary.md).\n\n"
        "## Core Concepts\n\n"
        "- **Concept A** — Replace with your domain's primary concept.\n\n"
        "## Relationships\n\n"
        "```mermaid\n"
        "flowchart LR\n"
        "    Actor[Primary Actor] --> ConceptA[Concept A]\n"
        "```\n\n"
        "## Domain Rules\n\n"
        "1. Document the invariants that must hold across all logical components.\n\n"
        "## Boundaries\n\n"
        "**Inside the domain:** Responsibilities owned by this system.\n\n"
        "**Outside the domain:** Responsibilities delegated to external systems or actors.\n"
    )


def _render_makefile() -> str:
    return """\
# Thin Project Design Hub Makefile delegating to the installed `design-hub` CLI.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
DESIGN_HUB ?= $(if $(wildcard .venv/bin/design-hub),.venv/bin/design-hub,design-hub)

MD_GLOBS := "*.md" "design/**/*.md" "skills/**/*.md" ".github/PULL_REQUEST_TEMPLATE.md"

.DEFAULT_GOAL := help

.PHONY: help setup validate validate-strict index new renumber check check-diff sync github-setup lint

help: ## Show this summary of targets and variables
	@echo 'Project Design Hub: make targets'
	@echo ''
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-16s %s\\n", $$1, $$2}'
	@echo ''
	@echo 'Variables'
	@echo '  make new             TYPE=cmp TITLE="Core Service" [OWNER=@handle] [PARENT=SYS-001]'
	@echo '                       [TARGET=CMP-001] [IMPLEMENTS=CMP-001,CTR-001] [ALTITUDE=context]'
	@echo '  make renumber        OLD=CMP-002 NEW=CMP-003 [DRY_RUN=1]'
	@echo '  make check-diff      [BASE=main] [ALLOW=1]   (ALLOW=1 passes --allow-approved-edit)'
	@echo '  make sync            [CHECK=1] [DRY_RUN=1] [TEMPLATES=1] [STRICT_TEMPLATES=1]'
	@echo '  make github-setup    [REPO=owner/repo] [TEAM=1] [DRY_RUN=1]'

setup: ## Create .venv and install the pinned design-hub CLI from requirements-hub.txt
	@if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
	.venv/bin/python -m pip install -r requirements-hub.txt

validate: ## Validate frontmatter, links and cross-file rules (warnings do not fail)
	$(DESIGN_HUB) validate

validate-strict: ## Validate and treat every warning as an error
	$(DESIGN_HUB) validate --strict

index: ## Regenerate INDEX.md and .hub/graph.json
	$(DESIGN_HUB) index

new: ## Scaffold an entity with the next unused ID (see Variables)
	@if [ -z "$$TYPE" ] || [ -z "$$TITLE" ]; then \\
		echo 'Usage: make new TYPE=cmp TITLE="Core Service" [OWNER=@handle] [PARENT=SYS-001] [TARGET=CMP-001] [IMPLEMENTS=CMP-001] [ALTITUDE=context]'; \\
		exit 1; \\
	fi
	$(DESIGN_HUB) new --type "$$TYPE" --title "$$TITLE" \\
		$${OWNER:+--owner "$$OWNER"} \\
		$${PARENT:+--parent "$$PARENT"} \\
		$${TARGET:+--target "$$TARGET"} \\
		$${IMPLEMENTS:+--implements "$$IMPLEMENTS"} \\
		$${ALTITUDE:+--altitude "$$ALTITUDE"}

renumber: ## Give an entity a new ID and rewrite every reference (see Variables)
	@if [ -z "$$OLD" ] || [ -z "$$NEW" ]; then \\
		echo 'Usage: make renumber OLD=CMP-002 NEW=CMP-003 [DRY_RUN=1]'; \\
		exit 1; \\
	fi
	@dry_flag=""; \\
	case "$$DRY_RUN" in 1|true|yes) dry_flag="--dry-run" ;; esac; \\
	$(DESIGN_HUB) renumber --old "$$OLD" --new "$$NEW" $$dry_flag

check-diff: ## Block in-place edits to approved/active/accepted entities vs BASE (default main)
	@allow_flag=""; \\
	case "$$ALLOW" in 1|true|yes) allow_flag="--allow-approved-edit" ;; esac; \\
	$(DESIGN_HUB) check-diff --base "$${BASE:-main}" $$allow_flag

sync: ## Sync framework-managed docs (AGENTS.md, skills/, etc.) with installed design-hub
	@flags=""; \\
	case "$$CHECK" in 1|true|yes) flags="$$flags --check" ;; esac; \\
	case "$$DRY_RUN" in 1|true|yes) flags="$$flags --dry-run" ;; esac; \\
	case "$$TEMPLATES" in 1|true|yes) flags="$$flags --templates" ;; esac; \\
	case "$$STRICT_TEMPLATES" in 1|true|yes) flags="$$flags --strict-templates" ;; esac; \\
	$(DESIGN_HUB) sync $$flags

github-setup: ## Configure GitHub branch ruleset, override label, and auto-delete branches
	@flags=""; \\
	case "$$TEAM" in 1|true|yes) flags="$$flags --team" ;; esac; \\
	case "$$DRY_RUN" in 1|true|yes) flags="$$flags --dry-run" ;; esac; \\
	$(DESIGN_HUB) github-setup $${REPO:+--repo "$$REPO"} $$flags

define LINT_FALLBACK
import glob, sys
globs = ["*.md", "design/**/*.md", "skills/**/*.md", ".github/PULL_REQUEST_TEMPLATE.md"]
files = sorted({f for g in globs for f in glob.glob(g, recursive=True)})
problems = []
for name in files:
    with open(name, encoding="utf-8") as fh:
        text = fh.read()
    for n, line in enumerate(text.split("\\n"), 1):
        if line != line.rstrip(" \\t"):
            problems.append(f"{name}:{n} MD009 trailing spaces")
    if text and not text.endswith("\\n"):
        problems.append(f"{name}: MD047 file should end with a single newline")
print("note: markdownlint-cli2 not found; ran the built-in MD009/MD047 fallback "
      f"on {len(files)} file(s). Install markdownlint-cli2 for the full CI rule set.")
for p in problems:
    print(p, file=sys.stderr)
sys.exit(1 if problems else 0)
endef
export LINT_FALLBACK

lint: ## Lint Markdown like CI (markdownlint-cli2, or a built-in MD009/MD047 fallback)
	@if command -v markdownlint-cli2 >/dev/null 2>&1; then \\
		echo 'markdownlint-cli2 --config .markdownlint.json $(MD_GLOBS)'; \\
		markdownlint-cli2 --config .markdownlint.json $(MD_GLOBS); \\
	else \\
		$(PYTHON) -c "$$LINT_FALLBACK"; \\
	fi

check: ## Run hub validation, index freshness, managed-doc sync check, and Markdown lint
	$(DESIGN_HUB) validate
	$(DESIGN_HUB) index --check
	$(DESIGN_HUB) sync --check
	$(MAKE) lint
"""


def _render_codeowners(owner: str) -> str:
    lines = [
        "# Design-hub governance and high-altitude architecture owners.",
    ]
    if owner == "@handle":
        lines.append(
            "# TODO: Replace @handle with your real GitHub @handle or @org/team before enabling CODEOWNERS review."
        )
    lines.extend(
        [
            f"/design/00-foundations/ {owner}",
            f"/design/01-context/ {owner}",
            f"/.hub/project.yaml {owner}",
            f"/.github/ {owner}",
            f"/AGENTS.md {owner}",
            f"/CLAUDE.md {owner}",
            f"/skills/ {owner}",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_ci_workflow(framework_repo: str, ref: str, *, strict: bool = False) -> str:
    strict_line = "      strict: true\n" if strict else ""
    return (
        "name: Validate Design Hub\n\n"
        "on:\n"
        "  push:\n"
        "    branches: [main]\n"
        "  pull_request:\n"
        "    # labeled/unlabeled rerun the protected-design diff guard when the\n"
        "    # allow-approved-edit label is added or removed.\n"
        "    types: [opened, synchronize, reopened, labeled, unlabeled]\n\n"
        "permissions:\n"
        "  contents: read\n"
        "  pull-requests: read\n\n"
        "concurrency:\n"
        "  group: validate-${{ github.event.pull_request.number || github.ref }}\n"
        "  cancel-in-progress: true\n\n"
        "jobs:\n"
        "  validate:\n"
        f"    uses: {framework_repo}/.github/workflows/validate-hub.yml@{ref}\n"
        "    with:\n"
        f'      framework-repo: "{framework_repo}"\n'
        f'      framework-ref: "{ref}"\n'
        f"{strict_line}"
    )


def _render_requirements_hub(framework_repo: str, ref: str) -> str:
    return (
        "# Pinned Project Design Hub CLI framework.\n"
        "# Upgrade by bumping the git ref below (and in .github/workflows/validate.yml), then run:\n"
        "#   pip install -r requirements-hub.txt && design-hub sync\n"
        f"design-hub @ git+https://github.com/{framework_repo}.git@{ref}\n"
    )


def build_framework_metadata(
    framework_repo: str,
    framework_ref: str,
    files: list[str],
) -> dict[str, Any]:
    return {
        "package": "design-hub",
        "version": __version__,
        "framework_repo": framework_repo,
        "framework_ref": framework_ref,
        "managed_files": list(files),
    }


def init_hub(
    target: Path,
    *,
    project: str | None = None,
    owner: str = "@handle",
    framework_repo: str = DEFAULT_FRAMEWORK_REPO,
    ref: str | None = None,
    strict: bool = False,
    force: bool = False,
) -> Path:
    """Scaffold a fresh thin design hub at `target`. Raises ValueError on invalid inputs or collision."""
    target = target.resolve()
    files = managed_files()

    project_name = project if project is not None else _default_project_name(target)
    if "\n" in project_name or "\r" in project_name or not project_name.strip():
        raise ValueError("--project must be a non-empty single line.")
    if CONTROL_CHARS.search(project_name):
        raise ValueError(f"--project must not contain control characters: {project_name!r}")
    if CONTROL_CHARS.search(owner) or not OWNER_RE.fullmatch(owner):
        raise ValueError(f"--owner must match @handle or @org/team: {owner!r}")

    framework_ref = ref if ref is not None else f"v{__version__}"
    if (
        not FRAMEWORK_REPO_RE.fullmatch(framework_repo)
        or ".." in framework_repo.split("/")
    ):
        raise ValueError(
            f"--framework-repo must match 'owner/repo' (letters, digits, '.', '_', '-'): {framework_repo!r}"
        )
    if (
        not framework_ref
        or any(c.isspace() for c in framework_ref)
        or CONTROL_CHARS.search(framework_ref)
        or any(c in REF_FORBIDDEN_CHARS for c in framework_ref)
    ):
        raise ValueError(
            f"--ref must be a non-empty git ref without spaces, quotes, or control characters: {framework_ref!r}"
        )

    planned_targets = [
        "design",
        "INDEX.md",
        ".hub/counters.json",
        ".hub/graph.json",
        FRAMEWORK_META_REL.as_posix(),
        "Makefile",
        ".github/CODEOWNERS",
        ".github/workflows/validate.yml",
        "requirements-hub.txt",
        ".gitattributes",
        ".gitignore",
        *files,
    ]
    if not force:
        existing = [rel for rel in planned_targets if (target / rel).exists()]
        if existing:
            raise ValueError(
                f"Refusing to overwrite existing path(s) in {target}: {', '.join(existing)}. "
                "Pass --force to overwrite."
            )

    schema = load_schema(None)
    today = datetime.date.today().strftime("%Y-%m-%d")
    sys_template = load_template(None, "system-context.md")
    sys_rendered = render_template(
        sys_template,
        entity_id="SYS-001",
        title=project_name,
        today=today,
        owner=owner if owner != "@handle" else None,
        parent=None,
        target=None,
    )
    problems = frontmatter_errors(sys_rendered, schema)
    if problems:
        raise ValueError("Generated SYS-001 failed schema validation: " + "; ".join(problems))

    target.mkdir(parents=True, exist_ok=True)

    # 1. Canonical design/ directory skeleton with .gitkeep in empty folders
    for info in schema["x-hub"]["types"].values():
        if "path" in info:
            folder = target / info["path"]
            folder.mkdir(parents=True, exist_ok=True)
            if not any(folder.iterdir()):
                (folder / ".gitkeep").write_text("", encoding="utf-8")

    # 2. Domain-neutral starter docs under design/
    glossary_path = target / "design" / "00-foundations" / "glossary.md"
    glossary_path.parent.mkdir(parents=True, exist_ok=True)
    glossary_path.write_text(_render_glossary(project_name), encoding="utf-8")

    conceptual_path = target / "design" / "01-context" / "conceptual-domain.md"
    conceptual_path.parent.mkdir(parents=True, exist_ok=True)
    conceptual_path.write_text(_render_conceptual_domain(project_name), encoding="utf-8")

    sys_path = target / schema["x-hub"]["types"]["SYS"]["file"]
    sys_path.parent.mkdir(parents=True, exist_ok=True)
    sys_path.write_text(sys_rendered, encoding="utf-8")

    # 3. Empty .hub/counters.json (no .hub/schema.json and no .hub/templates/)
    hub_dir = target / ".hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    (hub_dir / "counters.json").write_text("{}\n", encoding="utf-8")

    # 4. Managed framework docs + .gitattributes + .gitignore
    for rel in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read_asset_bytes(rel))

    (target / ".gitattributes").write_text(
        "* text=auto eol=lf\n"
        "INDEX.md linguist-generated=true\n"
        ".hub/graph.json linguist-generated=true\n"
        ".hub/counters.json linguist-generated=true\n",
        encoding="utf-8",
    )
    (target / ".gitignore").write_text(".venv/\n__pycache__/\n", encoding="utf-8")

    # 5. Thin Makefile, .github/CODEOWNERS, CI caller workflow, requirements-hub.txt, and .hub/framework.json
    (target / "Makefile").write_text(_render_makefile(), encoding="utf-8")

    codeowners_path = target / ".github" / "CODEOWNERS"
    codeowners_path.parent.mkdir(parents=True, exist_ok=True)
    codeowners_path.write_text(_render_codeowners(owner), encoding="utf-8")

    workflow_path = target / ".github" / "workflows" / "validate.yml"
    workflow_path.parent.mkdir(parents=True, exist_ok=True)
    workflow_path.write_text(
        _render_ci_workflow(framework_repo, framework_ref, strict=strict),
        encoding="utf-8",
    )

    (target / "requirements-hub.txt").write_text(
        _render_requirements_hub(framework_repo, framework_ref),
        encoding="utf-8",
    )

    meta = build_framework_metadata(framework_repo, framework_ref, files)
    (target / FRAMEWORK_META_REL).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    # 6. Generate initial INDEX.md and .hub/graph.json
    from design_hub import build_index

    rc = build_index.main(["--root", str(target)])
    if rc != 0:
        raise RuntimeError("Failed to generate initial INDEX.md and .hub/graph.json.")

    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold a new, thin, independent Project Design Hub repository."
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Target directory for the new design hub (default: current directory).",
    )
    parser.add_argument("--project", help="Human-readable project name (default: derived from directory name).")
    parser.add_argument(
        "--owner",
        default="@handle",
        help="Initial owner handle for SYS-001 and .github/CODEOWNERS (default: @handle).",
    )
    parser.add_argument(
        "--framework-repo",
        default=DEFAULT_FRAMEWORK_REPO,
        help=f"GitHub owner/repo hosting the framework package and reusable workflow (default: {DEFAULT_FRAMEWORK_REPO}).",
    )
    parser.add_argument(
        "--ref",
        default=f"v{__version__}",
        help=f"Framework git tag or ref to pin in CI and requirements-hub.txt (default: v{__version__}).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Render strict: true in .github/workflows/validate.yml to fail CI on validation warnings.",
    )
    parser.add_argument("--force", action="store_true", help="Allow initializing into a directory with an existing design/.")
    args = parser.parse_args(argv)

    try:
        dest = init_hub(
            args.path,
            project=args.project,
            owner=args.owner,
            framework_repo=args.framework_repo,
            ref=args.ref,
            strict=args.strict,
            force=args.force,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Initialized thin Project Design Hub at {dest} (design-hub {__version__}).")
    return 0
