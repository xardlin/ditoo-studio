@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

if exist "%APP_DIR%DitooStudio.exe" (
  start "" "%APP_DIR%DitooStudio.exe"
  exit /b 0
)

set "PY=%APP_DIR%runtime\python.exe"
if not exist "%PY%" set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [Ditoo Studio] Первый запуск — ставлю окружение (один раз)...
  call "%APP_DIR%install.bat" --auto
  if errorlevel 1 exit /b 1
  set "PY=%APP_DIR%.venv\Scripts\python.exe"
)

if exist "%PY%" (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\launcher.py" --create-shortcut >nul 2>nul
) else (
  python -X utf8 "%APP_DIR%bootstrap\launcher.py" --create-shortcut >nul 2>nul
)

start "" wscript.exe "%APP_DIR%bootstrap\start-gui.vbs"
