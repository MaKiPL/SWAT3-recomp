"""Measure runtime boundaries while running the existing mission benchmark."""
from collections import Counter
import os
import fallback_stack
from pathlib import Path
import sys
from time import perf_counter_ns

from unicorn import Uc

baseline = Path(sys.argv[1]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *sys.argv[2:]]

import screen
sys.modules["fallback"] = fallback_stack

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
entry = Path(sys.argv[0])
source = entry.read_text()
old_route = "    if a in (0x557a20,0x557f80):return original(a)"
new_route = "    if a==0x557f80:return original(a)"
if source.count(old_route) != 1:
    raise RuntimeError("The reference runtime routing has changed")
source = source.replace(old_route, new_route)
old_fallback = "        if a in names:return original(a)"
if source.count(old_fallback) != 1:
    raise RuntimeError("The reference fallback selection has changed")
source = source.replace(old_fallback, "        if a in names or a==0x404510:return original(a)")
old_library = "lib=C.CDLL(str(Path('start.dylib').resolve()))"
if source.count(old_library) != 1:
    raise RuntimeError("The reference library setup has changed")
source = source.replace(old_library, "lib=C.CDLL(str(optimized_library))")
old_invoke = "    try:return run(a)"
new_invoke = """    try:
        expected = rd(R[4])
        result = run(a)
        if result != expected:
            mismatches.append((a, expected, result, R[9]))
        return result"""
if source.count(old_invoke) != 1:
    raise RuntimeError("The reference dispatch has changed")
source = source.replace(old_invoke, new_invoke)
old_exit = "    if result!=0xdead0000:sys.exit(2)"
new_exit = """    if result!=0xdead0000:
        for record in mismatches:
            print("profile continuation", *(hex(value) for value in record))
        sys.exit(2)"""
if source.count(old_exit) != 1:
    raise RuntimeError("The reference exit has changed")
source = source.replace(old_exit, new_exit)
exec(compile(source, str(entry), "exec"), {
    "__name__": "__main__",
    "__file__": str(entry),
    "optimized_library": Path(__file__).with_name("start-O2.dylib").resolve(),
    "mismatches": __import__("collections").deque(maxlen=32),
})

