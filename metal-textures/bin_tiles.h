/* Included after the raster ABI types. Generates ordered per-tile primitive lists. */
#include <math.h>
#include <stdlib.h>

typedef struct { uint32_t left, top, right, bottom; } TileBounds;

static TileBounds tile_bounds(const Triangle *tri, uint32_t across, uint32_t down) {
    float x0 = fminf(tri->a.x, fminf(tri->b.x, tri->c.x));
    float y0 = fminf(tri->a.y, fminf(tri->b.y, tri->c.y));
    float x1 = fmaxf(tri->a.x, fmaxf(tri->b.x, tri->c.x));
    float y1 = fmaxf(tri->a.y, fmaxf(tri->b.y, tri->c.y));
    return (TileBounds){
        fminf(across, fmaxf(0, floorf(x0/tile_size))),
        fminf(down, fmaxf(0, floorf(y0/tile_size))),
        fminf(across, fmaxf(0, floorf(x1/tile_size)+1)),
        fminf(down, fmaxf(0, floorf(y1/tile_size)+1)),
    };
}

int raster_metal_batch(uint16_t *pixels, float *depth, uint32_t width, uint32_t height,
                       const Triangle *triangles, size_t num_triangles,
                       const uint16_t *textures, size_t num_texels) {
    if (!width || !height || width>2048 || height>2048 || num_triangles>65536) return 1;
    if (!num_triangles) return 0;
    uint32_t across=(width+tile_size-1)/tile_size, down=(height+tile_size-1)/tile_size;
    size_t num_tiles=(size_t)across*down;
    Tile *tiles=calloc(num_tiles,sizeof(*tiles));
    TileBounds *bounds=malloc(num_triangles*sizeof(*bounds));
    uint32_t *order=NULL;
    int result=2;
    if (!tiles || !bounds) goto done;
    for (size_t i=0; i<num_triangles; ++i) {
        TileBounds b=bounds[i]=tile_bounds(triangles+i,across,down);
        for (uint32_t y=b.top; y<b.bottom; ++y)
            for (uint32_t x=b.left; x<b.right; ++x)
                ++tiles[(size_t)y*across+x].count;
    }
    size_t total=0;
    for (size_t tile=0; tile<num_tiles; ++tile) {
        tiles[tile].start=(uint32_t)total;
        total+=tiles[tile].count;
        tiles[tile].count=0;
    }
    if (total>16*1024*1024) goto done;
    if (!total) { result=0; goto done; }
    order=malloc(total*sizeof(*order));
    if (!order) goto done;
    for (uint32_t i=0; i<num_triangles; ++i) {
        TileBounds b=bounds[i];
        for (uint32_t y=b.top; y<b.bottom; ++y) {
            for (uint32_t x=b.left; x<b.right; ++x) {
                Tile *tile=tiles+(size_t)y*across+x;
                order[tile->start+tile->count++]=i;
            }
        }
    }
    result=raster_metal(pixels,depth,width,height,triangles,num_triangles,
                        textures,num_texels,tiles,order,total);
done:
    free(order);
    free(bounds);
    free(tiles);
    return result;
}
