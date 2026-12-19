@echo off
rem Orvyn web UI launcher: double-click to start the server and open Orvyn in your browser.
rem The console version is still orvyn.bat.
title Orvyn Web
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

if exist ".venv\Scripts\activate.bat" goto venv_ok
echo.
echo   Orvyn cannot start: the virtual environment .venv was not found.
echo   Create it once, in this folder, with these commands:
echo.
echo       python -m venv .venv
echo       .venv\Scripts\activate.bat
echo       python -m pip install -r requirements.txt
echo       copy .env.example .env
echo.
echo   Then put your GOOGLE_API_KEY into the .env file and double-click orvyn_web.bat again.
echo.
pause
exit /b 1

:venv_ok
call ".venv\Scripts\activate.bat"

rem Step 1: the Python web packages (FastAPI + Uvicorn). Installed once if missing.
python -c "import fastapi, uvicorn" >nul 2>nul
if not errorlevel 1 goto python_ok
echo   Installing the web packages (one time only)...
python -m pip install -r requirements.txt
if errorlevel 1 goto failed

:python_ok
rem Step 2: the React page. Built once into web\dist (delete that folder to rebuild).
if exist "web\dist\index.html" goto page_ok
where npm >nul 2>nul
if not errorlevel 1 goto build_page
echo.
echo   Node.js is needed once to build the web page. Install the LTS version from
echo   https://nodejs.org and double-click orvyn_web.bat again.
echo.
pause
exit /b 1

:build_page
echo   Building the web page (one time only, about a minute)...
pushd web
call npm install
if errorlevel 1 goto failed_web
call npm run build
if errorlevel 1 goto failed_web
popd

:page_ok
rem Step 3: start the server. It opens http://127.0.0.1:8765 in your browser.
python -m src.web_server
set EXITCODE=%ERRORLEVEL%
echo.
if not "%EXITCODE%"=="0" echo   Orvyn web stopped with exit code %EXITCODE%.
pause
exit /b %EXITCODE%

:failed_web
popd
:failed
echo.
echo   Something went wrong above. Read the red text, fix it, and try again.
pause
exit /b 1
