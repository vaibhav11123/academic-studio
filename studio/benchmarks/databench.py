"""AcademicDataBench harness — compare free Studio+APIs (B4) vs Studio+GFI (P1).

Honest CIs: small samples are not conclusive. Never strawman B4.
"""

from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class BenchCase:
    id: str
    task: str
    baseline_minutes: float
    treatment_minutes: float
    success_b4: bool
    success_p1: bool


@dataclass
class BenchReport:
    n: int
    b4_success_rate: float
    p1_success_rate: float
    mean_minutes_saved: float
    ci95_minutes_saved: tuple[float, float]
    note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _ci95(xs: list[float]) -> tuple[float, float]:
    if len(xs) < 2:
        m = _mean(xs)
        return (m, m)
    m = _mean(xs)
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    se = math.sqrt(var / len(xs))
    return (round(m - 1.96 * se, 3), round(m + 1.96 * se, 3))


def run_databench(cases: list[BenchCase]) -> BenchReport:
    if not cases:
        return BenchReport(0, 0.0, 0.0, 0.0, (0.0, 0.0), "No cases")
    b4 = sum(1 for c in cases if c.success_b4) / len(cases)
    p1 = sum(1 for c in cases if c.success_p1) / len(cases)
    saved = [c.baseline_minutes - c.treatment_minutes for c in cases]
    return BenchReport(
        n=len(cases),
        b4_success_rate=round(b4, 4),
        p1_success_rate=round(p1, 4),
        mean_minutes_saved=round(_mean(saved), 3),
        ci95_minutes_saved=_ci95(saved),
        note="Illustrative harness; replace with frozen human-timed tasks before marketing claims.",
    )


def demo_cases() -> list[BenchCase]:
    """Synthetic timing cases for CI — not a marketing claim."""
    return [
        BenchCase("t1", "find_3_supervisors", 45, 20, True, True),
        BenchCase("t2", "eligibility_check", 30, 12, False, True),
        BenchCase("t3", "draft_grounded_letter", 25, 18, True, True),
        BenchCase("t4", "funding_uncertainty", 40, 15, False, True),
        BenchCase("t5", "contact_rules", 35, 10, False, True),
    ]


def main() -> None:
    report = run_databench(demo_cases())
    print(report.to_dict())


if __name__ == "__main__":
    main()
