"""Emulator smoke test, run by .github/workflows/android.yml with the emulator already booted.

Installs the APK, gives it file access, puts test files in Download, scans, moves the suggested
files to the Trash and checks they really moved. Screenshots go into the job's annotations
(small base64 JPEGs), so they can be read without downloading artifacts.
"""
import base64, io, re, subprocess, sys, time, xml.etree.ElementTree as ET
from PIL import Image

PKG = "com.jamlols.easyfilercleaner"
TRASH = "/sdcard/.EasyFilerCleaner Trash"


def adb(*args, check=True):
    r = subprocess.run(["adb", *args], capture_output=True)
    if check and r.returncode:
        raise SystemExit(f"adb {' '.join(args)} failed: {r.stderr.decode(errors='replace')}")
    return r.stdout


def sh(cmd):
    return adb("shell", cmd).decode(errors="replace")


def shot(name):
    im = Image.open(io.BytesIO(adb("exec-out", "screencap", "-p"))).convert("RGB")
    im.thumbnail((400, 900))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=60)
    print(f"::notice title=screenshot {name}::{base64.b64encode(buf.getvalue()).decode()}", flush=True)


def nodes():
    """(text, center) of every on-screen element, from uiautomator (it sees inside the WebView)."""
    for _ in range(3):
        out = sh("uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; cat /sdcard/ui.xml")
        if out.startswith("<?xml"):
            break
        time.sleep(1)
    else:
        return []
    found = []
    for n in ET.fromstring(out[out.index("<hierarchy"):]).iter("node"):
        text = (n.get("text") or n.get("content-desc") or "").strip()
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds", "[0,0][0,0]")))
        if text and x2 > x1:
            found.append((text, ((x1 + x2) // 2, (y1 + y2) // 2)))
    return found


def wait_for(text, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        hits = [c for t, c in nodes() if t == text or t.startswith(text)]
        if hits:
            return hits
        time.sleep(2)
    shot(f"timeout waiting for {text}")
    raise SystemExit(f"'{text}' never showed up. Seen: {[t for t, _ in nodes()][:60]}")


def tap(text, last=False, timeout=90):
    hits = wait_for(text, timeout)
    x, y = hits[-1 if last else 0]
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.5)


def main(apk):
    adb("install", "-r", apk)
    sh(f"appops set --uid {PKG} MANAGE_EXTERNAL_STORAGE allow")
    sh(f"rm -rf /sdcard/Download/* '{TRASH}'; mkdir -p /sdcard/Download")
    sh("dd if=/dev/zero of=/sdcard/Download/big-modpack.zip bs=1048576 count=520 2>/dev/null")
    sh("echo 'PK' > /sdcard/Download/old-game-setup.apk; touch -t 202301010000 /sdcard/Download/old-game-setup.apk")
    sh("echo hello > /sdcard/Download/notes.txt")
    sh("echo partial > /sdcard/Download/video.mp4.part; touch -t 202401010000 /sdcard/Download/video.mp4.part")
    adb("push", "icon_preview.png", "/sdcard/Download/photo.png")

    sh(f"am start -W -n {PKG}/.MainActivity")
    wait_for("Scan", timeout=120)  # first start unpacks Python
    shot("1 started")
    if any(t == "Skip" for t, _ in nodes()):
        tap("Skip")
    tap("Scan")
    wait_for("big-modpack.zip", timeout=120)
    time.sleep(2)
    shot("2 scanned")
    seen = {t for t, _ in nodes()}
    for name in ("big-modpack.zip", "old-game-setup.apk", "notes.txt", "photo.png"):
        assert any(name in t for t in seen), f"{name} missing from results: {sorted(seen)[:80]}"

    tap("Move to Trash")          # the bar: the old installer and the unfinished download are pre-checked
    shot("3 confirm")
    tap("Move to Trash", last=True)  # the confirm dialog's button sits on top
    time.sleep(3)
    shot("4 after delete")
    trash = sh(f"ls '{TRASH}'")
    print("Trash now holds:", trash)
    assert "old-game-setup.apk" in trash, "the old installer didn't reach the Trash"
    assert "old-game-setup.apk" not in sh("ls /sdcard/Download"), "the old installer is still in Download"
    assert "notes.txt" in sh("ls /sdcard/Download"), "a file that wasn't picked was moved"
    print("Android smoke test passed")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    finally:
        log = adb("logcat", "-d", "-s", "python.stderr:*", "python.stdout:*", "AndroidRuntime:E", check=False)
        print(log.decode(errors="replace")[-20000:])
