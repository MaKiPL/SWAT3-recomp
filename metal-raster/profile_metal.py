"""Measure runtime boundaries while running the existing mission benchmark."""
import os
import fallback_metal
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
location = Path(__file__).parent
d3d.raster = C.CDLL(str(location / "raster-metal.dylib"))
d3d.raster.triangles.restype = None
d3d.raster.flush_metal.restype = None
d3d.raster.draw_seconds.restype = C.c_double
d3d.raster.configure_raster.argtypes = [C.c_char_p]
if d3d.raster.configure_raster(bytes(location / "raster.metal")):
    raise RuntimeError("Cannot initialize the Metal rasterizer")
d3d.raster.enable_raster_audit()
sys.modules["fallback"] = fallback_metal

paired = os.getenv("SWAT_METAL_PAIRED") == "1"
if paired:
    original_input = screen.scripted_input

    def menu_only_input(frame):
        if screen.mission_frames == 0:
            original_input(frame)

    screen.scripted_input = menu_only_input

d3d.raster.set_raster_gpu.argtypes = [C.c_int]
d3d.raster.set_raster_gpu.restype = None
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
    d3d.raster.flush_metal()
    original_present(*args)
    mission_frame = screen.mission_frames
    if paired and mission_frame in (5,40,75,110,145) and mission_frame != present.last_switch:
        present.last_switch = mission_frame
        enable_gpu = mission_frame in (5,75,145)
        d3d.raster.set_raster_gpu(enable_gpu)
        print("profile raster_switch", mission_frame, "GPU" if enable_gpu else "CPU")
    if mission_frame == 150 and not present.reported:
        present.reported = True
        print("profile inline_metal_frame_ns", metal_ns)
        stats = (C.c_uint * 7)()
        d3d.raster.metal_raster_stats(stats)
        print("profile metal_raster", *stats)
        screen.events.append((18, 0, 0))


present.reported = False
present.last_switch = 0
screen.lib.frame = metal_frame
screen.present = present
screen.capture = lambda *_: None
runpy.run_path(sys.argv[0], run_name="__main__")
