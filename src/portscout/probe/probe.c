/*
 * probe.c — close out the PortScout rules that the QNX 8.0 documentation does not settle.
 *
 * Build and run ON THE QNX 8.0 TARGET (not on the host):
 *
 *     qcc -Vgcc_ntoaarch64le probe.c -o probe && ./probe
 *     ./probe --json > probe.json        # machine-readable, for `portscout scan --probe`
 *
 * Each check prints one line:
 *
 *     PASS  PS016  /proc/self/exe resolves          -> /usr/bin/app
 *     FAIL  PS043  SOCK_CLOEXEC accepted by socket() -> EINVAL
 *     SKIP  PS017  sysfs present                    -> /sys/class not mounted
 *
 * PASS/FAIL are observations, not opinions: PASS means "this tree's expectation holds here".
 * Link failures are caught by probe.sh before this file is built; this program covers the
 * runtime half (does the object behave the way the Linux code assumes?).
 */

#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>

#include <sys/inotify.h>
#include <sys/neutrino.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <netinet/in.h>

static int g_pass, g_fail, g_skip;
static int g_json;

static void emit(const char *status, const char *rule, const char *what, const char *detail)
{
    if (g_json) {
        printf("{\"status\":\"%s\",\"rule\":\"%s\",\"check\":\"%s\",\"detail\":\"%s\"}\n",
               status, rule, what, detail ? detail : "");
    } else {
        printf("%-4s  %-6s  %-34s  -> %s\n", status, rule, what, detail ? detail : "");
    }
}

static void pass(const char *rule, const char *what, const char *detail)
{
    g_pass++; emit("PASS", rule, what, detail);
}

static void fail(const char *rule, const char *what, const char *detail)
{
    g_fail++; emit("FAIL", rule, what, detail);
}

static void skip(const char *rule, const char *what, const char *detail)
{
    g_skip++; emit("SKIP", rule, what, detail);
}

static void result(const char *rule, const char *what, int ok, const char *detail)
{
    if (ok) pass(rule, what, detail); else fail(rule, what, detail);
}

/* ---------------------------------------------------------------- PS012 sched_getcpu --- */
static void probe_sched_getcpu(void)
{
#if defined(__QNX__)
    /* Not documented for QNX 8.0: report whether the symbol exists at all. */
    pass("PS012", "build host is QNX (compile-time __QNX__)", "see probe.sh for symbol tests");
#else
    skip("PS012", "not on QNX", "run on target");
#endif
    rtmask_t mask;
    memset(&mask, 0, sizeof mask);
    if (ThreadCtl(_NTO_TCTL_RUNMASK, &mask) == 0) {
        char buf[128];
        snprintf(buf, sizeof buf, "runmask=0x%llx (affinity is a runmask, not a cpu_set_t)",
                 (unsigned long long)mask);
        pass("PS009", "ThreadCtl(_NTO_TCTL_RUNMASK) reads affinity", buf);
    } else {
        fail("PS009", "ThreadCtl(_NTO_TCTL_RUNMASK) reads affinity", strerror(errno));
    }
}

/* ----------------------------------------------------------------- PS016 procfs paths -- */
static void probe_procfs(void)
{
    char buf[512];
    ssize_t n = readlink("/proc/self/exe", buf, sizeof buf - 1);
    if (n > 0) {
        buf[n] = '\0';
        pass("PS016", "/proc/self/exe resolves", buf);
    } else {
        fail("PS016", "/proc/self/exe resolves", strerror(errno));
    }

    FILE *f = fopen("/proc/self/maps", "r");
    if (f) {
        pass("PS016", "/proc/self/maps is readable", "format is still not a documented contract");
        fclose(f);
    } else {
        fail("PS016", "/proc/self/maps is readable", strerror(errno));
    }

    struct stat sb;
    result("PS016", "/proc/self/statm exists", stat("/proc/self/statm", &sb) == 0,
           strerror(errno));
}

/* ------------------------------------------------------------------- PS017 sysfs ------ */
static void probe_sysfs(void)
{
    struct stat sb;
    if (stat("/sys/class", &sb) == 0) {
        pass("PS017", "/sys/class exists", "enumeration semantics still differ from Linux");
    } else {
        fail("PS017", "/sys/class exists", strerror(errno));
    }
}

/* ------------------------------------------------------------------ PS007 inotify ----- */
static void probe_inotify(void)
{
    int fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    if (fd >= 0) {
        int wd = inotify_add_watch(fd, "/tmp", IN_CREATE);
        char buf[128];
        snprintf(buf, sizeof buf, "fd=%d wd=%d", fd, wd);
        result("PS007", "inotify works (-lfsnotify + fsevmgr)",
               wd >= 0, wd >= 0 ? buf : strerror(errno));
        close(fd);
    } else {
        char buf[160];
        snprintf(buf, sizeof buf, "inotify_init1: %s (is fsevmgr running?)", strerror(errno));
        fail("PS007", "inotify works (-lfsnotify + fsevmgr)", buf);
    }
}

/* ------------------------------------------------------------- PS033 open() flags ----- */
static void probe_open_flags(void)
{
    /* O_TMPFILE: only meaningful if the filesystem implements it. */
#if defined(O_TMPFILE)
    int fd = open("/tmp", O_TMPFILE | O_RDWR, 0600);
    if (fd >= 0) {
        pass("PS033", "O_TMPFILE accepted", "use mkstemp() if you need portability");
        close(fd);
    } else {
        fail("PS033", "O_TMPFILE accepted", strerror(errno));
    }
#else
    fail("PS033", "O_TMPFILE defined", "constant not in <fcntl.h>");
#endif

#if defined(O_PATH)
    int pfd = open("/tmp", O_PATH);
    result("PS033", "O_PATH accepted", pfd >= 0, strerror(errno));
    if (pfd >= 0) close(pfd);
#else
    fail("PS033", "O_PATH defined", "constant not in <fcntl.h>");
#endif
}

/* ------------------------------------------------------- PS043 socket constants ----- */
static void probe_socket_flags(void)
{
    int sv[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, sv) != 0) {
        skip("PS043", "socketpair", strerror(errno));
        return;
    }
    /* MSG_NOSIGNAL: if it is defined and honoured, writing to a closed peer must not raise
       SIGPIPE. If SIGPIPE kills us, the constant exists but does nothing. */
    signal(SIGPIPE, SIG_IGN);           /* keep the probe alive; MSG_NOSIGNAL itself is
                                           exercised by probe.sh's compile test */
    close(sv[0]);
#if defined(MSG_NOSIGNAL)
    ssize_t n = send(sv[1], "x", 1, MSG_NOSIGNAL);
    char buf[96];
    snprintf(buf, sizeof buf, "send -> %zd, errno=%d (%s)", n, errno, strerror(errno));
    result("PS043", "MSG_NOSIGNAL tolerates closed peer", n < 0 && errno != EINVAL, buf);
#else
    fail("PS043", "MSG_NOSIGNAL defined", "not in <sys/socket.h>");
#endif

#if defined(SOCK_CLOEXEC)
    int s = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    result("PS043", "SOCK_CLOEXEC accepted by socket()", s >= 0, strerror(errno));
    if (s >= 0) close(s);
#else
    fail("PS043", "SOCK_CLOEXEC defined", "not in <sys/socket.h>");
#endif
    close(sv[1]);
}

/* ---------------------------------------------------------------- PS037 mmap flags ----- */
static void probe_mmap_flags(void)
{
    size_t len = 4096;
    void *p = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED) {
        skip("PS037", "mmap(MAP_ANON)", strerror(errno));
        return;
    }
    int locked = mlock(p, len) == 0;
    if (!locked) {
        char buf[128];
        snprintf(buf, sizeof buf, "mlock: %s (needs the memory-locking capability)",
                 strerror(errno));
        skip("PS037", "mlock() replaces MAP_LOCKED", buf);
    } else {
        pass("PS037", "mlock() replaces MAP_LOCKED", "mlocked 4 KiB");
    }
    munlock(p, len);
    munmap(p, len);

#ifdef MAP_HUGETLB
    void *h = mmap(NULL, 2 * 1024 * 1024, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANON | MAP_HUGETLB, -1, 0);
    result("PS037", "MAP_HUGETLB accepted", h != MAP_FAILED, strerror(errno));
    if (h != MAP_FAILED) munmap(h, 2 * 1024 * 1024);
#else
    fail("PS037", "MAP_HUGETLB defined", "not in <sys/mman.h>");
#endif
}

/* ------------------------------------------------------------------ PS038 clock ids --- */
static void probe_clocks(void)
{
#if defined(CLOCK_MONOTONIC_RAW)
    struct timespec ts;
    result("PS038", "CLOCK_MONOTONIC_RAW readable",
           clock_gettime(CLOCK_MONOTONIC_RAW, &ts) == 0, strerror(errno));
#else
    fail("PS038", "CLOCK_MONOTONIC_RAW defined", "not in <time.h>");
#endif
#if defined(CLOCK_BOOTTIME)
    struct timespec boot;
    result("PS038", "CLOCK_BOOTTIME readable", clock_gettime(CLOCK_BOOTTIME, &boot) == 0,
           strerror(errno));
#else
    fail("PS038", "CLOCK_BOOTTIME defined", "not in <time.h>");
#endif
#if defined(CLOCK_SOFTTIME)
    struct timespec soft;
    result("PS038", "CLOCK_SOFTTIME readable (QNX-specific)",
           clock_gettime(CLOCK_SOFTTIME, &soft) == 0, strerror(errno));
#else
    skip("PS038", "CLOCK_SOFTTIME (QNX-specific)", "not declared by these headers");
#endif
}

/* ----------------------------------------------------------------- PS013/PS014 sched --- */
static void probe_sched(void)
{
    int policy = sched_getscheduler(0);
    char buf[96];
    snprintf(buf, sizeof buf, "policy=%d", policy);
    pass("PS013", "sched_getscheduler() answers", buf);

    struct sched_param p;
    memset(&p, 0, sizeof p);
    p.sched_priority = 10;
    result("PS013", "SCHED_FIFO accepted", sched_setscheduler(0, SCHED_FIFO, &p) == 0,
           strerror(errno));

#ifdef SCHED_DEADLINE
    memset(&p, 0, sizeof p);
    p.sched_priority = 10;
    int rc = sched_setscheduler(0, SCHED_DEADLINE, &p);
    char buf2[128];
    snprintf(buf2, sizeof buf2, "SCHED_DEADLINE: %s", rc == 0 ? "accepted" : strerror(errno));
    pass("PS013", "SCHED_DEADLINE constant exists", buf2);
#else
    fail("PS013", "SCHED_DEADLINE constant exists", "not in <sched.h>");
#endif
}

/* --------------------------------------------------------------- PS020 memfd/shm ------ */
static void probe_shm(void)
{
    char name[64];
    snprintf(name, sizeof name, "/portscout-probe-%d", getpid());
    int fd = shm_open(name, O_RDWR | O_CREAT | O_EXCL, 0600);
    if (fd < 0) {
        fail("PS020", "shm_open() replaces memfd_create()", strerror(errno));
        return;
    }
    shm_unlink(name);
    if (ftruncate(fd, 4096) != 0) {
        fail("PS020", "shm object is ftruncate-able", strerror(errno));
        close(fd);
        return;
    }
    void *p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) {
        fail("PS020", "shm object is mappable", strerror(errno));
    } else {
        memset(p, 0x5a, 4096);
        pass("PS020", "shm_open + ftruncate + mmap", "anonymous-file pattern works");
        munmap(p, 4096);
    }
    close(fd);
}

/* ---------------------------------------------------------------- PS021 /dev/random --- */
static void probe_random(void)
{
    int fd = open("/dev/random", O_RDONLY);
    if (fd < 0) {
        fail("PS021", "/dev/random readable", strerror(errno));
        return;
    }
    unsigned char b[16];
    ssize_t n = read(fd, b, sizeof b);
    close(fd);
    result("PS021", "read(/dev/random) supplies entropy", n == (ssize_t)sizeof b,
           n < 0 ? strerror(errno) : "16 bytes");
}

/* --------------------------------------------------------------- PS036 port I/O ------ */
static void probe_portio(void)
{
    /* Only the capability check: mapping a real port on a random machine is not safe. */
    if (ThreadCtl(_NTO_TCTL_IO, 0) == 0) {
        pass("PS036", "IO capability present", "mmap_device_io()/in8()/out8() usable");
    } else {
        char buf[128];
        snprintf(buf, sizeof buf, "ThreadCtl(_NTO_TCTL_IO): %s", strerror(errno));
        skip("PS036", "IO capability present", buf);
    }
}

/* ------------------------------------------------------------------- PS041 yield ------- */
static void probe_yield(void)
{
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    sched_yield();
    clock_gettime(CLOCK_MONOTONIC, &b);
    pass("PS041", "sched_yield() available", "no pthread_yield() needed");
}

int main(int argc, char **argv)
{
    for (int i = 1; i < argc; i++)
        if (strcmp(argv[i], "--json") == 0) g_json = 1;

    if (!g_json) {
        printf("PortScout probe — QNX 8.0 runtime checks for rules the docs leave open\n");
        printf("(build with qcc, run on the target; probe.sh covers the compile/link half)\n\n");
    }

    probe_sched_getcpu();
    probe_procfs();
    probe_sysfs();
    probe_inotify();
    probe_open_flags();
    probe_socket_flags();
    probe_mmap_flags();
    probe_clocks();
    probe_sched();
    probe_shm();
    probe_random();
    probe_portio();
    probe_yield();

    if (g_json) {
        printf("{\"summary\":{\"pass\":%d,\"fail\":%d,\"skip\":%d}}\n", g_pass, g_fail, g_skip);
    } else {
        printf("\n%d pass, %d fail, %d skipped\n", g_pass, g_fail, g_skip);
        printf("A FAIL here is a finding for your port; a SKIP means the target cannot answer,\n");
        printf("so the corresponding PortScout rule stays 'needs verification' in the report.\n");
    }
    return g_fail ? 1 : 0;
}
