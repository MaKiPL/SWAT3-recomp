#ifndef SWAT_HOST_CLOCK_H
#define SWAT_HOST_CLOCK_H

#include <stdint.h>

#if defined(__APPLE__)
#include <mach/mach_time.h>
static inline uint64_t host_ticks(void) { return mach_absolute_time(); }
static inline double host_seconds(uint64_t ticks) {
    mach_timebase_info_data_t info;
    mach_timebase_info(&info);
    return ticks * 1e-9 * info.numer / info.denom;
}
#elif defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
static inline uint64_t host_ticks(void) {
    LARGE_INTEGER ticks;
    QueryPerformanceCounter(&ticks);
    return ticks.QuadPart;
}
static inline double host_seconds(uint64_t ticks) {
    LARGE_INTEGER frequency;
    QueryPerformanceFrequency(&frequency);
    return (double)ticks / frequency.QuadPart;
}
#else
#include <time.h>
static inline uint64_t host_ticks(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}
static inline double host_seconds(uint64_t ticks) { return ticks * 1e-9; }
#endif

#endif
