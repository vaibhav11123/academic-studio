# Dataset packaging & licensing

Academic Studio software is **free** (Apache 2.0). Global Faculty Intelligence is the separately licensed commercial data product. Licence for purchased data packs is included in that purchase — never a separate activation fee.

| SKU | Price | Delivery |
| --- | --- | --- |
| `standard_dataset` — **Global Faculty Intelligence** | Commercial (see offer) | Private Google Sheets (primary) + fingerprinted Excel/CSV/JSON/SQLite — independent of Studio AI |
| `academic_studio` — **Academic Studio** | Free | Open-source workstation; optional purchased GFI packs activate into Studio |

`protected_dataset` remains an **internal packaging alias** for encrypted catalog delivery (not a software fee).

## What this does

- Customer-specific **export IDs** (HMAC) without changing names, emails, pubs, or affiliations
- Signed **delivery manifests** (Ed25519) and a **delivery ledger** for leak attribution
- **Device identity** via Ed25519 + X25519 (not MAC spoofing)
- **DEK sealed** to the authorized device; SQLCipher encrypts the catalog at rest
- Outer **AES-256-GCM `.aspkg`** transit container
- Offline entitlements with TTL; revocation takes effect on next validation
- FastAPI **`/api/licensing/*`** (payment webhook, activate, revoke, status)
- Localhost **Academic Data Reader** at `/reader` (`STUDIO_PROTECTED_PACKAGE=…`)
- Piracy **monitor scaffold** (`python -m studio.dataset monitor --path …`)

## What this does not claim

- Absolute prevention of extraction after authorized decryption
- That fingerprint hits alone prove a buyer pirated (theft from the buyer is possible)
- Production Keygen / payment webhooks (local `LicenseStore` is the scaffold)

## CLI

```bash
export STUDIO_FORCE_LOCAL_SECRETS=1
.venv/bin/python -m studio.dataset editions
.venv/bin/python -m studio.dataset package-standard --out /tmp/std --customer cust_a --email a@example.com
.venv/bin/python -m studio.dataset package-protected --out /tmp/prot --customer cust_a --email a@example.com --activate
.venv/bin/python -m studio.dataset read --package /tmp/prot --query Ada
```

Issuer private keys belong on the licensing server only. For local demos, a `dev_issuer.json` is created under the studio data dir — never ship it in customer packages (`packaging_scan` rejects it).
