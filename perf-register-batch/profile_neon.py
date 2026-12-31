"""Measure runtime boundaries while running the existing mission benchmark."""
import os
import fallback_inline
from pathlib import Path
import runpy
import sys
from time import perf_counter_ns


baseline = Path(sys.argv[1]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *sys.argv[2:]]

import ctypes as C
import screen
import d3d
d3d.raster = C.CDLL(str(Path(__file__).with_name("raster-neon.dylib")))
d3d.raster.triangles.restype = None
d3d.raster.draw_seconds.restype = C.c_double
sys.modules["fallback"] = fallback_inline

original_frame = screen.lib.frame
original_present = screen.present
metal_ns = 0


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
        print("profile inline_metal_frame_ns", metal_ns)
        screen.events.append((18, 0, 0))


present.reported = False
screen.lib.frame = metal_frame
screen.present = present
screen.capture = lambda *_: None
runpy.run_path(sys.argv[0], run_name="__main__")
