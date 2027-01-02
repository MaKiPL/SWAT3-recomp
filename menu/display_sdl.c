#define SDL_MAIN_HANDLED
#include <SDL.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include <stdint.h>
#include <stdlib.h>

static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static int width, height, closed;
static int captured, center_x, center_y, delta_x, delta_y;
static uint32_t capture_until;
static FT_Library font_library;
static FT_Face font;

int set_relative_mouse(int enabled, int x, int y) {
    if (!enabled || !window || !(SDL_GetWindowFlags(window) & SDL_WINDOW_INPUT_FOCUS)) {
        if (captured) SDL_SetRelativeMouseMode(SDL_FALSE);
        captured = delta_x = delta_y = 0;
        return 0;
    }
    int previous = captured;
    if (!captured && SDL_SetRelativeMouseMode(SDL_TRUE) != 0) return 0;
    captured = 1;
    center_x = x;
    center_y = y;
    capture_until = SDL_GetTicks() + 350;
    return previous ? 1 : 2;
}

void read_relative_mouse(int *position) {
    position[0] = center_x + delta_x;
    position[1] = center_y + delta_y;
    delta_x = delta_y = 0;
}

void shutdown_display(void) {
    set_relative_mouse(0, 0, 0);
    if (texture) SDL_DestroyTexture(texture);
    if (renderer) SDL_DestroyRenderer(renderer);
    if (window) SDL_DestroyWindow(window);
    if (SDL_WasInit(SDL_INIT_VIDEO)) SDL_QuitSubSystem(SDL_INIT_VIDEO);
    if (font) FT_Done_Face(font);
    if (font_library) FT_Done_FreeType(font_library);
}

int load_display_font(const unsigned char *data, long size) {
    return FT_Init_FreeType(&font_library) || FT_New_Memory_Face(font_library, data, size, 0, &font);
}

int frame(const uint16_t *pixels, int w, int h) {
    if (closed) return 0;
    if (!window) {
        SDL_SetMainReady();
        if (SDL_InitSubSystem(SDL_INIT_VIDEO) != 0) return -1;
        window = SDL_CreateWindow("SWAT 3", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                  w, h, 0);
        if (!window) return -1;
        renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_ACCELERATED);
        if (!renderer) renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_SOFTWARE);
        if (!renderer) return -1;
    }
    if (w != width || h != height || !texture) {
        if (texture) SDL_DestroyTexture(texture);
        texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB565,
                                    SDL_TEXTUREACCESS_STREAMING, w, h);
        if (!texture) return -1;
        SDL_SetWindowSize(window, w, h);
        width = w;
        height = h;
    }
    if (SDL_UpdateTexture(texture, NULL, pixels, w * 2) ||
        SDL_RenderCopy(renderer, texture, NULL, NULL)) return -1;
    SDL_RenderPresent(renderer);
    return 1;
}

static int virtual_key(SDL_Keycode key) {
    if (key >= SDLK_a && key <= SDLK_z) return 'A' + key - SDLK_a;
    if (key >= SDLK_F1 && key <= SDLK_F12) return 0x70 + key - SDLK_F1;
    if (key >= SDLK_KP_1 && key <= SDLK_KP_9) return 0x61 + key - SDLK_KP_1;
    switch (key) {
        case SDLK_LEFT: return 0x25;
        case SDLK_UP: return 0x26;
        case SDLK_RIGHT: return 0x27;
        case SDLK_DOWN: return 0x28;
        case SDLK_LSHIFT: case SDLK_RSHIFT: return 0x10;
        case SDLK_LCTRL: case SDLK_RCTRL: return 0x11;
        case SDLK_LALT: case SDLK_RALT: return 0x12;
        case SDLK_PAUSE: return 0x13;
        case SDLK_CAPSLOCK: return 0x14;
        case SDLK_PAGEUP: return 0x21;
        case SDLK_PAGEDOWN: return 0x22;
        case SDLK_END: return 0x23;
        case SDLK_HOME: return 0x24;
        case SDLK_INSERT: return 0x2d;
        case SDLK_DELETE: return 0x2e;
        case SDLK_KP_0: return 0x60;
        case SDLK_KP_MULTIPLY: return 0x6a;
        case SDLK_KP_PLUS: return 0x6b;
        case SDLK_KP_MINUS: return 0x6d;
        case SDLK_KP_PERIOD: return 0x6e;
        case SDLK_KP_DIVIDE: return 0x6f;
        case SDLK_KP_ENTER: return 0x0d;
        default: return key > 0 && key < 127 ? key : 0;
    }
}

static unsigned key_scan(SDL_Scancode code) {
    static const unsigned char scans[SDL_NUM_SCANCODES] = {
        [SDL_SCANCODE_A]=30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50,
        49, 24, 25, 16, 19, 31, 20, 22, 47, 17, 45, 21, 44,
        [SDL_SCANCODE_1]=2, 3, 4, 5, 6, 7, 8, 9, 10, 11,
        [SDL_SCANCODE_RETURN]=28, 1, 14, 15, 57, 12, 13, 26, 27, 43,
        [SDL_SCANCODE_SEMICOLON]=39, 40, 41, 51, 52, 53, 58,
        [SDL_SCANCODE_F1]=59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 87, 88,
        [SDL_SCANCODE_INSERT]=82, 71, 73, 83, 79, 81, 77, 75, 80, 72,
        [SDL_SCANCODE_KP_DIVIDE]=53, 55, 74, 78, 28, 79, 80, 81, 75, 76, 77, 71, 72, 73, 82, 83,
        [SDL_SCANCODE_LCTRL]=29, 42, 56,
        [SDL_SCANCODE_RCTRL]=29, 54, 56,
    };
    return (unsigned)code < SDL_NUM_SCANCODES ? scans[code] : 0;
}

static int coordinate(int position, int motion, int center) {
    int64_t next = (int64_t)position + motion;
    if (next < -32768 - center) return -32768 - center;
    if (next > 32767 - center) return 32767 - center;
    return (int)next;
}

int poll_event(int *out) {
    if (closed || !window) return 0;
    if (captured && SDL_TICKS_PASSED(SDL_GetTicks(), capture_until)) set_relative_mouse(0, 0, 0);
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        if (event.type == SDL_QUIT || (event.type == SDL_WINDOWEVENT &&
                                     event.window.event == SDL_WINDOWEVENT_CLOSE)) {
            closed = 1;
            set_relative_mouse(0, 0, 0);
            return -1;
        }
        if (event.type == SDL_WINDOWEVENT && event.window.event == SDL_WINDOWEVENT_FOCUS_LOST) {
            set_relative_mouse(0, 0, 0);
            out[0] = 8; out[1] = out[2] = 0;
            return 1;
        }
        if (event.type == SDL_KEYDOWN || event.type == SDL_KEYUP) {
            int key = virtual_key(event.key.keysym.sym);
            if (!key) continue;
            out[0] = event.type == SDL_KEYDOWN ? 256 : 257;
            out[1] = key;
            out[2] = (int)(1u | key_scan(event.key.keysym.scancode) << 16 |
                           (event.type == SDL_KEYUP ? 0xc0000000u : 0));
            return 1;
        }
        int x, y;
        int buttons = SDL_GetMouseState(NULL, NULL);
        if (event.type == SDL_MOUSEMOTION) {
            out[0] = 512;
            x = event.motion.x;
            y = event.motion.y;
            buttons = event.motion.state;
            if (captured) {
                delta_x = coordinate(delta_x, event.motion.xrel, center_x);
                delta_y = coordinate(delta_y, event.motion.yrel, center_y);
            }
        } else if (event.type == SDL_MOUSEBUTTONDOWN || event.type == SDL_MOUSEBUTTONUP) {
            int button = event.button.button;
            if (button != SDL_BUTTON_LEFT && button != SDL_BUTTON_RIGHT) continue;
            out[0] = (button == SDL_BUTTON_LEFT ? 513 : 516) + (event.type == SDL_MOUSEBUTTONUP);
            if (event.type == SDL_MOUSEBUTTONDOWN) buttons |= SDL_BUTTON(button);
            else buttons &= ~SDL_BUTTON(button);
            x = event.button.x;
            y = event.button.y;
        } else continue;
        if (captured) {
            x = center_x + delta_x;
            y = center_y + delta_y;
        }
        out[1] = !!(buttons & SDL_BUTTON_LMASK) | (!!(buttons & SDL_BUTTON_RMASK) << 1);
        out[2] = (int)((uint16_t)x | ((uint32_t)(uint16_t)y << 16));
        return 1;
    }
    return 0;
}

int draw_text(uint16_t *pixels, int w, int h, int x, int y, const unsigned char *text,
              int length, int size, unsigned color, int *extent) {
    static const uint16_t cp1252[] = {
        0x20ac,0x81,0x201a,0x192,0x201e,0x2026,0x2020,0x2021,
        0x2c6,0x2030,0x160,0x2039,0x152,0x8d,0x17d,0x8f,
        0x90,0x2018,0x2019,0x201c,0x201d,0x2022,0x2013,0x2014,
        0x2dc,0x2122,0x161,0x203a,0x153,0x9d,0x17e,0x178
    };
    if (!font || FT_Set_Pixel_Sizes(font, 0, size)) return 0;
    int baseline = font->size->metrics.ascender >> 6;
    int advance = 0;
    uint16_t fg = ((color & 248) << 8) | ((color >> 5) & 2016) | ((color >> 19) & 31);
    for (int i = 0; i < length; ++i) {
        unsigned ch = text[i];
        if (ch >= 128 && ch < 160) ch = cp1252[ch - 128];
        if (FT_Load_Char(font, ch, pixels ? FT_LOAD_RENDER : FT_LOAD_DEFAULT)) continue;
        FT_GlyphSlot glyph = font->glyph;
        FT_Bitmap bitmap = glyph->bitmap;
        if (pixels && bitmap.pixel_mode == FT_PIXEL_MODE_GRAY) {
            int left = x + advance + glyph->bitmap_left;
            int top = y + baseline - glyph->bitmap_top;
            for (unsigned row = 0; row < bitmap.rows; ++row) {
                int py = top + (int)row;
                if (py < 0 || py >= h) continue;
                for (unsigned col = 0; col < bitmap.width; ++col) {
                    int px = left + (int)col;
                    if (px >= 0 && px < w && bitmap.buffer[(int)row * bitmap.pitch + col] >= 100)
                        pixels[py * w + px] = fg;
                }
            }
        }
        advance += glyph->advance.x >> 6;
    }
    extent[0] = advance;
    extent[1] = font->size->metrics.height >> 6;
    return 1;
}

#include "keyed_copy.h"
