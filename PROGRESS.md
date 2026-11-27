# PROGRESS

Running log of milestones, evidence, and verification commands. Newest milestone at the bottom of
its own section.

## M1 — Documentation evidence, package scaffold, public repo

**Status:** done

**Deliverables**
- `RULES_NOTES.md` — QNX 8.0 documentation evidence: 14 source URLs, the 1 491-symbol C Library
  Reference inventory method (present *and* absence evidence), and the false-positive traps found
  (`inotify` exists via `libfsnotify`; `-lsocket` is legal; `pipe2`/`gettid` exist).
- Package scaffold: `pyproject.toml` (src layout, console script `portscout`), `src/portscout/`
  (`__init__.py`, `__main__.py`, `cli.py`), `tests/test_cli.py`, `Makefile`, `.gitignore`.
- `LICENSE` — Apache-2.0 at repo root (GitHub license detection).
- Public repo `afei8732-hub/qnx-portscout` created and pushed.

**Evidence**
- `curl` of 26 letter index pages + 19 individual doc pages: all HTTP 200 (see RULES_NOTES §6).
- Inventory harvest: 1 491 API names from `lib-a.html` … `lib-z.html`.
- Absence checks: `epoll`, `eventfd`, `signalfd`, `timerfd_create`, `prctl`, `sendfile`,
  `sched_setaffinity`, `pthread_setaffinity_np`, `qsort_r`, `strlcpy`, `arc4random`, `getrandom`,
  `memfd_create`, `statx`, `accept4`, `dup3`, `copy_file_range`, `splice` → not in inventory.
- Presence checks: `inotify_init`, `ionotify`, `pipe2`, `gettid`, `malloc_usable_size`,
  `pthread_setname_np`, `posix_fallocate`, `sigwaitinfo`, `poll`, `ThreadCtl`, `TimerCreate`.
