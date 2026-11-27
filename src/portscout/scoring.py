"""Scoring: turn findings into a readiness number, an effort estimate and a verdict.

Porting advice that counts the same problem ten times is not advice, so the score works on
*families*: ``#include <sys/epoll.h>`` + ``epoll_create()`` + ``epoll_wait()`` is one decision
("replace the epoll event loop"), not three. Each family contributes the weight of its worst
finding, once, no matter how many call sites it has.

The three numbers that come out of here:

``readiness``  how close the tree is to building with ``qcc`` as-is, 0–100::

                  100
       readiness = ----------------------
                   1 + penalty / 40

   Penalty 0 → 100, one critical family (25) → 62, epoll+affinity+sendfile (25+12+12=49) → 45,
   the whole rule database (≈230) → 15. The curve is monotone and never reaches 0, so two bad
   trees are still comparable, and a single blocking issue cannot masquerade as a green build.

``effort``     a range in hours, summed per family from the rule's effort points (1 point ≈
               1.5 h). It is an estimate of *mechanical* work, not of debugging time.

``verdict``    a word a human can act on: ready / minor / moderate / blocked.

Findings with ``needs_verification`` are counted in the report but contribute weight 0, because
PortScout cannot cite the documentation for them — see RULES_NOTES.md §5.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .rules import EFFORT_HOURS_PER_POINT, SEVERITY_ORDER, SEVERITY_WEIGHT
from .scanner import Finding, ScanResult

#: Half-saturation constant of the readiness curve (penalty that halves the score).
HALF_SATURATION = 40.0


@dataclass
class FamilyScore:
    family: str
    weight: int
    severity: str
    effort: int
    hours: tuple[float, float]
    finding_count: int
    rule_ids: tuple[str, ...]
    worst: Finding
    verified: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "weight": self.weight,
            "severity": self.severity,
            "effort_points": self.effort,
            "hours_range": list(self.hours),
            "findings": self.finding_count,
            "rules": list(self.rule_ids),
            "verified": self.verified,
        }


@dataclass
class ScanScore:
    readiness: int
    penalty: int
    verdict: str
    headline: str
    severity_counts: dict[str, int]
    families: list[FamilyScore] = field(default_factory=list)
    hours: tuple[float, float] = (0.0, 0.0)
    unverified_families: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "readiness": self.readiness,
            "penalty": self.penalty,
            "verdict": self.verdict,
            "headline": self.headline,
            "severity_counts": self.severity_counts,
            "families": [f.to_dict() for f in self.families],
            "effort_hours_range": list(self.hours),
            "unverified_families": self.unverified_families,
        }


_VERDICTS = {
    "ready": (
        "No porting hazards found in the rule database — this tree should configure and "
        "build with qcc as-is. Run the QNX probe to confirm the runtime behaviour."
    ),
    "minor": (
        "Only low/medium-severity differences were found. Expect a handful of localised "
        "edits (guards, flags, a replacement call or two) before the first build."
    ),
    "moderate": (
        "High-severity differences were found — at least one subsystem (event loop, "
        "filesystem, build system) needs a real QNX implementation, not just a guard."
    ),
    "blocked": (
        "Critical differences were found: a core API the tree is built around does not "
        "exist on QNX 8.0. Plan the replacement design before starting the port."
    ),
}


def score(result: ScanResult) -> ScanScore:
    """Score a :class:`~portscout.scanner.ScanResult`."""
    severity_counts = {s: 0 for s in SEVERITY_ORDER}
    verified_counts = {s: 0 for s in SEVERITY_ORDER}
    by_family: dict[str, list[Finding]] = {}
    for f in result.findings:
        severity_counts[f.severity] = severity_counts.get(f.severity, 0) + 1
        if f.status != "needs_verification":
            verified_counts[f.severity] = verified_counts.get(f.severity, 0) + 1
        by_family.setdefault(f.family, []).append(f)

    families: list[FamilyScore] = []
    for family, items in by_family.items():
        # Worst finding decides the family: highest weight, then highest effort.
        worst = max(items, key=lambda f: (f.weight, f.effort))
        effort = max(f.effort for f in items)
        verified = all(f.status != "needs_verification" for f in items)
        lo = max(0.25, (effort - 0.5) * EFFORT_HOURS_PER_POINT)
        hi = (effort + 0.5) * EFFORT_HOURS_PER_POINT
        families.append(
            FamilyScore(
                family=family,
                weight=worst.weight,
                severity=worst.severity,
                effort=effort,
                hours=(round(lo, 1), round(hi, 1)),
                finding_count=len(items),
                rule_ids=tuple(sorted({f.rule_id for f in items})),
                worst=worst,
                verified=verified,
            )
        )

    families.sort(key=lambda f: (-f.weight, f.family))
    penalty = sum(f.weight for f in families)
    readiness = round(100.0 / (1.0 + penalty / HALF_SATURATION), 0)
    hours = (
        round(sum(f.hours[0] for f in families), 1),
        round(sum(f.hours[1] for f in families), 1),
    )

    # The verdict follows the *weighted* families, so a documentation-silent match cannot make
    # a tree look blocked (or, worse, a tree full of them look clean — that is "unverified").
    top_weight = max((f.weight for f in families if f.verified), default=0)
    if top_weight >= SEVERITY_WEIGHT["critical"]:
        verdict = "blocked"
    elif top_weight >= SEVERITY_WEIGHT["high"]:
        verdict = "moderate"
    elif top_weight > 0:
        verdict = "minor"
    elif families:
        verdict = "unverified"
    else:
        verdict = "ready"

    headline = _headline(
        verdict,
        verified_counts,
        families,
        hours,
        readiness,
        unverified=len(result.findings) - sum(verified_counts.values()),
    )
    return ScanScore(
        readiness=int(readiness),
        penalty=penalty,
        verdict=verdict,
        headline=headline,
        severity_counts=severity_counts,
        families=families,
        hours=hours,
        unverified_families=sum(1 for f in families if not f.verified),
    )


def _headline(
    verdict: str,
    counts: dict[str, int],
    families: list[FamilyScore],
    hours: tuple[float, float],
    readiness: int,
    unverified: int = 0,
) -> str:
    if verdict == "ready":
        return "Port-ready per the rule database (0 hazards, 0 h of mechanical work)."
    if verdict == "unverified":
        return (
            f"No documented hazards; {len(families)} family/families ({unverified} finding(s)) can "
            f"only be settled on the target — documented silence, not documented absence "
            f"(≈{hours[0]:g}–{hours[1]:g} h of verification)."
        )
    parts = [f"readiness {readiness}/100"]
    parts.append(f"{counts.get('critical', 0)} critical + {counts.get('high', 0)} high findings")
    parts.append(f"{len(families)} distinct porting families")
    parts.append(f"≈{hours[0]:g}–{hours[1]:g} h of mechanical edits")
    if unverified:
        parts.append(f"{unverified} finding(s) need a run on the target")
    return "; ".join(parts) + "."


def verdict_text(verdict: str) -> str:
    """The one-paragraph explanation of a verdict, used by reporters."""
    return _VERDICTS.get(verdict, "")
