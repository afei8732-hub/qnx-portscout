"""Command line entry point for PortScout.

Subcommands are wired up in later milestones (M2 scanner, M3 generator, M4 reporters);
this module owns the argparse surface so the CLI contract is stable from M1 onwards.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portscout",
        description=(
            "PortScout — QNX 8.0 port-readiness analyzer. Scans a Linux-oriented C/C++ "
            "source tree for APIs and build conventions that QNX SDP 8.0 handles "
            "differently, scores how far it is from building with qcc, and generates "
            "QNX build scaffolding."
        ),
        epilog="Apache-2.0. QNX is a trademark of BlackBerry Limited. Not affiliated.",
    )
    parser.add_argument("--version", action="version", version=f"portscout {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    scan = sub.add_parser("scan", help="scan a source tree and report porting hazards")
    scan.add_argument("path", help="root of the source tree to scan")
    scan.add_argument(
        "--format",
        default="text",
        choices=["text", "json", "sarif", "html"],
        help="report format (default: text)",
    )
    scan.add_argument("-o", "--output", help="write the report to this file instead of stdout")

    rules = sub.add_parser("rules", help="inspect the QNX 8.0 rule database")
    rules.add_argument("--audit", action="store_true", help="show evidence status per rule")

    gen = sub.add_parser("generate", help="generate qnx/build/ scaffolding for a project")
    gen.add_argument("path", help="root of the project")
    gen.add_argument("--out", default=None, help="output directory (default: <path>/qnx/build)")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    print(f"portscout: '{args.command}' is not available in this build", file=sys.stderr)
    return 2
