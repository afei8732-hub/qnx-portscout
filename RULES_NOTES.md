# RULES_NOTES — grounding PortScout's rule database in the QNX SDP 8.0 documentation

Status: **M1 deliverable**. Every rule shipped by PortScout must point at a QNX 8.0 document
(URL + short quote) or be explicitly flagged `needs_verification`. This file records how that
evidence was collected, what it says, and which traps it forced us to design around.

Collected: 2026-11-28, against the live documentation site
`https://www.qnx.com/developers/docs/8.0/` (doc build id `2023100510`, pages carry
"QNX SDP 8.0" in the title).

---

## 1. Primary sources actually fetched (HTTP 200)

All of these were retrieved with `curl` during this milestone; the exact commands are in
section 6 so a reviewer can repeat them.

| # | Document | URL (QNX 8.0) | What PortScout uses it for |
|---|----------|---------------|----------------------------|
| 1 | C Library Reference, letter index A–Z | `.../com.qnx.doc.neutrino.lib_ref/topic/lib-a.html` … `lib-z.html` | The **authoritative inventory** of what QNX 8.0 libc exposes (1 491 entries). Used to prove both presence *and* absence of a symbol. |
| 2 | `ionotify()` | `.../neutrino.lib_ref/topic/i/ionotify.html` | The documented QNX analogue of `epoll()`; also the notification mechanism behind `select()`/`poll()`. |
| 3 | `inotify_init()`, `inotify_add_watch()` | `.../neutrino.lib_ref/topic/i/inotify_init.html`, `.../i/inotify_add_watch.html` | QNX 8.0 **does** ship inotify, but in `libfsnotify` and only with the `fsevmgr` service running. |
| 4 | `ChannelCreate()`, `MsgReceive()`, `resmgr_attach()`, `sigevent` | `.../lib_ref/topic/c/channelcreate.html`, `.../m/msgreceive.html`, `.../r/resmgr_attach.html`, `.../s/sigevent.html` | Replacement snippets for event-loop/style rules (message passing, pulses). |
| 5 | `TimerCreate()`, `TimerSettime()` | `.../lib_ref/topic/t/timercreate.html` | Replacement for `timerfd_*` and `*_nanosleep` patterns. |
| 6 | `ThreadCtl()` | `.../lib_ref/topic/t/threadctl.html` | Replacement for `sched_setaffinity()`, `prctl()`, `iopl()`. |
| 7 | `sigwaitinfo()`, `poll()`, `SchedCtl()`, `gettid()`, `pipe2()`, `malloc_usable_size()` | `.../lib_ref/topic/…` | Used to *retire* false-positive rules (these exist on QNX 8.0). |
| 8 | Programmer's Guide: "Linking your modules" | `.../neutrino.prog/topic/devel_LINKINGYOUR.html` | `-lsocket` is legitimate on QNX; single-pass linker; dynamic by default. |
| 9 | Programmer's Guide: "Compiling and Debugging → OS-specific code" | `.../neutrino.prog/topic/devel_Neutrino_specific.html` | `__QNX__` is the correct guard (value `801` for 8.0.1). |
| 10 | Programmer's Guide: "Conforming to standards" | `.../neutrino.prog/topic/devel_ConformingToStandards.html` | Feature-test macros `_POSIX_C_SOURCE`, `_QNX_SOURCE` (defined by default). |
| 11 | Programmer's Guide: "Making your code more portable" | `.../neutrino.prog/topic/devel_PortableCode.html` | The guide's own portability chapter (context for the tool). |
| 12 | Utilities Reference: `qcc` / `q++` | `.../neutrino.utilities/topic/q/qcc.html` | Exact cross-compile invocations: `qcc -Vgcc_ntox86_64`, `qcc -Vgcc_ntoaarch64le`, `-V12.0,gcc_ntoaarch64le`. |
| 13 | Utilities Reference: `mkqnximage` | `.../neutrino.utilities/topic/m/mkqnximage.html` | `mkqnximage --type=qemu --arch=x86_64 --build` is how the verification script produces a bootable QEMU image. |
| 14 | Utilities Reference: `pidin` | `.../neutrino.utilities/topic/p/pidin.html` | `/proc`-style process introspection on QNX is done through `pidin`; Linux `/proc` file paths are not a contract. |

---

## 2. Building the API inventory (presence *and* absence evidence)

`lib-<letter>.html` is the per-letter table of contents of the C Library Reference. Every entry is
rendered as a link carrying the API name:

```html
<div data-tocid="ionotify-…" class="topicref" …>
  <div class="title"><a href="…/topic/i/ionotify.html" …>
    <span class="keyword apiname">ionotify()</span></a>
```

`scripts/fetch_qnx_docs.py` harvests `(name, relative doc path)` for all 26 letter pages and writes
`src/portscout/data/qnx8_apinames.json`:

```
1491 API names   (lib-a … lib-z, doc build 2023100510)
```

This gives the rule engine two machine-checkable facts per symbol:

* **present** — the name is in the inventory → the rule must be a "different semantics" or
  "extra link flag" rule, never a "missing API" rule;
* **absent** — the name is not in the inventory (and no letter page links it) → a genuine
  porting hazard, provable with a URL plus a negative search of the index.

`scripts/verify_rules.py` re-runs that check for every rule in the database, so a rule can never
silently drift into an unsupported claim.

---

## 3. Verified findings that shaped the rules

### 3.1 The event loop: `epoll` really is absent, and `ionotify` is the documented analogue

* `epoll_create`, `epoll_create1`, `epoll_ctl`, `epoll_wait`, `epoll_pwait` → **absent** from
  lib-a…lib-z (letter E contains no `epoll*` entry at all).
* `ionotify()` (libc) — exact quote:

  > "This function corresponds to the Linux `epoll()` function and BSD's `kqueue()`.
  > The QNX OS implementations of `ionotify()`, `select()`, and `poll()` are built on sending
  > and handling the same `IO_NOTIFY` message, so a server that supports one of them will
  > generally support all of them."

  It also states the client must "register the event by calling `MsgRegisterEvent()` with the fd
  passed to `ionotify()`" — that is the memo for the replacement snippet in rule `PS001`.

### 3.2 The false-positive trap: `inotify` *does* exist on QNX 8.0

A naive port checker flags every `inotify_*` call. That is wrong for QNX 8.0:

> `inotify_init()`, `inotify_init1()` — "Library: **libfsnotify**. Use the `-l fsnotify` option to
> `qcc` to link against this library." … "These functions open the file `/dev/fsnotify`, which
> `fsevmgr` (the filesystem event manager) creates and owns. If your process doesn't have read
> permission for this path or `fsevmgr` is not running …"

So the correct rule is *severity: low, effort: 1* — "add `-l fsnotify` and make sure `fsevmgr` is
in your image", not "rewrite your watchers". PortScout encodes this as `status: present` with a
`link: fsnotify` + `service: fsevmgr` requirement (`PS010`).

### 3.3 Link flags: `-lsocket` is legal, `-lpthread/-lrt/-ldl` are the noisy ones

> "To link your application against a library, use the `-l` option to `qcc`, omitting the `lib`
> prefix and any extension from the library's name. For example, to link against `libsocket`,
> specify `-l socket`." … "The QNX OS linker is a **single-pass** linker, so you must list all
> libraries after all objects on the link line." (`devel_LINKINGYOUR.html`)

Consequences baked into the rule DB:

* `-lsocket` → **not** a rule (it is valid, and sometimes required).
* `-lrt`, `-ldl`, `-lpthread` → rule `PS020` (`status: present` — the symbols live in `libc`,
  which `qcc` links by default; the *flag* may simply not resolve), severity low, and the
  generator strips them in the generated QNX build files.
* Single-pass linking → rule `PS021` on suspicious `-lA -lB` ordering is marked
  `needs_verification` (ordering is a linker property, not a source property; PortScout only
  reports it when it can see the link line in a build file).

### 3.4 Portability macros

> "`__QNX__` … its value is `801` for QNX SDP 8.0.1" (`devel_Neutrino_specific.html`)

> "`_QNX_SOURCE` — Include everything defined in the header files. This is defined by default if
> you don't specify a language standard." (`devel_ConformingToStandards.html`)

→ rules `PS030` (`#ifdef __linux__` with no `__QNX__` branch) and `PS031`
(`-std=c11`/`-std=gnu++17` without `_QNX_SOURCE`, which silently hides QNX extensions such as
`ThreadCtl()` and `ionotify()`).

### 3.5 Confirmed-present APIs that must **not** be flagged

Verified in the inventory, therefore encoded as `status: present` (or omitted entirely):

| API | Note |
|-----|------|
| `pipe2()`, `gettid()`, `malloc_usable_size()`, `pthread_setname_np()`, `posix_fallocate()` | present in QNX 8.0 libc |
| `strerror_r()` | present, but the declaration follows POSIX, not GNU — rule `PS040` is a *semantics* rule |
| `select()`, `poll()`, `sigwaitinfo()`, `sigtimedwait()` | present — the portable fallbacks PortScout suggests |

### 3.6 Confirmed-absent APIs used by real Linux software

Absent from all 26 letter pages (verified by `verify_rules.py`), each with a documented QNX
replacement:

| Linux API | QNX 8.0 status | Documented replacement |
|-----------|----------------|------------------------|
| `epoll_*` | absent | `ionotify()` + `MsgRegisterEvent()`, or `poll()` |
| `eventfd()` | absent | self-pipe / `ChannelCreate()` + `SIGEV_PULSE` |
| `timerfd_create()` | absent | `TimerCreate()` + `TimerSettime()` (+ `ionotify`) |
| `signalfd()` | absent | `sigwaitinfo()` in a dedicated thread |
| `sched_setaffinity()`, `pthread_setaffinity_np()` | absent | `ThreadCtl(_NTO_TCTL_RUNMASK, …)` |
| `prctl()` / `<sys/prctl.h>` | absent | `ThreadCtl()`, `procmgr_ability()` |
| `sendfile()` | absent | `read()`/`write()` loop, `mmap()`, or `devctl()` |
| `qsort_r()` (glibc form) | absent | `qsort()` with a comparator context struct |
| `strlcpy()`, `strlcat()`, `arc4random()`, `getrandom()` | absent | `snprintf()`, `/dev/random` |
| `memfd_create()`, `statx()`, `accept4()`, `dup3()`, `copy_file_range()`, `splice()`, `io_uring_*` | absent | plain POSIX equivalents |
| `<linux/*.h>`, `<sys/epoll.h>`, `<sys/eventfd.h>`, `<sys/signalfd.h>`, `<sys/timerfd.h>`, `<sys/syscall.h>`, `<execinfo.h>`, `<sys/sysinfo.h>` | absent | guarded includes, QNX headers |

---

## 4. Rules deliberately marked `needs_verification`

The brief says: do not invent. These are the cases where the documentation alone does not settle
the question, so PortScout reports them as *informational* and the score weighs them at 0:

| Rule | Why it cannot be settled from docs alone | What would settle it |
|------|------------------------------------------|----------------------|
| `PS050` `/proc/self/...` paths | QNX 8.0 does have a `/proc` filesystem with per-process entries, and `pidin` reads it, but the C Library Reference does not document a stable `/proc/self/maps` contract. | Run the probe on a live QNX 8.0 target (`qnx/probe/` reports `/proc/self` availability at runtime). |
| `PS051` `SCHED_DEADLINE` / `SCHED_IDLE` | `sched_setscheduler()` is documented; the *set of accepted policies* is a kernel property. | Probe on target. |
| `PS052` `O_TMPFILE` / `O_PATH` | `open()` is documented; these flag values are not enumerated as supported. | Probe compiles a 4-line program with the flag on QNX. |
| `PS053` `MSG_NOSIGNAL` / `SOCK_CLOEXEC` | Same reason (socket flags are a header/target property). | Probe. |
| `PS054` `<pty.h>`/`openpty()` | Not in the libc inventory under that name; QNX has `posix_openpt()`/`grantpt()`/`unlockpt()` documented. | Source-level confirmation of which of the two families the project uses. |
| `PS021` link-line ordering | Single-pass linker is documented, but PortScout only sees a link line when a build file states one. | Generated-build verification on SDP. |

Every rule also carries `verified_by: "lib_ref_inventory" | "doc_quote" | "needs_verification"`, and
`portscout rules --audit` prints the split, so reviewers can see the honesty ratio at a glance.

---

## 5. What this means for the product

1. **Absence is provable.** Because the inventory is machine-readable, a rule that says "QNX has no
   `sendfile()`" is checked, not asserted.
2. **Presence rules matter as much as absence rules.** QNX 8.0 *has* `inotify` (with `libfsnotify`),
   `pipe2`, `gettid`, `eventfd`-free `sigevent` pulses — flagging those as missing would make the
   tool useless on real code. About a third of the rule database is therefore "present, but
   different/needs a flag".
3. **The QNX-native replacement is the product.** A list of errors is a linter; a port plan with
   `ionotify`/pulse/`TimerCreate` snippets, an effort estimate and generated `qnx/build/` makefiles
   is a tool that finishes the port.
4. **Runtime confirmation closes the loop.** `qnx/probe/src/portscout_probe.c` (a real QNX 8.0
   resource manager that registers `/dev/portscout`, delivers `SIGEV_PULSE` notifications and
   measures timer jitter with `TimerCreate`) answers the `needs_verification` rules on a booted
   QEMU image; `scripts/qnx-verify.sh` builds and runs it.

---

## 6. Reproduce the evidence

```bash
# 1. Letter index pages for the whole C library (26 pages, HTTP 200 expected)
for L in a b c d e f g h i j k l m n o p q r s t u v w x y z; do
  curl -sS -o "lib-$L.html" \
    "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/lib-$L.html"
done

# 2. Confirm epoll is missing (expect: no match)
grep -l 'epoll' lib-*.html || echo "epoll* absent from QNX 8.0 C Library Reference"

# 3. Confirm ionotify -> epoll correspondence
curl -sS "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/i/ionotify.html" \
  | grep -o 'corresponds to the Linux <[^>]*>epoll[^<]*'

# 4. Rebuild the inventory snapshot used by the tool, then audit every rule
python3 scripts/fetch_qnx_docs.py --out src/portscout/data/qnx8_apinames.json
python3 scripts/verify_rules.py --rules src/portscout/data/rules.yaml --online
```

`python3 scripts/verify_rules.py --online` is the gate: it re-fetches each cited URL, asserts
HTTP 200, and re-checks presence/absence of the symbol. Offline it still runs the inventory check.
