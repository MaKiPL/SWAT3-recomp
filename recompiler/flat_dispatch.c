#include "cpu_state.h"

/* Read-only generated table. Sparse slots are zero-initialized by C. */
extern GuestFunction const swat_guest_functions[];
extern const uint32_t swat_text_base, swat_text_size;
static GuestFallback fallback;

void bind_guest_fallback(GuestFallback function) {
    fallback = function;
}

GuestFunction lookup_guest_function(uint32_t target) {
    const uint32_t offset = target - swat_text_base;
    return offset < swat_text_size ? swat_guest_functions[offset] : NULL;
}

static uint32_t fallback_target(uint32_t target, void *memory, CPUState *state) {
    if (fallback) {
        uint32_t resume = fallback(target, memory, state);
        if (resume && !state->fault_eip) return resume;
    }
    if (!state->fault_eip) state->fault_eip = target;
    return 0;
}

uint32_t dispatch(uint32_t target, void *memory, CPUState *state) {
    GuestFunction function = lookup_guest_function(target);
    return function ? function(memory, state) : fallback_target(target,memory,state);
}

uint32_t dispatch_continuation(uint32_t target, void *memory, CPUState *state, uint32_t return_slot) {
    state->return_slot=return_slot;
    uint32_t next=fallback_target(target,memory,state);
    state->return_slot=0;
    return next;
}
