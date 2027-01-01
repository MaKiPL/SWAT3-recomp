#!/bin/sh
set -eu
cd "$(dirname "$0")"

python_bin="${SWAT3_PYTHON:-../.venv/bin/python}"
unicorn="${UNICORN_DIR:-}"
if [ -z "$unicorn" ]; then
    if [ ! -x "$python_bin" ]; then
        echo "Python environment missing at $python_bin. Run 'sh play.sh' from the repository root first." >&2
        exit 1
    fi
    unicorn=$("$python_bin" -c 'import unicorn; print(unicorn.__path__[0])')
fi

clang -dynamiclib -O3 -Wno-deprecated-declarations -fobjc-arc \
    raster.c metal_raster.m -framework Metal -framework Foundation \
    -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
    -o raster-metal-next.dylib
clang -dynamiclib -O2 -Wno-deprecated-declarations -fobjc-arc \
    metal_raster.m -framework Metal -framework Foundation -o metal_raster-next.dylib
mv raster-metal-next.dylib raster-metal.dylib
mv metal_raster-next.dylib metal_raster.dylib

if [ -f "../perf-register-batch/llvm-fp/mixed_bridge.c" ]; then
    clang -dynamiclib -O3 ../perf-register-batch/llvm-fp/mixed_bridge.c \
        -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
        -o mixed_bridge-next.dylib
    mv mixed_bridge-next.dylib mixed_bridge.dylib
fi
