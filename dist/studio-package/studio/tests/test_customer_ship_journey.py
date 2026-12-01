"""Customer ship path: profile → shortlist → draft → approve → .eml → planner + job UX."""

from __future__ import annotations

import time

import pytest


def test_job_page_shows_progress_bar(client, conn):
    from studio.jobs import enqueue

    jid = enqueue(conn, "faculty", {"school": "mit"})
    # Force running state for UI
    conn.execute(
        "UPDATE job SET status=?, progress=? WHERE id=?",
        ("running", 42, jid),
    )
    conn.commit()
    r = client.get(f"/job/{jid}")
    assert r.status_code == 200
    assert "progress-track" in r.text
    assert "42%" in r.text
    assert "Working" in r.text
    assert 'href="/start"' in r.text


def test_job_done_links_to_discover(client, conn):
    from studio.jobs import enqueue

    jid = enqueue(conn, "faculty", {"school": "mit"})
    conn.execute(
        "UPDATE job SET status=?, progress=? WHERE id=?",
        ("done", 100, jid),
    )
    conn.commit()
    r = client.get(f"/job/{jid}")
    assert r.status_code == 200
    assert "Finished" in r.text
    assert 'href="/directory"' in r.text


def test_directory_has_searching_indicator(client):
    r = client.get("/directory")
    assert r.status_code == 200
    assert "directory-searching" in r.text
    assert "Searching" in r.text
    assert "htmx-indicator" in r.text


def test_mail_copy_offers_eml_not_dead_end(client):
    r = client.get("/mail")
    assert r.status_code == 200
    assert "Not available in this release" not in r.text
    assert ".eml" in r.text


def test_student_journey_profile_to_eml_and_planner(client, conn):
    from studio.drafts import content_hash, save_or_update_draft

    token = client.page_token
    r = client.post(
        "/profile",
        data={
            "page_token": token,
            "degree_level": "undergraduate",
            "degree_year": "2027",
            "funding_need": "no_preference",
            "mode": "internship",
            "interest": "distributed systems",
            "project": "Built a small transformer demo",
        },
        follow_redirects=False,
    )
    assert r.status_code in (302, 303, 200)
    assert client.get("/shortlist").status_code == 200

    opp = conn.execute(
        "SELECT o.id, r.email FROM opportunity o "
        "JOIN researcher r ON r.id = o.researcher_id "
        "WHERE o.demo = 1 LIMIT 1"
    ).fetchone()
    assert opp is not None
    oid = opp["id"]
    assert client.get(f"/draft/{oid}").status_code == 200

    body = (
        "Dear Demo,\n\n"
        "I am writing about your paper \"Demo paper on transformers\" "
        "(https://example.edu/papers/demo-1). "
        "My recent project: Built a small transformer demo. "
        "I would like to explore whether this connects with openings in your group.\n\n"
        "Thank you for your time,\n"
    )
    recipient = opp["email"] or "demo@example.edu"
    subject = "Interest in your work"
    h = content_hash(recipient, subject, body)
    did = save_or_update_draft(
        conn,
        oid,
        {
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "content_hash": h,
        },
    )
    conn.execute(
        "UPDATE draft SET approved_hash = content_hash WHERE id = ?", (did,)
    )
    conn.commit()

    eml = client.get(f"/draft/{did}/eml")
    assert eml.status_code == 200
    assert b"Subject:" in eml.content or b"From:" in eml.content

    planner = client.get("/planner")
    assert planner.status_code == 200
    assert "Campaign" in planner.text
    assert "Operator HR list" in planner.text


@pytest.mark.parametrize(
    "path",
    ["/directory", "/shortlist", "/drafts", "/planner"],
)
def test_core_pages_latency_budget(client, path):
    # Warm once, then measure
    client.get(path)
    t0 = time.perf_counter()
    r = client.get(path)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert r.status_code == 200
    assert elapsed_ms < 800, f"{path} took {elapsed_ms:.0f}ms"


def test_recommended_shortlist_excludes_demo_when_real_exists(client, conn):
    from studio.matching import rebuild_shortlist

    token = client.page_token
    client.post(
        "/profile",
        data={
            "page_token": token,
            "degree_level": "undergraduate",
            "degree_year": "2027",
            "funding_need": "no_preference",
            "mode": "internship",
            "interest": "distributed systems",
            "project": "Built a small transformer demo",
        },
        follow_redirects=False,
    )
    # Synthetic non-demo opportunity alongside demos
    rid = conn.execute(
        "INSERT INTO researcher(display_name, email, origin) VALUES (?,?,?)",
        ("Real Faculty", "real@mit.edu", "faculty"),
    ).lastrowid
    conn.execute(
        """
        INSERT INTO opportunity(
          researcher_id, kind, funding, eligibility, status,
          deadline, apply_url, email_invited, checked_at, origin, demo, note
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            rid,
            "internship",
            "unknown",
            "unknown",
            "unknown",
            None,
            None,
            0,
            None,
            "faculty",
            0,
            "systems research",
        ),
    )
    conn.commit()
    rebuild_shortlist(conn)
    conn.commit()
    r = client.get("/shortlist?view=recommended")
    assert r.status_code == 200
    assert "Demo Lab" not in r.text
    assert "Real Faculty" in r.text or "Recommended" in r.text
