/* Trace one relative, one-second periodic POSIX signal timer on an x86 QEMU guest. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/io.h>
#include "witness.h"
#include <time.h>
#include <unistd.h>

enum { DEBUG_PORT = 0xe9, PINGS = 16, MAX_SAMPLES = 256 };

struct observation {
    int64_t before;
    int64_t after;
    int overrun;
};

static volatile sig_atomic_t received;
static volatile sig_atomic_t expected_signal;
static int trace_fd;
static int sample_pipe[2];

static void fail(const char *what)
{
    perror(what);
    exit(EXIT_FAILURE);
}

/* clock_gettime, write and _exit are async-signal-safe. */
static int64_t mono_ns(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0)
        _exit(101);
    return (int64_t)ts.tv_sec * INT64_C(1000000000) + ts.tv_nsec;
}

static void trace_mark(const char *text, size_t size)
{
    if (write(trace_fd, text, size) != (ssize_t)size)
        _exit(102);
}

#define MARK(text) trace_mark(text "\n", sizeof(text "\n") - 1)

/* The main thread only unmasks the timer signal during sigsuspend. */
static void timer_handler(int signo, siginfo_t *info, void *context)
{
    timerlab_handler_entry((unsigned)expected_signal);
    (void)signo;
    (void)context;
    int saved_errno = errno;
    struct observation obs;
    obs.before = mono_ns();
    outb('W', DEBUG_PORT);
    obs.after = mono_ns();
    MARK("TIMERLAB_WAKE");
    if (info->si_code != SI_TIMER || received)
        _exit(103);
    obs.overrun = info->si_overrun;
    if (write(sample_pipe[1], &obs, sizeof(obs)) != (ssize_t)sizeof(obs))
        _exit(104);
    received = 1;
    errno = saved_errno;
}

static int pin_cpu(void)
{
    cpu_set_t available;
    if (sched_getaffinity(0, sizeof(available), &available) != 0)
        fail("sched_getaffinity");
    int cpu;
    for (cpu = CPU_SETSIZE - 1; cpu >= 0; --cpu)
        if (CPU_ISSET(cpu, &available))
            break;
    if (cpu < 0) {
        fprintf(stderr, "No allowed CPU\n");
        exit(EXIT_FAILURE);
    }
    CPU_ZERO(&available);
    CPU_SET(cpu, &available);
    if (sched_setaffinity(0, sizeof(available), &available) != 0)
        fail("sched_setaffinity");
    return cpu;
}

static void calibration(struct observation pings[PINGS])
{
    /* Space markers so the host can detect TCP/chardev buffering or coalescing. */
    for (int i = 0; i < PINGS; ++i) {
        pings[i].before = mono_ns();
        outb('P', DEBUG_PORT);
        pings[i].after = mono_ns();
        struct timespec pause = { .tv_nsec = 5000000 };
        while (nanosleep(&pause, &pause) != 0)
            if (errno != EINTR)
                fail("calibration nanosleep");
    }
}

static void output(const char *kind, int index, const struct observation *obs, int cpu)
{
    printf("%s\t%d\t%" PRId64 "\t%" PRId64 "\t%d\t%d\t%ld\t%d\n",
           kind, index, obs->before, obs->after, obs->overrun, cpu, (long)getpid(), timerlab_page != NULL);
}

int main(int argc, char **argv)
{
    int count = 15;
    if (argc > 1) {
        char *end;
        long value = strtol(argv[1], &end, 10);
        if (argc != 2 || !*argv[1] || *end || value < 1 || value > MAX_SAMPLES) {
            fprintf(stderr, "Usage: periodic [1..%d]\n", MAX_SAMPLES);
            return EXIT_FAILURE;
        }
        count = (int)value;
    }
    int cpu = pin_cpu();
    timerlab_witness_init();
    const char *path = getenv("TRACE_MARKER");
    trace_fd = open(path ? path : "/sys/kernel/tracing/trace_marker", O_WRONLY | O_CLOEXEC);
    if (trace_fd < 0)
        fail("open trace_marker");
    if (ioperm(DEBUG_PORT, 1, 1) != 0)
        fail("ioperm for QEMU debugcon");
    if (pipe(sample_pipe) != 0)
        fail("pipe");

    const int signo = SIGRTMAX;
    sigset_t signals, wait_mask;
    sigemptyset(&signals);
    sigaddset(&signals, signo);
    if (sigprocmask(SIG_BLOCK, &signals, &wait_mask) != 0)
        fail("sigprocmask");
    sigdelset(&wait_mask, signo);
    struct sigaction action = { .sa_sigaction = timer_handler, .sa_flags = SA_SIGINFO };
    sigemptyset(&action.sa_mask);
    if (sigaction(signo, &action, NULL) != 0)
        fail("sigaction");
    struct sigevent event = { .sigev_notify = SIGEV_SIGNAL, .sigev_signo = signo };
    timer_t timer;
    if (timer_create(CLOCK_MONOTONIC, &event, &timer) != 0)
        fail("timer_create");

    struct observation pre[PINGS] = {0}, post[PINGS] = {0};
    struct observation arm = {0}, wake[MAX_SAMPLES];
    const struct itimerspec interval = { .it_value.tv_sec = 1, .it_interval.tv_sec = 1 };
    timerlab_witness_ready();
    calibration(pre);
    MARK("TIMERLAB_ARM_BEGIN");
    outb('A', DEBUG_PORT);
    arm.before = mono_ns();
    timerlab_arm_before();
    if (timer_settime(timer, 0, &interval, NULL) != 0)
        fail("timer_settime");
    timerlab_arm_after();
    arm.after = mono_ns();
    outb('B', DEBUG_PORT);
    MARK("TIMERLAB_ARM_END");

    for (int i = 0; i < count; ++i) {
        expected_signal = i + 1;
        while (!received)
            if (sigsuspend(&wait_mask) != -1 || errno != EINTR)
                fail("sigsuspend");
        if (read(sample_pipe[0], &wake[i], sizeof(wake[i])) != (ssize_t)sizeof(wake[i]))
            fail("read handler sample");
        received = 0;
    }
    if (timer_delete(timer) != 0)
        fail("timer_delete");
    calibration(post);
    MARK("TIMERLAB_DONE");
    outb('D', DEBUG_PORT);

    puts("kind\tindex\tbefore_ns\tafter_ns\toverrun\tcpu\tpid\tshared_page");
    for (int i = 0; i < PINGS; ++i)
        output("ping-pre", i + 1, &pre[i], cpu);
    output("arm", 0, &arm, cpu);
    int invalid = 0;
    for (int i = 0; i < count; ++i) {
        output("wake", i + 1, &wake[i], cpu);
        if (wake[i].overrun != 0)
            invalid = 1;
    }
    for (int i = 0; i < PINGS; ++i)
        output("ping-post", i + 1, &post[i], cpu);
    if (fflush(stdout) == EOF)
        fail("write probe results");
    if (invalid)
        fprintf(stderr, "Timer signal overruns; exclude run from ordinal deadline comparisons\n");
    return invalid ? EXIT_FAILURE : EXIT_SUCCESS;
}
