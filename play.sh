#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$(uname -s)" = Linux ]; then
    python_bin=${SWAT3_PYTHON:-}
    if [ -z "$python_bin" ]; then
        python_bin=$(command -v python3.12 || command -v python3.13 || command -v python3.14 || command -v python3 || true)
    fi
    if [ -z "$python_bin" ]; then
        as_admin() {
            if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi
        }
        if command -v apt-get >/dev/null 2>&1; then
            as_admin apt-get update
            as_admin apt-get install python3 python3-venv
        elif command -v dnf >/dev/null 2>&1; then
            as_admin dnf install python3
        elif command -v pacman >/dev/null 2>&1; then
            as_admin pacman -S --needed python
        else
            echo "Install native Python 3.12 or newer for this Linux distribution." >&2
            exit 1
        fi
        python_bin=$(command -v python3)
    fi
    exec "$python_bin" "$here/play.py" "$@"
fi
case "${1:-}" in
    -h|--help)
        echo 'Usage: sh play.sh [GOG_GAME_DIR] [--release|--benchmark|baseline]'
        echo '       sh play.sh GOG_GAME_DIR --benchmark-llvm PATH_TO_CANDIDATE.dylib'
        exit 0 ;;
esac
game=$(CDPATH= cd -- "${1:-${SWAT3_GAME_DIR:-$here/../SWAT3}}" && pwd)
mode=${2:-current}
case "$mode" in
    --benchmark-llvm)
        candidate=${3:-}
        case "$candidate" in
            *.dylib) ;;
            *) echo "Pass the LLVM candidate .dylib as the third argument." >&2; exit 64 ;;
        esac
        if [ ! -r "$candidate" ] || [ ! -r "${candidate%.dylib}.json" ]; then
            echo "Both the LLVM candidate and its adjacent JSON report are required." >&2
            exit 66
        fi
        candidate_dir=$(CDPATH= cd -- "$(dirname -- "$candidate")" && pwd)
        SWAT_MISSION_LLVM="$candidate_dir/$(basename -- "$candidate")"
        export SWAT_MISSION_LLVM
        unset SWAT_MISSION_TRACE SWAT_MISSION_TRACE_LOAD ;;
    current|metal|--release|--benchmark|baseline)
        unset SWAT_MISSION_LLVM ;;
    *) echo "Unknown mode: $mode" >&2; exit 64 ;;
esac
exe=$(find "$game" -maxdepth 1 -type f -iname swat.exe -print -quit)
if [ -z "$exe" ]; then
    echo "Missing swat.exe in $game" >&2
    exit 1
fi
if pgrep -f '[r]un\.py|[p]rofile_pooled\.py' >/dev/null; then
    echo "Close the running SWAT 3 session before launching another." >&2
    exit 1
fi

python_bin=${SWAT3_PYTHON:-$here/.venv/bin/python}
if [ ! -x "$python_bin" ] || [ ! -s "$here/.release-build" ] ||
   [ "$(shasum -a 256 < "$exe")" != "$(cat "$here/.release-build")" ] ||
   [ ! -f "$here/menu/start.dylib" ] || [ ! -f "$here/menu/extra.dylib" ] ||
   [ ! -f "$here/menu/display.dylib" ] ||
   [ "$here/menu/display.m" -nt "$here/menu/display.dylib" ] ||
   [ "$here/menu/keyed_copy.h" -nt "$here/menu/display.dylib" ] || [ ! -f "$here/menu/raster.dylib" ] ||
   [ ! -f "$here/metal-textures/raster-metal-exact.dylib" ] ||
   [ ! -f "$here/metal-raster/native_crt_format.dylib" ] ||
   [ ! -f "$here/metal-raster/fast_win32.dylib" ] ||
   [ ! -f "$here/metal-raster/arena_native.dylib" ] ||
   [ ! -f "$here/metal-raster/mixed_bridge.dylib" ] ||
   [ ! -f "$here/perf-register-batch/llvm-fp/target-x87-mapped-host.dylib" ] ||
   [ ! -f "$here/perf-register-batch/llvm-fp/target-x87-mapped-host.json" ]; then
    sh "$here/setup.sh" "$game"
fi

if [ "$mode" != baseline ] &&
   { [ "$here/metal-textures/metal_raster.m" -nt "$here/metal-textures/raster-metal-exact.dylib" ] ||
     [ "$here/metal-textures/build-metal.sh" -nt "$here/metal-textures/raster-metal-exact.dylib" ]; }; then
    SWAT3_PYTHON="$python_bin" sh "$here/metal-textures/build-metal.sh"
fi

if [ ! -f "$here/menu/pcm.dylib" ] ||
   [ "$here/menu/pcm.c" -nt "$here/menu/pcm.dylib" ] ||
   [ "$here/menu/build-pcm.sh" -nt "$here/menu/pcm.dylib" ]; then
    sh "$here/menu/build-pcm.sh"
fi

if [ "$mode" != baseline ] &&
   [ "$here/metal-raster/fast_win32.c" -nt "$here/metal-raster/fast_win32.dylib" ]; then
    SWAT3_PYTHON="$python_bin" sh "$here/metal-raster/build-native-runtime.sh"
fi

compiler="$here/perf-register-batch/llvm-fp"
if [ "$mode" = current ]; then
    candidate="$here/.llvm-runtime/current.dylib"
    if { [ ! -r "$candidate" ] || [ ! -r "${candidate%.dylib}.json" ]; } &&
       [ -r "$here/.llvm-runtime/mission-n.tsv" ]; then
        SWAT3_PYTHON="$python_bin" sh "$here/setup.sh" "$game" --llvm-only
    fi
    if [ -r "$candidate" ] && [ -r "${candidate%.dylib}.json" ]; then
        SWAT_MISSION_LLVM="$candidate"
        export SWAT_MISSION_LLVM
    else
        echo "No local LLVM build installed. Using the release runtime." >&2
    fi
fi
if [ -n "${SWAT_MISSION_LLVM:-}" ] &&
   { [ "$compiler/mixed_bridge.c" -nt "$here/metal-raster/mixed_bridge.dylib" ] ||
     [ "$here/recompiler/cpu_state.h" -nt "$here/metal-raster/mixed_bridge.dylib" ]; }; then
    SWAT3_PYTHON="$python_bin" sh "$here/metal-raster/build-metal.sh"
fi
if [ "$mode" != baseline ] &&
   { [ "$compiler/release-targets.txt" -nt "$compiler/target-x87-mapped-host.dylib" ] ||
     [ "$compiler/release-targets.txt" -nt "$compiler/target-x87-mapped-host.json" ]; }; then
    SWAT3_PYTHON="$python_bin" sh "$compiler/build-release-targets.sh" "$exe"
fi

unset SWAT_ISOLATE SWAT_TEST_EVENTS SWAT_CAPTURE SWAT_CAPTURE_DIR SWAT_PROBE SWAT_SLOW_D3D
unset SWAT_METAL_PAIRED SWAT_NATIVE_PAIRED SWAT_NATIVE_SWEEP SWAT_INTERACTIVE_QOS
unset SWAT_HOST_TRACE SWAT_GC_TRACE SWAT_TEXTURE_TRACE
if { [ "$mode" = --benchmark ] || [ "$mode" = --benchmark-llvm ]; } &&
   [ "${SWAT_GUEST_TIMING:-0}" = 1 ]; then
    perf="$here/perf-register-batch"
    if [ ! -f "$perf/guest_block_time.dylib" ] ||
       [ "$perf/guest_block_time.c" -nt "$perf/guest_block_time.dylib" ]; then
        SWAT3_PYTHON="$python_bin" sh "$perf/build-perf-tools.sh"
    fi
else
    unset SWAT_GUEST_TIMING
fi
export SWAT_NATIVE_LAYOUT=mapped-host SWAT_TILE_SIZE=8 SWAT_TEXTURE_COMPAT=1
export SWAT_FAST_WIN32=1 SWAT_FAST_MISC=1 SWAT_CRT_TLS=1 SWAT_NATIVE_CRT=1
export SWAT_NATIVE_CRT_FAST=1 SWAT_NATIVE_ARENA=1 SWAT_NATIVE_FORMAT=1
case "$mode" in
    --benchmark|--benchmark-llvm)
        SWAT3_GAME_DIR="$game" SWAT3_BASELINE_DIR="$here/menu" SWAT3_PYTHON="$python_bin" \
            exec sh "$here/benchmark-mission.sh" metal-pooled ;;
    baseline)
        cd "$here/menu"
        exec "$python_bin" -Bu run.py "$game" --local ;;
    *)
        exec "$python_bin" -Bu "$here/metal-raster/profile_pooled.py" "$here/menu" "$game" --local ;;
esac
