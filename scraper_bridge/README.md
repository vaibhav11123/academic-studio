# Scraper bridge

LinkedIn / StaffSpy ingest and normalization for the Academic Studio stack.

Raw scraper dumps are not campaign-ready. This package enforces identity contracts, qualification, and diagnostics CSVs that either:

1. Feed the **operator** pipeline into `data/processed/` + `outreach.campaign`, or  
2. Import into Studio via **Discover → Expand library → Import CSV** (map columns carefully).

## Start here

| Doc | Purpose |
| :--- | :--- |
| [`NORMALIZATION_ARCHITECTURE.md`](NORMALIZATION_ARCHITECTURE.md) | Contracts, rejection reasons, snapshot layout |
| Root [`README.md`](../README.md) | How bridge fits Collect → Graph → Campaign |

## Typical flow

```text
StaffSpy / LinkedIn scrape
    → scraper_bridge normalize + qualify
    → diagnostics/company_snapshots/…
    → data/processed/…  (operator)
    → optional Studio CSV import (student library)
```

Do not run live LinkedIn scrapers unless the user explicitly asks — credentials live in `LINKEDIN_EMAIL` / `LINKEDIN_PASSWORD` env (never commit `.env`).
