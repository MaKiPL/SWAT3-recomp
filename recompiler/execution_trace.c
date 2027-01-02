#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unicorn/unicorn.h>

typedef struct { uint32_t source, target, kind; } Edge;
typedef struct { const uint8_t *memory; uint32_t size, fs_base; } TraceCPU;
enum { CAPACITY = 1 << 20 };
static Edge edges[CAPACITY];
static uint8_t *visited;
static uint32_t span;
static int overflow;
static uint64_t unresolved;

static int active;

static void record_edge(uint32_t source, uint32_t target, uint32_t kind) {
    uint32_t hash = (source * 2654435761u) ^ (target * 2246822519u);
    uint32_t slot = hash & (CAPACITY - 1);
    unsigned probes = 0;
    while (edges[slot].kind &&
           (edges[slot].source != source || edges[slot].target != target ||
            edges[slot].kind != kind) && ++probes < CAPACITY)
        slot = (slot + 1) & (CAPACITY - 1);
    if (probes == CAPACITY) overflow = 1;
    else edges[slot] = (Edge){source, target, kind};
}

void start_execution_trace(void) {
    active = 1;
}

void trace_execution_entry(uint32_t address) {
    if (active) record_edge(0, address, 3);
}

static uint32_t load32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static int read_register(uc_engine *cpu, unsigned index, uint32_t *value) {
    static const int ids[] = {UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
        UC_X86_REG_EBX, UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI};
    return uc_reg_read(cpu, ids[index], value) == UC_ERR_OK;
}

static int indirect_target(uc_engine *cpu, const TraceCPU *state, const uint8_t *bytes,
                           unsigned size, unsigned i, uint32_t segment, uint32_t *target) {
    unsigned modrm = bytes[i++];
    unsigned mode = modrm >> 6, base = modrm & 7;
    if (mode == 3) return read_register(cpu, base, target);
    uint32_t address = segment, value;
    if (base == 4) {
        if (i == size) return 0;
        unsigned sib = bytes[i++], index = (sib >> 3) & 7;
        base = sib & 7;
        if (index != 4) {
            if (!read_register(cpu, index, &value)) return 0;
            address += value << (sib >> 6);
        }
    }
    if (mode == 0 && base == 5) {
        if (size - i < 4) return 0;
        address += load32(bytes + i);
    } else {
        if (!read_register(cpu, base, &value)) return 0;
        address += value;
        if (mode == 1) {
            if (i == size) return 0;
            address += (int8_t)bytes[i];
        } else if (mode == 2) {
            if (size - i < 4) return 0;
            address += load32(bytes + i);
        }
    }
    if (address > state->size || state->size - address < 4) return 0;
    *target = load32(state->memory + address);
    return 1;
}

static void observe(uc_engine *cpu, uint64_t address, uint32_t size, void *context) {
    if (!active) return;
    const TraceCPU *state = context;
    if (address >= state->size || !size || size > state->size - address) return;
    visited[address / 8] |= 1u << (address % 8);
    const uint8_t *bytes = state->memory + address;
    unsigned i = 0;
    uint32_t segment = 0;
    int address16 = 0, operand16 = 0, gs = 0;
    while (i + 1 < size) {
        switch (bytes[i]) {
        case 0x64: segment = state->fs_base; gs = 0; break;
        case 0x65: gs = 1; break;
        case 0x26: case 0x2e: case 0x36: case 0x3e: segment = 0; gs = 0; break;
        case 0x66: operand16 = 1; break;
        case 0x67: address16 = 1; break;
        case 0xf0: case 0xf2: case 0xf3: break;
        default: goto opcode;
        }
        ++i;
    }
opcode:
    if (i + 1 >= size || bytes[i] != 0xff) return;
    unsigned opcode = (bytes[i+1] >> 3) & 7;
    if (opcode < 2 || opcode > 5) return;
    uint32_t target;
    if (address16 || operand16 || gs || opcode == 3 || opcode == 5 ||
        !indirect_target(cpu, state, bytes, size, i+1, segment, &target)) {
        ++unresolved;
        return;
    }
    record_edge((uint32_t)address, target, opcode == 2 ? 1 : 2);
}

int attach_execution_trace(uc_engine *cpu, uc_hook *hook, TraceCPU *state) {
    if (!visited) {
        span = state->size;
        visited = calloc(((size_t)span + 7) / 8, 1);
    }
    if (!visited || state->size != span) return UC_ERR_ARG;
    return uc_hook_add(cpu, hook, UC_HOOK_CODE, observe, state, 1, 0);
}

int save_execution_trace(const char *path) {
    if (!visited || overflow) return 1;
    FILE *file = fopen(path, "w");
    if (!file) return 1;
    fputs("SWAT3-EIP-TRACE 1\n", file);
    fprintf(file, "unresolved %llu\n", (unsigned long long)unresolved);
    for (uint32_t i = 0; i < span; ++i)
        if (visited[i / 8] & (1u << (i % 8))) fprintf(file, "eip %08x\n", i);
    for (unsigned i = 0; i < CAPACITY; ++i)
        if (edges[i].kind) fprintf(file, "%s %08x %08x\n",
            edges[i].kind == 1 ? "call" : edges[i].kind == 2 ? "jump" : "entry",
            edges[i].source, edges[i].target);
    int status = ferror(file);
    return fclose(file) || status;
}
