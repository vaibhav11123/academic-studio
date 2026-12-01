# OSS sanitization checklist

Run before any public push / customer package:

```bash
.venv/bin/python -m studio.packaging_scan /path/to/export/tree
.venv/bin/pytest studio/tests/test_packaging_scan.py -q
```

## Must be absent from public / export trees

- [ ] `data/processed/` and `data/raw/` (campaign + HR dumps)
- [ ] `cold_email_outreach_all_cleaned_ranked.csv` and any `SENT_SUCCESS` ledger CSV
- [ ] `faculty-scraper/data/*.csv` (faculty emails/phones)
- [ ] `scraper_bridge/*.csv`, `mx_cache.json`, `*log*.txt`
- [ ] `config/target_companies.csv` (operator strategy list)
- [ ] Commercial `Summer-2027-research-data*.zip` / GFI packs
- [ ] Real faculty emails from commercial workbook in fixtures
- [ ] Secrets / `.env` / OAuth client secrets / issuer vault / payment ledger
- [ ] Personal identity: real LinkedIn `/in/...`, `/Users/<name>/` paths, personal GitHub usernames
- [ ] Operator email signatures with real names (use env placeholders in `outreach/`)

## Must be true

- [ ] `studio/services/synthetic.py` (or mini bundled seed) only for demo rows in OSS
- [ ] `get_dataset_coverage` reports `gfi_bundled_in_oss: false`
- [ ] Apache LICENSE present on public repo
- [ ] **Fresh public repo** (never flip private→public; never copy this monorepo history)
