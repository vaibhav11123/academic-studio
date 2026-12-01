"""Track A — Global Faculty Intelligence dataset release helpers."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook

os.environ["STUDIO_FORCE_LOCAL_SECRETS"] = "1"
os.environ["STUDIO_SKIP_GFI_SEED"] = "1"

from studio.dataset.gfi import SHEET_DIRECTORY
from studio.dataset.gfi_quality import (
    ENGINEERING_COLUMNS,
    audit_gfi_workbook,
    normalize_country,
    sanitize_gfi_workbook,
)
from studio.dataset.sheets_distribution import (
    encrypted_master_backup,
    init_sheets_ledger,
    plan_sheets_fulfilment,
    verify_conversion_local,
)
from studio.licensing.products import SKU, get_edition


@pytest.fixture()
def studio_home(tmp_path, monkeypatch):
    home = tmp_path / "studio-home"
    monkeypatch.setenv("STUDIO_DATA_DIR", str(home))
    monkeypatch.setenv("STUDIO_FORCE_LOCAL_SECRETS", "1")
    monkeypatch.setenv("STUDIO_SKIP_GFI_SEED", "1")
    return home


@pytest.fixture()
def tiny_master(tmp_path: Path) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    guide = wb.active
    guide.title = "Dataset Guide"
    guide.append(["column", "meaning"])
    guide.append(["Faculty ID", "internal faculty id for engineering joins"])

    ws = wb.create_sheet(SHEET_DIRECTORY)
    headers = [
        "Faculty ID",
        "Profile No.",
        "Core Profile Verified",
        "1. Full Name",
        "1. Institutional Email",
        "1. University",
        "1. Country",
        "2. Paper Titles",
        "2. Paper URLs / DOIs",
        "3. Published Opportunity Status",
        "4. Funding Availability",
        "5. International Applicants Accepted",
        "6. Direct Email Applications Permitted",
    ]
    ws.append(headers)
    ws.append(
        [
            "F1",
            "1",
            "yes",
            "Ada GFI",
            "ada@uni.edu",
            "Example University",
            "The Netherlands",
            "Paper A",
            "https://example.edu/a",
            "status: Open",
            "Fully funded",
            "Yes",
            "Yes",
        ]
    )
    ws.append(
        [
            "F2",
            "2",
            "yes",
            "Ben GFI",
            "ben@uni.edu",
            "Sample Institute",
            "Republic of Korea",
            "",
            "",
            "status: Closed",
            "Unfunded",
            "Unknown",
            "No",
        ]
    )

    cov = wb.create_sheet("Profile Coverage")
    cov.append(["field", "fill_rate"])
    cov.append(["1. Full Name", "100%"])

    ev = wb.create_sheet("Evidence & Sources")
    ev.append(
        [
            "Faculty ID",
            "Profile No.",
            "Research Category",
            "Field",
            "Documented Value",
            "Source URLs",
            "Source Checked Date",
            "Named Source Links",
            "Evidence Context & Scope",
        ]
    )
    ev.append(["F1", "1", "pubs", "title", "Paper A", "https://example.edu/a", "2026-01-01", "", "ok"])
    ev.append(["F2", "2", "opp", "status", "Closed", "https://example.edu/b", "2026-01-01", "", "ok"])

    path = tmp_path / "tiny_gfi.xlsx"
    wb.save(path)
    return path


def test_product_titles_and_prices():
    ds = get_edition(SKU.STANDARD_DATASET)
    st = get_edition(SKU.ACADEMIC_STUDIO)
    assert ds.title == "Global Faculty Intelligence"
    assert ds.list_price_usd == 14.99
    assert st.list_price_usd == 0.0
    assert "independent" in ds.protection_summary.lower() or "Sheets" in ds.protection_summary


def test_country_aliases():
    assert normalize_country("The Netherlands") == "Netherlands"
    assert normalize_country("Republic of Korea") == "South Korea"
    assert normalize_country("") == ""


def test_audit_and_sanitize(tiny_master, tmp_path):
    audit = audit_gfi_workbook(tiny_master)
    assert audit.faculty_named == 2
    assert audit.faculty_missing_evidence == 0
    assert audit.faculty_missing_paper_titles == 1
    assert audit.countries_normalized_would_change >= 2

    out = tmp_path / "sanitized.xlsx"
    result = sanitize_gfi_workbook(
        tiny_master,
        out_path=out,
        include_licence_sheet=True,
        license_id="lic_x",
        customer_id="cust_x",
        customer_email="x@example.com",
    )
    assert set(result["dropped_engineering_columns"]) == set(ENGINEERING_COLUMNS)
    wb = load_workbook(out)
    assert "Licence" in wb.sheetnames
    dir_ws = wb[SHEET_DIRECTORY]
    headers = [c.value for c in next(dir_ws.iter_rows(min_row=1, max_row=1))]
    for eng in ENGINEERING_COLUMNS:
        assert eng not in headers
    # country normalized
    countries = []
    for row in dir_ws.iter_rows(min_row=2, values_only=True):
        countries.append(row[headers.index("1. Country")])
    assert "Netherlands" in countries
    assert "South Korea" in countries
    conv = verify_conversion_local(out)
    assert conv["ok"] is True
    assert result["country_cells_normalized"] >= 2


def test_sheets_plan_idempotent(studio_home, tiny_master, tmp_path):
    plan1 = plan_sheets_fulfilment(
        license_id="lic_idem",
        customer_id="c1",
        customer_email="buyer@example.com",
        external_payment_id="TXN1",
        out_dir=tmp_path / "o1",
        execute=False,
        master_xlsx=tiny_master,
    )
    assert plan1.mode == "dry_run"
    assert plan1.sanitized_xlsx and Path(plan1.sanitized_xlsx).is_file()
    assert any(a["action"] == "sanitize_workbook" for a in plan1.actions)

    plan2 = plan_sheets_fulfilment(
        license_id="lic_idem",
        customer_id="c1",
        customer_email="buyer@example.com",
        external_payment_id="TXN1",
        out_dir=tmp_path / "o2",
        execute=False,
        master_xlsx=tiny_master,
    )
    # Same idempotency key; second call may re-plan if status only 'planned'
    assert plan1.idempotency_key == plan2.idempotency_key

    conn = init_sheets_ledger()
    row = conn.execute(
        "SELECT status FROM sheets_delivery WHERE idempotency_key=?",
        (plan1.idempotency_key,),
    ).fetchone()
    assert row is not None
    conn.close()


def test_encrypted_backup(studio_home, tiny_master, tmp_path):
    result = encrypted_master_backup(
        dest_dir=tmp_path / "bak",
        master_xlsx=tiny_master,
        passphrase="test-passphrase-not-for-prod",
    )
    enc = Path(result["encrypted_backup"])
    assert enc.is_file()
    assert enc.stat().st_size > 100


def test_master_audit_when_present():
    from studio.dataset.gfi import default_master_path

    if not default_master_path().is_file():
        pytest.skip("master missing")
    audit = audit_gfi_workbook()
    assert audit.faculty_named >= 1000
    assert audit.faculty_missing_evidence == 0
    report = json.dumps(audit.to_dict())
    assert "faculty_named" in report
