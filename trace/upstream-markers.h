/* Observers for the upstream CLOCK_MONOTONIC relative periodic case only. */
#include <inttypes.h>
#include <sched.h>
#include <sys/io.h>
#include "witness.h"

struct lab_obs {
    int64_t before, after;
    int overrun, cpu;
};

static volatile sig_atomic_t lab_active;
static timer_t lab_timer;
static int lab_trace_fd;
static struct lab_obs lab_pre[16], lab_post[16], lab_arm, lab_wake[5];

static int64_t lab_time(struct timespec t)
{
    return (int64_t)t.tv_sec * INT64_C(1000000000) + t.tv_nsec;
}

static int64_t lab_ns(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t))
        _exit(105);
    return lab_time(t);
}

static void lab_mark(const char *text, size_t size)
{
    if (write(lab_trace_fd, text, size) != (ssize_t)size)
        _exit(106);
}

static void lab_calibrate(struct lab_obs *ping)
{
    for (unsigned i = 0; i < 16; i++) {
        ping[i].before = lab_ns();
        outb('P', 0xe9);
        ping[i].after = lab_ns();
        ping[i].cpu = sched_getcpu();
        struct timespec delay = { .tv_nsec = 5000000 };
        while (nanosleep(&delay, &delay) && errno == EINTR) {}
    }
}

static void lab_begin(timer_t timer)
{
    lab_timer = timer;
    const char *marker = getenv("TRACE_MARKER");
    if (!marker) timerlab_init_error("TRACE_MARKER");
    lab_trace_fd = open(marker, O_CLOEXEC | O_WRONLY);
    if (lab_trace_fd < 0 || ioperm(0xe9, 1, 1))
        timerlab_init_error("prepare timer observation");
    timerlab_witness_init();
    timerlab_witness_ready();
    lab_calibrate(lab_pre);
    lab_arm.cpu = sched_getcpu();
    lab_mark("TIMERLAB_ARM_BEGIN\n", sizeof("TIMERLAB_ARM_BEGIN\n") - 1);
    outb('A', 0xe9);
    lab_active = 1;
}

static void lab_signal(int index, struct timespec upstream_read)
{
    int saved_errno = errno;
    if (index < 0 || index >= 5) _exit(107);
    struct lab_obs *w = &lab_wake[index];
    w->before = lab_time(upstream_read);
    outb('W', 0xe9);
    w->after = lab_ns();
    w->cpu = sched_getcpu();
    w->overrun = timer_getoverrun(lab_timer);
    lab_mark("TIMERLAB_WAKE\n", sizeof("TIMERLAB_WAKE\n") - 1);
    errno = saved_errno;
}

static void lab_row(FILE *f, const char *kind, int index, struct lab_obs value)
{
    fprintf(f, "%s\t%d\t%" PRId64 "\t%" PRId64 "\t%d\t%d\t%ld\t%d\n",
            kind, index, value.before, value.after, value.overrun, value.cpu, (long)getpid(),
            timerlab_page != NULL);
}

static void lab_finish(int count, struct timespec upstream_start, long long max_ns, int early)
{
    if (!lab_active || count != 5) _exit(108);
    lab_active = 0;
    lab_calibrate(lab_post);
    lab_mark("TIMERLAB_DONE\n", sizeof("TIMERLAB_DONE\n") - 1);
    outb('D', 0xe9);
    FILE *f = fopen("probe.tsv", "wx");
    if (!f) timerlab_init_error("probe.tsv");
    fputs("kind\tindex\tbefore_ns\tafter_ns\toverrun\tcpu\tpid\tshared_page\n", f);
    for (int i = 0; i < 16; i++) lab_row(f, "ping-pre", i+1, lab_pre[i]);
    lab_row(f, "arm", 0, lab_arm);
    for (int i = 0; i < count; i++) lab_row(f, "wake", i+1, lab_wake[i]);
    for (int i = 0; i < 16; i++) lab_row(f, "ping-post", i+1, lab_post[i]);
    if (fclose(f)) timerlab_init_error("write probe.tsv");
    f = fopen("upstream-summary.tsv", "wx");
    if (!f) timerlab_init_error("upstream-summary.tsv");
    fprintf(f, "upstream_start_ns\toriginal_max_ns\ttimer_fired_early\tsignal_count\n"
               "%" PRId64 "\t%lld\t%d\t%d\n", lab_time(upstream_start), max_ns, early, count);
    if (fclose(f)) timerlab_init_error("write upstream-summary.tsv");
    for (int i = 0; i < count; i++)
        if (lab_wake[i].overrun != 0) _exit(109);
}
