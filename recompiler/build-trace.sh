#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python_bin=${SWAT3_PYTHON:-$here/../.venv/bin/python}
unicorn=$("$python_bin" -c 'import unicorn; print(unicorn.__path__[0])')
clang -O3 -Wall -Wextra -dynamiclib "$here/execution_trace.c" \
    -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
    -o "$here/execution_trace-next.dylib"
mv "$here/execution_trace-next.dylib" "$here/execution_trace.dylib"
