@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
set "AUTO=%~1"
cd /d "%APP_DIR%"

if exist "%APP_DIR%bootstrap\uv.exe" (
  echo [Ditoo Studio] Создание окружения через портативный uv...
  "%APP_DIR%bootstrap\uv.exe" venv --seed --python 3.12 "%APP_DIR%.venv"
  if errorlevel 1 (
    "%APP_DIR%bootstrap\uv.exe" venv --seed "%APP_DIR%.venv"
  )
  "%APP_DIR%bootstrap\uv.exe" pip install --python "%APP_DIR%.venv\Scripts\python.exe" -r "%APP_DIR%requirements.txt"
  if not errorlevel 1 goto :done
  echo [ВНИМАНИЕ] uv не смог завершить установку, пробую системный Python...
)

echo [Ditoo Studio] Создание локального окружения .venv...
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv "%APP_DIR%.venv"
) else (
  python -m venv "%APP_DIR%.venv"
)
if errorlevel 1 (
  echo [ОШИБКА] Не найден Python 3. Установите Python с python.org (с галочкой Add to PATH^).
  pause
  exit /b 1
)

echo [Ditoo Studio] Установка зависимостей...
"%APP_DIR%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%APP_DIR%requirements.txt"
if errorlevel 1 (
  echo [ОШИБКА] Не удалось установить зависимости. Проверьте интернет.
  pause
  exit /b 1
)

:done
echo.
echo [ГОТОВО] Ditoo Studio установлен!
if /i not "%AUTO%"=="--auto" pause
