@echo off
rem Orvyn voice launcher: double-click this file to start Orvyn in voice mode (say "Hey Orvyn").
title Orvyn Voice
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

if exist ".venv\Scripts\activate.bat" goto start

echo.
echo   Orvyn voice mode cannot start: the virtual environment .venv was not found.
echo   Create it once, in this folder, with these commands:
echo.
echo       python -m venv .venv
echo       .venv\Scripts\activate.bat
echo       python -m pip install -r requirements.txt
echo       copy .env.example .env
echo.
echo       python -m pip install -r requirements-voice.txt
echo       python -c "import openwakeword.utils; openwakeword.utils.download_models()"
echo.
echo   Then put your GOOGLE_API_KEY into the .env file and double-click orvyn_voice.bat again.
echo.
pause
exit /b 1

:start
call ".venv\Scripts\activate.bat"
python -m src.main --voice
set EXITCODE=%ERRORLEVEL%
echo.
if not "%EXITCODE%"=="0" echo   Orvyn stopped with exit code %EXITCODE%.
pause
