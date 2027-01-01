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

clang -dynamiclib -O3 raster.c -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 -o raster-next.dylib
clang -dynamiclib -fobjc-arc -O2 display.m -framework AppKit -framework CoreGraphics -framework Metal -framework QuartzCore -o display-next.dylib
clang -fobjc-arc -O2 local.m -framework AppKit -o local-next
mv raster-next.dylib raster.dylib
mv display-next.dylib display.dylib
mv local-next local
