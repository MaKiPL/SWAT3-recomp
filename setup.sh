#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"

python_bin="${PYTHON_BIN:-python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
    echo "Nie znaleziono $python_bin. Zainstaluj Python 3.12+." >&2
    exit 1
fi
if ! command -v clang >/dev/null 2>&1; then
    echo "Nie znaleziono clang. Zainstaluj Xcode Command Line Tools: xcode-select --install" >&2
    exit 1
fi

if [ ! -d ".venv" ]; then
    echo "Tworzenie środowiska .venv..."
    "$python_bin" -m venv .venv
fi

echo "Instalacja zależności Pythona (requirements.txt)..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo "Kompilacja natywnych bibliotek macOS / Metal..."
sh menu/build-display.sh
sh metal-raster/build-metal.sh
sh perf-register-batch/build-perf-tools.sh

echo ""
echo "Gotowe! Aby uruchomić grę:"
echo "  1) Wygeneruj start.dylib i extra.dylib w katalogu menu/ ze swojego legalnego SWAT3.exe"
echo "     (zobacz sekcję 'Recompilation' w README.md)."
echo "  2) Uruchom: sh play.sh /sciezka/do/SWAT3"
