"""Faculty directory collector — in-app path that grows the Studio library.

Public university people pages are fetched into local SQLite (origin=faculty).
The Ruby scripts under faculty-scraper/scripts/ are the offline / batch twin of
this collector; CSV output from those scripts imports through /start → Import.
"""

from __future__ import annotations

from typing import Any

from studio.fetch_url import extract_people_from_html, fetch_text

# Seed list aligned with faculty-scraper/scripts/*.rb (URLs drift; failures are named).
SCHOOLS = [
    {
        "id": "berkeley",
        "name": "UC Berkeley (EECS)",
        "url": "https://www2.eecs.berkeley.edu/Faculty/Lists/faculty.html",
        "openalex_institution": "I95457486",
        "script": "berkeley.rb",
    },
    {
        "id": "cambridge",
        "name": "University of Cambridge (Engineering)",
        "url": "https://www.eng.cam.ac.uk/people",
        "openalex_institution": "",
        "script": "cambridge.rb",
    },
    {
        "id": "delft",
        "name": "TU Delft (professors)",
        "url": "https://www.tudelft.nl/en/about-tu-delft/find-staff/professors/",
        "openalex_institution": "",
        "script": "delft.rb",
    },
    {
        "id": "epfl",
        "name": "EPFL",
        "url": "https://www.epfl.ch/schools/ic/education/faculty/",
        "openalex_institution": "",
        "script": "epfl.rb",
    },
    {
        "id": "eth-zurich",
        "name": "ETH Zurich (EE)",
        "url": "https://www.ee.ethz.ch/the-department/people-a-z.html",
        "openalex_institution": "",
        "script": "eth-zurich.rb",
    },
    {
        "id": "georgia",
        "name": "Georgia Tech (ECE)",
        "url": "https://www.ece.gatech.edu/faculty-staff-directory?field_group_filter_value=1",
        "openalex_institution": "",
        "script": "georgia.rb",
    },
    {
        "id": "harvard",
        "name": "Harvard SEAS",
        "url": "https://seas.harvard.edu/faculty-research/people/ladder",
        "openalex_institution": "",
        "script": "harvard.rb",
    },
    {
        "id": "melbourne",
        "name": "University of Melbourne (Engineering)",
        "url": "https://eng.unimelb.edu.au/about/staff",
        "openalex_institution": "",
        "script": "melbourne.rb",
    },
    {
        "id": "mit",
        "name": "MIT EECS",
        # Role listing moved; /people/faculty-advisors/ is a 404 as of 2026-11.
        "url": "https://www.eecs.mit.edu/role/faculty/",
        "openalex_institution": "I63966007",
        "script": "mit.rb",
    },
    {
        "id": "oxford",
        "name": "University of Oxford (History faculty A–Z)",
        "url": "https://www.history.ox.ac.uk/people",
        "openalex_institution": "",
        "script": "oxford.rb",
    },
    {
        "id": "peking",
        "name": "Peking University (College of Engineering)",
        "url": "https://en.coe.pku.edu.cn/Faculty-by-Dept/index.htm",
        "openalex_institution": "",
        "script": "peking.rb",
    },
    {
        "id": "stanford",
        "name": "Stanford University (CS faculty)",
        "url": "https://www.cs.stanford.edu/people/faculty",
        "openalex_institution": "I97018004",
        "script": "stanford.rb",
    },
    {
        "id": "titech",
        "name": "Tokyo Institute of Technology",
        "url": "https://www.titech.ac.jp/english/graduate_school/faculty/",
        "openalex_institution": "",
        "script": "titech.rb",
    },
    {
        "id": "ucla",
        "name": "UCLA (EE)",
        "url": "https://www.ee.ucla.edu/all-faculty/",
        "openalex_institution": "",
        "script": "ucla.rb",
    },
    {
        "id": "ucsb",
        "name": "UC Santa Barbara (CS)",
        "url": "https://www.cs.ucsb.edu/people/",
        "openalex_institution": "",
        "script": "ucsb.rb",
    },
    {
        "id": "uiuc",
        "name": "UIUC",
        "url": "https://illinois.edu/ds/detail?departmentId=illinois.eduKP434",
        "openalex_institution": "",
        "script": "uiuc.rb",
    },
    {
        "id": "yale",
        "name": "Yale (Computer Science)",
        "url": "https://cpsc.yale.edu/people/faculty/",
        "openalex_institution": "",
        "script": "yale.rb",
    },
]


def list_schools() -> list[dict[str, str]]:
    return [{"id": s["id"], "name": s["name"]} for s in SCHOOLS]


def school_by_id(school_id: str) -> dict[str, str] | None:
    for s in SCHOOLS:
        if s["id"] == school_id:
            return s
    return None


def collect_school(school_id: str, openalex_fallback=None) -> dict[str, Any]:
    school = school_by_id(school_id)
    if not school:
        raise ValueError(f"Unknown school: {school_id}")
    people: list[dict[str, str]] = []
    error = None
    try:
        final_url, html = fetch_text(school["url"])
        people = extract_people_from_html(html, final_url)
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
        people = []

    used_openalex = False
    if not people and openalex_fallback is not None:
        try:
            people = openalex_fallback(school.get("openalex_institution"))
            used_openalex = True
            # OpenAlex authors typically lack email
            for p in people:
                p.setdefault("email", "")
        except Exception as exc:  # noqa: BLE001
            # Preserve classified OpenAlex activation / warming errors for the job UI
            from studio.openalex import OpenAlexError

            if isinstance(exc, OpenAlexError):
                raise
            error = f"{error + '; ' if error else ''}OpenAlex fallback failed: {exc}"

    return {
        "school": school,
        "people": people,
        "error": error if not people else None,
        "used_openalex": used_openalex,
    }


def import_people(conn, school_id: str, people: list[dict[str, str]]) -> int:
    if not people:
        return 0
    school = school_by_id(school_id)
    institution = school["name"] if school else school_id
    count = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        for person in people:
            name = (person.get("name") or "").strip()
            email = (person.get("email") or "").strip().lower()
            if not name and not email:
                continue
            existing = None
            if email:
                existing = conn.execute(
                    "SELECT id FROM researcher WHERE lower(email) = ? AND origin = 'faculty'",
                    (email,),
                ).fetchone()
            if existing:
                rid = existing["id"]
                conn.execute(
                    "UPDATE researcher SET display_name = ? WHERE id = ?",
                    (name or email, rid),
                )
            else:
                cur = conn.execute(
                    """
                    INSERT INTO researcher(display_name, email, origin, stale)
                    VALUES (?, ?, 'faculty', 0)
                    """,
                    (name or email, email or None),
                )
                rid = cur.lastrowid
                ext = email or f"faculty:{school_id}:{name}".lower()
                conn.execute(
                    """
                    INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id)
                    VALUES (?, 'manual', ?)
                    """,
                    (rid, ext),
                )
                conn.execute(
                    """
                    INSERT INTO affiliation(researcher_id, institution, is_current)
                    VALUES (?, ?, 1)
                    """,
                    (rid, institution),
                )
                # Opportunity card so Discover → Prepare → Campaign stay connected
                conn.execute(
                    """
                    INSERT INTO opportunity(
                        researcher_id, kind, status, funding, eligibility,
                        deadline, apply_url, email_invited, checked_at, origin, demo, note
                    ) VALUES (?, 'unknown', 'unknown', 'unknown', 'unknown',
                              NULL, NULL, 'unknown', date('now'), 'faculty', 0, ?)
                    """,
                    (rid, f"Imported from {institution} directory"),
                )
            count += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return count
