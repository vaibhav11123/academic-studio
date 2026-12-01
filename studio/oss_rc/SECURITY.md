# Security Policy

## Supported versions

Security fixes land on the latest published OSS cut from `studio/oss_rc/export_public_tree.sh`.

## Reporting a vulnerability

Email **support@academic-outreach.studio** with a short description, impact, and steps to reproduce. Do not open a public issue for secrets or exploitable bugs before coordinated disclosure.

## What this project is not

- The private monorepo history may contain operator data. **Never flip that repo public.** Publish only a fresh tree from the export script.
- Password-based LinkedIn scraping is operator-only, disabled by default, and stripped from the public cut.
- Volume SMTP live send requires a real postal address, unsubscribe URL, and a suppression list file.

## Issuer / licensing keys

Operator issuer material belongs in a passphrase vault (`issuer_vault`) or sealed CI env — never in git, never in customer packages. `packaging_scan` rejects private-key PEM material and hex key assignments.
