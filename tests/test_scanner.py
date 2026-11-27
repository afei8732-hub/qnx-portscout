"""Scanner behaviour: masking, filtering, locations, and the generated-file guard."""

from __future__ import annotations

from pathlib import Path

import pytest

from portscout import GENERATED_MARKER
from portscout.rules import get_rules
from portscout.scanner import SKIP_DIRS, mask_c, scan

RULES = get_rules()


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def ids(result) -> list[str]:
    return [f.rule_id for f in result.findings]


def test_masking_blanks_comments_and_keeps_paths() -> None:
    src = (
        "/* epoll_wait() in a comment must not count */\n"
        "int x = 1;  // neither must epoll_ctl() here\n"
        'const char *p = "/proc/self/maps";\n'
    )
    masked = mask_c(src, blank_strings=True)
    assert "epoll_wait" not in masked
    assert "epoll_ctl" not in masked
    assert "/proc/self/maps" not in masked  # strings blanked ...
    assert masked.count("\n") == src.count("\n")  # ... but offsets/lines survive

    keep = mask_c(src, blank_strings=False)
    assert "/proc/self/maps" in keep
    assert "epoll_wait" not in keep


def test_comment_only_mention_is_not_a_finding(tmp_path: Path) -> None:
    write(tmp_path, "a.c", "/* we used to call epoll_wait() here */\nint main(void){return 0;}\n")
    assert scan(tmp_path, RULES).findings == []


def test_real_call_is_reported_with_line_and_column(tmp_path: Path) -> None:
    write(tmp_path, "loop.c", "#include <sys/epoll.h>\n\nint fd = epoll_create1(0);\n")
    result = scan(tmp_path, RULES)
    hits = [f for f in result.findings if f.rule_id in {"PS001", "PS002"}]
    assert hits, "expected the epoll rules to fire"
    epoll_create = [f for f in hits if f.matched == "epoll_create1"]
    assert epoll_create, [f.matched for f in hits]
    f = epoll_create[0]
    assert (f.line, f.column) == (3, 10)
    assert f.path == "loop.c"
    assert "epoll_create1" in f.text
    assert f.qnx_doc.startswith("https://www.qnx.com/developers/docs/8.0/")


def test_string_literal_is_not_a_symbol_call(tmp_path: Path) -> None:
    write(tmp_path, "log.c", 'void f(void) { fprintf(stderr, "epoll_ctl failed\\n"); }\n')
    assert [f.rule_id for f in scan(tmp_path, RULES).findings] == []


def test_procfs_path_matches_inside_a_string(tmp_path: Path) -> None:
    write(tmp_path, "rss.c", 'FILE *f = fopen("/proc/self/statm", "r");\n')
    assert "PS016" in ids(scan(tmp_path, RULES))


def test_skip_dirs_are_not_walked(tmp_path: Path) -> None:
    write(tmp_path, "src/ok.c", "int main(void){return 0;}\n")
    write(tmp_path, "build/generated.c", "int fd = epoll_create1(0);\n")
    write(tmp_path, ".git/hook.c", "int fd = epoll_create1(0);\n")
    result = scan(tmp_path, RULES)
    assert result.findings == []
    assert result.files_scanned == 1
    assert "build" in SKIP_DIRS


def test_generated_marker_is_skipped(tmp_path: Path) -> None:
    write(
        tmp_path,
        "qnx/probe/probe.c",
        f"/*\n * {GENERATED_MARKER} 1.0.0 — regenerate\n */\nint fd = epoll_create1(0);\n",
    )
    assert scan(tmp_path, RULES).findings == []


def test_binary_and_oversized_files_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "blob.c").write_bytes(b"\x7fELF\x00\x00epoll_create1\x00")
    big = tmp_path / "big.c"
    big.write_text("/* x */\n" * 600_000 + "int fd = epoll_create1(0);\n")
    result = scan(tmp_path, RULES)
    assert result.findings == []
    assert {p for p, _ in result.skipped} == {"blob.c", "big.c"}


def test_min_severity_and_verification_filters(tmp_path: Path) -> None:
    write(
        tmp_path,
        "both.c",
        "int fd = epoll_create1(0);\n"  # critical, PS001
        'FILE *f = fopen("/proc/self/statm", "r");\n',
    )  # needs_verification, PS016
    all_hits = scan(tmp_path, RULES)
    assert {"PS001", "PS016"} <= set(ids(all_hits))

    strict = scan(tmp_path, RULES, min_severity="high")
    assert set(ids(strict)) == {"PS001"}

    settled = scan(tmp_path, RULES, include_verification=False)
    assert "PS016" not in ids(settled)
    assert all(f.status != "needs_verification" for f in settled.findings)


def test_results_are_sorted_worst_first(tmp_path: Path) -> None:
    write(tmp_path, "mix.c", "int fd = epoll_create1(0);\nint flags = 0;\npthread_yield();\n")
    order = [f.severity for f in scan(tmp_path, RULES).findings]
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    assert order == sorted(order, key=lambda s: rank[s])


def test_by_family_groups_the_same_problem_once(tmp_path: Path) -> None:
    write(
        tmp_path,
        "loop.c",
        "#include <sys/epoll.h>\nint epfd = epoll_create1(0);\nepoll_wait(epfd, evs, 8, -1);\n",
    )
    result = scan(tmp_path, RULES)
    families = result.by_family
    assert {f.rule_id for f in families["epoll"]} == {"PS001", "PS002"}
    assert len(result.by_rule["PS001"]) >= 2  # one row per call site, one family decision


@pytest.mark.parametrize("suffix", [".c", ".cpp", ".h", ".hpp", ".cc"])
def test_c_family_suffixes_are_scanned(tmp_path: Path, suffix: str) -> None:
    write(tmp_path, f"x{suffix}", "int fd = epoll_create1(0);\n")
    assert "PS001" in ids(scan(tmp_path, RULES))


def test_build_files_are_scanned_for_flags(tmp_path: Path) -> None:
    write(tmp_path, "Makefile", "CFLAGS = -O2 -march=native\nLDLIBS = -lrt -ldl\n")
    found = set(ids(scan(tmp_path, RULES)))
    assert {"PS027", "PS028"} <= found
