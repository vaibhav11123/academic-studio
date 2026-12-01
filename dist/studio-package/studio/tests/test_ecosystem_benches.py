"""Ecosystem benches + durable review store."""

from __future__ import annotations

from studio.benchmarks.draftbench import run_draftbench
from studio.benchmarks.evidencebench import run_evidencebench
from studio.benchmarks.matchbench import run_matchbench
from studio.benchmarks.releasebench import run_releasebench
from studio.services import academic as svc


def test_draft_evidence_release_benches():
    assert run_draftbench()["status"] == "CONTROLLED TEST PASS"
    assert run_evidencebench()["status"] == "CONTROLLED TEST PASS"
    assert run_releasebench()["status"] == "CONTROLLED TEST PASS"


def test_matchbench_runs_on_labeled_pairs():
    report = run_matchbench()
    assert report["n"] >= 10
    assert report["status"] in {"CONTROLLED TEST PASS", "DEFERRED"}


def test_durable_review_store(data_dir, monkeypatch):
    from studio.drafts import content_hash

    monkeypatch.setenv("STUDIO_DATA_DIR", str(data_dir))
    h = content_hash("unknown@example.edu", "S", "B")
    created = svc.create_review_request("d1", h, subject="S", body="B")
    assert created["ok"] is True
    rid = created["review_id"]
    again = svc.get_review_status(rid)
    assert again["ok"] is True
    assert again["review"]["content_hash"] == h
    # Tampered hash is rejected
    bad = svc.create_review_request("d1", "hash1", subject="S", body="B")
    assert bad["ok"] is False
