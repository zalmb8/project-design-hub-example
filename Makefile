# Use this checkout's .venv when it exists (`make setup` or the Orca setup script creates one per worktree).
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

# Markdown linted by `make lint`; the same globs as the markdownlint step in .github/workflows/validate.yml.
MD_GLOBS := "*.md" "docs/**/*.md" "design/**/*.md" "examples/**/*.md" "skills/**/*.md" ".hub/templates/**/*.md" ".github/PULL_REQUEST_TEMPLATE.md"

.DEFAULT_GOAL := help

.PHONY: help setup validate validate-strict index test lint check check-diff new renumber release-prepare release-tag

help: ## Show this summary of targets and variables
	@echo 'Project Design Hub: make targets'
	@echo ''
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-16s %s\n", $$1, $$2}'
	@echo ''
	@echo 'Variables'
	@echo '  make new             TYPE=cmp TITLE="Billing Service" [OWNER=@handle] [PARENT=SYS-001]'
	@echo '                       [TARGET=CMP-001] [IMPLEMENTS=CMP-004,CTR-002] [ALTITUDE=context]'
	@echo '  make renumber        OLD=CMP-002 NEW=CMP-003 [DRY_RUN=1]'
	@echo '  make check-diff      [BASE=main] [ALLOW=1]   (ALLOW=1 passes --allow-approved-edit)'
	@echo '  make release-prepare VERSION=0.3.0 [DRY_RUN=1]'
	@echo '  make release-tag     VERSION=0.3.0 [MESSAGE="..."] [DRY_RUN=1]'
	@echo '  PYTHON=...           interpreter to use (default: .venv/bin/python, else python3)'

setup: ## Create .venv and install dev dependencies (hash-pinned lock on Python 3.12+)
	@if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
	@if .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then \
		echo 'Python 3.12+: installing hash-pinned requirements-dev.lock'; \
		.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock; \
	else \
		echo "Python $$(.venv/bin/python -c 'import platform; print(platform.python_version())') is older than 3.12," \
			'the lockfile target: installing requirements-dev.txt instead'; \
		.venv/bin/python -m pip install -r requirements-dev.txt; \
	fi

validate: ## Validate frontmatter, links and cross-file rules (warnings do not fail)
	$(PYTHON) scripts/validate.py

validate-strict: ## Validate and treat every warning as an error
	$(PYTHON) scripts/validate.py --strict

index: ## Regenerate INDEX.md and .hub/graph.json
	$(PYTHON) scripts/build_index.py

test: ## Run all nine test suites
	$(PYTHON) tests/test_schema.py
	$(PYTHON) tests/test_templates.py
	$(PYTHON) tests/test_validate.py
	$(PYTHON) tests/test_new_entity.py
	$(PYTHON) tests/test_build_index.py
	$(PYTHON) tests/test_check_diff.py
	$(PYTHON) tests/test_project_repos.py
	$(PYTHON) tests/test_cli.py
	$(PYTHON) tests/test_release.py

# Fallback when markdownlint-cli2 is not installed: checks only MD009 (trailing spaces) and
# MD047 (file ends with one newline) over the same files CI lints.
define LINT_FALLBACK
import glob, sys
globs = ["*.md", "docs/**/*.md", "design/**/*.md", "examples/**/*.md", "skills/**/*.md", ".hub/templates/**/*.md", ".github/PULL_REQUEST_TEMPLATE.md"]
files = sorted({f for g in globs for f in glob.glob(g, recursive=True)})
problems = []
for name in files:
    text = open(name, encoding="utf-8").read()
    for n, line in enumerate(text.split("\n"), 1):
        if line != line.rstrip(" \t"):
            problems.append(f"{name}:{n} MD009 trailing spaces")
    if text and not text.endswith("\n"):
        problems.append(f"{name}: MD047 file should end with a single newline")
print("note: markdownlint-cli2 not found; ran the built-in MD009/MD047 fallback "
      f"on {len(files)} file(s). Install markdownlint-cli2 for the full CI rule set.")
for p in problems:
    print(p, file=sys.stderr)
sys.exit(1 if problems else 0)
endef
export LINT_FALLBACK

lint: ## Lint Markdown like CI (markdownlint-cli2, or a built-in MD009/MD047 fallback)
	@if command -v markdownlint-cli2 >/dev/null 2>&1; then \
		echo 'markdownlint-cli2 --config .markdownlint.json $(MD_GLOBS)'; \
		markdownlint-cli2 --config .markdownlint.json $(MD_GLOBS); \
	else \
		$(PYTHON) -c "$$LINT_FALLBACK"; \
	fi

check: ## Run everything CI runs: schema, validate, index freshness, lint, tests
	$(PYTHON) scripts/gen_schema.py --check
	$(PYTHON) scripts/validate.py
	$(PYTHON) scripts/build_index.py --check
	$(PYTHON) scripts/validate.py --strict --root examples/billing-mvp --schema .hub/schema.json
	$(PYTHON) scripts/build_index.py --check --root examples/billing-mvp --schema .hub/schema.json
	$(MAKE) lint
	$(MAKE) test

check-diff: ## Block in-place edits to approved/active/accepted entities vs BASE (default main)
	@allow_flag=""; \
	case "$$ALLOW" in 1|true|yes) allow_flag="--allow-approved-edit" ;; esac; \
	$(PYTHON) scripts/check_diff.py --base "$${BASE:-main}" $$allow_flag

# TYPE, TITLE, OWNER, PARENT, TARGET, IMPLEMENTS, ALTITUDE, OLD, NEW and DRY_RUN reach the recipes as
# environment variables, so the shell expands them ($$TITLE) and titles with quotes or backslashes
# pass through intact.
new: ## Scaffold an entity with the next unused ID (see Variables)
	@if [ -z "$$TYPE" ] || [ -z "$$TITLE" ]; then \
		echo 'Usage: make new TYPE=cmp TITLE="Billing Service" [OWNER=@handle] [PARENT=SYS-001] [TARGET=CMP-001] [IMPLEMENTS=CMP-004,CTR-002] [ALTITUDE=context]'; \
		exit 1; \
	fi
	$(PYTHON) scripts/new_entity.py --type "$$TYPE" --title "$$TITLE" \
		$${OWNER:+--owner "$$OWNER"} \
		$${PARENT:+--parent "$$PARENT"} \
		$${TARGET:+--target "$$TARGET"} \
		$${IMPLEMENTS:+--implements "$$IMPLEMENTS"} \
		$${ALTITUDE:+--altitude "$$ALTITUDE"}

renumber: ## Give an entity a new ID and rewrite every reference (see Variables)
	@if [ -z "$$OLD" ] || [ -z "$$NEW" ]; then \
		echo 'Usage: make renumber OLD=CMP-002 NEW=CMP-003 [DRY_RUN=1]'; \
		exit 1; \
	fi
	@dry_flag=""; \
	case "$$DRY_RUN" in 1|true|yes) dry_flag="--dry-run" ;; esac; \
	$(PYTHON) scripts/renumber.py --old "$$OLD" --new "$$NEW" $$dry_flag

release-prepare: ## Create release/vVERSION branch and bump all three version files
	@if [ -z "$$VERSION" ]; then \
		echo 'Usage: make release-prepare VERSION=0.3.0 [DRY_RUN=1]'; \
		exit 1; \
	fi
	@dry_flag=""; \
	case "$$DRY_RUN" in 1|true|yes) dry_flag="--dry-run" ;; esac; \
	$(PYTHON) scripts/release.py prepare "$$VERSION" $$dry_flag

release-tag: ## Verify main, parity, tags and CI, then create and push annotated vVERSION tag
	@if [ -z "$$VERSION" ]; then \
		echo 'Usage: make release-tag VERSION=0.3.0 [MESSAGE="..."] [DRY_RUN=1]'; \
		exit 1; \
	fi
	@dry_flag=""; \
	case "$$DRY_RUN" in 1|true|yes) dry_flag="--dry-run" ;; esac; \
	$(PYTHON) scripts/release.py tag "$$VERSION" $${MESSAGE:+--message "$$MESSAGE"} $$dry_flag
