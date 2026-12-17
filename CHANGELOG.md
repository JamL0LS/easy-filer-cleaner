# Changelog

Each `## <version>` section becomes the notes of that GitHub Release, and the app's update pop-up shows them.

## 1.0.20
- Old documents, photos, videos and music are no longer ticked for you just because they're old. They still show up, so you can tick them yourself.
- The Recycle Bin box now says why each file is on the list.
- Each file card shows its reason in full, right under the name.
- .jar files say whether they're a Minecraft mod or a Java program.
- The big number in the side panel is now what you've ticked, not everything that was found.
- Sorting into folders and moving to a folder are one Move button.
- Empty Recycle Bin moved into settings, away from the Scan button.
- The click hints by the search box go away once you've picked a file.
- Type colours are easier to tell apart in the storage bar.

## 1.0.19
- Whole PC scans are much faster: a scan of C: that took 35 to 40 seconds now takes about 6.
- The check for files that are open in another program asks Windows a few dozen times instead of once per file, so having lots of programs open no longer slows the scan down.
- Steam Workshop names are remembered between scans, and the scan never waits more than a second for Steam.

## 1.0.18
- New look: the name sits on a strip of label-maker tape, dark mode is a warm graphite and light mode looks like a manila folder.
- Files you pick are marked in orange with diagonal stripes. Red is now only on the Recycle Bin buttons.
- Each file card has a coloured tab for its type, and sizes are easier to read.
- Moving files to the Recycle Bin no longer says the space is freed: it's freed when you empty the bin.
- Plainer wording on the start screen and in the tour.

## 1.0.17
- New: Easy Filer Cleaner for Android. Download the .apk below on your phone. It scans your Downloads or your whole phone (SD cards too), and deleted files go to the app's Trash until you empty it. It updates itself from here like the Windows app.
- Phone photos (HEIC, DNG and camera raw), 3GP videos, contacts and calendar files, OBB game data and .apkm/.xapk app bundles are now sorted into the right groups.
- When the window is very narrow, the layout switches to one column.

## 1.0.16
- Fixes clicking a folder only selecting it: folders from a scan saved by an older version now open their "See inside" list too, without needing a rescan.

## 1.0.15
- Each file's buttons now sit at the top of its card: Never suggest, Show in folder, and a small red button that moves just that file to the Recycle Bin (with Undo).
- Click a folder (like an unzipped download or a modpack) to see what's inside before deleting it, biggest files first.

## 1.0.14
- Drag a box with the mouse to select many files at once. Starting the drag on a ticked file unticks instead.
- New "Move to…" button: moves everything selected to any folder you pick, on any drive, in one go. You can undo it right after.
- Downloads scans now list folders too, like unzipped downloads, with their full size. A folder that sits next to the .zip it came from says so. Folders are never ticked for you.

## 1.0.13
- Fixes updates leaving the app broken ("Failed to load Python DLL") and not reopening: the update now waits until the app has fully closed before installing. Installing while it was still open locked its files, the install failed halfway and Windows couldn't put the old files back.
- Releases are now tested before they're published: a Windows machine installs the previous version, updates it the way the app does, and checks the app reopens.

## 1.0.12
- Really fixes "Failed to load Python DLL" after updating: the installer now copies every file, including the Python DLLs it kept skipping.
- After an update the app reopens from its own folder and waits for the install to finish first, instead of sometimes looking for the old Program Files copy.

## 1.0.11
- Fixes "Failed to load Python DLL" after updating: the installer skipped files that hadn't changed and then the old version's removal deleted them. All files are now always copied.

## 1.0.10
- Whole PC is now a drop-down: scan all drives, or just one drive at a time.
- Updates should install faster: the installer no longer checks every running program for files in use before installing.
- Each update now writes a short install log next to the download, to find any step that is still slow.

## 1.0.9
- Safer "Open in its app": scripts and other text files open in Notepad instead of running.
- Finds Steam Workshop addons and shader caches in Steam libraries on other drives.
- Files you tick or untick while a scan is still running stay that way when it finishes.
- The Recycle Bin size refreshes when you come back to the window, instead of every 15 seconds.
- A file named Desktop.ini is never suggested for removal.
- Opens faster: the app is now installed as a normal folder of files instead of one packed exe that had to unpack itself to a temp folder on every launch.
- The opening animation is about 1 second shorter.
- Checking which picked files are in use asks Windows once for all of them instead of once per file.
- The Downloads scan reads each file's size and dates in the same step as the folder listing.
- Behind the scenes: tests for the update command and Recycle Bin undo, pinned build tools, old big-finder script removed.

## 1.0.8
- Installs just for you, in your own AppData folder, so installing and updating no longer ask for admin.
- Updating from an older version removes the old all-users copy for you (this asks for admin one last time).

## 1.0.7
- Publisher shows as JamLOLS in Windows' Apps list.
- Gets ready for 1.0.8, which installs just for you so updates stop asking for admin.
- The weekly reminder follows the app if its install folder changes.

## 1.0.6
- Open PDFs right in the app.
- Peek at text and code files (.txt, .log, .json, .py, .md and more).
- See what's inside .zip, .rar, .7z, .iso and other archives without extracting them.
- More formats preview: .jfif, .apng, .cur pictures and .mkv, .ogv videos.
- New "Open in its app" button in the viewer, for anything the app can't play itself.
- Fixed the "Failed to load Python DLL" error when the app reopened itself after an update.

## 1.0.5
- "Check now" button for updates in Settings, which also shows the version you have.
- Reinstalling the same version replaces it instead of adding a second copy.

## 1.0.4
- Listen to music and sound files: click one to play it in the viewer.
- New format filter next to the sort menu, to show only .pdf, only .mp3, or any other format.
- Calmer, plainer look: no glowing gradients or confetti, smaller corners, softer colors. Every feature is still there.
- The installer no longer makes a System Restore point, which was freezing the install and other programs.

## 1.0.3
- Click a picture or video to open it full size. Videos play with sound, arrow keys move between files, and you can select or keep it right there.
- New "Empty Recycle Bin" button at the top, so the whole cleanup happens in the app. It asks first, because emptying can't be undone.
- The app now tells you when a new version is out and can update itself.
- The top bar fits at the smallest window size.

## 1.0.2
- Better text and badge colors in the light theme.

## 1.0.1
- The quick tour's highlight now fits the window when it's resized or maximized.

## 1.0.0
- First installer release: sorting, Downloads and whole-PC scans, modpack and Steam Workshop finder, previews, undo, light theme, weekly reminder.
