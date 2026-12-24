@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

set "PY=%APP_DIR%runtime\python.exe"
if not exist "%PY%" set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  where python.exe >nul 2>nul
  if errorlevel 1 (
    echo [ОШИБКА] Не найден Python runtime. Переустановите Ditoo Studio.
    pause
    exit /b 1
  )
  set "PY=python.exe"
)

"%PY%" -X utf8 "%APP_DIR%bootstrap\launcher.py" --repair
pause
