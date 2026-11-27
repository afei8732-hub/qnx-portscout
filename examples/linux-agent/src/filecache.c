/*
 * filecache.c — disk-side helpers. Linux-isms: sendfile(), memfd_create(), getrandom(),
 * qsort_r() with a context argument, /proc/self/statm, statx() (PS015, PS020, PS021, PS022,
 * PS016, PS035).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <sys/mman.h>
#include <sys/random.h>
#include <sys/sendfile.h>
#include <sys/stat.h>

#include "agent.h"

int cache_open(const char *path)
{
    struct statx stx;
    if (statx(AT_FDCWD, path, 0, STATX_SIZE, &stx) != 0)
        return -1;
    return open(path, O_RDONLY | O_CLOEXEC);
}

/* Push a file to a socket the Linux way: one syscall, no user-space copy. */
int cache_send(int out_fd, const char *path)
{
    int in = cache_open(path);
    if (in < 0)
        return -1;

    off_t off = 0;
    while (sendfile(out_fd, in, &off, 1 << 20) > 0)
        ;
    close(in);
    return 0;
}

/* Anonymous scratch buffer that can be handed to another process by descriptor. */
void *cache_scratch(size_t len, int *out_fd)
{
    int fd = memfd_create("agent-scratch", MFD_CLOEXEC);
    if (fd < 0)
        return NULL;
    if (ftruncate(fd, (off_t)len) != 0) {
        close(fd);
        return NULL;
    }
    void *p = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) {
        close(fd);
        return NULL;
    }
    getrandom(p, len, 0);          /* fill with entropy without opening /dev/urandom */
    *out_fd = fd;
    return p;
}

/* Read our own RSS out of procfs — the classic Linux shortcut. */
long cache_rss_pages(void)
{
    long size = 0, resident = 0;
    FILE *f = fopen("/proc/self/statm", "r");
    if (f == NULL)
        return -1;
    if (fscanf(f, "%ld %ld", &size, &resident) != 2)
        resident = -1;
    fclose(f);
    return resident;
}

struct sample { uint64_t ts; unsigned weight; };

static int by_ts(const void *a, const void *b, void *ctx)
{
    const struct sample *x = a, *y = b;
    (void)ctx;
    return (x->ts > y->ts) - (x->ts < y->ts);
}

void cache_sort(struct sample *v, size_t n)
{
    qsort_r(v, n, sizeof *v, by_ts, NULL);
}
