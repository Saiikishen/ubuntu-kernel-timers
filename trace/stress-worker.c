/* Bounded, guest-local load for the paired one-shot timer experiment. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum { THREADS = 2, ITERATIONS = 65536, MEMORY = 96 << 20, FILE_SIZE = 8 << 20, BLOCK = 4096 };
static enum { CPU, MEM, IO } profile;
static atomic_int stop;
static pthread_barrier_t phase;

struct worker {
    uint64_t work, cpu_ns;
    volatile uint64_t checksum;
};

static void fail(const char *message)
{
    fprintf(stderr, "stress-worker: %s\n", message);
    _Exit(EXIT_FAILURE);
}

static uint64_t now(clockid_t clock)
{
    struct timespec t;
    if (clock_gettime(clock, &t))
        fail("clock read failed");
    return (uint64_t)t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static void rendezvous(void)
{
    int rc = pthread_barrier_wait(&phase);
    if (rc && rc != PTHREAD_BARRIER_SERIAL_THREAD)
        fail("barrier failed");
}

static void *run(void *arg)
{
    struct worker *w = arg;
    volatile uint64_t *memory = NULL;
    int fd = -1;
    unsigned char data[BLOCK] = {0}, check[BLOCK];
    if (profile == MEM) {
        memory = calloc(1, MEMORY);
        if (!memory)
            fail("cannot allocate working set");
    } else if (profile == IO) {
        char path[] = "/dev/shm/timerlab.XXXXXX";
        fd = mkstemp(path);
        if (fd < 0 || unlink(path))
            fail("cannot create anonymous tmpfs file");
    }

    uint64_t cpu_start = 0, units;
    int warmed = 0;
    do {
        if (profile == CPU) {
            uint64_t x = w->checksum;
            for (int i = 0; i < ITERATIONS; ++i)
                x = (x ^ (x >> 27)) * UINT64_C(6364136223846793005) + 1;
            w->checksum = x;
            units = ITERATIONS;
        } else if (profile == MEM) {
            /* Touch one word on each cache line. Count span, not bus traffic. */
            for (size_t i = 0; i < MEMORY / sizeof(*memory); i += 64 / sizeof(*memory))
                memory[i]++;
            units = MEMORY;
        } else {
            for (off_t pos = 0; pos < FILE_SIZE; pos += BLOCK) {
                data[0]++;
                if (pwrite(fd, data, BLOCK, pos) != BLOCK ||
                    pread(fd, check, BLOCK, pos) != BLOCK || memcmp(data, check, BLOCK))
                    fail("tmpfs I/O failed");
            }
            units = 2 * FILE_SIZE;
        }
        if (!warmed) {
            /* Finish one whole pass before readiness. Exclude it from totals. */
            rendezvous();
            rendezvous();
            cpu_start = now(CLOCK_THREAD_CPUTIME_ID);
            warmed = 1;
        } else {
            w->work += units;
        }
    } while (!atomic_load(&stop));
    w->cpu_ns = now(CLOCK_THREAD_CPUTIME_ID) - cpu_start;
    free((void *)memory);
    if (fd >= 0 && close(fd))
        fail("tmpfs close failed");
    return NULL;
}

int main(int argc, char **argv)
{
    if (argc != 4)
        fail("expected PROFILE READY_PATH OUTPUT_PATH");
    if (!strcmp(argv[1], "cpu"))
        profile = CPU;
    else if (!strcmp(argv[1], "memory"))
        profile = MEM;
    else if (!strcmp(argv[1], "io"))
        profile = IO;
    else
        fail("unknown profile");

    /* Workers inherit the blocked stop signal. Only the coordinator consumes it. */
    sigset_t signals, pending;
    sigemptyset(&signals);
    sigaddset(&signals, SIGTERM);
    if (signal(SIGALRM, SIG_DFL) == SIG_ERR ||
        pthread_sigmask(SIG_SETMASK, &signals, NULL) ||
        pthread_barrier_init(&phase, NULL, THREADS + 1))
        fail("cannot initialize workers");
    alarm(75);
    uint64_t start = now(CLOCK_MONOTONIC);
    pthread_t threads[THREADS];
    struct worker w[THREADS] = {0};
    for (int i = 0; i < THREADS; ++i)
        if (pthread_create(&threads[i], NULL, run, &w[i]))
            fail("thread creation failed");
    rendezvous();
    if (sigpending(&pending) || sigismember(&pending, SIGTERM))
        fail("stopped before warm-up finished");
    uint64_t ready = now(CLOCK_MONOTONIC);
    rendezvous();
    int marker = open(argv[2], O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (marker < 0 || close(marker))
        fail("cannot mark readiness");
    int signo;
    if (sigwait(&signals, &signo) || signo != SIGTERM)
        fail("stop wait failed");
    atomic_store(&stop, 1);
    for (int i = 0; i < THREADS; ++i)
        if (pthread_join(threads[i], NULL) || !w[i].work || !w[i].cpu_ns)
            fail("incomplete worker");
    uint64_t end = now(CLOCK_MONOTONIC);
    FILE *out = fopen(argv[3], "wx");
    if (!out)
        fail("cannot create counters");
    int rc = fprintf(out, "profile=%s\nworkers=%d\nstart_ns=%" PRIu64 "\nready_ns=%" PRIu64
                     "\nstop_ns=%" PRIu64 "\nwork0=%" PRIu64 "\nwork1=%" PRIu64 "\ncpu_ns=%" PRIu64 "\n",
                     argv[1], THREADS, start, ready, end, w[0].work, w[1].work, w[0].cpu_ns + w[1].cpu_ns);
    if (fclose(out) || rc < 0) {
        unlink(argv[3]);
        fail("cannot write counters");
    }
    return 0;
}
