# Easy Filer Cleaner

A Windows app that tidies your Downloads folder and finds space hogs you forgot about.

- Sorts loose files by type and format (documents, images, installers, game files and more).
- Scans Downloads only, or the whole PC for leftover files from programs.
- Finds big hidden files, like launcher modpacks taking up gigabytes.
- Shows previews, file locations and hover details, with checkboxes for what to keep.
- Deletes only to the Recycle Bin, with undo. Emptying the Recycle Bin is a separate button that asks first.
- Click pictures and videos to view them full size.
- Tells you when a new version is out and updates itself.

## Install

Download the latest `.msi` from [Releases](../../releases) and run it. It installs just for you (no admin needed), and the app updates itself after that.

## Run from source

Needs Python 3.

```
py -m pip install pywebview
py efc_app.py
```

Or double-click `Start Easy Filer Cleaner.bat`.

## Files

| File | What it is |
|---|---|
| `efc_app.py`, `efc_ui.html` | The app (Python backend + UI page in a pywebview window) |
| `easy_filer_cleaner.py` | Sorting rules and a command-line sorter (`--apply`, `--undo`) |
| `big-finder/bigfinder.py` | Stand-alone big file and modpack finder |
| `build_exe.bat` | Builds `dist\Easy Filer Cleaner.exe` with PyInstaller |
| `CHANGELOG.md` | What changed in each version (used for release notes) |
| `installer.wxs` | WiX source for the `.msi` installer (build with `wixl`) |

## Releasing

1. Raise `VERSION` in `efc_app.py` and add a `## <version>` section to `CHANGELOG.md`.
2. On GitHub, open Actions > Release > Run workflow (or push a tag like `v1.0.4`).
3. The Release workflow builds the exe and `.msi` and publishes the release with the changelog notes. The app's update pop-up picks it up.

## Tests

```
py test_easy_filer_cleaner.py
py big-finder\test_bigfinder.py
```
