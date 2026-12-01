# Contributing

## Setup

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
.venv/bin/pytest -q
```

PyPI upload is owner-gated until the first Trusted Publishing run ([docs/PYPI_PUBLISH.md](docs/PYPI_PUBLISH.md)). Install from this checkout (or a GitHub Release wheel) until then.

## Public vs private

- Public contributors work against the **exported OSS tree** (no paid GFI workbook, no outreach campaign CSVs, no LinkedIn scrape UI).
- Operator packaging, issuer vaults, and paid catalog fulfilment stay in the private monorepo.

## Before opening a PR

1. Run `pytest -q`.
2. Run `python -m studio.packaging_scan .` on any tree you intend to ship.
3. Do not commit `.env`, secrets, contact dumps, or `Academic_Studio_Global_Faculty_Intelligence*.xlsx`.
