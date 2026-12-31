"""Summarize the stationary, alternating CPU and Metal intervals."""
from pathlib import Path
import sys

samples = {}
raster = {}
switches = {}
completed = False
with Path(sys.argv[1]).open() as log:
    for line in log:
        if line.startswith("sample "):
            _, frame, draws, _, _, time = line.split()
            samples[int(frame)] = (int(draws), float(time))
        elif line.startswith("cpu_raster "):
            _, frame, elapsed = line.split()
            raster[int(frame)] = float(elapsed)
        elif line.startswith("profile raster_switch "):
            _, _, frame, mode = line.split()
            switches[int(frame)] = mode
        elif line.startswith("RESULT ") and line.split()[2:] == ["True", "stop", "0x0"]:
            completed = True

if not completed or sorted(switches) != [5,40,75,110,145]:
    raise SystemExit("Brak kompletnego biegu naprzemiennego")
for first, last in zip(sorted(switches), sorted(switches)[1:]):
    a, begin = samples[first]
    b, end = samples[last]
    frames = last-first
    print(f"{switches[first]} {first}–{last}  {frames/(end-begin):.2f} FPS  "
          f"{(raster[last]-raster[first])*1000/frames:.2f} ms raster/klatkę  "
          f"{(b-a)/frames:.0f} rysowań/klatkę")
