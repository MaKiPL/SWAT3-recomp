#!/usr/bin/env python3
"""Build and run the native SDL release for the local SWAT 3 installation."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import venv

ROOT = Path(__file__).resolve().parent
MENU = ROOT / "menu"
RASTER = ROOT / "metal-raster"
COMPILER = ROOT / "perf-register-batch" / "llvm-fp"
RECOMPILER = ROOT / "recompiler"
IMAGE_HASH = "038bb1ee8f3554e76ae61452ecec122fb86742bf2a75f9121010f96c693b7737"
sys.path.insert(0, str(MENU))


def run_python(script, *args, cwd=ROOT, timeout=None):
    subprocess.run([sys.executable, "-Bu", str(script), *map(str, args)],
                   cwd=cwd, timeout=timeout, check=True)


def python_environment():
    override = os.getenv("SWAT3_PYTHON")
    if override:
        return Path(shutil.which(override) or override).absolute()
    directory = ROOT / ".venv-portable"
    executable = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        venv.EnvBuilder(with_pip=True).create(directory)
    requirements = ROOT / "requirements.txt"
    marker = directory / "requirements.sha256"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if not marker.is_file() or marker.read_text() != digest:
        subprocess.run([str(executable), "-m", "pip", "install", "-r", str(requirements)],
                       check=True)
        marker.write_text(digest)
    return executable


def display_dependencies():
    if sys.platform == "win32":
        root = os.getenv("VCPKG_ROOT")
        triplet = (Path(root).expanduser().resolve() / "installed" / "x64-windows") if root else None
        if not triplet or not (triplet / "lib" / "SDL2.lib").is_file() or not (triplet / "lib" / "freetype.lib").is_file():
            raise SystemExit("Set VCPKG_ROOT after installing sdl2:x64-windows and freetype:x64-windows.")
        os.environ["SWAT3_RUNTIME_DLL_DIR"] = str(triplet / "bin")
        os.environ.setdefault("SWAT3_SDL2_LIBRARY", str(triplet / "bin" / "SDL2.dll"))
        return ["-I", str(triplet / "include"), "-I", str(triplet / "include" / "SDL2"),
                "-I", str(triplet / "include" / "freetype2"),
                str(triplet / "lib" / "SDL2.lib"), str(triplet / "lib" / "freetype.lib")]
    flags = subprocess.check_output(
        ["pkg-config", "--cflags", "--libs", "sdl2", "freetype2"], text=True
    )
    return [flag for flag in shlex.split(flags) if flag != "-lSDL2main"]


def configure_font():
    windows = Path(os.environ.get("WINDIR", "C:/Windows"))
    from portable_setup import linux_fonts
    candidates = [
        windows / "Fonts" / "arial.ttf",
        *linux_fonts(),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    ]
    font = os.getenv("SWAT3_FONT")
    path = Path(font).expanduser() if font else next((p for p in candidates if p.is_file()), None)
    if path is None or not path.is_file():
        raise SystemExit("Set SWAT3_FONT to the path of a TrueType font.")
    os.environ["SWAT3_FONT"] = str(path.resolve())


def fingerprint(paths, *values):
    digest = hashlib.sha256()
    for path in sorted(set(paths)):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    for value in values:
        digest.update(value.encode() + b"\0")
    return digest.hexdigest()


def build_release(exe, state, compiler_version):
    import unicorn
    from native import build_shared, runtime_library

    texture = ROOT / "metal-textures"
    bridge = COMPILER / "mixed_bridge.c"
    display = MENU / "display_sdl.c"
    runtime = [RECOMPILER / "cpu_state.h", MENU / "host_clock.h", MENU / "keyed_copy.h", MENU / "unicorn_api.h"]
    sources = [ROOT / "play.py", ROOT / "requirements.txt", *runtime, display, bridge,
               texture / "raster.c", texture / "texture_sample.h", MENU / "pcm.c",
               MENU / "native.py", MENU / "build.py", MENU / "extra.py", MENU / "lift.py",
               MENU / "x87.py", MENU / "runtime.c", MENU / "bridge.c",
               RECOMPILER / "functions.json", RECOMPILER / "batch.py", RECOMPILER / "lift.py",
               RECOMPILER / "x87.py", COMPILER / "build_candidates.py",
               COMPILER / "bridge_raster.c", COMPILER / "release-targets.txt",
               COMPILER / "eligibility.py", COMPILER / "lift.py", COMPILER / "x87.py"]
    shims = [
        ("fast_win32", RASTER / "fast_win32.c",
         ["bind_texture_stage", "fast_tick_count", "register_fast_call", "try_fast_win32", "attach_fast_call"]),
        ("native_crt_format", RASTER / "native_crt_format.c",
         ["enable_native_format", "try_native_crt", "attach_crt"]),
        ("arena_native", RASTER / "arena_native.cpp",
         ["arena_create", "arena_destroy", "arena_malloc", "arena_free", "arena_attach"]),
    ]
    sources.extend(source for _, source, _ in shims)
    flags = display_dependencies()
    configure_font()
    digest = fingerprint(sources, compiler_version, IMAGE_HASH, unicorn.__version__, *flags)
    marker = state / "release.sha256"
    display_library, raster_library, pcm_library = (
        MENU / runtime_library(name) for name in ("display", "raster", "pcm")
    )
    mixed_bridge = RASTER / runtime_library("mixed_bridge")
    release_target = COMPILER / runtime_library("target-x87-mapped-host")
    outputs = [
        MENU / runtime_library("start"), MENU / runtime_library("extra"),
        display_library, raster_library, pcm_library, mixed_bridge,
        release_target, release_target.with_suffix(".json"), RECOMPILER / "recompiler.db",
        *(RASTER / runtime_library(name) for name, _, _ in shims),
    ]
    if marker.is_file() and marker.read_text() == digest and all(path.is_file() for path in outputs):
        return
    marker.unlink(missing_ok=True)
    print("Building the SDL release from the local GOG executable.", flush=True)
    run_python(RECOMPILER / "batch.py", exe, "--database-only", cwd=RECOMPILER)
    run_python(MENU / "build.py", cwd=MENU)
    run_python(MENU / "extra.py", exe, cwd=MENU)
    build_shared(display_library, [display], args=["-O2", *flags],
                 exports=["frame", "poll_event", "set_relative_mouse", "read_relative_mouse",
                          "load_display_font", "shutdown_display", "draw_text", "keyed_copy"])
    native_flags = ["-O3", "-DSWAT_PORTABLE", "-I", str(Path(unicorn.__file__).parent / "include")]
    if sys.platform != "win32":
        native_flags += ["-lm"]
    build_shared(raster_library, [texture / "raster.c"], args=[*native_flags, "-DSWAT_EXACT_RASTER_HOOK"],
                 exports=["bind_unicorn_api", "triangles", "raster_target", "clear_z", "count_draws",
                          "draw_seconds", "attach", "call_raster_native", "set_texture_stage"])
    build_shared(pcm_library, [MENU / "pcm.c"], args=["-O3"], exports=["pan_stereo_s16le"])
    build_shared(mixed_bridge, [bridge], args=native_flags,
                 exports=["bind_unicorn_api", "enable_mixed", "attach_mixed",
                          "bind_shared_mixed", "bind_shared_subroutine", "run_shared_subroutine",
                          "resume_shared_guest", "shared_fallback_count", "bind_shared_raster",
                          "attach_shared_mixed", "attach_shared_entry", "bind_shared_win32", "bind_shared_crt"])
    for name, source, exports in shims:
        args = [*native_flags, "--driver-mode=g++", "-std=c++17"] if source.suffix == ".cpp" else native_flags
        build_shared(RASTER / runtime_library(name), [source], args=args,
                     exports=["bind_unicorn_api", *exports])
    options = (COMPILER / "release-targets.txt").read_text().splitlines()
    run_python(COMPILER / "build_candidates.py", exe, MENU, release_target, *options)
    marker.write_text(digest)


def current_candidate(exe, state, compiler_version, explicit_trace):
    from native import library
    output = state / library("current")
    saved_trace = state / "mission-n.tsv"
    if explicit_trace and not explicit_trace.is_file():
        raise SystemExit(f"Mission trace does not exist: {explicit_trace}")
    trace = explicit_trace or (saved_trace if saved_trace.is_file() else None)
    source = trace or RECOMPILER / "current-llvm.json"
    marker = state / "candidate.sha256"
    sources = [RECOMPILER / name for name in
               ("trace_lift.py", "flat_dispatch.c", "cpu_state.h", "runtime.c")]
    sources += [COMPILER / name for name in ("lift.py", "x87.py", "flag_joins.py")]
    sources += [MENU / "native.py"]
    source_data = source.read_bytes()
    digest = fingerprint(sources, compiler_version, IMAGE_HASH, hashlib.sha256(source_data).hexdigest(), "trace" if trace else "recipe")
    if not (output.is_file() and output.with_suffix(".json").is_file() and
            marker.is_file() and marker.read_text() == digest):
        marker.unlink(missing_ok=True)
        with TemporaryDirectory(dir=state) as directory:
            staged = Path(directory) / output.name
            options = ["--entry", "0x557a20"] if trace else ["--recipe"]
            run_python(RECOMPILER / "trace_lift.py", exe, source, staged, *options)
            staged.replace(output)
            staged.with_suffix(".json").replace(output.with_suffix(".json"))
        marker.write_text(digest)
    if explicit_trace and explicit_trace != saved_trace:
        with NamedTemporaryFile(dir=state, delete=False) as pending:
            temp = Path(pending.name)
            try:
                pending.write(source_data)
                pending.close()
                temp.replace(saved_trace)
            finally:
                temp.unlink(missing_ok=True)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", nargs="?", type=Path,
                        default=Path(os.getenv("SWAT3_GAME_DIR", ROOT.parent / "SWAT3")))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--release", action="store_true", help="use the built-in release LLVM targets")
    mode.add_argument("--benchmark", action="store_true", help="benchmark the release on Mission N")
    mode.add_argument("--benchmark-llvm", metavar="LIBRARY", type=Path, help="benchmark a local candidate")
    parser.add_argument("--llvm-trace", type=Path, help="build and use a candidate from this trace")
    parser.add_argument("--build-only", action="store_true", help="prepare the runtime without launching")
    args = parser.parse_args()
    if args.llvm_trace and (args.release or args.benchmark or args.benchmark_llvm):
        parser.error("--llvm-trace is for the default runtime")
    if sys.version_info < (3, 12):
        parser.error("Python 3.12 or newer is required")
    machine = platform.machine().lower().replace("amd64", "x86_64").replace("aarch64", "arm64")
    if (sys.platform, machine) not in {
        ("win32", "x86_64"), ("linux", "x86_64"), ("linux", "arm64"), ("darwin", "arm64"),
    } or sys.maxsize <= 2**32:
        parser.error("Use native 64-bit Python on Windows x64, Linux x64/arm64 or Apple Silicon macOS")
    game = args.game.resolve()
    exe = next((p for p in game.iterdir() if p.name.lower() == "swat.exe" and p.is_file()), None) if game.is_dir() else None
    if not exe or hashlib.sha256(exe.read_bytes()).hexdigest() != IMAGE_HASH:
        parser.error(f"The supported GOG swat.exe was not found in {game}")
    if key := os.getenv("SWAT3_KEY_FILE"):
        os.environ["SWAT3_KEY_FILE"] = str(Path(key).expanduser().absolute())
    trace = args.llvm_trace.resolve() if args.llvm_trace else None
    os.environ["SWAT3_PORTABLE"] = "1"
    state = ROOT / ".llvm-runtime" / f"{sys.platform}-{machine}"
    state.mkdir(parents=True, exist_ok=True)
    if not os.getenv("SWAT3_PORTABLE_BOOTSTRAPPED"):
        from portable_setup import linux_dependencies, windows_dependencies
        if sys.platform == "linux":
            linux_dependencies()
        elif sys.platform == "win32":
            windows_dependencies(state)
        python = python_environment()
        os.environ["SWAT3_PORTABLE_BOOTSTRAPPED"] = "1"
        return subprocess.call([str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
    from native import SUFFIX
    compiler = os.getenv("SWAT3_CLANG", "clang")
    compiler_version = subprocess.check_output([compiler, "--version"], text=True)
    build_release(exe, state, compiler_version)
    candidate = args.benchmark_llvm.resolve() if args.benchmark_llvm else None
    if candidate and (candidate.suffix != SUFFIX or not candidate.is_file() or not candidate.with_suffix(".json").is_file()):
        parser.error(f"Pass a {SUFFIX} candidate and keep its JSON report next to it")
    if not (args.benchmark or args.benchmark_llvm or args.release):
        candidate = current_candidate(exe, state, compiler_version, trace)
    if args.build_only:
        return 0
    for name in ("SWAT_MISSION_LLVM", "SWAT_MISSION_TRACE", "SWAT_MISSION_TRACE_LOAD",
                 "SWAT_GUEST_TIMING", "SWAT_HOST_TRACE", "SWAT_CAPTURE", "SWAT_CAPTURE_DIR",
                 "SWAT_PROBE", "SWAT_SLOW_D3D", "SWAT_ISOLATE", "SWAT_TEST_EVENTS",
                 "SWAT_NATIVE_SWEEP", "SWAT_NATIVE_PAIRED", "SWAT_METAL_PAIRED", "SWAT_INTERACTIVE_QOS",
                 "SWAT_FAST_WIN32", "SWAT_NATIVE_ARENA", "SWAT_NATIVE_CRT", "SWAT_TEXTURE_TRACE"):
        os.environ.pop(name, None)
    os.environ.update(
        SWAT_NATIVE_LAYOUT="mapped-host", SWAT_TEXTURE_COMPAT="1", SWAT_FAST_WIN32="1",
        SWAT_FAST_MISC="1", SWAT_CRT_TLS="1", SWAT_NATIVE_ARENA="1", SWAT_NATIVE_CRT="1",
        SWAT_NATIVE_CRT_FAST="1", SWAT_NATIVE_FORMAT="1",
    )
    if candidate:
        os.environ["SWAT_MISSION_LLVM"] = str(candidate)
    benchmark = args.benchmark or args.benchmark_llvm
    if benchmark:
        os.environ["SWAT_ISOLATE"] = "1"
        os.environ["SWAT_TEST_EVENTS"] = (MENU / "mission-n-input.txt").read_text().strip()
    run_python(RASTER / "profile_pooled.py", MENU, game, "--local", timeout=480 if benchmark else None)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
