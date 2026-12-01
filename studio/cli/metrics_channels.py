"""Channel metrics — PyPI downloads + GitHub Release asset counts (no telemetry)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

DEFAULT_PACKAGE = "academic-studio"
DEFAULT_GITHUB_REPO = "vaibhav11123/academic-studio"
DEFAULT_MCP_NAME = "io.github.vaibhav11123/academic-studio"
USER_AGENT = "academic-studio-metrics/0.1 (+https://github.com/vaibhav11123/academic-studio)"


def _get_json(url: str, *, timeout: float = 20.0, headers: dict[str, str] | None = None) -> tuple[int, Any]:
    req_headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return int(getattr(resp, "status", 200) or 200), json.loads(body)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        try:
            parsed: Any = json.loads(raw) if raw else {"message": str(exc)}
        except json.JSONDecodeError:
            parsed = {"message": raw or str(exc)}
        return int(exc.code), parsed
    except Exception as exc:  # noqa: BLE001 — surface as channel error for the report
        return 0, {"message": str(exc)}


def fetch_pypi_project(package: str = DEFAULT_PACKAGE) -> dict[str, Any]:
    status, data = _get_json(f"https://pypi.org/pypi/{package}/json")
    if status == 404:
        return {
            "ok": True,
            "live": False,
            "package": package,
            "detail": "not_on_pypi",
            "version": None,
            "urls": {},
        }
    if status != 200 or not isinstance(data, dict):
        return {
            "ok": False,
            "live": False,
            "package": package,
            "detail": "pypi_lookup_failed",
            "http_status": status,
            "error": data if isinstance(data, dict) else {"message": str(data)},
        }
    info = data.get("info") or {}
    return {
        "ok": True,
        "live": True,
        "package": package,
        "detail": "live",
        "version": info.get("version"),
        "urls": {
            "project": f"https://pypi.org/project/{package}/",
            "json": f"https://pypi.org/pypi/{package}/json",
        },
    }


def fetch_pypi_recent_downloads(package: str = DEFAULT_PACKAGE) -> dict[str, Any]:
    status, data = _get_json(f"https://pypistats.org/api/packages/{package}/recent")
    if status == 404:
        return {
            "ok": True,
            "available": False,
            "detail": "stats_unavailable_until_package_live",
            "last_day": None,
            "last_week": None,
            "last_month": None,
        }
    if status != 200 or not isinstance(data, dict):
        return {
            "ok": False,
            "available": False,
            "detail": "pypistats_failed",
            "http_status": status,
            "error": data if isinstance(data, dict) else {"message": str(data)},
        }
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    return {
        "ok": True,
        "available": True,
        "detail": "ok",
        "last_day": payload.get("last_day"),
        "last_week": payload.get("last_week"),
        "last_month": payload.get("last_month"),
        "source": "https://pypistats.org/",
    }


def fetch_github_releases(repo: str = DEFAULT_GITHUB_REPO, *, per_page: int = 30) -> dict[str, Any]:
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, data = _get_json(
        f"https://api.github.com/repos/{repo}/releases?per_page={per_page}",
        headers=headers,
    )
    if status != 200 or not isinstance(data, list):
        return {
            "ok": False,
            "repo": repo,
            "detail": "github_releases_failed",
            "http_status": status,
            "error": data if isinstance(data, dict) else {"message": str(data)},
            "releases": [],
            "asset_download_total": 0,
        }

    releases: list[dict[str, Any]] = []
    total = 0
    for rel in data:
        assets_out: list[dict[str, Any]] = []
        for asset in rel.get("assets") or []:
            count = int(asset.get("download_count") or 0)
            total += count
            assets_out.append(
                {
                    "name": asset.get("name"),
                    "download_count": count,
                    "content_type": asset.get("content_type"),
                    "browser_download_url": asset.get("browser_download_url"),
                }
            )
        releases.append(
            {
                "tag": rel.get("tag_name"),
                "name": rel.get("name"),
                "published_at": rel.get("published_at"),
                "html_url": rel.get("html_url"),
                "assets": assets_out,
                "asset_download_total": sum(a["download_count"] for a in assets_out),
            }
        )

    return {
        "ok": True,
        "repo": repo,
        "detail": "ok",
        "release_count": len(releases),
        "asset_download_total": total,
        "releases": releases,
        "urls": {"releases": f"https://github.com/{repo}/releases"},
    }


def fetch_mcp_registry(server_name: str = DEFAULT_MCP_NAME) -> dict[str, Any]:
    q = urllib.request.quote(server_name.split("/")[-1])
    status, data = _get_json(f"https://registry.modelcontextprotocol.io/v0.1/servers?search={q}")
    if status != 200 or not isinstance(data, dict):
        return {
            "ok": False,
            "detail": "mcp_registry_failed",
            "http_status": status,
            "error": data if isinstance(data, dict) else {"message": str(data)},
        }
    matches = []
    for row in data.get("servers") or []:
        server = (row or {}).get("server") or {}
        if server.get("name") == server_name:
            meta = ((row or {}).get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
            matches.append(
                {
                    "name": server.get("name"),
                    "version": server.get("version"),
                    "status": meta.get("status"),
                    "is_latest": meta.get("isLatest"),
                    "published_at": meta.get("publishedAt"),
                }
            )
    return {
        "ok": True,
        "detail": "ok" if matches else "not_found",
        "listed": bool(matches),
        "matches": matches,
        "urls": {"search": f"https://registry.modelcontextprotocol.io/?q={q}"},
    }


def collect_channel_metrics(
    *,
    package: str = DEFAULT_PACKAGE,
    github_repo: str = DEFAULT_GITHUB_REPO,
    mcp_name: str = DEFAULT_MCP_NAME,
) -> dict[str, Any]:
    pypi = fetch_pypi_project(package)
    downloads = fetch_pypi_recent_downloads(package) if pypi.get("live") else {
        "ok": True,
        "available": False,
        "detail": "stats_unavailable_until_package_live",
        "last_day": None,
        "last_week": None,
        "last_month": None,
    }
    github = fetch_github_releases(github_repo)
    mcp = fetch_mcp_registry(mcp_name)

    rollup = {
        "pypi_live": bool(pypi.get("live")),
        "pypi_last_week_downloads": downloads.get("last_week"),
        "github_release_asset_downloads": github.get("asset_download_total"),
        "mcp_registry_listed": bool(mcp.get("listed")),
        "note": (
            "Downloads are not unique users. No in-app telemetry is collected. "
            "GitHub Traffic (clones/views) requires auth beyond this public report."
        ),
    }

    return {
        "ok": bool(pypi.get("ok") and github.get("ok") and mcp.get("ok")),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "package": package,
        "github_repo": github_repo,
        "channels": {
            "pypi": {**pypi, "downloads": downloads},
            "github_releases": github,
            "mcp_registry": mcp,
        },
        "rollup": rollup,
    }


def format_channel_metrics_human(report: dict[str, Any]) -> str:
    channels = report.get("channels") or {}
    pypi = channels.get("pypi") or {}
    downloads = pypi.get("downloads") or {}
    gh = channels.get("github_releases") or {}
    mcp = channels.get("mcp_registry") or {}
    lines = [
        "Academic Studio — channel metrics (no in-app telemetry)",
        f"Generated: {report.get('generated_at')}",
        "",
        "PyPI",
        f"  live: {pypi.get('live')}  version: {pypi.get('version') or '—'}",
        f"  downloads last_day/week/month: "
        f"{downloads.get('last_day')}/{downloads.get('last_week')}/{downloads.get('last_month')}",
        f"  detail: {downloads.get('detail') or pypi.get('detail')}",
        "",
        "GitHub Releases",
        f"  releases: {gh.get('release_count')}  asset downloads: {gh.get('asset_download_total')}",
    ]
    for rel in (gh.get("releases") or [])[:5]:
        lines.append(f"  - {rel.get('tag')}: {rel.get('asset_download_total')} downloads")
        for asset in rel.get("assets") or []:
            lines.append(f"      {asset.get('name')}: {asset.get('download_count')}")
    lines.extend(
        [
            "",
            "MCP Registry",
            f"  listed: {mcp.get('listed')}  detail: {mcp.get('detail')}",
        ]
    )
    for match in mcp.get("matches") or []:
        lines.append(
            f"  - {match.get('name')}@{match.get('version')} status={match.get('status')}"
        )
    rollup = report.get("rollup") or {}
    lines.extend(["", "Rollup note", f"  {rollup.get('note')}"])
    return "\n".join(lines) + "\n"
