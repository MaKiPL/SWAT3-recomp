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

uint32_t dispatch(uint32_t target, void *memory, CPUState *state) {
    GuestFunction function = lookup_guest_function(target);
    if (function) return function(memory, state);
    if (fallback) return fallback(target, memory, state);
    state->fault_eip = target;
    return 0;
}
