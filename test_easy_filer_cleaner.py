"""Run: python test_easy_filer_cleaner.py  (uses a temp folder, never your real files)"""
import tempfile, zipfile
from pathlib import Path
import easy_filer_cleaner as efc

with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    (d / "report.pdf").write_bytes(b"%PDF-1.4 hello")
    (d / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0 jpeg")
    (d / "song.mp3").write_bytes(b"MZ\x90\x00 sneaky exe")          # mismatch
    (d / "notes.txt").write_text("hi")
    (d / "setup.exe").write_bytes(b"MZ\x90\x00")
    (d / "half.crdownload").write_bytes(b"xx")
    (d / "noext").write_bytes(b"???")
    with zipfile.ZipFile(d / "letter.docx", "w") as z:
        z.writestr("a", "b")
    (d / "keepme").mkdir()
    Sorted = d / "Sorted"

    got = {p.name: (cat, fmt, warn) for p, _, cat, fmt, warn in efc.plan_moves(d)}
    assert got["report.pdf"][:2] == ("Documents", "PDF")
    assert got["letter.docx"][2] is None, "docx is a zip, not a mismatch"
    assert "exe" in got["song.mp3"][2]
    assert got["setup.exe"][:2] == ("Installers", "EXE") and got["setup.exe"][2] is None
    assert got["half.crdownload"][0] == "Unfinished downloads"
    assert got["noext"][:2] == ("Other", "NO_EXTENSION")
    assert "keepme" not in got

    efc.main([str(d)])  # preview
    assert not Sorted.exists(), "preview must not move anything"

    (d / "Sorted/Documents/PDF").mkdir(parents=True)
    (d / "Sorted/Documents/PDF/report.pdf").write_text("older copy")
    efc.main([str(d), "--apply", "--yes"])
    assert (Sorted / "Documents/PDF/report (2).pdf").exists(), "never overwrite"
    assert (Sorted / "Images/JPG/photo.jpg").exists()
    assert not (d / "photo.jpg").exists()

    efc.main([str(d), "--undo"])
    assert (d / "photo.jpg").exists() and (d / "report.pdf").read_bytes().startswith(b"%PDF")
    assert (d / "Sorted/Documents/PDF/report.pdf").read_text() == "older copy"
    assert not (d / "Sorted/Images").exists()

print("all checks passed")

# app guard: only files from the last scan can be acted on
import efc_app
r = efc_app.act("recycle", ["C:/Windows/system32/notepad.exe"])
assert r["done"] == [] and r["failed"][0]["error"] == "not in scan results"
print("app checks passed")

# whole-PC rules: skip installed-program folders, never offer single files inside a modpack,
# and only preselect old files in Downloads, never documents/photos/videos/music for age alone
import os, time
with tempfile.TemporaryDirectory() as t:
    home = Path(t)
    os.environ.update(HOME=t, USERPROFILE=t, APPDATA=t + "/ad", TEMP=t + "/tmp")
    old = time.time() - 400 * 86400
    def mk(rel, data=b"x"):
        p = home / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); os.utime(p, (old, old)); return p
    mk("Downloads/old.txt"); mk("Downloads/old.zip", b"PK\x05\x06" + b"\0" * 18); mk("Pictures/old.jpg", b"\xff\xd8\xff")
    mk("Games/Tool/tool.exe", b"MZ"); mk("Games/Tool/data.bin")
    mk("curseforge/minecraft/Instances/Pack/mods/a.jar", b"PK\x03\x04" + b"0" * 2000)
    mk("ad/.minecraft/versions/1.21/x.jar", b"PK\x03\x04" + b"0" * 2000)
    mk("tmp/junk.dat"); mk("Downloads/fake.mp3", b"MZ\x90\x00")
    mk("Stuff/cache.tmp"); mk("Downloads/movie.part")
    items = {Path(i["path"]).name: i for i in efc_app.add_warnings(efc_app.scan_pc(180, 1, lambda *a: None, roots=[home]))}
    assert items["junk.dat"]["selected"] and "Temporary file" in items["junk.dat"]["reasons"]
    assert items["fake.mp3"]["warn"] and not items["old.txt"]["warn"]
    assert items["old.zip"]["selected"] and not items["old.txt"]["selected"] and not items["old.jpg"]["selected"]  # age never ticks your own documents
    assert "data.bin" not in items and "a.jar" not in items
    assert items["Pack"]["launcher"] == "CurseForge" and items["Pack"]["game"] == "Minecraft"
    assert ".minecraft" in items and "versions" not in items
    assert not items["cache.tmp"]["selected"] and items["movie.part"]["selected"]
    real_who = efc_app.who_has
    efc_app.who_has = lambda *ps: ["Java (PID 1)"] if any(p.endswith("old.txt") for p in ps) else []
    busy = efc_app.add_warnings([dict(items["old.txt"], selected=True, reasons=[])])[0]
    assert not busy["selected"] and busy["inUse"]
    efc_app.who_has = real_who
print("scan checks passed")

# Workshop titles: parse Steam's reply; offline gives {}
import io, json as _json, urllib.request
reply = {"response": {"publishedfiledetails": [{"publishedfileid": "1", "result": 1, "title": "Wiremod"}, {"publishedfileid": "2", "result": 9}]}}
real_open = urllib.request.urlopen
urllib.request.urlopen = lambda *a, **k: io.BytesIO(_json.dumps(reply).encode())
assert efc.workshop_titles(["1", "2"]) == {"1": "Wiremod"}
def offline(*a, **k): raise OSError("no network")
urllib.request.urlopen = offline
assert efc.workshop_titles(["1"]) == {}
urllib.request.urlopen = real_open
print("workshop checks passed")

# undo of sort and Recycle Bin, "never suggest", and remembering the last scan
with tempfile.TemporaryDirectory() as t:
    d = Path(t); efc_app.APPDIR = d / "appdata"; efc_app.TRASH = d / "_test_trash"
    (d / "a.exe").write_bytes(b"MZ"); (d / "b.msi").write_bytes(b"x")
    efc_app.settings["ignored"] = []
    efc_app.run_scan("downloads", d, 180, 500)
    assert {Path(i["path"]).name for i in efc_app.state["items"]} == {"a.exe", "b.msi"}
    a, b = str(d / "a.exe"), str(d / "b.msi")
    assert efc_app.act("sort", [a])["done"] == [a] and not (d / "a.exe").exists()
    assert len(efc_app.undo("sort", [a])["restored"]) == 1 and (d / "a.exe").exists()
    assert efc_app.act("recycle", [b])["done"] == [b] and not (d / "b.msi").exists()
    assert len(efc_app.undo("recycle", [b])["restored"]) == 1 and (d / "b.msi").exists()
    efc_app.settings["ignored"] = [b]
    efc_app.run_scan("downloads", d, 180, 500)
    assert [Path(i["path"]).name for i in efc_app.state["items"] if not i["isDir"]] == ["a.exe"]
    efc_app.state.update(status="idle", items=[], known={})
    efc_app.load_last_scan()
    assert efc_app.state["status"] == "done" and [i["name"] for i in efc_app.state["items"] if not i["isDir"]] == ["a.exe"]
    efc_app.settings["ignored"] = []
print("undo / ignore / last-scan checks passed")

# Recycle Bin size and emptying (test stand-in uses the local _test_trash folder)
trash = efc_app.TRASH
trash.mkdir(parents=True, exist_ok=True)
(trash / "x.bin").write_bytes(b"1234")
assert efc_app.bin_info() == {"size": 4, "count": 1}, efc_app.bin_info()
assert efc_app.empty_bin() is None and efc_app.bin_info() == {"size": 0, "count": 0}
print("recycle bin checks passed")

# Updates: version compare, and never download an installer from outside this app's releases
assert efc_app.ver("v1.0.10") > efc_app.ver("1.0.9") and not efc_app.ver("1.0.3") > efc_app.ver("v1.0.3")
real_check = efc_app.check_update
efc_app.check_update = lambda: {"newer": True, "msi": {"url": "https://evil.example/x.msi", "size": 1, "name": "x.msi"}}
efc_app.install_update()
assert efc_app.upd["status"] == "error" and "releases" in efc_app.upd["error"], efc_app.upd
efc_app.check_update = real_check
print("update checks passed")

# Previews: kinds, text peek, archive listing
import tempfile, zipfile
assert efc_app.preview_kind("pdf") == "pdf" and efc_app.preview_kind("py") == "text" and efc_app.preview_kind("7z") == "archive"
assert efc_app.preview_kind("mkv") == "video" and efc_app.preview_kind("docx") is None
with tempfile.TemporaryDirectory() as d:
    t = Path(d) / "big.txt"
    t.write_bytes(b"a" * (efc_app.PEEK_BYTES + 10))
    r = efc_app.peek_text(t)
    assert r["truncated"] and len(r["text"]) == efc_app.PEEK_BYTES
    z = Path(d) / "p.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("dir/", ""); zf.writestr("dir/a.txt", "hi")
    assert efc_app.archive_list(z) == {"count": 1, "entries": [["dir/a.txt", 2]]}
    (Path(d) / "bad.zip").write_bytes(b"not a zip")
    assert "error" in efc_app.archive_list(Path(d) / "bad.zip")
print("preview checks passed")

# Update command: a typo here would break every future update, so check it exactly
cmd = efc_app.update_command(r"C:\u\Setup.msi", "{ABC}", r"C:\L\Easy Filer Cleaner.exe", 42)
assert cmd == ('cmd /c powershell -NoProfile -Command "Wait-Process -Id 42 -ErrorAction SilentlyContinue"'
               ' & start "" /wait msiexec /i "C:\\u\\Setup.msi" /passive /lia "C:\\u\\Setup.msi.log"'
               ' & (if exist "C:\\L\\Easy Filer Cleaner.exe" start "" /wait msiexec /x {ABC} /passive)'
               ' & start "" "C:\\L\\Easy Filer Cleaner.exe"'), cmd
assert "msiexec /x" not in efc_app.update_command("d.msi", None, "u.exe", 1)

# Recycle Bin $I records, both formats
p = "C:\\Users\\A\\Downloads\\x.zip"
v2 = (2).to_bytes(8, "little") + b"\0" * 16 + (len(p) + 1).to_bytes(4, "little") + (p + "\0").encode("utf-16-le")
v1 = (1).to_bytes(8, "little") + b"\0" * 16 + p.encode("utf-16-le").ljust(520, b"\0")
assert efc_app.bin_record_path(v2) == p and efc_app.bin_record_path(v1) == p

# Steam libraries on other drives come from libraryfolders.vdf
with tempfile.TemporaryDirectory() as d:
    steam = Path(d) / "Steam"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps/libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "0" {{ "path" "{steam}" }} "1" {{ "path" "D:\\\\SteamLibrary" }} }}')
    assert efc.steam_libraries(steam) == [steam, Path("D:\\SteamLibrary")], efc.steam_libraries(steam)
    assert efc.steam_libraries(Path(d) / "none") == [Path(d) / "none"]
print("audit fix checks passed")

# Whole PC, one drive: the system drive keeps the safe spots, another drive is scanned whole
os.environ["SystemDrive"] = "C:"
efc_app.drives = lambda: ["C:\\", "D:\\"]
assert efc_app.scan_roots("D:\\") == [Path("D:\\")]
assert efc_app.scan_roots("C:\\") == [Path.home(), Path(os.environ.get("TEMP", "/tmp"))]
assert efc_app.scan_roots() == [Path.home(), Path(os.environ.get("TEMP", "/tmp")), Path("D:\\")]
print("drive pick checks passed")

# Downloads lists folders (unzipped downloads), and Move to… moves files and folders anywhere, undoably
with tempfile.TemporaryDirectory() as d:
    dl, dest = Path(d) / "dl", Path(d) / "elsewhere"
    (dl / "Pack" / "sub").mkdir(parents=True); dest.mkdir()
    (dl / "Pack" / "sub" / "a.bin").write_bytes(b"x" * 100)
    (dl / "Pack.zip").write_bytes(b"PK")
    (dl / efc.SORTED_DIR).mkdir()
    got = {i["name"]: i for i in efc_app.scan_downloads(dl, 180, 10**9, lambda n, i: None)}
    assert set(got) == {"Pack", "Pack.zip"}, got
    f = got["Pack"]
    assert f["isDir"] and f["size"] == 100 and not f["selected"] and f["category"] == "Folders" and f["preview"] == "folder"
    assert f["reasons"][0] == "Unzipped from Pack.zip, which is also here", f["reasons"]
    efc_app.state["known"] = {i["path"]: i for i in got.values()}; efc_app.state["items"] = list(got.values())
    assert efc_app.act("move", [f["path"]], str(dl / "Pack" / "sub"))["failed"]  # not into itself
    assert efc_app.act("move", [f["path"]], "relative/path")["failed"]
    r = efc_app.act("move", [f["path"], str(dl / "Pack.zip")], str(dest))
    assert len(r["done"]) == 2 and (dest / "Pack" / "sub" / "a.bin").exists() and (dest / "Pack.zip").exists(), r
    assert len(efc_app.undo("move", r["done"])["restored"]) == 2 and (dl / "Pack" / "sub" / "a.bin").exists()
print("folder and move checks passed")

# See inside a folder before deleting it
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "sub").mkdir(); (Path(d) / "sub" / "big.bin").write_bytes(b"x" * 50); (Path(d) / "a.txt").write_text("hi")
    assert efc_app.folder_list(d) == {"count": 2, "entries": [[os.path.join("sub", "big.bin"), 50], ["a.txt", 2]]}
print("folder peek checks passed")

# Folders in a scan saved by an older version can still be opened
with tempfile.TemporaryDirectory() as d:
    efc_app.APPDIR = Path(d)
    efc_app.save("last_scan.json", {"items": [{"path": d, "isDir": True, "preview": None}], "mode": "downloads", "at": 1})
    efc_app.load_last_scan()
    assert efc_app.state["items"][0]["preview"] == "folder"
print("old saved scan checks passed")

# a .jar says whether it's a Minecraft mod or a plain Java program
import zipfile
with tempfile.TemporaryDirectory() as t:
    mod, prog = Path(t, "mod.jar"), Path(t, "tool.jar")
    with zipfile.ZipFile(mod, "w") as z: z.writestr("fabric.mod.json", "{}")
    with zipfile.ZipFile(prog, "w") as z: z.writestr("META-INF/MANIFEST.MF", "Main-Class: X")
    Path(t, "bad.jar").write_bytes(b"nope")
    assert efc_app.is_mc_mod(str(mod)) is True and efc_app.is_mc_mod(str(prog)) is False
    assert efc_app.is_mc_mod(str(Path(t, "bad.jar"))) is None
print("jar checks passed")
