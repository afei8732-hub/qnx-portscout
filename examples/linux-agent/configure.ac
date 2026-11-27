AC_INIT([linux-agent], [0.3.1], [dev@example.invalid])
AM_INIT_AUTOMAKE([foreign subdir-objects])
AC_PROG_CC
AC_PROG_CXX
AC_USE_SYSTEM_EXTENSIONS

# Epoll is required on Linux; the fallback is poll().
AC_CHECK_HEADERS([sys/epoll.h sys/eventfd.h sys/timerfd.h sys/signalfd.h])
AC_CHECK_FUNCS([epoll_create1 epoll_wait eventfd timerfd_create signalfd sendfile memfd_create])

# Does the libc provide a monotonic clock that ignores suspend?
AC_TRY_RUN([
#include <time.h>
int main(void) { struct timespec t; return clock_gettime(CLOCK_BOOTTIME, &t); }
], [have_boottime=yes], [have_boottime=no], [have_boottime=unknown])

# Worker threads: how many CPUs can we pin to?
AC_TRY_RUN([
#include <unistd.h>
int main(void) { return sysconf(_SC_NPROCESSORS_ONLN); }
], [ncpu=$?], [ncpu=1], [ncpu=1])

AC_CHECK_LIB([socket], [socket])
AC_CHECK_LIB([fsnotify], [inotify_init1])

AC_CONFIG_FILES([Makefile])
AC_OUTPUT
