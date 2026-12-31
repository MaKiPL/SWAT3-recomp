# SWAT 3 — macOS ARM64 / Metal Port (Experimental)

Experimental static recomp project for SWAT 3 GOG version. Currently focusing on actually running the game on Metal M-series MacBooks. It works by static LLVM recompilation + Unicorn x86 fallback + Python Win32/DirectDraw shim + native Metal presentation/rasterization. I do want this port to be universal for all platforms including Windows64. Currently it runs in 5-8FPS on MacBook Air M1. There's currently no way to run the game on anything
else. Ideally I'd want full LLVM recomp. 

Experimental hybrid port of *SWAT 3* to Apple Silicon macOS (ARM64):
- **Window & 3D presentation:** native macOS AppKit + Metal (`menu/display.m`)
- **3D rasterization:** GPU Metal compute/render shader (`metal-raster/raster.metal`)
- **Game logic:** static LLVM recompilation to ARM64 (`.dylib`) + Unicorn x86 fallback
- **Win32 / DirectDraw / Direct3D shim:** Python 3.12 (`menu/run.py`, `dd.py`, `d3d.py`)

See [`POMIARY.md`](POMIARY.md) for current performance measurements (currently ~6–12 FPS, optimization in progress).

> **Legal notice:** This repository contains **no** copyrighted game files, **no** `SWAT3.exe`, and **no** prebuilt libraries lifted from the game binary (`start.dylib`, `extra.dylib`, `recompiler.db`). You must supply your own legal copy of *SWAT 3*.

## What next

- Replace some polish text in scripts... xD just go along with this README
- Getting this to playable state of 30+ FPS on M1/M2 Macs (currently ~6–12 FPS)
- Fixing bugs with rendering
- Adding sound support
- Adding video support
- Adding remaining platforms (First Linux x86-64/ARM64, then Window x86-64, then maybe WebAssembly or Android/iOS, but I have no idea how to support controls on mobile platforms)

## AI slop warning

This project is created majorly by AI. Though this readme was modified by human. I'm a real programmer, but you know... project like this would take hell amount of time and AI is just better at RE than me and would do this extremely faster. Sorry... :/

## Screenshots

![Screenshot 1](screenshots/screenshot1.png)
![Screenshot 2](screenshots/screenshot2.png)
![Screenshot 3](screenshots/screenshot3.png)
![Screenshot 4](screenshots/screenshot4.png)
![Screenshot 5](screenshots/screenshot5.png)
![Screenshot 6](screenshots/screenshot6.png)

## Requirements

- macOS on Apple Silicon (ARM64)
- Xcode Command Line Tools (`xcode-select --install`)
- Python 3.12+
- Your own copy of *SWAT 3*

## 1. Setup for M-series MacOS

Creates `.venv`, installs [`requirements.txt`](requirements.txt) (`capstone`, `pefile`, `unicorn`), and compiles the native macOS/Metal libraries:

```sh
sh setup.sh
```

## 2. Recompilation (generate `start.dylib` & `extra.dylib`)

Because `start.dylib` and `extra.dylib` contain code lifted directly from the original `SWAT3.exe`, they are **not** included in this repository. To build them locally from your copy of the game:

1. Use the lifter scripts in `recompiler/` (`batch.py`, `lift.py`, `x87.py`) with a function address map (`functions.json`) and your `SWAT3.exe` to produce `recompiler.db` (see [`recompiler/README.md`](recompiler/README.md)).
2. Place or point `recompiler.db` at `menu/` / `recompiler/` and compile:
   - `menu/build.py` → `menu/start.dylib`
   - `menu/extra.py` → `menu/extra.dylib`

## 3. Run

Pass the path to your *SWAT 3* game folder:

```sh
# Default: Metal GPU rasterizer + Unicorn hook (~10.3 FPS)
sh play.sh /path/to/SWAT3

# Fastest experimental mode: Metal + 7 native ARM64 leaf functions (~11.9 FPS)
sh play.sh /path/to/SWAT3 metal-native-leaves

# Reference baseline (~6.0 FPS)
sh play.sh /path/to/SWAT3 baseline
```

The first launch compiles `raster.metal` on the fly and loads the game image, so startup can take a few seconds.

## 4. Benchmarks

```sh
SWAT3_GAME_DIR=/path/to/SWAT3 sh benchmark-mission.sh baseline
SWAT3_GAME_DIR=/path/to/SWAT3 sh benchmark-mission.sh metal
SWAT3_GAME_DIR=/path/to/SWAT3 sh benchmark-mission.sh metal-native-leaves
python3 benchmark-summary.py /path/to/log
```

## Repository layout

- `setup.sh` — creates `.venv`, installs dependencies, builds native `.dylib` libraries
- `play.sh` — interactive game launcher (takes path to `SWAT3/`)
- `requirements.txt` — pinned Python dependencies (`capstone`, `pefile`, `unicorn`)
- `menu/` — runtime host (`run.py`, DirectDraw/D3D shims, AppKit/Metal display, `build.py`, `extra.py`)
- `metal-raster/` — GPU Metal rasterizer shader and `play_metal.py` wrapper
- `recompiler/` — static x86-to-LLVM-IR lifter sources
- `perf-register-batch/` — runtime profiling, Unicorn C API batching, and LLVM experiments
- `POMIARY.md` — benchmark results and notes
