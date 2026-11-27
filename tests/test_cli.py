"""CLI behaviour: argument surface, exit codes, and output routing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from portscout import __version__
from portscout.cli import EXIT_FINDINGS, EXIT_OK, EXIT_USAGE, build_parser, main

LOOP = "#include <sys/epoll.h>\nint main(void){ return epoll_create1(0) < 0; }\n"
CLEAN = "int main(void){ return 0; }\n"


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    (tmp_path / "loop.c").write_text(LOOP)
    return tmp_path


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_parser_has_expected_subcommands() -> None:
    parser = build_parser()
    actions = [a for a in parser._actions if a.dest == "command"]
    assert actions, "expected a subparsers action"
    assert {"scan", "rules", "generate"} <= set(actions[0].choices)  # type: ignore[attr-defined]


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == EXIT_USAGE
    out = capsys.readouterr().out
    assert "QNX 8.0" in out
    assert "scan" in out and "generate" in out


def test_scan_prints_a_text_report(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", str(tree)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "PS001" in out and "readiness" in out


def test_scan_writes_the_requested_format(
    tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "out" / "report.json"
    assert main(["scan", str(tree), "--format", "json", "-o", str(out_file)]) == EXIT_OK
    assert out_file.exists()
    doc = json.loads(out_file.read_text())
    assert doc["schema"] == "portscout/scan/1"
    assert doc["findings"]
    # Progress goes to stderr, so `portscout scan . > report.json` stays clean.
    assert "readiness" in capsys.readouterr().err


def test_fail_on_threshold(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", str(tree), "--fail-on", "critical"]) == EXIT_FINDINGS
    assert main(["scan", str(tree), "--fail-on", "medium"]) == EXIT_FINDINGS
    assert main(["scan", str(tree), "-o", str(tree / "r.txt")]) == EXIT_OK
    capsys.readouterr()


def test_fail_on_none_never_fails(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", str(tree), "--fail-on", "none", "-o", str(tree / "r.txt")]) == EXIT_OK
    capsys.readouterr()


def test_clean_tree_exits_zero_and_fails_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "ok.c").write_text(CLEAN)
    assert main(["scan", str(tmp_path), "--fail-on", "low"]) == EXIT_OK
    assert "ready" in capsys.readouterr().out.lower()


def test_missing_path_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", "/nonexistent/portscout"]) == EXIT_USAGE
    assert "no such directory" in capsys.readouterr().err


def test_scan_rejects_a_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "x.c"
    f.write_text(CLEAN)
    assert main(["scan", str(f)]) == EXIT_USAGE
    assert "not a directory" in capsys.readouterr().err


def test_rules_listing(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "PS001" in out
    assert "needs verification" in out


def test_rules_json_and_filters(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules", "--json", "--category", "event-notification"]) == EXIT_OK
    rules = json.loads(capsys.readouterr().out)
    assert rules and all(r["category"] == "event-notification" for r in rules)
    assert {"id", "title", "severity", "status", "verified_by", "qnx_doc"} <= set(rules[0])


def test_rules_audit_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules", "--audit"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "rules pass the evidence audit" in out
    assert "FAIL" not in out


def test_generate_writes_scaffolding(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["generate", str(tree)]) == EXIT_OK
    assert (tree / "qnx" / "build" / "common.mk").exists()
    out = capsys.readouterr().out
    assert "wrote" in out

    # A second run must not clobber; it reports the skips instead.
    assert main(["generate", str(tree)]) == EXIT_OK
    assert "skipped" in capsys.readouterr().out
    assert main(["generate", str(tree), "--force"]) == EXIT_OK


def test_generate_with_probe(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["generate", str(tree), "--with-probe", "--out", str(tree / "qnx")]) == EXIT_OK
    assert (tree / "qnx" / "probe" / "probe.sh").exists()
    capsys.readouterr()


def test_broken_pipe_is_not_an_error(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a, **_k):
        raise BrokenPipeError

    monkeypatch.setattr("portscout.cli.render", boom)
    assert main(["scan", str(tree)]) == EXIT_OK
