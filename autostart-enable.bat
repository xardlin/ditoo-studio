@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
set "PYW=%APP_DIR%.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
  echo [ОШИБКА] Сначала выполните install.bat
  pause
  exit /b 1
)

reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "DitooStudio" /t REG_SZ /d "\"%PYW%\" \"%APP_DIR%bootstrap\launcher.py\" --no-browser" /f
if errorlevel 1 (
  echo [ОШИБКА] Не удалось добавить в автозагрузку.
  pause
  exit /b 1
)
echo [ГОТОВО] Ditoo Studio добавлен в автозагрузку Windows.
pause
