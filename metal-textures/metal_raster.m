#import <Metal/Metal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    float x, y, z, q;
    uint32_t color, specular;
    float u, v;
} Vertex;
typedef struct { Vertex a,b,c; uint32_t flags,texture,tw,th; } Triangle;
typedef struct { uint32_t start,count; } Tile;
typedef struct { uint32_t width,height,tiles_across; } Target;

static id<MTLDevice> device;
static id<MTLCommandQueue> queue;
static id<MTLComputePipelineState> pipeline;
static id<MTLComputePipelineState> cached_pipelines[3];
static id<MTLLibrary> shader_library;
static id<MTLBuffer> staging[6];
static uint32_t tile_size=16;
static NSString *archive_directory;

static id<MTLComputePipelineState> load_pipeline(id<MTLFunction> kernel, unsigned size) {
    if (!archive_directory) return [device newComputePipelineStateWithFunction:kernel error:nil];

    NSString *name = [NSString stringWithFormat:@"%llu-%u.metalar", device.registryID, size];
    NSURL *url = [NSURL fileURLWithPath:[archive_directory stringByAppendingPathComponent:name]];
    MTLComputePipelineDescriptor *pipeline_desc = [MTLComputePipelineDescriptor new];
    pipeline_desc.computeFunction = kernel;
    MTLBinaryArchiveDescriptor *archive_desc = [MTLBinaryArchiveDescriptor new];
    archive_desc.url = url;
    id<MTLBinaryArchive> archive = [device newBinaryArchiveWithDescriptor:archive_desc error:nil];
    if (archive) {
        pipeline_desc.binaryArchives = @[archive];
        id<MTLComputePipelineState> cached =
            [device newComputePipelineStateWithDescriptor:pipeline_desc
                                                 options:MTLPipelineOptionFailOnBinaryArchiveMiss
                                              reflection:nil error:nil];
        if (cached) return cached;
    }

    id<MTLComputePipelineState> compiled = [device newComputePipelineStateWithFunction:kernel error:nil];
    if (compiled) {
        pipeline_desc.binaryArchives = @[];
        archive_desc.url = nil;
        archive = [device newBinaryArchiveWithDescriptor:archive_desc error:nil];
        if ([archive addComputePipelineFunctionsWithDescriptor:pipeline_desc error:nil]) {
            // Publish only a complete archive. A later launch can retry after any write failure.
            NSURL *temporary = [[url URLByDeletingLastPathComponent]
                URLByAppendingPathComponent:NSUUID.UUID.UUIDString];
            if ([archive serializeToURL:temporary error:nil]) {
                rename(temporary.fileSystemRepresentation, url.fileSystemRepresentation);
            }
            [[NSFileManager defaultManager] removeItemAtURL:temporary error:nil];
        }
    }
    return compiled;
}

static id<MTLComputePipelineState> pipeline_for_tile(unsigned size) {
    unsigned index=size==8 ? 0 : size==16 ? 1 : 2;
    if (cached_pipelines[index]) return cached_pipelines[index];
    NSError *error=nil;
    MTLFunctionConstantValues *values=[MTLFunctionConstantValues new];
    [values setConstantValue:&size type:MTLDataTypeUInt atIndex:0];
    id<MTLFunction> kernel=[shader_library newFunctionWithName:@"raster_tiles"
                                                constantValues:values error:&error];
    if (!kernel) return nil;
    cached_pipelines[index]=load_pipeline(kernel, size);
    return cached_pipelines[index];
}
int set_tile_size(unsigned size) {
    if (size!=8 && size!=16 && size!=32) return 1;
    if (shader_library) {
        id<MTLComputePipelineState> next=pipeline_for_tile(size);
        if (!next) return 2;
        pipeline=next;
    }
    tile_size=size;
    return 0;
}

int configure_raster_cached(const char *library_path, const char *cache_path) {
    @autoreleasepool {
        for (unsigned i=0; i<6; ++i) staging[i]=nil;
        device = MTLCreateSystemDefaultDevice();
        if (!device) return 1;
        archive_directory = cache_path ? [NSString stringWithUTF8String:cache_path] : nil;
        NSError *error = nil;
        NSString *source = [NSString stringWithContentsOfFile:[NSString stringWithUTF8String:library_path]
                                                   encoding:NSUTF8StringEncoding error:&error];
        if (!source) return 2;
        MTLCompileOptions *options = [MTLCompileOptions new];
        if (@available(macOS 15.0, *)) {
            options.mathMode = MTLMathModeSafe;
            options.mathFloatingPointFunctions = MTLMathFloatingPointFunctionsPrecise;
        } else {
            options.fastMathEnabled = NO;
        }
        id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
        if (error && !library) NSLog(@"Metal raster: %@", error.localizedDescription);
        if (!library) return 2;
        shader_library=library;
        for (unsigned i=0;i<3;i++) cached_pipelines[i]=nil;
        pipeline=pipeline_for_tile(tile_size);
        queue = [device newCommandQueue];
        return pipeline && queue ? 0 : 4;
    }
}

int configure_raster(const char *library_path) {
    return configure_raster_cached(library_path, NULL);
}

// The adapter waits for completion before returning, so each slot is reusable.

static id<MTLBuffer> upload(unsigned slot, const void *data, size_t size) {
    size_t required = size ? size : 4;
    if (staging[slot].length < required) {
        size_t capacity = required <= SIZE_MAX/2 ? required*2 : required;
        id<MTLBuffer> next = [device newBufferWithLength:capacity options:MTLResourceStorageModeShared];
        if (!next) return nil;
        staging[slot] = next;
    }
    if (size) memcpy(staging[slot].contents,data,size);
    return staging[slot];
}

int raster_metal(uint16_t *pixels, float *depth, uint32_t width, uint32_t height,
                 const Triangle *triangles, size_t num_triangles,
                 const uint16_t *textures, size_t num_texels,
                 const Tile *tiles, const uint32_t *indices, size_t num_indices) {
    @autoreleasepool {
        if (!pipeline || !width || !height || width > 2048 || height > 2048) return 1;
        if (!num_triangles || !num_indices) return 0;
        size_t count = (size_t)width*height;
        Target target = {width,height,(width+tile_size-1)/tile_size};
        size_t num_tiles = (size_t)target.tiles_across*((height+tile_size-1)/tile_size);
        id<MTLBuffer> color = upload(0,pixels,count*sizeof(*pixels));
        id<MTLBuffer> z = upload(1,depth,count*sizeof(*depth));
        id<MTLBuffer> tri = upload(2,triangles,num_triangles*sizeof(*triangles));
        id<MTLBuffer> tex = upload(3,textures,num_texels*sizeof(*textures));
        id<MTLBuffer> tile = upload(4,tiles,num_tiles*sizeof(*tiles));
        id<MTLBuffer> idx = upload(5,indices,num_indices*sizeof(*indices));
        if (!color || !z || !tri || !tex || !tile || !idx) return 2;
        id<MTLCommandBuffer> command = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
        if (!encoder) return 3;
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:color offset:0 atIndex:0];
        [encoder setBuffer:z offset:0 atIndex:1];
        [encoder setBuffer:tri offset:0 atIndex:2];
        [encoder setBuffer:tex offset:0 atIndex:3];
        [encoder setBuffer:tile offset:0 atIndex:4];
        [encoder setBuffer:idx offset:0 atIndex:5];
        [encoder setBytes:&target length:sizeof(target) atIndex:6];
        unsigned group_size=tile_size==8 ? 8 : 16;
        [encoder dispatchThreads:MTLSizeMake(width,height,1)
           threadsPerThreadgroup:MTLSizeMake(group_size,group_size,1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted) return 4;
        memcpy(pixels,color.contents,count*sizeof(*pixels));
        memcpy(depth,z.contents,count*sizeof(*depth));
        return 0;
    }
}

#include "bin_tiles.h"
