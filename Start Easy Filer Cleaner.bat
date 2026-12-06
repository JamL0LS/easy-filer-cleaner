@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py efc_app.py) || (python efc_app.py)
if errorlevel 1 (echo. & echo Python is needed: get it from https://www.python.org/downloads/ & pause)
