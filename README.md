# Easy Filer Cleaner

A Windows app that tidies your Downloads folder and finds space hogs you forgot about.

- Sorts loose files by type and format (documents, images, installers, game files and more).
- Scans Downloads only, or the whole PC for leftover files from programs.
- Finds big hidden files, like launcher modpacks taking up gigabytes.
- Shows previews, file locations and hover details, with checkboxes for what to keep.
- Deletes only to the Recycle Bin, with undo. Nothing is permanently deleted.

## Install

Download the latest `.msi` from [Releases](../../releases) and run it.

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
| `installer.wxs` | WiX source for the `.msi` installer (build with `wixl`) |

## Tests

```
py test_easy_filer_cleaner.py
py big-finder\test_bigfinder.py
```
