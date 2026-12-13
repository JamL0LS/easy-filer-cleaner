"""Times a Whole PC scan the same way the app runs it, split into phases.
Usage: python bench_scan.py <folder with efc_app.py> [drive, default C:\\] [--fg] [--threads=N] [--walk=N]
--fg skips Windows background (low I/O priority) mode, to measure what it costs."""
import ctypes, os, sys, time
sys.path.insert(0, sys.argv[1])
import efc_app as app, easy_filer_cleaner as efc

drive = next((a for a in sys.argv[2:] if not a.startswith("--")), "C:\\")
T, N = {}, {}
def timed(name, fn):
    def w(*a, **k):
        N[name] = N.get(name, 0) + 1
        t = time.perf_counter()
        try: return fn(*a, **k)
        finally: T[name] = T.get(name, 0) + time.perf_counter() - t
    return w
for mod, fn in ((efc, "folder_size"), (efc, "workshop_titles"), (efc, "classify"), (app, "who_has"), (app, "in_use"), (app, "workshop_titles"), (app, "add_warnings"), (app, "scan_pc"), (app, "save")):
    if hasattr(mod, fn):
        setattr(mod, fn, timed(fn, getattr(mod, fn)))
if "--fg" in sys.argv:
    ctypes.windll.kernel32.SetThreadPriority = lambda *a: 1
for a in sys.argv:
    if a.startswith("--threads="):
        app.SNIFF_THREADS = int(a.split("=")[1])
    if a.startswith("--walk="):
        app.WALK_THREADS = int(a.split("=")[1])
app.save = lambda *a: None  # don't overwrite the user's last scan
app.state.update(status="scanning", folder=drive if os.name == "nt" else None, found=[], scanned=0)
t0 = time.perf_counter()
app.run_scan("pc", None, 180, 500)
total = time.perf_counter() - t0
s = app.state
print(f"status={s['status']} error={s['error']} files_checked={s['scanned']:,} results={len(s['items']):,}")
walk = T.get("scan_pc", 0) - T.get("folder_size", 0) - (T.get("workshop_titles", 0) if not hasattr(app, "in_use") else 0)
print(f"TOTAL            {total:8.2f} s")
print(f"  walk folders   {walk:8.2f} s")
for k in ("folder_size", "workshop_titles", "add_warnings", "in_use", "who_has", "classify"):
    print(f"  {k:<15}{T.get(k, 0):8.2f} s  ({N.get(k, 0)} calls)")
