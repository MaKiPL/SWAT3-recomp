#include <stdint.h>
#include <unicorn/unicorn.h>

typedef uint32_t (*leaf_function)(uint8_t *, uint32_t *);
typedef struct {
    uint8_t *memory;
    uint32_t fs;
    leaf_function native;
} Leaf;

static const int registers[] = {
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX,
    UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI,
};
enum { GPR_COUNT = sizeof(registers) / sizeof(*registers) };

static void call_leaf(uc_engine *cpu, uint64_t address, uint32_t size, void *data) {
    const Leaf *leaf = data;
    uint32_t state[31] = {0};
    void *values[GPR_COUNT];
    for (unsigned i = 0; i < GPR_COUNT; ++i) values[i] = &state[i];
    if (uc_reg_read_batch(cpu, registers, values, GPR_COUNT)) {
        uc_emu_stop(cpu);
        return;
    }
    state[8] = leaf->fs;
    uint32_t next = leaf->native(leaf->memory, state);
    if (!next || state[9] ||
        uc_reg_write_batch(cpu, registers, values, GPR_COUNT) ||
        uc_reg_write(cpu, UC_X86_REG_EIP, &next)) {
        uc_emu_stop(cpu);
    }
}

int attach_leaf(uc_engine *cpu, uc_hook *hook, uint64_t address, Leaf *leaf) {
    if (!leaf || !leaf->memory || !leaf->native) return UC_ERR_ARG;
    return uc_hook_add(cpu, hook, UC_HOOK_CODE, call_leaf, leaf, address, address);
}
