#include <stdint.h>

typedef uint32_t U;
typedef U (*fn)(U);
typedef U (*Routine)(void *, U *);
typedef Routine (*NativeLookup)(U);

static fn callback;
static NativeLookup native_lookup;

void bind_start(fn f) {
    callback = f;
}

void bind_native_lookup(NativeLookup lookup) {
    native_lookup = lookup;
}

U dispatch(U target, void *memory, U *registers) {
    if (native_lookup && registers[10] == 0 && registers[11] == 0x37f) {
        Routine routine = native_lookup(target);
        if (routine) return routine(memory, registers);
    }
    return callback(target);
}
