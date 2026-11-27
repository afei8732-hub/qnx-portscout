"""The rule database is the product: every entry is an auditable claim about QNX 8.0."""

from __future__ import annotations

import re

import pytest

from portscout import RULES_SCHEMA_VERSION
from portscout.rules import (
    BUILD_FILES,
    EVIDENCE_KINDS,
    SEVERITY_ORDER,
    SOURCE_SUFFIXES,
    get_rules,
    load_inventory,
)

RULES = get_rules()
INVENTORY = load_inventory()
DOC_PREFIX = "https://www.qnx.com/developers/docs/8.0/"
DOC_URL = re.compile(
    r"^https://www\.qnx\.com/developers/docs/8\.0/com\.qnx\.doc\.[a-z0-9_.-]+/topic/.+\.html$"
)


def test_schema_version() -> None:
    assert RULES_SCHEMA_VERSION == 1


def test_ids_are_unique_and_ordered() -> None:
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"PS\d{3}", i) for i in ids)
    assert ids == sorted(ids)


def test_every_rule_is_fully_populated() -> None:
    for r in RULES:
        assert not r.title.startswith(r.id), r.id  # the title describes the hazard, not "PS001 ..."
        assert r.category and r.family
        assert r.severity in SEVERITY_ORDER
        assert 1 <= r.effort <= 5
        assert DOC_URL.match(r.qnx_doc), r.qnx_doc
        assert r.details and len(r.details) > 40, r.id
        assert r.replacement.summary, r.id
        # Every rule shows a replacement, except a presence rule that needs no code change.
        assert r.replacement.snippet.strip() or r.status == "present", r.id


def test_evidence_kinds_are_known() -> None:
    assert {r.verified_by for r in RULES} <= EVIDENCE_KINDS


def test_evidence_matches_status() -> None:
    for r in RULES:
        if r.verified_by == "needs_verification":
            assert r.status == "needs_verification", r.id
            assert r.weight == 0, r.id
        else:
            assert r.status in {"absent", "different", "present"}, r.id


def test_quoted_rules_actually_quote_the_doc() -> None:
    for r in RULES:
        if r.verified_by == "doc_quote":
            assert len(r.doc_quote) > 30, r.id
            assert r.qnx_doc


def test_absent_and_present_claims_are_backed_by_the_inventory() -> None:
    for r in RULES:
        for name in r.absent:
            assert name not in INVENTORY, f"{r.id} claims {name} absent, but it is documented"
        for name in r.present:
            assert name in INVENTORY, f"{r.id} claims {name} present, but it is undocumented"
        assert not (set(r.absent) & set(r.present)), r.id


def test_audit_passes_for_every_rule() -> None:
    rows = RULES.audit(INVENTORY)
    bad = [row for row in rows if not row["ok"]]
    assert bad == [], bad


def test_inventory_shape() -> None:
    # load_inventory() flattens the harvested JSON into name -> doc set, C Library Reference
    # first, so a name documented anywhere in the QNX 8.0 docs is "documented".
    assert len(INVENTORY) > 2000
    assert INVENTORY["ionotify"] == "topic/i/ionotify.html"
    assert INVENTORY["ThreadCtl"].startswith("docset:")
    assert "epoll_create1" not in INVENTORY and "epoll_wait" not in INVENTORY


def test_needs_verification_set_is_deliberate() -> None:
    ids = {r.id for r in RULES if r.status == "needs_verification"}
    assert ids == {"PS012", "PS013", "PS016", "PS017", "PS033", "PS037", "PS038", "PS039", "PS043"}


def test_presence_rules_exist_to_kill_false_positives() -> None:
    present = {r.id: r for r in RULES if r.status == "present"}
    assert {"PS007", "PS032", "PS034"} <= set(present)
    # A presence rule costs only the link line it needs; a no-op presence rule costs nothing.
    assert present["PS007"].severity == present["PS034"].severity == "low"
    assert present["PS032"].severity == "info"
    assert all(r.weight <= 3 for r in present.values())


def test_families_group_rules_not_call_sites() -> None:
    families: dict[str, list[str]] = {}
    for r in RULES:
        families.setdefault(r.family, []).append(r.id)
    epoll = families["epoll"]
    assert {"PS001", "PS002"} <= set(epoll)
    # A family must not straddle two unrelated problems.
    for family, ids in families.items():
        severities = {r.severity for r in RULES if r.family == family}
        assert len(severities) <= 2, (family, ids)


def test_doc_links_point_at_the_right_book() -> None:
    for r in RULES:
        assert r.qnx_doc.startswith(DOC_PREFIX)
        if r.replacement.doc:
            assert r.replacement.doc.startswith(DOC_PREFIX), r.id


def test_match_kinds_and_globs() -> None:
    for r in RULES:
        assert r.match.kind in {"symbol", "header", "path", "macro_guard", "build_flag", "regex"}
        if r.match.kind == "build_flag":
            assert r.applies_to("Makefile") or r.applies_to("CMakeLists.txt")
        assert r.regexes, r.id


def test_applies_to_respects_file_families() -> None:
    epoll = next(r for r in RULES if r.id == "PS001")
    assert epoll.applies_to("x.c") and epoll.applies_to("x.cpp") and epoll.applies_to("x.h")
    assert not epoll.applies_to("README.md")

    flags = next(r for r in RULES if r.id == "PS028")
    assert flags.applies_to("Makefile") and flags.applies_to("configure.ac")
    assert flags.applies_to("CMakeLists.txt")
    assert not flags.applies_to("x.c")


def test_suffix_and_build_file_sets() -> None:
    assert {".c", ".cc", ".cpp", ".h", ".hpp"} <= set(SOURCE_SUFFIXES)
    assert {"Makefile", "CMakeLists.txt", "configure.ac"} <= set(BUILD_FILES)


def test_to_dict_roundtrip() -> None:
    d = RULES[0].to_dict()
    assert d["id"] == RULES[0].id
    assert set(d) >= {
        "id",
        "title",
        "category",
        "family",
        "severity",
        "effort",
        "status",
        "verified_by",
        "qnx_doc",
        "match",
        "replacement",
    }


def test_ruleset_lookup() -> None:
    assert RULES["PS001"].family == "epoll"
    assert len(list(RULES)) == len(RULES)
    with pytest.raises(KeyError):
        RULES["PS999"]
