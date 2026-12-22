@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

set "PY=%APP_DIR%.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ОШИБКА] Не найдено окружение .venv. Сначала выполните install.bat
  pause
  exit /b 1
)

"%PY%" -X utf8 "%APP_DIR%bootstrap\launcher.py" %*
if errorlevel 1 (
  echo [ОШИБКА] Запуск не удался. Попробуйте repair.bat
  pause
)
