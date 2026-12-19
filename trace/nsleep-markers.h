/* Preserve the original selftest calculations and save the individual observations. */
#include <inttypes.h>
#include <sched.h>
#include <stdint.h>
#include <sys/io.h>
#include <unistd.h>

struct sleep_sample {
    int clock_id, iteration, cpu_begin, cpu_end, rc;
    const char *mode;
    int64_t length, target, clock_start, clock_end;
    int64_t mono_before_s, mono_after_s, mono_before_e, mono_after_e;
};

struct sleep_group {
    int clock_id, count;
    const char *mode;
    int64_t length, start, end, sum, mean;
};

/* Nine clock IDs, five lengths, one support probe and up to twenty sleeps per length. */
static struct sleep_sample sleep_samples[9 * 5 * 21];
static struct sleep_group sleep_groups[9 * 5 * 2];
static size_t sample_count, group_count;

static int64_t sleep_ns(struct timespec value)
{
    return INT64_C(1000000000) * value.tv_sec + value.tv_nsec;
}

static int64_t sleep_mono(void)
{
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value))
        _exit(110);
    return sleep_ns(value);
}

static void sleep_observe_init(void)
{
    if (ioperm(0xe9, 1, 1)) {
        perror("timerlab ioperm");
        exit(110);
    }
    outb('P', 0xe9);
}

static struct sleep_sample *sleep_begin(int clock_id, const char *mode,
                                        int64_t length, int iteration)
{
    if (sample_count >= sizeof(sleep_samples) / sizeof(*sleep_samples))
        _exit(111);
    struct sleep_sample *s = &sleep_samples[sample_count++];
    s->clock_id = clock_id;
    s->mode = mode;
    s->length = length;
    s->iteration = iteration;
    s->cpu_begin = sched_getcpu();
    s->mono_before_s = sleep_mono();
    outb('S', 0xe9);
    s->mono_after_s = sleep_mono();
    return s;
}

static void sleep_end(struct sleep_sample *s, struct timespec start,
                      struct timespec end, struct timespec target, int rc)
{
    s->mono_before_e = sleep_mono();
    outb('E', 0xe9);
    s->mono_after_e = sleep_mono();
    s->cpu_end = sched_getcpu();
    s->clock_start = sleep_ns(start);
    s->clock_end = sleep_ns(end);
    s->target = sleep_ns(target);
    s->rc = rc;
}

static void sleep_group_record(int clock_id, const char *mode, int64_t length,
                               int count, int64_t start, int64_t end,
                               int64_t sum, int64_t mean)
{
    if (group_count >= sizeof(sleep_groups) / sizeof(*sleep_groups))
        _exit(112);
    sleep_groups[group_count++] = (struct sleep_group){
        .clock_id = clock_id, .count = count, .mode = mode, .length = length,
        .start = start, .end = end, .sum = sum, .mean = mean,
    };
}

static void sleep_finish(void)
{
    outb('D', 0xe9);
    FILE *samples = fopen("nsleep-samples.tsv", "wx");
    FILE *groups = fopen("nsleep-groups.tsv", "wx");
    if (!samples || !groups)
        _exit(113);
    fputs("seq\tclock_id\tmode\tlength_ns\titeration\ttarget_ns\tclock_start_ns\tclock_end_ns\t"
          "mono_before_s_ns\tmono_after_s_ns\tmono_before_e_ns\tmono_after_e_ns\tcpu_begin\tcpu_end\trc\n", samples);
    for (size_t i = 0; i < sample_count; ++i) {
        const struct sleep_sample *s = &sleep_samples[i];
        fprintf(samples, "%zu\t%d\t%s\t%" PRId64 "\t%d\t%" PRId64 "\t%" PRId64 "\t%" PRId64
                "\t%" PRId64 "\t%" PRId64 "\t%" PRId64 "\t%" PRId64 "\t%d\t%d\t%d\n",
                i + 1, s->clock_id, s->mode, s->length, s->iteration, s->target,
                s->clock_start, s->clock_end, s->mono_before_s, s->mono_after_s,
                s->mono_before_e, s->mono_after_e, s->cpu_begin, s->cpu_end, s->rc);
    }
    fputs("clock_id\tmode\tlength_ns\tcount\toriginal_start_ns\toriginal_end_ns\t"
          "observed_sum_ns\toriginal_mean_late_ns\n", groups);
    for (size_t i = 0; i < group_count; ++i) {
        const struct sleep_group *g = &sleep_groups[i];
        fprintf(groups, "%d\t%s\t%" PRId64 "\t%d\t%" PRId64 "\t%" PRId64 "\t%" PRId64
                "\t%" PRId64 "\n", g->clock_id, g->mode, g->length, g->count, g->start, g->end,
                g->sum, g->mean);
    }
    if (ferror(samples) || ferror(groups) || fclose(samples) || fclose(groups))
        _exit(114);
}
