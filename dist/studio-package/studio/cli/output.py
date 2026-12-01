"""Human vs machine output helpers. Machine mode never bypasses safety."""

from __future__ import annotations

import json
import sys
from typing import Any

from rich.console import Console
from rich.table import Table

console = Console(stderr=False)
err_console = Console(stderr=True)

# Stable exit codes for scripts/agents
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_VALIDATION = 4
EXIT_BLOCKED = 5
EXIT_RUNTIME = 10


def emit(data: Any, *, as_json: bool, human: str | None = None) -> None:
    if as_json:
        console.print_json(json.dumps(data, default=str))
    elif human is not None:
        console.print(human)
    else:
        console.print(data)


def emit_error(code: str, message: str, *, as_json: bool, exit_code: int = EXIT_RUNTIME) -> int:
    payload = {"ok": False, "error": code, "message": message}
    if as_json:
        console.print_json(json.dumps(payload))
    else:
        err_console.print(f"[red]{code}[/red]: {message}")
    return exit_code


def table_rows(title: str, columns: list[str], rows: list[list[str]], *, as_json: bool, raw: Any) -> None:
    if as_json:
        emit(raw, as_json=True)
        return
    table = Table(title=title)
    for c in columns:
        table.add_column(c)
    for row in rows:
        table.add_row(*[str(c) for c in row])
    console.print(table)
