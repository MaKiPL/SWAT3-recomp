"""Measure runtime boundaries while running the existing mission benchmark."""
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter_ns, thread_time_ns


baseline = Path(sys.argv[1]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *sys.argv[2:]]

import ctypes as C
from native import PORTABLE, runtime_library
import fallback_pooled as fallback_x87
import screen
import d3d
if os.getenv("SWAT_INTERACTIVE_QOS")=="1":
    set_qos=C.CDLL(None).pthread_set_qos_class_self_np
    set_qos.argtypes=[C.c_uint,C.c_int]
    set_qos.restype=C.c_int
    print("profile interactive_qos",set_qos(0x21,0))
location = Path(__file__).parent
host_trace=None
if os.getenv("SWAT_HOST_TRACE")=="1":
    import host_trace
    fallback_x87.host_trace=host_trace
trace = None
trace_load = os.getenv("SWAT_MISSION_TRACE_LOAD") == "1"
if trace_path := os.getenv("SWAT_MISSION_TRACE"):
    if os.getenv("SWAT_ISOLATE") != "1":
        raise RuntimeError("Mission trace requires benchmark mode")
    sys.path.insert(0, str(location.parent / "recompiler"))
    from execution_trace import ExecutionTrace
    trace = ExecutionTrace(trace_path)
    fallback_x87.execution_trace = trace
shared_path = os.getenv("SWAT_MISSION_LLVM")
if shared_path:
    if trace:
        raise RuntimeError("LLVM and execution tracing require separate runs")
    path = Path(shared_path).resolve()
    report = json.loads(path.with_suffix(".json").read_text())
    if not report.get("entry_hooks") and os.getenv("SWAT_ISOLATE") != "1":
        raise RuntimeError("Interactive LLVM requires a point-hook candidate")
    shared_lib = C.CDLL(str(path))
    entries = report["lifted_entries"] if "lifted_entries" in report else report["closed_entries"]
    fallback_x87.requires_eflags = {int(address, 16) for address in report.get("requires_eflags", ())}
    fallback_x87.shared_functions = {
        int(address, 16): getattr(shared_lib, f"f{int(address, 16):x}")
        for address in entries
    }
    if not fallback_x87.shared_functions:
        raise RuntimeError("Mission LLVM candidate has no lifted entries")
function_timing = None
timing_begin,timing_end=5,150
if os.getenv("SWAT_GUEST_TIMING")=="1":
    sys.path.append(str(location.parent/"perf-register-batch"))
    import function_time as function_timing
    timing_begin,timing_end=map(int,os.getenv("SWAT_GUEST_TIMING_SPAN","5:150").split(":"))
    if not 5<=timing_begin<timing_end<=150:
        raise ValueError("Invalid mission timing span")
    fallback_x87.function_timing=function_timing
    fallback_x87.bridge.bind_mixed_timing.argtypes=[C.c_void_p]
    fallback_x87.bridge.bind_mixed_timing.restype=None
    fallback_x87.bridge.bind_mixed_timing(C.cast(function_timing.finish_epoch,C.c_void_p))

texture_compat=os.getenv("SWAT_TEXTURE_COMPAT")=="1"
if not PORTABLE:
    tile_size=int(os.getenv("SWAT_TILE_SIZE","8" if texture_compat else "0"))
    raster_location=location.parent/"metal-textures" if texture_compat else (
        location.parent/"metal-tuned" if tile_size else location
    )
    raster_name = "raster-metal-exact.dylib" if tile_size or os.getenv("SWAT_RASTER_EXACT")=="1" else "raster-metal.dylib"
    d3d.raster = C.CDLL(str(raster_location / raster_name))
    if tile_size:
        d3d.raster.set_tile_size.argtypes=[C.c_uint]
        d3d.raster.set_tile_size.restype=C.c_int
        if d3d.raster.set_tile_size(tile_size):
            raise ValueError(f"Unsupported Metal tile size {tile_size}")
    d3d.raster.triangles.restype = None
    d3d.raster.configure_raster.argtypes = [C.c_char_p]
    shader_path = raster_location / "raster.metal"
    configure = getattr(d3d.raster, "configure_raster_cached", None)
    if configure and os.getenv("SWAT_METAL_CACHE") == "1":
        # Metal validates archive compatibility with the current GPU and driver.
        version = hashlib.sha256(shader_path.read_bytes()).hexdigest()
        archive_dir = raster_location / ".pipeline-cache" / version
        try:
            archive_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            archive_dir = None
        configure.argtypes = [C.c_char_p, C.c_char_p]
        configure.restype = C.c_int
        status = configure(os.fsencode(shader_path), os.fsencode(archive_dir) if archive_dir else None)
    else:
        status = d3d.raster.configure_raster(os.fsencode(shader_path))
    if status:
        raise RuntimeError("Cannot initialize the Metal rasterizer")
    d3d.raster.enable_raster_audit()
if texture_compat:
    d3d.raster.set_texture_stage.argtypes=[C.c_uint32,C.c_uint32,C.c_uint32]
    d3d.raster.set_texture_stage.restype=None
d3d.raster.call_raster_native.argtypes = [C.c_uint32,C.c_void_p,C.c_uint32,C.c_uint32]
d3d.raster.call_raster_native.restype = None
if not PORTABLE:
    d3d.raster.flush_metal.restype = None
d3d.raster.draw_seconds.restype = C.c_double
sys.modules["fallback"] = fallback_x87

sweep = os.getenv("SWAT_NATIVE_SWEEP") == "1"
native_paired = sweep or os.getenv("SWAT_NATIVE_PAIRED") == "1"
sweep_intervals = {5:0x5794c0,20:0,35:0x580ac0,50:0,65:0x581cb0,80:0,
                   95:0x57a650,110:0,125:0x564510,140:0}
selected_address = 0
paired = native_paired or os.getenv("SWAT_METAL_PAIRED") == "1"
native_enabled = not native_paired
texture_trace=os.getenv("SWAT_TEXTURE_TRACE")=="1"
fallback_x87.bridge.enable_mixed.argtypes = [C.c_int]
fallback_x87.bridge.enable_mixed.restype = None
fallback_x87.bridge.enable_mixed(native_enabled)
if sweep:
    fallback_x87.bridge.select_mixed_address.argtypes = [C.c_uint64]
    fallback_x87.bridge.select_mixed_address.restype = None
if paired:
    original_input = screen.scripted_input

    def menu_only_input(frame):
        if screen.mission_frames == 0:
            original_input(frame)

    screen.scripted_input = menu_only_input

if not PORTABLE:
    d3d.raster.set_raster_gpu.argtypes = [C.c_int]
    d3d.raster.set_raster_gpu.restype = None
original_frame = screen.lib.frame
original_present = screen.present
metal_ns = 0
frame_times = []
frame_cpu_times = []
gc_samples=[]
if os.getenv("SWAT_GC_TRACE")=="1":
    import gc
    gc_event=None

    def trace_gc(phase, info):
        global gc_event
        if phase=="start":
            if 5<=screen.mission_frames<150:
                gc_event=screen.mission_frames+1,info["generation"],perf_counter_ns()
        elif gc_event is not None:
            frame,generation,started=gc_event
            gc_samples.append((frame,generation,perf_counter_ns()-started))
            gc_event=None

    gc.callbacks.append(trace_gc)



def metal_frame(*args):
    global metal_ns
    started = perf_counter_ns()
    try:
        return original_frame(*args)
    finally:
        if 5 <= screen.mission_frames < 150:
            metal_ns += perf_counter_ns() - started


def present(*args):
    global native_enabled, selected_address
    if not PORTABLE:
        d3d.raster.flush_metal()
    prior_frame=screen.mission_frames
    original_present(*args)
    trace_window = screen.frames >= 118 if trace_load else screen.mission_frames >= 1
    if trace and not trace.active and trace_window:
        native_enabled = False
        fallback_x87.bridge.enable_mixed(False)
        trace.start()
        for engine in fallback_x87.active:
            trace.entry(engine.entry_address)
        for engine in (*fallback_x87.active, *fallback_x87.idle):
            engine.attach_trace()
        print("mission_trace_started", screen.frames)
    mission_frame = screen.mission_frames
    if shared_path and fallback_x87.shared_entries is None and mission_frame == 1 and prior_frame == 0:
        fallback_x87.shared_active = True
        for engine in (*fallback_x87.active, *fallback_x87.idle):
            engine.attach_shared()
    if mission_frame!=prior_frame and 5<=mission_frame<=150:
        frame_times.append(perf_counter_ns())
        frame_cpu_times.append(thread_time_ns())
    if sweep and mission_frame in sweep_intervals and mission_frame!=present.last_switch:
        present.last_switch=mission_frame
        selected_address=sweep_intervals[mission_frame]
        native_enabled=bool(selected_address)
        fallback_x87.bridge.enable_mixed(native_enabled)
        fallback_x87.bridge.select_mixed_address(selected_address)
        print("profile sweep_switch",mission_frame,hex(selected_address) if native_enabled else "x86")
    elif not sweep and paired and mission_frame in (5,40,75,110,145) and mission_frame!=present.last_switch:
        present.last_switch=mission_frame
        enable_gpu=mission_frame in (5,75,145)
        if native_paired:
            native_enabled=enable_gpu
            fallback_x87.bridge.enable_mixed(native_enabled)
            mode="ARM64" if native_enabled else "x86"
        else:
            d3d.raster.set_raster_gpu(enable_gpu)
            mode="GPU" if enable_gpu else "CPU"
        print("profile raster_switch",mission_frame,mode)
    if mission_frame == 5 and not present.profiling:
        present.profiling=True
        if shared_path:
            present.fallback_start=fallback_x87.bridge.shared_fallback_count()
        if dispatch_stats:
            native_lib.enable_dispatch_profile(1)

    if function_timing and mission_frame==timing_begin and not present.guest_profiling:
        present.guest_profiling=True
        function_timing.enable(1)
        fallback_x87.bridge.enable_mixed_profile(1)
    if function_timing and mission_frame==timing_end and not present.guest_done:
        present.guest_done=True
        function_timing.enable(0)
        fallback_x87.bridge.enable_mixed_profile(0)
    if mission_frame == 150 and not present.reported:
        present.reported = True
        print("profile inline_sdl_frame_ns" if PORTABLE else "profile inline_metal_frame_ns", metal_ns)
        frame_rows=[
            (b-a, frame_cpu_times[i+1]-frame_cpu_times[i],i+6)
            for i,(a,b) in enumerate(zip(frame_times,frame_times[1:]))
        ]
        if len(frame_times)>=6:
            duration,end=max((b-a,i+10) for i,(a,b) in enumerate(zip(frame_times,frame_times[5:])))
            print("profile slow_rolling_five",end,duration)
        if frame_rows:
            frame_rows.sort()
            quantiles=[frame_rows[(len(frame_rows)*pct+99)//100-1][0] for pct in (50,95,99,100)]
            print("profile frame_times_ns",len(frame_rows),*quantiles)
            for wall,cpu,frame in reversed(frame_rows[-8:]):
                print("profile slow_frame",frame,wall,cpu)
        if not PORTABLE:
            stats = (C.c_uint * 7)()
            d3d.raster.metal_raster_stats(stats)
            print("profile metal_raster", *stats)
        fallback_x87.report_native()
        if shared_path:
            count=fallback_x87.bridge.shared_fallback_count()-present.fallback_start
            print("profile LLVM subroutines",count,count/145)
        if texture_trace:
            fast_win32.lib.trace_texture_stage(0)
            rows=(TextureStageStat*256)()
            used=fast_win32.lib.texture_stage_stats(rows,len(rows))
            for row in sorted(rows[:used],key=lambda item:(item.stage,item.state,item.value)):
                print("profile texture_stage",row.stage,row.state,row.value,row.calls)
            for state in (3,17,18,19,20,21,27,44,45):
                uses=[(value,d3d.raster.render_state_uses(state,value)) for value in range(32)]
                print("profile texture_render_state",state,*[(v,n) for v,n in uses if n])
            print("profile texture_sizes",*(d3d.raster.texture_size_uses(i) for i in range(4)))

        if host_trace:
            host_trace.report()
        for frame,generation,elapsed in sorted(gc_samples,key=lambda row:row[2],reverse=True)[:12]:
            print("profile gc",frame,generation,elapsed)
        if function_timing:
            print("profile region_window",timing_begin,timing_end)
            function_timing.report(detach=False)
            rows = (DispatchStat * 128)()
            used = fallback_x87.bridge.mixed_profile(rows,len(rows))
            for row in sorted(rows[:used],key=lambda item:item.ticks,reverse=True):
                print("profile native_execution",hex(row.target),row.calls,row.ticks)
        if dispatch_stats:
            native_lib.enable_dispatch_profile(0)
            rows = (DispatchStat * 4096)()
            used = native_lib.dispatch_profile(rows,len(rows))
            print("profile native_dispatch_total",sum(r.calls for r in rows[:used]),
                  sum(r.ticks for r in rows[:used]))
            for row in sorted(rows[:used],key=lambda item:item.ticks,reverse=True)[:30]:
                print("profile native_dispatch",hex(row.target),row.calls,row.ticks)
        screen.events.append((18, 0, 0))


present.reported = False
present.profiling = False
present.guest_profiling = False
present.guest_done = False
present.last_switch = 0
screen.lib.frame = metal_frame
screen.present = present
capture_output=os.getenv("SWAT_CAPTURE_DIR")
if capture_output:
    capture_path=Path(capture_output).resolve()
    capture_path.mkdir(parents=True,exist_ok=True,mode=0o700)

    def capture_frame(memory,width,height,offset,tag):
        if tag in {"walk5","walk30","walk45","walk95","walk105","walk110","walk145"}:
            pixels=C.string_at(C.addressof(memory)+offset,2*width*height)
            (capture_path/f"{tag}-{width}x{height}.rgb565").write_bytes(pixels)

    screen.capture=capture_frame
else:
    screen.capture=lambda *_:None
entry=Path(sys.argv[0])
source=entry.read_text()
old_lookup="    f=getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)"
new_lookup = """    f = None
    if a in native_functions and native_active(a):
        if a not in host_only_targets or (R[10] == 0 and R[11] == 0x37f):
            f = native_functions[a]
    f = f or getattr(lib, f'f{a:x}', None) or getattr(extra, f'f{a:x}', None)"""
old_bind="lib.bind_start(invoke);extra.bind_start(invoke)"
new_bind=old_bind+";native_x87.bind_start(invoke);bind_host_lookup(lib,extra)"
old_dispatch='    if name in ("lstrcmpiA","lstrcmpA"):'
new_dispatch="""    if texture_compat and name=='DEV_40':
        d3d.raster.set_texture_stage(arg(2),arg(3),arg(4))
        return back(0,4)
    if not PORTABLE and name in surface_barriers:
        d3d.raster.flush_metal()
    if d3d.fast and a in (0x90000,0x90010,0x90020,0x90030):
        d3d.raster.call_raster_native(a,M,len(M),sp)
        return back(0,(3,3,6,8)[(a-0x90000)//16])
    if name in ("lstrcmpiA","lstrcmpA"):"""
if any(source.count(hook)!=1 for hook in (old_lookup,old_bind,old_dispatch)):
    raise RuntimeError("The reference dispatch has changed")
source=source.replace(old_dispatch,new_dispatch)
fast_win32=None
if os.getenv("SWAT_FAST_WIN32")=="1":
    import fast_win32
    fallback_x87.fast_win32=fast_win32
    source=fast_win32.patch_source(source)
    if texture_compat:
        fast_win32.lib.bind_texture_stage.argtypes=[C.c_void_p]
        fast_win32.lib.bind_texture_stage.restype=None
        fast_win32.lib.bind_texture_stage(C.cast(d3d.raster.set_texture_stage,C.c_void_p))
    if texture_trace:
        class TextureStageStat(C.Structure):
            _fields_=[(name,C.c_uint32) for name in ("stage","state","value","calls")]

        fast_win32.lib.trace_texture_stage.argtypes=[C.c_int]
        fast_win32.lib.trace_texture_stage.restype=None
        fast_win32.lib.texture_stage_stats.argtypes=[C.POINTER(TextureStageStat),C.c_uint]
        fast_win32.lib.texture_stage_stats.restype=C.c_uint
        fast_win32.lib.trace_texture_stage(1)
        d3d.raster.enable_texture_diagnostics.argtypes=[C.c_int]
        d3d.raster.enable_texture_diagnostics.restype=None
        d3d.raster.enable_texture_diagnostics(1)
        d3d.raster.render_state_uses.argtypes=[C.c_uint,C.c_uint]
        d3d.raster.render_state_uses.restype=C.c_uint
        d3d.raster.texture_size_uses.argtypes=[C.c_uint]
        d3d.raster.texture_size_uses.restype=C.c_uint
native_arena=None
if os.getenv("SWAT_NATIVE_ARENA")=="1":
    import arena_native as native_arena
    fallback_x87.native_arena=native_arena
    old_arena="arena=Arena(R[30],R[29],rd,wr)"
    if source.count(old_arena)!=1:
        raise RuntimeError("The reference arena setup has changed")
    source=source.replace(old_arena,"arena=native_arena.NativeArena(R[30],R[29],M)")
if host_trace:
    old_invoke="    try:return run(a)"
    if source.count(old_invoke)!=1:
        raise RuntimeError("The reference invoke has changed")
    source=source.replace(old_invoke,"    try:return host_trace.call(run,a,imports.get(a,hex(a)))")

name=os.getenv("SWAT_NATIVE_LAYOUT","wide")
if name not in ("wide","extended","cluster","linked","linked-hot","profiled","mapped","mapped-depths","mapped-culling","mapped-fast","mapped-regions","mapped-culling-probe","mapped-lookup","mapped-host"):
    raise ValueError(f"Unknown native layout {name}")
native_path=location.parent/"perf-register-batch"/"llvm-fp"/runtime_library(f"target-x87-{name}")
native_lib=C.CDLL(str(native_path))
if fast_win32 and hasattr(native_lib,"bind_candidate_win32"):
    native_lib.bind_candidate_win32.argtypes=[C.c_void_p]
    native_lib.bind_candidate_win32.restype=None
    native_lib.bind_candidate_win32(C.cast(fast_win32.lib.try_fast_win32,C.c_void_p))



class DispatchStat(C.Structure):
    _fields_=[("target",C.c_uint32),("calls",C.c_uint32),("ticks",C.c_uint64)]


if function_timing:
    fallback_x87.bridge.enable_mixed_profile.argtypes=[C.c_int]
    fallback_x87.bridge.enable_mixed_profile.restype=None
    fallback_x87.bridge.mixed_profile.argtypes=[C.POINTER(DispatchStat),C.c_uint]
    fallback_x87.bridge.mixed_profile.restype=C.c_uint

dispatch_stats=hasattr(native_lib,"dispatch_profile")
if dispatch_stats:
    native_lib.enable_dispatch_profile.argtypes=[C.c_int]
    native_lib.enable_dispatch_profile.restype=None
    native_lib.dispatch_profile.argtypes=[C.POINTER(DispatchStat),C.c_uint]
    native_lib.dispatch_profile.restype=C.c_uint
raster_abi=getattr(native_lib,"candidate_raster_abi",None)
if raster_abi:
    raster_abi.argtypes=[]
    raster_abi.restype=C.c_uint32
if (raster_abi() if raster_abi else (2 if name.startswith("mapped") else 1))==2:
    native_lib.bind_candidate_raster.argtypes=[C.c_void_p,C.c_uint32]
    new_bind+=";native_x87.bind_candidate_raster(C.cast(d3d.raster.call_raster_native,C.c_void_p),len(M))"
else:
    native_lib.bind_candidate_raster.argtypes=[C.c_void_p]
    native_lib.bind_candidate_raster(C.cast(d3d.raster.call_raster_native,C.c_void_p))
native_lib.bind_candidate_raster.restype=None
manifest=json.loads(native_path.with_suffix(".json").read_text())
native_entries = {int(address,16): config for address,config in manifest.items()}
fallback_x87.requires_x87 = {
    address: int(config["requires_x87"]) for address,config in native_entries.items()
    if config.get("unicorn_hook", True)
}
fallback_x87.native_targets=tuple(fallback_x87.requires_x87)
host_only_targets = native_entries.keys() - fallback_x87.requires_x87.keys()
native_functions = {address: getattr(native_lib, f"f{address:x}") for address in native_entries}
fallback_x87.native_library=native_lib
if shared_path:
    # Preserve the release bridge for entries it already handles.
    for address in fallback_x87.native_targets:
        fallback_x87.shared_functions.pop(address, None)
    addresses = fallback_x87.shared_functions
    shared_base = min(addresses)
    shared_size = max(addresses) - shared_base + 1
    shared_table = (C.c_void_p * shared_size)()
    for address, routine in addresses.items():
        shared_table[address - shared_base] = C.cast(routine, C.c_void_p).value
    bridge = fallback_x87.bridge
    bridge.bind_shared_mixed.argtypes = [C.POINTER(C.c_void_p), C.c_uint32, C.c_uint32]
    bridge.bind_shared_mixed.restype = None
    bridge.bind_shared_mixed(shared_table, shared_base, shared_size)
    shared_lib.bind_guest_fallback.argtypes = [C.c_void_p]
    shared_lib.bind_guest_fallback.restype = None
    bridge.bind_shared_subroutine.argtypes = [fallback_x87.Subroutine]
    bridge.bind_shared_subroutine.restype = None
    bridge.bind_shared_subroutine(fallback_x87.shared_subroutine)
    bridge.bind_shared_host.argtypes = [fallback_x87.HostCall]
    bridge.bind_shared_host.restype = None
    bridge.bind_shared_host(fallback_x87.shared_host_call)
    bridge.run_shared_subroutine.argtypes = [
        C.c_void_p, C.c_void_p, C.c_size_t, C.c_uint32, C.POINTER(C.c_uint32),
        C.c_uint64, C.c_uint32, C.c_uint32,
    ]
    bridge.run_shared_subroutine.restype = C.c_uint32
    shared_lib.bind_guest_fallback(C.cast(bridge.resume_shared_guest, C.c_void_p))
    bridge.shared_fallback_count.argtypes = []
    bridge.shared_fallback_count.restype = C.c_uint64
    if fast_win32:
        bridge.bind_shared_win32.argtypes = [C.c_void_p]
        bridge.bind_shared_win32.restype = None
        bridge.bind_shared_win32(C.cast(fast_win32.lib.try_fast_win32,C.c_void_p))
    bridge.bind_shared_raster.argtypes = [C.c_void_p,C.c_uint32]
    bridge.bind_shared_raster.restype = None
    new_bind += ";bind_shared_raster(len(M))"

    bridge.attach_shared_mixed.argtypes = [C.c_void_p, C.POINTER(C.c_size_t), C.POINTER(fallback_x87.Binding)]
    bridge.attach_shared_mixed.restype = C.c_int
    if "entry_hooks" in report:
        hooks = tuple(int(address, 16) for address in report["entry_hooks"] if int(address, 16) in addresses)
        if not hooks:
            raise RuntimeError("Mission LLVM candidate has no eligible outer entries")
        fallback_x87.shared_entries = hooks
        fallback_x87.shared_active = True
        bridge.attach_shared_entry.argtypes = [
            C.c_void_p, C.POINTER(C.c_size_t), C.c_uint32, C.POINTER(fallback_x87.Binding),
        ]
        bridge.attach_shared_entry.restype = C.c_int
        print("profile LLVM point entries",*(hex(address) for address in hooks))



def bind_host_lookup(*libraries):
    lookup = getattr(native_lib, "find_host_candidate", None)
    if trace or not host_only_targets or lookup is None:
        return
    for library in libraries:
        bind = getattr(library, "bind_native_lookup", None)
        if bind:
            bind.argtypes = [C.c_void_p]
            bind.restype = None
            bind(C.cast(lookup, C.c_void_p))


def bind_shared_raster(size):
    bridge.bind_shared_raster(C.cast(d3d.raster.call_raster_native,C.c_void_p),size)

if os.getenv("SWAT_NATIVE_CRT")=="1":
    variant_fast=os.getenv("SWAT_NATIVE_CRT_FAST")=="1"
    native_format=variant_fast and os.getenv("SWAT_NATIVE_FORMAT")=="1"
    if native_format:
        crt_path=location/runtime_library("native_crt_format")
    elif variant_fast:
        crt_path=location/"native_crt_fast.dylib"
    else:
        crt_path=location.parent/"perf-register-batch"/"native_crt.dylib"
    shim=C.CDLL(str(crt_path))
    if PORTABLE:
        from unicorn_api import bind_unicorn
        bind_unicorn(shim)
    shim.attach_crt.argtypes=[C.c_void_p,C.c_void_p,C.c_uint32]
    shim.attach_crt.restype=C.c_int
    fallback_x87.native_crt=shim
    if native_format:
        shim.enable_native_format.argtypes=[C.c_int]
        shim.enable_native_format.restype=None
        shim.enable_native_format(1)
    if variant_fast and hasattr(native_lib,"bind_candidate_crt"):
        native_lib.bind_candidate_crt.argtypes=[C.c_void_p]
        native_lib.bind_candidate_crt.restype=None
        native_lib.bind_candidate_crt(C.cast(shim.try_native_crt,C.c_void_p))
    if shared_path and variant_fast:
        bridge.bind_shared_crt.argtypes = [C.c_void_p]
        bridge.bind_shared_crt.restype = None
        bridge.bind_shared_crt(C.cast(shim.try_native_crt,C.c_void_p))
if trace:
    # Preserve the Win32/D3D shims but route guest code through Unicorn.
    new_lookup = "    if trace.active and 0x401000 <= a < 0x65d000: return original(a)\n" + new_lookup
exec(compile(source.replace(old_lookup,new_lookup).replace(old_bind,new_bind),str(entry),"exec"),{
    "__name__":"__main__",
    "__file__":str(entry),
    "native_x87":native_lib,
    "native_functions":native_functions,
    "trace":trace,
    "host_only_targets":host_only_targets,
    "bind_host_lookup":bind_host_lookup,
    "bind_shared_raster":bind_shared_raster,
    "native_active":lambda address: native_enabled and selected_address in (0,address),
    "surface_barriers":fallback_x87.SURFACE_BARRIERS,
    "host_trace":host_trace,
    "texture_compat":texture_compat,
    "fast_win32":fast_win32,
    "native_arena":native_arena,
    "err_shadow":fast_win32.last_error if fast_win32 else None,
    "tls_shadow":fast_win32.tls_values if fast_win32 else None,
})

if trace and present.reported:
    trace.save()
