"""Subset of DirectSound used by the local game, backed by portable PCM output."""

import atexit
import ctypes as C
from dataclasses import dataclass, replace
import struct
import time

from audio import PCMOutput, load_pcm_pan


INVALID = 0x80070057
UNSUPPORTED = 0x80004001
NO_DRIVER = 0x88780078
OUT_OF_MEMORY = 0x8007000e
DEVICE = 0x4a200
DEVICE_TABLE = 0x4a000
BUFFER_TABLE = 0x4a080
OBJECTS = range(0x4b000, 0x4f000, 16)
CRT_THREAD_ENTRY = 0x62cfd1
STREAM_WORKER = 0x585f90
STREAM_WAIT = 0x585fc0
STREAM_NEXT_WAIT = 0x586095
FIRST_THREAD_HANDLE = 0x78000000

DEVICE_ARGS = (3, 1, 1, 4, 2, 3, 3, 1, 2, 2, 2)
BUFFER_ARGS = (3, 1, 1, 2, 3, 4, 2, 2, 2, 2, 3, 8, 4, 2, 2, 2, 2, 2, 1, 5, 1)


def setup(write, imports):
    # Stub PCs share the existing DirectDraw/DirectShow hook range.
    for table, entry, label, methods in (
        (DEVICE_TABLE, 0x38500, "SoundDevice", DEVICE_ARGS),
        (BUFFER_TABLE, 0x38600, "SoundBuffer", BUFFER_ARGS),
    ):
        for index in range(len(methods)):
            function = entry + 4 * index
            write(table + 4 * index, function)
            imports[function] = f"{label}_{index}"
    write(DEVICE, DEVICE_TABLE)


@dataclass
class Sample:
    address: int
    size: int
    rate: int
    channels: int
    bits: int
    references: int = 1
    revision: int = 0

    @property
    def alignment(self):
        return self.channels * self.bits // 8

    def format_bytes(self):
        return struct.pack("<HHIIHHH", 1, self.channels, self.rate,
                           self.rate * self.alignment, self.alignment, self.bits, 0)


@dataclass
class Voice:
    sample: Sample
    flags: int
    frequency: int
    refs: int = 1
    volume: int = 0
    pan: int = 0
    cursor: int = 0
    playing: bool = False
    loop: bool = False
    rendered: bytes = b""
    render_key: tuple = ()


@dataclass
class StreamJob:
    argument: int
    buffer: int
    next_tick: float
    context: int
    event: int = 0


class Sound:
    def __init__(self, memory, read, write, put, arena):
        self.memory, self.read, self.write, self.put, self.arena = memory, read, write, put, arena
        self.voices = {}
        self.output = None
        self.output_error = False
        self.refs = 0
        self.speakers = 4
        self.jobs = {}
        self.next_job = FIRST_THREAD_HANDLE
        self.current_job = None
        self.native_pan = load_pcm_pan()
        atexit.register(self.close)

    def close(self):
        if self.output:
            self.output.close()
            self.output = None

    def start_thread(self, entry, context, thread_id):
        if entry != CRT_THREAD_ENTRY or not 0 < context <= len(self.memory) - 0x50:
            return 0
        if self.read(context + 0x48) != STREAM_WORKER:
            return 0
        argument = self.read(context + 0x4c)
        if not 0 < argument <= len(self.memory) - 12:
            return 0
        buffer = self.read(argument + 8)
        if buffer not in self.voices:
            return 0
        handle = self.next_job
        self.next_job += 1
        self.jobs[handle] = StreamJob(argument, buffer, float("inf"), context)
        if thread_id:
            self.write(thread_id, handle)
        return handle

    def resume_thread(self, handle):
        job = self.jobs.get(handle)
        if not job:
            return 0xffffffff
        if not job.context:
            return 0
        # The CRT writes the thread handle back into its context before ResumeThread.
        self.arena.free(job.context)
        job.context = 0
        job.next_tick = time.monotonic() + 0.1
        return 1

    def wait(self, caller, handle):
        if self.current_job:
            if caller == STREAM_WAIT:
                self.current_job.event = handle
                return 258
            if caller == STREAM_NEXT_WAIT:
                # The guest fills at most one chunk in this cooperative invocation.
                return 0
        finished = FIRST_THREAD_HANDLE <= handle < self.next_job and handle not in self.jobs
        return 0 if finished else 258

    def discard_job(self, handle):
        job = self.jobs.pop(handle, None)
        if job and job.context:
            self.arena.free(job.context)

    def signal(self, handle):
        for job_handle, job in tuple(self.jobs.items()):
            if job.event and job.event == handle:
                self.discard_job(job_handle)

    def run_workers(self, callback):
        if self.current_job or not self.jobs:
            return
        now = time.monotonic()
        for handle, job in tuple(self.jobs.items()):
            if job.buffer not in self.voices:
                self.discard_job(handle)
                continue
            if now < job.next_tick:
                continue
            self.current_job = job
            job.next_tick = now + 0.1
            try:
                callback(STREAM_WORKER, job.argument, callee_cleans=False)
            finally:
                self.current_job = None


    def create(self, arg):
        if not arg(2) or arg(3):
            return INVALID
        if not self.output and not self.output_error:
            try:
                self.output = PCMOutput()
            except OSError as error:
                self.output_error = True
                print(f"Game audio unavailable: {error}", flush=True)
        self.write(arg(2), DEVICE if self.output else 0)
        if not self.output:
            return NO_DRIVER
        self.refs += 1
        return 0

    def new_object(self, voice, address):
        handle = next((p for p in OBJECTS if p not in self.voices), 0)
        if not handle:
            return OUT_OF_MEMORY
        self.voices[handle] = voice
        self.write(handle, BUFFER_TABLE)
        self.write(address, handle)
        return 0

    def read_format(self, address):
        tag, channels, rate, _, alignment, bits = struct.unpack_from("<HHIIHH", self.memory, address)
        if (tag != 1 or channels not in (1, 2) or bits not in (8, 16)
                or alignment != channels * bits // 8 or not 100 <= rate <= 200000):
            raise ValueError("Unsupported DirectSound PCM format")
        return rate, channels, bits

    def device_call(self, method, arg):
        if method == 1:
            self.refs += 1
            return self.refs
        if method == 2:
            self.refs = max(0, self.refs - 1)
            return self.refs
        if method == 3:
            desc, output, outer = arg(2), arg(3), arg(4)
            if not desc or not output or outer or self.read(desc) < 20:
                return INVALID
            self.write(output, 0)
            flags, length, fmt = (self.read(desc + offset) for offset in (4, 8, 16))
            if flags & 1:
                sample = Sample(0, 0, 22050, 2, 16)
            else:
                if not fmt or not 0 < length <= 32 << 20:
                    return INVALID
                rate, channels, bits = self.read_format(fmt)
                if length % (channels * bits // 8):
                    return INVALID
                data = self.arena.malloc(length)
                if not data:
                    return OUT_OF_MEMORY
                sample = Sample(data, length, rate, channels, bits)
                self.put(data, (b"\x80" if bits == 8 else b"\0") * length)
            result = self.new_object(Voice(sample, flags, sample.rate), output)
            if result and sample.address:
                self.arena.free(sample.address)
            return result
        if method == 4:
            caps = arg(2)
            if not caps or self.read(caps) < 96:
                return INVALID
            self.put(caps + 4, bytes(92))
            self.write(caps + 4, 0x0f)  # Mono, stereo, 8-bit and 16-bit primary playback.
            self.write(caps + 8, 100)
            self.write(caps + 12, 200000)
            return 0
        if method == 5:
            source = self.voices.get(arg(2))
            if not source or not arg(3) or not source.sample.size:
                return INVALID
            result = self.new_object(replace(source, refs=1, cursor=0, playing=False), arg(3))
            if not result:
                source.sample.references += 1
            return result
        if method in (6, 7, 10):
            return 0
        if method == 8 and arg(2):
            self.write(arg(2), self.speakers)
            return 0
        if method == 9:
            self.speakers = arg(2)
            return 0
        if method == 0 and arg(3):
            self.write(arg(3), 0)
            return 0x80004002
        return UNSUPPORTED

    def sample_offset(self, voice):
        if not voice.sample.size:
            return 0
        frames = voice.cursor // self.output.frame_size
        src = frames * voice.frequency // self.output.rate
        return min(src * voice.sample.alignment, voice.sample.size - voice.sample.alignment)

    def lock(self, sample, arg):
        offset, count, first, first_count, second, second_count, flags = (arg(i) for i in range(2, 9))
        if flags & 2:
            offset, count = 0, sample.size
        if not sample.size or offset >= sample.size or count > sample.size or not first or not first_count:
            return INVALID
        available = min(count, sample.size - offset)
        remainder = count - available
        if remainder and not (second and second_count):
            return INVALID
        self.write(first, sample.address + offset)
        self.write(first_count, available)
        if second:
            self.write(second, sample.address if remainder else 0)
        if second_count:
            self.write(second_count, remainder)
        return 0

    def buffer_call(self, method, arg):
        handle = arg(1)
        voice = self.voices.get(handle)
        if not voice:
            return INVALID
        sample = voice.sample
        if method == 0 and arg(3):
            self.write(arg(3), 0)
            return 0x80004002
        if method == 1:
            voice.refs += 1
            return voice.refs
        if method == 2:
            voice.refs -= 1
            if not voice.refs:
                del self.voices[handle]
                for job_handle, job in tuple(self.jobs.items()):
                    if job.buffer == handle:
                        self.discard_job(job_handle)
                self.write(handle, 0)
                sample.references -= 1
                if not sample.references and sample.address:
                    self.arena.free(sample.address)
            return voice.refs
        if method == 3 and arg(2) and self.read(arg(2)) >= 20:
            self.put(arg(2) + 4, struct.pack("<IIII", voice.flags, sample.size, 0, 0))
            return 0
        if method == 4:
            offset = self.sample_offset(voice)
            if arg(2):
                self.write(arg(2), offset)
            if arg(3):
                self.write(arg(3), offset)
            return 0
        if method == 5:
            fmt = sample.format_bytes()
            if arg(4):
                self.write(arg(4), len(fmt))
            if arg(2):
                if arg(3) < 16:
                    return INVALID
                self.put(arg(2), fmt[:arg(3)])
            return 0
        if method in (6, 7, 8, 9) and arg(2):
            status = int(voice.playing) | (4 if voice.playing and voice.loop else 0)
            self.write(arg(2), (voice.volume, voice.pan, voice.frequency, status)[method - 6])
            return 0
        if method == 11:
            return self.lock(sample, arg)
        if method == 12:
            voice.playing = True
            voice.loop = bool(arg(4) & 1)
            self.pump()
            return 0
        if method == 13:
            if arg(2) >= sample.size:
                return INVALID
            frames = (arg(2) // sample.alignment) * self.output.rate // voice.frequency
            voice.cursor = frames * self.output.frame_size
            return 0
        if method == 14 and not sample.size and arg(2):
            sample.rate, sample.channels, sample.bits = self.read_format(arg(2))
            voice.frequency = sample.rate
            return 0
        if method == 15:
            voice.volume = max(-10000, min(0, C.c_int32(arg(2)).value))
            return 0
        if method == 16:
            voice.pan = max(-10000, min(10000, C.c_int32(arg(2)).value))
            return 0
        if method == 17:
            rate = arg(2) or sample.rate
            if not 100 <= rate <= 200000:
                return INVALID
            position = self.sample_offset(voice)
            voice.frequency = rate
            voice.cursor = (position // sample.alignment) * self.output.rate // rate * self.output.frame_size
            return 0
        if method == 18:
            voice.playing = False
            return 0
        if method == 19:
            sample.revision += 1
            return 0
        if method == 20:
            return 0
        return UNSUPPORTED

    def call(self, name, arg, back):
        if name == "DirectSoundCreate":
            return back(self.create(arg), 3)
        kind, index = name.split("_")
        method = int(index)
        device = kind == "SoundDevice"
        try:
            result = self.device_call(method, arg) if device else self.buffer_call(method, arg)
        except (ValueError, struct.error):
            result = INVALID
        return back(result, (DEVICE_ARGS if device else BUFFER_ARGS)[method])

    def render(self, voice):
        sample = voice.sample
        key = (sample.revision, voice.frequency)
        if key != voice.render_key:
            data = bytes(self.memory[sample.address:sample.address + sample.size])
            voice.rendered = self.output.convert(data, voice.frequency, sample.channels, sample.bits)
            voice.render_key = key
        return voice.rendered

    def pan(self, samples, position):
        if not position or not samples:
            return samples
        pcm = bytearray(samples)
        quiet_channel = int(position < 0)
        gain = 10 ** (-abs(position) / 2000)
        if self.native_pan and self.output.frame_size == 4 and len(pcm) % 4 == 0:
            buffer = C.c_char.from_buffer(pcm)
            self.native_pan(C.byref(buffer), len(pcm) // 4, quiet_channel, gain)
            return bytes(pcm)
        for offset in range(2 * quiet_channel, len(pcm), self.output.frame_size):
            value = struct.unpack_from("<h", pcm, offset)[0]
            struct.pack_into("<h", pcm, offset, round(value * gain))
        return bytes(pcm)

    def pump(self):
        if not self.output:
            return
        block = 512 * self.output.frame_size
        queued = self.output.queued_bytes
        if queued >= 2 * block:
            return
        block = 3 * block - queued
        active = [v for v in self.voices.values() if v.playing and v.sample.size]
        if not active:
            return
        destination = C.create_string_buffer(block)
        for voice in active:
            samples = self.render(voice)
            if not samples or voice.cursor >= len(samples):
                voice.playing = False
                voice.cursor = 0
                continue
            gain = round(128 * 10 ** (voice.volume / 2000))
            write = 0
            while write < block:
                count = min(block - write, len(samples) - voice.cursor)
                chunk = samples[voice.cursor:voice.cursor + count]
                self.output.mix(destination, write, self.pan(chunk, voice.pan), gain)
                voice.cursor += count
                write += count
                if voice.cursor == len(samples):
                    voice.cursor = 0
                    if not voice.loop:
                        voice.playing = False
                        break
        self.output.queue(destination.raw)
