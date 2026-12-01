"""Streamable HTTP MCP for Instinct / Muse / Claude remote connectors.

Local stdio remains the default for Cursor/Claude Desktop. Instinct-class chat
agents add *remote* MCP via a public HTTPS URL (Muse: Custom Connector; Instinct:
chat-add or Settings → MCP when available).

Auth: bearer token (``Authorization: Bearer <token>``). Muse accepts a key in its
secure credentials form; Claude custom connectors can use request headers.
OAuth DCR remains optional future work — bearer unblocks the moat path today.

Run:
  .venv/bin/python -m studio.ai.remote_http --port 8787
  ASTUDIO_MCP_PUBLIC_URL=https://… astudio connect instinct
"""

from __future__ import annotations

import argparse
import os
import secrets
from typing import Any

from studio.secrets_store import get_secret, set_secret

TOKEN_SECRET = "astudio_mcp_bearer"
ENV_TOKEN = "ASTUDIO_MCP_BEARER"
ENV_PUBLIC_URL = "ASTUDIO_MCP_PUBLIC_URL"


def current_bearer_token() -> str:
    """Live bearer used by auth. Secret store wins so rotate revokes without restart."""
    stored = (get_secret(TOKEN_SECRET) or "").strip()
    if stored:
        return stored
    return (os.environ.get(ENV_TOKEN) or "").strip()


def ensure_bearer_token(*, rotate: bool = False) -> str:
    if not rotate:
        existing = current_bearer_token()
        if existing:
            return existing
    token = secrets.token_urlsafe(32)
    set_secret(TOKEN_SECRET, token)
    return token


def public_mcp_url() -> str | None:
    raw = (os.environ.get(ENV_PUBLIC_URL) or "").strip().rstrip("/")
    if not raw:
        return None
    if raw.endswith("/mcp"):
        return raw
    return raw + "/mcp"


def muse_chat_prompt(url: str) -> str:
    return (
        "Create a Custom Connector for Academic Studio. It is a remote MCP server at "
        f"{url} (Streamable HTTP). Authenticate with header "
        "`Authorization: Bearer <token from astudio connect instinct>` "
        "(enter the token in the secure credentials form — do not paste it into chat). "
        "Test it by listing its tools, then save it as a skill named academic-studio."
    )


def instinct_chat_prompt(url: str) -> str:
    return (
        f"Add the Academic Studio MCP server: {url} "
        "(remote, Streamable HTTP). Use bearer auth from my Vault / secure credentials "
        "form — never paste the token into chat. After it connects, list Academic Studio "
        "tools and call get_health."
    )


def build_http_mcp(*, remote: bool = True):
    """FastMCP app with DNS-rebinding relaxed when exposed remotely (auth is bearer)."""
    from mcp.server.transport_security import TransportSecuritySettings

    from studio.ai.mcp_server import _build_mcp

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=not remote,
        allowed_hosts=["*"] if remote else ["127.0.0.1:*", "localhost:*", "[::1]:*"],
        allowed_origins=["*"] if remote else [
            "http://127.0.0.1:*",
            "http://localhost:*",
            "http://[::1]:*",
        ],
    )
    return _build_mcp(
        host="0.0.0.0" if remote else "127.0.0.1",
        transport_security=security,
        stateless_http=True,
    )


def bearer_middleware(app, token: str | None = None):
    """ASGI middleware requiring Authorization: Bearer <token> on MCP routes.

    Re-reads the secret store on every request so ``ensure_bearer_token(rotate=True)``
    (or the Studio UI rotate) immediately revokes the previous token without a
    process restart. A fixed ``token=`` override is only for unit tests.
    """

    async def _app(scope, receive, send):
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        path = scope.get("path") or ""
        if path in {"/healthz", "/"} and scope.get("method") == "GET":
            body = b'{"ok":true,"service":"academic-studio-mcp"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [[b"content-type", b"application/json"]],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in (scope.get("headers") or [])
        }
        auth = headers.get("authorization", "")
        expected = (token if token is not None else current_bearer_token()).strip()
        if not expected or auth != f"Bearer {expected}":
            body = b'{"error":"unauthorized"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        [b"content-type", b"application/json"],
                        [b"www-authenticate", b"Bearer"],
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await app(scope, receive, send)

    return _app


def asgi_app(*, remote: bool = True, token: str | None = None):
    # Ensure a token exists for first boot; auth still re-reads the store per request
    # unless a fixed test override is provided.
    live = ensure_bearer_token() if token is None else token
    mcp = build_http_mcp(remote=remote)
    inner = mcp.streamable_http_app()
    # token=None → live revoke on rotate; explicit token= locks for tests.
    return bearer_middleware(inner, token if token is not None else None), live


def smoke_http() -> dict[str, Any]:
    mcp = build_http_mcp(remote=True)
    has = hasattr(mcp, "streamable_http_app")
    token = ensure_bearer_token()
    url = public_mcp_url()
    return {
        "ok": has,
        "status": "CONTROLLED TEST PASS" if has else "FAIL",
        "has_streamable_http_app": has,
        "bearer_token_present": bool(token),
        "public_url": url,
        "muse_prompt": muse_chat_prompt(url or "https://YOUR_PUBLIC_HOST/mcp"),
        "instinct_prompt": instinct_chat_prompt(url or "https://YOUR_PUBLIC_HOST/mcp"),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Academic Studio remote MCP (Streamable HTTP)")
    parser.add_argument("--host", default=os.environ.get("ASTUDIO_MCP_HOST") or "127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("ASTUDIO_MCP_PORT") or "8787"))
    parser.add_argument("--remote", action="store_true", help="Relax DNS rebinding for public tunnels")
    parser.add_argument("--rotate-token", action="store_true")
    args = parser.parse_args(argv)

    import uvicorn

    remote = bool(args.remote) or args.host not in {"127.0.0.1", "localhost", "::1"}
    if args.rotate_token:
        ensure_bearer_token(rotate=True)
    # Do not pin the token in middleware — rotate via UI/CLI must revoke live.
    app, _ = asgi_app(remote=remote, token=None)
    print(f"Academic Studio MCP Streamable HTTP on http://{args.host}:{args.port}/mcp")
    print("Auth: Authorization: Bearer <token stored by astudio connect instinct>")
    pub = public_mcp_url()
    if pub:
        print(f"Public URL override: {pub}")
        print(instinct_chat_prompt(pub))
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
