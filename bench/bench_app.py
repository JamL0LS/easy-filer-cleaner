"""Times a Whole PC scan through the app's own web server, polling like the window does (every 0.5 s),
so the cost of sending live results to the window is counted too. Saves nothing to your real app data.
Usage: python bench_app.py <folder with efc_app.py> [drive, default C:\\]"""
import json, os, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
import efc_app as app

drive = sys.argv[2] if len(sys.argv) > 2 else "C:\\"
app.APPDIR = __import__("pathlib").Path(tempfile.mkdtemp())  # last scan and caches go to a throwaway folder
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
def call(path, body=None):
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                 {"X-Token": app.TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        data = r.read()
    return json.loads(data), len(data)
t0 = time.perf_counter()
call("/api/scan", {"mode": "pc", "drive": drive if os.name == "nt" else None})
seen = got = polls = 0
while True:
    s, n = call(f"/api/state?since={seen}")
    got += n; polls += 1
    if s["status"] != "scanning":
        break
    seen = s.get("foundTotal", seen)
    time.sleep(0.5)
print(f"status={s['status']} error={s.get('error')} files_checked={s['scanned']:,} results={len(s.get('items', [])):,}")
print(f"scan shown as done after {time.perf_counter() - t0:.2f} s; {polls} polls, {got / 1e6:.1f} MB sent to the window")
