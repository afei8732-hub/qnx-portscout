"""Reporters: text, JSON, SARIF 2.1.0, and the self-contained HTML page."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from portscout import REPORT_SCHEMA_VERSION, __version__
from portscout.report import FORMATS, json_report, meta, render, sarif_report, text_report
from portscout.rules import get_rules
from portscout.scanner import scan
from portscout.scoring import score

RULES = get_rules()

SRC = """\
#include <sys/epoll.h>
#include <pthread.h>

int main(void)
{
    int epfd = epoll_create1(0);
    pthread_yield();
    return epfd < 0;
}
"""


@pytest.fixture()
def scored(tmp_path: Path):
    (tmp_path / "loop.c").write_text(SRC)
    result = scan(tmp_path, RULES)
    return result, score(result)


def test_formats_are_the_advertised_four() -> None:
    assert FORMATS == ("text", "json", "sarif", "html")


def test_text_report_names_the_hazards_and_the_doc(scored) -> None:
    result, s = scored
    out = text_report(result, s, RULES)
    assert "QNX SDP 8.0" in out
    assert "PS001" in out and "PS041" in out
    assert "epoll_create1" in out
    assert "https://www.qnx.com/developers/docs/8.0/" in out
    assert re.search(rf"readiness\s+{s.readiness}/100", out)
    assert "not affiliated" in out.lower()
    # No ANSI escapes: the text report must survive a pipe into a file.
    assert "\x1b[" not in out


def test_text_report_shows_doc_quotes_only_when_asked(scored) -> None:
    result, s = scored
    assert "documented quote" not in text_report(result, s, RULES).lower()
    with_quotes = text_report(result, s, RULES, show_verification=True)
    assert "PS002" in with_quotes


def test_json_report_schema_and_roundtrip(scored) -> None:
    result, s = scored
    doc = json.loads(json_report(result, s, RULES))
    assert doc["schema"] == f"portscout/scan/{REPORT_SCHEMA_VERSION}"
    assert doc["meta"]["tool"] == "portscout"
    assert doc["meta"]["version"] == __version__
    assert doc["meta"]["findings"] == len(result.findings)
    assert doc["score"]["readiness"] == s.readiness
    assert doc["rules"]["total"] == len(RULES)
    assert doc["findings"], "findings must be present"

    f = doc["findings"][0]
    assert set(f) >= {"rule", "severity", "status", "location", "matched", "replacement"}
    assert f["location"]["path"] == "loop.c"
    assert isinstance(f["location"]["line"], int)
    assert f["qnx_doc"].startswith("https://www.qnx.com/developers/docs/8.0/")
    # JSON must be strict: no NaN/Infinity leaking out of the score maths.
    json.loads(json.dumps(doc, allow_nan=False))


def test_json_meta_counts_skipped_files(tmp_path: Path) -> None:
    (tmp_path / "ok.c").write_text("int main(void){return 0;}\n")
    (tmp_path / "blob.c").write_bytes(b"\x00\x01\x02")
    result = scan(tmp_path, RULES)
    doc = json.loads(json_report(result, score(result), RULES))["meta"]
    assert doc["files_skipped"] == 1
    assert doc["skipped"][0]["reason"].startswith("binary")


def test_sarif_is_valid_2_1_0(scored) -> None:
    result, s = scored
    doc = json.loads(sarif_report(result, s, RULES))
    assert doc["version"] == "2.1.0"
    assert doc["$schema"].endswith("sarif-schema-2.1.0.json")
    run = doc["runs"][0]
    assert run["tool"]["driver"]["name"] == "PortScout"
    assert run["tool"]["driver"]["version"] == __version__
    driver = run["tool"]["driver"]
    rule_ids = {r["id"] for r in driver["rules"]}
    assert {"PS001", "PS041"} <= rule_ids
    for rule in driver["rules"]:
        assert rule["helpUri"].startswith("https://www.qnx.com/developers/docs/8.0/")
        assert rule["shortDescription"]["text"]
        assert rule["defaultConfiguration"]["level"] in {"error", "warning", "note"}

    assert run["results"], "expected results"
    for res in run["results"]:
        assert res["ruleId"] in rule_ids
        assert res["level"] in {"error", "warning", "note"}
        loc = res["locations"][0]["physicalLocation"]
        assert loc["artifactLocation"]["uri"] == "loop.c"
        assert loc["region"]["startLine"] >= 1
        assert loc["region"]["startColumn"] >= 1
    # SARIF requires the properties bag to hold only primitives/simple objects.
    json.loads(json.dumps(doc, allow_nan=False))


def test_sarif_suppresses_needs_verification(tmp_path: Path) -> None:
    (tmp_path / "rss.c").write_text('FILE *f = fopen("/proc/self/statm", "r");\n')
    result = scan(tmp_path, RULES)
    doc = json.loads(sarif_report(result, score(result), RULES))
    results = doc["runs"][0]["results"]
    assert results
    assert results[0]["ruleId"] == "PS016"
    assert results[0]["suppressions"][0]["kind"] == "external"
    assert results[0]["suppressions"][0]["justification"]


def test_html_is_self_contained(scored) -> None:
    result, s = scored
    html = render("html", result, s, RULES)
    assert html.startswith("<!DOCTYPE html>")
    assert "<style>" in html and "</style>" in html
    head = html.split("</head>")[0]
    assert "<link" not in head and "<script src" not in head
    assert "http://" not in html.replace("http://www.w3.org", "")  # no fetched assets
    assert "prefers-color-scheme" in html
    assert "@media print" in html
    assert "PS001" in html
    # Inline JSON payload for tooling.
    assert '"schema": "portscout/scan/1"' in html or '"schema":"portscout/scan/1"' in html


def test_html_escapes_source_text(tmp_path: Path) -> None:
    (tmp_path / "x.c").write_text("int f = epoll_create1(0); /* <script>alert(1)</script> */\n")
    result = scan(tmp_path, RULES)
    html = render("html", result, score(result), RULES)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html or "\\u003cscript" in html


def test_meta_reports_duration_and_platform(scored) -> None:
    result, _ = scored
    m = meta(result, RULES, duration_s=0.25)
    assert m["duration_s"] == 0.25
    assert m["files_scanned"] == 1
    assert m["rules_in_database"] == len(RULES)
    assert m["target"].endswith(result.root.name)


def test_render_dispatches_all_formats(scored) -> None:
    result, s = scored
    for fmt in FORMATS:
        out = render(fmt, result, s, RULES)
        assert out.strip()
    with pytest.raises(ValueError):
        render("pdf", result, s, RULES)
