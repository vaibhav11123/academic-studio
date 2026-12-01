# PyPI publish (Trusted Publishing)

Academic Studio uses the PyPA split-job pattern: **build on every version tag**, **upload to PyPI only when explicitly enabled**.

Package name: `academic-studio`  
Project (after first upload): https://pypi.org/project/academic-studio/  
Workflow: `.github/workflows/publish-pypi.yml`

## Current status

| Step | State |
| --- | --- |
| Wheel/sdist build on `v*` tags | Implemented — attaches to GitHub Release |
| Pending Trusted Publisher on PyPI | **Registered** for `academic-studio` → `vaibhav11123/academic-studio` / `publish-pypi.yml` / Environment `(Any)` or `pypi` |
| GitHub Environment `pypi` | **Exists** — publish job uses `environment: pypi` |
| Repo variable `ENABLE_PYPI_PUBLISH=true` | Owner sets for tag/release auto-upload; `workflow_dispatch` with confirm=`publish` also uploads |
| First upload / project creation | Pending — 2026-12-01 dispatch built OK then failed because `SHA256SUMS.txt` was in the publish artifact (`InvalidDistribution`). Fixed by keeping checksums in a separate artifact. Re-run **Actions → publish-pypi → confirm=`publish`**. |

You do **not** need a PyPI Organization. Pending publishers live under [Account → Publishing](https://pypi.org/manage/account/publishing/), not Organizations.

## Enable upload

1. Confirm the pending publisher still lists:
   - Project: `academic-studio`
   - Owner / repo: `vaibhav11123` / `academic-studio`
   - Workflow: `publish-pypi.yml`
   - Environment: `(Any)` is OK with our workflow’s `pypi` environment (PyPI allows any GHA environment when the publisher field is blank).
2. Create GitHub Environment **`pypi`** on the repo.
3. Set Actions variable **`ENABLE_PYPI_PUBLISH`** = `true`.
4. Merge the publish-hardening workflow to `main` if not already merged.
5. Either:
   - push a new version tag (`v0.1.1`, …), or
   - **Actions → publish-pypi → Run workflow** with confirm = `publish`.

### API token fallback

If OIDC still fails after the pending publisher is set:

1. Create a project-scoped PyPI API token (after first upload) or account token for the first upload.
2. Add repository secret `PYPI_API_TOKEN`.
3. Keep `ENABLE_PYPI_PUBLISH=true`. The publish job prefers the token when the secret is non-empty.

## Disable

Unset `ENABLE_PYPI_PUBLISH` (or set it to anything other than `true`). Tag builds still attach wheels/sdists to the GitHub Release and stay green.

## After publish

- Install: `uvx academic-studio` / `uv tool install academic-studio` / `pip install academic-studio`
- Downloads: see [docs/METRICS.md](METRICS.md) (pypistats + Release assets)
- Re-publish MCP Registry with a PyPI package entry once the project exists (workflow already re-adds it when `pypi.org/pypi/academic-studio/json` responds)
