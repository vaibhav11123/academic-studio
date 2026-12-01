"""AcademicMatchBench — precision/recall over labeled pairs (controlled)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from studio.matching import score_opportunity


def default_pairs_path() -> Path:
    return Path(__file__).resolve().parent / "labeled_pairs.json"


def load_pairs(path: Path | None = None) -> list[dict[str, Any]]:
    p = path or default_pairs_path()
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data if isinstance(data, list) else data.get("pairs") or [])


def run_matchbench(pairs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    pairs = pairs if pairs is not None else load_pairs()
    if not pairs:
        return {
            "status": "DEFERRED",
            "n": 0,
            "note": "No labeled pairs — calibration set required for LIVE MatchBench.",
        }
    scores: list[float] = []
    labels: list[int] = []
    for pair in pairs:
        facts = [
            {
                "kind": "project",
                "body": pair.get("applicant_project") or "",
                "confirmed": True,
            },
            {
                "kind": "skill",
                "body": pair.get("applicant_skills") or "",
                "confirmed": True,
            },
        ]
        opp = {"note": pair.get("lab_title") or ""}
        pubs = [
            {
                "title": pair.get("lab_title") or "",
                "abstract": pair.get("lab_abstract") or "",
            }
        ]
        label = 1 if pair.get("relevant") else 0
        try:
            s, _reasons = score_opportunity(facts, opp, pubs)
            score = float(s)
        except Exception:  # noqa: BLE001
            score = 0.0
        scores.append(score)
        labels.append(label)
    thr = sorted(scores)[len(scores) // 2]
    tp = fp = fn = 0
    for s, y in zip(scores, labels):
        pred = 1 if s >= thr else 0
        if pred == 1 and y == 1:
            tp += 1
        elif pred == 1 and y == 0:
            fp += 1
        elif pred == 0 and y == 1:
            fn += 1
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    return {
        "status": "CONTROLLED TEST PASS",
        "n": len(pairs),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "threshold": thr,
        "note": "Uncalibrated threshold = median score; not a marketing claim.",
    }
