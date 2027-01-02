#!/bin/sh
set -eu
umask 077

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
baseline="${SWAT3_BASELINE_DIR:-$here/menu}"
python_bin="${SWAT3_PYTHON:-$here/.venv/bin/python}"
game="${SWAT3_GAME_DIR:-$(dirname "$here")/SWAT3}"

case "${1:-}" in
    baseline) profile="$here/profile_runtime.py" ;;
    registers) profile="$here/perf-register-batch/profile_batch.py" ;;
    d3d) profile="$here/perf-register-batch/profile_fast_d3d.py" ;;
    tlb) profile="$here/perf-register-batch/profile_tlb.py" ;;
    blocks) profile="$here/perf-register-batch/profile_blocks.py" ;;
    block-time) profile="$here/perf-register-batch/profile_block_time.py" ;;
    crt) profile="$here/perf-register-batch/profile_crt.py" ;;
    leaf) profile="$here/perf-register-batch/profile_leaf.py" ;;
    inline) profile="$here/perf-register-batch/profile_inline.py" ;;
    neon) profile="$here/perf-register-batch/profile_neon.py" ;;
    function-time) profile="$here/perf-register-batch/profile_function_time.py" ;;
    api-time) profile="$here/perf-register-batch/profile_api_time.py" ;;
    metal) profile="$here/metal-raster/profile_metal.py" ;;
    metal-x87) profile="$here/metal-raster/profile_x87.py" ;;
    metal-x87-wide) profile="$here/metal-raster/profile_x87_wide.py" ;;
    metal-pooled) profile="$here/metal-raster/profile_pooled.py" ;;
    metal-native-leaves) profile="$here/metal-raster/profile_native_leaves.py" ;;
    llvm-trace) profile="$here/perf-register-batch/profile_llvm_trace.py" ;;
    llvm-stack) profile="$here/perf-register-batch/profile_llvm_stack.py" ;;
    llvm-stack-o2) profile="$here/perf-register-batch/profile_llvm_stack_o2.py" ;;
    llvm-o2) profile="$here/perf-register-batch/profile_llvm_o2.py" ;;
    *) echo "Usage: benchmark-mission.sh baseline|registers|d3d|tlb|blocks|block-time|crt|leaf|inline|neon|function-time|api-time|metal|metal-x87|metal-x87-wide|metal-pooled|metal-native-leaves|llvm-trace|llvm-stack|llvm-stack-o2|llvm-o2" >&2; exit 64 ;;
esac

if pgrep -f '[r]un\.py|[p]rofile_(runtime|batch|fast_d3d|tlb|blocks|block_time|crt|leaf|inline|neon|function_time|api_time|metal|x87|x87_wide|pooled|native_leaves|llvm_loop|llvm_trace|llvm_stack|llvm_stack_o2|llvm_o2)\.py' >/dev/null; then
    echo "Close the active SWAT 3 session before running the benchmark." >&2
    exit 1
fi

timeout=480
if [ -n "${SWAT_MISSION_TRACE:-}" ]; then
    timeout=1800
    if [ "$profile" != "$here/metal-raster/profile_pooled.py" ]; then
        echo "Mission tracing requires metal-pooled." >&2
        exit 64
    fi
    if [ -z "${SWAT_TRACE_LIBRARY:-}" ] &&
       { [ ! -f "$here/recompiler/execution_trace.dylib" ] ||
         [ "$here/recompiler/execution_trace.c" -nt "$here/recompiler/execution_trace.dylib" ]; }; then
        SWAT3_PYTHON="$python_bin" sh "$here/recompiler/build-trace.sh"
    fi
fi

export SWAT_ISOLATE=1
unset SWAT_CAPTURE SWAT_PROBE SWAT_SLOW_D3D
# Mission N: Saint Dimitri Holy Trinity Church, selected on the Metro map.
export SWAT_TEST_EVENTS='16,512,400,360 20,513,400,360 24,514,400,360 42,512,349,201 45,513,349,201 50,514,349,201 70,512,526,163 74,513,526,163 78,514,526,163 96,512,116,225 100,513,116,225 104,514,116,225 118,512,400,544 122,513,400,544 126,514,400,544'
exec perl -e 'alarm shift @ARGV; exec @ARGV' "$timeout" "$python_bin" -Bu "$profile" "$baseline" "$game" --local
