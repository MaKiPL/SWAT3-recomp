#include <stdint.h>
#include <string.h>
#include <mach/mach_time.h>

typedef uint32_t U;
typedef U (*HostDispatch)(U);
typedef U (*Routine)(void *,U *);
extern Routine find_candidate(U address,U depth);
typedef void (*RasterDispatch)(U,void *,U,U);
static HostDispatch host;
static RasterDispatch raster;
static U raster_memory_size;
typedef int (*CRTDispatch)(U,void *,U,U,U *);
static CRTDispatch crt;
typedef int (*Win32Dispatch)(U,void *,U,U *,U *);
static Win32Dispatch win32;
void bind_candidate_win32(Win32Dispatch callback) { win32=callback; }

void bind_candidate_crt(CRTDispatch callback) { crt=callback; }


enum { TABLE_SIZE=4096 };
typedef struct { U target, calls; uint64_t ticks; } DispatchStat;
static DispatchStat stats[TABLE_SIZE];
static uint64_t tracked_ticks;
static int measure;

void enable_dispatch_profile(int active) { measure=active!=0; }
unsigned dispatch_profile(DispatchStat *out,unsigned capacity) {
    unsigned used=0;
    for (unsigned i=0;i<TABLE_SIZE && used<capacity;i++)
        if (stats[i].calls) out[used++]=stats[i];
    return used;
}

static U invoke_host(U target) {
    if (!measure) return host(target);
    uint64_t before=mach_absolute_time(), nested=tracked_ticks;
    U result=host(target);
    uint64_t elapsed=mach_absolute_time()-before;
    uint64_t exclusive=elapsed-(tracked_ticks-nested);
    tracked_ticks+=exclusive;
    unsigned slot=(target*2654435761u)>>(32-12);
    for (unsigned i=0;i<TABLE_SIZE;i++,slot=(slot+1)&(TABLE_SIZE-1)) {
        DispatchStat *row=stats+slot;
        if (!row->calls || row->target==target) {
            row->target=target;
            row->calls++;
            row->ticks+=exclusive;
            break;
        }
    }
    return result;
}

void bind_start(HostDispatch callback) { host=callback; }
U candidate_raster_abi(void) { return 2; }
void bind_candidate_raster(RasterDispatch callback,U mapped_size) {
    raster=callback;
    raster_memory_size=mapped_size;
}

U dispatch(U target,void *memory,U *r) {
    if (target==0x62ae30) {
        U sp=r[4], bytes=r[0];
        // The guest stack is fully mapped in this range. Preserve the probe
        // helper's two stack writes and its relocated return convention.
        if (sp>=0x200004 && sp<=0x3ffff8 && bytes<=sp+4-0x200004) {
            U next;
            unsigned char *guest=memory;
            U adjusted=sp+4-bytes;
            memcpy(&next,guest+sp,sizeof next);
            memcpy(guest+sp-4,&r[1],sizeof next);
            memcpy(guest+adjusted-4,&next,sizeof next);
            r[0]=next;
            r[4]=adjusted;
            return next;
        }
    }
    if (crt && raster_memory_size && (target==0x6389e0 || target==0x62b850)) {
        U result,sp=r[4];
        if (crt(target,memory,raster_memory_size,sp,&result)) {
            U next;
            memcpy(&next,(unsigned char *)memory+sp,sizeof next);
            r[0]=result;
            r[4]=sp+4;
            return next;
        }
    }
    if (win32 && ((target>=0x38000 && target<=0x38fff) ||
                  (target>=0x65d000 && target<=0x65d38f) || target==0x62ecc3 || target==0x62a3d3)) {
        U result,adjust,sp=r[4];
        if (win32(target,memory,sp,&result,&adjust)) {
            U next;
            memcpy(&next,(unsigned char *)memory+sp,sizeof next);
            r[0]=result;
            r[4]=sp+adjust;
            return next;
        }
    }
    if (target>=0x401000 && target<0x65d000 && r[11]==0x37f) {
        Routine callee=find_candidate(target,r[10]);
        if (callee) return callee(memory,r);
    }
    // Match the four stdcall entries emitted by the existing Direct3D adapter.
    if (!raster || target<0x90000 || target>0x90030 || (target&15)) return invoke_host(target);
    static const unsigned words[]={3,3,6,8};
    U sp=r[4],size=r[29];
    unsigned count=words[(target-0x90000)>>4];
    if (size<40 || sp>size-40) return invoke_host(target);
    U next;
    memcpy(&next,(unsigned char *)memory+sp,sizeof next);
    raster(target,memory,raster_memory_size,sp);
    r[0]=0;
    r[4]=sp+4+4*count;
    return next;
}
