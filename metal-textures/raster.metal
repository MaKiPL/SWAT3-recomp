#include <metal_stdlib>
using namespace metal;

constant uint tileSize [[function_constant(0)]];

struct Vertex {
    float x, y, z, q;
    uint color, specular;
    float u, v;
};
struct Triangle {
    Vertex a, b, c;
    uint flags, texture, tw, th;
};
struct Tile {
    uint start, count;
};
struct Target {
    uint width, height, tilesAcross;
};

static float edge(Vertex a, Vertex b, float x, float y) {
    return fma(b.x-a.x, y-a.y, -(b.y-a.y)*(x-a.x));
}
static uint wrap(float value, uint size) {
    return uint((value-floor(value))*size) % size;
}
static float interpolate(float a, float b, float c, float l, float m, float r) {
    return fma(r, c, fma(m, b, l*a));
}
static uint channel(uint a, uint b, uint c, uint shift, float l, float m, float r) {
    return uint(interpolate(float((a>>shift)&255), float((b>>shift)&255),
                            float((c>>shift)&255), l, m, r));
}

static float address_coordinate(float x, uint mode) {
    if (mode==1) return clamp(x,0.f,1.f);
    if (mode==2) {
        float period=x-floor(x*0.5f)*2;
        return period<=1 ? period : 2-period;
    }
    return x-floor(x);
}
static uint texel_index(int index,uint size,uint mode) {
    if (index<0) return mode==0 ? size-1 : 0;
    if (uint(index)>=size) return mode==0 ? 0 : size-1;
    return uint(index);
}
static float4 texel(uint value,bool rgba4444) {
    if (rgba4444) return float4((value>>8)&15,(value>>4)&15,value&15,value>>12);
    return float4(value>>11,(value>>5)&63,value&31,1.f);
}
static float4 sample_linear(const device ushort *texture,uint width,uint height,float u,float v,
                            uint mode_u,uint mode_v,bool format) {
    float x=address_coordinate(u,mode_u)*width-.5f;
    float y=address_coordinate(v,mode_v)*height-.5f;
    int x0=int(floor(x)),y0=int(floor(y));
    float tx=x-x0,ty=y-y0;
    uint px=texel_index(x0,width,mode_u),qx=texel_index(x0+1,width,mode_u);
    uint py=texel_index(y0,height,mode_v)*width,qy=texel_index(y0+1,height,mode_v)*width;
    float4 top=mix(texel(texture[py+px],format),texel(texture[py+qx],format),tx);
    float4 bottom=mix(texel(texture[qy+px],format),texel(texture[qy+qx],format),tx);
    return mix(top,bottom,ty)/(format ? float4(15.f) : float4(31.f,63.f,31.f,1.f));
}
static bool use_linear(Vertex a,Vertex b,Vertex c,float area,float u,float v,float q,
                       uint width,uint height,uint flags) {
    uint filter=flags&96;
    if (!filter || filter==96) return filter!=0;
    float3 ax=a.q*float3(a.u,a.v,1)-c.q*float3(c.u,c.v,1);
    float3 bx=b.q*float3(b.u,b.v,1)-c.q*float3(c.u,c.v,1);
    float3 dx=((b.y-c.y)*ax+(c.y-a.y)*bx)/area;
    float3 dy=((c.x-b.x)*ax+(a.x-c.x)*bx)/area;
    float2 dimensions=float2(width,height);
    float2 ux=(dx.xy-float2(u,v)*dx.z)/q*dimensions;
    float2 uy=(dy.xy-float2(u,v)*dy.z)/q*dimensions;
    return (filter & ((dot(ux,ux)>1 || dot(uy,uy)>1) ? 64 : 32))!=0;
}
static uint3 blend_factor(uint mode,uint3 source,uint3 dest,uint alpha,uint fallback) {
    switch (mode) {
    case 1:return uint3(0);
    case 2:return uint3(255);
    case 3:return source;
    case 4:return 255-source;
    case 5:return uint3(alpha);
    case 6:return uint3(255-alpha);
    case 7:return uint3(255);
    case 8:return uint3(0);
    case 9:return dest;
    case 10:return 255-dest;
    default:return uint3(fallback);
    }
}

kernel void raster_tiles(
    device ushort *pixels [[buffer(0)]],
    device float *depth [[buffer(1)]],
    const device Triangle *triangles [[buffer(2)]],
    const device ushort *textures [[buffer(3)]],
    const device Tile *tiles [[buffer(4)]],
    const device uint *indices [[buffer(5)]],
    constant Target &target [[buffer(6)]],
    uint2 xy [[thread_position_in_grid]]
) {
    if (xy.x >= target.width || xy.y >= target.height) return;
    uint pixel = xy.y * target.width + xy.x;
    Tile tile = tiles[(xy.y/tileSize) * target.tilesAcross + xy.x/tileSize];
    if (!tile.count) return;
    uint dest = pixels[pixel];
    float zbuffer = depth[pixel];
    float x = float(xy.x) + 0.5f, y = float(xy.y) + 0.5f;

    for (uint i = 0; i < tile.count; ++i) {
        const device Triangle &draw = triangles[indices[tile.start+i]];
        Vertex a = draw.a, b = draw.b, c = draw.c;
        float area = edge(a,b,c.x,c.y);
        if (!isfinite(area) || abs(area)<0.00001f) continue;
        float l = edge(b,c,x,y)/area, m = edge(c,a,x,y)/area, r = 1-l-m;
        if (!(l>=0 && m>=0 && r>=0)) continue;
        float z = interpolate(a.z,b.z,c.z,l,m,r);
        uint flags = draw.flags;
        if ((flags&1) && z>zbuffer) continue;
        uint red = channel(a.color,b.color,c.color,16,l,m,r);
        uint green = channel(a.color,b.color,c.color,8,l,m,r);
        uint blue = channel(a.color,b.color,c.color,0,l,m,r);
        uint alpha = channel(a.color,b.color,c.color,24,l,m,r);
        if (draw.tw && draw.th) {
            float q = interpolate(a.q,b.q,c.q,l,m,r);
            if (q==0) continue;
            float u = fma(r*c.q,c.u,fma(m*b.q,b.u,l*a.q*a.u))/q;
            float v = fma(r*c.q,c.v,fma(m*b.q,b.v,l*a.q*a.v))/q;
            if (!isfinite(u) || !isfinite(v)) continue;
            uint mode_u=(flags>>7)&3,mode_v=(flags>>9)&3;
            const device ushort *texture=textures+draw.texture;
            if (use_linear(a,b,c,area,u,v,q,draw.tw,draw.th,flags)) {
                float4 color=sample_linear(texture,draw.tw,draw.th,u,v,mode_u,mode_v,(flags&4)!=0);
                red=uint(red*color.r); green=uint(green*color.g); blue=uint(blue*color.b);
                if (flags&(1<<19)) alpha=uint(255*color.a);
                else if (!(flags&(1<<20))) alpha=uint(alpha*color.a);
            } else {
                uint px=mode_u ? texel_index(int(address_coordinate(u,mode_u)*draw.tw),draw.tw,mode_u) : wrap(u,draw.tw);
                uint py=mode_v ? texel_index(int(address_coordinate(v,mode_v)*draw.th),draw.th,mode_v) : wrap(v,draw.th);
                uint sample=texture[py*draw.tw+px];
                if (flags&4) {
                    if (flags&(1<<19)) alpha=255*(sample>>12)/15;
                    else if (!(flags&(1<<20))) alpha=alpha*(sample>>12)/15;
                    red=red*((sample>>8)&15)/15;
                    green=green*((sample>>4)&15)/15;
                    blue=blue*(sample&15)/15;
                } else {
                    if (flags&(1<<19)) alpha=255;
                    red=red*(sample>>11)/31;
                    green=green*((sample>>5)&63)/63;
                    blue=blue*(sample&31)/31;
                }
            }
        }
        if ((flags&8) && alpha<8) continue;
        if (flags&16) {
            uint3 source=uint3(red,green,blue);
            uint3 previous=uint3((dest>>11)*255/31,((dest>>5)&63)*255/63,(dest&31)*255/31);
            uint src_mode=(flags>>11)&15,dst_mode=(flags>>15)&15;
            uint3 color;
            if (src_mode==1 && dst_mode==3) {
                color=source*previous/255;
            } else if (src_mode==2 && dst_mode==2) {
                color=min(source+previous,uint3(255));
            } else {
                uint3 sf=blend_factor(src_mode,source,previous,alpha,alpha);
                uint3 df=blend_factor(dst_mode,source,previous,alpha,255-alpha);
                color=min((source*sf+previous*df)/255,uint3(255));
            }
            red=color.r;green=color.g;blue=color.b;
        }
        dest = ((red>>3)<<11)|((green>>2)<<5)|(blue>>3);
        if (flags&2) zbuffer=z;
    }
    pixels[pixel] = ushort(dest);
    depth[pixel] = zbuffer;
}
