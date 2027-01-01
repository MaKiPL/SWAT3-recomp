/* Included by the existing Direct3D adapter after the raster state. */
typedef struct { Vertex a,b,c; uint32_t flags,texture,tw,th; } Triangle;
extern int raster_metal_batch(uint16_t *, float *, uint32_t, uint32_t, const Triangle *,
                              size_t, const uint16_t *, size_t);
typedef struct { const uint16_t *source; uint32_t width,height,offset; } Texture;
enum { TRI_CAPACITY=16384, TEX_CAPACITY=256, TEXELS_CAPACITY=8*1024*1024 };
static Triangle *pending;
static uint16_t *texels;
static Texture textures[TEX_CAPACITY];
static unsigned triangle_count, texture_count, texel_count;
static unsigned gpu_batches, cpu_batches, gpu_failures;
static unsigned audit_pixels, audit_mismatches, audit_depth_mismatches, audit_large_color_delta;
static int audit_enabled, gpu_enabled=1;
void enable_raster_audit(void) { audit_enabled=1; }


static void replay_cpu_to(uint16_t *pixels, float *depth) {
    for (unsigned i=0; i<triangle_count; ++i) {
        Triangle *t=pending+i;
        Vertex vertices[]={t->a,t->b,t->c};
        triangles(pixels,depth,width,height,vertices,3,NULL,3,4,
                  t->tw && t->th ? texels+t->texture : NULL,t->tw,t->th,t->flags);
    }
}

void flush_metal(void) {
    if (!triangle_count) return;
    uint64_t before=mach_absolute_time();
    uint16_t *pixels=(uint16_t *)(base+output);
    if (triangle_count<16) {
        replay_cpu_to(pixels,zbuffer);
        ++cpu_batches;
    } else {
        unsigned count=width*height;
        int audit=audit_enabled && !audit_pixels && triangle_count>=128;
        uint16_t *ref=audit ? malloc(count*sizeof(*ref)) : NULL;
        float *ref_depth=audit ? malloc(count*sizeof(*ref_depth)) : NULL;
        if (ref && ref_depth) {
            memcpy(ref,pixels,count*sizeof(*ref));
            memcpy(ref_depth,zbuffer,count*sizeof(*ref_depth));
        }
        int status=raster_metal_batch(pixels,zbuffer,width,height,pending,triangle_count,texels,texel_count);
        if (status) { ++gpu_failures; replay_cpu_to(pixels,zbuffer); }
        else {
            ++gpu_batches;
            if (ref && ref_depth) {
                replay_cpu_to(ref,ref_depth);
                for (unsigned i=0; i<count; ++i) {
                    if (ref[i]!=pixels[i]) {
                        ++audit_mismatches;
                        int dr=(int)(ref[i]>>11)-(int)(pixels[i]>>11);
                        int dg=(int)((ref[i]>>5)&63)-(int)((pixels[i]>>5)&63);
                        int db=(int)(ref[i]&31)-(int)(pixels[i]&31);
                        audit_large_color_delta += abs(dr)>1 || abs(dg)>1 || abs(db)>1;
                    }
                    audit_depth_mismatches += fabsf(ref_depth[i]-zbuffer[i])>1e-6f;
                }
                audit_pixels=count;
            }
        }
        free(ref);
        free(ref_depth);
    }
    ticks+=mach_absolute_time()-before;
    triangle_count=texture_count=texel_count=0;
}

void set_raster_gpu(int enabled) {
    flush_metal();
    gpu_enabled=enabled!=0;
}

void metal_raster_stats(unsigned out[7]) {
    out[0]=gpu_batches;
    out[1]=cpu_batches;
    out[2]=gpu_failures;
    out[3]=audit_pixels;
    out[4]=audit_mismatches;
    out[5]=audit_depth_mismatches;
    out[6]=audit_large_color_delta;
}

static int queue_triangles(Vertex *vertices, uint32_t vertex_count, uint16_t *indices,
                           uint32_t count, uint32_t type, uint16_t *texture,
                           uint32_t tw,uint32_t th,uint32_t flags) {
    if (count < 3) return 1;
    unsigned required = type==4 ? count/3 : count-2;
    uint64_t tex_size = texture ? (uint64_t)tw*th : 0;
    if (required>TRI_CAPACITY || tex_size>TEXELS_CAPACITY) return 0;
    if (!pending) pending=malloc(TRI_CAPACITY*sizeof(*pending));
    if (!texels) texels=malloc(TEXELS_CAPACITY*sizeof(*texels));
    if (!pending || !texels) return 0;
    if (required>TRI_CAPACITY-triangle_count) flush_metal();

    uint32_t offset=0;
    if (tex_size) {
        unsigned i=0;
        while (i<texture_count && (textures[i].source!=texture ||
               textures[i].width!=tw || textures[i].height!=th)) ++i;
        if (i<texture_count) {
            offset=textures[i].offset;
        } else {
            if (texture_count==TEX_CAPACITY || tex_size>TEXELS_CAPACITY-texel_count) flush_metal();
            offset=texel_count;
            memcpy(texels+offset,texture,tex_size*sizeof(*texels));
            textures[texture_count++]=(Texture){texture,tw,th,offset};
            texel_count+=(unsigned)tex_size;
        }
    } else {
        tw=th=0;
    }
    for (unsigned i=2; i<count; i+=type==4 ? 3 : 1) {
        unsigned a=type==6 ? 0 : i-2,b=i-1,c=i;
        if (indices) { a=indices[a]; b=indices[b]; c=indices[c]; }
        if (a>=vertex_count || b>=vertex_count || c>=vertex_count) continue;
        pending[triangle_count++]=(Triangle){vertices[a],vertices[b],vertices[c],flags,offset,tw,th};
    }
    return 1;
}
