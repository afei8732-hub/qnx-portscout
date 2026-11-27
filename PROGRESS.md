# PROGRESS

Running log of milestones, evidence, and verification commands. Newest milestone at the bottom of
its own section. Every number here is reproducible with the command next to it.

## Current state (2026-11-27)

| what | number | check |
| --- | --- | --- |
| rules | 43 (PS001–PS043), 41 families | `portscout rules \| tail -1` |
| evidence mix | `lib_ref_inventory` 24, `doc_quote` 6, `docs_survey` 4, `needs_verification` 9 | `portscout rules --audit --json` |
| audit | 43/43 pass | `python3 scripts/verify_rules.py` |
| documented API names | 2 122 (1 880 C Library Reference + 242 other books) | `python3 -c "import json;print(json.load(open('src/portscout/data/qnx8_apinames.json'))['count'])"` |
| tests | 100 | `python3 -m pytest` |
| lint | ruff check + format clean | `make lint` |
| demo tree | 19/100 BLOCKED, 26/43 rules, 24 families, ≈59.8–96.2 h | `portscout scan examples/linux-agent` |

---

## M1 — Documentation evidence, package scaffold, public repo

**Status:** done

**Deliverables**
- `RULES_NOTES.md` — the QNX 8.0 documentation evidence: how the inventory is harvested, what it
  proves (presence *and* absence), and the false-positive traps found.
- Package scaffold: `pyproject.toml` (src layout, console script `portscout`), `src/portscout/`,
  `Makefile`, `.gitignore`, `LICENSE` (Apache-2.0, detected by GitHub).
- Public repo `afei8732-hub/qnx-portscout` created and pushed.

**Evidence**
- 26 letter index pages fetched, all HTTP 200; archive under `.cache/qnx-docs/`.
- Inventory harvest v1: 1 880 names from `lib-a.html` … `lib-z.html`.
- Absence spot checks: `epoll_*`, `eventfd`, `signalfd`, `timerfd_create`, `prctl`, `sendfile`,
  `sched_setaffinity`, `qsort_r`, `getrandom`, `memfd_create`, `statx`, `dup3`, `splice`.

## M2 — Rule database as auditable claims

**Status:** done (43 rules)

- `src/portscout/data/rules.yaml`: id, category, family, status
  (`absent` 23 / `different` 8 / `present` 3 / `needs_verification` 9), severity, effort, doc URL,
  optional verbatim `doc_quote`, replacement (summary + snippet + doc), verify lists, tags.
- Categories: event-notification 8, threads-process 11, filesystem-io 12, headers-macros 7,
  build-system 5.
- Every rule carries exactly one of four evidence kinds (`lib_ref_inventory`, `doc_quote`,
  `docs_survey`, `needs_verification`); `rules.py::audit()` enforces the pairing (e.g. a
  `doc_quote` rule without a quote is a failure, not a warning).
- `scripts/verify_rules.py`: inventory + quote + URL checks, exits 1 on any failure.

## M3 — Second harvest pass: the docs you do not find by guessing

**Status:** done

The first pass was not enough, and the failure changed the design:

- `accept4()` is documented in the **io-sock** guide's Socket API chapter, not in the C Library
  Reference index. A checker built on the index alone would have told every socket server to rewrite
  its accept loop.
- Fix: `fetch_qnx_docs.py` grew `SECONDARY_INDEXES` + `harvest_book_page()`, merging names from
  other QNX 8.0 books as `external` (242 today). Inventory: 1 880 + 242 = **2 122**.
- Consequence for rules: an `absent` claim must be absent from *both* maps; the audit enforces it.
- Book URLs are literal (`com.qnx.doc.neutrino.io_sock`); `io-sock`, `io.sock`, `hpn_stack` are 404.

Three of my own rules were wrong before this gate and are now presence rules: `PS007` (inotify via
`-lfsnotify` + `fsevmgr`), `PS034` (`accept4` via `-lsocket`), `PS032` (`stat64` unnecessary).

## M4 — Scanner, scoring, reports, generator, CLI

**Status:** done

- **Scanner** — comment masking (and string masking for symbol rules, strings kept for path rules),
  `SKIP_DIRS`, 4 MiB cap, binary sniff, 2 lines of context, and a `skip_reason()` so every skipped
  file is named in the report.
- **Scoring** — family-level penalty, `readiness = 100/(1+penalty/40)`, effort range, and five
  verdicts including `unverified` (driven by verified weight only).
- **Reports** — text, JSON (`schema: portscout/scan/1`), SARIF 2.1.0 (with `helpUri` + replacement
  snippet as `help.text`, `needs_verification` findings suppressed with a reason), and a
  self-contained HTML file (inline CSS/JS-free payload, light + dark, print stylesheet).
- **Generator** — `common.mk`, `qnx-toolchain.cmake`, `configure-qnx.sh`, `porting-notes.md`,
  `build/README.md`; `--with-probe` adds `qnx/probe/{probe.sh,probe.c}`. Never edits project build
  files; `--force` to overwrite; every artefact stamps `GENERATED_MARKER` + the trademark disclaimer.
- **CLI** — `scan | rules | generate`, exit codes 0/1/2, stderr progress, `BrokenPipeError` → 0.
- **Tests** — 100: rules/evidence, masking, scoring curve, all reporters, generator idempotency,
  CLI exit codes, probe syntax with stub QNX headers, `qnx-verify.sh` no-SDP branch, and the
  offline branch of the evidence gate (it must say what it could not check).
- **CI** — `.github/workflows/ci.yml`: lint, tests, `portscout rules --audit` +
  `verify_rules.py --no-network`, a demo SARIF upload, a wheel-content assertion, and a relative-link
  check on the repository's own markdown.

## M5 — Demo corpus and submission material

**Status:** done (on-target run still open — see BLOCKERS B1)

- `examples/linux-agent/`: epoll/eventfd/timerfd/signalfd loop, worker pool with `cpu_set_t` +
  `prctl` + raw `syscall()`, file cache with `statx`/`sendfile`/`memfd_create`/`getrandom`, and
  diagnostics with `backtrace`/`ucontext`/`vfork`. Autotools + CMake files so the generator has
  something real to reason about.
- `portscout generate --with-probe` output is `sh -n` and `make -f … qnx-info` clean.
- `TUTORIAL.md` (hands-on port walkthrough), `SUBMISSION.md` (paste-ready fields),
  `VIDEO_SCRIPT.md` (shot list with real commands), `scripts/qnx-verify.sh`.

## Open work

1. **Run the probe on a real QNX 8.0 target** (B1) — everything else is host-side and green.
2. Widen coverage: resource managers (`resmgr_*` in Linux code is rare, but `inotify`-based file
   services are not), `SO_*` socket options beyond `PS043`, and TLS library assumptions.
3. Optional: `--probe-json` input to `portscout scan`, so on-target results upgrade
   `needs_verification` findings to decided ones in the report itself.
