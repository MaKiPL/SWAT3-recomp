#!/bin/sh
set -eu
cd "$(dirname "$0")"
python_bin="${SWAT3_PYTHON:-../.venv/bin/python}"
unicorn=$("$python_bin" -c 'import unicorn; print(unicorn.__path__[0])')
clang -dynamiclib -O3 -DSWAT_EXACT_RASTER_HOOK -Wno-deprecated-declarations -fobjc-arc \
    raster.c metal_raster.m -framework Metal -framework Foundation \
    -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
    -o raster-metal-exact-next.dylib
clang -dynamiclib -O2 -Wno-deprecated-declarations -fobjc-arc \
    metal_raster.m -framework Metal -framework Foundation -o metal_raster-next.dylib
mv raster-metal-exact-next.dylib raster-metal-exact.dylib
mv metal_raster-next.dylib metal_raster.dylib
