#!/bin/sh
set -eu

cd "$(dirname "$0")"
clang -dynamiclib -O3 -Wall -Wextra pcm.c -o pcm-next.dylib
mv pcm-next.dylib pcm.dylib
