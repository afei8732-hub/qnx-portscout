/*
 * net_loop.c — the event loop of "linux-agent", a small telemetry daemon.
 *
 * Written the way a Linux daemon usually is: one epoll set, an eventfd to wake it from
 * another thread, a timerfd for the flush tick, and a signalfd for orderly shutdown. Every
 * one of those four is a PortScout hazard on QNX 8.0 (PS001–PS006) — which is exactly why
 * this example exists: it is the shape of the port, not a bug in it.
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <sys/signalfd.h>
#include <sys/timerfd.h>
#include <sys/socket.h>

#include "agent.h"

#define MAX_EVENTS 64
#define FLUSH_MS   500

struct loop {
    int epfd;
    int wake_fd;
    int tick_fd;
    int sig_fd;
    int listen_fd;
};

static int set_nonblock(int fd)
{
    int flags = fcntl(fd, F_GETFL, 0);
    return fcntl(fd, F_SETFL, flags | O_NONBLOCK);
}

struct loop *loop_new(int port)
{
    struct loop *l = calloc(1, sizeof *l);
    if (l == NULL)
        return NULL;

    l->epfd = epoll_create1(EPOLL_CLOEXEC);
    if (l->epfd < 0)
        goto fail;

    /* wake the loop from the collector thread */
    l->wake_fd = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
    if (l->wake_fd < 0)
        goto fail;

    /* periodic flush */
    l->tick_fd = timerfd_create(CLOCK_MONOTONIC, TFD_NONBLOCK | TFD_CLOEXEC);
    struct itimerspec its = {
        .it_interval = { .tv_sec = 0, .tv_nsec = FLUSH_MS * 1000000L },
        .it_value    = { .tv_sec = 0, .tv_nsec = FLUSH_MS * 1000000L },
    };
    if (l->tick_fd < 0 || timerfd_settime(l->tick_fd, 0, &its, NULL) < 0)
        goto fail;

    /* orderly shutdown without a signal handler */
    sigset_t mask;
    sigemptyset(&mask);
    sigaddset(&mask, SIGTERM);
    sigaddset(&mask, SIGINT);
    if (sigprocmask(SIG_BLOCK, &mask, NULL) < 0)
        goto fail;
    l->sig_fd = signalfd(-1, &mask, SFD_NONBLOCK | SFD_CLOEXEC);
    if (l->sig_fd < 0)
        goto fail;

    l->listen_fd = agent_listen(port);
    if (l->listen_fd < 0)
        goto fail;

    struct epoll_event ev = { .events = EPOLLIN };
    ev.data.fd = l->wake_fd; epoll_ctl(l->epfd, EPOLL_CTL_ADD, l->wake_fd, &ev);
    ev.data.fd = l->tick_fd; epoll_ctl(l->epfd, EPOLL_CTL_ADD, l->tick_fd, &ev);
    ev.data.fd = l->sig_fd;  epoll_ctl(l->epfd, EPOLL_CTL_ADD, l->sig_fd, &ev);
    ev.data.fd = l->listen_fd; epoll_ctl(l->epfd, EPOLL_CTL_ADD, l->listen_fd, &ev);

    set_nonblock(l->listen_fd);
    return l;

fail:
    loop_free(l);
    return NULL;
}

/* Called from the collector thread: the eventfd is the "please wake up" channel. */
void loop_wake(struct loop *l)
{
    uint64_t one = 1;
    ssize_t n = write(l->wake_fd, &one, sizeof one);
    (void)n;
}

int loop_run(struct loop *l)
{
    struct epoll_event events[MAX_EVENTS];

    for (;;) {
        int n = epoll_wait(l->epfd, events, MAX_EVENTS, -1);
        if (n < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }

        for (int i = 0; i < n; i++) {
            int fd = events[i].data.fd;

            if (fd == l->wake_fd) {
                uint64_t drained;
                while (read(l->wake_fd, &drained, sizeof drained) > 0)
                    ;
                agent_drain_queue();
            } else if (fd == l->tick_fd) {
                uint64_t ticks;
                if (read(l->tick_fd, &ticks, sizeof ticks) > 0)
                    agent_flush(ticks);
            } else if (fd == l->sig_fd) {
                struct signalfd_siginfo si;
                if (read(l->sig_fd, &si, sizeof si) == sizeof si)
                    return 0;               /* asked to stop */
            } else if (fd == l->listen_fd) {
                int c = accept4(l->listen_fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
                if (c >= 0)
                    agent_handle_conn(c);
            }
        }
    }
}

void loop_free(struct loop *l)
{
    if (l == NULL)
        return;
    if (l->listen_fd > 0) close(l->listen_fd);
    if (l->sig_fd > 0)    close(l->sig_fd);
    if (l->tick_fd > 0)   close(l->tick_fd);
    if (l->wake_fd > 0)   close(l->wake_fd);
    if (l->epfd > 0)      close(l->epfd);
    free(l);
}
