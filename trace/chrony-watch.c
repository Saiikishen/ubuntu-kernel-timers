/* Run in the WSL system distribution. All three chronyc commands are queries. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static int64_t now_ns(clockid_t id)
{
    struct timespec ts;
    if (clock_gettime(id, &ts) != 0) {
        perror("clock_gettime");
        exit(1);
    }
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static int report(const char *kind, const char *command)
{
    char buf[4096];
    int64_t begin = now_ns(CLOCK_MONOTONIC_RAW);
    int64_t wall = now_ns(CLOCK_REALTIME);
    FILE *stream = popen(command, "r");
    if (!stream) {
        perror("chronyc");
        return 1;
    }
    size_t n = fread(buf, 1, sizeof(buf) - 1, stream);
    int failed = ferror(stream) || !feof(stream);
    int status = pclose(stream);
    int64_t end = now_ns(CLOCK_MONOTONIC_RAW);
    if (failed || status || !n) {
        fprintf(stderr, "%s query failed (status %d, bytes %zu)\n", kind, status, n);
        return 1;
    }
    buf[n] = '\0';
    char *cursor = NULL;
    for (char *line = strtok_r(buf, "\n", &cursor); line; line = strtok_r(NULL, "\n", &cursor))
        printf("%" PRId64 "\t%" PRId64 "\t%" PRId64 "\t%s\t%s\n", begin, end, wall, kind, line);
    return fflush(stdout) == EOF;
}

int main(int argc, char **argv)
{
    char *tail = NULL;
    long seconds = argc == 2 ? strtol(argv[1], &tail, 10) : 0;
    if (seconds <= 0 || seconds > 86400 || !tail || *tail) {
        fprintf(stderr, "usage: chrony-watch DURATION_SECONDS (1 to 86400)\n");
        return 2;
    }
    FILE *id = fopen("/proc/sys/kernel/random/boot_id", "r");
    char boot[64];
    if (!id || !fgets(boot, sizeof(boot), id))
        return 1;
    fclose(id);
    printf("# boot_id=%s", boot);
    puts("raw_before_ns\traw_after_ns\trealtime_before_ns\treport\tchronyc_csv");
    int64_t stop = now_ns(CLOCK_MONOTONIC_RAW) + seconds * INT64_C(1000000000);
    do {
        if (report("tracking", "chronyc -n -c tracking") ||
            report("sources", "chronyc -n -c sources") ||
            report("sourcestats", "chronyc -n -c sourcestats"))
            return 1;
        struct timespec delay = {.tv_sec = 1};
        while (nanosleep(&delay, &delay) < 0) {
            if (errno != EINTR)
                return 1;
        }
    } while (now_ns(CLOCK_MONOTONIC_RAW) < stop);
    return 0;
}
