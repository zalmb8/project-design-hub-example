# Packaging & Thin Project Design Hubs

The Project Design Hub framework is packaged as an installable Python CLI (`design-hub`) paired with a reusable GitHub Actions workflow (`.github/workflows/validate-hub.yml`).

Downstream project design hubs stay ultra-thin: they hold only their own `design/`, `INDEX.md`, `.hub/{graph,counters,framework}.json` (plus an optional `.hub/project.yaml` for external code repositories), managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `.github/PULL_REQUEST_TEMPLATE.md`, `skills/*.md`), a repo-owned `.github/CODEOWNERS`, a thin `Makefile`, `requirements-hub.txt`, and a thin CI caller workflow—with **zero** copies of `scripts/`, `.hub/schema.json`, `.hub/project.schema.json`, or `.hub/templates/` (including `.hub/templates/project.yaml`).

---

## 1. Install `design-hub`

### Prerequisite: Cut a Framework Release Tag (Once)

Before installing from a pinned tag (such as `@v0.1.0`), make sure the framework repository has that annotated tag pushed to GitHub (see [docs/releasing.md](releasing.md) for the enforced release workflow using `make release-prepare`, `make release-tag`, and `.github/workflows/release.yml`):

```bash
git tag -a v0.1.0 -m "v0.1.0: Initial packaged design-hub framework" && git push origin v0.1.0
```

### Install from the Pinned Tag

Install from the pinned git tag (recommended for repeatable upgrades):

```bash
pip install "design-hub @ git+https://github.com/<owner>/<framework-repo>.git@v0.1.0"
design-hub --version
```

For local development inside this framework repository:

```bash
pip install --no-build-isolation -e .
```

---

## 2. Bootstrap a New Thin Design Hub

Create a fresh, independent design hub repository:

```bash
design-hub init ./my-project-design-hub \
  --project "My Project" \
  --owner "@your-handle" \
  --framework-repo "<owner>/<framework-repo>" \
  --ref "v0.1.0"
```

Pass `--strict` to `design-hub init` to render `strict: true` in `.github/workflows/validate.yml` from Day 1 (failing CI on validation warnings such as promoted entities without an approving `REV`).

What `design-hub init` creates:

- Canonical `design/` folders with `.gitkeep` placeholders and domain-neutral starters (`glossary.md`, `conceptual-domain.md`, and `draft` `SYS-001` in `design/01-context/system-context.md`)
- Empty `.hub/counters.json` (`{}`), generated `INDEX.md` and `.hub/graph.json`, and `.hub/framework.json`
- Framework-managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `.github/PULL_REQUEST_TEMPLATE.md`, `skills/*.md`), plus `.gitattributes` and `.gitignore`
- Starter `.github/CODEOWNERS` seeded from `--owner` (protecting `/design/00-foundations/`, `/design/01-context/`, `/.hub/project.yaml`, `/.github/`, `/AGENTS.md`, `/CLAUDE.md`, and `/skills/`; scaffolded once and never overwritten by `design-hub sync`)
- Thin `Makefile` delegating every command (including `make github-setup`) to `design-hub`
- Thin `requirements-hub.txt` pinning the framework tag
- Thin `.github/workflows/validate.yml` calling `.github/workflows/validate-hub.yml@<ref>` (with `strict: true` when `--strict` is passed)

`design-hub init` refuses to overwrite an existing `design/` directory or any pre-existing target file (`Makefile`, `AGENTS.md`, `.github/CODEOWNERS`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/workflows/validate.yml`, `INDEX.md`, etc.) unless `--force` is passed.

### Optional: Connect External Code Repositories (`.hub/project.yaml`)

When a thin design hub lives in its own repository separate from implementation code, add `.hub/project.yaml` at the hub root to declare one or more external repositories (starter template bundled at `.hub/templates/project.yaml`):

```yaml
project: "My Project"
repos:
  service-repo:
    url: "https://github.com/my-user/service-repo"
    default_branch: "main"
    description: "Primary backend service repository"
  web-app:
    url: "git@github.com:my-user/web-app.git"
    default_branch: "main"
    description: "Customer-facing web application"
```

- **Schema:** `repos` is required and maps lowercase-hyphenated aliases (`^[a-z0-9][a-z0-9-]*$`) to objects with a required scheme-based (`https://...`, `ssh://...`) or SCP-style git `url` (`git@host:org/repo.git`), plus optional `default_branch` and `description`. Top-level `project` is optional.
- **Entity usage:** `CMP`, `EPC`, `STR`, and `VER` entities declare `repos: [<alias>, ...]` in frontmatter. In multi-repo hubs, qualify story (`STR`) target paths as `<alias>:path/to/file` (for example, `service-repo:src/api/routes.py`) and state which repo alias runs each `VER` command (for example, `# Repo: service-repo`).
- **Validation & indexing:** `design-hub validate` validates `.hub/project.yaml` against the bundled `.hub/project.schema.json` automatically (with zero local schema files required) and enforces `repos_must_be_declared` (error) and `child_repos_within_epic` (warning). `design-hub index` surfaces top-level `project` and `repos` metadata (as well as per-entity `repos`) in `.hub/graph.json`.

---

## 3. Apply GitHub Governance (`design-hub github-setup`)

First, initialize Git in the newly scaffolded hub and push it to a new GitHub repository (requires an authenticated `gh` CLI):

```bash
cd ./my-project-design-hub && git init && git add -A && git commit -m "Initialize design hub"
gh repo create my-project-design-hub --private --source=. --push
```

Then apply branch protection, the override label, and repository cleanup settings in one idempotent command (`--dry-run` works offline without `gh`):

```bash
# Preview exact ruleset JSON, label, and repo settings (works without gh auth)
design-hub github-setup --dry-run

# Export structured JSON summary of the planned configuration
design-hub github-setup --repo my-user/my-project-design-hub --team --dry-run --json

# Apply in solo mode (0 required approving reviews, CODEOWNERS optional)
design-hub github-setup

# Apply in team mode (1 required approving review + CODEOWNERS review)
design-hub github-setup --team

# Target a specific repository explicitly (overrides git remote 'origin')
design-hub github-setup --repo my-user/my-project-design-hub --team
```

Equivalent `Makefile` shortcut inside a thin hub: `make github-setup [REPO=owner/repo] [TEAM=1] [DRY_RUN=1]`.

Optional flags customize detection and naming: `--root PATH` (git repo root for `origin` remote detection), `--check-context NAME` (default `"validate / validate"` for reusable `validate-hub.yml`; pass `--check-context validate` when running against a repository using a direct workflow such as this framework repo), `--allow-label NAME` (default `"allow-approved-edit"`), and `--ruleset-name NAME` (default `"Protect main"`).

### What Is Configured Automatically

| Source | Setting | Details |
| :--- | :--- | :--- |
| `design-hub init` | `.github/CODEOWNERS` | Protects `00-foundations/`, `01-context/`, `.hub/project.yaml`, `.github/`, `AGENTS.md`, `CLAUDE.md`, and `skills/` using `--owner` (never overwritten by `sync`). |
| `design-hub init` & `sync` | `.github/PULL_REQUEST_TEMPLATE.md` | Standardizes PR checklists, `REV` links, and `allow-approved-edit` justifications. |
| `design-hub init` | `.github/workflows/validate.yml` | Runs validation, index freshness, managed-doc sync, Markdown lint, and the protected-design diff guard on PRs. |
| `design-hub github-setup` | Default-branch Ruleset (`Protect main`) | Blocks deletion and force-pushes on `~DEFAULT_BRANCH`, requires pull requests with conversation resolution and stale-review dismissal, requires up-to-date `validate / validate` GitHub Actions checks (integration ID `15368`), and sets `required_approving_review_count: 1` + `require_code_owner_review: true` when `--team` is passed (idempotent `POST`/`PUT`). |
| `design-hub github-setup` | `allow-approved-edit` PR label | Creates or updates the `#d93f0b` override label used by the protected-design diff guard (`gh label create --force`). |
| `design-hub github-setup` | Auto-delete head branches | Sets `delete_branch_on_merge=true` on the repository via `gh api -X PATCH`. |

### Manual Repository Governance

A few repository-level governance controls depend on maintainer policy or live on the separate framework repository and are configured manually:

| Governance Control | Scope | What to Configure Manually |
| :--- | :--- | :--- |
| **Collaborator permissions for `allow-approved-edit`** | Repo Collaborators | Any collaborator with triage or write access can add or remove PR labels—including `allow-approved-edit`. Only grant collaborator access to trusted maintainers so untrusted contributors cannot self-authorize in-place edits to approved designs. |
| **Tag Rulesets on the Framework Repo** | Framework Repo | Add a GitHub **Tag Ruleset** targeting `refs/tags/v*` (blocking deletion and updates) on the framework repository so pinned downstream tags (`@v0.1.0`, etc.) are immutable. |
| **Switching to strict CI validation** | Per-Hub Workflow | Once a hub is past initial drafting and ready to require an approving `REV` for every promoted entity, set `strict: true` in `.github/workflows/validate.yml` (or pass `--strict` to `design-hub init` from Day 1). |

---

## 4. Day-to-Day CLI Commands

All commands default `--root` to the current working directory and fall back automatically to the schemas (`.hub/schema.json`, `.hub/project.schema.json`) and templates (`.hub/templates/*.md`, `.hub/templates/project.yaml`) bundled inside the `design-hub` package:

```bash
design-hub validate [--root PATH] [--schema PATH] [--strict]
design-hub index [--root PATH] [--schema PATH] [--check]
design-hub new --type cmp --title "Billing Service" --owner @team --parent SYS-001
design-hub renumber --old CMP-002 --new CMP-003 [--dry-run]
design-hub check-diff [--base main] [--working-tree] [--allow-approved-edit]
design-hub sync [--root PATH] [--check] [--dry-run] [--templates] [--strict-templates]
design-hub github-setup [--repo OWNER/REPO] [--root PATH] [--team] [--check-context NAME] [--allow-label NAME] [--ruleset-name NAME] [--dry-run] [--json]
```

### Optional Local Overrides

If a project hub needs custom templates or schema extensions, place `.hub/templates/<template>.md`, `.hub/schema.json`, or `.hub/project.schema.json` in the hub root (bundled assets—including `.hub/project.schema.json` and `.hub/templates/project.yaml`—resolve from `--root/.hub/` first and fall back to the package assets when absent). When `--schema PATH` is passed to `validate` or `index`, that schema is used directly (and `validate` checks for `project.schema.json` beside `PATH` before falling back to `--root/.hub/` and the bundled asset).

A local template override is the hub's own copy: framework upgrades no longer reach it, and by default `design-hub sync` never overwrites it. Instead, every `design-hub sync` run (including `--check` and `--dry-run`) prints a `NOTE` to stderr listing each `.hub/templates/` file that differs from the template bundled with the installed `design-hub` version (line-ending differences are ignored). By default the note never changes the exit code. Two opt-in flags change that:

| Command | Effect on drifted local overrides | Exit code on template drift |
| :--- | :--- | :--- |
| `design-hub sync` / `design-hub sync --check` | `NOTE` on stderr only | `0` |
| `design-hub sync --templates` | Overwrites each **existing** drifted override with the bundled template and prints `Refreshed <path>`. It never creates `.hub/templates/` or adds templates a hub does not already override. | `0` |
| `design-hub sync --dry-run --templates` | Prints `Would refresh <path>`; writes nothing | `0` |
| `design-hub sync --check --templates` | Writes nothing; reports drift as `ERROR` | `1` |
| `design-hub sync --strict-templates` (with or without `--check`) | Writes nothing to templates; reports drift as `ERROR`. Use it in CI to keep overrides fresh. | `1` |

`--templates` replaces your customizations, so run it only when the override was an unmodified copy, or merge your changes back afterwards. Otherwise merge the bundled changes by hand, or delete the override to fall back to the bundled template. Thin hubs can pass the same flags through `make sync TEMPLATES=1` or `make sync CHECK=1 STRICT_TEMPLATES=1`.

---

## 5. Reusable GitHub Actions Workflow

Thin hubs validate every push and pull request by calling `.github/workflows/validate-hub.yml`:

```yaml
jobs:
  validate:
    uses: <owner>/<framework-repo>/.github/workflows/validate-hub.yml@v0.1.0
    with:
      framework-repo: "<owner>/<framework-repo>"
      framework-ref: "v0.1.0"
      strict: false
      run-diff-guard: true
```

### Workflow Inputs

| Input | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `python-version` | `string` | `"3.12"` | Python version used to run `design-hub`. |
| `strict` | `boolean` | `false` | Pass `--strict` to `design-hub validate`. |
| `framework-ref` | `string` | `"main"` | Git tag, branch, or SHA of the framework to install. |
| `framework-repo` | `string` | `""` | Optional `owner/repo` override; when empty, installs `requirements-hub.txt` if present. |
| `allow-approved-edit-label` | `string` | `"allow-approved-edit"` | PR label that overrides the protected-design diff guard. |
| `run-diff-guard` | `boolean` | `true` | Run `design-hub check-diff` on pull requests. |

---

## 6. Upgrading a Thin Hub

When a new framework version is tagged (for example, `v0.2.0`):

1. Bump the tag in `requirements-hub.txt` and `.github/workflows/validate.yml` (and `.hub/framework.json`'s `framework_ref` if tracked).
2. Reinstall the updated CLI and sync managed docs:

```bash
pip install --upgrade -r requirements-hub.txt
design-hub sync --dry-run   # preview changes
design-hub sync             # update AGENTS.md, CLAUDE.md, CONTRIBUTING.md, .markdownlint.json, .github/PULL_REQUEST_TEMPLATE.md, skills/*.md
design-hub validate
design-hub index --check
```

`design-hub sync` never modifies `design/`, `INDEX.md`, `.hub/graph.json`, `.hub/counters.json`, `.hub/project.yaml`, or `.github/CODEOWNERS`.

### How Template Changes Reach a Hub

Entity templates (`.hub/templates/*.md`, such as the `REV` template `review.md`) are not managed files, because a thin hub holds no copy of them:

| Hub layout | How it gets new templates |
| :--- | :--- |
| Thin hub (no `.hub/templates/`) | Automatically. `design-hub new` reads the templates bundled with the installed package, so bumping the pinned tag (step 1) and running `pip install --upgrade -r requirements-hub.txt` is the whole upgrade. |
| Hub with local overrides in `.hub/templates/` | Per override. `design-hub sync` lists each override that differs from the bundled template (see [Optional Local Overrides](#optional-local-overrides)). Merge the changes by hand, run `design-hub sync --templates` to replace the drifted overrides with the bundled templates, or delete an override. Add `--strict-templates` to the CI check to fail on drift. |
| Hub cloned or copied from a framework checkout, with a full, unmodified `.hub/templates/` | Delete `.hub/templates/` (or just the files you never changed). The hub then uses the bundled templates, picks up future template changes automatically, and `sync` stops printing the drift `NOTE`. To keep the local copies instead, run `design-hub sync --templates` after each upgrade. |

Skills (`skills/*.md`) are managed files, so `design-hub sync` rewrites them. A skill and the template it fills (for example, `skills/advisory-review.md` and `review.md`) change together in one framework release, so upgrade the package and run `sync` together.
