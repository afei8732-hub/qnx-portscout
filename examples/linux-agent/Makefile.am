bin_PROGRAMS = agent

agent_SOURCES = src/main.c src/net_loop.c src/worker.c src/filecache.c src/diag.c
agent_CPPFLAGS = -I$(srcdir)/src -D_GNU_SOURCE
# The usual Linux link line. Note -march=native: this tree is never cross-compiled today.
agent_CFLAGS = -O2 -g -std=gnu11 -march=native -Wall -Wextra
agent_LDADD = -lpthread -lrt -ldl
