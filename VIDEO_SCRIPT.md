# VIDEO_SCRIPT — 2:50 screen recording

Target 170 s (limit 3:00). Every command below is real and runs in the order shown; nothing is
staged. Recording at 1280×800, terminal font ≥ 16 pt, light theme (the HTML report has both).

Prep before recording (not filmed):

```bash
cd /root/hackathons/qnx
python3 -m pip install -e . >/dev/null
rm -rf examples/linux-agent/qnx docs/demo
history -c
```

---

## 0:00–0:15 — the problem, one slide or one sentence on screen

> "This is a Linux daemon that uses epoll. I want it on QNX 8.0. Right now my options are a
> 3 000-page reference manual, or finding out at link time."

Show `examples/linux-agent/src/net_loop.c` scrolled to `epoll_create1` / `epoll_wait`.

## 0:15–0:45 — scan

```bash
portscout scan examples/linux-agent
```

Talk over the header only:

- `19/100` — distance from clean, not code quality.
- `24 families` — 58 findings are 24 decisions, because a whole epoll loop is one decision.
- `3 need a run on the target` — the docs are silent on those; they are weight 0, and they can never
  make a tree look clean.

## 0:45–1:10 — a finding is a claim, not an opinion

Scroll to one finding; it shows file, line, context, doc URL, replacement snippet.

```bash
portscout rules --audit
```

> "43 rules, and the audit checks each one against the docs I harvested: 1 880 names from the C
> Library Reference plus 242 from other QNX books."

```bash
portscout rules --category event-notification | head -20
```

Point at `PS007 inotify_* — present on QNX 8.0, via -lfsnotify + fsevmgr`.

> "This started as a bug in my own rule. A naive checker flags inotify. QNX documents it — it needs
> `-lfsnotify` and the `fsevmgr` service. Same story for `accept4`, which lives in the io-sock guide.
> Those became presence rules that *prevent* false positives."

## 1:10–1:35 — generate

```bash
portscout generate examples/linux-agent --with-probe
make -f examples/linux-agent/qnx/build/common.mk qnx-info
```

> "`-D_QNX_SOURCE` because QNX headers hide their extensions without it. `-lsocket` because the tree
> hits the socket families. And `-lrt -ldl -lpthread` are gone — QNX 8.0 does not need them. The last
> line says the toolchain is not in PATH: PortScout does not pretend your SDP is installed."

## 1:35–1:55 — idempotent by construction

```bash
portscout generate examples/linux-agent
portscout scan examples/linux-agent | grep 'rules matched'
```

> "Second run: everything kept. And the scanner skips files PortScout wrote, so generate → scan does
> not report its own advice. 26 of 43 rules matched before and after."

## 1:55–2:20 — the honest part

```bash
portscout rules --audit --json | head -20
python3 -c "import json;d=json.load(open('src/portscout/data/qnx8_apinames.json'));print(d['count'],'names',d['fetched'])"
```

> "Nine rules are `needs_verification`: the documentation is silent, so they score zero and get a
> probe instead of an assertion. `probe.sh` compiles and links each one, `probe.c` runs the runtime
> half on the target. PASS on an absent rule means the port is easier than predicted. FAIL on a
> present rule is a real blocker. Guessing is not one of the options."

## 2:20–2:45 — the report a human actually opens

```bash
portscout scan examples/linux-agent --format html -o /tmp/report.html
xdg-open /tmp/report.html
```

Show: the score header, one family card expanded, the doc link, the dark-mode toggle
(system `prefers-color-scheme`), and the effort range.

> "One self-contained file, no external assets, works offline, and the machine-readable payload is
> embedded for tooling."

## 2:45–2:55 — close

```bash
portscout scan examples/linux-agent --format sarif -o /tmp/p.sarif --fail-on high; echo "exit=$?"
```

> "SARIF for GitHub code scanning, exit 1 on high and critical, so it can gate a port from day one.
> PortScout: 43 evidence-audited QNX 8.0 rules, a score you can argue with, and build files that
> actually compile. Repo and tutorial are in the description."

Cut. Do not add music or an outro card — the exit code is the outro.

---

## Shot list

| time | shot | must be legible |
| --- | --- | --- |
| 0:00 | net_loop.c at `epoll_wait` | `epoll` |
| 0:15 | full `portscout scan` header | `19/100 BLOCKED`, `24 families` |
| 0:30 | one family block with doc URL | a `qnx.com/developers/docs/8.0` URL |
| 0:45 | `portscout rules --audit` | `43/43` |
| 1:00 | PS007 line | `-lfsnotify` |
| 1:10 | generate + `qnx-info` | `QNX_ARCH`, `LIBS = -lsocket`, toolchain line |
| 1:35 | second generate | `skipped … (use --force)` |
| 1:55 | inventory count | `2122 names 2026-11-27` |
| 2:20 | HTML report | score card + expanded family + doc link |
| 2:45 | SARIF + `exit=1` | `exit=1` |

## Failure drill (record if the live terminal misbehaves)

If the network is down, `portscout scan` and `generate` still work; skip any `--audit`-with-network
footage and use `portscout rules --audit` (offline, cached). Never re-record a command twice in the
edit — a jump cut reads as a staged demo.
