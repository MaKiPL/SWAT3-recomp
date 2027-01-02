# SWAT 3 — macOS ARM64 / Metal Port (Experimental)

Experimental static recomp project for SWAT 3 GOG version. Currently focusing on actually running the game on Metal M-series MacBooks. It works by static LLVM recompilation + Unicorn x86 fallback + Python Win32/DirectDraw shim + native Metal presentation/rasterization. I do want this port to be universal for all platforms including Windows64. The first mission benchmark averaged 37.5–37.8 FPS across two runs of this release on the test Mac. There's currently no way to run the game on anything
else. Ideally I'd want full LLVM recomp. 

Experimental hybrid port of *SWAT 3* to Apple Silicon macOS (ARM64):
- **Window & 3D presentation:** native macOS AppKit + Metal (`menu/display.m`)
- **3D rasterization:** GPU Metal compute/render shader (`metal-raster/raster.metal`)
- **Game logic:** static LLVM recompilation to ARM64 (`.dylib`) + Unicorn x86 fallback
- **Win32 / DirectDraw / Direct3D shim:** Python 3.12 (`menu/run.py`, `dd.py`, `d3d.py`)

See [`POMIARY.md`](POMIARY.md) for current performance measurements, including frame-time dips.

> **Legal notice:** This repository contains **no** copyrighted game files, **no** `SWAT3.exe`, and **no** prebuilt libraries lifted from the game binary (`start.dylib`, `extra.dylib`, `recompiler.db`). You must supply your own legal copy of *SWAT 3*.

## What next

- Improving frame times for a more consistent 30+ FPS on M1/M2 Macs
- Extending sound support and compatibility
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

## Run

From the repository root, pass the folder containing `swat.exe`:

```sh
sh play.sh "/path/to/SWAT3"
```

If the game is in a sibling folder named `SWAT3`, running `sh play.sh` is enough. On first launch the script installs dependencies and compiles the port locally from your GOG executable. Later launches reuse that build. Enter your own CD key in the macOS prompt when asked. After the game accepts it, the launcher saves it as `swat3.key` next to `swat.exe` for later launches.

The interactive launcher uses the local LLVM build when one is installed. To
install it from a Mission N trace, run `sh setup.sh /path/to/SWAT3 --llvm-only /path/to/mission-n.tsv`
after the initial setup. The setup keeps the trace and generated library in
`.llvm-runtime/`. See the [trace instructions](recompiler/README.md) to record
a capture. Use `sh play.sh /path/to/SWAT3 --release` for the release runtime.
`--benchmark` also uses the release runtime for comparisons.

The game loads ZIP-backed resource archives into RAM on first open and reuses the compressed bytes across file handles. Set `SWAT3_RAM_ARCHIVES=0` to stream them from disk.

On macOS you can set `SWAT_METAL_CACHE=1` to persist Metal compute pipeline archives in `metal-textures/.pipeline-cache`. The archive is specific to the shader, GPU and tile size. Metal still loads the shader source. The option is off by default because warm runs on the test Mac showed no meaningful initialization speedup.

For game audio, install SDL2 (for example, `brew install sdl2`). For movies, install FFmpeg with `ffmpeg` and `ffprobe` available on your PATH (for example, `brew install ffmpeg`). Movies play in the game window. Press Esc or click to skip a movie.

On the supported GOG build the port exposes the 1280×720 and 1920×1080 display modes. Set `res=1280 720` or `res=1920 1080` in the installation’s `Swat.cfg` to select one at launch.

The mouse is captured for relative camera movement in 3D gameplay. Menus use the regular cursor, and switching away from the game releases it.

## Benchmarks

```sh
sh play.sh "/path/to/SWAT3" --benchmark > benchmark.log
python3 benchmark-summary.py benchmark.log
```

The benchmark skips movies and runs the Saint Dimitri Holy Trinity Church mission (Mission N).

Use `SWAT_GUEST_TIMING=1` with `--benchmark` to print up to 800 hot Unicorn regions. The timer estimates time between guest basic blocks, so use a separate run for FPS comparisons. The candidate compiler accepts `regions:PATH` for direct entry points or `regions-local:PATH` for dependencies callable within the native library. Use `regions-closed:PATH` to promote an entry only if its reachable calls stay inside the generated library.

For static-recompilation experiments on the supported executable, the candidate compiler also accepts `recover-destructors`, `window-switches`, and `tail-thunks`. These recover MSVC destructor entries, enable the window procedure’s jump tables, and expose two checked virtual method thunks to native callers. The release target list keeps its verified set of Unicorn hooks.

To run the reference baseline, use `sh play.sh "/path/to/SWAT3" baseline`.

## Repository layout

- `setup.sh` — creates `.venv`, installs dependencies, builds native `.dylib` libraries
- `play.sh` — interactive game launcher (takes path to `SWAT3/`)
- `requirements.txt` — pinned Python dependencies (`capstone`, `pefile`, `unicorn`)
- `menu/` — runtime host (`run.py`, DirectDraw/D3D shims, AppKit/Metal display, `build.py`, `extra.py`)
- `metal-raster/` — GPU Metal rasterizer shader and `play_metal.py` wrapper
- `recompiler/` — static x86-to-LLVM-IR lifter sources
- `perf-register-batch/` — runtime profiling, Unicorn C API batching, and LLVM experiments
- `POMIARY.md` — benchmark results and notes
