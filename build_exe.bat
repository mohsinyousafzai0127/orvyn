@echo off
rem Builds the Windows app: release\Orvyn Studio\Orvyn Studio.exe
title Build Orvyn Studio
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo   The virtual environment .venv was not found. Double-click orvyn.bat to see how to create it.
  pause
  exit /b 1
)
echo   Installing the packages the app needs...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt -r requirements-desktop.txt SpeechRecognition pyttsx3 PyAudio
if errorlevel 1 goto failed
echo   Building the app. This takes a few minutes...
".venv\Scripts\python.exe" desktop\build.py
if errorlevel 1 goto failed
start "" explorer "release\Orvyn Studio"
pause
exit /b 0

:failed
echo.
echo   The app was not built. Read the message above, fix it, and try again.
pause
exit /b 1
