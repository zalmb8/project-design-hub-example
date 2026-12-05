# Packaging & Thin Project Design Hubs

The Project Design Hub framework is packaged as an installable Python CLI (`design-hub`) paired with a reusable GitHub Actions workflow (`.github/workflows/validate-hub.yml`).

Downstream project design hubs stay ultra-thin: they hold only their own `design/`, `INDEX.md`, `.hub/{graph,counters,framework}.json`, managed docs (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `skills/*.md`), a thin `Makefile`, `requirements-hub.txt`, and a thin CI caller workflow—with **zero** copies of `scripts/`, `.hub/schema.json`, or `.hub/templates/`.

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
- Framework-managed docs: `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `skills/*.md`, and `.gitattributes`
- Thin `Makefile` delegating every command to `design-hub`
- Thin `requirements-hub.txt` pinning the framework tag
- Thin `.github/workflows/validate.yml` calling `.github/workflows/validate-hub.yml@<ref>`

`design-hub init` refuses to overwrite an existing `design/` directory unless `--force` is passed.

---

## 3. Day-to-Day CLI Commands

All commands default `--root` to the current working directory and fall back automatically to the schema and templates bundled inside the `design-hub` package:

```bash
design-hub validate [--root PATH] [--strict]
design-hub index [--root PATH] [--check]
design-hub new --type cmp --title "Billing Service" --owner @team --parent SYS-001
design-hub renumber --old CMP-002 --new CMP-003 [--dry-run]
design-hub check-diff [--base main] [--working-tree] [--allow-approved-edit]
design-hub sync [--root PATH] [--check] [--dry-run]
```

### Optional Local Overrides

If a project hub needs a custom template or schema extension, place `.hub/templates/<template>.md` or `.hub/schema.json` in the hub root. `design-hub` checks `--root/.hub/` first and falls back to the bundled package assets when absent.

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

`design-hub sync` never modifies `design/`, `INDEX.md`, `.hub/graph.json`, or `.hub/counters.json`.
