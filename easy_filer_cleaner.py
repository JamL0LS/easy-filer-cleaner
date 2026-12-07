"""Easy Filer Cleaner: sort loose files by type and format (CLI).

Safe by default: it only shows a preview. Nothing moves until you run with
--apply and type YES. It never deletes anything. Every move is logged so
--undo can put files back.

  python easy_filer_cleaner.py                 preview sorting your Downloads
  python easy_filer_cleaner.py --apply         actually sort (asks first)
  python easy_filer_cleaner.py --undo          put the last sort back

Big files and modpacks: use the app (efc_app.py).
"""
import argparse, json, os, re, shutil, sys, urllib.parse, urllib.request
from collections import defaultdict
from pathlib import Path

CATEGORIES = {
    "Documents": "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp epub log vcf ics",
    "Images": "jpg jpeg png gif bmp webp tif tiff svg ico heic heif psd raw cr2 nef dng arw raf orf rw2 avif ani jfif",
    "Video": "mp4 mkv avi mov wmv webm flv m4v mpg mpeg 3gp 3g2 mts m2ts",
    "Audio": "mp3 wav flac aac ogg m4a wma opus mid midi oga amr awb 3ga m4b mka",
    "Archives": "zip rar 7z tar gz bz2 xz tgz iso img cab",
    "Installers": "exe msi msix appx appxbundle bat cmd apk xapk apks apkm",
    "Code": "py js ts html htm css json xml yml yaml java c cpp h cs go rs sh ps1 sql ipynb",
    "Fonts": "ttf otf woff woff2",
    "3D models": "blend obj fbx stl gltf glb 3mf",
    "Game files": "jar mrpack litemod nbt mcpack mcworld pak vpk sav rbxl ttmp2 pmp obb",
    "Torrents": "torrent",
}
EXT_TO_CAT = {e: cat for cat, exts in CATEGORIES.items() for e in exts.split()}
JUNK_EXT = {"crdownload", "part", "partial", "tmp"}  # half-finished downloads

# First bytes of the file -> what it really is. Cheap: reads 16 bytes.
SIGNATURES = [
    (b"%PDF", "pdf"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"),
    (b"GIF8", "gif"), (b"PK\x03\x04", "zip"), (b"PK\x05\x06", "zip"),
    (b"Rar!", "rar"), (b"7z\xbc\xaf", "7z"), (b"\x1f\x8b", "gz"),
    (b"MZ", "exe"), (b"\xd0\xcf\x11\xe0", "ole"), (b"ID3", "mp3"),
    (b"OggS", "ogg"), (b"fLaC", "flac"), (b"RIFF", "riff"),
    (b"\x1aE\xdf\xa3", "mkv"), (b"BM", "bmp"),
]
# Extensions that are legitimately one of the containers above.
SAME_FAMILY = {
    "zip": "zip docx xlsx pptx odt ods odp epub jar mrpack apk xapk apks apkm appx msix appxbundle mcpack mcworld ipynb",
    "ole": "doc xls ppt msi",
    "riff": "wav avi webp",
    "exe": "exe dll scr",
    "jpg": "jpg jpeg",
    "gz": "gz tgz",
    "mkv": "mkv webm",
    "mp3": "mp3",
}
FAMILY = {sig: set(exts.split()) for sig, exts in SAME_FAMILY.items()}

LOG_NAME = "_easy_filer_cleaner_moves.json"
SORTED_DIR = "Sorted"


def sniff(path):
    try:
        # Don't read OneDrive "online-only" files: reading would download them.
        if getattr(os.stat(path), "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000):
            return None
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return None
    if head[4:8] == b"ftyp":
        return "mp4"
    for magic, kind in SIGNATURES:
        if head.startswith(magic):
            return kind
    return None


def signature_mismatch(ext, kind):
    """True when the file's bytes clearly disagree with its extension."""
    if kind is None or not ext:
        return False  # plain text and unknown formats have no signature
    if kind == "mp4":
        return ext not in {"mp4", "m4v", "m4a", "mov", "heic"}
    return ext != kind and ext not in FAMILY.get(kind, ())


def category(ext):
    return "Unfinished downloads" if ext in JUNK_EXT else EXT_TO_CAT.get(ext, "Other")


def classify(path):
    ext = path.suffix.lower().lstrip(".")
    kind = sniff(path)
    cat = category(ext)
    warn = None
    if signature_mismatch(ext, kind):
        warn = f"named .{ext or '(none)'} but contents look like {kind}"
        if kind == "exe":
            warn += " (a program pretending to be something else: be careful)"
    return cat, (ext.upper() or "NO_EXTENSION"), warn


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def default_downloads():
    return Path.home() / ("Download" if hasattr(sys, "getandroidapilevel") else "Downloads")  # Android names it Download


def plan_moves(folder):
    """Loose files at the top of folder -> (src, dest, category, fmt, warning)."""
    plan = []
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.name == LOG_NAME or p.name.lower() == "desktop.ini":
            continue  # folders are left where they are
        cat, fmt, warn = classify(p)
        dest = folder / SORTED_DIR / cat / fmt / p.name
        plan.append((p, dest, cat, fmt, warn))
    return plan


def unique(dest):
    if not dest.exists():
        return dest
    i = 2
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def show_plan(plan, folder):
    if not plan:
        print(f"No loose files in {folder}.")
        return
    groups = defaultdict(list)
    for p, _, cat, fmt, warn in plan:
        groups[cat].append((p, fmt, warn))
    print(f"\nPreview for {folder}  ({len(plan)} files)\n")
    for cat in sorted(groups):
        items = groups[cat]
        size = sum(p.stat().st_size for p, _, _ in items)
        print(f"{cat}  ({len(items)} files, {human(size)})")
        by_fmt = defaultdict(list)
        for p, fmt, warn in items:
            by_fmt[fmt].append((p, warn))
        for fmt in sorted(by_fmt):
            print(f"  {fmt}")
            for p, warn in by_fmt[fmt]:
                line = f"    {p.name}  [{human(p.stat().st_size)}]"
                print(line + (f"   !! {warn}" if warn else ""))
    print(f"\nThey would go into {folder / SORTED_DIR}\\<Category>\\<FORMAT>.")
    print("Nothing was moved. Run again with --apply to sort for real.")


def move_files(pairs, folder):
    """Move (src, dest) pairs without overwriting; log each move for --undo. Returns count."""
    log_path = folder / LOG_NAME
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    moved = 0
    for src, dest in pairs:
        dest = unique(dest)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
        except OSError as e:  # file in use, permission, etc.: skip, don't stop
            print(f"  skipped {src.name}: {e}")
            continue
        log.append({"from": str(src), "to": str(dest)})
        log_path.write_text(json.dumps(log, indent=1))  # after every move, so a crash loses nothing
        moved += 1
    return moved


def apply_plan(plan, folder, assume_yes=False):
    if not plan:
        print("Nothing to move.")
        return
    show_plan(plan, folder)
    if not assume_yes:
        if input(f"\nMove these {len(plan)} files? Type YES to continue: ").strip() != "YES":
            print("Cancelled. Nothing was moved.")
            return
    moved = move_files([(src, dest) for src, dest, *_ in plan], folder)
    print(f"Moved {moved} files. To put them back: --undo")


def undo(folder):
    log_path = folder / LOG_NAME
    if not log_path.exists():
        print("Nothing to undo.")
        return
    log = json.loads(log_path.read_text())
    left = []
    for entry in reversed(log):
        src, dest = Path(entry["from"]), Path(entry["to"])
        if not dest.exists():
            continue
        if src.exists():
            print(f"  kept {dest.name} where it is: something already at {src}")
            left.append(entry)
            continue
        shutil.move(str(dest), str(src))
    if left:
        log_path.write_text(json.dumps(left, indent=1))
    else:
        log_path.unlink()
        # remove now-empty Sorted folders, deepest first
        for d in sorted((folder / SORTED_DIR).glob("**/"), key=lambda d: -len(d.parts)):
            try:
                d.rmdir()
            except OSError:
                pass
    print(f"Put back {len(log) - len(left)} files.")


# ---------- big files ----------

# (launcher, game or None, base folder, glob for one modpack/instance/profile each).
# Game None = the first folder under base is the game's name (e.g. r2modman/<Game>/profiles/x).
def modpack_spots():
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
    local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
    pf86 = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
    return [
        ("CurseForge", "Minecraft", home / "curseforge/minecraft/Instances", "*"),
        ("CurseForge", "Minecraft", home / "Documents/curseforge/minecraft/Instances", "*"),
        ("Prism Launcher", "Minecraft", appdata / "PrismLauncher/instances", "*"),
        ("MultiMC", "Minecraft", appdata / "MultiMC/instances", "*"),
        ("Modrinth App", "Minecraft", appdata / "ModrinthApp/profiles", "*"),
        ("Modrinth App", "Minecraft", appdata / "com.modrinth.theseus/profiles", "*"),
        ("GDLauncher", "Minecraft", appdata / "gdlauncher_carbon/data/instances", "*"),
        ("ATLauncher", "Minecraft", appdata / "ATLauncher/instances", "*"),
        ("FTB App", "Minecraft", local / ".ftba/instances", "*"),
        ("FTB App", "Minecraft", home / ".ftba/instances", "*"),
        ("Technic", "Minecraft", appdata / ".technic/modpacks", "*"),
        ("Minecraft Launcher", "Minecraft", appdata / ".minecraft", "."),  # its subfolders are game parts, not packs
        ("Lunar Client", "Minecraft", home / ".lunarclient", "."),
        ("r2modman", None, appdata / "r2modmanPlus-local", "*/profiles/*"),
        ("Thunderstore Mod Manager", None, appdata / "Thunderstore Mod Manager/DataFolder", "*/profiles/*"),
        ("Vortex (Nexus Mods)", None, appdata / "Vortex", "*/mods"),
        ("Vortex downloads (Nexus Mods)", None, appdata / "Vortex/downloads", "*"),
        ("Mod Organizer 2", None, local / "ModOrganizer", "*"),
        ("Paradox Launcher", None, home / "Documents/Paradox Interactive", "*/mod"),
        ("CurseForge", None, home / "curseforge", "*"),
    ] + [spot for lib in steam_libraries(pf86 / "Steam") for spot in (
        ("Steam Workshop", None, lib / "steamapps/workshop/content", "*/*"),  # <app id>/<item id>
        ("Steam", "Steam games", lib / "steamapps/shadercache", "."),
        ("Steam", "Steam games", lib / "steamapps/downloading", "."),
    )]


def steam_libraries(steam):
    """Steam's own folder plus every game library it knows (e.g. D:\\SteamLibrary), from libraryfolders.vdf."""
    libs = [steam]
    try:
        text = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        for raw in re.findall(r'"path"\s+"([^"]+)"', text):
            lib = Path(raw.replace("\\\\", "\\"))
            if all(os.path.normcase(lib) != os.path.normcase(x) for x in libs):
                libs.append(lib)
    except OSError:
        pass
    return libs


def modpack_folders():
    """Yield (launcher, game, folder) for every existing modpack/instance/profile folder."""
    spots = modpack_spots()
    bases = [b for *_, b, _ in spots]
    for launcher, game, base, pattern in spots:
        if not base.is_dir():
            continue
        try:
            for p in [base] if pattern == "." else base.glob(pattern):  # glob(".") raises ValueError
                # skip a folder that holds another listed spot (e.g. curseforge/minecraft), so nothing counts twice
                if p.is_dir() and not p.is_symlink() and not any(b != p and b.is_relative_to(p) for b in bases):
                    game_name = game or p.relative_to(base).parts[0]
                    if launcher == "Steam Workshop":
                        game_name = steam_game_name(base.parent.parent, game_name)
                    yield launcher, game_name, p
        except OSError:
            pass


def steam_game_name(steamapps, app_id):
    """Game name from Steam's local appmanifest_<id>.acf; the id if the game isn't installed."""
    try:
        text = (steamapps / f"appmanifest_{app_id}.acf").read_text(encoding="utf-8", errors="replace")
        return re.search(r'"name"\s+"([^"]+)"', text).group(1)
    except (OSError, AttributeError):
        return f"Steam app {app_id}"


def workshop_titles(item_ids):
    """{item id: title} from Steam's public Workshop API (no account or key). {} when offline."""
    if not item_ids:
        return {}
    form = {"itemcount": len(item_ids), **{f"publishedfileids[{i}]": x for i, x in enumerate(item_ids)}}
    try:
        with urllib.request.urlopen("https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/",
                                    urllib.parse.urlencode(form).encode(), timeout=8) as r:
            details = json.load(r)["response"]["publishedfiledetails"]
        return {d["publishedfileid"]: d["title"] for d in details if d.get("title")}
    except (OSError, ValueError, KeyError):
        return {}


def folder_size(root):
    """Total bytes under root. scandir: on Windows the sizes come with the folder listing,
    so no extra lookup per file. Skips links and folders it can't read."""
    total, stack = 0, [root]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir():
                            stack.append(e.path)
                        else:
                            total += e.stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", type=Path, default=None, help="folder to sort (default: your Downloads)")
    ap.add_argument("--apply", action="store_true", help="really move files (asks first)")
    ap.add_argument("--yes", action="store_true", help=argparse.SUPPRESS)  # for tests
    ap.add_argument("--undo", action="store_true", help="put the last sort back")
    a = ap.parse_args(argv)

    folder = (a.folder or default_downloads()).expanduser()
    if not folder.is_dir():
        sys.exit(f"Folder not found: {folder}")

    if a.undo:
        undo(folder)
    elif a.apply:
        apply_plan(plan_moves(folder), folder, a.yes)
    else:
        show_plan(plan_moves(folder), folder)


if __name__ == "__main__":
    main()
