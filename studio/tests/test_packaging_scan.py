"""Packaging / OSS export scan must hard-fail on PII and commercial packs."""

from __future__ import annotations

from pathlib import Path

import pytest

from studio.packaging_scan import scan_package_dir


def test_clean_tree_passes(tmp_path: Path):
    (tmp_path / "readme.md").write_text("Academic Studio OSS\n", encoding="utf-8")
    (tmp_path / "synthetic.py").write_text('email = "ada@demo.edu"\n', encoding="utf-8")
    scan_package_dir(tmp_path)


def test_rejects_ranked_csv_name(tmp_path: Path):
    (tmp_path / "cold_email_outreach_all_cleaned_ranked.csv").write_text("a,b\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_rejects_faculty_data_path(tmp_path: Path):
    d = tmp_path / "faculty-scraper" / "data"
    d.mkdir(parents=True)
    (d / "mit.csv").write_text("Name,Email\nA,a@mit.edu\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_rejects_home_path_content(tmp_path: Path):
    (tmp_path / "leaks.py").write_text(
        'p = "/Users/real-operator/coldemail/x.csv"\n', encoding="utf-8"
    )
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_rejects_personal_linkedin(tmp_path: Path):
    (tmp_path / "sig.md").write_text(
        "LinkedIn: https://www.linkedin.com/in/real-person-123/\n", encoding="utf-8"
    )
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_allows_placeholder_linkedin(tmp_path: Path):
    (tmp_path / "sig.md").write_text(
        "LinkedIn: https://www.linkedin.com/in/your-profile/\n", encoding="utf-8"
    )
    scan_package_dir(tmp_path)


def test_rejects_summer_zip(tmp_path: Path):
    (tmp_path / "Summer-2027-research-data-20261122.zip").write_bytes(b"PK\x03\x04")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_rejects_campaign_ledger_csv(tmp_path: Path):
    (tmp_path / "leads.csv").write_text(
        "Email,Sent_Status\na@x.com,SENT_SUCCESS\n", encoding="utf-8"
    )
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_allows_delivery_asdb_aspkg_outside_source_tree(tmp_path: Path):
    """package_protected out_dir must pass scan (regression for CI SystemExit:1)."""
    (tmp_path / "ResearchCatalog.asdb").write_bytes(b"SQLCIPHER")
    (tmp_path / "ResearchCatalog.aspkg").write_bytes(b"AESGCM")
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    scan_package_dir(tmp_path)


def test_rejects_asdb_under_tests_path(tmp_path: Path):
    d = tmp_path / "studio" / "tests" / "fixtures"
    d.mkdir(parents=True)
    (d / "ResearchCatalog.asdb").write_bytes(b"SQLCIPHER")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_rejects_asdb_in_source_checkout(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (tmp_path / "studio").mkdir()
    (tmp_path / "ResearchCatalog.asdb").write_bytes(b"SQLCIPHER")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)
