#include <stdint.h>
#include <stdlib.h>
#include <unicorn/unicorn.h>

typedef struct {
    uint64_t address;
    uint64_t hits;
    uint64_t executed_bytes;
} Block;

static Block *blocks;
static uint64_t first_address, last_address;

static void count_block(uc_engine *cpu, uint64_t address, uint32_t size, void *data) {
    Block *block = blocks + (address - first_address);
    block->address = address;
    ++block->hits;
    block->executed_bytes += size;
}

int init_blocks(uint64_t first, uint64_t last) {
    if (blocks || last < first || last - first > 0x800000) return 1;
    first_address = first;
    last_address = last;
    blocks = calloc(last - first + 1, sizeof(*blocks));
    return blocks == NULL;
}

int attach_blocks(uc_engine *cpu, uc_hook *hook) {
    return uc_hook_add(cpu, hook, UC_HOOK_BLOCK, count_block, NULL,
                       first_address, last_address);
}

int detach_blocks(uc_engine *cpu, uc_hook hook) {
    return uc_hook_del(cpu, hook);
}

void top_block(Block *out) {
    Block *best = blocks;
    for (uint64_t i = 1; i <= last_address - first_address; ++i) {
        if (blocks[i].executed_bytes > best->executed_bytes) best = &blocks[i];
    }
    *out = *best;
    best->executed_bytes = 0;
}
