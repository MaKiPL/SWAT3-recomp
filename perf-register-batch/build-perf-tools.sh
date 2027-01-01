#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"

python_bin="${SWAT3_PYTHON:-../.venv/bin/python}"
unicorn="${UNICORN_DIR:-}"
if [ -z "$unicorn" ]; then
    if [ ! -x "$python_bin" ]; then
        echo "Python environment missing at $python_bin. Run 'sh play.sh' from the repository root first." >&2
        exit 1
    fi
    unicorn=$("$python_bin" -c 'import unicorn; print(unicorn.__path__[0])')
fi

for source in guest_blocks guest_block_time native_crt; do
    clang -dynamiclib -O3 -Wall -Wextra -Wno-unused-parameter \
        "$source.c" -I"$unicorn/include" -L"$unicorn/lib" \
        -Wl,-rpath,"$unicorn/lib" -lunicorn.2 -o "$source-next.dylib"
    mv "$source-next.dylib" "$source.dylib"
done
