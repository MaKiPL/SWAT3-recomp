#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include "../../menu/host_clock.h"
#include <string.h>
#include "../../menu/unicorn_api.h"
#include "../../recompiler/cpu_state.h"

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
static GuestFallback shared_subroutine;
typedef int (*HostCall)(uint32_t, void *, CPUState *, uint32_t *);
static HostCall shared_host;
void bind_shared_host(HostCall function) { shared_host=function; }
typedef int (*NativeCRT)(uint32_t, uint8_t *, uint32_t, uint32_t, uint32_t *);
typedef int (*NativeWin32)(uint32_t, void *, uint32_t, uint32_t *, uint32_t *);
typedef void (*NativeRaster)(uint32_t, void *, uint32_t, uint32_t);
static NativeCRT shared_crt;
static NativeWin32 shared_win32;
static NativeRaster shared_raster;
static uint32_t shared_memory_size;
void bind_shared_crt(NativeCRT function) { shared_crt=function; }
void bind_shared_win32(NativeWin32 function) { shared_win32=function; }
void bind_shared_raster(NativeRaster function, uint32_t size) {
    shared_raster=function;
    shared_memory_size=size;
}

void bind_shared_subroutine(GuestFallback function) { shared_subroutine=function; }

uint32_t resume_shared_guest(uint32_t target, void *memory, CPUState *state) {
    uint32_t sp=state->gpr[4], value=0, cleanup=4;
    if (!state->return_slot && state->arena_end>=40 && sp<=state->arena_end-40) {
        uint32_t size=shared_memory_size ? shared_memory_size : state->arena_end;
        int handled=shared_crt && shared_crt(target,memory,size,sp,&value);
        if (!handled && shared_win32) handled=shared_win32(target,memory,sp,&value,&cleanup);
        if (!handled && shared_raster && target>=0x90000 && target<=0x90030 && !(target&15)) {
            static const unsigned words[]={3,3,6,8};
            shared_raster(target,memory,shared_memory_size,sp);
            cleanup=4+words[(target-0x90000)>>4]*4;
            handled=1;
        }
        if (handled) {
            uint32_t next;
            memcpy(&next,(uint8_t *)memory+sp,sizeof(next));
            state->gpr[0]=value;
            state->gpr[4]+=cleanup;
            return next;
        }
    }
    uint32_t next;
    if (!state->return_slot && shared_host &&
        (target<0x401000 || target>=0x65d000) && shared_host(target,memory,state,&next))
        return next;
    ++shared_fallbacks;
    return shared_subroutine ? shared_subroutine(target,memory,state) : 0;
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

static int write_shared_x87(uc_engine *cpu, const void *words) {
    CPUState state;
    memcpy(&state,words,sizeof(state));
    uint32_t top=state.fpu_top, count=state.fpu_depth, tag=0xffff, control=state.fpu_cw;
    if (top>=8 || count>8) return UC_ERR_ARG;
    for (uint32_t slot=0;slot<count;slot++) {
        unsigned index=(top+count-1-slot)&7;
        double value=state.st[slot];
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
    uint32_t status=(state.fpu_sw&0xc7ff)|(top<<11);
    return uc_reg_write(cpu,UC_X86_REG_FPTAG,&tag) ||
           uc_reg_write(cpu,UC_X86_REG_FPCW,&control) ||
           uc_reg_write(cpu,UC_X86_REG_FPSW,&status);
}

static int read_shared_x87(uc_engine *cpu, CPUState *state) {
    uint32_t status=0, tag=0, control=0;
    if (uc_reg_read(cpu,UC_X86_REG_FPSW,&status) ||
        uc_reg_read(cpu,UC_X86_REG_FPTAG,&tag) ||
        uc_reg_read(cpu,UC_X86_REG_FPCW,&control)) return UC_ERR_ARG;

    unsigned top=(status>>11)&7;
    unsigned depth=0;
    while (depth<8 && ((tag>>(2*((top+depth)&7)))&3)!=3) ++depth;
    for (unsigned offset=depth;offset<8;offset++)
        if (((tag>>(2*((top+offset)&7)))&3)!=3) return UC_ERR_ARG;

    for (unsigned offset=0;offset<depth;offset++) {
        Register80 encoded={0};
        if (uc_reg_read(cpu,UC_X86_REG_FP0+((top+offset)&7),&encoded)) return UC_ERR_ARG;
        unsigned exponent=encoded.exponent&0x7fff;
        double value;
        if (exponent==0x7fff)
            value=encoded.mantissa==UINT64_C(0x8000000000000000) ? INFINITY : NAN;
        else
            value=ldexp((double)encoded.mantissa,(exponent ? (int)exponent : 1)-16383-63);
        state->st[depth-1-offset]=(encoded.exponent&0x8000) ? -value : value;
    }
    state->fpu_depth=depth;
    state->fpu_top=top;
    state->fpu_cw=control;
    state->fpu_sw=status&0xc7ff;
    return UC_ERR_OK;
}

/* The caller owns a separate, initialized engine with the same mapped guest
 * memory. Re-entering uc_emu_start on the suspended engine would replace its
 * execution state. The guest CALL has already pushed its return address. */
uint32_t run_shared_subroutine(uc_engine *cpu, uint8_t *memory, size_t size,
                               uint32_t target, CPUState *state, uint64_t exact_sp,
                               uint32_t until, uint32_t outer_return) {
    CPUState result=*state;
    uint32_t sp=state->return_slot ? state->return_slot : state->gpr[4], expected, pc=0;
    if (!target || target>=size || size<4 || sp>size-4) return 0;
    memcpy(&expected,memory+sp,sizeof(expected));
    if (!expected || expected==target) return 0;

    void *values[8];
    for (unsigned i=0;i<8;i++) values[i]=result.gpr+i;
    uint32_t flags=(result.eflags&0xcd5)|2;
    if (uc_reg_write_batch(cpu,general,values,8) || uc_reg_write(cpu,UC_X86_REG_EFLAGS,&flags) ||
        write_shared_x87(cpu,&result)) return 0;
    uc_err error=uc_emu_start(cpu,target,until,0,0);
    if (uc_reg_read(cpu,UC_X86_REG_EIP,&pc) || uc_reg_read_batch(cpu,general,values,8) ||
        uc_reg_read(cpu,UC_X86_REG_EFLAGS,&result.eflags)) return 0;
    int returning=pc==expected &&
        (exact_sp==UINT64_MAX ? result.gpr[4]>sp : result.gpr[4]==exact_sp);
    /* A non-local guest return can unwind the native frames. The caller
     * verifies the outer frame's stack contract before accepting it. */
    int unwinding=outer_return && pc==outer_return && pc!=expected;
    if ((error && !(unwinding && error==UC_ERR_FETCH_UNMAPPED && pc>=size)) ||
        (!returning && !unwinding) || result.gpr[4]>size ||
        read_shared_x87(cpu,&result)) {
        fprintf(stderr,"profile trace_subroutine_fault target %x pc %x expected %x esp %x -> %x error %d\n",
                target,pc,expected,sp,result.gpr[4],error);
        return 0;
    }
    *state=result;
    return pc;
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
    _Alignas(CPUState) uint32_t shared_words[34]={0};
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
    uint32_t entry_flags=0;
    if (shared && uc_reg_read(cpu,UC_X86_REG_EFLAGS,&entry_flags)) goto failed;
    if (shared) state[32]=entry_flags;

    if (mixed->requires_x87) {
        memcpy(saved_x87,state+10,sizeof(saved_x87));
        state[10]=0;
        state[11]=control;
        state[28]=status&(shared ? 0xc7ff : 0x4700);
    }
    int measured=profile_enabled;
    uint64_t started=measured ? host_ticks() : 0;
    uint64_t nested=accounted_ticks;
    if (shared) ++mixed->hits;
    uint32_t next=routine(mixed->guest,state);
    if (measured) {
        uint64_t elapsed=host_ticks()-started;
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
        (shared && write_shared_x87(cpu,state)) ||
        (mixed->requires_x87==1 && uc_reg_write(cpu,UC_X86_REG_FPSW,&status)) ||
        uc_reg_write(cpu,UC_X86_REG_EIP,&next)) goto failed;
    if (shared) {
        uint32_t flags=(entry_flags&~0xcd5)|(state[32]&0xcd5);
        if (uc_reg_write(cpu,UC_X86_REG_EFLAGS,&flags)) goto failed;
    }
    if (!shared) ++mixed->hits;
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

int attach_shared_entry(uc_engine *cpu, uc_hook *hook, uint32_t address, MixedRoutine *routine) {
    return uc_hook_add(cpu,hook,UC_HOOK_CODE,mixed_call,routine,address,address);
}
