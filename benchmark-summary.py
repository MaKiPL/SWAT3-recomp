"""Summarize private mission logs without printing game diagnostics."""
import argparse
from pathlib import Path


def summarize(path):
    samples = {}
    raster = {}
    totals = None
    inline_present_ns = None
    rolling_five = None
    clean_exit = False
    with path.open() as log:
        for line in log:
            if line.startswith("sample "):
                _, frame, draws, _, _, seconds = line.split()
                samples[int(frame)] = (int(draws), float(seconds))
            elif line.startswith("cpu_raster "):
                _, frame, seconds = line.split()
                raster[int(frame)] = float(seconds)
            elif line.startswith("profile emu_calls "):
                _, _, calls, _, emu_ns, _, metal_ns = line.split()
                totals = int(calls), int(emu_ns), int(metal_ns)
            elif line.startswith(("profile inline_metal_frame_ns ", "profile inline_sdl_frame_ns ")):
                inline_present_ns = int(line.split()[-1])
            elif line.startswith("profile slow_rolling_five "):
                _, _, end_frame, duration_ns = line.split()
                rolling_five = int(end_frame), int(duration_ns)
            elif line.startswith("RESULT ") and line.split()[2:] == ["True", "stop", "0x0"]:
                clean_exit = True
    expected = range(5, 151, 5)
    if not clean_exit or (totals is None and inline_present_ns is None) or any(i not in samples or i not in raster for i in expected):
        raise ValueError(f"{path.name}: incomplete mission benchmark")

    first, last = 5, 150
    frames = last - first
    initial_draws, start = samples[first]
    final_draws, end = samples[last]
    wall = end - start
    rates = [5 / (samples[i + 5][1] - samples[i][1]) for i in range(first, last, 5)]
    raster_ms = (raster[last] - raster[first]) * 1000 / frames
    print(
        f"{path.name}: {frames / wall:.2f} FPS, minimum {min(rates):.2f} FPS / 5 frames, "
        f"{(final_draws - initial_draws) / frames:.0f} draws/frame"
    )
    if rolling_five:
        end_frame, duration_ns = rolling_five
        print(f"  minimum rolling average: {5e9 / duration_ns:.2f} FPS, frames {end_frame-4}-{end_frame}")
    if totals is None:
        print(
            f"  ms/frame: total {wall * 1000 / frames:.2f}, rasterization {raster_ms:.2f}, "
            f"presentation {inline_present_ns / 1e6 / frames:.2f}"
        )
        return
    calls, emu_ns, metal_ns = totals
    emu_ms = emu_ns / 1e6 / frames
    metal_ms = metal_ns / 1e6 / frames
    print(
        f"  ms/frame: total {wall * 1000 / frames:.2f}, emu_start {emu_ms:.2f} "
        f"(w tym rasterization {raster_ms:.2f}), presentation {metal_ms:.2f}"
    )
    print(f"  emu_start calls per frame: {calls / frames:.0f}")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("logs", nargs="+", type=Path)
for path in parser.parse_args().logs:
    summarize(path)
