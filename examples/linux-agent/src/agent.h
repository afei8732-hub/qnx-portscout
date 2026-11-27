/* agent.h — shared interfaces for the linux-agent demo corpus. */
#ifndef AGENT_H
#define AGENT_H

#include <stdint.h>
#include <sys/types.h>

struct loop;

struct loop *loop_new(int port);
int   loop_run(struct loop *l);
void  loop_wake(struct loop *l);
void  loop_free(struct loop *l);

int   agent_listen(int port);
void  agent_handle_conn(int fd);
void  agent_drain_queue(void);
void  agent_flush(uint64_t ticks);

int   worker_start(int workers);
int   worker_pin(int worker_id, int cpu);

int   cache_open(const char *path);
int   cache_send(int out_fd, const char *path);
void *cache_scratch(size_t len, int *out_fd);

void  diag_dump_stack(void);
void  diag_crash(const char *reason);

#endif /* AGENT_H */
