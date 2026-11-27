# BLOCKERS

Items that cannot be completed in this environment, with the exact evidence of what was tried.
Rule: the same error twice → stop that path, record it verbatim here, continue elsewhere.

Nothing below blocks the repository: the tool, its 43 rules, its 96 tests and its generated build
files all work on this host. What is open is *runtime verification on a QNX 8.0 target*, which no
amount of host-side work can substitute for.

---

## B1 — No QNX SDP 8.0 toolchain on this host (open, expected)

```
$ command -v qcc || echo "no qcc"
no qcc
$ ls /root/qnx800 2>&1
ls: cannot access '/root/qnx800': No such file or directory
```

The SDP is a licensed download that requires a myQNX account (free "QNX Everywhere" entitlement,
non-commercial) plus QNX Software Center — a GUI installer. Steps are written out in
[HUMAN_STEPS.md](HUMAN_STEPS.md) §2–§3.

**What is therefore unverified:** whether the 9 `needs_verification` rules hold on a real target,
and whether `qnx/probe/probe.c` links against a real io-sock (`-lsocket`) rather than the stub
headers used by `tests/test_probe.py`.

**Mitigation already in place:**
- Those rules score **0** and produce the verdict `unverified`, never `ready`, so no report claims
  more than the docs support.
- `scripts/qnx-verify.sh` is the ready-made path: it exits 3 with an explanation when `qcc` is
  missing, and with the SDP installed it cross-builds both probes and (with `TARGET_HOST`) runs the
  runtime one over ssh. Its no-SDP branch is covered by `tests/test_qnx_verify.py`.
- `probe.c` is host-syntax-checked (`gcc -fsyntax-only -Wall -Wextra -Werror`) against stub QNX
  headers, so a typo cannot wait for a target to be found.

**Not a workaround:** downloading a QNX ISO from a third-party mirror, or emulating libc with glibc
shims. Both would produce false confidence about exactly the nine rules the docs leave open.

## B2 — `pip install -e .` is blocked by PEP 668 (open, worked around)

```
$ python3 -m pip install -e .
error: externally-managed-environment
× This environment is externally managed
```

Workaround in place: the editable install already at `/usr/local/bin/portscout` picks up source
edits (it points at `src/`), so the dev loop works. `make install` passes
`--break-system-packages` first and falls back to a plain install, so a fresh clone on a
non-managed host works too. Not fixed: a proper `python3 -m venv` flow in the docs — venv-based
instructions are already in README, the container simply has no venv usage.

## B3 — `qnx.com` page structure can change under the harvester (known risk, mitigated)

`fetch_qnx_docs.py` scrapes `id="wh_topic_body"` and `name(...)` tokens. If QNX re-themes the
documentation, the harvest yields fewer names — silently. Mitigations:

- The harvest count is recorded in the JSON (`count`) and asserted by `tests/test_rules.py`
  (`> 2000` names, `ionotify` present, `epoll_wait` absent), so a broken scrape fails the suite.
- `scripts/verify_rules.py` re-fetches every cited page and checks quotes, so quote drift fails
  loudly.
- Residual risk: a *new* QNX 8.0 book that documents something we call `absent`. Only a re-harvest
  finds that, which is why `make verify` is part of the release checklist.

## B4 — HTML report was checked visually, not with a screenshot pipeline (accepted)

There is no headless browser in this environment, so `docs/demo/report.html` was validated by
`tests/test_report.py` (self-containment: no `<link>` or `<script src>`, no fetched assets beyond
the doc links themselves, payload parses as JSON, both colour schemes and a print stylesheet
present) and by reading it, not by rendering it. A screenshot pass is one command
away on a machine with Chromium; the CSS is deliberately simple (system fonts, no layout JS) so the
risk of a broken render is low.
