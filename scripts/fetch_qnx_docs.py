#!/usr/bin/env python3
"""Build the QNX 8.0 C library symbol inventory used to verify PortScout's rules.

The QNX SDP 8.0 C Library Reference renders a per-letter table of contents
(``lib-a.html`` … ``lib-z.html``). Every documented API appears as a link whose title
carries ``<span class="keyword apiname">``. Harvesting the 26 letter pages therefore
yields the authoritative list of what QNX 8.0 libc documents — which is what lets
PortScout *prove* that a symbol such as ``epoll_create`` is absent instead of
guessing.

Output (default ``src/portscout/data/qnx8_apinames.json``)::

    {
      "doc_set": "QNX SDP 8.0 C Library Reference",
      "source_index": "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/lib-{a..z}.html",
      "fetched": "2026-11-28",
      "count": 1491,
      "symbols": {"ionotify": "topic/i/ionotify.html", ...}
    }

Usage::

    python3 scripts/fetch_qnx_docs.py                      # rebuild the snapshot
    python3 scripts/fetch_qnx_docs.py --check              # exit 1 if the snapshot is stale
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime
from html import unescape as html_unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "src" / "portscout" / "data" / "qnx8_apinames.json"

DOC_ROOT = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic"
INDEX_PATTERN = DOC_ROOT + "/lib-{letter}.html"
LETTERS = "abcdefghijklmnopqrstuvwxyz"

#: Some QNX 8.0 APIs are documented in another book and only *linked* from the C Library
#: Reference index — the letter pages list some of them, but the book itself is the authority.
#: The io-sock Socket API chapter, for example, is the only place that mentions accept4().
SECONDARY_INDEXES = {
    "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.io_sock/topic/socket_api.html": "neutrino.io_sock",
}

#: ``<a href=".../topic/i/ionotify.html" ...><span class="keyword apiname">ionotify()</span>``
#: The index mixes two layouts: most entries link straight at their reference page,
#: while others are plain rows that point at a *different* book (the io-sock networking
#: guide owns ``socket()``, ``accept()``, ``setsockopt()`` …). Both must be harvested,
#: otherwise "absent on QNX 8.0" would be claimed for APIs that QNX documents elsewhere.
ENTRY_RE = re.compile(r'href="(\.\./\.\./com\.qnx\.doc\.[a-z0-9_.]+/topic/[^"]+\.html)"')
APINAME_RE = re.compile(r'apiname">([A-Za-z_][A-Za-z0-9_]*)\(\)</span>')
BOOK_RE = re.compile(r"com\.qnx\.doc\.([a-z0-9_.]+)/topic/(.+)$")


def fetch(url: str, timeout: float = 30.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "portscout-fetch/1.0 (+https://github.com/afei8732-hub/qnx-portscout)",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed qnx.com host
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def harvest(index_html_by_letter: Iterable[str]) -> dict[str, dict[str, str]]:
    """Extract API names from the letter index pages.

    Returns ``{"symbols": {name: "topic/...html"}, "external": {name: "book"}}``.
    ``symbols`` are APIs whose own reference page lives in the C Library Reference;
    ``external`` are APIs the index lists but documents in another book.
    """
    symbols: dict[str, str] = {}
    external: dict[str, str] = {}
    for html in index_html_by_letter:
        anchors = [(m.start(), m.group(1)) for m in ENTRY_RE.finditer(html)]
        cursor = 0
        href = ""
        for m in APINAME_RE.finditer(html):
            while cursor < len(anchors) and anchors[cursor][0] < m.start():
                href = anchors[cursor][1]
                cursor += 1
            book_match = BOOK_RE.search(href)
            if not book_match:
                continue
            book, path = book_match.group(1), book_match.group(2)
            if book.endswith("neutrino.lib_ref"):
                symbols.setdefault(m.group(1), f"topic/{path}")
            else:
                external.setdefault(m.group(1), book)
    return {"symbols": dict(sorted(symbols.items())), "external": dict(sorted(external.items()))}


def harvest_book_page(html: str) -> set[str]:
    """Names a secondary book page lists as ``name()`` inside its topic body.

    The io-sock Socket API chapter enumerates the FreeBSD-derived calls it provides
    ("accept() accept4() bind() …"), with no per-symbol anchor: the chapter *is* the
    reference. Harvesting the ``name()`` tokens is the only machine-readable form.
    """
    m = re.search(r'id="wh_topic_body"(.*?)</body>', html, re.S)
    body = m.group(1) if m else html
    body = re.sub(r"<script.*?</script>", " ", body, flags=re.S)
    text = html_unescape(re.sub(r"<[^>]+>", " ", body))
    return {n for n in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\(\)", text)}


def build(timeout: float = 30.0) -> dict[str, object]:
    pages = []
    for letter in LETTERS:
        url = INDEX_PATTERN.format(letter=letter)
        pages.append(fetch(url, timeout=timeout))
    harvested = harvest(pages)
    for url, book in SECONDARY_INDEXES.items():
        for name in harvest_book_page(fetch(url, timeout=timeout)):
            harvested["external"].setdefault(name, book)
    harvested["external"] = dict(sorted(harvested["external"].items()))
    if len(harvested["symbols"]) < 1000:  # sanity gate: the real doc set has ~1.5k entries
        raise SystemExit(f"harvest looks broken: only {len(harvested['symbols'])} symbols found")
    return {
        "doc_set": "QNX SDP 8.0 C Library Reference",
        "source_index": INDEX_PATTERN,
        "fetched": datetime.now(UTC).strftime("%Y-%m-%d"),
        "count": len(harvested["symbols"]) + len(harvested["external"]),
        "lib_ref_count": len(harvested["symbols"]),
        "symbols": harvested["symbols"],
        "external": harvested["external"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="compare a fresh harvest to the snapshot")
    ap.add_argument("--timeout", type=float, default=30.0)
    args = ap.parse_args(argv)

    try:
        data = build(timeout=args.timeout)
    except urllib.error.URLError as exc:  # pragma: no cover - network failure path
        print(f"fetch failed: {exc}", file=sys.stderr)
        print("offline? the committed snapshot is still usable for scanning.", file=sys.stderr)
        return 2

    if args.check:
        if not args.out.exists():
            print(f"missing snapshot: {args.out}", file=sys.stderr)
            return 1
        old = json.loads(args.out.read_text())
        old_names = set(old["symbols"]) | set(old.get("external", {}))
        new_names = set(data["symbols"]) | set(data["external"])
        added, removed = new_names - old_names, old_names - new_names
        print(f"snapshot {len(old_names)} names, live {len(new_names)} names")
        if added or removed:
            print(f"added: {sorted(added)[:20]}")
            print(f"removed: {sorted(removed)[:20]}")
            return 1
        print("snapshot is up to date")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1) + "\n")
    print(
        f"wrote {args.out}: {data['lib_ref_count']} C Library Reference entries + "
        f"{len(data['external'])} APIs documented in other books "
        f"(total {data['count']}, fetched {data['fetched']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
