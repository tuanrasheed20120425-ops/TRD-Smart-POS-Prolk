@echo off
setlocal
title Build TRD Smart POS Pro
cd /d "%~dp0"

echo ============================================
echo   Building TRD-Smart-POS.exe  (TRD DIGITAL STUDIO)
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Install Python 3.10 - 3.13 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" during setup. Then run this file again.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\activate.bat" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto :fail
)
call ".venv\Scripts\activate.bat"

echo Installing requirements (first time takes a few minutes)...
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 goto :fail

if not exist "windows_pos\assets\icon.ico" python windows_pos\make_assets.py

echo Building EXE...
pyinstaller --noconfirm --clean --onefile --windowed --name TRD-Smart-POS ^
    --icon "windows_pos\assets\icon.ico" ^
    --paths windows_pos ^
    --add-data "windows_pos\assets;assets" ^
    --collect-submodules websockets ^
    windows_pos\main.py
if errorlevel 1 goto :fail

copy /y "dist\TRD-Smart-POS.exe" "TRD-Smart-POS.exe" >nul
echo.
echo ============================================
echo   DONE!  TRD-Smart-POS.exe is in this folder.
echo ============================================
pause
exit /b 0

:fail
echo.
echo [ERROR] Build failed. Scroll up to read the error message.
pause
exit /b 1
