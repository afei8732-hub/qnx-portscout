"""Source-tree scanner: apply the rule database to real files.

The scanner is deliberately simple and conservative:

* only files with a source/build suffix are read (``rules.SOURCE_SUFFIXES`` /
  ``rules.BUILD_FILES``), plus the globs a rule asks for;
* files larger than ``max_file_bytes`` (default 4 MiB) and files with a NUL byte in the
  first 8 KiB are skipped — generated/binary blobs are not worth porting advice;
* C/C++ comments are blanked before matching, so a porting TODO that merely *mentions*
  ``epoll_wait`` does not produce a finding. String literals are blanked for symbol rules
  (a log message that says "epoll_ctl failed" is not a call) but kept for path/regex rules
  (which is where ``"/proc/self/maps"`` lives);
* every finding keeps the original text of the matching line plus two lines of context, so
  the report can be acted on without opening the file.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import GENERATED_MARKER
from .rules import Rule, RuleSet, get_rules

#: Directories that never contain project source worth scanning.
SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".cache",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    ".venv",
    "venv",
    "node_modules",
    "bower_components",
    "third_party",
    "subprojects",
    ".idea",
    ".vscode",
    "build",
    "dist",
    "obj",
    "target",
    ".deps",
    "autom4te.cache",
    "CMakeFiles",
    ".build",
}

MAX_FILE_BYTES = 4 * 1024 * 1024
BINARY_SNIFF_BYTES = 8192
CONTEXT_LINES = 2

#: Rule kinds whose patterns look at string literals (paths, add-hoc regexes).
_KINDS_KEEPING_STRINGS = {"path", "regex"}


@dataclass(frozen=True)
class Finding:
    """One rule hit in one file."""

    rule_id: str
    path: str  # POSIX-style, relative to the scan root
    line: int  # 1-based
    column: int  # 1-based
    matched: str
    text: str  # the full source line, stripped of trailing newline
    context: tuple[str, ...] = ()
    family: str = ""
    severity: str = "medium"
    weight: int = 0
    effort: int = 1
    title: str = ""
    category: str = ""
    status: str = ""
    verified_by: str = ""
    qnx_doc: str = ""
    replacement_summary: str = ""
    replacement_snippet: str = ""
    replacement_doc: str = ""
    doc_quote: str = ""
    details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule_id,
            "title": self.title,
            "category": self.category,
            "family": self.family,
            "severity": self.severity,
            "status": self.status,
            "verified_by": self.verified_by,
            "effort": self.effort,
            "location": {
                "path": self.path,
                "line": self.line,
                "column": self.column,
                "snippet": self.text.strip()[:400],
            },
            "matched": self.matched,
            "context": list(self.context),
            "qnx_doc": self.qnx_doc,
            "doc_quote": self.doc_quote,
            "details": self.details,
            "replacement": {
                "summary": self.replacement_summary,
                "snippet": self.replacement_snippet,
                "doc": self.replacement_doc,
            },
        }

    @classmethod
    def from_rule(
        cls,
        rule: Rule,
        path: str,
        line: int,
        column: int,
        matched: str,
        text: str,
        context: Iterable[str] = (),
    ) -> Finding:
        return cls(
            rule_id=rule.id,
            path=path,
            line=line,
            column=column,
            matched=matched,
            text=text,
            context=tuple(context),
            family=rule.family,
            severity=rule.severity,
            weight=rule.weight,
            effort=rule.effort,
            title=rule.title,
            category=rule.category,
            status=rule.status,
            verified_by=rule.verified_by,
            qnx_doc=rule.qnx_doc,
            replacement_summary=rule.replacement.summary,
            replacement_snippet=rule.replacement.snippet,
            replacement_doc=rule.replacement_doc,
            doc_quote=rule.doc_quote,
            details=rule.details,
        )


@dataclass
class ScanResult:
    root: Path
    findings: list[Finding] = field(default_factory=list)
    files_scanned: int = 0
    bytes_scanned: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (path, reason)
    rules_matched: dict[str, int] = field(default_factory=dict)

    def __iter__(self) -> Iterator[Finding]:
        return iter(self.findings)

    def __len__(self) -> int:
        return len(self.findings)

    @property
    def files_with_findings(self) -> list[str]:
        return sorted({f.path for f in self.findings})

    @property
    def by_rule(self) -> dict[str, list[Finding]]:
        out: dict[str, list[Finding]] = {}
        for f in self.findings:
            out.setdefault(f.rule_id, []).append(f)
        return out

    @property
    def by_family(self) -> dict[str, list[Finding]]:
        out: dict[str, list[Finding]] = {}
        for f in self.findings:
            out.setdefault(f.family, []).append(f)
        return out

    def rules_hit(self, rs: RuleSet) -> list[Rule]:
        hit = {f.rule_id for f in self.findings}
        return [r for r in rs if r.id in hit]


# --------------------------------------------------------------------------- masking -----


def mask_c(src: str, *, blank_strings: bool) -> str:
    """Blank C/C++ comments (and optionally string contents) without moving offsets.

    Newlines are preserved so line numbers computed on the mask match the original.
    Handles ``//``, ``/* */``, ``'c'`` and ``"..."`` escapes. C++ raw strings are not
    modelled (a raw string containing ``epoll_wait`` is rare in portable code and the
    worst case is one extra finding).
    """
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif ch == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        elif ch in ('"', "'"):
            quote = ch
            j = i + 1
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == quote or src[j] == "\n":
                    j += 1
                    break
                j += 1
            if blank_strings and quote == '"':
                for k in range(i + 1, min(j, n) - 1):
                    if out[k] != "\n":
                        out[k] = "_"
            i = j
        else:
            i += 1
    return "".join(out)


def _line_index(text: str) -> list[int]:
    idx = [0]
    for m in re.finditer("\n", text):
        idx.append(m.end())
    return idx


def _locate(lines: list[str], line_no: int) -> tuple[str, tuple[str, ...]]:
    text = lines[line_no - 1].rstrip("\r\n") if 0 <= line_no - 1 < len(lines) else ""
    lo = max(0, line_no - 1 - CONTEXT_LINES)
    hi = min(len(lines), line_no + CONTEXT_LINES)
    return text, tuple(line.rstrip("\r\n") for line in lines[lo:hi])


# --------------------------------------------------------------------------- walking -----


def iter_candidate_files(root: Path, rules: RuleSet) -> Iterator[Path]:
    """Yield every file under *root* that at least one rule could apply to."""
    globs = {g for r in rules for g in r.match.file_globs}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if any(r.applies_to(name) for r in rules) or any(p.match(g) for g in globs):
                yield p


def skip_reason(path: Path) -> str | None:
    """Why this file should not be scanned, or ``None`` if it should.

    Every skip is reported by name so that a scan can account for what it did *not* look at:
    silently ignoring a 40 MiB generated blob or PortScout's own output looks like a clean tree.
    """
    try:
        size = path.stat().st_size
    except OSError as exc:
        return f"unreadable ({exc.__class__.__name__})"
    if size == 0:
        return "empty file"
    if size > MAX_FILE_BYTES:
        return f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MiB"
    try:
        with path.open("rb") as fh:
            head = fh.read(BINARY_SNIFF_BYTES)
    except OSError as exc:
        return f"unreadable ({exc.__class__.__name__})"
    if b"\x00" in head:
        return "binary (NUL byte in the first 8 KiB)"
    if GENERATED_MARKER in head[:600].decode("utf-8", "replace"):
        return "generated by PortScout"
    return None


def _read_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_FILE_BYTES:
        return None
    if b"\x00" in raw[:BINARY_SNIFF_BYTES]:
        return None
    return raw.decode("utf-8", "replace")


# --------------------------------------------------------------------------- scanning ----


def scan_file(path: Path, root: Path, rules: RuleSet) -> list[Finding]:
    """Scan one file and return its findings (possibly empty)."""
    src = _read_text(path)
    if src is None:
        return []
    if GENERATED_MARKER in src[:600]:
        # Our own output (or a file we generated earlier): never report it back.
        return []
    rel = path.relative_to(root).as_posix()
    lines = src.splitlines(keepends=True)
    index = _line_index(src)

    views: dict[bool, str] = {}

    def view(blank_strings: bool) -> str:
        if blank_strings not in views:
            views[blank_strings] = mask_c(src, blank_strings=blank_strings)
        return views[blank_strings]

    findings: list[Finding] = []
    for rule in rules:
        if not rule.applies_to(path.name) and not any(path.match(g) for g in rule.match.file_globs):
            continue
        keep_strings = rule.match.kind in _KINDS_KEEPING_STRINGS
        haystack = view(blank_strings=not keep_strings)
        seen_here: set[tuple[int, str]] = set()
        for pattern in rule.regexes:
            for m in pattern.finditer(haystack):
                offset = m.start()
                line_no = _lineno(index, offset)
                matched = m.group(0).strip()
                key = (line_no, matched)
                if key in seen_here or not matched:
                    continue
                seen_here.add(key)
                col = offset - index[line_no - 1] + 1
                text, context = _locate(lines, line_no)
                findings.append(Finding.from_rule(rule, rel, line_no, col, matched, text, context))
    return findings


def _lineno(index: list[int], offset: int) -> int:
    lo, hi = 0, len(index) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if index[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def scan(
    root: str | Path,
    rules: RuleSet | None = None,
    *,
    min_severity: str = "info",
    include_verification: bool = True,
) -> ScanResult:
    """Scan a source tree.

    ``min_severity`` drops findings below the given severity. ``include_verification=False``
    drops ``needs_verification`` rules, for teams that only want claims the documents settle.
    """
    root = Path(root).resolve()
    rs = rules or get_rules()
    if not root.exists():
        raise FileNotFoundError(f"no such directory: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"not a directory: {root}")

    floor = _SEVERITY_RANK.get(min_severity, 4)
    result = ScanResult(root=root)
    for path in iter_candidate_files(root, rs):
        reason = skip_reason(path)
        if reason is not None:
            result.skipped.append((path.relative_to(root).as_posix(), reason))
            continue
        size = path.stat().st_size
        findings = scan_file(path, root, rs)
        result.files_scanned += 1
        result.bytes_scanned += size
        for f in findings:
            if _SEVERITY_RANK[f.severity] > floor:
                continue
            if f.status == "needs_verification" and not include_verification:
                continue
            result.findings.append(f)
            result.rules_matched[f.rule_id] = result.rules_matched.get(f.rule_id, 0) + 1

    result.findings.sort(
        key=lambda f: (_SEVERITY_RANK[f.severity], f.family, f.path, f.line, f.rule_id)
    )
    return result
