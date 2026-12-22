@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [Ditoo Studio] Первый запуск — ставлю окружение (один раз)...
  call "%APP_DIR%install.bat" --auto
  if errorlevel 1 exit /b 1
)

if exist "%PY%" (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\launcher.py" --create-shortcut >nul 2>nul
) else (
  python -X utf8 "%APP_DIR%bootstrap\launcher.py" --create-shortcut >nul 2>nul
)

start "" wscript.exe "%APP_DIR%bootstrap\start-gui.vbs"
