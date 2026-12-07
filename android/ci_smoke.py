"""Emulator smoke test, run by .github/workflows/android.yml with the emulator already booted.

Installs the APK (over the last released one, if given as a second argument), gives it file access, puts test files in Download, scans, moves the suggested
files to the Trash and checks they really moved. Screenshots go into the job's annotations
(small base64 JPEGs), so they can be read without downloading artifacts.
"""
import base64, io, os, re, subprocess, sys, time, xml.etree.ElementTree as ET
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


LAST = {}


def shot(name):
    """Saves a screenshot (uploaded as an artifact) and notes what text is on screen."""
    png = adb("exec-out", "screencap", "-p")
    os.makedirs("shots", exist_ok=True)
    open(f"shots/{name}.png", "wb").write(png)
    LAST.update(name=name, png=png)
    seen = " | ".join(t for t, _ in nodes())
    print(f"::notice title=on screen at {name}::{seen[:3900]}", flush=True)


def report_last_shot():
    """The last screenshot as a small JPEG in a few annotations (each holds about 4 KB of text)."""
    if not LAST:
        return
    im = Image.open(io.BytesIO(LAST["png"])).convert("RGB")
    im.thumbnail((360, 800))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=45)
    data = base64.b64encode(buf.getvalue()).decode()
    parts = [data[i:i + 3900] for i in range(0, len(data), 3900)][:8]
    for n, part in enumerate(parts, 1):
        print(f"::warning title=screenshot {LAST['name']} {n}/{len(parts)}::{part}", flush=True)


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


def main(apk, old_apk=None):
    if old_apk:  # a real update: the last release first, then this build over it, keeping its data
        adb("install", old_apk)
        sh(f"appops set --uid {PKG} MANAGE_EXTERNAL_STORAGE allow")
        sh(f"am start -W -n {PKG}/.MainActivity")
        time.sleep(20)
        sh(f"am force-stop {PKG}")
    adb("install", "-r", apk)
    sh(f"appops set --uid {PKG} MANAGE_EXTERNAL_STORAGE allow")
    for _ in range(30):  # shared storage mounts a little after boot; writing to it before then fails
        if adb("shell", "mkdir -p /sdcard/Download && touch /sdcard/Download/.ready", check=False) == b"" and \
                "ready" in sh("ls -a /sdcard/Download"):
            break
        time.sleep(2)
    sh(f"rm -rf /sdcard/Download/* /sdcard/Download/.ready '{TRASH}'")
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
    wait_for("520.1 MB · 5 files", timeout=120)  # the folded controls' button; uiautomator can't read card names
    time.sleep(2)
    shot("2 scanned")
    seen = {t for t, _ in nodes()}
    for want in ("Zip and archive files 520", "Leftover installers", "Unfinished downloads", "Pictures", "2"):
        assert any(t.startswith(want) for t in seen), f"'{want}' missing from results: {sorted(seen)[:80]}"

    tap("Remove")                 # the bar (short labels on phones): the old installer and the unfinished download are pre-checked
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
        main(*sys.argv[1:3])
    except BaseException as e:
        print(f"::error title=smoke test failed::{str(e)[:3900]}", flush=True)
        raise
    finally:
        report_last_shot()
        log = adb("logcat", "-d", "-s", "python.stderr:*", "python.stdout:*", "AndroidRuntime:E", check=False)
        log = log.decode(errors="replace")
        print(log[-20000:])
        print(f"::warning title=python log::{log[-3900:] or 'empty'}", flush=True)
