@echo off
cd /d "%~dp0"
if exist ".local\engine\pythonw.exe" (
    start "" ".local\engine\pythonw.exe" -X utf8 studio.py --open
    exit /b
)
if exist ".local\py\Scripts\pythonw.exe" (
    start "" ".local\py\Scripts\pythonw.exe" -X utf8 studio.py --open
    exit /b
)
echo Run setup_studio.py with Python 3.12 first.
pause
