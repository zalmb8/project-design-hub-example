# Packaging & Thin Project Design Hubs

The Project Design Hub framework is packaged as an installable Python CLI (`design-hub`) paired with a reusable GitHub Actions workflow (`.github/workflows/validate-hub.yml`).

Downstream project design hubs stay ultra-thin: they hold only their own `design/`, `INDEX.md`, `.hub/{graph,counters,framework}.json` (plus an optional `.hub/project.yaml` for external code repositories), managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `.github/PULL_REQUEST_TEMPLATE.md`, `skills/*.md`), a repo-owned `.github/CODEOWNERS`, a thin `Makefile`, `requirements-hub.txt`, and a thin CI caller workflow—with **zero** copies of `scripts/`, `.hub/schema.json`, `.hub/project.schema.json`, or `.hub/templates/` (including `.hub/templates/project.yaml`).

---

## 1. Install `design-hub`

Install from a pinned git tag (recommended for repeatable upgrades):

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
  --owner "@my-org/arch" \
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
    url: "https://github.com/my-org/service-repo"
    default_branch: "main"
    description: "Primary backend service repository"
  web-app:
    url: "git@github.com:my-org/web-app.git"
    default_branch: "main"
    description: "Customer-facing web application"
```

- **Schema:** `repos` is required and maps lowercase-hyphenated aliases (`^[a-z0-9][a-z0-9-]*$`) to objects with a required scheme-based (`https://...`, `ssh://...`) or SCP-style git `url` (`git@host:org/repo.git`), plus optional `default_branch` and `description`. Top-level `project` is optional.
- **Entity usage:** `CMP`, `EPC`, `STR`, and `VER` entities declare `repos: [<alias>, ...]` in frontmatter. In multi-repo hubs, qualify story (`STR`) target paths as `<alias>:path/to/file` (for example, `service-repo:src/api/routes.py`) and state which repo alias runs each `VER` command (for example, `# Repo: service-repo`).
- **Validation & indexing:** `design-hub validate` validates `.hub/project.yaml` against the bundled `.hub/project.schema.json` automatically (with zero local schema files required) and enforces `repos_must_be_declared` (error) and `child_repos_within_epic` (warning). `design-hub index` surfaces top-level `project` and `repos` metadata (as well as per-entity `repos`) in `.hub/graph.json`.

---

## 3. Apply GitHub Governance (`design-hub github-setup`)

After pushing the initialized hub to GitHub, apply branch protection, the override label, and repository cleanup settings in one idempotent command (requires an authenticated `gh` CLI; `--dry-run` works offline without `gh`):

```bash
# Preview exact ruleset JSON, label, and repo settings (works without gh auth)
design-hub github-setup --dry-run

# Export structured JSON for Org Rulesets or Terraform
design-hub github-setup --repo my-org/my-project-design-hub --team --dry-run --json

# Apply in solo mode (0 required approving reviews, CODEOWNERS optional)
design-hub github-setup

# Apply in team mode (1 required approving review + CODEOWNERS review)
design-hub github-setup --team

# Target a specific repository explicitly (overrides git remote 'origin')
design-hub github-setup --repo my-org/my-project-design-hub --team
```

Equivalent `Makefile` shortcut inside a thin hub: `make github-setup [REPO=owner/repo] [TEAM=1] [DRY_RUN=1]`.

### What Is Configured Automatically

| Source | Setting | Details |
| :--- | :--- | :--- |
| `design-hub init` | `.github/CODEOWNERS` | Protects `00-foundations/`, `01-context/`, `.hub/project.yaml`, `.github/`, `AGENTS.md`, `CLAUDE.md`, and `skills/` using `--owner` (never overwritten by `sync`). |
| `design-hub init` & `sync` | `.github/PULL_REQUEST_TEMPLATE.md` | Standardizes PR checklists, `REV` links, and `allow-approved-edit` justifications. |
| `design-hub init` | `.github/workflows/validate.yml` | Runs validation, index freshness, managed-doc sync, Markdown lint, and the protected-design diff guard on PRs. |
| `design-hub github-setup` | Default-branch Ruleset (`Protect main`) | Blocks deletion and force-pushes on `~DEFAULT_BRANCH`, requires pull requests with conversation resolution and stale-review dismissal, requires up-to-date `validate / validate` GitHub Actions checks (integration ID `15368`), and sets `required_approving_review_count: 1` + `require_code_owner_review: true` when `--team` is passed (idempotent `POST`/`PUT`). |
| `design-hub github-setup` | `allow-approved-edit` PR label | Creates or updates the `#d93f0b` override label used by the protected-design diff guard (`gh label create --force`). |
| `design-hub github-setup` | Auto-delete head branches | Sets `delete_branch_on_merge=true` on the repository via `gh api -X PATCH`. |

### Manual / Org-Level Governance (Cannot Be Automated Per-Repo)

Some GitHub controls live at the Organization/Enterprise level or depend on team policy and cannot be safely automated by a per-repo setup command:

| Governance Control | Scope | What to Configure Manually |
| :--- | :--- | :--- |
| **GitHub Organization Rulesets** | Org | For zero-touch Day-0 governance across every design hub at work, run `design-hub github-setup --team --dry-run --json` and apply the `.ruleset` payload once as an **Organization Ruleset** targeting repository name pattern `*-design-hub` or a custom repository property (for example, `type: design-hub`). |
| **GitHub Merge Queue** | Org / Enterprise | On high-concurrency design hubs, enable **Merge Queue** on the default branch (GitHub Org/Enterprise plans) to serialize merges and prevent sequential ID / `.hub/counters.json` races across parallel PRs. |
| **Restricting `allow-approved-edit` label permissions** | Repo / Org Roles | Anyone with GitHub **Triage** or **Write** access can add or remove PR labels—including `allow-approved-edit`. Restrict Triage/Write roles to authorized maintainers so untrusted contributors cannot self-authorize in-place edits to approved designs. |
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
design-hub sync [--root PATH] [--check] [--dry-run]
design-hub github-setup [--repo OWNER/REPO] [--team] [--dry-run] [--json]
```

### Optional Local Overrides

If a project hub needs custom templates or schema extensions, place `.hub/templates/<template>.md`, `.hub/schema.json`, or `.hub/project.schema.json` in the hub root (bundled assets—including `.hub/project.schema.json` and `.hub/templates/project.yaml`—resolve from `--root/.hub/` first and fall back to the package assets when absent). When `--schema PATH` is passed to `validate` or `index`, that schema is used directly (and `validate` checks for `project.schema.json` beside `PATH` before falling back to `--root/.hub/` and the bundled asset).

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
