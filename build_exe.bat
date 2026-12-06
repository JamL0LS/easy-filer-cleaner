@echo off
rem Builds "dist\Easy Filer Cleaner.exe". Needs Python. Run from this folder.
cd /d "%~dp0"
py -m pip install --upgrade "pyinstaller>=6.9,<7" "pywebview>=5,<7" || python -m pip install --upgrade "pyinstaller>=6.9,<7" "pywebview>=5,<7"
py -m PyInstaller --noconfirm --onefile --windowed --name "Easy Filer Cleaner" --icon icon.ico --add-data "efc_ui.html;." --add-data "icon_preview.png;." efc_app.py || python -m PyInstaller --noconfirm --onefile --windowed --name "Easy Filer Cleaner" --icon icon.ico --add-data "efc_ui.html;." --add-data "icon_preview.png;." efc_app.py
echo.
echo Done: dist\Easy Filer Cleaner.exe
