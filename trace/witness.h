/* A cooperative one-writer x86 guest witness for the QEMU ivshmem-plain BAR. */
#ifndef TIMERLAB_WITNESS_H
#define TIMERLAB_WITNESS_H

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

_Static_assert(__atomic_always_lock_free(sizeof(uint32_t), 0), "requires lock-free 32-bit stores");
static uint32_t *timerlab_page;

static void timerlab_init_error(const char *what)
{
    perror(what);
    exit(EXIT_FAILURE);
}

static unsigned timerlab_pci_id(int directory, const char *field)
{
    int fd = openat(directory, field, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        timerlab_init_error(field);
    FILE *stream = fdopen(fd, "r");
    if (!stream)
        timerlab_init_error("fdopen PCI identity");
    unsigned value;
    if (fscanf(stream, "%x", &value) != 1) {
        fprintf(stderr, "Invalid PCI %s\n", field);
        exit(EXIT_FAILURE);
    }
    fclose(stream);
    return value;
}

/* ivshmem-plain's BAR 2 is RAM shared with the host. Use a fresh zeroed
 * backing per boot. Each flag persists so two arm events may be detected in
 * one host poll while still receiving conservative before/after bounds. */
static void timerlab_witness_init(void)
{
    DIR *devices = opendir("/sys/bus/pci/devices");
    if (!devices) {
        if (errno == ENOENT)
            return;
        timerlab_init_error("open PCI sysfs");
    }
    struct dirent *device;
    while ((device = readdir(devices))) {
        if (device->d_name[0] == '.')
            continue;
        int dir = openat(dirfd(devices), device->d_name, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (dir < 0)
            timerlab_init_error("open PCI device");
        if (timerlab_pci_id(dir, "vendor") == 0x1af4 && timerlab_pci_id(dir, "device") == 0x1110) {
            if (timerlab_page) {
                fprintf(stderr, "Multiple ivshmem devices\n");
                exit(EXIT_FAILURE);
            }
            int fd = openat(dir, "resource2", O_RDWR | O_SYNC | O_CLOEXEC);
            if (fd < 0)
                timerlab_init_error("open ivshmem BAR 2");
            timerlab_page = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            if (timerlab_page == MAP_FAILED)
                timerlab_init_error("mmap ivshmem BAR 2");
            close(fd);
            for (int word = 0; word < 4; ++word) {
                if (__atomic_load_n(&timerlab_page[word], __ATOMIC_SEQ_CST) != 0) {
                    fprintf(stderr, "Shared page contains stale observations\n");
                    exit(EXIT_FAILURE);
                }
            }
        }
        close(dir);
    }
    closedir(devices);
}

static inline void timerlab_witness_ready(void)
{
    if (timerlab_page)
        __atomic_store_n(&timerlab_page[3], 1u, __ATOMIC_SEQ_CST);
}

static inline void timerlab_arm_before(void)
{
    if (timerlab_page)
        __atomic_store_n(&timerlab_page[0], 1u, __ATOMIC_SEQ_CST);
}

static inline void timerlab_arm_after(void)
{
    if (timerlab_page)
        __atomic_store_n(&timerlab_page[1], 1u, __ATOMIC_SEQ_CST);
}

static inline void timerlab_handler_entry(unsigned ordinal)
{
    if (timerlab_page)
        __atomic_store_n(&timerlab_page[2], ordinal, __ATOMIC_SEQ_CST);
}
#endif
