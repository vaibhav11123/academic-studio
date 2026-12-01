# PyPI publish (Trusted Publishing)

Academic Studio uses the PyPA split-job pattern: **build on every version tag**, **upload to PyPI only when explicitly enabled**.

## Why tag CI used to go red

`publish-pypi` attempted OIDC Trusted Publishing on every `v*` tag. PyPI returned `invalid-publisher` because no matching Trusted Publisher (pending or active) existed for this repository/workflow/environment. That is a configuration gap, not a packaging bug.

## Enable upload (pick one)

### A. Trusted Publishing (preferred)

1. Create the GitHub Environment `pypi` on `vaibhav11123/academic-studio` (Settings → Environments). Optionally require reviewers.
2. On [PyPI Trusted Publishers](https://pypi.org/manage/account/publishing/) (pending publisher if the project does not exist yet), register:
   - Owner: `vaibhav11123`
   - Repository: `academic-studio`
   - Workflow: `publish-pypi.yml`
   - Environment name: `pypi` (must match exactly)
3. Set repository variable `ENABLE_PYPI_PUBLISH` = `true` (Settings → Secrets and variables → Actions → Variables).
4. Push a new version tag, or run **Actions → publish-pypi → Run workflow** with confirm=`publish`.

### B. API token (fallback)

1. Create a PyPI project-scoped API token.
2. Add repository secret `PYPI_API_TOKEN`.
3. Set `ENABLE_PYPI_PUBLISH` = `true`, or use workflow_dispatch with confirm=`publish`.
4. The publish job prefers the API token when the secret is non-empty; otherwise it uses OIDC.

## Disable

Unset `ENABLE_PYPI_PUBLISH` (or set it to anything other than `true`). Tag builds still attach wheels/sdists to the GitHub Release and stay green.
