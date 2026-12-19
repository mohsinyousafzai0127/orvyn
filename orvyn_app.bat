@echo off
rem Orvyn Studio in its own window, straight from the source code (no .exe needed).
title Orvyn Studio
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo   The virtual environment .venv was not found. Double-click orvyn.bat to see how to create it.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, webview" >nul 2>nul
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-desktop.txt
if not exist "web\dist\index.html" (
  echo   The page is not built yet. Run orvyn_web.bat once first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m src.desktop
