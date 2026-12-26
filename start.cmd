@echo off
rem Starts QueryGuard AI on Windows: database, API and web page.
setlocal
cd /d "%~dp0"
title QueryGuard setup

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is missing. Install version 22 or newer from https://nodejs.org
  goto failed
)
node -e "const [a,b]=process.versions.node.split('.').map(Number);process.exit(a>22||(a===22&&b>=12)?0:1)"
if errorlevel 1 (
  echo Your Node.js is too old. Install version 22 or newer from https://nodejs.org
  goto failed
)

rem uv runs the Python side. If you do not have it, it goes in this project's folder only.
set "PATH=%~dp0.local\uv;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  echo Downloading uv from astral.sh ...
  set "UV_INSTALL_DIR=%~dp0.local\uv"
  set "UV_NO_MODIFY_PATH=1"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 (
  echo uv could not be installed.
  goto failed
)

echo [1/4] Python packages
cd backend
uv sync --locked
if errorlevel 1 goto failed

echo [2/4] Database
uv run python -m app.devtools.init_env
if errorlevel 1 goto failed
uv run python -m app.devtools.local_postgres start
if errorlevel 1 goto failed
uv run python -m app.devtools.setup
if errorlevel 1 goto failed

echo [3/4] Web packages
cd ..\frontend
call npm install --no-audit --no-fund
if errorlevel 1 goto failed

echo [4/4] Starting
start "QueryGuard API" /D "%~dp0backend" cmd /k uv run uvicorn app.main:create_app --factory --reload
start "QueryGuard Web" /D "%~dp0frontend" cmd /k npm run dev
timeout /t 8 /nobreak >nul
start "" http://localhost:5173
echo.
echo QueryGuard is running at http://localhost:5173
echo To stop: close the API and Web windows, then run stop.cmd
pause
exit /b 0

:failed
echo.
echo Setup stopped. The message above says why.
pause
exit /b 1
