# Faculty directory collectors

Offline / batch twin of Academic Studio’s **Expand library** (`/start` → Collect into Studio).

These Ruby scripts scrape public university people pages into CSV under `data/`. The same school list powers in-app collection via `studio/faculty.py` — collected people land in Studio SQLite with opportunity cards so Discover → Prepare → Campaign stay connected.

## Supported colleges

| # | College | Script |
| ---: | :--- | :--- |
| 1 | UC Berkeley | `berkeley.rb` |
| 2 | Cambridge | `cambridge.rb` |
| 3 | TU Delft | `delft.rb` |
| 4 | EPFL | `epfl.rb` |
| 5 | ETH Zurich | `eth-zurich.rb` |
| 6 | Georgia Tech | `georgia.rb` |
| 7 | Harvard | `harvard.rb` |
| 8 | MIT | `mit.rb` |
| 9 | Melbourne | `melbourne.rb` |
| 10 | Oxford | `oxford.rb` |
| 11 | Peking | `peking.rb` |
| 12 | Stanford | `stanford.rb` |
| 13 | Tokyo Tech | `titech.rb` |
| 14 | UCLA | `ucla.rb` |
| 15 | UCSB | `ucsb.rb` |
| 16 | UIUC | `uiuc.rb` |
| 17 | Yale | `yale.rb` |

Directory URLs drift. Prefer Studio’s Collect job when browsing; use these scripts for bulk offline runs.

## Using the tools

From the repository root:

```bash
cd faculty-scraper/scripts
ruby mit.rb
```

Then in Studio: **Discover → Expand library → Import CSV** and map name/email/affiliation columns.

In-app (no Ruby):

```bash
.venv/bin/python -m studio
# → http://127.0.0.1:8765/start → Collect into Studio
```

Profile enrichment helpers live under `professor_enrichment/` (optional NLP pass on profile pages).

## Licence

Licensed under GNU General Public License v3.0 (GPLv3).
