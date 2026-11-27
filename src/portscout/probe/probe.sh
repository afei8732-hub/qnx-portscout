#!/bin/sh
# probe.sh — compile/link probes for the PortScout rules the QNX 8.0 docs leave open.
#
# Run ON THE QNX 8.0 HOST/TARGET with the SDP in your PATH (needs qcc):
#
#     ./probe.sh                          # x86_64 target (default)
#     ./probe.sh -V gcc_ntoaarch64le      # AArch64 target
#     ./probe.sh --json | tee probe.json
#
# Interpretation: PASS means "this symbol/header/flag is usable here", FAIL means "it is not".
# For a rule whose claim is `absent`, PASS is the surprise worth investigating; for a rule whose
# claim is `different`, PASS usually means the Linux name survived as a compatibility alias.
# Compile PASS/FAIL are answers, not a verdict: PASS on an "absent" rule means the port is easier
# than predicted, FAIL on a "present" rule is a real blocker. The exit status is therefore 0
# unless the probe itself could not run (no qcc, no workdir), so it never fails a build by itself.

set -u

QCC=${QCC:-qcc}
CFLAGS=${CFLAGS:--O0 -w}
JSON=0
TARGET=""
while [ $# -gt 0 ]; do
    case "$1" in
        --json) JSON=1 ;;
        -V) TARGET="-V $2"; shift ;;
        -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
        *) echo "probe.sh: unknown argument $1" >&2; exit 2 ;;
    esac
    shift
done

if ! command -v $QCC >/dev/null 2>&1; then
    echo "probe.sh: $QCC not found — source the QNX SDP 8.0 environment first" >&2
    exit 2
fi

WORK=$(mktemp -d 2>/dev/null || mktemp -d -t portscout)
trap 'rm -rf "$WORK"' EXIT INT TERM
pass=0; fail=0
srcdir=$(dirname "$0")

# check <rule-id> <label> [extra qcc args] <<'EOF' ... c source ... EOF
check() {
    _rule=$1; _label=$2; shift 2
    cat > "$WORK/t.c"
    # Compile *and link*: a header-only answer would miss a missing library (-lsocket), which is
    # exactly what the presence rules are about.
    if $QCC $TARGET $CFLAGS -o "$WORK/t" "$WORK/t.c" "$@" 2>"$WORK/err"; then
        _status=PASS; _detail="compiled and linked"
    else
        _status=FAIL
        _detail=$(grep -i -m1 -E 'error|undefined|cannot' "$WORK/err" | cut -c1-140)
        [ -n "$_detail" ] || _detail=$(head -1 "$WORK/err" | cut -c1-140)
    fi
    if [ "$_status" = PASS ]; then pass=$((pass+1)); else fail=$((fail+1)); fi
    if [ "$JSON" = 1 ]; then
        printf '{"status":"%s","rule":"%s","check":"%s","detail":"%s"}\n' \
               "$_status" "$_rule" "$_label" "$(printf '%s' "$_detail" | tr '"' "'")"
    else
        printf '%-4s  %-6s  %-46s  -> %s\n' "$_status" "$_rule" "$_label" "$_detail"
    fi
}

[ "$JSON" = 1 ] || {
    printf 'PortScout probe — compile/link checks for the "needs verification" rules\n'
    printf 'compiler: %s %s\n\n' "$QCC" "$TARGET"
}

# ---------------------------------------------------------------- event notification ----
check PS001 'epoll_create1() links' <<'EOF'
#include <sys/epoll.h>
int main(void) { int fd = epoll_create1(0); return fd >= 0 ? 0 : 1; }
EOF

check PS001 'epoll_wait() links' <<'EOF'
#include <sys/epoll.h>
int main(void) { struct epoll_event e[1]; return epoll_wait(0, e, 1, 0); }
EOF

check PS002 '<sys/epoll.h> include' <<'EOF'
#include <sys/epoll.h>
int main(void) { return 0; }
EOF

check PS003 'eventfd() links' <<'EOF'
#include <sys/eventfd.h>
int main(void) { int fd = eventfd(0, 0); return fd >= 0 ? 0 : 1; }
EOF

check PS005 'timerfd_create() links' <<'EOF'
#include <sys/timerfd.h>
int main(void) { int fd = timerfd_create(CLOCK_MONOTONIC, 0); return fd >= 0 ? 0 : 1; }
EOF

check PS006 'signalfd() links' <<'EOF'
#include <sys/signalfd.h>
int main(void) { sigset_t s; sigemptyset(&s); return signalfd(-1, &s, 0); }
EOF

check PS007 'inotify needs -lfsnotify' -lfsnotify <<'EOF'
#include <sys/inotify.h>
int main(void) { int fd = inotify_init1(IN_CLOEXEC); return fd >= 0 ? 0 : 1; }
EOF

check PS008 'io_uring_setup() links' <<'EOF'
#include <linux/io_uring.h>
#include <unistd.h>
int main(void) { return (int)syscall(425, 1, 0); }
EOF

check PS012 'sched_getcpu() links' <<'EOF'
#include <sched.h>
int main(void) { return sched_getcpu() >= 0 ? 0 : 1; }
EOF

# ------------------------------------------------------------------ threads / sched ----
check PS009 'sched_setaffinity() links' <<'EOF'
#include <sched.h>
int main(void) { cpu_set_t s; CPU_ZERO(&s); return sched_setaffinity(0, sizeof s, &s); }
EOF

check PS009 'pthread_setaffinity_np() links' <<'EOF'
#include <pthread.h>
int main(void) { cpu_set_t s; CPU_ZERO(&s); return pthread_setaffinity_np(pthread_self(), sizeof s, &s); }
EOF

check PS010 'prctl() links' <<'EOF'
#include <sys/prctl.h>
int main(void) { return prctl(PR_SET_NAME, "x"); }
EOF

check PS011 'syscall(SYS_gettid) links' <<'EOF'
#include <sys/syscall.h>
#include <unistd.h>
int main(void) { return (int)syscall(SYS_gettid); }
EOF

check PS014 'setpriority() links' <<'EOF'
#include <sys/resource.h>
int main(void) { return setpriority(PRIO_PROCESS, 0, 5); }
EOF

check PS025 'makecontext() links' <<'EOF'
#include <ucontext.h>
static void f(void) {}
int main(void) { ucontext_t c; char st[8192]; getcontext(&c);
  c.uc_stack.ss_sp = st; c.uc_stack.ss_size = sizeof st; makecontext(&c, f, 0); return 0; }
EOF

check PS026 'vfork() links' <<'EOF'
#include <unistd.h>
int main(void) { pid_t p = vfork(); if (p == 0) _exit(0); return 0; }
EOF

check PS041 'pthread_yield() links' <<'EOF'
#include <pthread.h>
int main(void) { return pthread_yield(); }
EOF

# --------------------------------------------------------------------- filesystem -----
check PS015 'sendfile() links' <<'EOF'
#include <sys/sendfile.h>
int main(void) { off_t o = 0; return (int)sendfile(1, 0, &o, 1); }
EOF

check PS015 'copy_file_range() links' <<'EOF'
#include <unistd.h>
int main(void) { return (int)copy_file_range(0, 0, 1, 0, 1, 0); }
EOF

check PS020 'memfd_create() links' <<'EOF'
#define _GNU_SOURCE
#include <sys/mman.h>
int main(void) { return memfd_create("x", 0) >= 0 ? 0 : 1; }
EOF

check PS021 'getrandom() links' <<'EOF'
#include <sys/random.h>
int main(void) { char b[8]; return (int)getrandom(b, sizeof b, 0); }
EOF

check PS021 'arc4random() links' <<'EOF'
#include <stdlib.h>
int main(void) { return (int)arc4random(); }
EOF

check PS022 'qsort_r() links' <<'EOF'
#include <stdlib.h>
static int c(const void *a, const void *b, void *x) { (void)a;(void)b;(void)x; return 0; }
int main(void) { int v[2]; qsort_r(v, 2, sizeof v[0], c, 0); return 0; }
EOF

check PS024 'backtrace() links' <<'EOF'
#include <execinfo.h>
int main(void) { void *b[8]; return backtrace(b, 8); }
EOF

check PS033 'O_TMPFILE defined' <<'EOF'
#include <fcntl.h>
int main(void) { return O_TMPFILE; }
EOF

check PS035 'statx() links' <<'EOF'
#include <sys/stat.h>
int main(void) { struct statx s; return statx(AT_FDCWD, "/", 0, 0, &s); }
EOF

check PS035 'openat2() links' <<'EOF'
#include <fcntl.h>
#include <unistd.h>
int main(void) { struct open_how h = {0}; return (int)syscall(437, AT_FDCWD, "/", &h, sizeof h); }
EOF

check PS035 'close_range() links' <<'EOF'
#include <unistd.h>
int main(void) { return close_range(3, ~0U, 0); }
EOF

check PS036 '<sys/io.h> port I/O' <<'EOF'
#include <sys/io.h>
int main(void) { return ioperm(0x3f8, 8, 1); }
EOF

check PS037 'MAP_LOCKED defined' <<'EOF'
#include <sys/mman.h>
int main(void) { return MAP_LOCKED; }
EOF

check PS040 'htobe64() from <endian.h>' <<'EOF'
#include <endian.h>
int main(void) { return (int)htobe64(1); }
EOF

check PS040 'ENDIAN_BE64() QNX macro' <<'EOF'
#include <sys/endian.h>
int main(void) { return (int)ENDIAN_BE64(1); }
EOF

# ----------------------------------------------------------------------- sockets ------
# PS034 is a presence rule: accept4() is documented in the io-sock guide, so this should PASS
# with -lsocket on the link line. A FAIL here means the io-sock stack is not the one in use.
check PS034 'accept4() links (needs -lsocket)' -lsocket <<'EOF'
#include <sys/socket.h>
int main(void) { return accept4(0, 0, 0, SOCK_CLOEXEC); }
EOF

# PS043 covers the constants that chapter does not enumerate.
check PS043 'dup3() links' <<'EOF'
#include <unistd.h>
int main(void) { return dup3(0, 1, O_CLOEXEC); }
EOF

check PS043 'MSG_NOSIGNAL defined' <<'EOF'
#include <sys/socket.h>
int main(void) { return MSG_NOSIGNAL; }
EOF

check PS043 'SO_REUSEPORT defined' <<'EOF'
#include <sys/socket.h>
int main(void) { return SO_REUSEPORT; }
EOF

check PS043 'SOCK_CLOEXEC defined' <<'EOF'
#include <sys/socket.h>
int main(void) { return SOCK_CLOEXEC; }
EOF

# ------------------------------------------------------------------------ libc -------
check PS023 'strerror_r() POSIX form' <<'EOF'
#include <string.h>
int main(void) { char b[64]; return strerror_r(1, b, sizeof b); }
EOF

check PS032 'stat64()/off64_t available' <<'EOF'
#define _LARGEFILE64_SOURCE
#include <sys/stat.h>
int main(void) { struct stat64 s; return stat64("/", &s); }
EOF

check PS038 'CLOCK_MONOTONIC_RAW readable' <<'EOF'
#include <time.h>
int main(void) { struct timespec t; return clock_gettime(CLOCK_MONOTONIC_RAW, &t); }
EOF

check PS039 'RTLD_NOLOAD defined' <<'EOF'
#include <dlfcn.h>
int main(void) { return dlopen("x", RTLD_NOW | RTLD_NOLOAD) != 0; }
EOF

check PS042 'getloadavg() links' <<'EOF'
#include <stdlib.h>
int main(void) { double l[3]; return getloadavg(l, 3); }
EOF

check PS042 'malloc_trim() links' <<'EOF'
#include <malloc.h>
int main(void) { return malloc_trim(0); }
EOF

# ------------------------------------------------------------------- build system -----
check PS027 '-lrt is unnecessary' -lrt <<'EOF'
#include <time.h>
int main(void) { struct timespec t; return clock_gettime(CLOCK_MONOTONIC, &t); }
EOF

check PS027 '-lpthread is unnecessary' -lpthread <<'EOF'
#include <pthread.h>
static void *f(void *a) { return a; }
int main(void) { pthread_t t; return pthread_create(&t, 0, f, 0); }
EOF

check PS031 '-std=c11 hides QNX extensions unless -D_QNX_SOURCE' -std=c11 -D_QNX_SOURCE <<'EOF'
#include <sys/neutrino.h>
int main(void) { rtmask_t m; return ThreadCtl(_NTO_TCTL_RUNMASK, &m); }
EOF

# --------------------------------------------------------------- runtime probe ------ #
# Build and run probe.c once, so the runtime half of the verification lands in one report.
if [ -f "$srcdir/probe.c" ]; then
    if $QCC $TARGET $CFLAGS -o "$WORK/probe" "$srcdir/probe.c" 2>"$WORK/probe.err"; then
        "$WORK/probe" $( [ "$JSON" = 1 ] && echo --json ) > "$WORK/probe.out" 2>&1
        if [ "$JSON" = 1 ]; then cat "$WORK/probe.out"; else cat "$WORK/probe.out"; fi
    else
        printf '%-4s  %-6s  %-46s  -> %s\n' "SKIP" "probe.c" "runtime checks" \
               "$(head -1 "$WORK/probe.err" | cut -c1-140)"
    fi
fi

if [ "$JSON" = 1 ]; then
    printf '{"summary":{"compile_pass":%d,"compile_fail":%d}}\n' "$pass" "$fail"
else
    printf '\n%d compile PASS, %d compile FAIL\n' "$pass" "$fail"
    printf 'PASS on an "absent" rule means the port is easier than PortScout predicted;\n'
    printf 'FAIL on a "present" rule is a real blocker. Record the results in your port notes.\n'
fi
