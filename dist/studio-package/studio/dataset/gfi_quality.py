"""Global Faculty Intelligence — customer-facing quality audit + sanitization.

Does **not** invent missing papers, emails, or countries. Alias normalization
only. Engineering columns are stripped from customer exports and retained in
operator backups.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from studio.dataset.gfi import (
    SHEET_COVERAGE,
    SHEET_DIRECTORY,
    SHEET_EVIDENCE,
    SHEET_GUIDE,
    default_master_path,
    resolve_master,
)

# Dropped from customer-facing sheets (kept in operator encrypted backup).
ENGINEERING_COLUMNS = frozenset(
    {
        "Faculty ID",
        "Profile No.",
        "Core Profile Verified",
    }
)

COUNTRY_ALIASES = {
    "the netherlands": "Netherlands",
    "netherlands": "Netherlands",
    "holland": "Netherlands",
    "republic of korea": "South Korea",
    "korea, republic of": "South Korea",
    "south korea": "South Korea",
    "korea": "South Korea",
    "rok": "South Korea",
    "usa": "United States",
    "u.s.a.": "United States",
    "u.s.": "United States",
    "united states of america": "United States",
    "uk": "United Kingdom",
    "u.k.": "United Kingdom",
    "great britain": "United Kingdom",
    "england": "United Kingdom",
    "scotland": "United Kingdom",
    "wales": "United Kingdom",
    "hong kong sar": "Hong Kong",
    "hong kong, china": "Hong Kong",
    "hong kong sar, china": "Hong Kong",
    "china (hong kong sar)": "Hong Kong",
    "china (hong kong)": "Hong Kong",
    "prc": "China",
    "people's republic of china": "China",
    "china.": "China",
    "uae": "United Arab Emirates",
    "türkiye": "Turkey",
    "turkiye": "Turkey",
    "czech republic": "Czechia",
    "switzerland (printed as schweiz)": "Switzerland",
}

# Customer-facing label fixes (header renames only; values unchanged).
HEADER_RENAMES = {
    "1. Institutional Email": "1. Institutional Email (publicly listed)",
}

GUIDE_TERM_FIXES = (
    (
        re.compile(r"\binternal faculty id\b", re.I),
        "catalog reference (operator-only; omitted from customer sheets)",
    ),
    (
        re.compile(r"\bengineering metadata\b", re.I),
        "verification metadata",
    ),
)


@dataclass
class QualityAudit:
    faculty_named: int = 0
    faculty_with_evidence: int = 0
    faculty_missing_evidence: int = 0
    faculty_missing_paper_titles: int = 0
    blank_countries: int = 0
    countries_normalized_would_change: int = 0
    odd_emails: int = 0
    engineering_columns_present: list[str] = field(default_factory=list)
    country_counts: dict[str, int] = field(default_factory=dict)
    missing_paper_title_samples: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_country(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    # Strip trailing office / address parentheticals for alias matching only when
    # the leading token is a known country phrase — never invent a country.
    key = re.sub(r"\s+", " ", text).strip().lower()
    if key in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[key]
    # e.g. "Australia (office: …)" → try bare country before '('
    if "(" in key:
        bare = key.split("(", 1)[0].strip(" ,.")
        if bare in COUNTRY_ALIASES:
            return COUNTRY_ALIASES[bare]
        # Title-case bare geographic name if it looks like a plain country word
        if bare and bare.isalpha() and bare in {
            "australia",
            "china",
            "germany",
            "france",
            "japan",
            "india",
            "canada",
            "singapore",
            "switzerland",
        }:
            return bare.title()
    return text


def audit_gfi_workbook(path: Path | None = None) -> QualityAudit:
    master = resolve_master(path)
    wb = load_workbook(master, read_only=True, data_only=True)
    try:
        audit = QualityAudit()
        ws = wb[SHEET_DIRECTORY]
        rows = list(ws.iter_rows(values_only=True))
        header = [str(c).strip() if c is not None else "" for c in rows[0]]
        audit.engineering_columns_present = [c for c in header if c in ENGINEERING_COLUMNS]
        idx = {c: i for i, c in enumerate(header)}
        name_i = idx.get("1. Full Name")
        fid_i = idx.get("Faculty ID")
        country_i = idx.get("1. Country")
        email_i = idx.get("1. Institutional Email")
        papers_i = idx.get("2. Paper Titles")
        if name_i is None:
            audit.notes.append("Missing 1. Full Name column")
            return audit

        ev_counts: Counter[str] = Counter()
        if SHEET_EVIDENCE in wb.sheetnames:
            erows = list(wb[SHEET_EVIDENCE].iter_rows(values_only=True))
            eh = [str(c).strip() if c is not None else "" for c in erows[0]]
            efid = eh.index("Faculty ID") if "Faculty ID" in eh else None
            if efid is not None:
                for r in erows[1:]:
                    if r and r[efid] is not None:
                        ev_counts[str(r[efid]).strip()] += 1

        countries: Counter[str] = Counter()
        for r in rows[1:]:
            name = r[name_i] if name_i < len(r) else None
            if not name or str(name).strip() in {"", "1. Full Name"}:
                continue
            audit.faculty_named += 1
            fid = str(r[fid_i]).strip() if fid_i is not None and r[fid_i] is not None else ""
            if fid and ev_counts.get(fid, 0) > 0:
                audit.faculty_with_evidence += 1
            else:
                audit.faculty_missing_evidence += 1
            papers = r[papers_i] if papers_i is not None else None
            if not (papers and str(papers).strip()):
                audit.faculty_missing_paper_titles += 1
                if len(audit.missing_paper_title_samples) < 8:
                    audit.missing_paper_title_samples.append(str(name))
            raw_country = r[country_i] if country_i is not None else None
            ctext = str(raw_country or "").strip()
            if not ctext:
                audit.blank_countries += 1
                countries["(blank)"] += 1
            else:
                countries[ctext] += 1
                if normalize_country(ctext) != ctext:
                    audit.countries_normalized_would_change += 1
            email = str(r[email_i] or "").strip() if email_i is not None else ""
            if email and ("@" not in email or " " in email.split("@")[0]):
                audit.odd_emails += 1
        audit.country_counts = dict(countries.most_common(40))
        if audit.faculty_missing_evidence == 0:
            audit.notes.append("All named faculty have ≥1 Evidence & Sources row.")
        if audit.faculty_missing_paper_titles:
            audit.notes.append(
                f"{audit.faculty_missing_paper_titles} profiles lack paper titles; "
                "left blank (do not invent)."
            )
        if audit.blank_countries:
            audit.notes.append(
                f"{audit.blank_countries} blank countries left blank (do not invent)."
            )
        return audit
    finally:
        wb.close()


def _rewrite_guide_cell(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value
    for pat, repl in GUIDE_TERM_FIXES:
        text = pat.sub(repl, text)
    return text


def sanitize_gfi_workbook(
    path: Path | None = None,
    *,
    out_path: Path,
    drop_engineering: bool = True,
    normalize_countries: bool = True,
    include_licence_sheet: bool = False,
    license_id: str | None = None,
    customer_id: str | None = None,
    customer_email: str | None = None,
) -> dict[str, Any]:
    """Write a customer-facing sanitized copy of the GFI master."""
    master = resolve_master(path)
    audit = audit_gfi_workbook(master)
    src = load_workbook(master, data_only=False)
    out = Workbook()
    # remove default
    default = out.active
    out.remove(default)

    dropped: list[str] = []
    country_changes = 0
    sheet_stats: dict[str, Any] = {}

    for sheet_name in src.sheetnames:
        sw = src[sheet_name]
        dw = out.create_sheet(sheet_name)
        rows = list(sw.iter_rows(values_only=True))
        if not rows:
            sheet_stats[sheet_name] = {"rows": 0, "cols": 0}
            continue
        header = [str(c).strip() if c is not None else "" for c in rows[0]]
        keep_idx = list(range(len(header)))
        if drop_engineering and sheet_name == SHEET_DIRECTORY:
            keep_idx = [i for i, c in enumerate(header) if c not in ENGINEERING_COLUMNS]
            dropped = [header[i] for i in range(len(header)) if i not in keep_idx]
        elif drop_engineering and sheet_name == SHEET_EVIDENCE:
            # Keep Faculty ID on evidence for join integrity in Sheets filters;
            # customer Directory no longer exposes it as a profile key.
            keep_idx = list(range(len(header)))

        new_header = []
        for i in keep_idx:
            name = header[i]
            new_header.append(HEADER_RENAMES.get(name, name))
        dw.append(new_header)

        country_i = header.index("1. Country") if "1. Country" in header else None
        for r in rows[1:]:
            values = []
            for i in keep_idx:
                val = r[i] if i < len(r) else None
                if (
                    normalize_countries
                    and sheet_name == SHEET_DIRECTORY
                    and country_i is not None
                    and i == country_i
                ):
                    norm = normalize_country(val)
                    if norm != str(val or "").strip():
                        country_changes += 1
                    val = norm or None
                if sheet_name == SHEET_GUIDE:
                    val = _rewrite_guide_cell(val)
                values.append(val)
            # Skip empty / duplicate header lines in Directory
            if sheet_name == SHEET_DIRECTORY:
                name_pos = new_header.index("1. Full Name") if "1. Full Name" in new_header else None
                if name_pos is not None:
                    nm = values[name_pos]
                    if not nm or str(nm).strip() in {"", "1. Full Name"}:
                        continue
            dw.append(values)

        # Light column widths for usability
        for col in range(1, min(len(new_header), 12) + 1):
            dw.column_dimensions[get_column_letter(col)].width = 18
        sheet_stats[sheet_name] = {
            "rows": dw.max_row,
            "cols": len(new_header),
        }

    if include_licence_sheet:
        lic = out.create_sheet("Licence", 0)
        lic.append(["field", "value"])
        lic.append(["product", "Global Faculty Intelligence"])
        lic.append(["list_price_usd", "14.99"])
        lic.append(["license_id", license_id or ""])
        lic.append(["customer_id", customer_id or ""])
        lic.append(["customer_email", customer_email or ""])
        lic.append(
            [
                "notice",
                "Individual perpetual licence. Personal research use. Redistribution prohibited. "
                "Google Sheets access controls are not absolute DRM.",
            ]
        )
        lic.append(
            [
                "watermark",
                f"LIC:{license_id or 'pending'}|CUST:{customer_id or 'pending'}",
            ]
        )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path)
    src.close()

    return {
        "out_path": str(out_path),
        "bytes": out_path.stat().st_size,
        "dropped_engineering_columns": dropped,
        "country_cells_normalized": country_changes,
        "sheet_stats": sheet_stats,
        "audit": audit.to_dict(),
        "source": str(master),
    }


def write_audit_report(path: Path | None, out_json: Path) -> dict[str, Any]:
    audit = audit_gfi_workbook(path)
    payload = audit.to_dict()
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload
