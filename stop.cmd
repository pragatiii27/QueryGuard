@echo off
rem Stops the private database. Close the API and Web windows yourself.
setlocal
cd /d "%~dp0backend"
set "PATH=%~dp0.local\uv;%PATH%"
uv run python -m app.devtools.local_postgres stop
pause
