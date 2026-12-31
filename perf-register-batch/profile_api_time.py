"""Measure runtime boundaries while running the existing mission benchmark."""
import os
import fallback_api_time
from pathlib import Path
import runpy
import sys
from time import perf_counter_ns


baseline = Path(sys.argv[1]).resolve()
os.chdir(baseline)
sys.path.insert(0, str(baseline))
sys.argv = [str(baseline / "run.py"), *sys.argv[2:]]

import screen
sys.modules["fallback"] = fallback_api_time

original_frame = screen.lib.frame
original_present = screen.present
metal_ns = 0


def metal_frame(*args):
    global metal_ns
    started = perf_counter_ns()
    try:
        return original_frame(*args)
    finally:
        if 5 <= screen.mission_frames < 150:
            metal_ns += perf_counter_ns() - started


def present(*args):
    original_present(*args)
    if screen.mission_frames == 150 and not present.reported:
        present.reported = True
        print("profile inline_metal_frame_ns", metal_ns)
        print("profile api_total", sum(fallback_api_time.api_ns.values()))
        for name, elapsed in fallback_api_time.api_ns.most_common(24):
            print("profile api", name, fallback_api_time.api_calls[name], elapsed)
        screen.events.append((18, 0, 0))


present.reported = False
screen.lib.frame = metal_frame
screen.present = present
screen.capture = lambda *_: None
runpy.run_path(sys.argv[0], run_name="__main__")
