"""Self-contained HTML report.

No external CSS, fonts or JavaScript: the file a CI job uploads is the file a reviewer opens,
on a laptop, offline, five years from now. Colour is used only for severity, and the palette
is checked for contrast in both light and dark mode (``prefers-color-scheme``).
"""

from __future__ import annotations

import html
import json
from datetime import UTC, datetime

from . import __version__
from .scanner import ScanResult
from .scoring import ScanScore, verdict_text

SEVERITY_COLOR = {
    "critical": "#b3123f",
    "high": "#c2410c",
    "medium": "#a16207",
    "low": "#0f766e",
    "info": "#475569",
}

_CSS = """
:root {
  --bg: #ffffff; --fg: #14181f; --muted: #5b6572; --line: #e3e7ee; --panel: #f7f8fa;
  --accent: #1d4ed8; --code-bg: #f3f5f9; --code-fg: #1b2430;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1319; --fg: #e6eaf0; --muted: #9aa6b5; --line: #232b36; --panel: #151b23;
    --accent: #7aa2ff; --code-bg: #11171f; --code-fg: #d6dde8;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 2.5rem max(1rem, env(safe-area-inset-left));
  background: var(--bg); color: var(--fg);
  font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  max-width: 1080px; margin-inline: auto;
}
h1 { font-size: 1.45rem; margin: 0 0 .2rem; letter-spacing: -.01em; }
h2 { font-size: 1.05rem; margin: 2.2rem 0 .7rem; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
.sub { color: var(--muted); margin: 0 0 1.6rem; font-size: .92rem; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: .86rem; }
code { background: var(--code-bg); color: var(--code-fg); padding: .08em .3em; border-radius: 4px; }
pre { background: var(--code-bg); color: var(--code-fg); padding: .8rem .9rem; border-radius: 8px;
      overflow-x: auto; border: 1px solid var(--line); margin: .5rem 0 0; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .8rem; margin: 0 0 1.2rem; }
.card { border: 1px solid var(--line); border-radius: 10px; padding: .8rem .9rem; background: var(--panel); }
.card .k { font-size: .72rem; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.card .v { font-size: 1.5rem; font-weight: 650; margin-top: .15rem; }
.card .n { font-size: .78rem; color: var(--muted); }
table { width: 100%; border-collapse: collapse; font-size: .9rem; }
th, td { text-align: left; padding: .45rem .5rem; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: .72rem; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); font-weight: 600; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.pill { display: inline-block; font-size: .72rem; font-weight: 650; letter-spacing: .04em;
        text-transform: uppercase; color: #fff; border-radius: 999px; padding: .12rem .5rem; }
.finding { border: 1px solid var(--line); border-left: 4px solid var(--line); border-radius: 10px;
           padding: .9rem 1rem; margin: 0 0 .9rem; background: var(--panel); }
.finding summary { cursor: pointer; font-weight: 600; }
.finding summary::marker { color: var(--muted); }
.finding .meta { color: var(--muted); font-size: .84rem; font-weight: 400; margin-top: .2rem; }
.finding .why { margin: .7rem 0 0; }
.sites { margin: .6rem 0 0; padding-left: 1.1rem; font-size: .88rem; }
.sites li { margin: .12rem 0; }
.quote { border-left: 3px solid var(--line); padding: .1rem 0 .1rem .7rem; color: var(--muted);
         font-style: italic; margin: .7rem 0 0; }
.warn { border: 1px solid var(--line); border-left: 4px solid #a16207; border-radius: 10px;
        padding: .8rem 1rem; background: var(--panel); font-size: .9rem; }
footer { margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid var(--line);
         color: var(--muted); font-size: .82rem; }
@media print {
  body { padding: 0; max-width: none; }
  .finding { break-inside: avoid; }
  details { display: block; }
  details > summary { list-style: none; }
  footer { border: 0; }
}
"""


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _json_for_script(obj: object) -> str:
    """Serialise to JSON that is safe inside ``<script type="application/json">``.

    ``html.escape`` would turn the quotes into entities and the payload would stop being
    JSON; the only characters that can end a script element are ``<`` and ``/</script>``, so
    those (plus ``&`` and the JS line separators) are backslash-escaped instead.
    """
    text = json.dumps(obj)
    for char, escape in (
        ("<", "\\u003c"),
        (">", "\\u003e"),
        ("&", "\\u0026"),
        ("\u2028", "\\u2028"),
        ("\u2029", "\\u2029"),
    ):
        text = text.replace(char, escape)
    return text


def _pill(severity: str) -> str:
    colour = SEVERITY_COLOR.get(severity, "#475569")
    return f'<span class="pill" style="background:{colour}">{_e(severity)}</span>'


def _hours(lo: float, hi: float) -> str:
    return f"{lo:g}–{hi:g} h"


def html_report(result: ScanResult, score: ScanScore, rules) -> str:
    generated = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    counts = score.severity_counts
    families = score.families

    cards = [
        (
            "readiness",
            f"{score.readiness}<span class='n'>/100</span>",
            f"penalty {score.penalty}, ≈{_hours(*score.hours)} of work",
        ),
        (
            "verdict",
            _e(score.verdict),
            f"{counts.get('critical', 0)} critical · {counts.get('high', 0)} high",
        ),
        ("families", str(len(families)), "distinct porting decisions"),
        ("findings", str(len(result.findings)), f"in {len(result.files_with_findings)} files"),
        ("scanned", f"{result.files_scanned}", "files"),
    ]
    cards_html = "\n".join(
        f'<div class="card"><div class="k">{_e(k)}</div><div class="v">{v}</div>'
        f'<div class="n">{_e(n)}</div></div>'
        for k, v, n in cards
    )

    rows = []
    for fam in families:
        rows.append(
            "<tr>"
            f"<td>{_pill(fam.severity)}</td>"
            f"<td><strong>{_e(fam.family)}</strong><br><span class='meta'>{_e(', '.join(fam.rule_ids))}</span></td>"
            f"<td class='num'>{fam.finding_count}</td>"
            f"<td class='num'>{fam.weight}</td>"
            f"<td class='num'>{_hours(*fam.hours)}</td>"
            f"<td>{_e(fam.worst.title)}</td>"
            "</tr>"
        )
    table = (
        (
            "<table><thead><tr><th>severity</th><th>family</th><th class='num'>sites</th>"
            "<th class='num'>weight</th><th class='num'>effort</th><th>what it means</th></tr></thead>"
            "<tbody>" + "".join(rows) + "</tbody></table>"
        )
        if rows
        else "<p>No findings.</p>"
    )

    blocks = []
    for fam in families:
        items = [f for f in result.findings if f.family == fam.family]
        w = fam.worst
        sites = "".join(
            f"<li><code>{_e(f.path)}:{f.line}:{f.column}</code> &nbsp;"
            f"<code>{_e(f.text.strip()[:160])}</code></li>"
            for f in items
        )
        snippet = (
            f"<pre>{_e(w.replacement_snippet.rstrip())}</pre>"
            if w.replacement_snippet.strip()
            else ""
        )
        quote = (
            f'<p class="quote">“{_e(w.doc_quote)}” — <a href="{_e(w.qnx_doc)}">QNX 8.0 docs</a></p>'
            if w.doc_quote and w.status != "needs_verification"
            else ""
        )
        warn = (
            '<p class="warn"><strong>Needs verification.</strong> The QNX 8.0 reference does not '
            "settle this either way, so it is reported at weight 0. Confirm on target with "
            "<code>qnx/probe</code> before acting on it.</p>"
            if w.status == "needs_verification"
            else ""
        )
        blocks.append(
            f'<details class="finding" style="border-left-color:{SEVERITY_COLOR.get(w.severity, "#475569")}" open>'
            f"<summary>{_pill(w.severity)} &nbsp;{_e(w.rule_id)} — {_e(w.title)}"
            f'<div class="meta">{len(items)} site(s) · family <code>{_e(fam.family)}</code> · '
            f"QNX status <code>{_e(w.status)}</code> ({_e(w.verified_by)})</div></summary>"
            f'<p class="why">{_e(w.details or "")}</p>'
            f"{quote}{warn}"
            f'<ul class="sites">{sites}</ul>'
            f"<p class='why'><strong>Replace with:</strong> {_e(w.replacement_summary)}</p>"
            f"{snippet}"
            f'<p class="meta">Reference: <a href="{_e(w.qnx_doc)}">{_e(w.qnx_doc)}</a></p>'
            "</details>"
        )

    unverified = sorted({f.rule_id for f in result.findings if f.status == "needs_verification"})
    unverified_html = (
        (
            '<h2>Needs verification</h2><p class="warn">Matched, but not decided by the docs: '
            + ", ".join(f"<code>{_e(r)}</code>" for r in unverified)
            + ". Run <code>qnx/probe</code> on the target to close these out.</p>"
        )
        if unverified
        else ""
    )

    payload = {
        "schema": "portscout/scan/1",
        "readiness": score.readiness,
        "verdict": score.verdict,
        "findings": [f.to_dict() for f in result.findings],
    }

    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PortScout — QNX 8.0 port-readiness for {_e(result.root.name)}</title>
<style>{_CSS}</style>
</head><body>
<h1>PortScout — QNX SDP 8.0 port-readiness</h1>
<p class="sub">
  <code>{_e(result.root)}</code> · {result.files_scanned} files ·
  {len(result.findings)} findings · generated {_e(generated)} · PortScout {_e(__version__)}
</p>
<div class="cards">{cards_html}</div>
<p>{_e(score.headline)}</p>
<p>{_e(verdict_text(score.verdict))}</p>

<h2>Porting families</h2>
{table}

<h2>Findings</h2>
{"".join(blocks) if blocks else "<p>Nothing matched the rule database.</p>"}
{unverified_html}

<h2>Method and limits</h2>
<p class="sub">
  Each rule is a claim about QNX 8.0 tied to a page of the official documentation. Rules whose
  claim is an <em>absence</em> are checked against the harvested index of the QNX 8.0 C Library
  Reference; rules the documentation does not settle are reported at weight 0 and marked
  <em>needs verification</em>. Vendored subtrees are skipped, and no static analysis can prove
  runtime behaviour: signals, priority inversion, memory locking and resource-manager semantics
  still need a human on target.
</p>
<footer>
  Generated by PortScout {_e(__version__)}. QNX, QNX OS and QNX SDP are trademarks of
  BlackBerry Limited; this report is not affiliated with or endorsed by BlackBerry/QNX.
  <script type="application/json" id="portscout-data">{_json_for_script(payload)}</script>
</footer>
</body></html>
"""
