#!/usr/bin/env python3
"""Verify every PortScout rule against the QNX SDP 8.0 documentation.

Three independent checks, all offline after one harvest:

  1. inventory   -- `verify.absent` names must NOT appear in the QNX 8.0 C Library
                    Reference index, `verify.present` names must appear.
  2. doc_quote   -- the quoted sentence must appear verbatim (whitespace-normalised) on
                    the rule's `qnx_doc` page.
  3. pages       -- every `qnx_doc`/`replacement.doc` URL must return 200.

Usage:
  python3 scripts/verify_rules.py                # all checks, refetch pages as needed
  python3 scripts/verify_rules.py --json         # machine-readable summary
  python3 scripts/verify_rules.py --only PS005   # a subset
  python3 scripts/verify_rules.py --no-network   # inventory + cached pages only

Exit status is 1 if any rule fails, so this can gate a commit.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from portscout.rules import load_inventory, load_rules  # noqa: E402

CACHE = ROOT / ".cache" / "qnx-docs"
UA = "portscout-rule-verify/1.0 (+documentation audit)"
TIMEOUT = 30


def fetch(url: str, *, use_cache: bool = True) -> str:
    """Fetch a documentation page, caching it on disk (.cache/qnx-docs/<slug>.html)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = re.sub(r"[^A-Za-z0-9]+", "_", url.split("/topic/", 1)[-1]).strip("_")[:120]
    path = CACHE / f"{key}.html"
    if use_cache and path.exists() and path.stat().st_size > 512:
        return path.read_text(errors="replace")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - fixed qnx.com host
        body = resp.read().decode("utf-8", "replace")
    path.write_text(body)
    return body


def page_text(body: str) -> str:
    """Strip a QNX docs page down to whitespace-normalised prose."""
    m = re.search(r'id="wh_topic_body"(.*?)</body>', body, re.S)
    body = m.group(1) if m else body
    body = re.sub(r"<script.*?</script>", " ", body, flags=re.S)
    body = re.sub(r"<style.*?</style>", " ", body, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def norm(s: str) -> str:
    """Normalise a quote the same way page_text normalises the page."""
    return re.sub(r"\s+", " ", s).strip()


def check_quote(quote: str, text: str) -> bool:
    """Is *quote* on the page? QNX markup inserts spaces around punctuation and tags, so a
    plain substring test on the normalised text is not enough: allow any run of non-word
    characters where the quote has punctuation/space."""
    q = norm(quote)
    if q in text:
        return True
    pattern = r"\W*".join(re.escape(w) for w in re.findall(r"\w+", q))
    return re.search(pattern, text) is not None


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument(
        "--only", action="append", default=[], metavar="ID", help="rule id (repeatable)"
    )
    ap.add_argument("--no-network", action="store_true", help="use only the cached pages")
    ap.add_argument("--quiet", action="store_true", help="only show failures")
    args = ap.parse_args()

    rules = load_rules()
    inv = load_inventory()
    subset = [r for r in rules if not args.only or r.id.upper() in {i.upper() for i in args.only}]
    if not subset:
        print(f"no rules matched --only {args.only}", file=sys.stderr)
        return 2

    results = []
    for rule in subset:
        problems: list[str] = []
        skipped: list[str] = []
        pages: dict[str, str] = {}

        # ---- 1. inventory agreement
        for name in rule.absent:
            if name in inv:
                problems.append(f"absent: QNX 8.0 DOES document {name}()")
        for name in rule.present:
            if name not in inv:
                problems.append(f"present: QNX 8.0 does not document {name}()")

        # ---- 2. quoted documentation
        if rule.verified_by == "doc_quote":
            if not rule.doc_quote:
                problems.append("doc_quote: rule quotes nothing")
            else:
                text = (
                    pages.setdefault(rule.qnx_doc, fetch(rule.qnx_doc, use_cache=True))
                    if not args.no_network
                    else None
                )
                if text is None:
                    # Offline with a cold cache is not evidence against the rule; it is absence
                    # of evidence, which the summary must state out loud.
                    skipped.append("doc_quote: page not cached (offline)")
                elif not check_quote(rule.doc_quote, page_text(text)):
                    problems.append(f"doc_quote: quote not found on {rule.qnx_doc}")

        # ---- 3. the documentation links themselves
        urls = {rule.qnx_doc}
        if rule.replacement_doc:
            urls.add(rule.replacement_doc)
        for url in urls:
            if args.no_network:
                if not (
                    CACHE
                    / f"{re.sub(r'[^A-Za-z0-9]+', '_', url.split('/topic/', 1)[-1]).strip('_')[:120]}.html"
                ).exists():
                    skipped.append(f"link: {url} not cached (offline)")
                continue
            try:
                fetch(url, use_cache=True)
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
                problems.append(f"link: {url} -> {exc}")

        results.append(
            {
                "id": rule.id,
                "title": rule.title,
                "status": rule.status,
                "verified_by": rule.verified_by,
                "ok": not problems,
                "problems": problems,
                "skipped": skipped,
            }
        )
        if not args.json and (problems or not args.quiet):
            mark = "FAIL" if problems else ("skip" if skipped else "ok  ")
            print(f"{mark} {rule.id} {rule.verified_by:<18} {rule.title[:70]}")
            for p in problems:
                print(f"     ! {p}")
            for p in skipped:
                print(f"     ~ {p}")

    failed = [r for r in results if not r["ok"]]
    if args.json:
        print(
            json.dumps(
                {"checked": len(results), "failed": len(failed), "results": results}, indent=2
            )
        )
    else:
        kinds = {}
        for r in results:
            kinds[r["verified_by"]] = kinds.get(r["verified_by"], 0) + 1
        tally = ", ".join(f"{k}={v}" for k, v in sorted(kinds.items()))
        print(f"\n{len(results) - len(failed)}/{len(results)} rules verified ({tally})")
        if failed:
            print("failed: " + ", ".join(r["id"] for r in failed))
        partial = [r for r in results if r["ok"] and r["skipped"]]
        if partial:
            print(
                f"offline: {len(partial)} rules checked against the inventory only — "
                f"{', '.join(r['id'] for r in partial)}"
            )
            print("run without --no-network before a release to re-check quotes and links")
    return 0 if not failed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
