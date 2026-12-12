# Releasing `design-hub`

This repository ships the `design-hub` CLI, bundled schemas/templates/skills, and the reusable CI workflow via immutable `vX.Y.Z` Git tags and GitHub Releases.

Framework release steps live here (not in `CONTRIBUTING.md` or `AGENTS.md`) so they are not synced into downstream thin hubs.

---

## What Is Enforced Automatically

Rather than relying on manual double-checking, the release guards are enforced in code, GitHub rulesets, and CI:

| Guard | Where It Is Enforced | What It Prevents |
| :--- | :--- | :--- |
| **Version parity across `pyproject.toml`, `setup.py`, and `src/design_hub/__init__.py`** | `tests/test_cli.py`, `tests/test_release.py`, `scripts/release.py` | Shipping a mismatched version in one of the three package files. |
| **Strict monotonic semver (`X.Y.Z`) above current version and all `v*` tags** | `scripts/release.py` (`prepare` & `tag`), `tests/test_release.py` | Malformed versions, downgrades, or colliding with an already-shipped tag. |
| **Branch protection & green CI before merge** | GitHub `Protect main` ruleset + `.github/workflows/validate.yml` | Direct pushes to `main` or merging a failing version bump. |
| **Tagging only merged, CI-green `origin/main` matching the package version** | `scripts/release.py tag` | Tagging a feature branch, stale local `main`, unmerged bump, or failing commit. |
| **Immutable `v*` release tags** | GitHub `Immutable release tags (v*)` ruleset | Moving or deleting a tag that downstream hubs pin in `requirements-hub.txt`. |
| **Tag verification, full checks, wheel build, and GitHub Release publication** | `.github/workflows/release.yml` (`scripts/release.py verify-tag`) | Publishing a GitHub Release for a mismatched tag, off-`main` commit, or broken wheel. |

---

## When to Release

Do **not** cut a release on every merge to `main`. Downstream hubs pin explicit tags (`@v0.2.0`) in `requirements-hub.txt` and `.github/workflows/validate.yml`, so only release when `main` contains changes that affect downstream consumers:

- **Cut a release when `main` changes any packaged or reusable surface:**
  - `src/design_hub/` (CLI commands, validation, indexing, sync, init, GitHub setup)
  - `.hub/schema.json`, `.hub/project.schema.json`, or `.hub/templates/`
  - Framework-managed files synced by `design-hub sync` (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `.markdownlint.json`, `.github/PULL_REQUEST_TEMPLATE.md`, `skills/*.md`)
  - `.github/workflows/validate-hub.yml` (reusable CI workflow)
- **Skip a release for framework-repo-only changes:** internal tests (`tests/`), maintainer scripts (`scripts/release.py`), root `Makefile`, `.github/workflows/validate.yml` or `release.yml`, `docs/`, `README.md`, or `examples/billing-mvp/`. Let those sit on `main` until the next consumer-facing release.

## Versioning Policy (SemVer)

- **Patch (`0.x.Y`):** Bug fixes, doc/template typo fixes, or internal refactors with no new CLI flags or breaking workflow changes.
- **Minor (`0.X.0`):** New CLI flags, new skill/template workflow sections, or additive schema/validator rules.
- **Major (`X.0.0`):** Breaking schema, CLI, or thin-hub layout changes.

Because `v*` tags are immutable on GitHub, decide the version bump before running `release-tag`.

---

## Cutting a Release

### 1. Prepare the Version Bump Branch

From a clean `main` checkout:

```bash
make release-prepare VERSION=0.3.0 DRY_RUN=1   # optional preview
make release-prepare VERSION=0.3.0
```

`scripts/release.py prepare` verifies `main == origin/main`, checks that `0.3.0` is strictly newer than the current version and every local/remote `v*` tag, creates `release/v0.3.0`, and updates `pyproject.toml`, `setup.py`, and `src/design_hub/__init__.py` together.

### 2. Verify, Open PR, and Merge to `main`

```bash
make check
git add pyproject.toml setup.py src/design_hub/__init__.py
git commit -m "Release v0.3.0"
git push -u origin release/v0.3.0
gh pr create --title "Release v0.3.0" --fill
```

Wait for `Validate Design Hub / validate` CI to pass, merge the PR to `main`, and pull `main`:

```bash
git checkout main
git pull --ff-only --prune origin main
git branch -d release/v0.3.0
```

### 3. Tag and Trigger Automated Release Publication

```bash
make release-tag VERSION=0.3.0 DRY_RUN=1       # optional dry run of all guards
make release-tag VERSION=0.3.0
```

`scripts/release.py tag` refuses to proceed unless:

- you are on a clean `main` matching `origin/main`;
- all three package version files declare `0.3.0`;
- `v0.3.0` does not exist locally or on `origin` and is higher than every existing `v*` tag; and
- the `validate` CI check succeeded on `HEAD`.

Once `v0.3.0` is pushed, `.github/workflows/release.yml` runs `scripts/release.py verify-tag`, runs `make check` and `ruff`, builds the wheel (`pip wheel`), and publishes the GitHub Release with generated PR notes and thin-hub upgrade instructions.

---

## Upgrading Downstream Hubs

See [Upgrading a Thin Hub](packaging.md#6-upgrading-a-thin-hub) in `docs/packaging.md`.
