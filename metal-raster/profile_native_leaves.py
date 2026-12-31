"""Measure runtime boundaries while running the existing mission benchmark."""
import json
import os
import fallback_native_leaves as fallback_x87
from pathlib import Path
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
d3d.raster.call_raster_native.argtypes = [C.c_uint32,C.c_void_p,C.c_uint32,C.c_uint32]
d3d.raster.call_raster_native.restype = None
d3d.raster.flush_metal.restype = None
d3d.raster.draw_seconds.restype = C.c_double
d3d.raster.configure_raster.argtypes = [C.c_char_p]
if d3d.raster.configure_raster(bytes(location / "raster.metal")):
    raise RuntimeError("Cannot initialize the Metal rasterizer")
d3d.raster.enable_raster_audit()
sys.modules["fallback"] = fallback_x87

native_paired = os.getenv("SWAT_NATIVE_PAIRED") == "1"
paired = native_paired or os.getenv("SWAT_METAL_PAIRED") == "1"
native_enabled = True
fallback_x87.bridge.enable_mixed.argtypes = [C.c_int]
fallback_x87.bridge.enable_mixed.restype = None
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
    global native_enabled
    d3d.raster.flush_metal()
    original_present(*args)
    mission_frame = screen.mission_frames
    if paired and mission_frame in (5,40,75,110,145) and mission_frame != present.last_switch:
        present.last_switch = mission_frame
        enable_gpu = mission_frame in (5,75,145)
        if native_paired:
            native_enabled=enable_gpu
            fallback_x87.bridge.enable_mixed(native_enabled)
            mode="ARM64" if native_enabled else "x86"
        else:
            d3d.raster.set_raster_gpu(enable_gpu)
            mode="GPU" if enable_gpu else "CPU"
        print("profile raster_switch", mission_frame, mode)
    if mission_frame == 150 and not present.reported:
        present.reported = True
        print("profile inline_metal_frame_ns", metal_ns)
        stats = (C.c_uint * 7)()
        d3d.raster.metal_raster_stats(stats)
        print("profile metal_raster", *stats)
        fallback_x87.report_native()
        screen.events.append((18, 0, 0))


present.reported = False
present.last_switch = 0
screen.lib.frame = metal_frame
screen.present = present
screen.capture = lambda *_: None
entry=Path(sys.argv[0])
source=entry.read_text()
old_lookup="    f=getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)"
new_lookup="    f=(getattr(native_x87,f'f{a:x}',None) if a in native_targets and native_active() else None) or getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)"
old_bind="lib.bind_start(invoke);extra.bind_start(invoke)"
new_bind=old_bind+";native_x87.bind_start(invoke)"
old_dispatch='    if name in ("lstrcmpiA","lstrcmpA"):'
new_dispatch="""    if name in surface_barriers:
        d3d.raster.flush_metal()
    if d3d.fast and a in (0x90000,0x90010,0x90020,0x90030):
        d3d.raster.call_raster_native(a,M,len(M),sp)
        return back(0,(3,3,6,8)[(a-0x90000)//16])
    if name in ("lstrcmpiA","lstrcmpA"):"""
if any(source.count(hook)!=1 for hook in (old_lookup,old_bind,old_dispatch)):
    raise RuntimeError("The reference dispatch has changed")
source=source.replace(old_dispatch,new_dispatch)
name="leaves"
native_path=location.parent/"perf-register-batch"/"llvm-fp"/f"target-x87-{name}.dylib"
native_lib=C.CDLL(str(native_path))
native_lib.bind_candidate_raster.argtypes=[C.c_void_p]
native_lib.bind_candidate_raster.restype=None
native_lib.bind_candidate_raster(C.cast(d3d.raster.call_raster_native,C.c_void_p))
manifest=json.loads(native_path.with_suffix(".json").read_text())
fallback_x87.requires_x87={int(address,16): int(config["requires_x87"])
                           for address,config in manifest.items()}
fallback_x87.native_targets=tuple(fallback_x87.requires_x87)
fallback_x87.native_library=native_lib
exec(compile(source.replace(old_lookup,new_lookup).replace(old_bind,new_bind),str(entry),"exec"),{
    "__name__":"__main__",
    "__file__":str(entry),
    "native_x87":native_lib,
    "native_targets":fallback_x87.native_targets,
    "native_active":lambda: native_enabled,
    "surface_barriers":{"DD1_2","DD1_5","DD1_7","DD1_11","DD1_22","DD1_25","DD1_32",
                        "TEX_2","VP_12","VP_20","TextOutA"},
})
