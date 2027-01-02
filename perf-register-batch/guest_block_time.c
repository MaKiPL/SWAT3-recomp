#include <stdint.h>
#include <mach/mach_time.h>
#include <stdlib.h>
#include <unicorn/unicorn.h>

typedef struct {
    uint64_t address;
    uint64_t hits;
    uint64_t executed_bytes;
    uint64_t ticks;
} Block;

static Block *blocks;
static uint64_t first_address, last_address;

static Block *previous;
static uint64_t previous_start;
static int timing_enabled = 1;

static void finish_at(uint64_t now) {
    if (previous) previous->ticks += now - previous_start;
}

void finish_epoch(void) {
    finish_at(mach_absolute_time());
    previous = NULL;
}

void enable_block_timing(int active) {
    finish_epoch();
    timing_enabled = active != 0;
}

void sum_function_ticks(const uint64_t *entries, uint64_t *totals, size_t count) {
    if (!blocks || !count) return;
    size_t index = 0;
    for (uint64_t address = first_address; address <= last_address; ++address) {
        while (index + 1 < count && address >= entries[index + 1]) {
            ++index;
        }
        if (address >= entries[index]) {
            totals[index] += blocks[address - first_address].ticks;
        }
    }
}

static void count_block(uc_engine *cpu, uint64_t address, uint32_t size, void *data) {
    if (!timing_enabled) return;
    uint64_t now = mach_absolute_time();
    finish_at(now);
    if (address < first_address || address > last_address) {
        previous = NULL;
        return;
    }
    Block *block = blocks + (address - first_address);
    block->address = address;
    ++block->hits;
    block->executed_bytes += size;
    previous = block;
    previous_start = now;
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
                       1, 0);
}

int detach_blocks(uc_engine *cpu, uc_hook hook) {
    return uc_hook_del(cpu, hook);
}

void top_block(Block *out) {
    Block *best = blocks;
    for (uint64_t i = 1; i <= last_address - first_address; ++i) {
        if (blocks[i].ticks > best->ticks) best = &blocks[i];
    }
    *out = *best;
    best->ticks = 0;
}
