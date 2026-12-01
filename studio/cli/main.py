"""astudio — Academic Studio CLI (P0 alongside MCP).

Usage:
  astudio                 Interactive menu
  astudio discover ...
  astudio connect claude
  astudio mcp serve
  astudio doctor --json
  astudio metrics channels --json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.panel import Panel
from rich.prompt import Prompt

from studio.cli import connect_clients
from studio.cli.doctor import run_doctor
from studio.cli.output import (
    EXIT_BLOCKED,
    EXIT_NOT_FOUND,
    EXIT_OK,
    EXIT_RUNTIME,
    EXIT_VALIDATION,
    console,
    emit,
    emit_error,
    table_rows,
)
from studio.services import academic as svc

app = typer.Typer(
    name="astudio",
    help="Academic Studio — open-source academic intelligence (CLI + MCP). GFI catalog sold separately.",
    add_completion=True,
    no_args_is_help=False,
    invoke_without_command=True,
)

connect_app = typer.Typer(help="Connect AI assistants / MCP clients")
app.add_typer(connect_app, name="connect")

mcp_app = typer.Typer(help="Run and manage MCP services")
app.add_typer(mcp_app, name="mcp")

data_app = typer.Typer(help="Manage academic datasets (BYO / import — no GFI in OSS)")
app.add_typer(data_app, name="data")

metrics_app = typer.Typer(help="Distribution channel metrics (PyPI + GitHub; no telemetry)")
app.add_typer(metrics_app, name="metrics")


def _json_flag(ctx: typer.Context) -> bool:
    return bool(ctx.obj and ctx.obj.get("json"))


def _want_json(ctx: typer.Context, json_out: bool = False) -> bool:
    """Accept `--json` before or after the subcommand."""
    return bool(json_out) or _json_flag(ctx)


JsonOpt = typer.Option(
    False,
    "--json",
    help="Machine-readable JSON output (allowed before or after the subcommand)",
)


@app.callback()
def main_callback(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
) -> None:
    ctx.ensure_object(dict)
    ctx.obj["json"] = json_out
    if ctx.invoked_subcommand is None:
        raise typer.Exit(_interactive(json_out=json_out))


def _interactive(json_out: bool = False) -> int:
    if json_out:
        emit(
            {
                "ok": True,
                "interface": "menu",
                "items": [
                    "ask",
                    "discover",
                    "applications",
                    "connect",
                    "import",
                    "doctor",
                    "settings",
                ],
            },
            as_json=True,
        )
        return EXIT_OK
    console.print(
        Panel.fit(
            "[bold]Academic Studio[/bold]\nYour open-source academic intelligence workspace.",
            border_style="cyan",
        )
    )
    choices = [
        ("1", "Ask Academic Studio", "ask"),
        ("2", "Discover researchers", "discover"),
        ("3", "Manage applications", "applications"),
        ("4", "Connect an AI assistant", "connect"),
        ("5", "Import intelligence", "data"),
        ("6", "Check system health", "doctor"),
        ("7", "Settings / status", "status"),
        ("0", "Exit", "exit"),
    ]
    for key, label, _ in choices:
        console.print(f"  [cyan]{key}[/cyan]  {label}")
    console.print("\n[dim]↑↓ Navigate by number · Enter Select · 0 Exit[/dim]")
    pick = Prompt.ask("Select", choices=[c[0] for c in choices], default="2")
    action = next(c[2] for c in choices if c[0] == pick)
    if action == "exit":
        return EXIT_OK
    if action == "ask":
        q = Prompt.ask("What do you want to do?", default="Find research supervisors in ML")
        return _cmd_ask(q, as_json=False)
    if action == "discover":
        topic = Prompt.ask("Topic", default="distributed systems")
        return _cmd_discover(topic, limit=5, use_openalex=False, as_json=False)
    if action == "applications":
        emit(
            {"ok": True, "message": "Use desktop /tracker or upcoming `astudio applications` list."},
            as_json=False,
            human="Applications manager: use Studio web /tracker for now; CLI list lands next.",
        )
        return EXIT_OK
    if action == "connect":
        client = Prompt.ask(
            "Client",
            choices=sorted(connect_clients.CONNECTORS.keys()),
            default="cursor",
        )
        return _cmd_connect(client, as_json=False)
    if action == "data":
        return _cmd_data_coverage(as_json=False)
    if action == "doctor":
        return _cmd_doctor(as_json=False)
    if action == "status":
        return _cmd_status(as_json=False)
    return EXIT_OK


def _cmd_ask(question: str, *, as_json: bool) -> int:
    """NL assistant stub: routes to discover + brief using shared services (no invented facts)."""
    out = svc.discover_researchers(question, limit=5, use_openalex=False)
    results = out.get("results") or []
    payload = {
        "ok": True,
        "question": question,
        "plan": [
            "discover_researchers",
            "get_professor_brief",
            "assess_research_fit (after profile topics)",
            "generate_evidence_bound_draft → create_review_request (never auto-send)",
        ],
        "results": results,
        "note": "v0.1 routes ask→discover on shared core; full agent loop uses MCP or later orchestrator.",
    }
    if as_json:
        emit(payload, as_json=True)
    else:
        console.print(f"[bold]Plan for:[/bold] {question}")
        for step in payload["plan"]:
            console.print(f"  • {step}")
        table_rows(
            "Matches (synthetic / local)",
            ["Name", "Institution", "Topics"],
            [
                [r.get("name", ""), r.get("institution", ""), ", ".join(r.get("topics") or [])]
                for r in results
            ],
            as_json=False,
            raw=payload,
        )
    return EXIT_OK


def _cmd_discover(query: str, limit: int, use_openalex: bool, *, as_json: bool) -> int:
    out = svc.discover_researchers(query, limit=limit, use_openalex=use_openalex)
    if not out.get("ok"):
        return emit_error("discover_failed", str(out), as_json=as_json)
    rows = out.get("results") or []
    table_rows(
        f"Discover · {query!r}",
        ["ID", "Name", "Institution", "Source"],
        [[r.get("id", ""), r.get("name", ""), r.get("institution", ""), r.get("source", "")] for r in rows],
        as_json=as_json,
        raw=out,
    )
    return EXIT_OK


def _cmd_connect(client: str, *, as_json: bool, show_token: bool = False) -> int:
    result = connect_clients.connect(client, show_token=show_token)
    status = result.get("status", "FAIL")
    if as_json:
        emit(result, as_json=True)
    else:
        ok = result.get("ok") or status in {"CONTROLLED TEST PASS", "LIVE PASS", "READY"}
        if status == "BLOCKED":
            console.print(f"[yellow]BLOCKED[/yellow] · {client}")
            console.print(result.get("blocker") or result.get("feasibility", {}))
        elif ok or status == "CONTROLLED TEST PASS":
            console.print(f"[green]✓[/green] Client: {client}")
            console.print(f"[green]✓[/green] Method: {result.get('method')}")
            if result.get("config"):
                console.print(f"[green]✓[/green] Config: {result['config'].get('path')}")
            if result.get("muse_local"):
                console.print(f"[green]✓[/green] Muse Code: {result['muse_local'].get('path')}")
            if result.get("remote_status"):
                console.print(f"[cyan]·[/cyan] Remote: {result['remote_status']}")
            if result.get("docs"):
                console.print(f"[cyan]·[/cyan] Docs: {result['docs']}")
            v = result.get("verify") or {}
            if v.get("ok"):
                console.print("[green]✓[/green] Academic tool execution verified")
            if result.get("bearer_token"):
                console.print(
                    f"\n[bold]Bearer token[/bold] (Vault only — never paste into chat)\n"
                    f"{result['bearer_token']}"
                )
            elif result.get("bearer_token_last4"):
                console.print(
                    f"[dim]Bearer …{result['bearer_token_last4']} "
                    f"({result.get('show_token_hint') or 'astudio connect instinct --show-token'})[/dim]"
                )
            if result.get("tunnel_command") and result.get("remote_status") == "NEEDS_PUBLIC_URL":
                console.print(f"\n[bold]Tunnel[/bold]\n{result['tunnel_command']}")
            if result.get("chat_prompt"):
                console.print(f"\n[bold]Instinct chat paste[/bold]\n{result['chat_prompt']}")
            if result.get("muse_chat_prompt"):
                console.print(f"\n[bold]Muse chat paste[/bold]\n{result['muse_chat_prompt']}")
            if result.get("prompt"):
                console.print(f"\n{result['prompt']}")
            if result.get("live_note"):
                console.print(f"[dim]{result['live_note']}[/dim]")
        else:
            console.print(f"[red]FAIL[/red] {result}")
    if status == "BLOCKED":
        return EXIT_BLOCKED
    if status == "FAIL" or (result.get("ok") is False and status not in {"BLOCKED", "NEEDS_PUBLIC_URL"}):
        return EXIT_RUNTIME
    return EXIT_OK


def _cmd_doctor(*, as_json: bool) -> int:
    report = run_doctor()
    if as_json:
        emit(report, as_json=True)
    else:
        for c in report["checks"]:
            mark = "[green]✓[/green]" if c["ok"] else ("[yellow]![/yellow]" if c["severity"] == "warn" else "[red]✗[/red]")
            console.print(f"{mark} {c['name']}: {c['detail']}")
        console.print(f"\nStatus: {report['status']}")
    return EXIT_OK if report["ok"] else EXIT_RUNTIME


def _cmd_status(*, as_json: bool) -> int:
    payload = {
        "health": svc.get_health(),
        "capabilities": svc.get_capabilities(),
        "coverage": svc.get_dataset_coverage(),
    }
    emit(payload, as_json=as_json, human=None if as_json else json.dumps(payload, indent=2))
    return EXIT_OK


def _cmd_data_coverage(*, as_json: bool) -> int:
    cov = svc.get_dataset_coverage()
    emit(
        cov,
        as_json=as_json,
        human=(
            f"GFI bundled in OSS: {cov.get('gfi_bundled_in_oss')}\n"
            f"Free path: {cov.get('free_path')}\n"
            f"Paid path: {cov.get('paid_path')}\n"
            "BYO sheets/zips: `astudio data import <path>`.\n"
            "Licensed Global Faculty Intelligence workbook: `astudio data ingest-gfi` "
            "(same as `python -m studio.dataset ingest-gfi`). "
            "Signed Studio packages: open via Reader / activation after purchase."
        ),
    )
    return EXIT_OK


@app.command("ask")
def ask_cmd(
    ctx: typer.Context,
    question: str = typer.Argument(..., help="Natural-language academic request"),
    json_out: bool = JsonOpt,
) -> None:
    """Natural-language academic assistant (routes through shared core)."""
    raise typer.Exit(_cmd_ask(question, as_json=_want_json(ctx, json_out)))


@app.command("init")
def init_cmd(
    ctx: typer.Context,
    path_arg: Optional[Path] = typer.Argument(
        None,
        help="Workspace directory (also accepted as --path)",
    ),
    path: Path = typer.Option(
        Path(".astudio"),
        "--path",
        help="Workspace directory",
    ),
    json_out: bool = JsonOpt,
) -> None:
    """Initialize a local workspace directory."""
    target = path_arg if path_arg is not None else path
    target.mkdir(parents=True, exist_ok=True)
    (target / "README.txt").write_text(
        "Academic Studio workspace\n"
        "Free: synthetic + BYO + OpenAlex enrich\n"
        "Paid GFI: purchase then signed import — never bundled in OSS\n",
        encoding="utf-8",
    )
    payload = {"ok": True, "path": str(target.resolve())}
    emit(payload, as_json=_want_json(ctx, json_out), human=f"Initialized {target.resolve()}")
    raise typer.Exit(EXIT_OK)


@app.command("discover")
def discover_cmd(
    ctx: typer.Context,
    query: str = typer.Argument("", help="Search query / topic"),
    topic: Optional[str] = typer.Option(None, "--topic", help="Alias for query"),
    limit: int = typer.Option(10, "--limit", min=1, max=50),
    openalex: bool = typer.Option(False, "--openalex", help="Enrich via OpenAlex internet API"),
    json_out: bool = JsonOpt,
) -> None:
    """Find researchers (synthetic by default; optional OpenAlex)."""
    q = topic or query
    as_json = _want_json(ctx, json_out)
    if not q:
        raise typer.Exit(emit_error("usage", "Provide a query or --topic", as_json=as_json, exit_code=2))
    raise typer.Exit(_cmd_discover(q, limit=limit, use_openalex=openalex, as_json=as_json))


@app.command("researcher")
def researcher_cmd(
    ctx: typer.Context,
    researcher_id: str = typer.Argument(..., help="Researcher id (e.g. demo-ada-chen)"),
    json_out: bool = JsonOpt,
) -> None:
    """Inspect academic intelligence brief."""
    as_json = _want_json(ctx, json_out)
    out = svc.get_professor_brief(researcher_id)
    if not out.get("ok"):
        raise typer.Exit(emit_error("not_found", researcher_id, as_json=as_json, exit_code=EXIT_NOT_FOUND))
    emit(out, as_json=as_json, human=out.get("brief"))
    raise typer.Exit(EXIT_OK)


@app.command("draft")
def draft_cmd(
    ctx: typer.Context,
    researcher_id: str = typer.Argument(...),
    student_name: str = typer.Option("Student", "--name"),
    evidence: str = typer.Option("", "--evidence", help="Comma-separated evidence snippets"),
    json_out: bool = JsonOpt,
) -> None:
    """Prepare evidence-bound correspondence (does not send)."""
    as_json = _want_json(ctx, json_out)
    snippets = [s.strip() for s in evidence.split(",") if s.strip()]
    draft = svc.generate_evidence_bound_draft(
        researcher_id, student_name=student_name, evidence_snippets=snippets
    )
    if not draft.get("ok"):
        raise typer.Exit(emit_error("draft_failed", str(draft), as_json=as_json))
    check = svc.validate_draft_evidence(
        draft["body"],
        draft.get("evidence_snippets") or [],
        researcher_id=researcher_id,
    )
    if check.get("hard_fail"):
        raise typer.Exit(
            emit_error("validation", check.get("detail", "hard fail"), as_json=as_json, exit_code=EXIT_VALIDATION)
        )
    review = svc.create_review_request(
        draft.get("researcher_id") or researcher_id,
        draft["content_hash"],
        subject=draft["subject"],
        body=draft["body"],
        recipient=draft.get("recipient") or "",
        researcher_id=draft.get("researcher_id") or researcher_id,
    )
    payload = {**draft, "validation": check, "review": review}
    emit(payload, as_json=as_json, human=f"{draft['subject']}\n\n{draft['body']}\n\nReview: {review}")
    raise typer.Exit(EXIT_OK)


@app.command("doctor")
def doctor_cmd(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    """Diagnose installation, MCP, and workspace issues."""
    raise typer.Exit(_cmd_doctor(as_json=_want_json(ctx, json_out)))


@metrics_app.command("channels")
def metrics_channels_cmd(
    ctx: typer.Context,
    package: str = typer.Option(
        "academic-studio",
        "--package",
        help="PyPI package name",
    ),
    github_repo: str = typer.Option(
        "vaibhav11123/academic-studio",
        "--github-repo",
        help="GitHub owner/repo for Release asset counts",
    ),
    json_out: bool = JsonOpt,
) -> None:
    """Report PyPI + GitHub Release (+ MCP Registry listing) reach. No in-app telemetry."""
    from studio.cli.metrics_channels import collect_channel_metrics, format_channel_metrics_human

    report = collect_channel_metrics(package=package, github_repo=github_repo)
    as_json = _want_json(ctx, json_out)
    emit(
        report,
        as_json=as_json,
        human=None if as_json else format_channel_metrics_human(report),
    )
    raise typer.Exit(EXIT_OK if report.get("ok") else EXIT_RUNTIME)


@app.command("status")
def status_cmd(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    """View operational status."""
    raise typer.Exit(_cmd_status(as_json=_want_json(ctx, json_out)))


@app.command("match-weights")
def match_weights_cmd(
    ctx: typer.Context,
    adapt: bool = typer.Option(True, "--adapt/--no-adapt", help="Run a live adaptation pass"),
    json_out: bool = JsonOpt,
) -> None:
    """Show Part P matching weights (live-dynamic)."""
    from studio.matching_weights import adapt_weights_live, default_weights

    w = adapt_weights_live(None, persist=False) if adapt else default_weights()
    payload = w.as_dict()
    emit(
        payload,
        as_json=_want_json(ctx, json_out),
        human=(
            "Live matching weights (Part P)\n"
            + "\n".join(f"  {k}: {payload[k]:.1%}" for k in (
                "topic", "method", "experience", "contribution", "funding_context", "opportunity"
            ))
            + f"\n  source={payload.get('source')} adaptations={payload.get('adaptations')}"
        ),
    )
    raise typer.Exit(EXIT_OK)


@app.command("profile")
def profile_cmd(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    """Manage academic background (stub → shared profile store)."""
    emit(
        {"ok": True, "status": "NOT RUN", "message": "Profile CLI writes land next; use Studio /profile for now."},
        as_json=_want_json(ctx, json_out),
        human="Profile: use Studio web /profile for now.",
    )
    raise typer.Exit(EXIT_OK)


@app.command("applications")
def applications_cmd(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    """Manage application progress (stub)."""
    emit(
        {"ok": True, "status": "NOT RUN", "message": "Use /tracker; CLI list next."},
        as_json=_want_json(ctx, json_out),
        human="Applications: use Studio /tracker for now.",
    )
    raise typer.Exit(EXIT_OK)

@connect_app.callback(invoke_without_command=True)
def connect_root(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        emit(
            {"clients": sorted(connect_clients.CONNECTORS.keys())},
            as_json=_json_flag(ctx),
            human="Usage: astudio connect [claude|codex|cursor|vscode|instinct]",
        )
        raise typer.Exit(EXIT_OK)


def _register_connect(name: str):
    @connect_app.command(name)
    def _cmd(ctx: typer.Context, _name: str = name, json_out: bool = JsonOpt) -> None:
        raise typer.Exit(_cmd_connect(_name, as_json=_want_json(ctx, json_out)))

    return _cmd


for _client in ("claude", "codex", "cursor", "vscode"):
    _register_connect(_client)


@connect_app.command("instinct")
def connect_instinct_cmd(
    ctx: typer.Context,
    json_out: bool = JsonOpt,
    show_token: bool = typer.Option(
        False,
        "--show-token",
        help="Print the full MCP bearer token (for Vault only — never paste into chat)",
    ),
) -> None:
    """Wire Muse Code stdio + print Instinct/Muse remote connector steps."""
    raise typer.Exit(
        _cmd_connect("instinct", as_json=_want_json(ctx, json_out), show_token=show_token)
    )


@mcp_app.command("serve")
def mcp_serve(
    http: bool = typer.Option(False, "--http", help="Streamable HTTP (Instinct/Muse remote)"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8787, "--port"),
    remote: bool = typer.Option(False, "--remote", help="Relax DNS rebinding for tunnels"),
    rotate_token: bool = typer.Option(False, "--rotate-token"),
) -> None:
    """Run MCP: stdio by default, or Streamable HTTP for Instinct/Muse remote."""
    if http:
        from studio.ai.remote_http import main as http_main

        argv = ["--host", host, "--port", str(port)]
        if remote:
            argv.append("--remote")
        if rotate_token:
            argv.append("--rotate-token")
        http_main(argv)
        return
    from studio.ai.mcp_server import main as mcp_main

    mcp_main()


@mcp_app.command("tools")
def mcp_tools(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    from studio.ai.mcp_server import list_tools

    tools = list_tools()
    emit(
        {"tools": tools},
        as_json=_want_json(ctx, json_out),
        human="\n".join(t["name"] for t in tools),
    )
    raise typer.Exit(EXIT_OK)


@data_app.command("coverage")
def data_coverage(ctx: typer.Context, json_out: bool = JsonOpt) -> None:
    raise typer.Exit(_cmd_data_coverage(as_json=_want_json(ctx, json_out)))


@data_app.command("import")
def data_import_cmd(
    ctx: typer.Context,
    path: Path = typer.Argument(..., help="CSV/XLSX file or Summer-compatible zip"),
    preset: Optional[str] = typer.Option(
        None,
        "--preset",
        help="faculty | bridge | auto — wire monorepo CSV schemas into Studio",
    ),
    json_out: bool = JsonOpt,
) -> None:
    """Import a spreadsheet or reload a Summer-compatible zip into the workspace library."""
    as_json = _want_json(ctx, json_out)
    if not path.exists():
        raise typer.Exit(emit_error("not_found", f"Missing {path}", as_json=as_json, exit_code=2))
    from studio.db import connect
    from studio.library_refresh import reload_summer_zip
    from studio.pipeline_wire import commit_rows_to_studio, detect_schema
    from studio.sheet_import import read_tabular

    conn = connect()
    try:
        if path.suffix.lower() == ".zip":
            stats = reload_summer_zip(conn, path)
            payload = {"ok": True, "kind": "summer_zip", "stats": stats}
            human = f"Loaded Summer zip: {stats}"
        else:
            raw = path.read_bytes()
            headers, rows, warnings = read_tabular(path.name, raw)
            schema = (preset or "auto").strip().lower()
            if schema in {"", "auto"}:
                schema = detect_schema(headers)
            origin = "faculty" if schema == "faculty" else "import"
            try:
                result = commit_rows_to_studio(
                    conn,
                    rows,
                    headers,
                    schema=schema if schema in {"faculty", "bridge", "generic"} else None,
                    default_affiliation=path.stem.replace("_", " ").replace("-", " ").title(),
                    origin=origin,
                )
            except Exception as exc:  # noqa: BLE001
                raise typer.Exit(
                    emit_error("mapping", str(exc), as_json=as_json, exit_code=2)
                ) from exc
            payload = {
                "ok": True,
                "kind": "sheet",
                "imported": result["imported"],
                "schema": result["schema"],
                "origin": result["origin"],
                "warnings": warnings,
            }
            human = (
                f"Imported {result['imported']} researchers "
                f"({result['schema']} → origin={result['origin']}) from {path.name}"
            )
    finally:
        conn.close()
    emit(payload, as_json=as_json, human=human)
    raise typer.Exit(EXIT_OK)


@data_app.command("ingest-gfi")
def data_ingest_gfi_cmd(
    ctx: typer.Context,
    xlsx: Optional[Path] = typer.Option(
        None,
        "--xlsx",
        help="Path to GFI workbook (default data/catalog master)",
    ),
    keep_existing: bool = typer.Option(
        False,
        "--keep-existing",
        help="Do not delete prior gfi_dec2026 origin rows before insert",
    ),
    json_out: bool = JsonOpt,
) -> None:
    """Ingest the licensed Global Faculty Intelligence workbook into Studio SQLite.

    Operator alias for ``python -m studio.dataset ingest-gfi``. The workbook is
    not bundled in OSS — place it under data/catalog/ or pass --xlsx.
    """
    as_json = _want_json(ctx, json_out)
    from studio.dataset.gfi import ingest_gfi_workbook
    from studio.db import connect, migrate

    conn = connect()
    migrate(conn)
    try:
        stats = ingest_gfi_workbook(
            conn,
            xlsx,
            replace_origin=not keep_existing,
        )
    except FileNotFoundError as exc:
        raise typer.Exit(
            emit_error("not_found", str(exc), as_json=as_json, exit_code=2)
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise typer.Exit(
            emit_error("ingest", str(exc), as_json=as_json, exit_code=2)
        ) from exc
    finally:
        conn.close()
    payload = {"ok": True, "kind": "gfi", **stats}
    human = (
        f"Ingested GFI workbook: {stats.get('researchers', 0)} new researchers, "
        f"{stats.get('updated', 0)} updated (rows_read={stats.get('rows_read', 0)})"
    )
    emit(payload, as_json=as_json, human=human)
    raise typer.Exit(EXIT_OK)


@data_app.command("refresh")
def data_refresh_cmd(
    ctx: typer.Context,
    school: Optional[str] = typer.Option(None, "--school", help="Faculty school id to re-collect"),
    zip_path: Optional[Path] = typer.Option(None, "--zip", help="Summer-compatible zip to reload"),
    reload_bundled: bool = typer.Option(False, "--reload-bundled", help="Reload first available Summer zip"),
    json_out: bool = JsonOpt,
) -> None:
    """Enqueue-style refresh: faculty collect and/or zip reload (runs in-process)."""
    as_json = _want_json(ctx, json_out)
    if not school and not zip_path and not reload_bundled:
        raise typer.Exit(
            emit_error(
                "usage",
                "Provide --school and/or --zip / --reload-bundled",
                as_json=as_json,
                exit_code=2,
            )
        )
    from studio.db import connect
    from studio.library_refresh import refresh_via_faculty_collect, reload_summer_zip

    out: dict = {}
    if school:
        collect = refresh_via_faculty_collect(school)
        people = collect.get("people") if isinstance(collect, dict) else None
        if people:
            from studio.faculty import import_people

            conn = connect()
            try:
                import_people(conn, school, people)
            finally:
                conn.close()
        out["collect"] = collect
    if zip_path or reload_bundled:
        conn = connect()
        try:
            out["zip"] = reload_summer_zip(conn, zip_path)
        finally:
            conn.close()
    emit({"ok": True, "result": out}, as_json=as_json, human=str(out))
    raise typer.Exit(EXIT_OK)


# Typer needs a callable for console_scripts; expose `app` as the entry.
# setuptools entry_points: astudio = studio.cli.main:app  works with Typer.


if __name__ == "__main__":
    app()
