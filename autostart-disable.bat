@echo off
chcp 65001 >nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "DitooStudio" /f >nul 2>nul
echo [ГОТОВО] Ditoo Studio убран из автозагрузки Windows.
pause
