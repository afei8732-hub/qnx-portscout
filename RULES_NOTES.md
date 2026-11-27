# RULES_NOTES — grounding PortScout's rule database in the QNX SDP 8.0 documentation

Every rule PortScout ships points at a QNX 8.0 document (URL + quote) or is explicitly flagged
`needs_verification` and reported at weight 0. This file records how the evidence was collected,
what it says, and which traps it forced us to design around.

Collected against the live documentation site `https://www.qnx.com/developers/docs/8.0/`
(doc build id `2023100510`; pages carry "QNX SDP 8.0" in the title). Last full re-verification:
`2026-11-27`, documented in `src/portscout/data/qnx8_apinames.json` (`fetched` field).

Reproduce the whole thing with:

```bash
python3 scripts/fetch_qnx_docs.py     # rebuild the API inventory (1 880 + 242 names)
python3 scripts/verify_rules.py       # re-check every rule: inventory, quotes, URLs
portscout rules --audit               # same checks, offline, as a CI gate
```

---

## 1. How a claim becomes a rule

| `verified_by` | What it means | Rules |
| --- | --- | --- |
| `lib_ref_inventory` | The name is (or is not) in the harvested QNX 8.0 API inventory. Machine-checked on every run: an `absent` name must not be in the inventory, a `present` name must be. | 24 |
| `doc_quote` | The claim is a build-system fact that no symbol index can settle, backed by a verbatim quote from the cited page. `verify_rules.py` re-fetches the page and looks for the quote (whitespace-, entity- and markup-insensitive). | 6 |
| `docs_survey` | A header or flag family judged by reading the relevant QNX 8.0 pages — the thing being claimed is a header name or an `#ifdef`, not an API symbol, so a name index cannot carry the evidence. `details` must explain the survey. | 4 |
| `needs_verification` | The documentation is silent. Reported at **weight 0**, with a probe (`qnx/probe/`) that settles it on the target. | 9 |

"Documented silence, not documented absence" is the operative distinction: nine rules exist
precisely because a missing page is not a proof of a missing feature. They never inflate the score
and they can never make a tree look clean — a tree whose only matches are `needs_verification`
gets the verdict `unverified`, not `ready`.

## 2. The inventory: 2 122 documented names, and why it took two passes

The first harvest walked only the 26 letter pages of the **C Library Reference**
(`lib-a.html` … `lib-z.html`) and produced 1 880 names, plus 145 links the index attributed to
other books. That was not enough, and the failure is instructive.

`accept4()` is documented — in the **io-sock** guide's Socket API chapter, not in the C Library
Reference index. A checker built on the index alone would have told every socket server to rewrite
`accept()` calls. So `fetch_qnx_docs.py` grew a second pass (`SECONDARY_INDEXES`): it fetches
`com.qnx.doc.neutrino.io_sock/topic/socket_api.html`, scrapes the `name()` tokens out of the topic
body, and merges them as `external` names tagged with their doc set (242 today). Both maps count as
"documented":

```
symbols  1 880   -> topic/<letter>/<page>.html   (C Library Reference)
external   242   -> docset:<book>                (io-sock, Neutrino guide, PCI server, …)
total    2 122
```

Rule: **absence claims must consult both maps.** `verify_rules.py` fails any rule that claims
`absent` for a name the inventory knows from either source.

Book URLs are literal — `com.qnx.doc.neutrino.io_sock` with an underscore. `io-sock`, `io.sock`
and `hpn_stack` all return 404; guessing a "nicer" URL silently loses the evidence.

## 3. Verified findings that shaped the rules

### 3.1 The event loop: `epoll` really is absent, and `ionotify` is the documented analogue

* `epoll_create`, `epoll_create1`, `epoll_ctl`, `epoll_wait`, `epoll_pwait` → **absent** from both
  maps (letter E contains no `epoll*` entry at all) → `PS001` (critical) and `PS002`
  (`<sys/epoll.h>`, docs_survey).
* `ionotify()` — exact quote:

  > "This function corresponds to the Linux `epoll()` function and BSD's `kqueue()`.
  > The QNX OS implementations of `ionotify()`, `select()`, and `poll()` are built on sending
  > and handling the same `IO_NOTIFY` message, so a server that supports one of them will
  > generally support all of them."

  It also says the client must "register the event by calling `MsgRegisterEvent()` with the fd
  passed to `ionotify()`" — that is the memo for the replacement snippet in `PS001`.

### 3.2 False-positive trap #1: `inotify` *does* exist on QNX 8.0 (`PS007`)

A naive checker flags every `inotify_*` call. That is wrong:

> `inotify_init()`, `inotify_init1()` — "Library: **libfsnotify**. Use the `-l fsnotify` option to
> `qcc` to link against this library." … "These functions open the file `/dev/fsnotify`, which
> `fsevmgr` (the filesystem event manager) creates and owns. If your process doesn't have read
> permission for this path or `fsevmgr` is not running …"

So the rule is *severity: low, effort: 1* — "add `-lfsnotify`, make sure `fsevmgr` is in your
image" — not "rewrite your watchers". Encoded as `status: present` with a `link`/`service`
requirement; `generate` adds `-lfsnotify` to `common.mk` only when the family is hit.

### 3.3 False-positive trap #2: `accept4()` exists, in io-sock (`PS034`)

Documented in the io-sock Socket API chapter (see §2), so a tree using `accept4()` needs
`-lsocket`, not a rewrite. The generator maps the `accept4`, `socket-flags` and `socket-const`
families to `-lsocket` for exactly this reason.

### 3.4 False-positive trap #3: `stat64()` and friends are unnecessary, not absent (`PS032`)

`stat64`, `fstat64`, `open64`, `lseek64` are all documented → `status: present`, `severity: info`,
weight 0, "no change needed: QNX 8.0 is 64-bit only". Old large-file `#ifdef` blocks can be
deleted, but nothing breaks.

### 3.5 Link flags: `-lsocket` is legal, `-lrt/-ldl/-lpthread` are the noisy ones (`PS027`)

> "To link your application against a library, use the `-l` option to `qcc`, omitting the `lib`
> prefix and any extension from the library's name. For example, to link against `libsocket`, …"

On QNX 8.0 those entry points live in `libc` itself, so the Linux habit of adding
`-lrt -ldl -lpthread` is noise rather than an error — which is why `PS027` is `medium`, reports the
whole flag group once, and lets `generate` emit them as commented-out placeholders with the reason
instead of deleting them. The rule also covers the `-lsocket` case from §3.3: dropping `-lsocket`
is *not* noise, so it must stay when the socket families are hit.

### 3.6 `_QNX_SOURCE`, `__QNX__` and `-std=` (`PS031`, `PS030`)

A strict `-std=c11` (as opposed to the default `gnu11`) makes QNX headers hide their extensions;
`PS031` fires on `-std=` without `_QNX_SOURCE` anywhere in the build files, quoting:

> "If you want to conform to a given language standard, you can use the `-std=` language option for
> `qcc`. This option can cause certain portions of the header files to be omitted, which is likely to
> cause problems because functions that are defined by POSIX or that are specific to QNX OS won't be
> defined."

`__QNX__` encodes the release with the decimal point removed, so the guard for 8.0 is
`#if defined(__QNX__) && __QNX__ >= 800`, not `__QNX800__`. `PS030` fires when a file has a
`__linux__` branch and no `__QNX__` branch anywhere in it — a heuristic, so it is `medium`, not
`high`.

### 3.7 Autoconf cannot run target binaries (`PS029`)

`AC_TRY_RUN` / `AC_RUN_IFELSE` execute the compiled probe, which cannot work when the binary is for
another instruction set. QNX documents cross-development as the normal mode —

> "The QNX SDP supports cross-development, where you develop an application on your host system and
> then transfer and debug the executable on your target hardware."

— so the generated `configure-qnx.sh` pre-answers the cache variables PortScout can derive
(`ac_cv_func_*`, `ac_cv_header_*` for every absent/present family) and passes `--host=$TRIPLET`
instead of pretending `configure` can run its own probes.

### 3.8 Port I/O is not a syscall on QNX (`PS036`)

`iopl()`, `ioperm()`, `outb()` are absent. The documented replacement is `mmap_device_io()` plus
`ThreadCtl(_NTO_TCTL_IO, …)` to obtain I/O privilege for the calling thread — which is a design
change (privilege held per thread, not per process), not a rename.

## 4. The nine rules the documentation does not settle

`PS012` `sched_getcpu` · `PS013` `SCHED_DEADLINE/SCHED_IDLE/SCHED_BATCH` · `PS016` `/proc/self/*`
paths · `PS017` `/sys/class/*` paths · `PS033` `O_TMPFILE/O_PATH/O_DIRECT` · `PS037`
`MAP_HUGETLB/MAP_POPULATE/MAP_LOCKED/MAP_32BIT` · `PS038` `CLOCK_MONOTONIC_RAW/BOOTTIME/TAI` ·
`PS039` `RTLD_DEEPBIND/RTLD_NOLOAD` · `PS043` `SOCK_CLOEXEC/MSG_NOSIGNAL/SO_REUSEPORT/dup3`.

Each has a check in `qnx/probe/`:

* `probe.sh` compiles **and links** a snippet per rule (`qcc … -o t t.c`) — a compile-only test
  would happily pass `accept4()` while missing `-lsocket`.
* `probe.c` covers the runtime half (does `SOCK_CLOEXEC` actually get accepted by `socket()`?
  does `MSG_NOSIGNAL` prevent `SIGPIPE`? does `/proc/self/exe` resolve?).

Interpreting them (the probe prints exactly this): PASS on an `absent` rule means the port is
easier than predicted; FAIL on a `present` rule is a real blocker. The probe's exit status is 0
unless it could not run at all, so it is safe to run in CI as an information source.

## 5. Rules deliberately not shipped

| Candidate | Why not |
| --- | --- |
| "rewrite `select()` to `ionotify()`" | `select()`/`poll()` are documented and work (on the same `IO_NOTIFY` message). Advice, not a portability difference. |
| "`pthread_cancel` is unreliable" | True of many systems, not a QNX 8.0 documented difference — no citation, so no rule. |
| "`fork()` is expensive" | Performance opinion. PortScout stays out of runtime semantics. |
| "`SO_REUSEADDR` behaves differently" | Could not find a page that says so. Folded into `PS043` as `needs_verification` instead of asserting it. |
| "`/dev/random` blocks" | Unverifiable from the docs build; what *is* documented is that `getrandom()`/`getentropy()` are absent (`PS021`), which is the claim we ship. |

## 6. Reproducing the evidence

```bash
# 1. Inventory (network). Writes src/portscout/data/qnx8_apinames.json
python3 scripts/fetch_qnx_docs.py

# 2. Everything else, offline, from the inventory
python3 scripts/verify_rules.py          # inventory + quote + URL checks
portscout rules --audit                  # same, via the CLI
portscout scan examples/linux-agent      # the demo tree

# 3. The single page that proves the awkward case (accept4 in io-sock)
curl -sS https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.io_sock/topic/socket_api.html \
  | grep -o 'name([a-z_0-9]*)' | grep -c .
```

`verify_rules.py` exits non-zero if any rule loses its evidence, which makes "the docs moved" a
build failure instead of a slow decay into fiction.
