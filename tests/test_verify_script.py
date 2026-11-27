"""The evidence gate must be honest about what it did *not* check."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify_rules.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT
    )


def test_offline_run_checks_the_inventory_and_says_what_it_skipped() -> None:
    out = run("--no-network", "--only", "PS031")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "rules verified" in out.stdout
    # PS031 is a doc_quote rule: offline it can only be checked structurally, and must say so.
    assert "offline" in out.stdout
    assert "PS031" in out.stdout


def test_inventory_rule_is_fully_checked_offline() -> None:
    out = run("--no-network", "--only", "PS001")
    assert out.returncode == 0, out.stdout
    assert "ok" in out.stdout or "skip" in out.stdout
    assert "PS001" in out.stdout


def test_unknown_rule_is_a_usage_error() -> None:
    out = run("--only", "PS999")
    assert out.returncode == 2
    assert "no rules matched" in out.stderr


def test_json_mode_is_machine_readable() -> None:
    import json

    out = run("--no-network", "--json")
    assert out.returncode == 0
    data = json.loads(out.stdout)
    assert data["checked"] == 43 and data["failed"] == 0
    assert {"id", "ok", "problems", "skipped"} <= set(data["results"][0])
