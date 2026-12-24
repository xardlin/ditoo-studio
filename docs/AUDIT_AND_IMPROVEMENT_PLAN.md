# Аудит и пошаговый план улучшений — Ditoo Studio (`v1.4.0`)

> **Дата:** 2026-12-24  
> **Режим:** строго read-only аудит (код, конфиги, зависимости и тесты не изменялись).  
> **Внешние проверки и секреты:** файлы `.secrets/*`, токены и приватные ключи не читались, не печатались и не передавались в совет.

## 1. Паспорт аудита

- **Область аудита:** `apps/ditoo-studio/`, `tools/build_ditoo_desktop.py`, `tools/publish_ditoo_release.py`, `tools/ditoo_feedback_bot.py`, `tools/ditoo_bugs.py`, `tmp/compile_shell.py`, `tmp/push_ditoo_github.py`.
- **Git-состояние:**
  - `c:\Users\user\HA` — ветка `master`, коммит `0f978cd` (в корне много несвязанных правок HA; `apps/ditoo-studio/` не трогалась).
  - `tmp/ditoo-repo` (`xardlin/ditoo-studio`) — ветка `main`, коммит `e3b9d21` (чистое дерево).
- **Что делает проект:** Ditoo Studio — Windows-десктопное приложение (C# WinForms + Edge WebView2 + системный трей) со встроенным CPython 3.12 и локальным сервером Starlette (`127.0.0.1:18787`) для управления Bluetooth-колонкой Divoom Ditoo Pro (60 тем, часы, погода, загрузка GIF/URL, слоты флеш-памяти, подписанные Ed25519 OTA-обновления). Отдельно работает 24/7 Telegram-бот `@Divolesyabot` в HA OS, складывающий заявки в `/share/ditoo_feedback/tickets.json`, которые разработчик читает/закрывает через `tools/ditoo_bugs.py` по SMB.
- **Предполагаемая нагрузка:** 1 пользователь на одном ПК Windows 10/11 (возможны 2 копии программы: установленная и portable, либо повторный запуск), 1 локальный HTTP-сервер, 1 BLE-колонка `DitooPro-Light`, 1 круглосуточный бот `@Divolesyabot` + 1 разработчик с CLI по SMB (2 независимых писателя `tickets.json`).
- **Активный инцидент со скриншота:** интерактивный `DitooStudio-Setup-v1.4.0.exe` падает с ошибкой `Отказано в доступе по пути "C:\Users\user\AppData\Local\Programs\.ditoo_stage_59039f2c"`, а подзаголовок показывает `"Bratz  Sailor Moon"` вместо `"Bratz & Sailor Moon"`.

### Базовые проверки и коды выхода

| Команда / проверка | Код | Результат |
|---|---:|---|
| `python -X utf8 -m pytest apps/ditoo-studio/tests/test_ditoo_studio.py -v` | `0` | `8 passed in 0.86s` |
| `icacls "C:\Users\user\AppData\Local\Programs"` | `0` | `XARDLIN\XARDLIN:(I)(OI)(CI)(F)`, владелец `XARDLIN\XARDLIN`; сегодня в папку успешно ставились другие программы |
| Проверка Defender (`Get-MpPreference`, `AntiVirusProduct`, `Get-Process`) | `0` | `EnableControlledFolderAccess: 0`, `MsMpEng` (PID `5496`) запущен |
| Проверка `out/ditoo_desktop/payload_installed.zip` | `0` | `entries=2034 readonly=0 empty_name=0 ci_dups=0` |
| Временные метки сборки (`Program.cs`/`DitooStudio.exe`/`Setup.cs`/`Setup.exe`) | `0` | `DitooStudio.exe` новее `Program.cs` (на текущем дереве актуален, но пересборка не автоматизирована) |
| `Get-ChildItem -Recurse -Filter '*EXTERNALLY-MANAGED*' out/ditoo_desktop/runtime_py312` | `0` | Найден `out\ditoo_desktop\runtime_py312\Lib\EXTERNALLY-MANAGED` |
| `uv pip install --dry-run --python "out\ditoo_desktop\runtime_py312\python.exe" -r "apps\ditoo-studio\requirements.txt"` | **`2`** | `error: The interpreter at out\ditoo_desktop\runtime_py312 is externally managed` (подтверждённый сбой OTA при смене зависимостей!) |
| То же с `--break-system-packages` | `0` | `Checked 6 packages in 6ms / Would make no changes` |
| Python 3.12 `ipaddress` проверка (`runtime_py312\python.exe`) | `0` | `::ffff:127.0.0.1` (`priv=True, loop=True, glob=False`), `::ffff:169.254.169.254` (`priv=True, ll=True, glob=False`), `64:ff9b::7f00:1` (`priv=False, glob=True`) |

### Краткий реестр покрытия

- **Прочитаны полностью:** `installer/Setup.cs`, `installer/Uninstall.cs`, `desktop/Program.cs`, `desktop/app.manifest`, `installer/DitooStudio.iss`, `bootstrap/launcher.py`, `bootstrap/updater.py`, `bootstrap/verify_release.py`, `bootstrap/start-*.vbs`, `*.bat`, `server.py`, `ble_manager.py`, `protocol.py`, `media_import.py`, `weather_text.py`, `diagnostics.py`, `static/app.js`, `static/index.html`, `tests/test_ditoo_studio.py`, `tools/build_ditoo_desktop.py`, `tools/publish_ditoo_release.py`, `tools/ditoo_feedback_bot.py`, `tools/ditoo_bugs.py`, `README.md`, `README.txt`, `requirements.txt`, `VERSION`, `smoke_ble.py`, `verify_live.py`.
- **Прочитаны выборочно (outline/slices):** `themes.py`, `themes_extra.py`, `themes_github.py`, `themes_glam.py`, `tmp/compile_shell.py`, `tmp/push_ditoo_github.py`.
- **Не читались:** `static/style.css`, пиксельные циклы тем, остальной репозиторий HA вне Ditoo Studio.

---

## 2. Находки (единая нумерация, ранжирование: критичность × радиус поражения)

### Must fix (9 находок)

1. **Установщик падает с `Отказано в доступе` без повтора и без точного шага в ошибке** (`apps/ditoo-studio/installer/Setup.cs:L105,L171-L173`)
   - **Цитата:**
     ```csharp
     Directory.CreateDirectory(stageDir);
     if (hadExisting) Directory.Move(installDir, backupDir);
     Directory.Move(stageDir, installDir);
     ```
   - **Что это:** создание временного каталога `.ditoo_stage_*` и атомарная активация новой версии после распаковки 2034 файлов.
   - **Проблема:** в ОС с полными правами `F` и работающим `MsMpEng`/индексатором любое временное удержание дескриптора каталога приводит к `UnauthorizedAccessException`/`IOException` на `Directory.Move(stageDir, installDir)` (или `CreateDirectory`). Исключение сразу прерывает установку, `finally` удаляет stage, а пользователь видит лишь путь `.ditoo_stage_59039f2c` без указания шага и типа ошибки. Точная причина блокировки на скриншоте без стектрейса не доказана.
   - **Минимальный фикс:** добавить один компактный helper с ограниченным повтором (3–5 попыток с задержкой 200–1000 мс) на `IOException`/`UnauthorizedAccessException` для `Directory.Move`/`Directory.CreateDirectory` (L105, L171–L172) и включать в сообщение имя шага и `ex.GetType().Name` (в интерактивном режиме тоже писать лог).
   - **Если пропустить:** интерактивная установка продолжает срываться на обычных Windows-ПК.

2. **Дыра в откате при обновлении и при свежей установке** (`apps/ditoo-studio/installer/Setup.cs:L176-L238`)
   - **Цитата:**
     ```csharp
     if (swapped && hadExisting && Directory.Exists(backupDir))
     { ... Directory.Move(backupDir, installDir); }
     catch { }
     ```
   - **Что это:** откат `Setup.cs` после подмены `installDir`, если шаг создания данных, ярлыков или записи в реестр выбросил исключение.
   - **Проблема:** при обновлении ошибка восстановления `backupDir` молча проглатывается `catch {}` — пользователь может остаться без рабочей программы и с нетронутым `.ditoo_backup_*`. При свежей установке (`hadExisting == false`) ветки отката нет вовсе — сбой на критичном шаге оставляет недоустановленную папку; при этом сбой необязательного ярлыка не должен уничтожать уже рабочую установку.
   - **Минимальный фикс:** вынести создание ярлыков/необязательной интеграции в предупреждение (best-effort) без разрушения свежей установки; при критичном сбое после `swapped` явно чистить `failedDir`/новую папку или сообщать пользователю точный путь к `backupDir`, если восстановление не удалось.
   - **Если пропустить:** неудачное обновление или сбой ярлыков может оставить пользователя с битым приложением без инструкции восстановления.

3. **Разрыв конвейера сборки и релиза (`stale exe`, пропущенные файлы, несовместимые артефакты)** (`tools/build_ditoo_desktop.py:L78-L102`, `tools/publish_ditoo_release.py:L100-L181`)
   - **Цитата:**
     ```python
     if src.exists():
         shutil.copy2(src, dst)
     ...
     if not src.exists():
         raise SystemExit(f"Missing shell binary: {src} (run tmp/compile_shell.py first)")
     ```
   - **Что это:** сборщик десктопных дистрибутивов `build_ditoo_desktop.py` и публикатор `publish_ditoo_release.py`.
   - **Проблема:** (a) `build_ditoo_desktop.py` не компилирует `Program.cs` — при правке C# оболочки он молча упакует старый `DitooStudio.exe` из `out/ditoo_desktop/shell/`; (b) `if src.exists():` молча пропускает отсутствующие файлы из `UPDATE_FILES`; (c) smoke-тест runtime (L78–L85) запускается без `-I` и может пройти за счёт системных/пользовательских пакетов; (d) запуск `publish_ditoo_release.py` без `--dry-run` стирает выходную папку `build_ditoo_desktop.py` (`shutil.rmtree(out_dir)`) и заливает другой `Portable.zip` без `runtime/` и `Setup.exe`.
   - **Минимальный фикс:** компилировать `Program.cs` прямо внутри `build_ditoo_desktop.py` (единый источник правды), падать на любом отсутствующем файле из `UPDATE_FILES`, запускать проверку импортов с `-I`, а `publish_ditoo_release.py` разделить на сборку и публикацию готовых проверенных артефактов (не пересоздавать/не удалять уже собранный релиз).
   - **Если пропустить:** исправления в `Program.cs` могут не попасть в релиз, либо публикация выложит неработающий portable-архив без `Setup.exe`.

4. **OTA-обновление зависимостей гарантированно падает на встроенном CPython 3.12** (`apps/ditoo-studio/bootstrap/updater.py:L226-L240`)
   - **Цитата:**
     ```python
     [str(uv_exe), "pip", "install", "--python", py, "-r", str(new_req)],
     ...
     [py, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(new_req)],
     ```
   - **Что это:** установка обновлённых пакетов при изменении `requirements.txt` во время OTA-обновления.
   - **Проблема:** встроенный `runtime_py312` содержит маркер `Lib\EXTERNALLY-MANAGED`, поэтому `uv pip install` без `--break-system-packages` завершается с кодом `2` (эмпирически подтверждено выше). Fallback `python -m pip` тоже без этого флага. Кроме того, `subprocess.TimeoutExpired` и `OSError` не перехватываются, обходя ветку восстановления/перезапуска старого сервера.
   - **Минимальный фикс:** передавать `--break-system-packages` при установке в `runtime/python.exe` (для обеих веток) и обернуть `subprocess.run` в `except (subprocess.SubprocessError, OSError)` с возвратом `(False, msg)` и запуском прежней версии.
   - **Если пропустить:** первое же обновление с правкой `requirements.txt` сломает автообновление и может оставить приложение без запущенного сервера.

5. **Неатомарная замена версии и сломанный `release_sequence` при откате** (`apps/ditoo-studio/bootstrap/updater.py:L325-L327,L384`)
   - **Цитата:**
     ```python
     if target_dir.exists():
         shutil.rmtree(target_dir, ignore_errors=True)
     os.replace(stage_dir, target_dir)
     ...
     "release_sequence": max(0, int(active.get("release_sequence", 1)) - 1),
     ```
   - **Что это:** активация распакованной версии в `versions/<ver>` и функция `rollback_previous`.
   - **Проблема:** на Windows при блокировке файла в `target_dir` `rmtree(..., ignore_errors=True)` удаляет папку частично, а `os.replace` падает с `PermissionError` мимо обработчика ошибок и оставляет грязный `transaction.json`. В `rollback_previous` вычисляется искусственный `seq - 1`, что смешивает текущую версию и нижнюю границу защиты от отката (`min_sequence` в `verify_manifest`).
   - **Минимальный фикс:** проверять, что `target_dir` действительно удалён (или делать rename старой папки в `.old` с ограниченным повтором) и перехватывать `OSError` с записью `last_update.json`. В `active.json` раздельно хранить `previous_sequence` и `max_seen_sequence` — при откате не уменьшать `max_seen_sequence`.
   - **Если пропустить:** повторная установка той же версии или откат при залоченном файле оставит обновление в нерабочем состоянии.

6. **Зависание `DitooStudio.exe` на 30 сек при уже запущенном `launcher.py`** (`apps/ditoo-studio/desktop/Program.cs:L328-L358`, `apps/ditoo-studio/bootstrap/launcher.py:L76-L81`)
   - **Цитата:**
     ```csharp
     string runtimeFile = Path.Combine(_stateRoot, "state", "runtime.json");
     try { if (File.Exists(runtimeFile)) File.Delete(runtimeFile); } catch { }
     ```
   - **Что это:** передача порта и `instance_id` от Python-лаунчера в C# окно через файл `state/runtime.json`.
   - **Проблема:** `Program.cs` удаляет `runtime.json` *до* запуска `launcher.py`. Если экземпляр `launcher.py` уже запущен (например через `start.bat`), новый `launcher.py` упирается в `Local\DitooStudioInstanceMutex` и завершается с кодом `0`, ничего не записав в `runtime.json`. `Program.cs` не проверяет `_launcherProc.HasExited`, ждёт 30 секунд и показывает ошибку. Дополнительно проверка здоровья парсит подстроку `"\"ready\": true"` вместо JSON.
   - **Минимальный фикс:** не удалять `runtime.json` до проверки живого экземпляра; если живой `http://127.0.0.1:<port>/api/health` отвечает (`application == "ditoo-studio"`, `ready == true`), переиспользовать его; при старте нового `launcher.py` прерывать ожидание сразу после `_launcherProc.HasExited` и разбирать JSON без поиска пробела.
   - **Если пропустить:** запуск иконки поверх работающего `start.bat` или упавшего дочернего процесса гарантированно висит 30 секунд и завершается ошибкой.

7. **Слабая проверка владения и преждевременное удаление регистрации в `Uninstall.exe`** (`apps/ditoo-studio/installer/Uninstall.cs:L50-L58,L103-L106,L115-L159`)
   - **Цитата:**
     ```csharp
     bool hasMarker = File.Exists(Path.Combine(appDir, ".ditoo_install_marker")) || File.Exists(Path.Combine(appDir, "DitooStudio.exe"));
     bool isSafeOwned = hasMarker && !overlapsData && (matchesReg || Path.GetFileName(appDir).Equals("DitooStudio", StringComparison.OrdinalIgnoreCase));
     ```
   - **Что это:** проверка безопасности папки перед удалением, снятие ярлыков/реестра и запуск асинхронного удаления PowerShell.
   - **Проблема:** (a) старая/портативная копия в папке с именем `DitooStudio` проходит `isSafeOwned` и **удаляет общие ярлыки, автозапуск и запись Uninstall текущей установленной копии** (L115–L140), а также рекурсивно сносит пользовательские файлы; (b) `Uninstall.cs` вызывает `--exit` (L50–L58) *до* проверки владения; (c) ключ Uninstall удаляется и показывается диалог `"удалён"` *до* проверки, что `powershell.exe` вообще запустился (`catch {}` на L159 скрывает сбой → неудалимая «призрачная» установка); (d) `Directory.Delete(smDir, true)` (L125) снесёт чужие ярлыки в папке `Start Menu\Programs\Ditoo Studio`.
   - **Минимальный фикс:** проверять владение и пути *до* `--exit`; разделять владение локальной папкой и общей регистрацией Windows (удалять ярлыки/Run/Uninstall только при `matchesReg`); требовать `.ditoo_install_marker` (без fallback по имени `DitooStudio.exe`); удалять ключ Uninstall только после успешного запуска cleanup-хелпера (или сначала синхронно удалить payload, оставив PowerShell только самоудаление `Uninstall.exe`); в меню «Пуск» удалять только свои `.lnk`, а папку — если она пуста.
   - **Если пропустить:** удаление старой копии сломает ярлыки и регистрацию актуальной установки, а запрет PowerShell оставит неудаляемый мусор.

8. **Скрипты восстановления и запуска игнорируют встроенный `runtime\python.exe`** (`apps/ditoo-studio/repair.bat:L7-L11`, `start.bat:L7-L20`, `update.bat:L7-L10`, `autostart-enable.bat:L6`, `bootstrap/start-*.vbs`)
   - **Цитата:**
     ```bat
     set "PY=%APP_DIR%.venv\Scripts\python.exe"
     if not exist "%PY%" (
       set "PY=python"
     )
     ```
   - **Что это:** вспомогательные скрипты запуска, обновления, автозапуска и аварийного восстановления (`repair.bat`).
   - **Проблема:** десктопная и portable-сборки кладут Python в `runtime\python.exe`, а `.venv` там отсутствует. На чистом ПК жены без системного Python запуск `repair.bat` или `update.bat` упадёт с ошибкой поиска `python`.
   - **Минимальный фикс:** во всех поставляемых `.bat`/`.vbs` выбирать `%APP_DIR%runtime\python.exe` → `.venv\Scripts\python.exe` → `python` (а если ни один не найден — выводить понятное сообщение и `exit /b 1`).
   - **Если пропустить:** при сбое основного окна кнопка/скрипт восстановления `repair.bat` не запустится.

9. **Гонка потери данных (lost-update) в `tickets.json` между ботом и CLI по SMB** (`tools/ditoo_bugs.py:L21-L24,L69-L77`, `tools/ditoo_feedback_bot.py:L114-L122,L232-L238`)
   - **Цитата:**
     ```python
     tmp = path.with_suffix(".tmp")
     tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
     tmp.replace(path)
     ```
   - **Что это:** одновременное хранение заявок `@Divolesyabot` (контейнер HA OS) и их закрытие из `tools/ditoo_bugs.py` (Windows по SMB).
   - **Проблема:** оба процесса выполняют read-modify-write одного файла `tickets.json` без межпроцессной блокировки и с фиксированным именем `.tmp`. Если бот запишет новую заявку между чтением и `replace` в `ditoo_bugs.py` (или наоборот), одно из обновлений бесследно сотрётся; одновременные записи столкнутся на одном `.tmp`. (Внутренний `_lock` в боте защищает только один процесс, а POSIX-локи над SMB ненадёжны.)
   - **Минимальный фикс:** хранить каждую заявку отдельным файлом `tickets/<id>.json` (уникальный `.tmp.<pid>.<uuid>` + `os.replace`) — с однократной миграцией и бэкапом старого `tickets.json`. Обязательно обновить **оба** писателя одновременно.
   - **Если пропустить:** реальные баг-репорты или статусы «готово» могут молча потеряться при одновременной работе.

### Should fix (7 находок)

10. **Несогласованная CSRF-проверка и чтение загрузки без лимита до `upload.read()`** (`apps/ditoo-studio/server.py:L534-L718,L652,L814-L820`)
    - **Цитата:**
      ```python
      if not _check_origin(req):
          return JSONResponse({"error": "Forbidden origin"}, status_code=403)
      ...
      raw = await upload.read()
      ```
    - **Что это:** защита мутирующих маршрутов локального API (`POST`/`DELETE`) и загрузка пользовательских изображений.
    - **Проблема:** 13 из 18 изменяющих маршрутов (включая `DELETE /api/media/{id}`, `POST /api/media`, `POST /api/settings`, `POST /api/theme`) не передают `require_csrf=True`, хотя `static/app.js:L52` уже отправляет `X-Ditoo-Token` на каждый запрос. На `POST /api/media` вызов `await upload.read()` читает весь файл в память до проверки `MAX_UPLOAD_BYTES` (8 МБ). *(Примечание: `::ffff:*` SSRF в Python 3.12 **закрыт** стандартной библиотекой — см. п. 5.)*
    - **Минимальный фикс:** включить `require_csrf=True` на всех мутирующих маршрутах и ограничить размер чтения файла чанками до 8 МБ (возврат `413 Payload Too Large`); дополнительно проверять `ip.is_global` (вместо только списка флагов) в `_resolve_public_ip`, чтобы закрыть `64:ff9b::/96` на NAT64-сетях.
    - **Если пропустить:** неконсистентная защита API и риск всплеска памяти при случайной загрузке огромного файла.

11. **Спам BLE каждые 5 сек при пустом плейлисте, утечка `_reply_waiters` и HTTP 500 на `BleakError`** (`apps/ditoo-studio/server.py:L233-L245`, `apps/ditoo-studio/ble_manager.py:L162,L265-L277`)
    - **Цитата:**
      ```python
      if not ids:
          ...
          return await self._push_frames(fn())
      now = time.time()
      interval = max(10, int(self.settings.playlist_interval_sec))
      ```
    - **Что это:** планировщик плейлиста и запрос версии прошивки по BLE.
    - **Проблема:** при пустом плейлисте проверка `interval` стоит *ниже* `if not ids:`, поэтому каждые 5 секунд на колонку уходит новая анимация. В `_query_firmware_locked` при таймауте/ошибке `fut` не удаляется из `_reply_waiters` до `_close_client()`. При обрыве связи между проверкой `connected` и `_send_locked` необработанный `BleakError` превращается в HTTP 500.
    - **Минимальный фикс:** перенести проверку `interval` в начало `_advance_playlist`; удалять `(op, fut)` из `_reply_waiters` в `finally`; добавить один обработчик `BleakError` на уровне Starlette → `503`.
    - **Если пропустить:** лишние пересылки по BLE раз в 5 сек, «грязные» 500 при штатном отключении колонки и накопление зависших waiters при сбоях.

12. **Баги жизненного цикла `Program.cs` и ключей автозапуска** (`apps/ditoo-studio/desktop/Program.cs:L114,L382-L413,L502-L515`, `apps/ditoo-studio/server.py:L386`)
    - **Цитата:**
      ```csharp
      else if (a == "--port" && i + 1 < args.Length) int.TryParse(args[++i], out preferredPort);
      ...
      using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
      ```
    - **Что это:** разбор аргумента `--port`, асинхронная инициализация WebView2 и переключатель автозапуска Windows.
    - **Проблема:** нечисловой `--port abc` затирает `preferredPort = 18787` значением `0`; в `async void InitWebViewOrFallback` после `await` нет проверки `_forceExit || IsDisposed` (гонка при быстром закрытии во время старта); `OpenSubKey`/`winreg.OpenKey` падают, если ветка `HKCU\...\Run` ещё не создана.
    - **Минимальный фикс:** разбирать `--port` во временную переменную `int p` (`p > 0`); проверять `if (_forceExit || IsDisposed) return;` после каждого `await`; использовать `CreateSubKey` / `winreg.CreateKeyEx` при включении автозапуска и тихо возвращать `false`/`ok` при отсутствии ключа во время выключения.
    - **Если пропустить:** редкий краш при быстром выходе, сбой автозапуска на свежей учётке Windows и случайный порт при опечатке в `--port`.

13. **Блокирующие операции, `app = create_app()` при импорте и невалидные `int`/JSON → 500** (`apps/ditoo-studio/server.py:L544-L640,L654,L727,L864`)
    - **Цитата:**
      ```python
      entry = ctrl.library.add(raw, getattr(upload, "filename", "upload.gif") or "upload.gif")
      ...
      app = create_app()
      ```
    - **Что это:** обработка загрузок Pillow, валидация тел запросов и инициализация Starlette-приложения.
    - **Проблема:** синхронный `library.add()` вызывается прямо в async-хендлере; `app = create_app()` на уровне модуля при импорте в тестах/скриптах инициализирует `MediaLibrary(DATA_DIR)` и может досеивать GIF в живую папку данных; `await req.json()` и `int()` вне `api_slot`/`api_hardware` отдают 500 на битый ввод.
    - **Минимальный фикс:** вынести `library.add()` в `asyncio.to_thread`, создавать `app` через `uvicorn` factory или внутри `if __name__ == "__main__":`, добавить короткий helper `_json_dict(req)` с возвратом 400 на ошибку парсинга/`int()`.
    - **Если пропустить:** импорт `server.py` имеет побочный эффект на живые данные, а битый JSON даёт 500 вместо 400.

14. **Дефекты UI установщика и превью веб-панели** (`apps/ditoo-studio/installer/Setup.cs:L283-L287,L344,L360-L366`, `apps/ditoo-studio/static/app.js:L164`)
    - **Цитата:**
      ```csharp
      Text = "Панель с темами, гифками Bratz & Sailor Moon и треем для Divoom Ditoo Pro.\nПапка: " + _installDir,
      ```
      ```javascript
      if (st.preview && st.preview.length > 0 && st.preview.length !== previewFrames.length) {
      ```
    - **Что это:** подзаголовок и состояние чекбоксов в `SetupForm`, а также автообновление 16×16 превью в браузере/WebView2.
    - **Проблема:** WinForms трактует `&` как мнемонику и рисует `"Bratz  Sailor Moon"`, длинный путь обрезается; при ошибке установки чекбоксы остаются навсегда отключёнными. В `app.js` условие `!== previewFrames.length` не обновляет превью при смене на другую анимацию с тем же числом кадров.
    - **Минимальный фикс:** задать `UseMnemonic = false`, увеличить высоту `sub` на 12 px, возвращать `Enabled = true` в `catch`; в `app.js` сравнивать `active_id` + `preview[0][0]` (или короткий отпечаток), а не только длину массива.
    - **Если пропустить:** косметические баги в мастере установки и «застрявшее» старое превью в панели.

15. **Лимит распаковки по заголовку ZIP и необработанные ошибки в `ditoo_bugs.py`** (`apps/ditoo-studio/bootstrap/verify_release.py:L142-L152`, `tools/ditoo_bugs.py:L15-L18,L77-L81`)
    - **Цитата:**
      ```python
      total_bytes += info.file_size
      if total_bytes > MAX_EXTRACTED_BYTES:
      ```
    - **Что это:** защита от zip-бомбы при распаковке OTA-архива и CLI для работы с заявками.
    - **Проблема:** `safe_extract_zip` проверяет `info.file_size` из заголовка архива, а не фактически распакованные байты (смягчено подписью Ed25519). В `tools/ditoo_bugs.py` повреждённый JSON или сетевой сбой Telegram в ветке `done` валит скрипт необработанным исключением (уже после сохранения статуса в файл). При будущих правках логирования важно не печатать URL с токеном бота.
    - **Минимальный фикс:** считать реальные записанные байты внутри цикла копирования `safe_extract_zip`; в `ditoo_bugs.py` ловить `JSONDecodeError`/`OSError` с понятным сообщением (не перезаписывая повреждённый файл) и отдельно отчитываться о закрытии заявки и доставке уведомления в Telegram.
    - **Если пропустить:** ослабленный защитный рубеж при распаковке и неинформативные падения CLI при сбоях сети/SMB.

16. **Нет целевых регрессионных тестов на ключевые сценарии отказоустойчивости** (`apps/ditoo-studio/tests/test_ditoo_studio.py:L1-L268`)
    - **Цитата:** *(покрыты 8 smoke-тестов API/протокола/верификации; отсутствуют тесты установщика, удаления, updater pip, плейлиста и сборки).*
    - **Что это:** набор автотестов проекта.
    - **Проблема:** ни один из сбоев P0 (повтор/откат `Setup.cs`, multi-copy `Uninstall.exe`, `updater.py` с `EXTERNALLY-MANAGED` Python, 5-сек цикл пустого плейлиста, `BleakError` → 503, запуск `runtime\python.exe -I`) не ловится тестами.
    - **Минимальный фикс:** добавлять по 1 целевому тесту вместе с каждым исправлением в фазах P0 и P1 (не в конце «на потом»).
    - **Если пропустить:** те же регрессии вернутся в следующем релизе.

### Nice to have (1 сводная Lean-находка)

17. **Мёртвый код, устаревшие ярлыки и дублирование хелперов** (`installer/DitooStudio.iss`, `media_import.py:L24-L47`, `diagnostics.py:L241-L244`, `protocol.py:L31-L43`, `bootstrap/launcher.py:L215-L234`, `themes*.py`, `smoke_ble.py`, `static/index.html:L16,L41,L91`)
    - **Цитата:**
      ```python
      class MediaItem:  # media_import.py:24 — 0 ссылок вне определения
      def requirements_hash(path: Path) -> str:  # diagnostics.py:241 — 0 ссылок
      ```
    - **Что это:** неиспользуемые файлы/классы/функции и копии (проверено grep по `apps/ditoo-studio` и `tools`).
    - **Проблема:** `installer/DitooStudio.iss` (90 строк) не используется; `MediaItem` (24 стр.), `requirements_hash` (4 стр.), 4 константы `OP_HOUR24`/`OP_GET_STATE`/`OP_USER_GIF`/`OP_NOTIFICATION_SOUND` (4 стр.) нигде не вызываются; `_create_desktop_shortcut` (20 стр.) создаёт старый VBS-ярлык; в `index.html` зашиты старые заглушки `v1.0.0` и `24` темы; `Canvas` продублирован 4 раза в `themes*.py`, а парсер протокола — в `smoke_ble.py`.
    - **Минимальный фикс:** после стабилизации `v1.4.1` отдельным шагом удалить мёртвый код (≈138 строк) и при желании объединить `Canvas` (≈100–180 строк) — **не трогать** `ALLOWED_HOSTS`/`DITOO_GAMES` в стабилизационном релизе.
    - **Если пропустить:** лишний код мешает чтению, но прод не ломает.

---

## 3. Shortcut debt (`ponytail-debt`)

Скан по всему дереву (`apps/ditoo-studio`, `tools`, `c:\Users\user\HA`) для маркеров `(#|//|/[*]) ?(shortcut|ponytail):`:

**No shortcut debt. Clean ledger.**  
`0 markers, 0 with no trigger.` *(Единственное текстовое совпадение без маркера комментария — имя CLI-флага `if args.create_shortcut:` в `apps/ditoo-studio/bootstrap/launcher.py:243`, к техдолгу не относится.)*

---

## 4. Пошаговый план улучшений

> Порядок скорректирован по итогам 2-раундового Совета 3 (`super`): сначала единый не-stale конвейер сборки, затем установка/удаление и обновление с тестами **внутри каждого шага**, параллельно — исправление гонки SMB-заявок, и только потом P1/P2.

### Фаза P0 — Блокеры релиза и целостность данных

- [x] **Шаг 0.0 — Единый конвейер сборки и smoke-тест `-I`** (закрывает #3, часть #16)
  - **Файлы:** `tools/build_ditoo_desktop.py`, `tools/publish_ditoo_release.py`.
  - **Изменение:** компилировать `Program.cs` внутри `build_ditoo_desktop.py` (убрать зависимость от ручного `tmp/compile_shell.py`), падать при отсутствии любого файла `UPDATE_FILES`, запускать проверку импортов runtime с `-I`, отделить загрузку готовых проверенных артефактов в `publish_ditoo_release.py` (без `rmtree` уже собранного релиза).
  - **Проверка:** изменить комментарий в `Program.cs`, запустить `build_ditoo_desktop.py` и убедиться, что `DitooStudio.exe` пересобран и хэш изменился; запустить `publish` в dry-run — хэши 5 артефактов не меняются.
  - **Риск/откат:** низкий; при сбое остаётся прошлый `out/ditoo_releases/v1.4.0`. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 0.1 — Исправление `Setup.cs` и `Uninstall.cs`** (закрывает #1, #2, #7, UI #14, часть #16)
  - **Файлы:** `apps/ditoo-studio/installer/Setup.cs`, `apps/ditoo-studio/installer/Uninstall.cs`.
  - **Изменение:**
    - `Setup.cs`: узкий helper повтора (3–5 попыток, 200–1000 мс) для `IOException`/`UnauthorizedAccessException` на `CreateDirectory`/`Directory.Move` + шаг и тип исключения в диалоге; ярлыки как best-effort с предупреждением; при критичном сбое после `swapped` — удаление новой папки или сообщение с путём `backupDir`; `UseMnemonic = false` и возврат `Enabled` чекбоксам при ошибке.
    - `Uninstall.cs`: проверять владение и пути *до* `--exit`; разделять локальное владение и общую регистрацию (`matchesReg`); требовать `.ditoo_install_marker`; удалять только свои `.lnk` в меню «Пуск»; снимать ключ Uninstall только после успешного запуска cleanup-хелпера (или синхронно удалять payload до самоудаления `Uninstall.exe`).
  - **Проверка:** тест на свежую установку, обновление, симулированный отказ ярлыка и удаление старой копии при зарегистрированной второй копии (общие ярлыки/реестр новой копии должны сохраниться).
  - **Риск/откат:** средний (затрагивает реестр/папки); тестировать с `--dir` в тестовой папке и проверять резервную копию до релиза. **Сложность:** `M` (2–3 ч).

- [x] **Шаг 0.2 — Handshake `Program.cs` ↔ `launcher.py` и `runtime\python.exe` в скриптах** (закрывает #6, #8, часть #12)
  - **Файлы:** `apps/ditoo-studio/desktop/Program.cs`, `apps/ditoo-studio/bootstrap/launcher.py`, `repair.bat`, `start.bat`, `update.bat`, `autostart-enable.bat`, `bootstrap/start-*.vbs`.
  - **Изменение:** не стирать `runtime.json` вслепую — переиспользовать живой `/api/health` (`application=="ditoo-studio"`, `ready==true`, парсить JSON); выходить из ожидания сразу при `_launcherProc.HasExited`; исправить `--port` `TryParse`, добавить проверку `_forceExit || IsDisposed` после `await` в `InitWebViewOrFallback`, использовать `CreateSubKey` для `HKCU\...\Run`; во всех `.bat`/`.vbs` поставить приоритет `runtime\python.exe` → `.venv` → `python`.
  - **Проверка:** запустить `start.bat`, затем `DitooStudio.exe` (должен мгновенно подцепиться без 30с зависания); проверить `repair.bat` при временно недоступном системном `python` в `PATH`.
  - **Риск/откат:** низкий; откат — возврат предыдущего релиза. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 0.3 — Безопасное обновление зависимостей и последовательность отката** (закрывает #4, #5, часть #16)
  - **Файлы:** `apps/ditoo-studio/bootstrap/updater.py`.
  - **Изменение:** добавить `--break-system-packages` при установке в `runtime/python.exe` (в обе ветки: `uv` и `pip`), ловить `(subprocess.SubprocessError, OSError)` с запуском прежней версии; выполнять замену `target_dir` с проверкой/повтором и обработкой `OSError`; хранить `previous_sequence` и `max_seen_sequence` раздельно и не занижать пол защиты от отката.
  - **Проверка:** `pytest` с фейковым `requirements.txt` и симуляцией `TimeoutExpired` + реальный `uv pip install --dry-run` на `runtime_py312` (`exit 0`).
  - **Риск/откат:** средний; проверяется в `tmp_path` до публикации. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 0.4 — Независимый трек: устранить SMB-гонку заявок** (закрывает #9; код и тесты готовы, HA-аддон `local_ditoo_feedback_bot` обновлён до `v1.0.1` и запущен `started`)
  - **Файлы:** `tools/ditoo_feedback_bot.py`, `tools/ditoo_bugs.py`.
  - **Изменение:** перевести хранение на `tickets/<id>.json` (уникальный `.tmp.<pid>.<uuid>` + `os.replace`) с однократной миграцией и бэкапом `tickets.json.bak`; обновить **оба** писателя и передеплоить HA-аддон `local_ditoo_feedback_bot`.
  - **Проверка:** параллельный стресс-тест 2 процессов (20 записей одновременно) — 0 потерянных заявок; после деплоя проверить `ditoo_bugs.py list` и `/my` в боте.
  - **Риск/откат:** средний (данные заявок); сохранить бэкап `tickets.json.bak` до подтверждения миграции. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 0.5 — Выпуск и приёмка `v1.4.1` (`seq=6`)** (закрывает приёмку P0)
  - **Файлы:** `apps/ditoo-studio/VERSION`, `README.txt`, `tmp/push_ditoo_github.py`.
  - **Изменение:** прогнать `pytest`, собрать `v1.4.1` через единый `build_ditoo_desktop.py`, проверить установку/запуск/удаление артефакта `DitooStudio-Setup-v1.4.1.exe` и `Portable.zip`, затем опубликовать на GitHub (уже без пересборки).
  - **Проверка:** `pytest` exit 0, `verify_portable`, ручная установка `Setup.exe` без ошибки `Отказано в доступе`, проверка подзаголовка `"Bratz & Sailor Moon"`.
  - **Риск/откат:** низкий (старый тег `v1.4.0` остаётся в GitHub Releases). **Сложность:** `S` (<30 мин).

### Фаза P1 — Надёжность API, BLE, UI и тесты

- [x] **Шаг 1.1 — CSRF, лимит загрузки, NAT64, интервал плейлиста, BLE waiters и `BleakError`** (закрывает #10, #11, часть #12)
  - **Файлы:** `apps/ditoo-studio/server.py`, `apps/ditoo-studio/ble_manager.py`.
  - **Изменение:** `require_csrf=True` на всех 18 мутирующих маршрутах; потоковое чтение upload с лимитом 8 МБ (`413`); `ip.is_global` в `_resolve_public_ip`; `interval` перед `if not ids:` в `_advance_playlist`; удаление waiter в `finally`; один exception handler `BleakError` → `503`; `CreateKeyEx` в `_set_autostart`.
  - **Проверка:** целевые тесты в `test_ditoo_studio.py` (403 без токена, 413 на >8 МБ, пустой плейлист не спамит, `BleakError` → 503).
  - **Риск/откат:** низкий. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 1.2 — Async `library.add`, lazy `app`, валидация JSON/int, превью и мелкий hardening** (закрывает #13, #14, #15)
  - **Файлы:** `apps/ditoo-studio/server.py`, `static/app.js`, `bootstrap/verify_release.py`, `tools/ditoo_bugs.py`.
  - **Изменение:** `asyncio.to_thread(ctrl.library.add, ...)`; убрать побочный `app = create_app()` при импорте (только `__main__` или factory); единый `_json_dict(req)` → 400; фикс сравнения превью в `app.js`; реальный счётчик распакованных байт в `safe_extract_zip`; дружелюбные ошибки JSON/Telegram в `ditoo_bugs.py`.
  - **Проверка:** `pytest` exit 0 + проверка импорта `server` без создания файлов в `DATA_DIR`.
  - **Риск/откат:** низкий. **Сложность:** `M` (1–2 ч).

- [x] **Шаг 1.3 — Добивка регрессионных тестов** (закрывает оставшуюся часть #16)
  - **Файлы:** `apps/ditoo-studio/tests/test_ditoo_studio.py`.
  - **Изменение:** убедиться, что все тесты из шагов 0.1–1.2 стабильно проходят локально без физической колонки и без сети.
  - **Проверка:** `python -X utf8 -m pytest apps/ditoo-studio/tests/test_ditoo_studio.py -v` → exit 0.
  - **Риск/откат:** нулевой. **Сложность:** `S` (<30 мин).

### Фаза P2 — Упрощение и чистка (Lean, строго после релиза `v1.4.1`)

- [x] **Шаг 2.1 — Удаление мёртвого кода и безопасная дедупликация** (закрывает #17)
  - **Файлы:** `installer/DitooStudio.iss`, `media_import.py`, `diagnostics.py`, `protocol.py`, `bootstrap/launcher.py`, `static/index.html`, опционально `themes*.py` и `smoke_ble.py`.
  - **Изменение:** удалить `DitooStudio.iss`, `MediaItem`, `requirements_hash`, 4 неиспользуемые константы `OP_*`, старый VBS `_create_desktop_shortcut`; поправить заглушки `v1.0.0`/`24` в `index.html`; по желанию вынести общий `Canvas`. Не трогать `ALLOWED_HOSTS`/`DITOO_GAMES`.
  - **Проверка:** grep подтверждает 0 ссылок + `pytest` exit 0.
  - **Риск/откат:** низкий (отдельный PR после `v1.4.1`). **Сложность:** `S`–`M` (0.5–1 ч).

---

## 5. Итог

- **Статус аудита:** **`NEEDS FIXES`** (есть подтверждённые блокеры установки, сборки, OTA и SMB-гонки).
- **Вердикт:** начать с Шага `0.0` (единый конвейер сборки без stale exe), затем закрыть `0.1` (`Setup.cs`/`Uninstall.cs` — активная ошибка установки со скриншота и безопасность удаления) и `0.2–0.4`, после чего выпустить `v1.4.1`.
- **Lean:** `−138+ строк` мёртвого кода (`−0 зависимостей`; дополнительно ~100–180 строк дублей `Canvas`/`smoke_ble` по желанию).
- **Не проверено:** `static/style.css`; тела пиксельных генераторов внутри `themes*.py`; установка/удаление на чистой Windows VM без системного Python; живое подключение к ПК жены; несвязанные файлы Home Assistant за пределами Ditoo Studio; точный стектрейс ошибки `.ditoo_stage_59039f2c` (не сохранился, т.к. интерактивный режим не пишет лог).

### Статус советов Smart Flagship v5.3

*(Без `:8045`, `with_scout=False`, `with_auditor=False`, только абсолютные `context_files`, без секретов.)*

| Запуск | Пресет / фокус | Статус | Фактические модели (`attempted_chain`) | DEGRADED |
|---|---|---|---|---|
| 1A (широкий) | `heavy` — installer/desktop/launcher/updater | `INCOMPLETE` | `deepseek-v4.1-flash` (fallback `astra`/`minimax`), `glm`/`kimi` TIMEOUT | **Да** (не принят как единственный источник) |
| 1B (широкий) | `flagship` — ble/server/verify | `INCOMPLETE` | `deepseek-v4.1-flash` (fallback `astra`/`glm`), `kimi` TIMEOUT | **Да** (перепроверено кодом и повтором) |
| 2 | `flagship` — Uninstall/build/publish/bat | `COMPLETE` | `gpt-6.3-astra`, `kimi-k3`, `deepseek-v4.1-flash` (fallback `glm`) | Частично (`glm` fallback; `astra`+`kimi` ОК) |
| **Retry 1 (суженный)** | `flagship` — `Setup.cs` + `updater.py` | **`COMPLETE`** | **`gpt-6.3-astra`, `glm-5.4`, `kimi-k3`** | **Нет** |
| **Retry 2 (суженный)** | `flagship` — `server.py` + `verify_release.py` + `ditoo_bugs.py` | **`COMPLETE`** | **`gpt-6.3-astra`, `glm-5.4`, `kimi-k3`** | **Нет** |
| **Совет 3 (план, 2 раунда)** | `super` — кросс-критика Must Fix и фаз | **`COMPLETE`** | R1: `gpt-6.1-sol`, `kimi-k3`, `deepseek-v4.1-flash` (fallback `glm`); R2: **`gpt-6.3-astra`** | Частично (только `glm` в R1) |

- **Принято от советов:** повтор/ошибки `Setup.cs`, разделение необязательных ярлыков и критичного отката, ownership/sync-порядок `Uninstall.cs`, единая сборка + `-I` smoke-тест, `updater.py` (`--break-system-packages` — подтверждён локальным `exit 2`, `TimeoutExpired`, `max_seen_sequence`), перенос шага `0.0` вперёд и тестов в фазу P0, отказ от избыточного 8×-ретрая и полной транзакционной машины в `Uninstall.cs`, вынесение SMB-гонки в отдельный трек (`per-ticket` файлы).
- **Отклонено как ложные срабатывания (перепроверено руками):** `except TimeoutError` (на Python 3.12 это алиас `asyncio.TimeoutError`); `refresh_weather` как блокировка loop (уже обёрнут в `asyncio.to_thread` на `server.py:126`); обход `::ffff:127.0.0.1` в `_resolve_public_ip` (эмпирически `is_private=True` в Python 3.12); жёсткий запрет порта 443 (ломает кастомные порты); претензия, что `Portable.zip` обязан содержать `Setup.exe`; `token in URL` в `ditoo_bugs.py` как самостоятельная уязвимость (это контракт Telegram Bot API, важно лишь не логировать URL).
