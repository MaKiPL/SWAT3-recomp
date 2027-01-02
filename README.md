# SWAT 3 — Experimental native port

The port statically recompiles the supported SWAT 3 GOG executable to native code with LLVM. Unicorn runs guest code that has yet to be lifted. A Python compatibility layer provides the Win32, DirectDraw and Direct3D interfaces.

- **Apple Silicon macOS** uses AppKit and the Metal renderer.
- **Windows x64 and Linux x64/arm64** use the SDL2 window and input backend, FreeType text rendering and the CPU renderer with the shared texture sampling code. Game logic uses the same LLVM lifter and mixed execution bridge.

See [`POMIARY.md`](POMIARY.md) for current performance measurements, including frame-time dips.

> **Legal notice:** This repository contains **no** copyrighted game files, **no** `SWAT3.exe`, and **no** prebuilt libraries lifted from the game binary (`start.dylib`, `extra.dylib`, `recompiler.db`). You must supply your own legal copy of *SWAT 3*.

## What next

- Improving frame times for a more consistent 30+ FPS on M1/M2 Macs
- Extending sound support and compatibility
- Measuring and improving Windows and Linux frame times

## AI slop warning

This project is created majorly by AI. Though this readme was modified by human. I'm a real programmer, but you know... project like this would take hell amount of time and AI is just better at RE than me and would do this extremely faster. Sorry... :/

## Screenshots

![Screenshot 1](screenshots/screenshot1.png)
![Screenshot 2](screenshots/screenshot2.png)
![Screenshot 3](screenshots/screenshot3.png)
![Screenshot 4](screenshots/screenshot4.png)
![Screenshot 5](screenshots/screenshot5.png)
![Screenshot 6](screenshots/screenshot6.png)

## Requirements and launch

Use the supported GOG installation. The launchers use native 64-bit Python 3.12 or newer. The first launch installs the Python dependencies in a local virtual environment and builds native libraries from your executable. The game directory can be omitted when it is a sibling directory named `SWAT3`, or set with `SWAT3_GAME_DIR`.

### Windows x64

Run from a regular PowerShell. The launcher can install missing tools through Windows App Installer (`winget`).

```powershell
.\play.cmd "C:\Games\SWAT3"
```

On first launch the command sets up Python, the C++ toolchain, LLVM, SDL2, FreeType, FFmpeg and the virtual environment as needed. It reuses existing tools and an existing vcpkg installation selected by `VCPKG_ROOT`. Windows may show its normal installer or administrator prompts. See the [Visual Studio setup](https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio?view=vs-2022) and [vcpkg setup](https://learn.microsoft.com/en-us/vcpkg/get_started/get-started-vs) documentation.

### Linux x64 and arm64

Run from a terminal on a distribution with Python 3.12 or newer available.

```sh
sh play.sh "/path/to/SWAT3"
```

The launcher checks the dependencies and uses APT, DNF or Pacman if it needs to install packages. The package manager may prompt for confirmation or sudo credentials. On other distributions, provide Clang, Python venv support, pkg-config, SDL2 and FreeType development packages, a TrueType font and FFmpeg. Use `SWAT3_FONT` if you want to select a specific font. The SDL launcher can also run on Apple Silicon macOS with `brew install pkgconf sdl2 freetype`.

### Apple Silicon macOS

Install the Xcode Command Line Tools with `xcode-select --install`.

```sh
sh play.sh "/path/to/SWAT3"
```

### LLVM and the local CD key

On Windows and Linux, the default launch builds and loads the current LLVM candidate for the host. The checked-in [build recipe](recompiler/current-llvm.json) supplies function roots, indirect targets and entry hooks. The launcher recompiles the code from your local GOG executable and caches the result in `.llvm-runtime/`. A Mission N capture is unnecessary for this build. Use `--release` for the release targets or `--build-only` to prepare the runtime without launching. For local LLVM experiments, `--llvm-trace PATH` builds and saves a custom candidate from a trace.

On macOS with Metal, use `sh setup.sh /path/to/SWAT3 --llvm-only /path/to/mission-n.tsv` after initial setup to install a candidate. See the [trace instructions](recompiler/README.md) to record a capture with the existing macOS benchmark.

The game reads `swat3.key` from the installation or from the file named by `SWAT3_KEY_FILE`. If needed, enter your own key in the terminal for SDL or the key dialog for AppKit. After the game accepts it, the runtime saves it for later launches. On Unix the key file must have mode `0600`.

The game loads ZIP-backed resource archives into RAM on first open and reuses the compressed bytes across file handles. Set `SWAT3_RAM_ARCHIVES=0` to stream them from disk.

On macOS you can set `SWAT_METAL_CACHE=1` to persist Metal compute pipeline archives in `metal-textures/.pipeline-cache`. The archive is specific to the shader, GPU and tile size. Metal still loads the shader source. The option is off by default because warm runs on the test Mac showed no meaningful initialization speedup.

The SDL runtime uses SDL2 for game audio. Install SDL2 for the Metal runtime too (for example, `brew install sdl2`). For movies, install FFmpeg with `ffmpeg` and `ffprobe` available on your PATH (for example, `brew install ffmpeg`). Movies play in the game window. Press Esc or click to skip a movie.

On the supported GOG build the port exposes the 1280×720 and 1920×1080 display modes. Set `res=1280 720` or `res=1920 1080` in the installation’s `Swat.cfg` to select one at launch.

The mouse is captured for relative camera movement in 3D gameplay. Menus use the regular cursor, and switching away from the game releases it.

## Benchmarks

```sh
sh play.sh "/path/to/SWAT3" --benchmark > benchmark.log
python3 benchmark-summary.py benchmark.log
```

The benchmark skips movies and runs the Saint Dimitri Holy Trinity Church mission (Mission N) with the built-in release LLVM targets. The SDL launcher supports the same input sequence via `play.py GAME_DIR --benchmark`. Pass `--benchmark-llvm PATH` to measure a candidate built for the host. Keep its JSON report next to the library (`.dll` for Windows, `.so` for Linux, `.dylib` for macOS). Use the same renderer when comparing runs.

On macOS with Metal, use `SWAT_GUEST_TIMING=1` with `--benchmark` to print up to 800 hot Unicorn regions. The timer estimates time between guest basic blocks, so use a separate run for FPS comparisons. The candidate compiler accepts `regions:PATH` for direct entry points or `regions-local:PATH` for dependencies callable within the native library. Use `regions-closed:PATH` to promote an entry only if its reachable calls stay inside the generated library.

For static-recompilation experiments on the supported executable, the candidate compiler also accepts `recover-destructors`, `window-switches`, and `tail-thunks`. These recover MSVC destructor entries, enable the window procedure’s jump tables, and expose two checked virtual method thunks to native callers. The release target list keeps its verified set of Unicorn hooks.

On macOS, to run the reference baseline, use `sh play.sh "/path/to/SWAT3" baseline`.

## Repository layout

- `setup.sh` — creates `.venv`, installs dependencies, builds native `.dylib` libraries
- `play.sh` — macOS Metal launcher and Linux wrapper
- `play.cmd` — Windows launcher and Python bootstrap
- `play.py` — SDL launcher and native build for Windows and Linux
- `requirements.txt` — pinned Python dependencies (`capstone`, `pefile`, `unicorn`)
- `menu/` — runtime host (`run.py`, DirectDraw/D3D shims, AppKit/Metal display, `build.py`, `extra.py`)
- `metal-raster/` — GPU Metal rasterizer shader and `play_metal.py` wrapper
- `recompiler/` — static x86-to-LLVM-IR lifter sources
- `perf-register-batch/` — runtime profiling, Unicorn C API batching, and LLVM experiments
- `POMIARY.md` — benchmark results and notes
