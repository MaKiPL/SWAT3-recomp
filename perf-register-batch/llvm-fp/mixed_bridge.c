#include <stdint.h>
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
void enable_mixed(int use_native) { enabled=use_native!=0; }

static const int general[]={
    UC_X86_REG_EAX,UC_X86_REG_ECX,UC_X86_REG_EDX,UC_X86_REG_EBX,
    UC_X86_REG_ESP,UC_X86_REG_EBP,UC_X86_REG_ESI,UC_X86_REG_EDI,
};

static void mixed_call(uc_engine *cpu,uint64_t address,uint32_t size,void *user) {
    if (!enabled) return;
    MixedRoutine *mixed=user;
    uint32_t *state=mixed->state;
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

    void *values[8];
    for (unsigned i=0;i<8;i++) values[i]=state+i;
    if (uc_reg_read_batch(cpu,general,values,8)) goto failed;

    if (mixed->requires_x87) {
        memcpy(saved_x87,state+10,sizeof(saved_x87));
        state[10]=0;
        state[11]=control;
        state[28]=status&0x4700;
    }
    uint32_t next=mixed->routine(mixed->guest,state);
    int unbalanced=mixed->requires_x87 && state[10];
    if (mixed->requires_x87) {
        status=(status&~0x4700)|(state[28]&0x4700);
        memcpy(state+10,saved_x87,sizeof(saved_x87));
    }
    if (!next || state[9] || unbalanced || uc_reg_write_batch(cpu,general,values,8) ||
        (mixed->requires_x87 && uc_reg_write(cpu,UC_X86_REG_FPSW,&status)) ||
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
