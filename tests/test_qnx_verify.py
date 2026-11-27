"""scripts/qnx-verify.sh is the only SDP-dependent code path; its no-SDP branch must be clean."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "qnx-verify.sh"


@pytest.fixture(scope="module")
def sh() -> str:
    path = shutil.which("sh")
    if path is None:
        pytest.skip("no POSIX shell")
    return path


def test_script_exists_and_is_executable() -> None:
    assert SCRIPT.exists()
    assert SCRIPT.stat().st_mode & 0o111


def test_script_parses(sh: str) -> None:
    out = subprocess.run([sh, "-n", str(SCRIPT)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def test_without_a_toolchain_it_says_so_and_exits_3(sh: str) -> None:
    env = dict(os.environ, PATH="/usr/bin:/bin")
    if shutil.which("qcc"):
        pytest.skip("qcc is installed here; the no-SDP branch cannot be exercised")
    out = subprocess.run([sh, str(SCRIPT)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert out.returncode == 3, out.stdout + out.stderr
    assert "qcc not in PATH" in out.stderr
    assert "HUMAN_STEPS.md" in out.stderr  # it must tell the operator where to go next


def test_it_never_pretends_to_have_verified_anything() -> None:
    src = SCRIPT.read_text()
    assert "runtime probe" in src
    assert "--run" in src and "TARGET_HOST" in src
    assert "exit 5" in src  # probes ran and disagreed -> distinguishable from a build failure


def test_documented_exit_codes_match_the_implementation() -> None:
    src = SCRIPT.read_text()
    header = src.split("set -u", 1)[0]
    for code in ("0", "3", "4", "5"):
        assert code in header, code
    assert "exit 3" in src and "exit 4" in src and "exit 5" in src
