"""Rule database model, loading and validation.

A rule is a *claim about QNX 8.0* plus the pattern that finds it in a source tree.
Claims must be auditable, so every rule carries:

* ``status``      — absent / present / different / needs_verification
* ``qnx_doc``     — the QNX 8.0 documentation URL that backs the claim
* ``doc_quote``   — the sentence from that page that backs the claim (when it is a quote)
* ``verify``      — machine-checkable evidence:
    * ``absent:  [names]``  must *not* appear in the QNX 8.0 C library inventory
    * ``present: [names]``  must appear in the inventory (usually the replacement APIs)
* ``verified_by`` — ``lib_ref_inventory`` | ``doc_quote`` | ``docs_survey`` | ``needs_verification``

``scripts/verify_rules.py`` enforces the above against the live documentation site.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from . import RULES_SCHEMA_VERSION, __version__

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_RULES_PATH = DATA_DIR / "rules.yaml"
INVENTORY_PATH = DATA_DIR / "qnx8_apinames.json"

Severity = Literal["critical", "high", "medium", "low", "info"]
Status = Literal["absent", "present", "different", "needs_verification"]

#: Scoring weight per severity. ``info`` never affects the score.
SEVERITY_WEIGHT: dict[str, int] = {
    "critical": 25,
    "high": 12,
    "medium": 6,
    "low": 3,
    "info": 0,
}

SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"]

#: T-shirt sizes used in reports and the effort estimate (hours per effort point).
EFFORT_HOURS_PER_POINT = 1.5

_VALID_KINDS = {"symbol", "header", "path", "macro_guard", "build_flag", "regex"}

#: How a rule's claim is evidenced. See RULES_NOTES.md §2 and the header of data/rules.yaml.
EVIDENCE_KINDS = {
    "lib_ref_inventory",
    "doc_quote",
    "docs_survey",
    "needs_verification",
}


class RuleError(ValueError):
    """Raised when the rule database is malformed or a claim is unsupported."""


@dataclass(frozen=True)
class Replacement:
    summary: str
    snippet: str = ""
    doc: str = ""


@dataclass(frozen=True)
class Match:
    kind: str
    names: tuple[str, ...] = ()
    headers: tuple[str, ...] = ()
    patterns: tuple[str, ...] = ()
    file_globs: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()

    @property
    def regexes(self) -> tuple[re.Pattern[str], ...]:
        """Compiled patterns: one per name/header/pattern depending on ``kind``."""
        out: list[re.Pattern[str]] = []
        word = r"(?<![\w$]){}(?![\w$])"
        if self.kind == "symbol":
            for name in self.names:
                out.append(re.compile(word.format(re.escape(name))))
        elif self.kind == "header":
            for header in self.headers:
                out.append(
                    re.compile(
                        r"^[ \t]*#[ \t]*include[ \t]*[<\"][ \t]*"
                        + re.escape(header)
                        + r"[ \t]*[>\"]",
                        re.MULTILINE,
                    )
                )
        elif self.kind == "path":
            for pattern in self.patterns:
                out.append(re.compile(pattern))
        elif self.kind == "macro_guard":
            for pattern in self.patterns:
                out.append(re.compile(pattern))
        elif self.kind == "build_flag":
            for flag in self.flags:
                out.append(re.compile(r"(?<![\w-])" + re.escape(flag) + r"(?![\w-])"))
        elif self.kind == "regex":
            for pattern in self.patterns:
                out.append(re.compile(pattern))
        return tuple(out)


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    family: str
    severity: Severity
    effort: int
    status: Status
    verified_by: str
    qnx_doc: str
    match: Match
    replacement: Replacement
    doc_quote: str = ""
    details: str = ""
    absent: tuple[str, ...] = ()
    present: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    weight: int = field(init=False, default=0)
    _compiled: tuple[re.Pattern[str], ...] = field(init=False, default=(), repr=False)

    def __post_init__(self) -> None:
        # A rule the documentation does not settle is reported, but costs nothing: the score
        # must not move on "we could not find out whether this is a problem".
        weight = 0 if self.status == "needs_verification" else SEVERITY_WEIGHT[self.severity]
        object.__setattr__(self, "weight", weight)
        object.__setattr__(self, "_compiled", self.match.regexes)

    @property
    def regexes(self) -> tuple[re.Pattern[str], ...]:
        """Compiled matchers for this rule, built once at load time."""
        return self._compiled

    @property
    def hours(self) -> tuple[float, float]:
        """Optimistic / pessimistic human effort in hours for this rule family."""
        lo = max(0.25, (self.effort - 0.5) * EFFORT_HOURS_PER_POINT)
        hi = (self.effort + 0.5) * EFFORT_HOURS_PER_POINT
        return (round(lo, 1), round(hi, 1))

    @property
    def replacement_doc(self) -> str:
        """QNX 8.0 page for the recommended replacement (may equal ``qnx_doc``)."""
        return self.replacement.doc or ""

    def applies_to(self, filename: str) -> bool:
        if self.match.kind == "build_flag":
            return _is_build_file(filename)
        if self.match.file_globs:
            return any(
                Path(filename).match(g) or Path(filename).name == g for g in self.match.file_globs
            )
        return _is_source_file(filename)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "family": self.family,
            "severity": self.severity,
            "weight": self.weight,
            "effort": self.effort,
            "status": self.status,
            "verified_by": self.verified_by,
            "qnx_doc": self.qnx_doc,
            "doc_quote": self.doc_quote,
            "details": self.details,
            "match": {
                "kind": self.match.kind,
                "names": list(self.match.names),
                "headers": list(self.match.headers),
                "patterns": list(self.match.patterns),
                "flags": list(self.match.flags),
                "file_globs": list(self.match.file_globs),
            },
            "replacement": {
                "summary": self.replacement.summary,
                "snippet": self.replacement.snippet,
                "doc": self.replacement.doc,
            },
            "verify": {"absent": list(self.absent), "present": list(self.present)},
            "tags": list(self.tags),
        }


SOURCE_SUFFIXES = {
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".cxx",
    ".hpp",
    ".hh",
    ".hxx",
    ".inl",
    ".ipp",
    ".m",
    ".mm",
    ".cu",
}
BUILD_FILES = {
    "CMakeLists.txt",
    "Makefile",
    "Makefile.am",
    "Makefile.in",
    "configure.ac",
    "configure.in",
    "meson.build",
    "meson_options.txt",
    "GNUmakefile",
    "Kconfig",
}


def _is_source_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in SOURCE_SUFFIXES


def _is_build_file(filename: str) -> bool:
    name = Path(filename).name
    return (
        name in BUILD_FILES
        or name.endswith(".mk")
        or name.endswith(".cmake")
        or name.endswith(".ac")
        or name.endswith(".pc.in")
    )


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...]
    schema: int
    doc_set: str
    source: Path | None = None

    def __len__(self) -> int:
        return len(self.rules)

    def __iter__(self):
        return iter(self.rules)

    def __getitem__(self, key: str | int) -> Rule:
        """``rules["PS001"]`` by id, ``rules[0]`` by position."""
        if isinstance(key, str):
            try:
                return self.by_id[key]
            except KeyError:
                raise KeyError(f"no such rule: {key}") from None
        return self.rules[key]

    @property
    def by_id(self) -> dict[str, Rule]:
        return {r.id: r for r in self.rules}

    def audit(self, inventory: dict[str, str] | None = None) -> list[dict[str, Any]]:
        """Static audit: does each rule have doc + evidence, and does it agree with the inventory?"""
        inv = inventory if inventory is not None else load_inventory()
        rows = []
        for rule in self.rules:
            problems: list[str] = []
            if not rule.qnx_doc.startswith("https://www.qnx.com/developers/docs/8.0/"):
                problems.append("qnx_doc is not a QNX 8.0 documentation URL")
            if rule.verified_by not in EVIDENCE_KINDS:
                problems.append(f"unknown verified_by {rule.verified_by!r}")
            if rule.verified_by == "lib_ref_inventory" and not (rule.absent or rule.present):
                problems.append("lib_ref_inventory rule without verify.absent/present lists")
            if rule.verified_by == "doc_quote" and not rule.doc_quote:
                problems.append("doc_quote rule without a quote")
            if rule.verified_by == "docs_survey" and not rule.details:
                problems.append("docs_survey rule without details explaining the survey")
            if rule.status == "needs_verification" and rule.verified_by != "needs_verification":
                problems.append("needs_verification rule must say verified_by: needs_verification")
            if rule.verified_by == "needs_verification" and rule.status != "needs_verification":
                problems.append(
                    "verified_by: needs_verification requires status needs_verification"
                )
            for name in rule.absent:
                if name in inv:
                    problems.append(f"claims absent but QNX 8.0 documents {name}()")
            for name in rule.present:
                if name not in inv:
                    problems.append(f"claims present but QNX 8.0 does not document {name}()")
            rows.append(
                {
                    "id": rule.id,
                    "status": rule.status,
                    "verified_by": rule.verified_by,
                    "ok": not problems,
                    "problems": problems,
                }
            )
        return rows


def load_inventory(path: Path | None = None) -> dict[str, str]:
    """Load the harvested QNX 8.0 API inventory (name -> where it is documented).

    ``symbols`` are the 1 880 names in the C Library Reference index; ``external`` are the
    145 names that index points at but that live in another QNX 8.0 doc set (io-sock, the
    kernel/neutrino guide, PCI server…). Both are documented QNX 8.0 APIs, so both count as
    "present"; the value records which doc set so a report can say where to look.
    """
    p = path or INVENTORY_PATH
    data = json.loads(p.read_text())
    inv = {name: path_ for name, path_ in data["symbols"].items()}
    inv.update({name: f"docset:{docset}" for name, docset in data.get("external", {}).items()})
    return inv


def inventory_meta(path: Path | None = None) -> dict[str, Any]:
    p = path or INVENTORY_PATH
    data = json.loads(p.read_text())
    return {k: v for k, v in data.items() if k != "symbols"}


def _as_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(v) for v in value)


def parse_rules(raw: dict[str, Any], source: Path | None = None) -> RuleSet:
    schema = int(raw.get("schema", 0))
    if schema != RULES_SCHEMA_VERSION:
        raise RuleError(f"unsupported rule schema {schema}, expected {RULES_SCHEMA_VERSION}")
    entries = raw.get("rules") or []
    if not isinstance(entries, list) or not entries:
        raise RuleError("rule database contains no rules")

    seen: set[str] = set()
    rules: list[Rule] = []
    for entry in entries:
        rid = str(entry.get("id", "")).strip()
        if not re.fullmatch(r"PS\d{3}", rid):
            raise RuleError(f"invalid rule id {rid!r}")
        if rid in seen:
            raise RuleError(f"duplicate rule id {rid}")
        seen.add(rid)

        match_raw = entry.get("match") or {}
        kind = match_raw.get("kind")
        if kind not in _VALID_KINDS:
            raise RuleError(f"{rid}: unknown match kind {kind!r}")
        severity = entry.get("severity")
        if severity not in SEVERITY_WEIGHT:
            raise RuleError(f"{rid}: invalid severity {severity!r}")
        status = entry.get("status")
        if status not in ("absent", "present", "different", "needs_verification"):
            raise RuleError(f"{rid}: invalid status {status!r}")
        effort = int(entry.get("effort", 2))
        if not 1 <= effort <= 5:
            raise RuleError(f"{rid}: effort must be 1..5")
        qnx_doc = str(entry.get("qnx_doc", ""))
        if not qnx_doc.startswith("https://www.qnx.com/developers/docs/8.0/"):
            raise RuleError(f"{rid}: qnx_doc must be a QNX 8.0 documentation URL")

        repl_raw = entry.get("replacement") or {}
        verify_raw = entry.get("verify") or {}
        rule = Rule(
            id=rid,
            title=str(entry.get("title", "")).strip(),
            category=str(entry.get("category", "misc")),
            family=str(entry.get("family", rid)),
            severity=severity,  # type: ignore[arg-type]
            effort=effort,
            status=status,  # type: ignore[arg-type]
            verified_by=str(entry.get("verified_by", "lib_ref_inventory")),
            qnx_doc=qnx_doc,
            match=Match(
                kind=str(kind),
                names=_as_tuple(match_raw.get("names")),
                headers=_as_tuple(match_raw.get("headers")),
                patterns=_as_tuple(match_raw.get("patterns")),
                file_globs=_as_tuple(match_raw.get("file_globs")),
                flags=_as_tuple(match_raw.get("flags")),
            ),
            replacement=Replacement(
                summary=str(repl_raw.get("summary", "")).strip(),
                snippet=str(repl_raw.get("snippet", "")),
                doc=str(repl_raw.get("doc", "")),
            ),
            doc_quote=str(entry.get("doc_quote", "")).strip(),
            details=str(entry.get("details", "")).strip(),
            absent=_as_tuple(verify_raw.get("absent")),
            present=_as_tuple(verify_raw.get("present")),
            tags=_as_tuple(entry.get("tags")),
        )
        if not rule.title:
            raise RuleError(f"{rid}: missing title")
        if not rule.match.regexes:
            raise RuleError(f"{rid}: match spec produces no patterns")
        rules.append(rule)

    return RuleSet(
        rules=tuple(rules),
        schema=schema,
        doc_set=str(raw.get("doc_set", "QNX SDP 8.0")),
        source=source,
    )


def load_rules(path: Path | None = None) -> RuleSet:
    p = Path(path) if path else DEFAULT_RULES_PATH
    raw = yaml.safe_load(p.read_text())
    if not isinstance(raw, dict):
        raise RuleError(f"{p}: expected a mapping at the top level")
    return parse_rules(raw, source=p)


@lru_cache(maxsize=4)
def _cached_rules(path_str: str) -> RuleSet:
    return load_rules(Path(path_str))


def get_rules(path: Path | None = None) -> RuleSet:
    """Cached loader used by the CLI and the scanner."""
    return _cached_rules(str(path or DEFAULT_RULES_PATH))


def ruleset_summary(rs: RuleSet) -> dict[str, Any]:
    from collections import Counter

    return {
        "count": len(rs),
        "schema": rs.schema,
        "doc_set": rs.doc_set,
        "version": __version__,
        "by_severity": dict(Counter(r.severity for r in rs.rules)),
        "by_status": dict(Counter(r.status for r in rs.rules)),
        "by_category": dict(Counter(r.category for r in rs.rules)),
        "by_verified_by": dict(Counter(r.verified_by for r in rs.rules)),
    }
