"""Command line entry point.

    portscout scan PATH [--format text|json|sarif|html] [-o FILE] [--fail-on LEVEL]
    portscout rules [--audit] [--json]
    portscout generate PATH [--out qnx] [--force] [--with-probe]

Exit codes: 0 success, 1 the report crossed ``--fail-on``, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .generator import generate
from .report import FORMATS, render
from .rules import SEVERITY_ORDER, get_rules, load_inventory
from .scanner import scan
from .scoring import score as score_result

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2

_FAIL_ON_RANK = {"none": 99, "critical": 0, "high": 1, "medium": 2, "low": 3}
_SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITY_ORDER)}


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

    scan_p = sub.add_parser("scan", help="scan a source tree and report porting hazards")
    scan_p.add_argument("path", help="root of the source tree to scan")
    scan_p.add_argument(
        "--format",
        default="text",
        choices=FORMATS,
        help="report format (default: text)",
    )
    scan_p.add_argument("-o", "--output", help="write the report to this file instead of stdout")
    scan_p.add_argument(
        "--min-severity",
        default="info",
        choices=SEVERITY_ORDER,
        help="drop findings below this severity (default: info, i.e. keep everything)",
    )
    scan_p.add_argument(
        "--fail-on",
        default="none",
        choices=list(_FAIL_ON_RANK),
        help="exit 1 if any finding reaches this severity (default: never fail)",
    )
    scan_p.add_argument(
        "--no-verification",
        action="store_true",
        help="omit needs_verification rules (only report what the docs settle)",
    )
    scan_p.add_argument(
        "--show-verification",
        action="store_true",
        help="include the quoted QNX documentation in the text report",
    )

    rules_p = sub.add_parser("rules", help="inspect the QNX 8.0 rule database")
    rules_p.add_argument(
        "--audit",
        action="store_true",
        help="check every rule's evidence against the harvested inventory",
    )
    rules_p.add_argument("--json", action="store_true", help="machine-readable output")
    rules_p.add_argument("--category", help="only show rules in this category")
    rules_p.add_argument("--severity", choices=SEVERITY_ORDER, help="only show this severity")

    gen_p = sub.add_parser("generate", help="generate qnx/ build scaffolding for a project")
    gen_p.add_argument("path", help="root of the project")
    gen_p.add_argument("--out", default=None, help="where to write (default: <path>/qnx)")
    gen_p.add_argument("--force", action="store_true", help="overwrite files that already exist")
    gen_p.add_argument(
        "--with-probe", action="store_true", help="also copy the on-target probe (qnx/probe/)"
    )

    return parser


def _cmd_scan(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.exists():
        print(f"portscout: no such directory: {root}", file=sys.stderr)
        return EXIT_USAGE
    if not root.is_dir():
        print(f"portscout: not a directory: {root}", file=sys.stderr)
        return EXIT_USAGE

    rules = get_rules()
    started = time.monotonic()
    result = scan(
        root, rules, min_severity=args.min_severity, include_verification=not args.no_verification
    )
    score = score_result(result)
    duration = time.monotonic() - started

    kwargs = {"duration_s": duration} if args.format == "json" else {}
    if args.format == "text":
        kwargs["show_verification"] = args.show_verification
    report = render(args.format, result, score, rules, **kwargs)

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report)
        print(f"portscout: {args.format} report for {root} -> {out}", file=sys.stderr)
        summary = (
            f"readiness {score.readiness}/100, verdict {score.verdict}, "
            f"{len(result.findings)} findings in {len(result.files_with_findings)} files"
        )
        print(f"portscout: {summary}", file=sys.stderr)
    else:
        sys.stdout.write(report)

    if args.fail_on != "none":
        floor = _FAIL_ON_RANK[args.fail_on]
        if any(_SEVERITY_RANK[f.severity] <= floor for f in result.findings):
            return EXIT_FINDINGS
    return EXIT_OK


def _cmd_rules(args: argparse.Namespace) -> int:
    rules = get_rules()
    selected = [
        r
        for r in rules
        if (not args.category or r.category == args.category)
        and (not args.severity or r.severity == args.severity)
    ]

    if args.audit:
        inventory = load_inventory()
        rows = {row["id"]: row for row in rules.audit(inventory)}
        bad = [rid for rid, row in rows.items() if not row["ok"]]
        if args.json:
            print(
                json.dumps(
                    {"rules": len(rules), "failed": bad, "rows": list(rows.values())}, indent=2
                )
            )
        else:
            for rid in sorted(rows):
                row = rows[rid]
                print(
                    f"{'ok  ' if row['ok'] else 'FAIL'} {rid} {row['verified_by']:<18} {row['status']}"
                )
                for problem in row["problems"]:
                    print(f"     ! {problem}")
            print(f"\n{len(rows) - len(bad)}/{len(rows)} rules pass the evidence audit")
        return EXIT_OK if not bad else EXIT_FINDINGS

    if args.json:
        print(json.dumps([r.to_dict() for r in selected], indent=2))
        return EXIT_OK

    by_cat: dict[str, list] = {}
    for r in selected:
        by_cat.setdefault(r.category, []).append(r)
    print(f"PortScout rule database — QNX SDP 8.0 ({len(selected)} rule(s))")
    for category in sorted(by_cat):
        print(f"\n{category}")
        for r in by_cat[category]:
            flag = "~" if r.status == "needs_verification" else " "
            print(f"  {flag}{r.id}  {r.severity:<8} {r.status:<18} {r.title}")
    print("\n~ = needs verification on target (reported at weight 0)")
    print(f"evidence: {', '.join(sorted({r.verified_by for r in selected}))}")
    return EXIT_OK


def _cmd_generate(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.is_dir():
        print(f"portscout: not a directory: {root}", file=sys.stderr)
        return EXIT_USAGE
    rules = get_rules()
    result = scan(root, rules)
    score = score_result(result)
    gen = generate(
        result, score, rules, out_dir=args.out, force=args.force, with_probe=args.with_probe
    )
    for f in gen.files:
        rel = f.path.relative_to(root) if str(f.path).startswith(str(root)) else f.path
        if f.skipped:
            print(f"  skipped  {rel}  ({f.reason})")
        else:
            print(f"  wrote    {rel}")
    print(
        f"\nportscout: readiness {score.readiness}/100 ({score.verdict}), "
        f"{len(result.findings)} findings; scaffolding in {gen.out_dir}"
    )
    if gen.skipped:
        print("portscout: some files were left alone — pass --force to overwrite")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return EXIT_USAGE
    handlers = {"scan": _cmd_scan, "rules": _cmd_rules, "generate": _cmd_generate}
    try:
        return handlers[args.command](args)
    except FileNotFoundError as exc:
        print(f"portscout: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except NotADirectoryError as exc:
        print(f"portscout: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except BrokenPipeError:  # e.g. `portscout scan . | head`
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
