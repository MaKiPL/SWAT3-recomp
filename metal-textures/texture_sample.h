enum {
    LINEAR_MAG=1<<5, LINEAR_MIN=1<<6,
    MODE_U_SHIFT=7, MODE_V_SHIFT=9, MODE_MASK=3,
    MODE_WRAP=0, MODE_CLAMP=1, MODE_MIRROR=2
};
typedef struct { float r,g,b,a; } Sample;

static float address_coordinate(float x,unsigned mode) {
    if (mode==MODE_MIRROR) {
        float period=x-floorf(x*.5f)*2;
        return period<=1 ? period : 2-period;
    }
    if (mode==MODE_CLAMP) return fminf(1,fmaxf(0,x));
    return x-floorf(x);
}
static unsigned texel_index(int index,unsigned size,unsigned mode) {
    if (index<0) return mode==MODE_WRAP ? size-1 : 0;
    if ((unsigned)index>=size) return mode==MODE_WRAP ? 0 : size-1;
    return index;
}
static Sample decode_texel(unsigned value,int rgba4444) {
    if (rgba4444) return (Sample){(value>>8)&15,(value>>4)&15,value&15,value>>12};
    return (Sample){value>>11,(value>>5)&63,value&31,1.f};
}
static Sample interpolate_sample(Sample a,Sample b,float amount) {
    return (Sample){a.r+(b.r-a.r)*amount,a.g+(b.g-a.g)*amount,
                    a.b+(b.b-a.b)*amount,a.a+(b.a-a.a)*amount};
}
static Sample sample_linear(const uint16_t *texture,unsigned width,unsigned height,
                            float u,float v,unsigned mode_u,unsigned mode_v,int format) {
    float x=address_coordinate(u,mode_u)*width-.5f;
    float y=address_coordinate(v,mode_v)*height-.5f;
    int x0=floorf(x),y0=floorf(y);
    float tx=x-x0,ty=y-y0;
    unsigned px=texel_index(x0,width,mode_u),qx=texel_index(x0+1,width,mode_u);
    unsigned py=texel_index(y0,height,mode_v)*width,qy=texel_index(y0+1,height,mode_v)*width;
    Sample left=interpolate_sample(decode_texel(texture[py+px],format),
                                   decode_texel(texture[py+qx],format),tx);
    Sample right=interpolate_sample(decode_texel(texture[qy+px],format),
                                    decode_texel(texture[qy+qx],format),tx);
    Sample filtered=interpolate_sample(left,right,ty);
    if (format) return (Sample){filtered.r/15.f,filtered.g/15.f,filtered.b/15.f,filtered.a/15.f};
    return (Sample){filtered.r/31.f,filtered.g/63.f,filtered.b/31.f,1.f};
}
static int use_linear(Vertex a,Vertex b,Vertex c,float area,float u,float v,float q,
                      unsigned width,unsigned height,unsigned flags) {
    unsigned filtering=flags&(LINEAR_MAG|LINEAR_MIN);
    if (!filtering || filtering==(LINEAR_MAG|LINEAR_MIN)) return filtering!=0;
    float ux=a.q*a.u-c.q*c.u, vx=a.q*a.v-c.q*c.v, qx=a.q-c.q;
    float uy=b.q*b.u-c.q*c.u, vy=b.q*b.v-c.q*c.v, qy=b.q-c.q;
    float lx=(b.y-c.y)/area,mx=(c.y-a.y)/area;
    float ly=(c.x-b.x)/area,my=(a.x-c.x)/area;
    float dux=(lx*ux+mx*uy-u*(lx*qx+mx*qy))/q*width;
    float dvx=(lx*vx+mx*vy-v*(lx*qx+mx*qy))/q*height;
    float duy=(ly*ux+my*uy-u*(ly*qx+my*qy))/q*width;
    float dvy=(ly*vx+my*vy-v*(ly*qx+my*qy))/q*height;
    return (filtering&((dux*dux+dvx*dvx>1 || duy*duy+dvy*dvy>1) ? LINEAR_MIN : LINEAR_MAG))!=0;
}

enum { SRC_BLEND_SHIFT=11, DST_BLEND_SHIFT=15, ALPHA_TEXTURE=1<<19, ALPHA_DIFFUSE=1<<20 };

static unsigned blend_factor(unsigned mode,unsigned source,unsigned dest,unsigned alpha,unsigned fallback) {
    switch (mode) {
    case 1:return 0;
    case 2:return 255;
    case 3:return source;
    case 4:return 255-source;
    case 5:return alpha;
    case 6:return 255-alpha;
    case 7:return 255;  // RGB565 has no destination alpha.
    case 8:return 0;
    case 9:return dest;
    case 10:return 255-dest;
    default:return fallback;
    }
}
static int blend_channel(unsigned source,unsigned dest,unsigned alpha,unsigned src_mode,unsigned dst_mode) {
    unsigned src=blend_factor(src_mode,source,dest,alpha,alpha);
    unsigned dst=blend_factor(dst_mode,source,dest,alpha,255-alpha);
    unsigned mixed=(source*src+dest*dst)/255;
    return mixed<255 ? mixed : 255;
}
