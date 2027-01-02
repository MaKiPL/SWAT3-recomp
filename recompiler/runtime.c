#include <stdint.h>
#include <string.h>
#include <math.h>
typedef uint32_t U;
typedef unsigned char B;
static U read32(B *p){U a; memcpy(&a,p,4); return a;}
static void write32(B *p,U x){memcpy(p,&x,4);}
static U fail(U *r,U code){r[9]=code;return 0;}
__attribute__((visibility("hidden"))) double guest_fp_scale(double value,double power){
    if(isnan(power))return power;
    // These limits already force overflow or underflow for finite binary64.
    int scale=power>4096 ? 4096 : power< -4096 ? -4096 : (int)power;
    return scalbn(value,scale);
}
__attribute__((visibility("hidden"))) double guest_fp_remainder(double value,double divisor,U *status){
    int quotient=0;
    double nearest=remquo(value,divisor,&quotient);
    if(isfinite(nearest)){
        unsigned bits=(unsigned)(!!signbit(value)==!!signbit(divisor) ? quotient : -quotient);
        if(nearest!=0 && !!signbit(nearest)!=!!signbit(value))
            --bits;
        *status=(*status&~0x4700u)|((bits&4)<<6)|((bits&1)<<9)|((bits&2)<<13);
    }else{
        *status=(*status&~0x400u)|1;
    }
    return fmod(value,divisor);
}
__attribute__((visibility("hidden"))) double load_guest_f80(const B *bytes){
    uint64_t mantissa;
    uint16_t sign_exponent;
    memcpy(&mantissa,bytes,sizeof(mantissa));
    memcpy(&sign_exponent,bytes+8,sizeof(sign_exponent));
    unsigned exponent=sign_exponent&0x7fff;
    double value=exponent==0x7fff
        ? (mantissa==UINT64_C(0x8000000000000000) ? INFINITY : NAN)
        : ldexp((double)mantissa,(exponent ? (int)exponent : 1)-16446);
    return (sign_exponent&0x8000) ? -value : value;
}
__attribute__((visibility("hidden"))) U guest_memmove(B *m,U *r){
    U sp=r[4],size=r[29];
    if(size<16 || sp>size-16)return 0;
    U ret=read32(m+sp),dst=read32(m+sp+4),src=read32(m+sp+8),count=read32(m+sp+12);
    if(count && (count>size || dst>size-count || src>size-count))return 0;
    if(count)memmove(m+dst,m+src,count);
    r[0]=dst;
    r[4]+=4;
    return ret;
}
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

__attribute__((visibility("hidden"))) U strings32_flags(B *m,U *r,U kind,U size,U pc){
    U limit=r[29],mask=size==4 ? UINT32_MAX : (1u<<(size*8))-1;
    U sign=(mask>>1)+1,step=r[32]&1024 ? 0u-size : size;
    if(kind<2 && step==size)return strings32(m,r,kind,size,pc);
    int from_source=kind==0 || kind==3 || kind==4;
    while(r[1]){
        if(limit<size || r[7]>limit-size || (from_source && r[6]>limit-size))return fail(r,pc);
        U source=r[0]&mask,destination=0;
        if(from_source){
            source=0;
            memcpy(&source,m+r[6],size);
            r[6]+=step;
        }
        if(kind<2)memcpy(m+r[7],&source,size);
        else memcpy(&destination,m+r[7],size);
        r[7]+=step;
        --r[1];
        if(kind>=2){
            U result=(source-destination)&mask;
            U flags=(source<destination) | (!__builtin_parity(result&255)<<2) |
                ((source^destination^result)&16) | (!result<<6) |
                ((result&sign) ? 128 : 0) |
                (((source^destination)&(source^result)&sign) ? 2048 : 0);
            r[32]=(r[32]&~0x8d5u)|flags;
            if((kind==2 || kind==4) ? !result : result!=0)break;
        }
    }
    return 1;
}
