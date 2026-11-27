"""Scoring: family de-duplication, the readiness curve, verdicts, effort."""

from __future__ import annotations

from pathlib import Path

import pytest

from portscout.rules import EFFORT_HOURS_PER_POINT, get_rules
from portscout.scanner import scan
from portscout.scoring import HALF_SATURATION, score

RULES = get_rules()


def readiness_for(penalty: float) -> int:
    return round(100 / (1 + penalty / HALF_SATURATION))


def scan_text(tmp_path: Path, text: str):
    (tmp_path / "x.c").write_text(text)
    return scan(tmp_path, RULES)


def test_empty_tree_is_ready(tmp_path: Path) -> None:
    (tmp_path / "x.c").write_text("int main(void) { return 0; }\n")
    s = score(scan(tmp_path, RULES))
    assert (s.readiness, s.penalty, s.verdict) == (100, 0, "ready")
    assert s.families == []
    assert s.hours == (0.0, 0.0)
    assert "ready" in s.headline.lower() or "readiness 100" in s.headline


def test_readiness_curve_documented_values() -> None:
    # The values quoted in scoring.py's docstring and in the README.
    assert readiness_for(0) == 100
    assert readiness_for(25) == 62  # one critical family
    assert readiness_for(49) == 45  # epoll + affinity + sendfile
    assert readiness_for(230) == 15  # the whole database


def test_one_family_counts_once_regardless_of_call_sites(tmp_path: Path) -> None:
    one = scan_text(tmp_path, "int f = epoll_create1(0);\n")
    many = tmp_path / "many"
    many.mkdir()
    (many / "x.c").write_text(
        "#include <sys/epoll.h>\n"
        "int f = epoll_create1(0);\n"
        "epoll_wait(f, evs, 8, -1);\n"
        "epoll_ctl(f, EPOLL_CTL_ADD, 0, &ev);\n"
        "epoll_del:\n"
        "epoll_wait(f, evs, 8, 100);\n"
    )
    a, b = score(one), score(scan(many, RULES))
    assert len(a.families) == 1 and len(b.families) == 1
    assert a.families[0].family == b.families[0].family == "epoll"
    assert a.penalty == b.penalty  # same problem, same cost
    assert a.readiness == b.readiness
    assert b.families[0].finding_count > a.families[0].finding_count


def test_family_uses_its_worst_rule(tmp_path: Path) -> None:
    # PS002 (<sys/epoll.h>) and PS001 (epoll_* calls) share the family; both are critical here,
    # but the family weight must be a single weight, not the sum.
    s = score(scan_text(tmp_path, "#include <sys/epoll.h>\nint f = epoll_create1(0);\n"))
    fam = s.families[0]
    assert fam.weight == 25
    assert fam.penalty if hasattr(fam, "penalty") else s.penalty == 25


def test_needs_verification_weighs_nothing(tmp_path: Path) -> None:
    s = score(scan_text(tmp_path, 'FILE *f = fopen("/proc/self/statm", "r");\n'))
    assert (s.penalty, s.readiness) == (0, 100)
    assert s.verdict == "unverified"
    assert s.unverified_families == 1
    assert s.families[0].weight == 0
    assert s.families[0].verified is False
    assert "documented silence" in s.headline


def test_verdict_thresholds(tmp_path: Path) -> None:
    cases = {
        "critical": "int f = epoll_create1(0);\n",
        "high": "void f(void) { cpu_set_t s; CPU_SET(0, &s); }\n",
        "medium": 'void f(void) { prctl(PR_SET_NAME, "x"); }\n',
    }
    for expected, text in cases.items():
        s = score(scan_text(tmp_path, text))
        assert s.families[0].severity == expected, (expected, s.families[0])
    assert score(scan_text(tmp_path, "int f = epoll_create1(0);\n")).verdict == "blocked"


def test_verdict_ladder_is_monotone(tmp_path: Path) -> None:
    ladder = []
    for text in (
        "int f = epoll_create1(0);\n",  # critical
        'void f(void) { memfd_create("x", 0); }\n',  # medium
        "void f(void) { pthread_yield(); }\n",
    ):  # low
        ladder.append(score(scan_text(tmp_path, text)))
    assert ladder[0].readiness < ladder[1].readiness < ladder[2].readiness <= 100
    assert ladder[0].penalty > ladder[1].penalty > ladder[2].penalty


def test_effort_is_a_range_derived_from_rule_points(tmp_path: Path) -> None:
    s = score(scan_text(tmp_path, "int f = epoll_create1(0);\n"))
    fam = s.families[0]
    lo, hi = fam.hours
    assert lo < hi
    assert fam.effort * EFFORT_HOURS_PER_POINT == pytest.approx((lo + hi) / 2, abs=1.0)
    assert s.hours[0] == pytest.approx(sum(f.hours[0] for f in s.families))
    assert s.hours[1] == pytest.approx(sum(f.hours[1] for f in s.families))


def test_severity_counts_and_ordering(tmp_path: Path) -> None:
    s = score(
        scan_text(
            tmp_path,
            "int f = epoll_create1(0);\n"  # critical
            'void g(void) { memfd_create("x", 0); }\n'  # medium
            "void h(void) { pthread_yield(); }\n",  # low
        )
    )
    assert s.severity_counts["critical"] >= 1
    assert set(s.severity_counts) == {"critical", "high", "medium", "low", "info"}
    weights = [f.weight for f in s.families]
    assert weights == sorted(weights, reverse=True)
    assert s.penalty == sum(weights)


def test_to_dict_is_json_shaped(tmp_path: Path) -> None:
    d = score(scan_text(tmp_path, "int f = epoll_create1(0);\n")).to_dict()
    assert set(d) == {
        "readiness",
        "penalty",
        "verdict",
        "headline",
        "severity_counts",
        "families",
        "effort_hours_range",
        "unverified_families",
    }
    fam = d["families"][0]
    assert fam["family"] == "epoll"
    assert fam["rules"] == ["PS001"] or set(fam["rules"]) == {"PS001", "PS002"}
