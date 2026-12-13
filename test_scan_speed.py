"""Run: python test_scan_speed.py  (checks the speed-ups give the same answers; temp folder only)"""
import os, tempfile, time
from pathlib import Path
import efc_app

# in_use halves the list: one open file among 1,000 takes ~20 Restart Manager calls, not 1,000
calls = []
efc_app.who_has = lambda *ps: calls.append(ps) or (["Java (PID 1)"] if "f500" in ps else [])
paths = [f"f{n}" for n in range(1000)]
assert efc_app.in_use(paths) == {"f500": ["Java (PID 1)"]}
assert len(calls) <= 2 * 11, len(calls)
calls.clear()
assert efc_app.in_use([]) == {} and not calls

# scan_pc keeps only the biggest MAX_RESULTS files, biggest first, same as sorting everything
with tempfile.TemporaryDirectory() as t:
    old = time.time() - 400 * 86400
    for n in range(50):
        p = Path(t) / f"sub{n % 5}" / f"f{n}.bin"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"x" * (n * 7 % 31))
        os.utime(p, (old, old))
    scan = lambda: efc_app.scan_pc(180, 1, lambda *a: None, roots=[Path(t)], include_all=True)  # no modpacks from this PC
    everything = scan()
    efc_app.MAX_RESULTS = 10
    top = scan()
    assert [i["size"] for i in top] == [i["size"] for i in everything][:10]
    assert len(everything) == 50
print("scan speed checks passed")
