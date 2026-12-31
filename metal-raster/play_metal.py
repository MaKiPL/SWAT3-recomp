"""Interactive SWAT 3 launcher using the Metal rasterizer (no benchmark hooks)."""
import ctypes as C
import json
from pathlib import Path
import runpy
import sys

args = sys.argv[1:]
use_native_leaves = False
if args and args[0] == "--native-leaves":
    use_native_leaves = True
    args = args[1:]

if len(args) < 2:
    raise SystemExit("Użycie: play_metal.py [--native-leaves] <baseline_dir> <game_dir> [args...]")

import os

baseline = Path(args[0]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *args[1:]]

location = Path(__file__).resolve().parent
sys.path.insert(0, str(location))

if use_native_leaves:
    import fallback_native_leaves as fallback_mod
else:
    import fallback_metal as fallback_mod

import d3d
import screen

d3d.raster = C.CDLL(str(location / "raster-metal.dylib"))
d3d.raster.triangles.restype = None
d3d.raster.flush_metal.restype = None
d3d.raster.draw_seconds.restype = C.c_double
d3d.raster.configure_raster.argtypes = [C.c_char_p]
if d3d.raster.configure_raster(bytes(location / "raster.metal")):
    raise RuntimeError("Nie można zainicjalizować rasteryzatora Metal")

if use_native_leaves:
    d3d.raster.call_raster_native.argtypes = [C.c_uint32, C.c_void_p, C.c_uint32, C.c_uint32]
    d3d.raster.call_raster_native.restype = None
    fallback_mod.bridge.enable_mixed.argtypes = [C.c_int]
    fallback_mod.bridge.enable_mixed.restype = None

sys.modules["fallback"] = fallback_mod

original_present = screen.present


def present(*present_args):
    d3d.raster.flush_metal()
    return original_present(*present_args)


screen.present = present

if not use_native_leaves:
    runpy.run_path(sys.argv[0], run_name="__main__")
else:
    entry = Path(sys.argv[0])
    source = entry.read_text()
    old_lookup = "    f=getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)"
    new_lookup = (
        "    f=(getattr(native_x87,f'f{a:x}',None) if a in native_targets else None)"
        " or getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)"
    )
    old_bind = "lib.bind_start(invoke);extra.bind_start(invoke)"
    new_bind = old_bind + ";native_x87.bind_start(invoke)"
    old_dispatch = '    if name in ("lstrcmpiA","lstrcmpA"):'
    new_dispatch = """    if name in surface_barriers:
        d3d.raster.flush_metal()
    if d3d.fast and a in (0x90000,0x90010,0x90020,0x90030):
        d3d.raster.call_raster_native(a,M,len(M),sp)
        return back(0,(3,3,6,8)[(a-0x90000)//16])
    if name in ("lstrcmpiA","lstrcmpA"):"""

    if any(source.count(hook) != 1 for hook in (old_lookup, old_bind, old_dispatch)):
        raise RuntimeError("Referencyjny dispatch w run.py uległ zmianie")

    native_path = location.parent / "perf-register-batch" / "llvm-fp" / "target-x87-leaves.dylib"
    native_lib = C.CDLL(str(native_path))
    native_lib.bind_candidate_raster.argtypes = [C.c_void_p]
    native_lib.bind_candidate_raster.restype = None
    native_lib.bind_candidate_raster(C.cast(d3d.raster.call_raster_native, C.c_void_p))

    manifest = json.loads(native_path.with_suffix(".json").read_text())
    fallback_mod.requires_x87 = {
        int(address, 16): int(config["requires_x87"])
        for address, config in manifest.items()
    }
    fallback_mod.native_targets = tuple(fallback_mod.requires_x87)
    fallback_mod.native_library = native_lib

    patched = source.replace(old_dispatch, new_dispatch).replace(old_lookup, new_lookup).replace(old_bind, new_bind)
    exec(
        compile(patched, str(entry), "exec"),
        {
            "__name__": "__main__",
            "__file__": str(entry),
            "native_x87": native_lib,
            "native_targets": fallback_mod.native_targets,
            "surface_barriers": {
                "DD1_2", "DD1_5", "DD1_7", "DD1_11", "DD1_22", "DD1_25",
                "DD1_32", "TEX_2", "VP_12", "VP_20", "TextOutA",
            },
        },
    )
