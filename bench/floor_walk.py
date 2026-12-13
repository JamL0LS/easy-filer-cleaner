"""Fastest plain-Python listing of the same folders a C: scan reads (home + TEMP), no app logic.
Usage: python floor_walk.py"""
import os, time
from pathlib import Path
t = time.perf_counter(); n = d = 0
stack = [str(Path.home()), os.environ.get("TEMP", "/tmp")]
while stack:
    try:
        with os.scandir(stack.pop()) as it:
            d += 1
            for e in it:
                if e.is_dir(follow_symlinks=False): stack.append(e.path)
                else: n += 1
    except OSError: pass
print(f"plain scandir walk of home+TEMP (everything, no skips): {n:,} files in {d:,} folders, {time.perf_counter()-t:.2f} s")
