# Contributing

## Setup

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
.venv/bin/pytest -q
```

Nothing is on PyPI yet — install from this checkout.

## Public vs private

- Public contributors work against the **exported OSS tree** (no paid GFI workbook, no outreach campaign CSVs, no LinkedIn scrape UI).
- Operator packaging, issuer vaults, and paid catalog fulfilment stay in the private monorepo.

## Before opening a PR

1. Run `pytest -q`.
2. Run `python -m studio.packaging_scan .` on any tree you intend to ship.
3. Do not commit `.env`, secrets, contact dumps, or `Academic_Studio_Global_Faculty_Intelligence*.xlsx`.
