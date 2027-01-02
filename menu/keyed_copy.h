#include <stdint.h>

// Source color key for DirectDraw RGB565. Preserve untouched pixels.
void keyed_copy(uint16_t *dst, const uint16_t *src, int width, int height,
                int dpitch, int spitch, unsigned low, unsigned high) {
    for(int y=0;y<height;y++,dst+=dpitch,src+=spitch) {
        for(int x=0;x<width;x++) {
            unsigned pixel=src[x];
            if(pixel<low || pixel>high) dst[x]=pixel;
        }
    }
}
