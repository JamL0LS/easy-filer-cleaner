"""Same listing as floor_walk.py, but N folders at a time. Usage: python floor_walk_threads.py [N]"""
import os, sys, time, threading, queue
from pathlib import Path
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
q, lock, tot = queue.Queue(), threading.Lock(), [0, 0]
for r in (str(Path.home()), os.environ.get("TEMP", "/tmp")): q.put(r)
def work():
    while True:
        d = q.get()
        if d is None: return
        n = 0
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False): q.put(e.path)
                    else: n += 1
        except OSError: pass
        with lock: tot[0] += n; tot[1] += 1
        q.task_done()
t = time.perf_counter()
ts = [threading.Thread(target=work, daemon=True) for _ in range(N)]
for x in ts: x.start()
q.join()
print(f"{N} threads: {tot[0]:,} files in {tot[1]:,} folders, {time.perf_counter()-t:.2f} s")
