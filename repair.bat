@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  set "PY=python"
)

"%PY%" -X utf8 "%APP_DIR%bootstrap\launcher.py" --repair
pause
