#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case "${1:-}" in
    -h|--help)
        echo 'Usage: sh play.sh [GOG_GAME_DIR] [--benchmark|baseline]'
        exit 0 ;;
esac
game=$(CDPATH= cd -- "${1:-${SWAT3_GAME_DIR:-$here/../SWAT3}}" && pwd)
mode=${2:-metal}
case "$mode" in
    metal|--benchmark|baseline) ;;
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
   [ "$here/menu/display.m" -nt "$here/menu/display.dylib" ] || [ ! -f "$here/menu/raster.dylib" ] ||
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

compiler="$here/perf-register-batch/llvm-fp"
if [ "$mode" != baseline ] &&
   { [ "$compiler/release-targets.txt" -nt "$compiler/target-x87-mapped-host.dylib" ] ||
     [ "$compiler/release-targets.txt" -nt "$compiler/target-x87-mapped-host.json" ]; }; then
    SWAT3_PYTHON="$python_bin" sh "$compiler/build-release-targets.sh" "$exe"
fi

unset SWAT_ISOLATE SWAT_TEST_EVENTS SWAT_CAPTURE SWAT_CAPTURE_DIR SWAT_PROBE SWAT_SLOW_D3D
unset SWAT_METAL_PAIRED SWAT_NATIVE_PAIRED SWAT_NATIVE_SWEEP SWAT_INTERACTIVE_QOS
unset SWAT_GUEST_TIMING SWAT_HOST_TRACE SWAT_GC_TRACE SWAT_TEXTURE_TRACE
export SWAT_NATIVE_LAYOUT=mapped-host SWAT_TILE_SIZE=8 SWAT_TEXTURE_COMPAT=1
export SWAT_FAST_WIN32=1 SWAT_FAST_MISC=1 SWAT_CRT_TLS=1 SWAT_NATIVE_CRT=1
export SWAT_NATIVE_CRT_FAST=1 SWAT_NATIVE_ARENA=1 SWAT_NATIVE_FORMAT=1
case "$mode" in
    --benchmark)
        SWAT3_GAME_DIR="$game" SWAT3_BASELINE_DIR="$here/menu" SWAT3_PYTHON="$python_bin" \
            exec sh "$here/benchmark-mission.sh" metal-pooled ;;
    baseline)
        cd "$here/menu"
        exec "$python_bin" -Bu run.py "$game" --local ;;
    *)
        exec "$python_bin" -Bu "$here/metal-raster/profile_pooled.py" "$here/menu" "$game" --local ;;
esac
