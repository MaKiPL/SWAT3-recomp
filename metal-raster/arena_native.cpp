#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <set>
#include <unordered_map>
#include "../menu/unicorn_api.h"

class Arena {
public:
    Arena(std::uint8_t *memory,std::uint32_t lo,std::uint32_t hi) : memory(memory) {
        add(lo,hi-lo);
    }

    std::uint32_t allocate(std::uint32_t size) {
        std::uint64_t needed=16+((std::uint64_t(size ? size : 1)+15)&~std::uint64_t(15));
        if (needed>UINT32_MAX) return 0;
        auto found=by_size.lower_bound({std::uint32_t(needed),0});
        if (found==by_size.end()) return 0;
        auto [span,address]=*found;
        remove(address);
        std::uint32_t used=span;
        if (span-needed>=32) {
            used=std::uint32_t(needed);
            add(address+used,span-used);
        }
        live.emplace(address,used);
        write(address,used|1);
        return address+16;
    }

    bool release(std::uint32_t value) {
        if (!value) return true;
        if (value<16) return false;
        std::uint32_t address=value-16;
        auto block=live.find(address);
        if (block==live.end() || read(address)!=(block->second|1)) return false;
        std::uint32_t span=block->second;
        live.erase(block);
        auto next=free_blocks.find(address+span);
        if (next!=free_blocks.end()) span+=remove(next->first);
        auto previous=free_blocks.lower_bound(address);
        if (previous!=free_blocks.begin()) {
            --previous;
            if (previous->first+previous->second==address) {
                address=previous->first;
                span+=remove(address);
            }
        }
        add(address,span);
        return true;
    }

    bool failed=false;

private:
    std::uint8_t *memory;
    std::set<std::pair<std::uint32_t,std::uint32_t>> by_size;
    std::map<std::uint32_t,std::uint32_t> free_blocks;
    std::unordered_map<std::uint32_t,std::uint32_t> live;

    std::uint32_t read(std::uint32_t address) const {
        std::uint32_t value;
        std::memcpy(&value,memory+address,4);
        return value;
    }
    void write(std::uint32_t address,std::uint32_t value) {
        std::memcpy(memory+address,&value,4);
    }
    void add(std::uint32_t address,std::uint32_t span) {
        free_blocks.emplace(address,span);
        by_size.emplace(span,address);
        write(address,span);
    }
    std::uint32_t remove(std::uint32_t address) {
        auto block=free_blocks.find(address);
        auto span=block->second;
        by_size.erase({span,address});
        free_blocks.erase(block);
        return span;
    }
};

extern "C" Arena *arena_create(std::uint8_t *memory,std::uint32_t lo,std::uint32_t hi) {
    if (!memory || lo>=hi || ((lo|hi)&15) || hi-lo<32) return nullptr;
    try { return new Arena(memory,lo,hi); }
    catch (...) { return nullptr; }
}
extern "C" void arena_destroy(Arena *arena) { delete arena; }
extern "C" int arena_malloc(Arena *arena,std::uint32_t size,std::uint32_t *value) {
    if (!arena || arena->failed) return 1;
    try { *value=arena->allocate(size); return 0; }
    catch (...) { arena->failed=true; return 1; }
}
extern "C" int arena_free(Arena *arena,std::uint32_t address) {
    if (!arena || arena->failed) return 1;
    try { return arena->release(address) ? 0 : 2; }
    catch (...) { arena->failed=true; return 1; }
}

struct ArenaHook {
    Arena *arena;
    std::uint8_t *memory;
    std::uint32_t size,release,failed;
};

static void arena_call(uc_engine *cpu,std::uint64_t address,std::uint32_t length,void *user) {
    auto *hook=static_cast<ArenaHook *>(user);
    std::uint32_t sp,ret,arg,result=0;
    if (uc_reg_read(cpu,UC_X86_REG_ESP,&sp) || hook->size<8 || sp>hook->size-8) goto failed;
    std::memcpy(&ret,hook->memory+sp,4);
    std::memcpy(&arg,hook->memory+sp+4,4);
    if (hook->release ? arena_free(hook->arena,arg) : arena_malloc(hook->arena,arg,&result)) goto failed;
    sp+=4;
    if (uc_reg_write(cpu,UC_X86_REG_EAX,&result) ||
        uc_reg_write(cpu,UC_X86_REG_ESP,&sp) || uc_reg_write(cpu,UC_X86_REG_EIP,&ret)) goto failed;
    return;
failed:
    hook->failed=1;
    uc_emu_stop(cpu);
}
extern "C" int arena_attach(uc_engine *cpu,uc_hook *hook,std::uint64_t address,ArenaHook *arena) {
    if (!arena || !arena->arena) return UC_ERR_ARG;
    return uc_hook_add(cpu,hook,UC_HOOK_CODE,reinterpret_cast<void *>(arena_call),arena,address,address);
}
