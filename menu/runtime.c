#include <stdint.h>
#include <string.h>
typedef uint32_t U;
typedef unsigned char B;
static U read32(B *p){U a; memcpy(&a,p,4); return a;}
static void write32(B *p,U x){memcpy(p,&x,4);}
static U fail(U *r,U code){r[9]=code;return 0;}
// r[29] = guest memory size, r[30] = aligned arena start. Header: span | used.
__attribute__((visibility("hidden"))) U crt(B *m,U *r,U id){
    U sp=r[4],end=r[29]&~15u,first=r[30];
    if(end<32 || sp>end-8)return fail(r,id);
    U arg=read32(m+sp+4),ret=read32(m+sp);
    if(id==0x62acf9){r[0]=arg;return fail(r,id);}
    if(!first || first%16 || first>end-32)return fail(r,id);
    int alloc=id==0x62a8fc;
    if(alloc)r[0]=0;
    if(!read32(m+first))write32(m+first,end-first);
    U prev=0;
    for(U p=first;p<end;){
        U tag=read32(m+p),n=tag&~1u;
        if(n<32 || n%16 || n>end-p)return fail(r,id);
        if(alloc && !(tag&1) && arg<=n-16){
            U need=16+(((arg?arg:1)+15)&~15u);
            if(n-need>=32){write32(m+p+need,n-need);n=need;}
            write32(m+p,n|1);r[0]=p+16;break;
        }
        if(!alloc){
            if(!arg)break;
            if(p+16==arg){
                if(!(tag&1))return fail(r,id);
                if(p+n<end){
                    U next=read32(m+p+n);
                    if(!(next&1)){
                        if(next<32 || next%16 || next>end-p-n)return fail(r,id);
                        n+=next;
                    }
                }
                if(prev && !(read32(m+prev)&1)){n+=p-prev;p=prev;}
                write32(m+p,n);break;
            }
            if(p+n==end)return fail(r,id);
        }
        prev=p;p+=n;
    }
    r[4]+=4;return ret;
}
// Forward direction only. Each iteration must observe earlier writes.
__attribute__((visibility("hidden"))) U strings32(B *m,U *r,U kind,U size,U pc){
    while(r[1]){
        if(r[29]<size || r[7]>r[29]-size || (kind==0 && r[6]>r[29]-size))return fail(r,pc);
        B *d=m+r[7];
        int stop=0;
        if(kind==0){U x=0;memcpy(&x,m+r[6],size);memcpy(d,&x,size);r[6]+=size;}
        if(kind==1)memcpy(d,r,size);
        if(kind==2)stop=*d==(B)r[0];
        r[7]+=size;r[1]--;
        if(stop)break;
    }
    return 1;
}
