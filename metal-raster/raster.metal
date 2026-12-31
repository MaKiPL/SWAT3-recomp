#include <metal_stdlib>
using namespace metal;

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
    Tile tile = tiles[(xy.y/16) * target.tilesAcross + xy.x/16];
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
            uint texel = textures[draw.texture + wrap(v,draw.th)*draw.tw + wrap(u,draw.tw)];
            if (flags&4) {
                alpha = alpha*(texel>>12)/15;
                red = red*((texel>>8)&15)/15;
                green = green*((texel>>4)&15)/15;
                blue = blue*(texel&15)/15;
            } else {
                red = red*(texel>>11)/31;
                green = green*((texel>>5)&63)/63;
                blue = blue*(texel&31)/31;
            }
        }
        if ((flags&8) && alpha<8) continue;
        if (flags&16) {
            red = (red*alpha+(dest>>11)*255/31*(255-alpha))/255;
            green = (green*alpha+((dest>>5)&63)*255/63*(255-alpha))/255;
            blue = (blue*alpha+(dest&31)*255/31*(255-alpha))/255;
        }
        dest = ((red>>3)<<11)|((green>>2)<<5)|(blue>>3);
        if (flags&2) zbuffer=z;
    }
    pixels[pixel] = ushort(dest);
    depth[pixel] = zbuffer;
}
