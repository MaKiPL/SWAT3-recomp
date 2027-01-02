#ifndef SWAT_CPU_STATE_H
#define SWAT_CPU_STATE_H

#include <stddef.h>
#include <stdint.h>

/* Register order is the existing LLVM word ABI, with an explicit x87 TOP
 * appended for the trace-driven library. st[] stores values bottom to top. */
typedef struct {
    uint32_t gpr[8];
    uint32_t fs_base, fault_eip, fpu_depth, fpu_cw;
    double st[8];
    uint32_t fpu_sw, arena_end, arena_start, fpu_top;
    uint32_t eflags, return_slot;
} CPUState;

_Static_assert(offsetof(CPUState, st) == 12 * 4, "LLVM x87 slot layout");
_Static_assert(offsetof(CPUState, fpu_sw) == 28 * 4, "LLVM x87 status layout");
_Static_assert(offsetof(CPUState, fpu_top) == 31 * 4, "LLVM x87 TOP layout");
_Static_assert(offsetof(CPUState, eflags) == 32 * 4, "LLVM integer flags layout");
_Static_assert(sizeof(CPUState) == 34 * 4, "LLVM CPU state size");

typedef uint32_t (*GuestFunction)(void *, CPUState *);
typedef uint32_t (*GuestFallback)(uint32_t, void *, CPUState *);

void bind_guest_fallback(GuestFallback fallback);
GuestFunction lookup_guest_function(uint32_t target);
uint32_t dispatch(uint32_t target, void *memory, CPUState *state);
uint32_t dispatch_continuation(uint32_t target, void *memory, CPUState *state, uint32_t return_slot);

#endif
