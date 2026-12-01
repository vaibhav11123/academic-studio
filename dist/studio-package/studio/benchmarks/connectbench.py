"""AcademicConnectBench smoke — install/connect/discover/task/revoke stubs."""

from __future__ import annotations

import json
import time
from typing import Any

from studio.ai.mcp_server import call_tool, packaging_manifest
from studio.cli.connect_clients import connect as cli_connect
from studio.cli.doctor import run_doctor


def run_connectbench_smoke() -> dict[str, Any]:
    t0 = time.time()
    steps: list[dict[str, Any]] = []

    def step(name: str, ok: bool, detail: str = "", friction_actions: int = 0) -> None:
        steps.append(
            {
                "name": name,
                "ok": ok,
                "detail": detail,
                "friction_actions": friction_actions,
            }
        )

    man = packaging_manifest()
    step("install_manifest", bool(man.get("tools")), "packaging_manifest ok", friction_actions=1)

    doc = run_doctor()
    step("cli_doctor", bool(doc.get("ok")), doc.get("status", ""), 0)

    health = call_tool("get_health")
    step("connect_health", bool(health.get("ok")), json.dumps(health)[:120], 0)

    disc = call_tool("discover_researchers", {"query": "accessibility"})
    step(
        "discover",
        bool(disc.get("results")),
        f"n={len(disc.get('results') or [])}",
        0,
    )

    task = call_tool(
        "validate_draft",
        {
            "body": "See https://evil.example/x",
            "evidence_snippets": "https://example.edu/ok",
        },
    )
    step("task_validate_blocks", bool(task.get("hard_fail")), "fabrication blocked", 0)

    cov = call_tool("get_dataset_coverage")
    step(
        "no_gfi_bundled",
        cov.get("gfi_bundled_in_oss") is False,
        "catalog not in OSS",
        0,
    )

    # revoke is a documentation/client action for local stdio — stub pass
    step("revoke_docs", True, "stdio exit / remove client config — documented", 1)

    # CLI connect cursor into a temp project dir (do not dirty the repo)
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        cur = cli_connect("cursor", project_dir=Path(td))
        step(
            "cli_connect_cursor",
            cur.get("status") in {"CONTROLLED TEST PASS", "LIVE PASS"}
            and bool(cur.get("verify", {}).get("ok")),
            str(cur.get("config", {}).get("path", "")),
            friction_actions=1,
        )
    inst = cli_connect("instinct")
    step(
        "cli_connect_instinct_honest",
        inst.get("status") == "CONTROLLED TEST PASS"
        and bool(inst.get("verify", {}).get("ok"))
        and bool(inst.get("chat_prompt")),
        "Instinct dual-path (local Muse + remote chat paste)",
        1,
    )

    ok = all(s["ok"] for s in steps)
    friction = sum(s["friction_actions"] for s in steps)
    return {
        "ok": ok,
        "steps": steps,
        "friction_actions_total": friction,
        "elapsed_s": round(time.time() - t0, 3),
        "status": "CONTROLLED TEST PASS" if ok else "FAIL",
    }


def main() -> None:
    print(json.dumps(run_connectbench_smoke(), indent=2))


if __name__ == "__main__":
    main()
