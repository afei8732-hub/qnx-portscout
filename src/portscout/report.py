"""Reporters: text, JSON, SARIF 2.1.0 and HTML.

All four renderers consume the same ``(ScanResult, ScanScore)`` pair, so a finding looks the
same in a terminal, in CI, in a code-scanning dashboard and in a browser.

Design notes
------------
* The text report is the primary artefact: it is what a human reads before starting a port.
  It groups by *family* (one porting decision) rather than by rule, so the reader sees
  "replace the epoll loop (7 sites)" instead of seven near-identical blocks.
* SARIF maps severity onto the GitHub/VS Code levels (error/warning/note), puts the QNX doc
  URL in ``helpUri`` and the QNX replacement snippet in the rule's ``help.text`` — that is
  what makes a result actionable in an editor.
* ``credits``/``invocations`` are filled in so that SARIF consumers do not warn about a
  report without run metadata.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .rules import SEVERITY_ORDER, RuleSet
from .scanner import ScanResult
from .scoring import ScanScore, verdict_text

SARIF_LEVEL = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "none",
}
SARIF_SECURITY_SEVERITY = {
    "critical": "9.5",
    "high": "8.0",
    "medium": "5.5",
    "low": "2.5",
    "info": "0.0",
}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


#: Every report ends with this: the tool is not a QNX product, and the trademark is not ours.
DISCLAIMER = (
    "QNX, QNX OS and QNX SDP are trademarks of BlackBerry Limited. PortScout is an "
    "independent open-source tool and is not affiliated with, endorsed by, or supported by "
    "BlackBerry/QNX."
)


def _human_bytes(n: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GiB"


def meta(result: ScanResult, rules: RuleSet, *, duration_s: float | None = None) -> dict[str, Any]:
    return {
        "tool": "portscout",
        "version": __version__,
        "generated_at": _now(),
        "target": str(result.root),
        "files_scanned": result.files_scanned,
        "bytes_scanned": result.bytes_scanned,
        "findings": len(result.findings),
        "rules_in_database": len(rules),
        "rules_matched": len(result.rules_matched),
        "files_skipped": len(result.skipped),
        "skipped": [{"path": p, "reason": reason} for p, reason in result.skipped],
        "duration_s": round(duration_s, 3) if duration_s is not None else None,
        "python": platform.python_version(),
        "platform": sys.platform,
        "disclaimer": DISCLAIMER,
    }


# -------------------------------------------------------------------------------- text ----


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line if line.strip() else "" for line in text.splitlines())


def text_report(
    result: ScanResult,
    score: ScanScore,
    rules: RuleSet,
    *,
    show_verification: bool = False,
    width: int = 96,
) -> str:
    m = meta(result, rules)
    out: list[str] = []
    add = out.append

    add("=" * width)
    add(f"PortScout {m['version']} — QNX SDP 8.0 port-readiness report")
    add("=" * width)
    add(f"target     {m['target']}")
    add(
        f"scanned    {m['files_scanned']} files, {_human_bytes(m['bytes_scanned'])}, "
        f"{m['rules_matched']}/{m['rules_in_database']} rules matched"
    )
    add(f"generated  {m['generated_at']}")
    add("")
    verdict = score.verdict.upper()
    add(
        f"readiness  {score.readiness}/100   verdict {verdict}   "
        f"penalty {score.penalty}   effort ≈{score.hours[0]:g}–{score.hours[1]:g} h"
    )
    add(_indent(_wrap(score.headline, width)))
    add("")
    add(_indent(_wrap(verdict_text(score.verdict), width)))
    add("")

    if not result.findings:
        add("No findings. The rule database covers the APIs, headers and build conventions")
        add("that most often break QNX 8.0 ports; it is not a proof of portability.")
        return "\n".join(out) + "\n"

    add("SEVERITY   " + "  ".join(f"{s}={score.severity_counts.get(s, 0)}" for s in SEVERITY_ORDER))
    add("")
    add("SUMMARY BY FAMILY (one row = one porting decision)")
    add(f"  {'weight':>6}  {'severity':<9} {'findings':>8}  {'effort':>12}  family / rules")
    for fam in score.families:
        add(
            f"  {fam.weight:>6}  {fam.severity:<9} {fam.finding_count:>8}  "
            f"{fam.hours[0]:>5.1f}–{fam.hours[1]:<5.1f}h  {fam.family}  ({', '.join(fam.rule_ids)})"
        )
    add("")

    add("FINDINGS")
    for fam in score.families:
        items = [f for f in result.findings if f.family == fam.family]
        worst = fam.worst
        add("")
        add("-" * width)
        add(f"[{worst.severity}] {worst.rule_id}  {worst.title}")
        add(
            f"  family {fam.family} · {len(items)} site(s) · QNX status: {worst.status} "
            f"({worst.verified_by})"
        )
        if worst.details:
            add(_indent(_wrap(worst.details, width)))
        if worst.status == "needs_verification":
            add("  ! Not settled by documentation alone — confirm on target with qnx/probe.")
        elif worst.doc_quote and show_verification:
            add(_indent(_wrap(f'QNX 8.0 docs: "{worst.doc_quote}"', width)))
        add("")
        add("  sites:")
        for f in items:
            add(f"    {f.path}:{f.line}:{f.column}  {f.text.strip()[:120]}")
        add("")
        add(f"  replace with: {worst.replacement_summary}")
        if worst.replacement_snippet.strip():
            add(_indent(worst.replacement_snippet.rstrip(), "      "))
        add(f"  QNX doc: {worst.qnx_doc}")

    unverified = [f for f in result.findings if f.status == "needs_verification"]
    if unverified:
        add("")
        add("-" * width)
        add("NEEDS VERIFICATION — documented silence, not documented absence")
        add("  These rules matched, but the QNX 8.0 reference does not settle them either way,")
        add("  so they are reported at weight 0. Build and run qnx/probe on the target to close")
        add("  each one out before acting on it.")
        seen: set[str] = set()
        for f in unverified:
            if f.rule_id in seen:
                continue
            seen.add(f.rule_id)
            add(f"  {f.rule_id}  {f.title}")
            add(f"      first seen: {f.path}:{f.line}")

    add("")
    add("-" * width)
    add("WHAT THIS REPORT DOES NOT COVER")
    for line in (
        "third-party/vendored subtrees (third_party/, subprojects/, node_modules/) are skipped",
        f"{len(result.skipped)} file(s) were skipped: large, binary, empty or PortScout output",
        "runtime behaviour: signals, priority inversion, resource-manager semantics, memory locking",
        "performance: QNX scheduling and message-passing costs differ from Linux's",
        "anything the rule database has no rule for — absence of a finding is not portability",
    ):
        add(f"  - {line}")
    add("")
    add(DISCLAIMER)
    add("")
    return "\n".join(out) + "\n"


def _wrap(text: str, width: int, prefix: str = "") -> str:
    import textwrap

    return (
        "\n".join(
            textwrap.wrap(
                text, width=width - len(prefix), initial_indent=prefix, subsequent_indent=prefix
            )
        )
        or text
    )


# -------------------------------------------------------------------------------- json ----


def json_report(
    result: ScanResult,
    score: ScanScore,
    rules: RuleSet,
    *,
    duration_s: float | None = None,
    include_context: bool = True,
) -> str:
    payload = {
        "schema": "portscout/scan/1",
        "meta": meta(result, rules, duration_s=duration_s),
        "score": score.to_dict(),
        "findings": [f.to_dict() for f in result.findings],
        "rules": {
            "total": len(rules),
            "matched": [
                {
                    "id": rid,
                    "title": r.title,
                    "severity": r.severity,
                    "status": r.status,
                    "family": r.family,
                    "findings": result.rules_matched[rid],
                }
                for r in rules
                if (rid := r.id) in result.rules_matched
            ],
        },
        "rules_hit": sorted(result.rules_matched),
        "skipped": [{"path": p, "reason": r} for p, r in result.skipped],
    }
    if not include_context:
        for f in payload["findings"]:
            f["context"] = []
    return json.dumps(payload, indent=2, sort_keys=False) + "\n"


# -------------------------------------------------------------------------------- sarif ---


def sarif_report(result: ScanResult, score: ScanScore, rules: RuleSet) -> str:
    """SARIF 2.1.0, accepted by GitHub code scanning and VS Code SARIF Viewer."""
    hit_ids = {f.rule_id for f in result.findings}
    hit_rules = [r for r in rules if r.id in hit_ids]
    rule_index = {r.id: i for i, r in enumerate(hit_rules)}

    sarif_rules = []
    for r in hit_rules:
        help_text = r.replacement.summary
        if r.replacement.snippet.strip():
            help_text += "\n\n```c\n" + r.replacement.snippet.rstrip() + "\n```"
        if r.details:
            help_text += "\n\n" + r.details
        sarif_rules.append(
            {
                "id": r.id,
                "name": _sarif_name(r.id, r.family),
                "shortDescription": {"text": r.title},
                "fullDescription": {"text": r.details or r.title},
                "help": {"text": help_text, "markdown": help_text},
                "helpUri": r.qnx_doc,
                "defaultConfiguration": {"level": SARIF_LEVEL.get(r.severity, "warning")},
                "properties": {
                    "tags": ["qnx", "portability", *r.tags],
                    "precision": "very-high" if r.status == "absent" else "high",
                    "security-severity": SARIF_SECURITY_SEVERITY.get(r.severity, "5.0"),
                    "qnx-status": r.status,
                    "verified-by": r.verified_by,
                    "family": r.family,
                },
            }
        )

    results = []
    for f in result.findings:
        result_obj: dict[str, Any] = {
            "ruleId": f.rule_id,
            "ruleIndex": rule_index[f.rule_id],
            "level": SARIF_LEVEL.get(f.severity, "warning"),
            "message": {"text": f"{f.title}\n\nQNX 8.0 replacement: {f.replacement_summary}"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": f.path, "uriBaseId": "SRCROOT"},
                        "region": {
                            "startLine": f.line,
                            "startColumn": f.column,
                            "snippet": {"text": f.text.strip()[:400]},
                        },
                    }
                }
            ],
            "properties": {"family": f.family, "qnx-status": f.status},
        }
        if f.status == "needs_verification":
            result_obj["suppressions"] = [
                {
                    "kind": "external",
                    "status": "underReview",
                    "justification": "QNX 8.0 documentation does not settle this; verify with qnx/probe.",
                }
            ]
        results.append(result_obj)

    doc = {
        "$schema": "https://docs.oasis-open.org/sarif/sarif/v2.1.0/cs01/schemas/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "PortScout",
                        "version": __version__,
                        "informationUri": "https://github.com/afei8732-hub/qnx-portscout",
                        "rules": sarif_rules,
                    }
                },
                "invocations": [
                    {
                        "executionSuccessful": True,
                        "commandLine": "portscout scan",
                        "properties": {"readiness": score.readiness, "verdict": score.verdict},
                    }
                ],
                "originalUriBaseIds": {"SRCROOT": {"uri": Path(result.root).as_uri() + "/"}},
                "results": results,
                "properties": {
                    "readiness": score.readiness,
                    "penalty": score.penalty,
                    "verdict": score.verdict,
                    "effort_hours_range": list(score.hours),
                },
            }
        ],
    }
    return json.dumps(doc, indent=2) + "\n"


def _sarif_name(rule_id: str, family: str) -> str:
    """SARIF wants a PascalCase identifier for the rule name."""
    return "".join(part.capitalize() for part in family.replace("-", " ").split()) + rule_id


# ------------------------------------------------------------------------------ dispatch --

FORMATS = ("text", "json", "sarif", "html")


def render(fmt: str, result: ScanResult, score: ScanScore, rules: RuleSet, **kw: Any) -> str:
    if fmt == "text":
        return text_report(result, score, rules, **kw)
    if fmt == "json":
        return json_report(result, score, rules, **kw)
    if fmt == "sarif":
        return sarif_report(result, score, rules)
    if fmt == "html":
        from .htmlreport import html_report

        return html_report(result, score, rules)
    raise ValueError(f"unknown format {fmt!r} (expected one of {', '.join(FORMATS)})")
