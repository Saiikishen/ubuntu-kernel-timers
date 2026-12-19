/* Timestamp only writes to QEMU's dedicated port-E9 chardev logfile. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static ssize_t (*next_write)(int, const void *, size_t);
static struct stat marker_file;
static int stamp_fd = -1;
static long long raw_ns(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC_RAW, &t)) _exit(115);
    return (long long)t.tv_sec * 1000000000 + t.tv_nsec;
}

__attribute__((constructor)) static void initialize(void)
{
    const char *port = getenv("TIMERLAB_PORT_FILE");
    const char *stamps = getenv("TIMERLAB_STAMPS");
    next_write = dlsym(RTLD_NEXT, "write");
    if (!next_write || !port || !stamps || stat(port, &marker_file)) _exit(116);
    stamp_fd = open(stamps, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0644);
    const char header[] = "marker\tbefore_ns\tafter_ns\n";
    if (stamp_fd < 0 || next_write(stamp_fd, header, sizeof header - 1) != sizeof header - 1)
        _exit(117);
}

ssize_t write(int fd, const void *buf, size_t n)
{
    /* The dynamic loader can write before this library's constructor. */
    if (!next_write) return syscall(SYS_write, fd, buf, n);
    struct stat info;
    if (stamp_fd < 0 || n != 1 || fstat(fd, &info) ||
        info.st_ino != marker_file.st_ino || info.st_dev != marker_file.st_dev)
        return next_write(fd, buf, n);
    long long before = raw_ns();
    ssize_t written = next_write(fd, buf, n);
    int saved_errno = errno;
    long long after = raw_ns();
    if (written == 1) {
        char line[96];
        int size = snprintf(line, sizeof line, "%c\t%lld\t%lld\n",
                            *(const unsigned char *)buf, before, after);
        if (next_write(stamp_fd, line, size) != size) _exit(118);
    }
    errno = saved_errno;
    return written;
}
