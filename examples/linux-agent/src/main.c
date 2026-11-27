/* main.c — wires the agent together.
 *
 * PortScout's scanner reads comments, and this one deliberately mentions epoll_wait() and
 * sendfile() without calling them: a finding for those two here would be a false positive.
 */
#include <stdio.h>
#include <stdlib.h>

#include "agent.h"

int main(int argc, char **argv)
{
    int port = argc > 1 ? atoi(argv[1]) : 7777;

    struct loop *l = loop_new(port);
    if (l == NULL) {
        perror("loop_new");
        return 1;
    }

    if (worker_start(2) != 0)
        perror("worker_start");

    int rc = loop_run(l);
    loop_free(l);
    return rc == 0 ? 0 : 1;
}
