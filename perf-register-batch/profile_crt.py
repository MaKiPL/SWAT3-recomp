"""Measure runtime boundaries while running the existing mission benchmark."""
from collections import Counter
import ctypes as C
import os
import fallback_batch
from pathlib import Path
import runpy
import sys
from time import perf_counter_ns

from unicorn import Uc, UcError

baseline = Path(sys.argv[1]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *sys.argv[2:]]

import screen
sys.modules["fallback"] = fallback_batch
shim = C.CDLL(str(Path(__file__).with_name("native_crt.dylib")))
shim.attach_crt.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32]


def with_native_crt(*args):
    cpu = Uc(*args)
    original_map = cpu.mem_map_ptr

    def map_memory(address, size, permissions, pointer):
        original_map(address, size, permissions, pointer)
        status = shim.attach_crt(cpu._uch, pointer, size)
        if status:
            raise UcError(status)

    cpu.mem_map_ptr = map_memory
    return cpu


fallback_batch.Uc = with_native_crt

original_emu = Uc.emu_start
original_frame = screen.lib.frame
original_present = screen.present
counts = Counter()
durations = Counter()
metal_ns = 0


def emu_start(cpu, begin, *args, **kwargs):
    started = perf_counter_ns()
    try:
        return original_emu(cpu, begin, *args, **kwargs)
    finally:
        if 5 <= screen.mission_frames < 150:
            durations[begin] += perf_counter_ns() - started
            counts[begin] += 1


def metal_frame(*args):
    global metal_ns
    started = perf_counter_ns()
    try:
        return original_frame(*args)
    finally:
        if 5 <= screen.mission_frames < 150:
            metal_ns += perf_counter_ns() - started


def present(*args):
    original_present(*args)
    if screen.mission_frames == 150 and not present.reported:
        present.reported = True
        print("profile emu_calls", counts.total(), "emu_ns", durations.total(),
              "metal_frame_ns", metal_ns)
        for address, duration in durations.most_common(12):
            print("profile entry", hex(address), counts[address], duration)
        screen.events.append((18, 0, 0))


present.reported = False
Uc.emu_start = emu_start
screen.lib.frame = metal_frame
screen.present = present
screen.capture = lambda *_: None
runpy.run_path(sys.argv[0], run_name="__main__")
