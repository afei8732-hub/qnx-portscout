# TUTORIAL — port a Linux daemon to QNX 8.0 with PortScout

45 minutes, no QNX install required for steps 1–6. You will scan a realistic Linux agent, read what
the report actually claims, replace its event loop with the QNX-native mechanism, generate the
`qnx/build/` scaffolding, and see the score move.

Everything below is copy-paste. Paths assume you cloned the repo and ran
`python3 -m pip install -e .` (or just `python3 -m portscout` with `PYTHONPATH=src`).

---

## 0. What you need

- Python 3.11+ (`python3 --version`)
- This repository
- Optional, for steps 7–8: QNX SDP 8.0 (`qcc` in `PATH`) and a QNX 8.0 target

```bash
python3 -m pip install -e .
portscout --version        # portscout 1.0.0
```

## 1. Meet the patient

`examples/linux-agent/` is a small but honest Linux daemon: an event loop plus a worker pool, a
file cache, and diagnostics.

```bash
find examples/linux-agent -name '*.[ch]' | sort
```

```
examples/linux-agent/src/agent.h
examples/linux-agent/src/diag.c
examples/linux-agent/src/filecache.c
examples/linux-agent/src/main.c
examples/linux-agent/src/net_loop.c
examples/linux-agent/src/worker.c
```

It uses `epoll`, `eventfd`, `timerfd`, `signalfd` (loop); `cpu_set_t` affinity, `prctl`, raw
`syscall()`, `setpriority`, `pthread_yield` (worker); `statx`, `sendfile`, `memfd_create`,
`getrandom`, `/proc/self/statm`, `qsort_r` (cache); `backtrace`, `ucontext`, `vfork` (diagnostics).

## 2. First scan

```bash
portscout scan examples/linux-agent
```

Read the header before the findings:

```
readiness  19/100   verdict BLOCKED   penalty 166   effort ≈59.8–96.2 h
    readiness 19.0/100; 8 critical + 19 high findings; 24 distinct porting families;
    ≈59.8–96.2 h of mechanical edits; 3 finding(s) need a run on the target.
```

Three numbers, three meanings:

- **19/100** — how far the tree is from *clean*, not how good the code is. One critical family drags
  it far down, by design.
- **24 families** — 58 findings collapse into 24 decisions, because `#include <sys/epoll.h>` +
  `epoll_create()` + `epoll_ctl()` + `epoll_wait()` is *one* problem: "the event loop".
- **3 need a run on the target** — the documentation is silent on those; they are weight 0 and
  cannot be the reason a tree looks blocked.

Now look at one family:

```bash
portscout scan examples/linux-agent | sed -n '/epoll/,/^$/p' | head -30
```

Each finding shows the file, the line, the source with context, the doc link, and the replacement
snippet. Nothing in the report is a guess: every claim has a `verified_by` kind (see
[RULES_NOTES.md](RULES_NOTES.md)).

## 3. Ask where a claim comes from

```bash
portscout rules --audit            # re-check all 43 rules against the harvested docs
portscout rules --category event-notification
```

`--audit` is the interesting one: it fails if any `absent` rule names something the QNX 8.0 docs
actually document. That is how the three "presence rules" were caught — `inotify`, `accept4` and
`stat64` all exist on QNX 8.0 (PS007, PS034, PS032), so they cost a link line, not a rewrite.

## 4. Port the event loop

Open `examples/linux-agent/src/net_loop.c`. The Linux loop is the classic shape:

```c
#include <sys/epoll.h>
epfd = epoll_create1(EPOLL_CLOEXEC);
epoll_ctl(epfd, EPOLL_CTL_ADD, fd, &ev);
epoll_wait(epfd, evs, n, -1);
```

`PS001` says, with the quote from the `ionotify()` page: *"This function corresponds to the Linux
`epoll()` function and BSD's `kqueue()`."* So the replacement is not `select()`-with-more-caffeine;
it is a QNX notification. A minimal version, using pulses (what `select()` itself uses):

```c
/* QNX 8.0: one channel + connection per process, one sigevent per watched fd. */
static int chid, coid;

void loop_init(void) {
    chid = ChannelCreate(_NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK);
    coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
}

int watch(int fd, int events, int code) {
    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, code, 0);
    return ionotify(fd, events, &ev);      /* replaces epoll_ctl(ADD) */
}

int loop_wait(struct sigevent *out, int timeout_ms) {
    return MsgReceivePulse(chid, out, sizeof *out, NULL);   /* replaces epoll_wait() */
}
```

Two consequences to be aware of (PortScout states them in `porting-notes.md`):

- Pulses carry a **code**, so your dispatch table is keyed by an `int` you choose, not by the fd
  number. That is usually a simplification — and a chance to delete a hash lookup.
- `ionotify()` needs the driver to implement `IO_NOTIFY`. For a `resmgr` you own, that means
  handling `_IO_NOTIFY` yourself.

Apply the change (or just keep the diff in mind — the demo tree is the before picture):

```bash
git diff --stat examples/linux-agent/src/net_loop.c     # if you edited it
portscout scan examples/linux-agent | head -4
```

The readiness number moves; the *verdict* only leaves `BLOCKED` when the last critical family goes.

## 5. Generate the build scaffolding

```bash
portscout generate examples/linux-agent --with-probe
```

```
  wrote    .../qnx/build/common.mk
  wrote    .../qnx/build/qnx-toolchain.cmake
  wrote    .../qnx/build/configure-qnx.sh
  wrote    .../qnx/build/porting-notes.md
  wrote    .../qnx/build/README.md
  wrote    .../qnx/probe/probe.sh
  wrote    .../qnx/probe/probe.c
```

Look at what it decided, not just that it ran:

```bash
make -f examples/linux-agent/qnx/build/common.mk qnx-info
```

```
QNX_ARCH  = x86_64
CC        = qcc -Vgcc_ntox86_64
CPPFLAGS  = -D_QNX_SOURCE
CFLAGS    = -O2 -g -fno-omit-frame-pointer -Wall -Wextra
LIBS      = -lsocket
toolchain = NOT in PATH (source the QNX SDP environment, or set QNX_HOST_ROOT)
```

The last line is the honest one: PortScout does not claim your SDP is installed, it tells you whether
the generated Makefile can find it.

`-lsocket` is there because the tree hits the `accept4`/socket families (`PS034`); `-lrt -ldl
-lpthread` are gone because QNX 8.0 does not need them (`PS027`); `-D_QNX_SOURCE` is there because
QNX headers hide their extensions without it (`PS031`).

Then check the generated files are as boring as they should be:

```bash
sh -n examples/linux-agent/qnx/build/configure-qnx.sh && echo "shell parses"
portscout generate examples/linux-agent            # second run: everything kept
```

```
  skipped  .../qnx/build/common.mk  (already generated (use --force))
  ...
portscout: some files were left alone — pass --force to overwrite
```

Generated artefacts carry `generated by PortScout` in the first lines, which is also why the scanner
skips them:

```bash
portscout scan examples/linux-agent | grep -E 'rules matched|skipped'
# scanned    9 files, 12.0 KiB, 26/43 rules matched
#   - 2 file(s) were skipped: large, binary, empty or PortScout output
```

## 6. Read the effort estimate honestly

```
effort ≈59.8–96.2 h
```

That is *mechanical* work: rename/reimplement 24 families. It excludes design (what should the
event loop look like without edge-triggered epoll?), testing on hardware, and the parts of your code
PortScout cannot see. Treat it as the floor of the porting budget, not the estimate.

## 7. Settle the open questions on the target (needs SDP 8.0)

```bash
./scripts/qnx-verify.sh                      # cross-builds the probe, prints the answers
TARGET=aarch64le ./scripts/qnx-verify.sh
```

Or by hand, on the target:

```bash
qcc -Vgcc_ntox86_64 -o probe qnx/probe/probe.c && ./probe
```

```
PASS  PS016  /proc/self/exe resolves          -> /usr/bin/probe
FAIL  PS043  MSG_NOSIGNAL tolerates closed peer -> send -> -1, errno=32 (EPIPE)
SKIP  PS017  sysfs present                    -> /sys/class not mounted
```

Rule for reading this: **PASS on an `absent` rule means the port is easier than predicted; FAIL on a
`present` rule is a real blocker.** Paste the output into your port notes — that is what turns a
`needs_verification` finding into a decided one.

## 8. Wire it into CI

```yaml
- run: portscout scan . --format sarif -o portscout.sarif --fail-on high
- uses: github/codeql-action/upload-sarif@v3
  with: { sarif_file: portscout.sarif }
```

`--fail-on high` fails the job on high/critical findings only, so `needs_verification` findings
cannot redden a build they have not earned. In GitHub's Security tab each alert links straight to
the QNX 8.0 page that justifies it, and carries the replacement snippet as help text.

## 9. Where to go next

- Add a rule: copy a block in `src/portscout/data/rules.yaml`, then run
  `python3 scripts/verify_rules.py` — it refuses rules whose evidence does not check out.
- Read [RULES_NOTES.md](RULES_NOTES.md) for the traps (three "obvious" findings were wrong).
- Read `qnx/build/porting-notes.md` in your own tree — it is the per-project version of this
  tutorial.
- If a rule is missing from the database, that is a bug report worth filing: open an issue with the
  QNX 8.0 page that documents the difference.
