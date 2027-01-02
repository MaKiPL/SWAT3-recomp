#include <math.h>
#include <stddef.h>
#include <stdint.h>

// Apply DirectSound pan to the quieter channel of interleaved little-endian PCM.
void pan_stereo_s16le(uint8_t *pcm, size_t frames, unsigned channel, double gain) {
    for (size_t frame = 0; frame < frames; ++frame) {
        uint8_t *sample = pcm + 4 * frame + 2 * channel;
        int encoded = sample[0] | (sample[1] << 8);
        int signed_sample = encoded < 32768 ? encoded : encoded - 65536;
        double scaled = signed_sample * gain;
        int center = (int)scaled;
        double fraction = fabs(scaled - center);
        int step = fraction > 0.5 || (fraction == 0.5 && center % 2 != 0);
        uint16_t result = (uint16_t)(center + (scaled < 0 ? -step : step));
        sample[0] = (uint8_t)result;
        sample[1] = (uint8_t)(result >> 8);
    }
}
