#!/bin/sh
set -eu
cd "$(dirname "$0")"
python_bin="${SWAT3_PYTHON:-../.venv/bin/python}"
unicorn=$("$python_bin" -c 'import unicorn; print(unicorn.__path__[0])')
for source in fast_win32 native_crt_fast native_crt_format; do
    clang -dynamiclib -O3 -Wall -Wextra -Wno-unused-parameter "$source.c" \
        -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
        -o "$source-next.dylib"
    mv "$source-next.dylib" "$source.dylib"
done
clang++ -std=c++17 -dynamiclib -O3 -Wall -Wextra -Wno-unused-parameter arena_native.cpp \
    -I"$unicorn/include" -L"$unicorn/lib" -Wl,-rpath,"$unicorn/lib" -lunicorn.2 \
    -o arena_native-next.dylib
mv arena_native-next.dylib arena_native.dylib
