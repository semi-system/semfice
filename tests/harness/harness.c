#if defined(__linux__)
#define _GNU_SOURCE
#endif
#include "harness.h"
uint64_t g_checks;

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
void harness_init(void) { SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX); }
guard_buf guard_alloc(size_t min_size) {
    SYSTEM_INFO si;
    GetSystemInfo(&si);
    size_t pg = si.dwPageSize, n = (min_size + pg - 1) / pg * pg;
    uint8_t *p = VirtualAlloc(NULL, n + 2 * pg, MEM_RESERVE, PAGE_NOACCESS);
    if (!p || !VirtualAlloc(p + pg, n, MEM_COMMIT, PAGE_READWRITE)) abort();
    return (guard_buf){ p + pg, n };
}
uint64_t now_ns(void) {
    LARGE_INTEGER c, f;
    QueryPerformanceCounter(&c);
    QueryPerformanceFrequency(&f);
    return (uint64_t)((double)c.QuadPart * 1e9 / (double)f.QuadPart);
}
#else
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
void harness_init(void) {}
guard_buf guard_alloc(size_t min_size) {
    size_t pg = (size_t)sysconf(_SC_PAGESIZE), n = (min_size + pg - 1) / pg * pg;
    uint8_t *p = mmap(NULL, n + 2 * pg, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p + pg, n, PROT_READ | PROT_WRITE)) abort();
    return (guard_buf){ p + pg, n };
}
uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}
#endif

/* splitmix64, hạt giống cố định để test lặp lại được */
uint64_t rng_next(void) {
    static uint64_t s = 0x5EED;
    uint64_t z = (s += 0x9E3779B97F4A7C15u);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9u;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBu;
    return z ^ (z >> 31);
}
