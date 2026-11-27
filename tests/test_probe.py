"""The on-target probe must at least compile: a typo there would only surface on QNX."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROBE_DIR = Path(__file__).resolve().parents[1] / "src" / "portscout" / "probe"
PROBE_C = PROBE_DIR / "probe.c"
PROBE_SH = PROBE_DIR / "probe.sh"

#: The probe includes QNX-only headers; a handful of declarations is enough to type-check it
#: on the host. This is *not* a QNX emulation — it only keeps the probe honest syntactically.
STUBS = {
    "sys/neutrino.h": """\
#ifndef _PORTSCOUT_STUB_NEUTRINO_H
#define _PORTSCOUT_STUB_NEUTRINO_H
#include <stdint.h>
typedef uint64_t rtmask_t;
#define _NTO_TCTL_RUNMASK 1
#define _NTO_TCTL_IO 2
#define _NTO_TCTL_NAME 3
int ThreadCtl(int cmd, void *data);
#endif
""",
}


@pytest.fixture(scope="module")
def cc() -> str:
    for candidate in ("cc", "gcc", "clang"):
        path = shutil.which(candidate)
        if path:
            return path
    pytest.skip("no C compiler on PATH")


@pytest.fixture(scope="module")
def stub_include(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("qnx-stubs")
    for rel, text in STUBS.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_probe_compiles_against_stub_headers(cc: str, stub_include: Path) -> None:
    out = subprocess.run(
        [cc, "-fsyntax-only", "-Wall", "-Wextra", "-Werror", "-I", str(stub_include), str(PROBE_C)],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr


def test_probe_reports_every_machine_readable_line() -> None:
    src = PROBE_C.read_text()
    assert "--json" in src  # accepts the flag, not just prints it
    for level in ("PASS", "FAIL", "SKIP"):
        assert level in src, level
    for rule in ("PS012", "PS013", "PS016", "PS017", "PS033", "PS037", "PS038", "PS039", "PS043"):
        assert rule in src + PROBE_SH.read_text(), rule


def test_probe_covers_the_unsettled_rules() -> None:
    from portscout.rules import get_rules

    src = PROBE_C.read_text() + PROBE_SH.read_text()
    for rule in get_rules():
        if rule.status != "needs_verification":
            continue
        assert rule.id in src, f"{rule.id} is needs_verification but nothing probes it"


def test_probe_script_is_posix_and_executable() -> None:
    assert PROBE_SH.exists() and PROBE_C.exists()
    assert PROBE_SH.stat().st_mode & 0o111
    if shutil.which("sh") is not None:
        assert subprocess.run(["sh", "-n", str(PROBE_SH)], capture_output=True).returncode == 0


def test_probe_script_compiles_and_links_each_check() -> None:
    src = PROBE_SH.read_text()
    assert "qcc" in src, "it is a QNX-host script, not a host script"
    # Every snippet must be a whole program: compile-only would hide a missing -lsocket.
    assert src.count("int main(void)") == src.count("\ncheck "), "every check needs a whole program"
    assert '-o "$WORK/t"' in src and "-c -o" not in src


def test_probe_script_says_what_it_does_with_the_exit_status() -> None:
    src = PROBE_SH.read_text()
    assert "answers, not a verdict" in src
    assert "qcc" in src
