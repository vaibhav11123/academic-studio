# Academic Studio (`studio/`)

Local FastAPI + Jinja workspace for research discovery, intelligence, applications, and campaign planning.

**Discover · Research · Opportunities · Prepare · Campaign · Workspace · My Academic Profile**

This package is the product UI. Collectors and campaign engines in the same repo — `faculty-scraper/`, `scraper_bridge/`, `data/`, `outreach/` — are **integral** and surface in Expand library + Settings. Full system story: [`../README.md`](../README.md).

```bash
# from repo root
.venv/bin/python -m studio
# or
.venv/bin/uvicorn studio.app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. Non-localhost `Host` headers are rejected.

---

## Layout

```text
studio/
├── app.py              # HTTP routes (all workspaces)
├── faculty.py          # In-app directory Collect (17 schools)
├── planner.py          # Academic Campaign queues
├── campaign.py         # Dashboard next-actions
├── ecosystem.py        # Pipeline inventory for UI
├── db.py               # SQLite migrate + connect
├── jobs.py             # Lease queue + handlers
├── academic/           # Intelligence orchestrator + providers
├── drafting/           # Evidence graph + quality gates
├── mail/ · ai/         # Send + rewrite adapters
├── licensing/ · dataset/
├── connections/        # Settings registry (incl. pipeline section)
├── templates/          # Jinja UI
├── tests/ · prod_qual/
└── packaging/          # Installers + packaging_scan deny-list
```

| Concern | Module |
| :--- | :--- |
| HTTP UI | `app.py`, `templates/` |
| Faculty collect | `faculty.py` (+ `../faculty-scraper/` batch) |
| Graph + enrich | `academic/` |
| Campaign planner | `planner.py`, `campaign.py` |
| Pipeline status | `ecosystem.py` |
| Match explanations | `match_intel.py`, `matching.py` |
| Drafts | `drafting/` |
| Mail | `mail/`, `mailer_studio.py` |
| AI | `ai/` |
| Licence / catalog | `licensing/`, `dataset/` |
| Queue | `jobs.py` |

---

## Architecture

```mermaid
flowchart TB
  Browser[Browser localhost]
  App[studio.app FastAPI]
  Tpl[Jinja templates]
  DB[(studio.sqlite)]
  Jobs[Job worker]
  Acad[academic orchestrator]
  Eco[ecosystem pipeline]
  Browser --> App
  App --> Tpl
  App --> DB
  App --> Jobs
  App --> Eco
  Jobs --> Acad
  Jobs --> Faculty[faculty collect]
  Acad --> DB
  Faculty --> DB
  Acad --> Providers[OpenAlex S2 Crossref NSF ...]
```

---

## First minutes

```mermaid
flowchart LR
  A[Discover catalog] --> B[Expand library Collect]
  B --> C[Optional profile]
  C --> D[Research Refresh]
  D --> E[Opportunities rebuild]
  E --> F[Prepare materials]
  F --> G[Campaign planner]
  G --> H[Approve send or eml]
```

1. **Discover** — browse the bundled / licensed faculty library (no CV required).  
2. **Expand library** (`/start`) — Collect a faculty directory, paste a URL, or import CSV; check **Studio system pipeline**.  
3. **My Academic Profile** — interests alone are enough to start; CV optional.  
4. Open a researcher → **Refresh research data** (opt-in network).  
5. Rebuild **Opportunities** → **Prepare** letter / roadmap / interview / proposal.  
6. Open **Campaign** (`/planner`) — due initial sends, follow-ups, missed windows (never auto-sends).  
7. Connect mail / AI under Workspace → More only when you want them.

---

## Key routes

| Route | Workspace |
| :--- | :--- |
| `/directory`, `/start` (Expand library / Collect / pipeline), `/reader` | Discover |
| `/research`, `/opportunity/{id}`, `/compare` | Research |
| `/shortlist`, `/funding` | Opportunities |
| `/drafts`, `/draft/{id}`, `/prepare/{id}` | Prepare |
| `/planner`, `/tracker`, `/return` | Campaign |
| `/dashboard`, `/connections`, `/mail`, `/ai` | Workspace |
| `/profile` | My Academic Profile |
| `/explore` | Alias → `/research` |
| `/job/{id}` | Background jobs (faculty, enrich, match) |

Enrich: `POST /research/enrich/{researcher_id}` (consent required) → job `enrich_researcher`.  
Collect: `POST /faculty` → job `faculty`.

---

## Academic intelligence

Adapters under `academic/providers/`. Shared: HTTP cache, rate limits, circuit breaker, ingest.

**Jobs:** `enrich_researcher` · `enrich_catalog` · `refresh_monitors` · `faculty` · `match`

**Schema (v4+):** publication provenance, `funding_award`, `research_edge`, `topic`, `institution`, `lab_group`, `saved_work`, `monitor_target`, `academic_http_cache`.

Honesty: grant records surface with a vacancy disclaimer; recruitment / funding / eligibility stay separate.

---

## Campaign & pipeline

| Surface | Behavior |
| :--- | :--- |
| `/planner` academic queue | Always on — applications + reminders (`followup` / `follow_up`) |
| `/planner` HR / volume SMTP queue | Always on (`STUDIO_ENABLE_HR_PLANNER=0` opts out for locked demos) |
| `/ops/linkedin-scrape` | StaffSpy scrape job from Expand library (needs `LINKEDIN_*`) |
| `/planner/run-hr` | Volume SMTP job (needs `SENDER_*`) |
| `/start` pipeline panel | Live status for `faculty-scraper/`, `scraper_bridge/`, `data/`, `outreach/` |
| Settings → Studio data pipeline | Same four packages as connection cards |

Do not trigger LinkedIn scrape or volume SMTP from a cloud agent unless the user asks. Test mode can still send when credentials are present.

---

## Tests & packaging

```bash
STUDIO_FORCE_LOCAL_SECRETS=1 .venv/bin/python -m pytest studio/tests -m "not live"
.venv/bin/python -m studio.benchmarks.run_metrics
bash studio/packaging/build_installers.sh
```

Human gate: [`prod_qual/PRE_PUBLISH_TEST_CHECKLIST.md`](prod_qual/PRE_PUBLISH_TEST_CHECKLIST.md).

Data: `STUDIO_DATA_DIR` or `~/.academic-outreach-studio/studio.sqlite`.

`packaging_scan.py` blocks shipping private outreach CSVs / issuer vaults into customer builds.

---

## Dataset editions & licensing

See `dataset/README.md` and `prod_qual/PROTECTION_ROADMAP.md`.

| Edition | Shape |
| :--- | :--- |
| Standard Dataset | Fingerprinted CSV / Excel / JSON |
| Protected Dataset | SQLCipher `ResearchCatalog.asdb` + device-bound `.aslic` |
| Academic Studio | Encrypted catalog under software licence |

```bash
.venv/bin/python -m studio.dataset editions
.venv/bin/python -m studio.dataset package-protected --out /tmp/prot --customer c1 --email c1@example.com --activate
.venv/bin/python -m studio.dataset read --package /tmp/prot --query Ada
```
