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
    echo [ОШИБКА] Не найден Python runtime.
    pause
    exit /b 1
  )
  set "PY=python.exe"
)

if "%~1"=="" (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\updater.py" --apply-github --no-restart
) else (
  "%PY%" -X utf8 "%APP_DIR%bootstrap\updater.py" --zip "%~1" --no-restart
)
set "UPD_EXIT=%errorlevel%"
if not "%UPD_EXIT%"=="0" (
  echo.
  echo [ОШИБКА] Обновление не выполнено ^(код %UPD_EXIT%^).
  pause
  exit /b %UPD_EXIT%
)
echo.
echo После обновления запустите start.bat
pause
