"""AcademicReleaseBench — packaging scan + coverage honesty gates."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from studio.packaging_scan import scan_package_dir
from studio.services.academic import get_dataset_coverage


def run_releasebench() -> dict[str, Any]:
    cov = get_dataset_coverage()
    gates = [
        {
            "id": "no_gfi_bundled",
            "pass": cov.get("gfi_bundled_in_oss") is False,
            "detail": cov.get("gfi_bundled_in_oss"),
        }
    ]
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "ok.txt").write_text("safe\n", encoding="utf-8")
        try:
            scan_package_dir(root)
            gates.append({"id": "packaging_scan_clean", "pass": True})
        except SystemExit:
            gates.append({"id": "packaging_scan_clean", "pass": False})
        # Placeholder home path — packaging_scan allows /Users/someone/ and /Users/example/
        (root / "leaky.py").write_text('p="/Users/real-operator/x"\n', encoding="utf-8")
        try:
            scan_package_dir(root)
            gates.append({"id": "packaging_scan_rejects_home", "pass": False})
        except SystemExit:
            gates.append({"id": "packaging_scan_rejects_home", "pass": True})
    passed = sum(1 for g in gates if g["pass"])
    return {
        "status": "CONTROLLED TEST PASS" if passed == len(gates) else "FAIL",
        "passed": passed,
        "n": len(gates),
        "gates": gates,
    }
