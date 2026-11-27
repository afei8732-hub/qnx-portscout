"""CLI smoke tests. The full behavioural suite lands with the scanner (M2)."""

from __future__ import annotations

import pytest

from portscout import __version__
from portscout.cli import build_parser, main


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_parser_has_expected_subcommands() -> None:
    parser = build_parser()
    actions = [a for a in parser._actions if a.dest == "command"]
    assert actions, "expected a subparsers action"
    names = set(actions[0].choices)  # type: ignore[attr-defined]
    assert {"scan", "rules", "generate"} <= names


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "QNX 8.0" in out
