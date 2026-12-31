#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
baseline="${SWAT3_BASELINE_DIR:-$here/menu}"
python_bin="${SWAT3_PYTHON:-$here/.venv/bin/python}"

case "${1:-}" in
    -h|--help|help)
        echo "Użycie: sh play.sh [SCIEZKA_DO_SWAT3] [metal|metal-native-leaves|baseline]"
        echo "  metal                — rasteryzacja Metal + hook Unicorn (~10,3 FPS, domyślny)"
        echo "  metal-native-leaves  — Metal + 7 funkcji ARM64 (~11,9 FPS)"
        echo "  baseline             — oryginalna wersja referencyjna (~6,0 FPS)"
        exit 0
        ;;
    metal|metal-native-leaves|baseline)
        game="${SWAT3_GAME_DIR:-$(dirname "$here")/SWAT3}"
        mode="$1"
        ;;
    "")
        game="${SWAT3_GAME_DIR:-$(dirname "$here")/SWAT3}"
        mode="metal"
        ;;
    *)
        game="$1"
        mode="${2:-metal}"
        ;;
esac

case "$mode" in
    baseline|metal|metal-native-leaves) ;;
    *)
        echo "Nieznany tryb: $mode" >&2
        echo "Użycie: sh play.sh [SCIEZKA_DO_SWAT3] [metal|metal-native-leaves|baseline]" >&2
        exit 64
        ;;
esac

if [ ! -x "$python_bin" ]; then
    echo "Brak środowiska Python: $python_bin" >&2
    echo "Uruchom najpierw: sh setup.sh" >&2
    exit 1
fi
if [ ! -f "$baseline/run.py" ]; then
    echo "Brak pliku uruchomieniowego: $baseline/run.py" >&2
    exit 1
fi
if [ ! -d "$game" ]; then
    echo "Brak katalogu z danymi gry: $game" >&2
    echo "Podaj ścieżkę jako argument: sh play.sh /sciezka/do/SWAT3" >&2
    exit 1
fi
if [ ! -f "$baseline/start.dylib" ] || [ ! -f "$baseline/extra.dylib" ]; then
    echo "Brak start.dylib lub extra.dylib w katalogu $baseline." >&2
    echo "Musisz je wygenerować lokalnie z własnego SWAT3.exe (zobacz README.md)." >&2
    exit 1
fi

if pgrep -f '[r]un\.py|[p]lay_metal\.py|[p]rofile_(runtime|batch|fast_d3d|tlb|blocks|block_time|crt|leaf|inline|neon|function_time|api_time|metal|x87|x87_wide|pooled|native_leaves|llvm_loop|llvm_trace|llvm_stack|llvm_stack_o2|llvm_o2)\.py' >/dev/null; then
    echo "Wykryto już uruchomioną sesję SWAT 3. Zamknij ją przed startem." >&2
    exit 1
fi

unset SWAT_TEST_EVENTS SWAT_ISOLATE SWAT_CAPTURE SWAT_PROBE SWAT_SLOW_D3D SWAT_METAL_PAIRED SWAT_NATIVE_PAIRED
echo "Uruchamiam SWAT 3 ($mode)... pierwsze ładowanie (kompilacja shadera Metal) może potrwać kilkanaście sekund."

case "$mode" in
    baseline)
        exec "$python_bin" -Bu "$baseline/run.py" "$game" --local
        ;;
    metal)
        exec "$python_bin" -Bu "$here/metal-raster/play_metal.py" "$baseline" "$game" --local
        ;;
    metal-native-leaves)
        exec "$python_bin" -Bu "$here/metal-raster/play_metal.py" --native-leaves "$baseline" "$game" --local
        ;;
esac
