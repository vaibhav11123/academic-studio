"""Google Sheets distribution for Global Faculty Intelligence.

Design notes
------------
* Google Sheets permissions are **access controls**, not absolute DRM.
  Viewers with sufficient API scopes or determined copy-paste can still extract
  data; we harden defaults and document residual risk.
* Live Drive/Sheets calls require operator Google credentials
  (``GOOGLE_SHEETS_CREDENTIALS_JSON`` service account **or** OAuth token path).
* Default mode is **dry-run**: builds an idempotent fulfilment plan + local
  sanitized workbook without contacting Google.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from studio.dataset.gfi import SHEET_COVERAGE, SHEET_DIRECTORY, SHEET_EVIDENCE, SHEET_GUIDE
from studio.dataset.gfi_quality import sanitize_gfi_workbook
from studio.paths import app_data_dir

SHEETS_SCOPES = (
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
)

CUSTOMER_SHEETS = (SHEET_DIRECTORY, SHEET_COVERAGE, SHEET_EVIDENCE, SHEET_GUIDE)


@dataclass
class SheetsFulfilPlan:
    mode: str  # dry_run | execute
    license_id: str
    customer_id: str
    customer_email: str
    master_file_id: str | None
    customer_spreadsheet_id: str | None = None
    customer_spreadsheet_url: str | None = None
    sanitized_xlsx: str | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    idempotency_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _idempotency_key(customer_email: str, external_payment_id: str, license_id: str) -> str:
    raw = f"{customer_email.strip().lower()}|{external_payment_id}|{license_id}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def sheets_ledger_path() -> Path:
    return app_data_dir() / "gfi_sheets_ledger.sqlite"


def init_sheets_ledger(path: Path | None = None):
    import sqlite3

    db = path or sheets_ledger_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sheets_delivery (
            idempotency_key TEXT PRIMARY KEY,
            license_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            customer_email TEXT NOT NULL,
            external_payment_id TEXT,
            master_file_id TEXT,
            spreadsheet_id TEXT,
            spreadsheet_url TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            payload_json TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sheets_license ON sheets_delivery(license_id);
        CREATE INDEX IF NOT EXISTS idx_sheets_email ON sheets_delivery(customer_email);
        """
    )
    conn.commit()
    return conn


def lookup_delivery(conn, *, idempotency_key: str | None = None, license_id: str | None = None):
    if idempotency_key:
        return conn.execute(
            "SELECT * FROM sheets_delivery WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
    if license_id:
        return conn.execute(
            "SELECT * FROM sheets_delivery WHERE license_id = ? ORDER BY updated_at DESC LIMIT 1",
            (license_id,),
        ).fetchone()
    return None


def upsert_delivery(conn, plan: SheetsFulfilPlan, *, external_payment_id: str | None, status: str) -> None:
    now = time.time()
    existing = lookup_delivery(conn, idempotency_key=plan.idempotency_key)
    payload = json.dumps(plan.to_dict())
    if existing:
        conn.execute(
            """
            UPDATE sheets_delivery
            SET spreadsheet_id=?, spreadsheet_url=?, status=?, payload_json=?, updated_at=?
            WHERE idempotency_key=?
            """,
            (
                plan.customer_spreadsheet_id,
                plan.customer_spreadsheet_url,
                status,
                payload,
                now,
                plan.idempotency_key,
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO sheets_delivery(
                idempotency_key, license_id, customer_id, customer_email,
                external_payment_id, master_file_id, spreadsheet_id, spreadsheet_url,
                status, payload_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan.idempotency_key,
                plan.license_id,
                plan.customer_id,
                plan.customer_email,
                external_payment_id,
                plan.master_file_id,
                plan.customer_spreadsheet_id,
                plan.customer_spreadsheet_url,
                status,
                payload,
                now,
                now,
            ),
        )
    conn.commit()


def mark_revoked(conn, *, license_id: str) -> None:
    conn.execute(
        "UPDATE sheets_delivery SET status='revoked', updated_at=? WHERE license_id=?",
        (time.time(), license_id),
    )
    conn.commit()


def _load_google_creds():
    """Return google.oauth2 credentials or raise a clear error."""
    try:
        from google.oauth2 import service_account
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Install google-api-python-client and google-auth to execute Sheets fulfilment."
        ) from exc

    sa_path = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_JSON")
    if sa_path and Path(sa_path).is_file():
        return service_account.Credentials.from_service_account_file(
            sa_path, scopes=list(SHEETS_SCOPES)
        )

    token_path = Path(os.environ.get("GOOGLE_SHEETS_TOKEN_JSON", app_data_dir() / "google_sheets_token.json"))
    if token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(token_path), scopes=list(SHEETS_SCOPES))
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    raise RuntimeError(
        "Missing Google credentials. Set GOOGLE_SHEETS_CREDENTIALS_JSON "
        "(service account JSON path) or GOOGLE_SHEETS_TOKEN_JSON (OAuth user token)."
    )


def _drive_and_sheets():
    from googleapiclient.discovery import build

    creds = _load_google_creds()
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    sheets = build("sheets", "v4", credentials=creds, cache_discovery=False)
    return drive, sheets


def apply_viewer_restrictions(drive, file_id: str) -> dict[str, Any]:
    """Best-effort hardening. Not absolute DRM."""
    body = {
        "viewersCanCopyContent": False,
        "copyRequiresWriterPermission": True,
        "writersCanShare": False,
    }
    updated = (
        drive.files()
        .update(fileId=file_id, body=body, fields="id,viewersCanCopyContent,copyRequiresWriterPermission,writersCanShare,webViewLink")
        .execute()
    )
    return dict(updated)


def share_viewer(drive, file_id: str, email: str) -> dict[str, Any]:
    perm = (
        drive.permissions()
        .create(
            fileId=file_id,
            body={"type": "user", "role": "reader", "emailAddress": email},
            sendNotificationEmail=True,
            fields="id,emailAddress,role",
        )
        .execute()
    )
    return dict(perm)


def revoke_viewer(drive, file_id: str, email: str) -> dict[str, Any]:
    perms = drive.permissions().list(fileId=file_id, fields="permissions(id,emailAddress,role)").execute()
    removed = []
    for p in perms.get("permissions", []):
        if (p.get("emailAddress") or "").lower() == email.lower() and p.get("role") != "owner":
            drive.permissions().delete(fileId=file_id, permissionId=p["id"]).execute()
            removed.append(p["id"])
    return {"removed_permission_ids": removed, "file_id": file_id}


def copy_master_spreadsheet(drive, master_file_id: str, title: str) -> dict[str, Any]:
    copied = (
        drive.files()
        .copy(
            fileId=master_file_id,
            body={"name": title},
            fields="id,name,webViewLink",
        )
        .execute()
    )
    return dict(copied)


def xlsx_to_sheet_values(xlsx_path: Path) -> dict[str, list[list[Any]]]:
    """Flatten sanitized workbook into Sheets value matrices (strings/numbers only)."""
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    out: dict[str, list[list[Any]]] = {}
    try:
        for name in wb.sheetnames:
            rows: list[list[Any]] = []
            for r in wb[name].iter_rows(values_only=True):
                rows.append([("" if v is None else v) for v in r])
            out[name] = rows
    finally:
        wb.close()
    return out


def verify_conversion_local(xlsx_path: Path) -> dict[str, Any]:
    matrices = xlsx_to_sheet_values(xlsx_path)
    missing = [s for s in CUSTOMER_SHEETS if s not in matrices]
    return {
        "ok": not missing,
        "missing_sheets": missing,
        "sheets": {k: {"rows": len(v), "cols": len(v[0]) if v else 0} for k, v in matrices.items()},
        "note": "Local value-matrix check only; live Google conversion must be re-verified in UI/API.",
    }


def build_customer_delivery_workbook(
    *,
    out_dir: Path,
    license_id: str,
    customer_id: str,
    customer_email: str,
    master_xlsx: Path | None = None,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"GFI_{license_id}_customer.xlsx"
    result = sanitize_gfi_workbook(
        master_xlsx,
        out_path=dest,
        drop_engineering=True,
        normalize_countries=True,
        include_licence_sheet=True,
        license_id=license_id,
        customer_id=customer_id,
        customer_email=customer_email,
    )
    result["conversion"] = verify_conversion_local(dest)
    return result


def plan_sheets_fulfilment(
    *,
    license_id: str,
    customer_id: str,
    customer_email: str,
    external_payment_id: str,
    master_file_id: str | None = None,
    out_dir: Path | None = None,
    execute: bool = False,
    master_xlsx: Path | None = None,
) -> SheetsFulfilPlan:
    """Idempotent purchase→Sheets access planner (dry-run by default)."""
    key = _idempotency_key(customer_email, external_payment_id, license_id)
    master_file_id = master_file_id or os.environ.get("GFI_SHEETS_MASTER_FILE_ID")
    out_dir = Path(out_dir or (app_data_dir() / "gfi_sheets_out" / license_id))
    plan = SheetsFulfilPlan(
        mode="execute" if execute else "dry_run",
        license_id=license_id,
        customer_id=customer_id,
        customer_email=customer_email,
        master_file_id=master_file_id,
        idempotency_key=key,
    )
    plan.warnings.append(
        "Sheets ACL is not absolute DRM: determined users may still extract visible cells."
    )

    conn = init_sheets_ledger()
    try:
        existing = lookup_delivery(conn, idempotency_key=key)
        if existing and existing["status"] in {"delivered", "shared"} and existing["spreadsheet_id"]:
            plan.customer_spreadsheet_id = existing["spreadsheet_id"]
            plan.customer_spreadsheet_url = existing["spreadsheet_url"]
            plan.actions.append(
                {
                    "action": "reuse_existing_delivery",
                    "spreadsheet_id": existing["spreadsheet_id"],
                    "status": existing["status"],
                }
            )
            plan.warnings.append("Idempotent hit: returning existing spreadsheet for this payment/licence.")
            return plan

        built = build_customer_delivery_workbook(
            out_dir=out_dir,
            license_id=license_id,
            customer_id=customer_id,
            customer_email=customer_email,
            master_xlsx=master_xlsx,
        )
        plan.sanitized_xlsx = built["out_path"]
        plan.actions.append({"action": "sanitize_workbook", "result": built["conversion"]})

        title = f"Global Faculty Intelligence — {customer_email} — {license_id}"
        plan.actions.append(
            {
                "action": "copy_master_and_share",
                "title": title,
                "master_file_id": master_file_id,
                "restrictions": {
                    "viewersCanCopyContent": False,
                    "copyRequiresWriterPermission": True,
                    "writersCanShare": False,
                    "role": "reader",
                },
            }
        )

        if not execute:
            plan.actions.append(
                {
                    "action": "notification_draft",
                    "to": customer_email,
                    "subject": "Your Global Faculty Intelligence access",
                    "body": (
                        f"Licence {license_id} is ready. Open the private Google Sheet "
                        f"(viewer). Do not redistribute. Support needs this licence id."
                    ),
                }
            )
            upsert_delivery(conn, plan, external_payment_id=external_payment_id, status="planned")
            return plan

        if not master_file_id:
            raise RuntimeError("execute requires GFI_SHEETS_MASTER_FILE_ID / master_file_id")

        drive, _sheets = _drive_and_sheets()
        copied = copy_master_spreadsheet(drive, master_file_id, title)
        file_id = copied["id"]
        apply_viewer_restrictions(drive, file_id)
        # Embed licence in Drive description
        drive.files().update(
            fileId=file_id,
            body={
                "description": (
                    f"Global Faculty Intelligence | license_id={license_id} | "
                    f"customer_id={customer_id} | email={customer_email}"
                )
            },
            fields="id,description",
        ).execute()
        share_viewer(drive, file_id, customer_email)
        plan.customer_spreadsheet_id = file_id
        plan.customer_spreadsheet_url = copied.get("webViewLink")
        plan.actions.append({"action": "executed_copy_share", "file": copied})
        upsert_delivery(conn, plan, external_payment_id=external_payment_id, status="delivered")
        return plan
    finally:
        conn.close()


def revoke_sheets_access(*, license_id: str, customer_email: str | None = None) -> dict[str, Any]:
    conn = init_sheets_ledger()
    try:
        row = lookup_delivery(conn, license_id=license_id)
        if not row or not row["spreadsheet_id"]:
            return {"ok": False, "error": "no_delivery", "license_id": license_id}
        email = customer_email or row["customer_email"]
        drive, _ = _drive_and_sheets()
        result = revoke_viewer(drive, row["spreadsheet_id"], email)
        mark_revoked(conn, license_id=license_id)
        result["ok"] = True
        result["license_id"] = license_id
        return result
    finally:
        conn.close()


def encrypted_master_backup(
    *,
    dest_dir: Path | None = None,
    master_xlsx: Path | None = None,
    passphrase: str | None = None,
) -> dict[str, Any]:
    """Write an encrypted zip of the sanitized+raw masters under app data / dest."""
    from cryptography.fernet import Fernet
    import base64
    import zipfile
    import io

    from studio.dataset.gfi import default_master_path, resolve_master

    master = resolve_master(master_xlsx)
    dest_dir = Path(dest_dir or (app_data_dir() / "gfi_backups"))
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    # Build zip bytes
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(master, arcname=master.name)
        # Also include a sanitized customer-template snapshot
        tmp = dest_dir / f"_sanitize_{stamp}.xlsx"
        sanitize_gfi_workbook(master, out_path=tmp, include_licence_sheet=False)
        zf.write(tmp, arcname="GFI_customer_template_sanitized.xlsx")
        tmp.unlink(missing_ok=True)
        meta = {
            "created_at": stamp,
            "source_sha256": hashlib.sha256(master.read_bytes()).hexdigest(),
            "product": "Global Faculty Intelligence",
        }
        zf.writestr("backup_meta.json", json.dumps(meta, indent=2))
    raw = buf.getvalue()

    key_env = passphrase or os.environ.get("GFI_BACKUP_PASSPHRASE")
    if key_env:
        # Derive Fernet key from passphrase via SHA256
        key = base64.urlsafe_b64encode(hashlib.sha256(key_env.encode("utf-8")).digest())
    else:
        key_path = dest_dir / "gfi_backup.key"
        if key_path.is_file():
            key = key_path.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            key_path.write_bytes(key)
    token = Fernet(key).encrypt(raw)
    out = dest_dir / f"gfi_master_{stamp}.zip.enc"
    out.write_bytes(token)
    return {
        "encrypted_backup": str(out),
        "bytes": out.stat().st_size,
        "key_hint": "GFI_BACKUP_PASSPHRASE or gfi_backup.key beside backups",
        "source_sha256": hashlib.sha256(master.read_bytes()).hexdigest(),
    }


def access_notification_text(*, license_id: str, spreadsheet_url: str | None, customer_email: str) -> str:
    return (
        "Global Faculty Intelligence — access\n"
        "====================================\n\n"
        f"To: {customer_email}\n"
        f"Licence id: {license_id}\n"
        f"Sheet: {spreadsheet_url or '(pending — open the invite from Google)'}\n\n"
        "You have viewer access to your private copy. Do not redistribute.\n"
        "Google access controls reduce casual sharing; they are not absolute DRM.\n"
        "Refunds revoke Drive permission; delete any local exports you made.\n"
    )
