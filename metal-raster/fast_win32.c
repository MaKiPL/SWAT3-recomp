#include <stdint.h>
#include <string.h>
#include "../menu/host_clock.h"
#include <time.h>
#include "../menu/unicorn_api.h"

typedef uint32_t (*LookupTLS)(uint32_t);
typedef struct {
    uint8_t *memory;
    uint32_t size;
    uint32_t *last_error;
    const uint32_t *tls;
    uint32_t tls_count;
    LookupTLS lookup;
    uint32_t operation;
} FastCall;

typedef struct { uint32_t stage,state,value,calls; } TextureStageStat;
static TextureStageStat stage_stats[256];
static int stage_trace;
typedef void (*SetTextureStage)(uint32_t,uint32_t,uint32_t);
static SetTextureStage stage_setter;
void bind_texture_stage(SetTextureStage callback) { stage_setter=callback; }


void trace_texture_stage(int enabled) { stage_trace=enabled!=0; }
unsigned texture_stage_stats(TextureStageStat *out,unsigned capacity) {
    unsigned used=0;
    for (unsigned i=0;i<256 && used<capacity;i++)
        if (stage_stats[i].calls) out[used++]=stage_stats[i];
    return used;
}

static void record_texture_stage(uint32_t stage,uint32_t state,uint32_t value) {
    unsigned slot=((stage*31+state)*31+value)&255;
    for (unsigned i=0;i<256;i++,slot=(slot+1)&255) {
        TextureStageStat *row=stage_stats+slot;
        if (!row->calls || (row->stage==stage && row->state==state && row->value==value)) {
            row->stage=stage;
            row->state=state;
            row->value=value;
            row->calls++;
            return;
        }
    }
}

enum { GET_LAST_ERROR, SET_LAST_ERROR, TLS_GET_VALUE, GET_PTD, STRTOK,
       SET_RECT, INTERSECT_RECT, NOOP_ONE, NOOP_D3D, TICK_COUNT };

uint32_t fast_tick_count(void) {
#ifdef _WIN32
    return (uint32_t)(uint64_t)(host_seconds(host_ticks()) * 1000) & 0x7fffffffu;
#else
    struct timespec now = {0};
#ifdef __APPLE__
    // Python's macOS monotonic clock uses mach_absolute_time, which stops in sleep.
    clock_gettime(CLOCK_UPTIME_RAW, &now);
#else
    clock_gettime(CLOCK_MONOTONIC, &now);
#endif
    uint64_t milliseconds = (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
    return (uint32_t)milliseconds & 0x7fffffffu;
#endif
}

static int span(const FastCall *call,uint32_t address,uint32_t size) {
    return address<=call->size && size<=call->size-address;
}

static uint32_t read32(const FastCall *call,uint32_t address) {
    uint32_t result;
    memcpy(&result,call->memory+address,4);
    return result;
}

static uint32_t current_ptd(const FastCall *call) {
    if (!span(call,0x6bda50,4)) return 0;
    uint32_t index=read32(call,0x6bda50);
    return index<call->tls_count ? call->tls[index] : 0;
}

static int token(const FastCall *call,uint32_t sp,uint32_t ptd,uint32_t *value) {
    if (!span(call,sp,12) || !span(call,ptd,0x1c) || ptd<0x65d000) return 0;
    uint32_t delimiter=read32(call,sp+8);
    if (!span(call,delimiter,1)) return 0;
    uint8_t marks[256]={0};
    uint32_t end_delimiter=delimiter;
    while (end_delimiter<call->size && call->memory[end_delimiter]) {
        marks[call->memory[end_delimiter++]]=1;
    }
    if (end_delimiter==call->size) return 0;

    uint32_t start=read32(call,sp+4);
    if (!start) start=read32(call,ptd+0x18);
    if (!span(call,start,1) || !start) return 0;
    while (start<call->size && marks[call->memory[start]]) ++start;
    uint32_t end=start;
    while (end<call->size && call->memory[end] && !marks[call->memory[end]]) ++end;
    if (end==call->size) return 0;
    uint32_t next=end;
    if (call->memory[end]) {
        if (end<0x65d000 && !(end>=0x200000 && end<0x400000)) return 0;
        call->memory[end]=0;
        ++next;
    }
    memcpy(call->memory+ptd+0x18,&next,4);
    *value=start!=next ? start : 0;
    return 1;
}

typedef struct { int32_t left,top,right,bottom; } Rect;

static int rectangle(const FastCall *call,uint32_t sp,uint32_t *value,uint32_t *adjust) {
    unsigned words=call->operation==SET_RECT ? 5 : 3;
    if (!span(call,sp,4+4*words)) return 0;
    uint32_t destination=read32(call,sp+4);
    if (!span(call,destination,sizeof(Rect))) return 0;
    Rect rect;
    *value=1;
    if (call->operation==SET_RECT) {
        memcpy(&rect,call->memory+sp+8,sizeof(rect));
    } else {
        uint32_t left=read32(call,sp+8),right=read32(call,sp+12);
        if (!span(call,left,sizeof(Rect)) || !span(call,right,sizeof(Rect))) return 0;
        Rect a,b;
        memcpy(&a,call->memory+left,sizeof(a));
        memcpy(&b,call->memory+right,sizeof(b));
        rect=(Rect){
            a.left>b.left ? a.left : b.left,
            a.top>b.top ? a.top : b.top,
            a.right<b.right ? a.right : b.right,
            a.bottom<b.bottom ? a.bottom : b.bottom,
        };
        if (rect.left>=rect.right || rect.top>=rect.bottom) {
            rect=(Rect){0,0,0,0};
            *value=0;
        }
    }
    memcpy(call->memory+destination,&rect,sizeof(rect));
    *adjust=4+4*words;
    return 1;
}

static int perform(const FastCall *call,uint32_t sp,uint32_t *value,uint32_t *adjust) {
    if (!span(call,sp,8)) return 0;
    *adjust=4;
    if (call->operation==TICK_COUNT) {
        *value=fast_tick_count();
    } else if (call->operation==GET_PTD || call->operation==STRTOK) {
        *value=current_ptd(call);
        if (!*value) return 0;
        if (call->operation==STRTOK && !token(call,sp,*value,value)) return 0;
    } else if (call->operation==SET_RECT || call->operation==INTERSECT_RECT) {
        return rectangle(call,sp,value,adjust);
    } else if (call->operation==NOOP_ONE || call->operation==NOOP_D3D) {
        *adjust=call->operation==NOOP_ONE ? 8 : 20;
        if ((stage_trace || stage_setter) && call->operation==NOOP_D3D && span(call,sp,20)) {
            uint32_t stage=read32(call,sp+8),state=read32(call,sp+12),value=read32(call,sp+16);
            if (stage_trace) record_texture_stage(stage,state,value);
            if (stage_setter) stage_setter(stage,state,value);
        }
        *value=0;
    } else if (call->operation==GET_LAST_ERROR) {
        *value=*call->last_error;
    } else {
        uint32_t args=read32(call,sp+4);
        *adjust=8;
        if (call->operation==SET_LAST_ERROR) {
            *call->last_error=args;
            *value=0;
        } else {
            *value=args<call->tls_count ? call->tls[args] : call->lookup(args);
        }
    }
    return 1;
}

static void intercept(uc_engine *cpu,uint64_t address,uint32_t length,void *user) {
    const FastCall *call=user;
    uint32_t sp,result,adjust;
    if (uc_reg_read(cpu,UC_X86_REG_ESP,&sp)) {
        uc_emu_stop(cpu);
        return;
    }
    if (!perform(call,sp,&result,&adjust)) {
        if (call->operation!=GET_PTD && call->operation!=STRTOK) uc_emu_stop(cpu);
        return;
    }
    uint32_t ret=read32(call,sp);
    sp+=adjust;
    if (uc_reg_write(cpu,UC_X86_REG_EAX,&result) ||
        uc_reg_write(cpu,UC_X86_REG_ESP,&sp) || uc_reg_write(cpu,UC_X86_REG_EIP,&ret))
        uc_emu_stop(cpu);
}

typedef struct { uint64_t address; FastCall call; } NativeEntry;
static NativeEntry table[32];
static unsigned used;

int register_fast_call(uint64_t address,const FastCall *call) {
    for (unsigned i=0;i<used;i++) {
        if (table[i].address==address) {
            table[i].call=*call;
            return 0;
        }
    }
    if (used==sizeof(table)/sizeof(*table)) return 1;
    table[used++]=(NativeEntry){address,*call};
    return 0;
}

int try_fast_win32(uint32_t address,void *memory,uint32_t sp,uint32_t *result,uint32_t *adjust) {
    for (unsigned i=0;i<used;i++) {
        if (table[i].address==address && table[i].call.memory==memory)
            return perform(&table[i].call,sp,result,adjust);
    }
    return 0;
}

int attach_fast_call(uc_engine *cpu,uc_hook *hook,uint64_t address,FastCall *call) {
    if (!call || call->operation>TICK_COUNT) return UC_ERR_ARG;
    return uc_hook_add(cpu,hook,UC_HOOK_CODE,intercept,call,address,address);
}
