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
void bind_candidate_raster(RasterDispatch callback) { raster=callback; }

U dispatch(U target,void *memory,U *r) {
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
    raster(target,memory,size,sp);
    r[0]=0;
    r[4]=sp+4+4*count;
    return next;
}
