"""Unit tests for live-audit automation helpers (network-light where possible)."""

from __future__ import annotations

from email.message import EmailMessage
from unittest import mock

import pytest

from studio.prod_qual.disposable_mail import extract_activation_url
from studio.prod_qual.mime_sink import build_product_mime, prove_mime_payload
from studio.prod_qual.oauth_consent_probe import (
    ensure_oauth_client_ids,
    probe_gmail_consent_halt,
    probe_outlook_consent_halt,
)


def test_extract_activation_url_prefers_openalex():
    html = """
    <p>Click <a href="https://cdn.example/track">here</a></p>
    <p>Or activate: https://openalex.org/account/api-key/activate?token=abc123</p>
    """
    url = extract_activation_url(html)
    assert url is not None
    assert "openalex.org" in url
    assert "activat" in url.lower()


def test_build_product_mime_headers():
    msg = build_product_mime(
        sender="a@b.c",
        recipient="d@e.f",
        subject="Hello",
        body="Body line",
    )
    assert isinstance(msg, EmailMessage)
    assert msg["From"] == "a@b.c"
    assert msg["To"] == "d@e.f"
    assert msg["Subject"] == "Hello"


def test_prove_mime_payload_local_sink():
    result = prove_mime_payload()
    assert result["ok"] is True
    assert result["gmail_api_called"] is False
    assert result["external_mx"] is False
    assert result["captured"]["subject_ok"] is True
    assert result["captured"]["body_ok"] is True


def test_ensure_oauth_client_ids_defaults(monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GMAIL_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_ID", raising=False)
    ids = ensure_oauth_client_ids(use_defaults=True)
    assert ids["google"].endswith(".apps.googleusercontent.com")
    assert len(ids["microsoft"]) >= 32


def test_gmail_consent_halt_builds_google_host(monkeypatch):
    monkeypatch.setenv(
        "GMAIL_CLIENT_ID",
        "764086051850-6qr4p6gpi6hn506pt8ejuq83di341hur.apps.googleusercontent.com",
    )
    # Avoid live network in unit test — stub follow
    with mock.patch(
        "studio.prod_qual.oauth_consent_probe._follow_to_host",
        return_value={
            "ok": True,
            "http_status": 200,
            "hosts": ["accounts.google.com"],
            "final_url": "https://accounts.google.com/v3/signin",
            "message": "ok",
        },
    ):
        out = probe_gmail_consent_halt()
    assert out["ok"] is True
    assert "accounts.google.com" in out["authorize_host"]
    assert out["has_gmail_send_scope"] is True
    assert out["halted_before_credentials"] is True


def test_outlook_consent_halt_builds_ms_host(monkeypatch):
    monkeypatch.setenv("MICROSOFT_CLIENT_ID", "04b07795-8ddb-461a-bbee-02f9e1bf7b46")
    with mock.patch(
        "studio.prod_qual.oauth_consent_probe._follow_to_host",
        return_value={
            "ok": True,
            "http_status": 200,
            "hosts": ["login.microsoftonline.com"],
            "final_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            "message": "ok",
        },
    ):
        out = probe_outlook_consent_halt()
    assert out["ok"] is True
    assert "login.microsoftonline.com" in out["authorize_host"]
    assert out["has_mail_send_scope"] is True


def test_gmail_client_id_alias(monkeypatch):
    from studio.mail import gmail as gmail_mod
    from studio.secrets_store import delete_secret

    delete_secret("google_oauth_client_id")
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.setenv("GMAIL_CLIENT_ID", "alias-client.apps.googleusercontent.com")
    assert gmail_mod.client_id_configured() is True
    assert gmail_mod._client_id() == "alias-client.apps.googleusercontent.com"
