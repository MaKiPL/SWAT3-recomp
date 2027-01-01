#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$here/../.." && pwd)
exe=$1
python_bin=${SWAT3_PYTHON:-$repo/.venv/bin/python}

set --
while IFS= read -r option; do
    set -- "$@" "$option"
done < "$here/release-targets.txt"

exec "$python_bin" "$here/build_candidates.py" "$exe" "$repo/menu" \
    "$here/target-x87-mapped-host.dylib" "$@"
