# SWAT3-recomp agent guide

Work in this checkout. Default play uses the current LLVM candidate. The SDL
launcher can rebuild it from the versioned recipe without a local capture.
Preserve the current 720p config and the existing game installation and key
configuration. Use the Metal launcher on macOS and the SDL launcher on
Windows x64 and Linux x64/arm64. Keep game binaries, key files, generated
libraries, and large traces outside version control.

## Major files

| Area | Files | Where to start |
| --- | --- | --- |
| Launch and setup | [play.sh](play.sh), [play.cmd](play.cmd), [play.py](play.py), [setup.sh](setup.sh), [benchmark-mission.sh](benchmark-mission.sh) | Select runtime, build dependencies and run the scripted Mission N workload. |
| Benchmark and profiling | [profile_pooled.py](metal-raster/profile_pooled.py), [profile_runtime.py](profile_runtime.py), [function_time.py](perf-register-batch/function_time.py), [POMIARY.md](POMIARY.md) | Start with the pooled profile for the current launcher. See POMIARY for measured runs and scenario differences. |
| Guest execution | [fallback_pooled.py](metal-raster/fallback_pooled.py), [mixed_bridge.c](perf-register-batch/llvm-fp/mixed_bridge.c), [run.py](menu/run.py) | Unicorn engine reuse, guest/host transitions, release hooks, experimental block hook and x87 handoff. |
| Trace collection | [execution_trace.c](recompiler/execution_trace.c), [execution_trace.py](recompiler/execution_trace.py) | Record unique EIPs and indirect call/jump edges. Start gameplay-only by default and reuse a completed capture for repeated builds. |
| Recursive recompilation | [trace_lift.py](recompiler/trace_lift.py), [lift.py](perf-register-batch/llvm-fp/lift.py), [x87.py](perf-register-batch/llvm-fp/x87.py), [flag_joins.py](perf-register-batch/llvm-fp/flag_joins.py) | Discover direct calls and switch targets, lower instructions and inspect the rejection histogram. |
| Native ABI | [cpu_state.h](recompiler/cpu_state.h), [flat_dispatch.c](recompiler/flat_dispatch.c) | Shared register/x87 layout and constant-time dispatch. Preserve legacy entry points and test both hits and misses. |
| Host services and rendering | [bridge.c](menu/bridge.c), [fast_win32.c](metal-raster/fast_win32.c), [dd.py](menu/dd.py), [d3d.py](menu/d3d.py), [screen.py](menu/screen.py), [Metal renderer](metal-textures/) | Trace host calls and frame presentation before deciding where to move work. |

## Run and verify

```sh
sh play.sh /path/to/SWAT3 --benchmark
sh play.sh /path/to/SWAT3 --benchmark-llvm /absolute/path/mission-n.dylib
```

On Windows and Linux use `play.py` with the same benchmark flags and a native `.dll` or `.so`. The candidate requires its adjacent JSON report. See the
[recompiler README](recompiler/README.md) for recording and building it.
`play.sh ... baseline` selects a separate reference runtime. For comparison
with 19.13 FPS use regular `--benchmark`.

Measure frames 5–150, or 145 frame intervals. Keep the scene, input script,
configuration, and renderer fixed. Run several paired trials when the
difference is small. Track median and p95 frame time, slow five-frame windows,
and comparable rendering output as well as mean FPS. Run tracing and detailed
profiling separately from FPS measurements. The `profile trace_candidate`
row gives entry count, native hits, skips and dispatch misses.

Use [.venv](setup.sh) to run the focused
[trace](recompiler/test_execution_trace.py),
[shared state](recompiler/test_trace_state.py),
[integer](perf-register-batch/llvm-fp/check_integer.py),
[x87](perf-register-batch/llvm-fp/check_x87.py) and
[mixed bridge](perf-register-batch/llvm-fp/check_mixed_bridge.py) checks when
changing those areas. Rebuild the native bridge before running its check.

## Performance handoff

The last regular Mission N benchmark reached 19.13 FPS. Candidate runs reached
18.57 and 16.03 FPS. The recorded graph covered 3,042 of 3,138 reachable
functions and 94.2% of observed text EIPs. Those are coverage figures. They
do not establish equivalence for unobserved inputs or measure time spent in
lifted code. Candidate entry points are limited to discovered closed graphs,
with release hooks retained at overlapping addresses. The experimental bridge
gates entry on an empty x87 stack and the default control word. It can return
ST(0) and resume in Unicorn on an unexpected dispatch target. LLVM x87 values
currently use binary64.

Prioritize CPU time saved per frame. Use a matched bridge control to measure
the cost of installing the block hook, then attribute Unicorn, native guest
execution, register/x87 handoff and host shim time. Keep changes generic and
trace-driven. Leave `recompiler/functions.json` and
`perf-register-batch/llvm-fp/release-targets.txt` alone for coverage work.
Prefer moving hot call subtrees across the boundary together, and require
repeatable gameplay correctness and frame-time improvements when replacing the
current candidate. Stable 60 FPS gives each frame about 16.7 ms.
