"""Global Faculty Intelligence Dec 2026 — ship + Studio ingest."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

os.environ["STUDIO_FORCE_LOCAL_SECRETS"] = "1"
os.environ["STUDIO_SKIP_GFI_SEED"] = "1"

from studio.dataset.fingerprint import FingerprintContext
from studio.dataset.gfi import (
    ORIGIN_GFI,
    SHEET_DIRECTORY,
    gfi_as_packaging_records,
    ingest_gfi_workbook,
    load_gfi_records,
    ship_gfi_workbook,
)
from studio.dataset.package_standard import package_standard_dataset
from studio.db import connect, migrate
from studio.licensing.crypto import IssuerKeys
from studio.licensing.ledger import DeliveryLedger


def _tiny_gfi(path: Path) -> Path:
    wb = Workbook()
    # Dataset Guide
    guide = wb.active
    guide.title = "Dataset Guide"
    guide.append(["column", "meaning"])
    guide.append(["1. Full Name", "Faculty display name"])

    # Faculty Directory
    ws = wb.create_sheet(SHEET_DIRECTORY)
    headers = [
        "1. Full Name",
        "1. Email Address",
        "1. University / Institution",
        "1. Department / Lab",
        "1. Academic Title / Role",
        "1. Profile / Lab URL",
        "2. Paper Titles",
        "2. Paper URLs / DOIs",
        "2. Publication Years",
        "2. Abstracts / Summaries",
        "3. Published Opportunity Status",
        "3. Opportunity Type",
        "3. Application Deadline",
        "3. Official Opportunity URL",
        "4. Funding Availability",
        "5. International Applicants Accepted",
        "6. Direct Email Applications Permitted",
        "7. Notes / Caveats",
        "8. Last Verified Date",
    ]
    ws.append(headers)
    ws.append(
        [
            "Ada GFI",
            "ada.gfi@uni.edu",
            "Example University",
            "Systems Lab",
            "Professor",
            "https://example.edu/ada",
            "Kernel scheduling for MoE; Fast inference tricks",
            "https://example.edu/p1; https://example.edu/p2",
            "2024; 2023",
            "Abstract one; Abstract two",
            "scope: lab; status: Open",
            "Internship / PhD",
            "2099-08-01",
            "https://example.edu/ada/apply",
            "Fully funded PhD places; stipend available",
            "Yes",
            "Yes",
            "Synthetic test row",
            "2026-12-01",
        ]
    )
    ws.append(
        [
            "Ben Closed",
            "ben.gfi@uni.edu",
            "Sample Institute",
            "ML Lab",
            "Associate Professor",
            "https://example.edu/ben",
            "Systems for matching",
            "https://example.edu/ben-paper",
            "2022",
            "Matching abstract",
            "scope: lab; status: Closed",
            "Internship",
            "",
            "",
            "Unfunded",
            "Unknown",
            "No",
            "",
            "2026-11-01",
        ]
    )

    cov = wb.create_sheet("Profile Coverage")
    cov.append(["field", "fill_rate"])
    cov.append(["1. Full Name", "100%"])

    ev = wb.create_sheet("Evidence & Sources")
    ev.append(["claim", "url"])
    ev.append(["Ada open", "https://example.edu/ada"])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


@pytest.fixture()
def tiny_gfi(tmp_path: Path) -> Path:
    return _tiny_gfi(tmp_path / "tiny_gfi.xlsx")


@pytest.fixture()
def studio_home(tmp_path, monkeypatch):
    home = tmp_path / "studio-home"
    monkeypatch.setenv("STUDIO_DATA_DIR", str(home))
    monkeypatch.setenv("STUDIO_FORCE_LOCAL_SECRETS", "1")
    monkeypatch.setenv("STUDIO_SKIP_GFI_SEED", "1")
    return home


def test_load_and_map_tiny_gfi(tiny_gfi):
    rows = load_gfi_records(tiny_gfi)
    assert len(rows) == 2
    ada = rows[0]
    assert ada["full_name"] == "Ada GFI"
    assert ada["opportunity_status"] == "stated-yes"
    assert ada["funding"] == "stated-yes"
    assert len(ada["publications"]) == 2
    assert ada["publications"][0]["year"] == 2024
    pack = gfi_as_packaging_records(rows)
    assert pack[0]["canonical_id"].startswith(ORIGIN_GFI)
    assert pack[0]["display_name"] == "Ada GFI"


def test_ingest_gfi_into_sqlite(studio_home, tiny_gfi):
    conn = connect()
    migrate(conn)
    stats = ingest_gfi_workbook(conn, tiny_gfi)
    assert stats["researchers"] == 2
    assert stats["publications"] >= 2
    assert stats["opportunities"] == 2
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM researcher WHERE origin = ?",
        (ORIGIN_GFI,),
    ).fetchone()["c"]
    assert n == 2
    open_status = conn.execute(
        """
        SELECT o.status FROM opportunity o
        JOIN researcher r ON r.id = o.researcher_id
        WHERE r.display_name = 'Ada GFI'
        """
    ).fetchone()["status"]
    assert open_status == "stated-yes"
    # Re-ingest replaces origin rows
    stats2 = ingest_gfi_workbook(conn, tiny_gfi, replace_origin=True)
    assert stats2["researchers"] == 2
    n2 = conn.execute(
        "SELECT COUNT(*) AS c FROM researcher WHERE origin = ?",
        (ORIGIN_GFI,),
    ).fetchone()["c"]
    assert n2 == 2
    conn.close()


def test_ship_gfi_and_package_with_gfi(studio_home, tiny_gfi, tmp_path):
    ship_out = tmp_path / "ship"
    meta = ship_gfi_workbook(
        ship_out,
        master=tiny_gfi,
        license_id="lic_test",
        customer_id="cust_test",
    )
    assert Path(meta["global_research_xlsx"]).is_file()
    wb = load_workbook(meta["global_research_xlsx"])
    assert SHEET_DIRECTORY in wb.sheetnames
    assert "Dataset Guide" in wb.sheetnames

    records = gfi_as_packaging_records(path=tiny_gfi)
    issuer = IssuerKeys.generate()
    ctx = FingerprintContext("cust_gfi", "salt_gfi", "lic_gfi")
    out = tmp_path / "pack"
    result = package_standard_dataset(
        records=records,
        out_dir=out,
        ctx=ctx,
        issuer=issuer,
        ledger=DeliveryLedger(studio_home / "ledger.sqlite"),
        customer_email="gfi@example.com",
        include_gfi=True,
        gfi_master=tiny_gfi,
    )
    assert result["include_gfi"] is True
    assert (out / "GlobalResearch.xlsx").exists()
    assert (out / "faculty_catalog.xlsx").exists()
    # Alias is the rich workbook, not a byte-identical narrow extract
    assert (out / "GlobalResearch.xlsx").read_bytes() != (out / "faculty_catalog.xlsx").read_bytes()
    start = (out / "START_HERE.txt").read_text(encoding="utf-8")
    assert "Global Faculty Intelligence" in start
    catalog = json.loads((out / "faculty_catalog.json").read_text(encoding="utf-8"))
    assert catalog["record_count"] == 2


def test_master_catalog_present_when_committed():
    """Repo ships the Dec 2026 master under data/catalog/."""
    from studio.dataset.gfi import default_master_path

    master = default_master_path()
    if not master.is_file():
        pytest.skip("master workbook not checked in")
    rows = load_gfi_records(master)
    assert len(rows) >= 1000
    assert rows[0]["full_name"]
