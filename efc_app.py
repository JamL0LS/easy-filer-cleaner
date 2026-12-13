"""Easy Filer Cleaner app: run `python efc_app.py`. Opens in your browser.

Everything runs on your PC; the page talks only to this program on 127.0.0.1.
Deleting sends files to the Recycle Bin, so you can restore them.
"""
import ctypes, heapq, json, mimetypes, os, re, secrets, shutil, string, subprocess, sys, threading, time, urllib.error, urllib.request, webbrowser, zipfile
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, TimeoutError as FutureTimeout, wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import easy_filer_cleaner as efc

VERSION = "1.0.18"  # raise with each release, same as the MSI's Version
UPDATE_REPO = "JamL0LS/easy-filer-cleaner"  # GitHub repo whose latest release holds the .msi
HERE = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(24)
IS_WIN = os.name == "nt"
IS_ANDROID = hasattr(sys, "getandroidapilevel")
ANDROID = None  # set by android/…/android_main.py to the app's Kotlin bridge: open files, pick folders, install updates
INSTALLER_EXT = ".apk" if IS_ANDROID else ".msi"  # which release file is this platform's installer
# What the app window (Edge WebView2) can show. Anything else gets "Open in its app".
PREVIEW_IMG = {"jpg", "jpeg", "jfif", "pjpeg", "png", "apng", "gif", "webp", "bmp", "svg", "ico", "cur", "avif"}
PREVIEW_VID = {"mp4", "webm", "m4v", "mov", "mkv", "ogv"}  # mov/mkv play when they hold H.264/VP9; else the viewer says so
# Phone photo formats the WebView can't draw: on Android the app's Kotlin side turns them into JPEGs (send_file).
PREVIEW_CONVERT = {"dng", "heic", "heif", "cr2", "nef", "arw", "raf", "orf", "rw2"} if IS_ANDROID else set()
PREVIEW_VID_EXTRA = {"3gp"} if IS_ANDROID else set()
PREVIEW_AUD = {"mp3", "wav", "ogg", "oga", "m4a", "aac", "flac", "opus", "weba"}
PREVIEW_TXT = {"txt", "log", "md", "csv", "tsv", "json", "xml", "yaml", "yml", "toml", "ini", "cfg", "conf", "properties",
               "py", "js", "ts", "jsx", "tsx", "html", "htm", "css", "bat", "cmd", "ps1", "sh", "c", "h", "cpp", "hpp",
               "cs", "java", "kt", "go", "rs", "lua", "rb", "php", "sql", "srt", "vtt", "nfo", "reg", "gitignore"}
PREVIEW_ARC = {"zip", "jar", "mrpack", "7z", "rar", "tar", "tgz", "gz", "xz", "bz2", "cab", "iso"}
ZIP_LIKE = {"zip", "jar", "mrpack"}
PEEK_BYTES = 64 * 1024
SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin",
             "system volume information", "appdata", "node_modules", ".git", "steamapps",
             "recovery", "$windows.~bt", "$windows.~ws", "onedrivetemp"} | ({"android"} if IS_ANDROID else set())  # Android/data is other apps' private storage
DAY = 86400
MAX_RESULTS = 5000
# Threads help on Windows, where opening and listing wait on the disk and the virus scanner.
# On Linux/Android those calls are quick and threads only add waiting for each other.
SNIFF_THREADS = 16
WALK_THREADS = 8
CHUNK = 2 * 1024 * 1024
# Off Windows deleted files go here instead of a Recycle Bin. Android sets it on the same storage, so moving is instant.
TRASH = Path(os.environ.get("EFC_TRASH") or HERE / "_test_trash")

state = {"status": "idle", "scanned": 0, "items": [], "known": {}, "mode": None, "error": None,
         "found": [], "cancel": False, "removed": {}, "scannedAt": None, "folder": None, "opts": (180, 500)}
lock = threading.Lock()
upd = {"status": "idle", "got": 0, "total": 0, "error": None}
APPDIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "EasyFilerCleaner"
DEFAULTS = {"tourDone": False, "theme": "dark", "reduceMotion": False, "reminder": False, "ignored": []}
TASK = "Easy Filer Cleaner weekly reminder"


def load(name, default):
    try:
        return json.loads((APPDIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(name, obj):
    APPDIR.mkdir(parents=True, exist_ok=True)
    tmp = APPDIR / (name + ".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    os.replace(tmp, APPDIR / name)  # write-then-rename, so a crash never leaves half a file


settings = {**DEFAULTS, **load("settings.json", {})}


class Cancelled(Exception):
    pass


# ---------- scanning ----------

def user_folders():
    h = Path.home()
    return [h / n for n in ("Downloads", "Download", "Desktop", "Documents", "Videos", "Pictures", "Music", "Movies", "DCIM")]


def item_for(path, st, reasons, select, is_dir=False, size=None, cat="Modpacks & launchers"):
    """One result row. The contents check runs later, only on rows that get shown (add_warnings)."""
    p = Path(path)
    ext = p.suffix.lower().lstrip(".")
    cat, fmt = (cat, "FOLDER") if is_dir else (efc.category(ext), ext.upper() or "NO_EXTENSION")
    return {
        "path": str(p), "name": p.name, "parent": str(p.parent), "parentName": p.parent.name,
        "size": st.st_size if size is None else size, "category": cat, "format": fmt,
        "modified": st.st_mtime, "opened": st.st_atime, "created": st.st_ctime,
        "reasons": reasons, "selected": select, "warn": False, "isDir": is_dir,
        "preview": "folder" if is_dir else preview_kind(ext),
    }


def preview_kind(ext):
    for kind, exts in (("img", PREVIEW_IMG | PREVIEW_CONVERT), ("video", PREVIEW_VID | PREVIEW_VID_EXTRA), ("audio", PREVIEW_AUD), ("pdf", {"pdf"}),
                       ("text", PREVIEW_TXT), ("archive", PREVIEW_ARC)):
        if ext in exts:
            return kind
    return None


def peek_text(path):
    """The start of a text file, for the viewer."""
    with open(path, "rb") as f:
        data = f.read(PEEK_BYTES + 1)
    return {"text": data[:PEEK_BYTES].decode("utf-8", "replace"), "truncated": len(data) > PEEK_BYTES}


def archive_list(path, limit=500):
    """Names inside an archive without extracting it: zipfile for zips, Windows' own tar.exe for 7z/rar/iso."""
    ext = Path(path).suffix.lower().lstrip(".")
    try:
        if ext in ZIP_LIKE:
            with zipfile.ZipFile(path) as z:
                files = [i for i in z.infolist() if not i.is_dir()]
                return {"count": len(files), "entries": [[i.filename, i.file_size] for i in files[:limit]]}
        tar = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
        r = subprocess.run([str(tar) if tar.exists() else "tar", "-tf", path], capture_output=True, timeout=30,
                           creationflags=0x08000000 if IS_WIN else 0)
        if r.returncode:
            raise ValueError("tar couldn't read it")
        names = [n for n in r.stdout.decode("utf-8", "replace").splitlines() if n and not n.endswith("/")]
        return {"count": len(names), "entries": [[n, None] for n in names[:limit]]}
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired, RuntimeError):
        return {"error": "Couldn't look inside this archive. It may be damaged, password-protected or a type Windows can't read."}


def folder_list(path, limit=500):
    """What's in a folder (all subfolders), biggest first, like the archive list."""
    files = []
    for root, _, names in os.walk(path):
        for n in names:
            try:
                files.append([os.path.relpath(os.path.join(root, n), path), os.path.getsize(os.path.join(root, n))])
            except OSError:
                pass
    files.sort(key=lambda f: -f[1])
    return {"count": len(files), "entries": files[:limit]}


def open_file(path, kind):
    """Open with the program Windows uses for this file type. Text goes to Notepad: the default
    "program" for .bat/.cmd/.js/.reg runs the file instead of showing it."""
    if IS_WIN:
        subprocess.Popen(["notepad.exe", path]) if kind == "text" else os.startfile(path)
    elif ANDROID:
        ANDROID.openFile(path)


def add_warnings(items):
    """Checks that only run on shown rows: files a program has open are never pre-checked,
    and the first bytes are read to catch names that lie (e.g. a program named .mp3)."""
    picked = [i for i in items if i["selected"]]
    busy = in_use([i["path"] for i in picked])
    for i in picked:
        if i["path"] in busy:
            i.update(selected=False, inUse=True)
            i["reasons"].append(f"In use by {', '.join(busy[i['path']])}, so it's not checked")
    files = [i for i in items if not i["isDir"]]
    # Opening thousands of files is waiting on the disk and the virus scanner, not Python: do many at once.
    with workers(SNIFF_THREADS) as pool:
        for i, (_, _, warn) in zip(files, pool.map(lambda i: efc.classify(Path(i["path"])), files)):
            if warn:
                i["warn"] = True
                i["reasons"].append("Contents don't match the name: " + warn)
    return items


class Inline:
    """Stands in for a thread pool where threads don't pay off: runs each job right away."""
    def submit(self, fn, *a):
        f = Future()
        f.set_result(fn(*a))
        return f
    map = staticmethod(map)
    shutdown = __enter__ = __exit__ = lambda self, *a, **k: self


def workers(n):
    return ThreadPoolExecutor(n) if IS_WIN and n > 1 else Inline()


def in_use(paths):
    """{path: programs} for the files a program has open. Asks about half the list at a time, so a few
    open files among thousands take a few dozen Restart Manager calls instead of one per file."""
    holders = who_has(*paths) if paths else []
    if not holders:
        return {}
    if len(paths) == 1:
        return {paths[0]: holders}
    half = len(paths) // 2
    return in_use(paths[:half]) | in_use(paths[half:])


def reasons_for(name, st, now, age_days, min_bytes, in_temp=False, loose_spot=False, in_downloads=False):
    """(reasons, preselect). Preselect only what is very likely safe to remove."""
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    r, pre = [], False
    idle = (now - st.st_mtime) / DAY
    # .tmp/.part files elsewhere usually belong to a program (Steam, Discord...): flag, don't pre-check.
    if ext in efc.JUNK_EXT:
        r.append("Unfinished download" if in_downloads else "Temporary file left by a program")
        pre = in_downloads and idle >= 1
    if in_temp and idle >= 7:
        r.append("Temporary file"); pre = True
    if loose_spot and efc.EXT_TO_CAT.get(ext) == "Installers" and ext in {"exe", "msi", "apk"}:
        r.append("Installer, probably already installed"); pre = True
    # idle uses the modified date, not "last opened": Windows often doesn't track opens,
    # and reading a file to check its contents would reset that date anyway.
    if idle >= age_days:
        r.append(f"Not changed in {int(idle)} days")
        pre = pre or in_downloads  # old photos in Pictures etc. are never preselected
    if st.st_size >= min_bytes:
        r.append(f"Big file ({efc.human(st.st_size)})")
    return r, pre


def scan_downloads(folder, age_days, min_bytes, progress):
    now, out = time.time(), []
    with os.scandir(folder) as it:  # on Windows each entry carries its size and dates: no extra lookup per file
        entries = sorted(it, key=lambda e: e.name)
    names = {e.name.lower() for e in entries}
    for e in entries:
        p = Path(e.path)
        try:
            if e.is_dir() and not e.is_symlink():
                if e.name == efc.SORTED_DIR or e.name.startswith("."):
                    continue
                out.append(folder_item(p, e.stat(), names, now, age_days, min_bytes))
            elif e.is_file() and e.name != efc.LOG_NAME and e.name.lower() != "desktop.ini":
                st = e.stat()
                r, pre = reasons_for(p.name, st, now, age_days, min_bytes, loose_spot=True, in_downloads=True)
                out.append(item_for(p, st, r, pre))
            else:
                continue
        except OSError:
            continue
        progress(1, out[-1])
    return out


def folder_item(p, st, names, now, age_days, min_bytes):
    """A folder in Downloads, often an unzipped download. Never pre-checked: it may be the only copy."""
    size = efc.folder_size(p)
    twin = next((f"{p.name}.{x}" for x in ARCHIVE_EXTS if f"{p.name}.{x}".lower() in names), None)
    r = [f"Unzipped from {twin}, which is also here" if twin else "Folder"]
    idle = (now - st.st_mtime) / DAY
    if idle >= age_days:
        r.append(f"Not changed in {int(idle)} days")
    if size >= min_bytes:
        r.append(f"Big folder ({efc.human(size)})")
    return item_for(p, st, r, False, is_dir=True, size=size, cat="Folders")


ARCHIVE_EXTS = ("zip", "rar", "7z", "tar", "gz", "tgz")


def drives():
    """Drive letters that exist, like ["C:\\", "D:\\"]. On Android: SD cards and USB sticks, like ["/storage/1A2B-3C4D"]."""
    if IS_ANDROID:
        try:
            return sorted(e.path for e in os.scandir("/storage") if e.name not in ("emulated", "self") and os.access(e.path, os.R_OK))
        except OSError:
            return []
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")] if IS_WIN else []


def scan_roots(drive=None):
    """Where a Whole PC scan looks; drive ("D:\\") limits it to one drive."""
    sysdrive = os.environ.get("SystemDrive", "C:").upper()
    if drive and drive[:2].upper() != sysdrive:
        return [Path(drive)]
    roots = [Path.home(), Path(os.environ.get("TEMP", "/tmp"))]  # on the system drive only these are safe to scan
    if not drive:
        roots += [Path(d) for d in drives() if d[:2] != sysdrive]
    return roots


def listing(d):
    """A folder's entries without links, or None if it can't be read. Runs on the walk's helper threads."""
    try:
        with os.scandir(d) as it:  # on Windows each entry already carries its size and dates: no second lookup per file
            return [e for e in it if not e.is_symlink()]
    except OSError:
        return None


def scan_pc(age_days, min_bytes, progress, roots=None, include_all=False, drive=None):
    now = time.time()
    real = lambda p: str(Path(p).resolve())
    temp, downloads = real(os.environ.get("TEMP", "/tmp")), real(efc.default_downloads())
    loose_spots = {real(p) for p in user_folders()}
    packs = [] if include_all else list(efc.modpack_folders())  # a dropped folder: just that folder
    if drive:
        packs = [x for x in packs if str(x[-1])[:2].upper() == drive[:2].upper()]
    pack_dirs = {real(p) for *_, p in packs}  # listed whole below; their single files must not be offered
    # Steam's website answers while we walk; titles seen before come from disk.
    titles_job = ThreadPoolExecutor(1).submit(workshop_titles, [d.name for launcher, _, d in packs if launcher == "Steam Workshop"])
    # Listing a folder is mostly waiting on Windows, so several folders are listed at once.
    # Paths stay resolved because we never follow links.
    pool = workers(WALK_THREADS)
    sizes = {d: pool.submit(efc.folder_size, d) for *_, d in packs}
    jobs, seen, top, seq = {}, set(), [], 0  # top: min-heap of (size, -order, ...) holding the biggest files

    def visit(d, in_temp):
        if d not in seen and d not in pack_dirs:
            seen.add(d)
            jobs[pool.submit(listing, d)] = (d, in_temp)

    for r in roots or scan_roots(drive):
        visit(real(r), real(r).startswith(temp))
    while jobs and not state["cancel"]:
        for job in wait(jobs, return_when=FIRST_COMPLETED)[0]:
            d, in_temp = jobs.pop(job)
            entries = job.result()
            if entries is None:
                continue
            loose = d in loose_spots
            files = [e for e in entries if not e.is_dir()]
            # A folder holding .exe/.dll files is an installed program: its files are in use, skip it.
            if not in_temp and not loose and any(e.name.lower().endswith((".exe", ".dll")) for e in files):
                continue
            for e in entries:
                sub_temp = in_temp or e.path == temp
                if e.is_dir() and (sub_temp or (e.name.lower() not in SKIP_DIRS and not e.name.startswith("."))):
                    visit(e.path, sub_temp)
            progress(len(files), None)
            in_dl = d == downloads
            for e in files:
                if e.name.lower() == "desktop.ini":
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                # Only the biggest MAX_RESULTS files are kept, so a smaller one is dropped before any work on it.
                if len(top) >= MAX_RESULTS and st.st_size <= top[0][0]:
                    continue
                r, pre = reasons_for(e.name, st, now, age_days, min_bytes, in_temp, loose, in_dl)
                if r or include_all:
                    seq += 1
                    (heapq.heappush if len(top) < MAX_RESULTS else heapq.heapreplace)(top, (st.st_size, -seq, e.path, st, r, pre))
                    progress(0, item_for(e.path, st, r, pre))
    if state["cancel"]:
        pool.shutdown(wait=False, cancel_futures=True)
    out = [item_for(path, st, r, pre) for _, _, path, st, r, pre in sorted(top, key=lambda t: (-t[0], -t[1]))]
    try:
        titles = {} if state["cancel"] else titles_job.result(timeout=1)
    except FutureTimeout:  # Steam is slow: the names show next scan, once its answer is saved
        titles = {}
    for launcher, game, d in packs:
        if state["cancel"]:
            break
        size = sizes[d].result()
        if size >= min_bytes // 4:
            st = d.stat()
            idle = int((now - st.st_mtime) / DAY)
            it = item_for(d, st, [f"{game} modpack from {launcher}", f"Last changed {idle} days ago"],
                          False, is_dir=True, size=size)
            it.update(launcher=launcher, game=game)
            if launcher == "Steam Workshop":
                it["name"] = titles.get(d.name, f"Workshop item {d.name}")
                it["reasons"][0] = f"{game} addon from Steam Workshop (item {d.name})"
            progress(0, it)
            out.append(it)
    pool.shutdown(wait=False)
    out.sort(key=lambda i: -i["size"])
    return out[:MAX_RESULTS]


def workshop_titles(ids):
    """{item id: title}, asking Steam only about items not looked up before."""
    known = load("workshop_titles.json", {})
    new = [i for i in ids if i not in known]
    if new:
        got = efc.workshop_titles(new)
        if got:
            known.update(got)
            save("workshop_titles.json", known)
    return {i: known[i] for i in ids if i in known}


def run_scan(mode, folder, age_days, min_mb):
    ignored = set(settings["ignored"])

    def progress(n, item):
        state["scanned"] += n
        if item and item["path"] not in ignored:
            state["found"].append(item)  # shown live while the scan runs
    if IS_WIN:  # background mode: low CPU and disk priority, so games don't stutter while it scans
        ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), 0x10000)
    try:
        min_bytes = min_mb * 1024 * 1024
        if mode == "downloads":
            items = scan_downloads(folder, age_days, min_bytes, progress)
        elif mode == "folder":
            items = scan_pc(age_days, min_bytes, progress, roots=[folder], include_all=True)
        else:
            items = scan_pc(age_days, min_bytes, progress, drive=state["folder"])
        items = add_warnings([i for i in items if i["path"] not in ignored])
        finish(items, mode, time.time(), state["folder"])  # the dropped folder or the one drive, else None
        save("last_scan.json", {"items": items, "mode": mode, "at": state["scannedAt"], "folder": state["folder"]})
    except Exception as e:  # show the error in the UI instead of dying silently
        with lock:
            state.update(status="error", error=str(e))


def finish(items, mode, at, folder):
    with lock:
        state.update(status="done", items=items, known={i["path"]: i for i in items}, mode=mode,
                     scannedAt=at, folder=folder, found=[], cancel=False)


def start_scan(mode, age_days=None, min_mb=None, folder=None):
    age_days, min_mb = (age_days or state["opts"][0]), (min_mb or state["opts"][1])
    with lock:
        if state["status"] == "scanning":
            return False
        state.update(status="scanning", scanned=0, items=[], known={}, mode=mode, error=None,
                     found=[], cancel=False, opts=(age_days, min_mb), folder=str(folder) if folder else None)
    threading.Thread(target=run_scan, daemon=True, args=(
        mode, Path(folder) if folder else efc.default_downloads(), age_days, min_mb)).start()
    return True


def load_last_scan():
    """Open on the previous results; drop files that are gone since."""
    last = load("last_scan.json", None)
    if last and last.get("items") is not None:
        items = [i for i in last["items"] if os.path.exists(i["path"]) and i["path"] not in settings["ignored"]]
        for i in items:  # saved before folders could be opened (1.0.14 and older)
            if i.get("isDir"):
                i["preview"] = "folder"
        finish(items, last.get("mode"), last.get("at"), last.get("folder"))


# ---------- actions ----------

def recycle(path):
    """Send to the Recycle Bin. Returns None on success, else an error string."""
    if not IS_WIN:  # for testing on other systems: move into a local trash folder
        TRASH.mkdir(parents=True, exist_ok=True)
        shutil.move(path, efc.unique(TRASH / Path(path).name))
        return None
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort),
                    ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
    FOF_WANTNUKEWARNING = 0x4000  # files too big for the Recycle Bin would be deleted for good: ask first
    op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=path + "\0",  # needs a double \0 ending
                         fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return None if rc == 0 and not op.fAnyOperationsAborted else f"Windows error {rc}"


def bin_info():
    """Size and item count of the Recycle Bin on all drives."""
    if not IS_WIN:  # test stand-in: the local trash folder used by recycle()
        t = TRASH
        files = [f for f in t.rglob("*") if f.is_file()] if t.exists() else []
        return {"size": sum(f.stat().st_size for f in files), "count": len(list(t.iterdir())) if t.exists() else 0}

    class SHQUERYRBINFO(ctypes.Structure):
        _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8  # shellapi.h packs it to 1 on 32-bit
        _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]
    info = SHQUERYRBINFO(cbSize=ctypes.sizeof(SHQUERYRBINFO))
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):
        return {"size": 0, "count": 0}
    return {"size": info.i64Size, "count": info.i64NumItems}


def empty_bin():
    """Delete everything in the Recycle Bin for good. Returns None on success, else an error string."""
    if not IS_WIN:
        shutil.rmtree(TRASH, ignore_errors=True)
        return None
    SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 0x1, 0x2, 0x4
    rc = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND)
    if rc and bin_info()["count"]:  # it also fails when the bin was already empty, which is fine
        return f"Windows error {rc & 0xFFFFFFFF:#x}"
    return None


def who_has(*paths):
    """Names of programs keeping any of these files open (Windows Restart Manager). Empty if unknown."""
    if not IS_WIN:
        return []
    from ctypes import wintypes as w

    class RM_UNIQUE_PROCESS(ctypes.Structure):
        _fields_ = [("dwProcessId", w.DWORD), ("ProcessStartTime", w.FILETIME)]

    class RM_PROCESS_INFO(ctypes.Structure):
        _fields_ = [("Process", RM_UNIQUE_PROCESS), ("strAppName", w.WCHAR * 256),
                    ("strServiceShortName", w.WCHAR * 64), ("ApplicationType", ctypes.c_int),
                    ("AppStatus", w.ULONG), ("TSSessionId", w.DWORD), ("bRestartable", w.BOOL)]
    rm = ctypes.WinDLL("rstrtmgr")
    session, key = w.DWORD(), ctypes.create_unicode_buffer(33)
    if rm.RmStartSession(ctypes.byref(session), 0, key):
        return []
    try:
        files = (w.LPCWSTR * len(paths))(*paths)
        if rm.RmRegisterResources(session, len(paths), files, 0, None, 0, None):
            return []
        needed, count, why = w.UINT(), w.UINT(16), w.DWORD()
        info = (RM_PROCESS_INFO * 16)()
        if rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), info, ctypes.byref(why)) not in (0, 234):
            return []
        out = []
        for i in info[:count.value]:
            pid = i.Process.dwProcessId
            out.append("this app (try again)" if pid == os.getpid() else f"{i.strAppName or 'unknown program'} (PID {pid})")
        return out
    finally:
        rm.RmEndSession(session)


def recycle_with_retry(path):
    err = None
    for wait in (0, 0.3, 1.0):  # the browser may need a moment to let go of a preview
        time.sleep(wait)
        err = recycle(path)
        if not err:
            return None
    holders = who_has(path)
    return f"Open in {', '.join(holders)}" if holders else err


def bin_record_path(data):
    """Original path stored in a Recycle Bin $I record."""
    if int.from_bytes(data[:8], "little") == 2:  # Windows 10/11: length-prefixed path at byte 24
        n = int.from_bytes(data[24:28], "little")
        return data[28:28 + n * 2].decode("utf-16-le").rstrip("\0")
    return data[24:544].decode("utf-16-le").split("\0")[0]  # Vista to 8.1: fixed 260-character field


def restore_from_bin(orig):
    """Undo a Recycle Bin move: find the bin's $I record for this path and rename $R back."""
    if not IS_WIN:  # test stand-in: the local trash folder used by recycle()
        src = TRASH / Path(orig).name
        if src.exists() and not os.path.exists(orig):
            shutil.move(str(src), orig)
            return True
        return False
    if os.path.exists(orig):
        return False
    bin_root = Path(os.path.splitdrive(orig)[0] + "\\$Recycle.Bin")
    try:
        user_bins = [d for d in bin_root.iterdir() if d.is_dir()]
    except OSError:
        return False
    for d in user_bins:
        try:
            records = sorted(d.glob("$I*"), key=lambda f: -f.stat().st_mtime)
        except OSError:
            continue  # another user's bin
        for rec in records:
            try:
                if bin_record_path(rec.read_bytes()).lower() == orig.lower():
                    os.rename(rec.with_name("$R" + rec.name[2:]), orig)
                    rec.unlink()
                    return True
            except (OSError, ValueError):
                continue
    return False


def undo(action, paths):
    restored = []
    for p in paths:
        with lock:
            entry = state["removed"].get(p)
        if not entry or entry["action"] != action:
            continue
        try:
            ok = restore_from_bin(p) if action == "recycle" else (
                not os.path.exists(p) and shutil.move(entry["dest"], p) is not None)
        except OSError:
            ok = False
        if ok:
            with lock:
                state["removed"].pop(p, None)
                state["known"][p] = entry["item"]
                state["items"].append(entry["item"])
            restored.append(entry["item"])
    return {"restored": restored}


def act(action, paths, target=None):
    done, failed = [], []
    if action == "move":
        if not target or not os.path.isabs(target) or not os.path.isdir(target):
            return {"done": [], "failed": [{"path": p, "error": "That folder doesn't exist"} for p in paths]}
    with lock:
        known = dict(state["known"])
    for p in paths:
        if p not in known:  # only files this app found can be touched
            failed.append({"path": p, "error": "not in scan results"}); continue
        try:
            if action == "recycle":
                err = recycle_with_retry(p)
            elif action == "sort":
                src = Path(p)
                cat, fmt = ("Folders", "") if src.is_dir() else efc.classify(src)[:2]
                dest = efc.unique(src.parent / efc.SORTED_DIR / cat / fmt / src.name)
                moved = efc.move_files([(src, dest)], src.parent)
                holders = [] if moved else who_has(p)
                err = None if moved else (f"Open in {', '.join(holders)}" if holders else "couldn't be moved")
            elif action == "move":
                src = Path(p)
                dest = efc.unique(Path(target) / src.name)
                if Path(target).resolve().is_relative_to(src.resolve()):
                    err = "A folder can't go inside itself"
                else:
                    shutil.move(str(src), str(dest))  # another drive: copies, then deletes the original
                    err = None
            else:
                err = "unknown action"
        except OSError as e:
            err = str(e)
        (failed.append({"path": p, "error": err}) if err else done.append(p))
        if not err:
            with lock:
                state["removed"][p] = {"action": action, "item": known[p],
                                       "dest": str(dest) if action in ("sort", "move") else None}
    with lock:
        for p in done:
            state["known"].pop(p, None)
        gone = set(done)
        state["items"] = [i for i in state["items"] if i["path"] not in gone]
    if done:
        save_results()
    return {"done": done, "failed": failed}


def save_results():
    with lock:
        snap = {"items": list(state["items"]), "mode": state["mode"], "at": state["scannedAt"], "folder": state["folder"]}
    save("last_scan.json", snap)


# ---------- updates from GitHub Releases ----------

def ver(s):
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def check_update():
    """Latest GitHub release: is it newer than this copy, and where is its .msi (.apk on Android)?"""
    req = urllib.request.Request(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "EasyFilerCleaner"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            rel = json.load(r)
    except urllib.error.HTTPError as e:
        return {"current": VERSION, "error": "No releases found yet" if e.code == 404 else f"GitHub said {e.code}"}
    except (OSError, ValueError):
        return {"current": VERSION, "error": "Couldn't reach GitHub. Check your internet."}
    tag = rel.get("tag_name") or ""
    msi = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(INSTALLER_EXT)), None)
    return {"current": VERSION, "latest": tag.lstrip("vV"), "newer": bool(tag) and ver(tag) > ver(VERSION),
            "notes": (rel.get("body") or "")[:3000], "page": rel.get("html_url"),
            # "msi" is this platform's installer: the .apk on Android
            "msi": msi and {"url": msi["browser_download_url"], "size": msi["size"], "name": msi["name"]}}


UPGRADE_CODE = "{74ECCD0B-DC6F-4A68-B03A-A151409473A5}"  # installer.wxs UpgradeCode
USER_EXE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "Easy Filer Cleaner" / "Easy Filer Cleaner.exe"


def machine_product_code():
    """Product code of an all-users (Program Files) install of this app, if there is one."""
    if not IS_WIN:
        return None
    from ctypes import wintypes
    msi, code, i = ctypes.windll.msi, ctypes.create_unicode_buffer(39), 0
    while msi.MsiEnumRelatedProductsW(UPGRADE_CODE, 0, i, code) == 0:
        kind, n = ctypes.create_unicode_buffer(8), wintypes.DWORD(8)
        if msi.MsiGetProductInfoW(code.value, "AssignmentType", kind, ctypes.byref(n)) == 0 and kind.value == "1":
            return code.value
        i += 1
    return None


def update_command(dest, old, user_exe, pid):
    """Wait for this app (pid) to close, install with /passive (progress bar only). Then, if an all-users copy from before 1.0.8 is still there, remove it
    (one admin prompt), and reopen the app. Every installer since 1.0.8 is per-user, so reopen that exe."""
    # start /wait: cmd doesn't reliably wait for msiexec otherwise, and the reopen ran before the install finished
    cleanup = f' & (if exist "{user_exe}" start "" /wait msiexec /x {old} /passive)' if old else ""
    # /lia: a short log with the time of each install step, next to the download, to see what is slow
    # The wait matters: installing while the app still runs leaves python313.dll locked, the install fails
    # halfway and Windows can't put the old files back (seen on a real PC: error 1603, empty _internal).
    wait = f'powershell -NoProfile -Command "Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue"'
    return f'cmd /c {wait} & start "" /wait msiexec /i "{dest}" /passive /lia "{dest}.log"{cleanup} & start "" "{user_exe}"'


def install_update():
    """Download the newer .msi, run it, and close so Windows can replace this exe. Runs in a thread."""
    try:
        info = check_update()
        msi = info.get("msi")
        if info.get("error") or not info.get("newer") or not msi:
            raise RuntimeError(info.get("error") or "No newer installer to download")
        # Only ever run an installer from this repo's own release files.
        if not msi["url"].startswith(f"https://github.com/{UPDATE_REPO}/releases/download/"):
            raise RuntimeError("The installer link doesn't point at this app's GitHub releases")
        folder = APPDIR / "update"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / Path(msi["name"]).name
        upd.update(status="downloading", got=0, total=msi["size"], error=None)
        req = urllib.request.Request(msi["url"], headers={"User-Agent": "EasyFilerCleaner"})
        with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 16):
                f.write(chunk)
                upd["got"] += len(chunk)
        if dest.stat().st_size != msi["size"]:
            raise RuntimeError("The download was cut off. Try again.")
        upd["status"] = "installing"
        if IS_WIN:
            # Without this the reopened app inherits our PyInstaller variables and looks for this copy's
            # temp folder (gone once we exit): "Failed to load Python DLL ... _MEI...\python313.dll".
            env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            subprocess.Popen(update_command(dest, machine_product_code(), USER_EXE, os.getpid()), creationflags=0x08000000, env=env)
            threading.Timer(1.5, lambda: os._exit(0)).start()  # let go of this exe so the installer can replace it
        elif ANDROID:
            ANDROID.installApk(str(dest))  # Android's own installer takes over, then reopens nothing: the user taps the app
    except Exception as e:  # anything here must reach the page, not kill the thread silently
        upd.update(status="error", error=str(e))


# ---------- settings, reminder ----------

def set_reminder(on):
    """Weekly Windows scheduled task that runs this app with --remind."""
    if not IS_WIN:
        return True
    if on:
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}" --remind'
        else:
            py = Path(sys.executable).with_name("pythonw.exe")
            cmd = f'"{py if py.exists() else sys.executable}" "{Path(__file__).resolve()}" --remind'
        args = ["schtasks", "/Create", "/F", "/SC", "WEEKLY", "/D", "SAT", "/ST", "12:00", "/TN", TASK, "/TR", cmd]
    else:
        args = ["schtasks", "/Delete", "/F", "/TN", TASK]
    return subprocess.run(args, capture_output=True, creationflags=0x08000000).returncode == 0  # no console


def remind():
    """Run by the weekly task: if Downloads is big again, offer to open the app."""
    total = 0
    with os.scandir(efc.default_downloads()) as it:
        for e in it:
            try:
                total += e.stat().st_size if e.is_file() else 0
            except OSError:
                pass
    if total < 5 * 1024 ** 3:
        return
    MB_YESNO, MB_ICONINFORMATION, IDYES = 0x4, 0x40, 6
    msg = f"Your Downloads folder is {efc.human(total)} again. Open Easy Filer Cleaner to tidy it up?"
    if ctypes.windll.user32.MessageBoxW(None, msg, "Easy Filer Cleaner", MB_YESNO | MB_ICONINFORMATION) == IDYES:
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
        subprocess.Popen(cmd)


# ---------- web server ----------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def ok_request(self, q):
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        token = self.headers.get("X-Token") or q.get("t", [""])[0]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and secrets.compare_digest(token, TOKEN)

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            if not self.ok_request(q):
                return self.send_error(403)
            body = (HERE / "efc_ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if not self.ok_request(q):
            return self.send_error(403)
        if u.path == "/api/state":
            since = int(q.get("since", ["0"])[0] or 0)
            with lock:
                s = {k: state[k] for k in ("status", "scanned", "mode", "error", "scannedAt", "folder")}
                if state["status"] == "done":
                    s["items"] = state["items"]
                elif state["status"] == "scanning":
                    s["found"], s["foundTotal"] = state["found"][since:], len(state["found"])
            s["downloads"] = str(efc.default_downloads())
            s["settings"] = {k: v for k, v in settings.items() if k != "ignored"} | {"ignoredCount": len(settings["ignored"])}
            drive = efc.default_downloads() if s["mode"] == "downloads" else Path(s["folder"] or Path.home())
            try:
                du = shutil.disk_usage(drive)
                s["disk"] = {"total": du.total, "free": du.free, "drive": (drive.drive or drive.anchor or "/")}
            except OSError:
                pass
            return self.send_json(s)
        if u.path == "/api/drives":
            sysdrive = os.environ.get("SystemDrive", "C:").upper()
            out = []
            for d in drives():
                try:
                    du = shutil.disk_usage(d)
                except OSError:  # empty card reader, disc drive
                    continue
                out.append({"drive": d, "system": d[:2] == sysdrive, "free": du.free, "total": du.total})
            return self.send_json(out)
        if u.path == "/icon.png":
            body = (HERE / "icon_preview.png").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if u.path == "/api/update":
            return self.send_json(check_update())
        if u.path == "/api/update/status":
            return self.send_json(upd)
        if u.path in ("/api/peek", "/api/contents"):
            with lock:
                item = state["known"].get(q.get("p", [""])[0])
            want = ("text",) if u.path == "/api/peek" else ("archive", "folder")
            if not item or item["preview"] not in want:
                return self.send_error(404)
            try:
                kind = item["preview"]
                return self.send_json(peek_text(item["path"]) if kind == "text" else
                                      folder_list(item["path"]) if kind == "folder" else archive_list(item["path"]))
            except OSError as e:
                return self.send_json({"error": f"Couldn't read it: {e.strerror or e}"})
        if u.path == "/api/bin":
            return self.send_json(bin_info())
        if u.path == "/file":
            return self.send_file(q.get("p", [""])[0])
        self.send_error(404)

    def send_file(self, p):
        with lock:
            item = state["known"].get(p)
        if not item or item["isDir"] or item["preview"] not in ("img", "video", "audio", "pdf"):
            return self.send_error(404)
        if Path(p).suffix.lower().lstrip(".") in PREVIEW_CONVERT:
            jpeg = ANDROID.jpeg(p, 1600)  # None when Android can't decode it either
            if jpeg is None:
                return self.send_error(404)
            body = bytes(jpeg)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        try:
            size = os.path.getsize(p)
            f = open(p, "rb")
        except OSError:
            return self.send_error(404)
        with f:
            start, end = 0, size - 1
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):  # videos and songs need ranges to seek
                a, _, b = rng[6:].split(",")[0].partition("-")
                start = int(a) if a else max(0, size - int(b or 0))
                end = min(int(b), size - 1) if a and b else size - 1
                # Small pieces: a whole 5 GB video streamed slowly kept the file open and blocked deleting it.
                end = min(end, start + CHUNK - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        u = urlparse(self.path)
        if not self.ok_request(parse_qs(u.query)):
            return self.send_error(403)
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if u.path == "/api/scan":
            mode = data.get("mode") if data.get("mode") in ("downloads", "pc") else "downloads"
            drive = data.get("drive") if mode == "pc" and data.get("drive") in drives() else None
            if not start_scan(mode, int(data.get("ageDays", 180)), int(data.get("minMb", 500)), folder=drive):
                return self.send_json({"error": "already scanning"}, 409)
            return self.send_json({"ok": True})
        if u.path == "/api/rescan":  # same mode and folder as last time
            if state["mode"] in ("folder", "pc") and state["folder"]:
                ok = start_scan(state["mode"], folder=state["folder"])
            else:
                ok = start_scan(state["mode"] or "downloads")
            return self.send_json({"ok": ok})
        if u.path == "/api/cancel":
            state["cancel"] = True
            return self.send_json({"ok": True})
        if u.path == "/api/undo":
            return self.send_json(undo(data.get("action"), data.get("paths", [])))
        if u.path == "/api/ignore":
            p = data.get("path", "")
            with lock:
                if data.get("undo"):
                    if p in settings["ignored"]:
                        settings["ignored"].remove(p)
                elif p in state["known"] and p not in settings["ignored"]:
                    settings["ignored"].append(p)
                elif p not in state["known"]:
                    return self.send_error(404)
            save("settings.json", settings)
            return self.send_json({"ok": True, "ignoredCount": len(settings["ignored"])})
        if u.path == "/api/settings":
            for k in ("tourDone", "theme", "reduceMotion"):
                if k in data:
                    settings[k] = data[k]
            if data.get("unhideAll"):
                settings["ignored"] = []
            if "reminder" in data and bool(data["reminder"]) != settings["reminder"]:
                if not set_reminder(bool(data["reminder"])):
                    return self.send_json({"error": "Windows didn't accept the reminder task"}, 500)
                settings["reminder"] = bool(data["reminder"])
            save("settings.json", settings)
            return self.send_json({"ok": True})
        if u.path == "/api/update":
            if upd["status"] in ("downloading", "installing"):
                return self.send_json({"error": "already updating"}, 409)
            upd.update(status="downloading", got=0, total=0, error=None)
            threading.Thread(target=install_update, daemon=True).start()
            return self.send_json({"ok": True})
        if u.path == "/api/emptybin":
            err = empty_bin()
            return self.send_json({"error": err} if err else bin_info(), 500 if err else 200)
        if u.path == "/api/act":
            return self.send_json(act(data.get("action"), data.get("paths", []), data.get("target")))
        if u.path == "/api/pickfolder":
            return self.send_json(pick_folder())
        if u.path == "/api/open":
            p = data.get("path", "")
            with lock:
                item = state["known"].get(p)
            if not item:
                return self.send_error(404)
            open_file(p, item["preview"])
            return self.send_json({"ok": True})
        if u.path == "/api/reveal":
            p = data.get("path", "")
            with lock:
                if p not in state["known"]:
                    return self.send_error(404)
            if IS_WIN:
                subprocess.Popen(["explorer", "/select,", p])
            return self.send_json({"ok": True})
        self.send_error(404)


def on_drop(event):
    """A folder dragged onto the window: scan just that folder (needs pywebview's full paths)."""
    for f in event.get("dataTransfer", {}).get("files", []):
        p = f.get("pywebviewFullPath")
        if p and os.path.isdir(p):
            start_scan("folder", folder=p)
            return


WINDOW = None


def pick_folder():
    """Windows' own folder picker, shown by the app window."""
    if ANDROID:
        return {"path": ANDROID.pickFolder()}
    if not WINDOW:
        return {"error": "The folder picker only works in the app window"}
    import webview
    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
    got = WINDOW.create_file_dialog(kind)
    return {"path": got[0] if got else None}


def main():
    global WINDOW
    if "--remind" in sys.argv:
        return remind()
    load_last_scan()
    if settings["reminder"] and getattr(sys, "frozen", False):
        # keep the weekly task pointing at this exe, which moves when the install does; in the background,
        # because schtasks takes a moment and the window shouldn't wait for it
        threading.Thread(target=set_reminder, args=(True,), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("EFC_PORT", 0))), Handler)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"
    if os.environ.get("EFC_NO_BROWSER"):  # for tests
        print(url, flush=True)
        return srv.serve_forever()
    try:
        import webview  # pywebview: a real window using Windows' built-in Edge WebView2
    except ImportError:
        print(f"Easy Filer Cleaner is running at {url}\nClose this window to quit.")
        webbrowser.open(url)
        return srv.serve_forever()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    window = WINDOW = webview.create_window("Easy Filer Cleaner", url, width=1440, height=900, min_size=(980, 640),
                                   background_color="#060607")

    def hook_drop():
        window.events.loaded -= hook_drop  # once; a page reload must not add a second handler
        from webview.dom import DOMEventHandler
        window.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
    window.events.loaded += hook_drop
    webview.start()  # returns when the window is closed; the server thread dies with the app

if __name__ == "__main__":
    main()
