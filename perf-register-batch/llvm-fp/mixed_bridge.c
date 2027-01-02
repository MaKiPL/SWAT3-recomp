#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <mach/mach_time.h>
#include <string.h>
#include <unicorn/unicorn.h>

typedef uint32_t (*NativeRoutine)(uint8_t *,uint32_t *);
typedef struct {
    uint8_t *guest;
    uint32_t *state;
    NativeRoutine routine;
    uint32_t requires_x87;
    uint32_t failed;
    uint64_t hits, skipped;
} MixedRoutine;

static int enabled=1;
static NativeRoutine const *shared_table;
static uint32_t shared_base, shared_size;
static uint64_t shared_fallbacks;
uint32_t resume_shared_guest(uint32_t target, void *memory, void *state) {
    (void)memory;
    (void)state;
    ++shared_fallbacks;
    return target;
}
uint64_t shared_fallback_count(void) { return shared_fallbacks; }

void bind_shared_mixed(NativeRoutine const *table, uint32_t base, uint32_t size) {
    shared_table=table;
    shared_base=base;
    shared_size=size;
}
static uint64_t only_address;
typedef void (*EndEpoch)(void);
static EndEpoch end_epoch;
typedef struct { uint32_t target,calls; uint64_t ticks; } MixedStat;
static MixedStat stats[128];
static uint64_t accounted_ticks;
static int profile_enabled;

void enable_mixed_profile(int enabled) { profile_enabled=enabled!=0; }
unsigned mixed_profile(MixedStat *out,unsigned capacity) {
    unsigned used=0;
    for (unsigned i=0;i<128 && used<capacity;i++)
        if (stats[i].calls) out[used++]=stats[i];
    return used;
}

static void record_mixed(uint64_t address,uint64_t elapsed) {
    unsigned slot=(address*2654435761u >> 25)&127;
    for (unsigned i=0;i<128;i++,slot=(slot+1)&127) {
        MixedStat *row=stats+slot;
        if (!row->calls || row->target==address) {
            row->target=(uint32_t)address;
            row->calls++;
            row->ticks+=elapsed;
            return;
        }
    }
}

void bind_mixed_timing(EndEpoch callback) { end_epoch=callback; }
void select_mixed_address(uint64_t address) { only_address=address; }
void enable_mixed(int use_native) { enabled=use_native!=0; }

static const int general[]={
    UC_X86_REG_EAX,UC_X86_REG_ECX,UC_X86_REG_EDX,UC_X86_REG_EBX,
    UC_X86_REG_ESP,UC_X86_REG_EBP,UC_X86_REG_ESI,UC_X86_REG_EDI,
};

typedef struct { uint64_t mantissa; uint16_t exponent; } Register80;

static int write_shared_x87(uc_engine *cpu, const uint32_t *state, uint32_t status) {
    uint32_t top=state[31], count=state[10], tag=0xffff, control=state[11];
    if (top>=8 || count>8) return UC_ERR_ARG;
    for (uint32_t slot=0;slot<count;slot++) {
        unsigned index=(top+count-1-slot)&7;
        double value;
        memcpy(&value,state+12+slot*2,sizeof(value));
        Register80 encoded={0, signbit(value) ? 0x8000 : 0};
        unsigned tag_bits=1;
        if (!isfinite(value)) {
            encoded.mantissa=isnan(value) ? UINT64_C(0xc000000000000000) : UINT64_C(0x8000000000000000);
            encoded.exponent|=0x7fff;
            tag_bits=2;
        } else if (value!=0.0) {
            int exponent;
            encoded.mantissa=(uint64_t)ldexp(frexp(fabs(value),&exponent),64);
            encoded.exponent|=(uint16_t)(exponent+16382);
            tag_bits=0;
        }
        tag=(tag&~(3u<<(index*2)))|(tag_bits<<(index*2));
        if (uc_reg_write(cpu,UC_X86_REG_FP0+index,&encoded)) return UC_ERR_ARG;
    }
    status=(status&~0x7f00)|(state[28]&0x4700)|(top<<11);
    return uc_reg_write(cpu,UC_X86_REG_FPTAG,&tag) ||
           uc_reg_write(cpu,UC_X86_REG_FPCW,&control) ||
           uc_reg_write(cpu,UC_X86_REG_FPSW,&status);
}

static void mixed_call(uc_engine *cpu,uint64_t address,uint32_t size,void *user) {
    if (!enabled || (only_address && address!=only_address)) return;
    MixedRoutine *mixed=user;
    int shared=mixed->requires_x87==2;
    NativeRoutine routine=mixed->routine;
    if (shared) {
        uint32_t offset=(uint32_t)address-shared_base;
        if (offset>=shared_size || !(routine=shared_table[offset])) return;
    }
    uint32_t shared_words[32]={0};
    uint32_t *state=mixed->state;
    if (shared) {
        shared_words[8]=state[8];
        shared_words[29]=state[29];
        shared_words[30]=state[30];
        state=shared_words;
    }
    uint32_t status=0,control=0,tag=0;
    uint32_t saved_x87[19];
    if (mixed->requires_x87) {
        if (uc_reg_read(cpu,UC_X86_REG_FPSW,&status) ||
            uc_reg_read(cpu,UC_X86_REG_FPCW,&control) ||
            uc_reg_read(cpu,UC_X86_REG_FPTAG,&tag)) goto failed;
        if ((status&0x3800) || control!=0x37f || tag!=0xffff) {
            ++mixed->skipped;
            return;
        }
    }

    if (end_epoch) end_epoch();
    void *values[8];
    for (unsigned i=0;i<8;i++) values[i]=state+i;
    if (uc_reg_read_batch(cpu,general,values,8)) goto failed;

    if (mixed->requires_x87) {
        memcpy(saved_x87,state+10,sizeof(saved_x87));
        state[10]=0;
        state[11]=control;
        state[28]=status&0x4700;
    }
    int measured=profile_enabled;
    uint64_t started=measured ? mach_absolute_time() : 0;
    uint64_t nested=accounted_ticks;
    uint32_t next=routine(mixed->guest,state);
    if (measured) {
        uint64_t elapsed=mach_absolute_time()-started;
        uint64_t exclusive=elapsed-(accounted_ticks-nested);
        accounted_ticks+=exclusive;
        record_mixed(address,exclusive);
    }
    int unbalanced=mixed->requires_x87==1 && state[10];
    if (mixed->requires_x87==1) {
        status=(status&~0x4700)|(state[28]&0x4700);
        memcpy(state+10,saved_x87,sizeof(saved_x87));
    }
    if (shared && (!next || state[9])) {
        mixed->state[9]=state[9] ? state[9] : (uint32_t)address;
        fprintf(stderr,"profile trace_candidate_fault %x %x depth %u\n",
                (uint32_t)address,state[9],state[10]);
    }
    if (!next || state[9] || unbalanced || uc_reg_write_batch(cpu,general,values,8) ||
        (shared && write_shared_x87(cpu,state,status)) ||
        (mixed->requires_x87==1 && uc_reg_write(cpu,UC_X86_REG_FPSW,&status)) ||
        uc_reg_write(cpu,UC_X86_REG_EIP,&next)) goto failed;
    ++mixed->hits;
    return;
failed:
    mixed->failed=1;
    uc_emu_stop(cpu);
}

int attach_mixed(uc_engine *cpu,uc_hook *hook,uint64_t address,MixedRoutine *routine) {
    if (!routine || !routine->guest || !routine->state || !routine->routine) return UC_ERR_ARG;
    return uc_hook_add(cpu,hook,UC_HOOK_CODE,mixed_call,routine,address,address);
}

int attach_shared_mixed(uc_engine *cpu, uc_hook *hook, MixedRoutine *routine) {
    if (!shared_table || !shared_size || !routine || !routine->guest || !routine->state)
        return UC_ERR_ARG;
    return uc_hook_add(cpu,hook,UC_HOOK_BLOCK,mixed_call,routine,
                       shared_base,(uint64_t)shared_base+shared_size-1);
}
