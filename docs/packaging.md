# Packaging & Thin Project Design Hubs

The Project Design Hub framework is packaged as an installable Python CLI (`design-hub`) paired with a reusable GitHub Actions workflow (`.github/workflows/validate-hub.yml`).

Downstream project design hubs stay ultra-thin: they hold only their own `design/`, `INDEX.md`, `.hub/{graph,counters,framework}.json` (plus an optional `.hub/project.yaml` for external code repositories), managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `skills/*.md`), a thin `Makefile`, `requirements-hub.txt`, and a thin CI caller workflow—with **zero** copies of `scripts/`, `.hub/schema.json`, `.hub/project.schema.json`, or `.hub/templates/` (including `.hub/templates/project.yaml`).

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

What `design-hub init` creates:

- Canonical `design/` folders with `.gitkeep` placeholders and domain-neutral starters (`glossary.md`, `conceptual-domain.md`, and `draft` `SYS-001` in `design/01-context/system-context.md`)
- Empty `.hub/counters.json` (`{}`), generated `INDEX.md` and `.hub/graph.json`, and `.hub/framework.json`
- Framework-managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `skills/*.md`), plus `.gitattributes` and `.gitignore`
- Thin `Makefile` delegating every command to `design-hub`
- Thin `requirements-hub.txt` pinning the framework tag
- Thin `.github/workflows/validate.yml` calling `.github/workflows/validate-hub.yml@<ref>`

`design-hub init` refuses to overwrite an existing `design/` directory or any pre-existing target file (`Makefile`, `AGENTS.md`, `.github/workflows/validate.yml`, `INDEX.md`, etc.) unless `--force` is passed.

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

## 3. Day-to-Day CLI Commands

All commands default `--root` to the current working directory and fall back automatically to the schemas (`.hub/schema.json`, `.hub/project.schema.json`) and templates (`.hub/templates/*.md`, `.hub/templates/project.yaml`) bundled inside the `design-hub` package:

```bash
design-hub validate [--root PATH] [--schema PATH] [--strict]
design-hub index [--root PATH] [--schema PATH] [--check]
design-hub new --type cmp --title "Billing Service" --owner @team --parent SYS-001
design-hub renumber --old CMP-002 --new CMP-003 [--dry-run]
design-hub check-diff [--base main] [--working-tree] [--allow-approved-edit]
design-hub sync [--root PATH] [--check] [--dry-run]
```

### Optional Local Overrides

If a project hub needs custom templates or schema extensions, place `.hub/templates/<template>.md`, `.hub/schema.json`, or `.hub/project.schema.json` in the hub root (bundled assets—including `.hub/project.schema.json` and `.hub/templates/project.yaml`—resolve from `--root/.hub/` first and fall back to the package assets when absent). When `--schema PATH` is passed to `validate` or `index`, that schema is used directly (and `validate` checks for `project.schema.json` beside `PATH` before falling back to `--root/.hub/` and the bundled asset).

---

## 4. Reusable GitHub Actions Workflow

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

## 5. Upgrading a Thin Hub

When a new framework version is tagged (for example, `v0.2.0`):

1. Bump the tag in `requirements-hub.txt` and `.github/workflows/validate.yml` (and `.hub/framework.json`'s `framework_ref` if tracked).
2. Reinstall the updated CLI and sync managed docs:

```bash
pip install --upgrade -r requirements-hub.txt
design-hub sync --dry-run   # preview changes
design-hub sync             # update AGENTS.md, CLAUDE.md, CONTRIBUTING.md, skills/*.md, .markdownlint.json
design-hub validate
design-hub index --check
```

`design-hub sync` never modifies `design/`, `INDEX.md`, `.hub/graph.json`, `.hub/counters.json`, or `.hub/project.yaml`.
