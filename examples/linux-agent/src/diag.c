/*
 * diag.c — diagnostics. Linux-isms: backtrace() from <execinfo.h>, ucontext coroutines,
 * vfork() (PS024, PS025, PS026).
 */
#define _GNU_SOURCE
#include <execinfo.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ucontext.h>
#include <unistd.h>

#include "agent.h"

void diag_dump_stack(void)
{
    void *frames[32];
    int n = backtrace(frames, 32);
    backtrace_symbols_fd(frames, n, fileno(stderr));
}

/* A tiny coroutine, the way portable code did it before fibers: makecontext/swapcontext. */
static ucontext_t main_ctx, co_ctx;
static char co_stack[64 * 1024];

static void co_entry(void)
{
    for (int i = 0; i < 3; i++)
        swapcontext(&co_ctx, &main_ctx);
}

void diag_coroutine_demo(void)
{
    getcontext(&co_ctx);
    co_ctx.uc_stack.ss_sp = co_stack;
    co_ctx.uc_stack.ss_size = sizeof co_stack;
    co_ctx.uc_link = &main_ctx;
    makecontext(&co_ctx, co_entry, 0);

    for (int i = 0; i < 3; i++)
        swapcontext(&main_ctx, &co_ctx);
}

/* Spawn a helper without copying the address space. */
int diag_spawn_helper(char *const argv[])
{
    pid_t pid = vfork();
    if (pid == 0) {
        execv(argv[0], argv);
        _exit(127);
    }
    return pid < 0 ? -1 : 0;
}
