"""Portable PCM output for the guest's Windows audio adapter."""

import ctypes as C
from ctypes.util import find_library
import os
from pathlib import Path
import sys


class AudioSpec(C.Structure):
    _fields_ = [
        ("frequency", C.c_int),
        ("format", C.c_uint16),
        ("channels", C.c_uint8),
        ("silence", C.c_uint8),
        ("samples", C.c_uint16),
        ("padding", C.c_uint16),
        ("size", C.c_uint32),
        ("callback", C.c_void_p),
        ("userdata", C.c_void_p),
    ]


PCM_U8 = 0x0008
PCM_S16_LE = 0x8010
AUDIO_SUBSYSTEM = 0x10


def load_sdl():
    if path := os.getenv("SWAT3_SDL2_LIBRARY"):
        return C.CDLL(path)
    candidates = [find_library("SDL2")]
    if sys.platform == "darwin":
        candidates += [
            "/opt/homebrew/lib/libSDL2-2.0.0.dylib",
            "/usr/local/lib/libSDL2-2.0.0.dylib",
            "libSDL2-2.0.0.dylib",
        ]
    elif sys.platform == "win32":
        candidates.append("SDL2.dll")
    else:
        candidates.append("libSDL2-2.0.so.0")
    for path in candidates:
        if path:
            try:
                return C.CDLL(path)
            except OSError:
                continue
    raise OSError("SDL2 is required for game audio")


def load_pcm_pan():
    suffix = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")
    try:
        lib = C.CDLL(str(Path(__file__).with_name(f"pcm{suffix}")))
    except OSError:
        return None
    pan = lib.pan_stereo_s16le
    pan.argtypes = [C.c_void_p, C.c_size_t, C.c_uint, C.c_double]
    pan.restype = None
    return pan


class PCMOutput:
    rate = 48000
    channels = 2
    frame_size = 4

    def __init__(self):
        sdl = self.sdl = load_sdl()
        u8, u16, u32 = C.c_uint8, C.c_uint16, C.c_uint32
        ptr, integer = C.c_void_p, C.c_int
        functions = {
            "SDL_InitSubSystem": (integer, u32),
            "SDL_QuitSubSystem": (None, u32),
            "SDL_GetError": (C.c_char_p,),
            "SDL_OpenAudioDevice": (u32, C.c_char_p, integer, C.POINTER(AudioSpec), C.POINTER(AudioSpec), integer),
            "SDL_CloseAudioDevice": (None, u32),
            "SDL_PauseAudioDevice": (None, u32, integer),
            "SDL_QueueAudio": (integer, u32, ptr, u32),
            "SDL_GetQueuedAudioSize": (u32, u32),
            "SDL_ClearQueuedAudio": (None, u32),
            "SDL_NewAudioStream": (ptr, u16, u8, integer, u16, u8, integer),
            "SDL_FreeAudioStream": (None, ptr),
            "SDL_AudioStreamPut": (integer, ptr, ptr, integer),
            "SDL_AudioStreamAvailable": (integer, ptr),
            "SDL_AudioStreamFlush": (integer, ptr),
            "SDL_AudioStreamGet": (integer, ptr, ptr, integer),
            "SDL_MixAudioFormat": (None, ptr, ptr, u16, u32, integer),
        }
        for name, (result, *args) in functions.items():
            fn = getattr(sdl, name)
            fn.restype = result
            fn.argtypes = args
        if sdl.SDL_InitSubSystem(AUDIO_SUBSYSTEM):
            raise self.error()
        wanted = AudioSpec(self.rate, PCM_S16_LE, self.channels, 0, 512)
        self.device = sdl.SDL_OpenAudioDevice(None, 0, C.byref(wanted), None, 0)
        if not self.device:
            error = self.error()
            sdl.SDL_QuitSubSystem(AUDIO_SUBSYSTEM)
            raise error
        sdl.SDL_PauseAudioDevice(self.device, 0)

    def error(self):
        return OSError(self.sdl.SDL_GetError().decode(errors="replace"))

    def close(self):
        if self.device:
            self.sdl.SDL_CloseAudioDevice(self.device)
            self.device = 0
            self.sdl.SDL_QuitSubSystem(AUDIO_SUBSYSTEM)

    @property
    def queued_bytes(self):
        return self.sdl.SDL_GetQueuedAudioSize(self.device)

    def pause(self, paused):
        self.sdl.SDL_PauseAudioDevice(self.device, int(paused))

    def clear(self):
        self.sdl.SDL_ClearQueuedAudio(self.device)

    def queue(self, samples):
        if len(samples) % self.frame_size:
            raise ValueError("Incomplete PCM output frame")
        if self.sdl.SDL_QueueAudio(self.device, samples, len(samples)):
            raise self.error()

    def convert(self, samples, source_rate, channels, bits):
        if bits not in (8, 16) or channels not in (1, 2):
            raise ValueError("Unsupported PCM format")
        if not samples:
            return b""
        if (source_rate, channels, bits) == (self.rate, self.channels, 16):
            return samples
        sdl = self.sdl
        stream = sdl.SDL_NewAudioStream(
            PCM_U8 if bits == 8 else PCM_S16_LE, channels, source_rate,
            PCM_S16_LE, self.channels, self.rate,
        )
        if not stream:
            raise self.error()
        try:
            if sdl.SDL_AudioStreamPut(stream, samples, len(samples)) or sdl.SDL_AudioStreamFlush(stream):
                raise self.error()
            size = sdl.SDL_AudioStreamAvailable(stream)
            if size < 0:
                raise self.error()
            output = C.create_string_buffer(size)
            used = sdl.SDL_AudioStreamGet(stream, output, size)
            if used < 0:
                raise self.error()
            return output.raw[:used]
        finally:
            sdl.SDL_FreeAudioStream(stream)

    def mix(self, destination, offset, samples, volume):
        if not 0 <= offset <= len(destination) - len(samples):
            raise ValueError("PCM mix outside output buffer")
        self.sdl.SDL_MixAudioFormat(
            C.byref(destination, offset), samples, PCM_S16_LE, len(samples), volume,
        )
