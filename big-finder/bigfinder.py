"""Big hidden files finder. READ-ONLY: it lists sizes and never moves or deletes anything.

Usage:  python bigfinder.py                 (scan known launcher spots + your user folder)
        python bigfinder.py --min-mb 200 --top 40 D:\\Games
"""
import argparse, os, sys
from pathlib import Path

ENV = os.environ.get
HOME = Path.home()
APPDATA = Path(ENV("APPDATA", HOME / "AppData/Roaming"))
LOCAL = Path(ENV("LOCALAPPDATA", HOME / "AppData/Local"))
PF86 = Path(ENV("ProgramFiles(x86)", "C:/Program Files (x86)"))

# (source label, folder whose *children* are each reported, e.g. one line per modpack)
KNOWN = [
    ("CurseForge modpacks", HOME / "curseforge/minecraft/Instances"),
    ("Prism Launcher instances", APPDATA / "PrismLauncher/instances"),
    ("MultiMC instances", APPDATA / "MultiMC/instances"),  # guess: MultiMC is often portable, may live elsewhere
    ("Modrinth App profiles", APPDATA / "ModrinthApp/profiles"),
    ("Modrinth App profiles (old)", APPDATA / "com.modrinth.theseus/profiles"),
    ("GDLauncher instances", APPDATA / "gdlauncher_carbon/data/instances"),
    ("ATLauncher instances", APPDATA / "ATLauncher/instances"),  # guess: ATLauncher often lives where it was unzipped
    ("Minecraft (vanilla) data", APPDATA / ".minecraft"),
    ("FTB App modpacks", LOCAL / ".ftba/instances"),
    ("Technic Launcher modpacks", APPDATA / ".technic/modpacks"),
    # Other games: these folders hold one subfolder per game or profile.
    ("Thunderstore Mod Manager (per game)", APPDATA / "Thunderstore Mod Manager/DataFolder"),
    ("r2modman (per game)", APPDATA / "r2modmanPlus-local"),
    ("Vortex / Nexus Mods (per game)", APPDATA / "Vortex"),  # guess: users often move Vortex staging to another drive
    ("Vortex downloads (per game)", APPDATA / "Vortex/downloads"),
    ("Mod Organizer 2 instances", LOCAL / "ModOrganizer"),
    ("Paradox game mods (per game)", HOME / "Documents/Paradox Interactive"),
    ("CurseForge (other games)", HOME / "curseforge"),
    ("Steam Workshop downloads", PF86 / "Steam/steamapps/workshop/content"),
    ("Steam shader cache", PF86 / "Steam/steamapps/shadercache"),
    ("Steam unfinished downloads", PF86 / "Steam/steamapps/downloading"),
    ("Windows temp files", LOCAL / "Temp"),
    ("Downloads", HOME / "Downloads"),
]


def size_of(p: Path) -> int:
    """Total bytes under p. Skips anything it can't read, and doesn't follow links."""
    try:
        if p.is_symlink():
            return 0
        if p.is_file():
            return p.stat().st_size
    except OSError:
        return 0
    total = 0
    for root, dirs, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            try:
                fp = os.path.join(root, f)
                if not os.path.islink(fp):
                    total += os.stat(fp).st_size
            except OSError:
                pass
    return total


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def scan_known(min_bytes):
    rows = []
    for label, folder in KNOWN:
        if not folder.is_dir():
            continue
        try:
            children = list(folder.iterdir())
        except OSError:
            continue
        for child in children:
            # Skip folders holding another known spot (Vortex/downloads, curseforge/minecraft), so nothing counts twice.
            if any(k == child or child in k.parents for _, k in KNOWN):
                continue
            s = size_of(child)
            if s >= min_bytes:
                rows.append((s, label, child))
    return sorted(rows, reverse=True)


def biggest_files(roots, top, min_bytes, skip):
    found = []
    for r in roots:
        for root, dirs, files in os.walk(r, onerror=lambda e: None):
            dirs[:] = [d for d in dirs if Path(root, d) not in skip]
            for f in files:
                fp = os.path.join(root, f)
                try:
                    if not os.path.islink(fp) and (s := os.stat(fp).st_size) >= min_bytes:
                        found.append((s, Path(fp)))
                except OSError:
                    pass
    return sorted(found, reverse=True)[:top]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find big files/folders you may not know about. Read-only.")
    ap.add_argument("paths", nargs="*", help="extra folders to search for big single files (default: your user folder)")
    ap.add_argument("--min-mb", type=float, default=500, help="ignore anything smaller (default 500 MB)")
    ap.add_argument("--top", type=int, default=25, help="how many big loose files to list (default 25)")
    a = ap.parse_args(argv)
    min_bytes = int(a.min_mb * 1024 * 1024)

    print(f"== Known launcher / cache folders (each item >= {a.min_mb:g} MB) ==")
    known = scan_known(min_bytes)
    for s, label, p in known:
        print(f"{human(s):>10}  [{label}]  {p}")
    if not known:
        print("  nothing found")
    print(f"   total: {human(sum(r[0] for r in known))}\n")

    roots = [Path(p) for p in a.paths] or [HOME]
    # Don't relist files already counted inside known launcher folders.
    skip = {p for _, p in KNOWN if p.is_dir()}
    print(f"== Biggest single files under {', '.join(map(str, roots))} (top {a.top}) ==")
    files = biggest_files(roots, a.top, min_bytes, skip)
    for s, p in files:
        print(f"{human(s):>10}  [{p.suffix.lower() or 'no extension'}]  {p}")
    if not files:
        print("  nothing found")
    print("\nNothing was changed or deleted.")


if __name__ == "__main__":
    sys.exit(main())
