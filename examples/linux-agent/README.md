# linux-agent — the demo corpus PortScout is tested against

A small telemetry daemon, deliberately written the way a Linux service usually is: one epoll
loop with an eventfd wake-up channel, a timerfd tick, a signalfd shutdown path, cpu_set_t
affinity, `sendfile()`, a `memfd_create()` scratch buffer, `qsort_r()`, a `/proc/self/statm`
RSS read, `backtrace()`, ucontext coroutines, `vfork()`, and an autotools/CMake build that adds
`-lrt -ldl -lpthread -march=native` and calls `AC_TRY_RUN`.

Nothing here is a bug in the original context — it is what Linux lets you do. It exists so that
`portscout scan examples/linux-agent` has a realistic, reviewable input, and so that the generated
`qnx/` scaffolding can be compared against a build system that a human wrote.

Run the analyzer on it:

```sh
portscout scan examples/linux-agent
portscout generate examples/linux-agent --with-probe
```

The generated files land in `examples/linux-agent/qnx/` (git-ignored — regenerate them with the
command above rather than committing a stale copy).
