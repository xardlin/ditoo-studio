@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
set "VBS=%APP_DIR%bootstrap\start-hidden.vbs"
if exist "%APP_DIR%DitooStudio.exe" (
  reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "DitooStudio" /t REG_SZ /d "\"%APP_DIR%DitooStudio.exe\" --minimized" /f
) else (
  if not exist "%APP_DIR%runtime\python.exe" if not exist "%APP_DIR%.venv\Scripts\python.exe" (
    echo [ОШИБКА] Сначала выполните install.bat
    pause
    exit /b 1
  )
  reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "DitooStudio" /t REG_SZ /d "wscript.exe \"%VBS%\"" /f
)
if errorlevel 1 (
  echo [ОШИБКА] Не удалось добавить в автозагрузку.
  pause
  exit /b 1
)
echo [ГОТОВО] Ditoo Studio добавлен в автозагрузку Windows.
pause
