@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  set "PY=python"
)

if "%~1"=="" (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\updater.py" --apply-github --no-restart
) else (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\updater.py" --zip "%~1" --no-restart
)
echo.
echo После обновления запустите start.bat
pause
