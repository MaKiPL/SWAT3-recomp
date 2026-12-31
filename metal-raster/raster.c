#include <mach/mach_time.h>
static uint64_t ticks;
double draw_seconds(void){mach_timebase_info_data_t info;mach_timebase_info(&info);return ticks*1e-9*info.numer/info.denom;}
#include <stdint.h>
#include <math.h>
typedef struct {float x,y,z,q; uint32_t color,specular;float u,v;} Vertex;
static float edge(Vertex a,Vertex b,float x,float y){
    return (b.x-a.x)*(y-a.y)-(b.y-a.y)*(x-a.x);
}
static int wrap(float t,int width){return (int)((t-floorf(t))*width)%width;}
void triangles(uint16_t *out,float *depth,int W,int H,Vertex *v,int n,uint16_t *idx,int count,int type,
               uint16_t *tex,int tw,int th,int flags){
    for(int i=2;i<count;i+=type==4?3:1){
        int a=type==6?0:i-2,b=i-1,c=i;
        if(idx){a=idx[a];b=idx[b];c=idx[c];}
        if(a>=n||b>=n||c>=n)continue;
        Vertex A=v[a],B=v[b],C=v[c];
        float area=edge(A,B,C.x,C.y);
        if(!isfinite(area)||fabsf(area)<0.00001f)continue;
        int left=fminf(W,fmaxf(0,fminf(A.x,fminf(B.x,C.x))));
        int top=fminf(H,fmaxf(0,fminf(A.y,fminf(B.y,C.y))));
        int right=fmaxf(0,fminf(W,ceilf(fmaxf(A.x,fmaxf(B.x,C.x)))));
        int bottom=fmaxf(0,fminf(H,ceilf(fmaxf(A.y,fmaxf(B.y,C.y)))));
        for(int y=top;y<bottom;y++)for(int x=left;x<right;x++){
            float l=edge(B,C,x+.5f,y+.5f)/area,m=edge(C,A,x+.5f,y+.5f)/area,r=1-l-m;
            if(!(l>=0&&m>=0&&r>=0))continue;
            int p=y*W+x;
            float z=l*A.z+m*B.z+r*C.z;
            if((flags&1)&&z>depth[p])continue;
#define CH(k) (int)(l*((A.color>>k)&255)+m*((B.color>>k)&255)+r*((C.color>>k)&255))
            int R=CH(16),G=CH(8),Bv=CH(0),alpha=CH(24);
            if(tex){
                float q=l*A.q+m*B.q+r*C.q;
                if(q==0)continue;
                float u=(l*A.q*A.u+m*B.q*B.u+r*C.q*C.u)/q;
                float t=(l*A.q*A.v+m*B.q*B.v+r*C.q*C.v)/q;
                if(!isfinite(u)||!isfinite(t))continue;
                unsigned col=tex[wrap(t,th)*tw+wrap(u,tw)];
                if(flags&4){
                    alpha=alpha*(col>>12)/15;
                    R=R*((col>>8)&15)/15;G=G*((col>>4)&15)/15;Bv=Bv*(col&15)/15;
                }else{R=R*(col>>11)/31;G=G*((col>>5)&63)/63;Bv=Bv*(col&31)/31;}
            }
            if((flags&8)&&alpha<8)continue;
            if(flags&16){
                unsigned old=out[p];
                R=(R*alpha+(old>>11)*255/31*(255-alpha))/255;
                G=(G*alpha+((old>>5)&63)*255/63*(255-alpha))/255;
                Bv=(Bv*alpha+(old&31)*255/31*(255-alpha))/255;
            }
            out[p]=((R>>3)<<11)|((G>>2)<<5)|(Bv>>3);
            if(flags&2)depth[p]=z;
        }
    }
}

#include <unicorn/unicorn.h>
#include <string.h>
#include <stdlib.h>
static uint8_t *base;
static uint32_t memsize,output,width,height,texaddr,rs[256],drawcalls;
static float zbuffer[2048*2048];
#include "metal_queue.h"
void raster_target(unsigned addr,unsigned w,unsigned h){
    flush_metal();
    output=addr;width=w;height=h;
    memset(zbuffer,0x3f,w*h*sizeof(float));
}
void clear_z(void){
    flush_metal();
    for(int i=0;i<width*height;i++)zbuffer[i]=1;
}
unsigned count_draws(void){return drawcalls;}
static void render_at_stack(uint64_t pc,uint32_t sp){
    if(sp>memsize-40)return;
    uint32_t args[10];memcpy(args,base+sp,sizeof(args));
    if(pc==0x90000){rs[args[2]&255]=args[3];return;}
    if(pc==0x90010){texaddr=args[3];return;}
    int indexed=pc==0x90030;
    uint32_t type=args[2],p=args[4],n=args[5],ip=indexed?args[6]:0,count=indexed?args[7]:n;
    if(!output||args[3]!=0x1c4||type<4||type>6||n>65536||count>196608||p>memsize-32*n||ip>memsize-2*count)return;
    uint16_t *tex=NULL;
    unsigned tw=0,th=0;
    int flags=!!rs[7]+2*!!rs[14]+8*!!rs[15]+16*!!rs[27];
    if(texaddr>=0x50004&&texaddr<0x90000){
        uint32_t meta[2];memcpy(meta,base+texaddr+4,8);
        tw=meta[1]&65535;th=(meta[1]>>16)&32767;
        if(tw&&th&&meta[0]+2ull*tw*th<=memsize)tex=(uint16_t*)(base+meta[0]);
        if(meta[1]>>31)flags|=4;
    }
    uint64_t before=mach_absolute_time();
    Vertex *vertices=(Vertex *)(base+p);
    uint16_t *indices=ip ? (uint16_t *)(base+ip) : NULL;
    uintptr_t target=(uintptr_t)(base+output);
    uintptr_t texture=(uintptr_t)tex;
    int alias=tex && target<texture+2ull*tw*th && texture<target+2ull*width*height;
    if (!gpu_enabled || alias || !queue_triangles(vertices,n,indices,count,type,tex,tw,th,flags)) {
        flush_metal();
        triangles((uint16_t *)(base+output),zbuffer,width,height,vertices,n,indices,count,type,tex,tw,th,flags);
    }
    ticks+=mach_absolute_time()-before;
    drawcalls++;
}
static void render_call(uc_engine *uc,uint64_t pc,uint32_t len,void *user){
    uint32_t sp;
    if (!uc_reg_read(uc,UC_X86_REG_ESP,&sp)) render_at_stack(pc,sp);
}
void call_raster_native(uint32_t pc,uint8_t *buf,uint32_t size,uint32_t sp){
    base=buf;
    memsize=size;
    render_at_stack(pc,sp);
}
int attach(uc_engine *uc,uint8_t *buf,uint32_t size){
    uc_hook h;
    base=buf;memsize=size;
    return uc_hook_add(uc,&h,UC_HOOK_CODE,render_call,NULL,0x90000,0x90030);
}
