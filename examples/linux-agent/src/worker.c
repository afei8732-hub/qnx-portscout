/*
 * worker.c — collector threads. Linux-isms: cpu_set_t affinity, prctl(PR_SET_NAME),
 * syscall(SYS_gettid), setpriority() and pthread_yield() (PS009, PS010, PS011, PS014, PS041).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>

#include "agent.h"

static void *worker_main(void *arg)
{
    long id = (long)arg;
    char name[16];

    snprintf(name, sizeof name, "collector-%ld", id);
    prctl(PR_SET_NAME, name);

    pid_t tid = (pid_t)syscall(SYS_gettid);   /* the kernel's thread id, not the pid */
    fprintf(stderr, "collector %ld tid=%d\n", id, (int)tid);

    setpriority(PRIO_PROCESS, 0, 5);          /* be a good citizen, like on Linux */

    while (1) {
        agent_drain_queue();
        pthread_yield();
    }
    return NULL;
}

int worker_pin(int worker_id, int cpu)
{
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);

    pthread_t self = pthread_self();
    if (pthread_setaffinity_np(self, sizeof set, &set) != 0)
        return -1;
    return worker_id;
}

int worker_start(int workers)
{
    for (long i = 0; i < workers; i++) {
        pthread_t t;
        if (pthread_create(&t, NULL, worker_main, (void *)i) != 0)
            return -1;
        pthread_detach(t);
        worker_pin((int)i, (int)(i % 4));
    }
    return 0;
}
