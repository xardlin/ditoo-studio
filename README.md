<div align="center">
  <img src="docs/assets/ditoo-studio-avatar.png" alt="Ditoo Studio" width="128" height="128" />
  <h1>Ditoo Studio ✨</h1>
  <p><strong>Живые темы, кастомные часы, GIF-плейлисты и погода для Divoom Ditoo Pro прямо с Windows.</strong></p>
  <p>
    <a href="https://github.com/xardlin/ditoo-studio/releases/latest"><img alt="Latest Release" src="https://img.shields.io/github/v/release/xardlin/ditoo-studio?color=ff80bd&label=Release" /></a>
    <a href="LICENSE"><img alt="License MIT" src="https://img.shields.io/badge/License-MIT-7debd8.svg" /></a>
    <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20BLE-2a1d3d" />
    <a href="https://t.me/Divolesyabot"><img alt="Telegram Bot" src="https://img.shields.io/badge/Telegram-%40Divolesyabot-26A5E4?logo=telegram" /></a>
  </p>
  <p>
    <a href="https://github.com/xardlin/ditoo-studio/releases/latest"><strong>Скачать релиз</strong></a> ·
    <a href="#возможности">Возможности</a> ·
    <a href="#установка-на-windows">Установка</a> ·
    <a href="#обновления-и-восстановление">Обновления</a> ·
    <a href="https://t.me/Divolesyabot">Сообщить о баге / идея</a>
  </p>
</div>

---

## Возможности

- **10 живых анимированных тем 16×16** — Сакура, Котик, Камин, Сердечко, Звёздная ночь, Утренний кофе, Аквариум, Закат, Дождь, Снегопад + сцена по погоде.
- **4 стиля кастомных часов 16×16** (Пастель, Неон, Ретро, Минимал) с живой погодой через Open-Meteo (без API-ключей) + переключение на встроенные часы Divoom.
- **Свои GIF / PNG / JPG / WebP** — загрузка перетаскиванием, автообрезка в 16×16, сохранение в `data/` и плейлист с автосменой.
- **Русская бегущая строка** с выбором цвета, **ночник**, **эквалайзер**, **таймер Pomodoro** и управление подсветкой клавиш.
- **Автояркость по времени суток** (день / вечер / ночь) и автоматическое переподключение к `DitooPro-Light` при выключении/включении колонки.
- **Обновления в 1 клик с подписью Ed25519** и автооткатом, если новая версия не запустилась.
- **Обратная связь в Telegram** — **[@Divolesyabot](https://t.me/Divolesyabot)**: можно присылать баги, скриншоты, файлы диагностики и идеи новых тем.

---

## Установка на Windows

1. Скачайте **`DitooStudio-vX.Y.Z-Windows-Portable.zip`** из [Releases](https://github.com/xardlin/ditoo-studio/releases/latest) и распакуйте в любую папку.
2. Вставьте Bluetooth-свисток (BT 4.0+ / BLE), включите **Ditoo Pro** и закройте приложение Divoom на телефоне.
3. Запустите **`install.bat`** (портативный `uv.exe` уже внутри — ставить Python вручную не нужно).
4. Запустите **`start.bat`** — откроется панель управления в браузере.
5. По желанию: **`autostart-enable.bat`** (тихий запуск вместе с Windows без прав администратора).

---

## Обновления и восстановление

- При выходе новой версии вверху панели появляется плашка **«✨ Доступно обновление — Обновить»**. Все ваши GIF-файлы и настройки лежат отдельно в `data/` и не затираются.
- Все обновления проверяются криптографической подписью **Ed25519** перед распаковкой и запускаются с проверкой `/api/health` и автоматическим откатом.
- Если панель не открывается, запустите **`repair.bat`** — доступно меню из 4 пунктов (откат на прошлую версию без интернета, обновление с GitHub, обновление из `.zip`, сохранение диагностики).
- **Если нашли баг или хотите новую тему:** нажмите в панели **«📋 Скопировать диагностику»** и отправьте в **[@Divolesyabot](https://t.me/Divolesyabot)** (можно со скриншотом!).

---

## Протокол и благодарности

BLE-протокол `DitooPro-Light` (`49535343-fe7d-4ae5-8fa9-9fafd205e455`) основан на документации [ditoo-pro-controller](https://github.com/gideontigelaar/ditoo-pro-controller) (MIT).
