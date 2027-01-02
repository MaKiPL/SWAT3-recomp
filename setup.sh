#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"
game=$(CDPATH= cd -- "${1:-${SWAT3_GAME_DIR:-$here/../SWAT3}}" && pwd)
exe=$(find "$game" -maxdepth 1 -type f -iname swat.exe -print -quit)
if [ -z "$exe" ]; then
    echo "Missing swat.exe in $game" >&2
    exit 1
fi

if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
    echo "This release requires Apple Silicon macOS." >&2
    exit 1
fi
if ! xcode-select -p >/dev/null 2>&1; then
    echo "Install Xcode Command Line Tools with: xcode-select --install" >&2
    exit 1
fi

check_python() {
    "$1" -c 'import sys; sys.exit("Python 3.12 or newer is required") if sys.version_info < (3, 12) else None'
}

build_current_llvm() {
    trace=$1
    runtime="$here/.llvm-runtime"
    mkdir -p "$runtime"
    stage=$(mktemp -d "$runtime/build.XXXXXXXX")
    trap 'rm -rf "$stage"' EXIT
    "$SWAT3_PYTHON" "$here/recompiler/trace_lift.py" "$exe" "$trace" \
        "$stage/current.dylib" --entry 0x557a20
    cp "$trace" "$stage/mission-n.tsv"
    mv "$stage/current.dylib" "$runtime/current.dylib"
    mv "$stage/current.json" "$runtime/current.json"
    mv "$stage/mission-n.tsv" "$runtime/mission-n.tsv"
}

if [ "${2:-}" = --llvm-only ]; then
    SWAT3_PYTHON=${SWAT3_PYTHON:-$here/.venv/bin/python}
    check_python "$SWAT3_PYTHON"
    build_current_llvm "${3:-$here/.llvm-runtime/mission-n.tsv}"
    exit 0
fi

if [ -z "${SWAT3_PYTHON:-}" ]; then
    SWAT3_PYTHON="$here/.venv/bin/python"
    if [ ! -x "$SWAT3_PYTHON" ]; then
        python_bin=${PYTHON_BIN:-}
        if [ -z "$python_bin" ]; then
            python_bin=$(command -v python3.12 || command -v python3)
        fi
        check_python "$python_bin"
        "$python_bin" -m venv "$here/.venv"
    fi
    check_python "$SWAT3_PYTHON"
    "$SWAT3_PYTHON" -m pip install -r requirements.txt
else
    check_python "$SWAT3_PYTHON"
fi
export SWAT3_PYTHON
rm -f .release-build
echo "Building the port from your local GOG executable..."
(cd recompiler && "$SWAT3_PYTHON" batch.py "$exe")
(cd menu && "$SWAT3_PYTHON" build.py && "$SWAT3_PYTHON" extra.py "$exe")
sh menu/build-display.sh
sh menu/build-pcm.sh
sh metal-raster/build-metal.sh
sh metal-textures/build-metal.sh
sh metal-raster/build-native-runtime.sh
sh perf-register-batch/build-perf-tools.sh
sh perf-register-batch/llvm-fp/build-release-targets.sh "$exe"
shasum -a 256 < "$exe" > .release-build
if [ -n "${SWAT3_LLVM_TRACE:-}" ]; then
    build_current_llvm "$SWAT3_LLVM_TRACE"
elif [ -r "$here/.llvm-runtime/mission-n.tsv" ]; then
    build_current_llvm "$here/.llvm-runtime/mission-n.tsv"
fi
