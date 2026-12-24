const $ = (id) => document.getElementById(id);

let previewFrames = [];
let previewDelay = 200;
let previewIdx = 0;
let previewTimer = null;
let previewSig = "";
let themesCache = [];

function toast(msg, ms = 2200) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, ms);
}

function drawMatrix(canvas, colors) {
  if (!canvas || !colors || colors.length < 256) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const cell = w / 16;
  const pad = Math.max(0.5, cell * 0.09);
  ctx.fillStyle = "#08060d";
  ctx.fillRect(0, 0, w, w);
  for (let i = 0; i < 256; i++) {
    const x = (i % 16) * cell;
    const y = Math.floor(i / 16) * cell;
    ctx.fillStyle = colors[i] || "#000";
    ctx.fillRect(x + pad, y + pad, cell - pad * 2, cell - pad * 2);
  }
}

function setPreview(frames, delayMs) {
  previewFrames = frames || [];
  previewSig = JSON.stringify(previewFrames);
  previewDelay = Math.max(80, delayMs || 200);
  previewIdx = 0;
  clearInterval(previewTimer);
  if (previewFrames.length === 0) return;
  drawMatrix($("previewCanvas"), previewFrames[0]);
  if (previewFrames.length > 1) {
    previewTimer = setInterval(() => {
      previewIdx = (previewIdx + 1) % previewFrames.length;
      drawMatrix($("previewCanvas"), previewFrames[previewIdx]);
    }, previewDelay);
  }
}

const CSRF = document.querySelector('meta[name="ditoo-csrf"]')?.content || "";

async function api(url, opts = {}) {
  const baseHeaders = opts.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  if (CSRF) baseHeaders["X-Ditoo-Token"] = CSRF;
  const res = await fetch(url, {
    ...opts,
    headers: { ...baseHeaders, ...(opts.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

let currentCat = "all";
let themeQuery = "";
let favoriteThemes = new Set();
let favoriteSig = "";
let activeThemeId = "";
let lastActiveSig = "";

function describeActiveState(s) {
  const mode = s.active_mode || "";
  const id = s.active_id || "";
  if (mode === "theme") {
    const t = themesCache.find((item) => item.id === id);
    return t ? `${t.emoji} ${t.title}` : (id ? `Тема: ${id}` : "Живая тема");
  }
  if (mode === "theme_mix") return "🔀 Микс живых тем";
  if (mode === "weather") return "🌤️ Сцена по погоде";
  if (mode === "playlist") return "▶ Плейлист";
  if (mode === "clock") return "🕰️ Часы";
  if (mode === "text") return "✍️ Бегущая строка";
  if (mode === "media") return "🖼️ Свой GIF";
  if (mode === "paint") return "🎨 Мой рисунок";
  if (mode === "cloud") return "☁️ Родные гифки";
  if (mode === "custom_channel") return "🖼️ Мои слоты";
  if (mode === "slot") return id ? `💾 Слот памяти ${Number(id) + 1}` : "💾 Слот памяти";
  if (mode === "vj") return "🎬 VJ-эффект";
  if (mode === "off") return "🌙 Экран выкл";
  if (mode === "keep") return "Готово";
  return id || "Готово";
}

function syncThemeActiveCards() {
  document.querySelectorAll("#themesGrid .theme-card").forEach((el) => {
    el.classList.toggle("active", Boolean(activeThemeId) && el.dataset.id === activeThemeId);
  });
}

function updateFavButtonState(btn, theme) {
  const isFav = favoriteThemes.has(theme.id);
  btn.classList.toggle("is-fav", isFav);
  btn.textContent = isFav ? "★" : "☆";
  btn.setAttribute("aria-pressed", String(isFav));
  btn.setAttribute("aria-label", isFav ? `Убрать «${theme.title}» из избранного` : `Добавить «${theme.title}» в избранное`);
  btn.title = isFav ? "Убрать из избранного" : "В избранное";
}

function syncThemeFavoriteButtons() {
  document.querySelectorAll("#themesGrid .theme-fav-btn").forEach((btn) => {
    const t = themesCache.find((item) => item.id === btn.dataset.id);
    if (t) updateFavButtonState(btn, t);
  });
}

async function applyTheme(t) {
  try {
    await api("/api/theme", { method: "POST", body: JSON.stringify({ id: t.id }) });
    activeThemeId = t.id;
    lastActiveSig = `theme:${t.id}`;
    syncThemeActiveCards();
    $("activeLabel").textContent = `${t.emoji} ${t.title}`;
    setPreview(t.preview, t.delay_ms);
    toast(`Тема: ${t.title}`);
    refreshStatus();
  } catch (e) { toast(e.message); }
}

async function toggleThemeFavorite(t, btn) {
  btn.disabled = true;
  try {
    const res = await api("/api/themes/favorite", { method: "POST", body: JSON.stringify({ id: t.id }) });
    const favs = Array.isArray(res.favorites) ? res.favorites : [];
    favoriteThemes = new Set(favs);
    favoriteSig = [...favoriteThemes].sort().join(",");
    const nowFav = favoriteThemes.has(t.id);
    toast(nowFav ? `★ В избранном: ${t.title}` : `Убрано из избранного: ${t.title}`);
    if (currentCat === "fav") {
      renderThemesGrid();
    } else {
      updateFavButtonState(btn, t);
    }
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}

function renderThemesGrid() {
  const grid = $("themesGrid");
  grid.replaceChildren();
  const q = themeQuery.trim().toLowerCase();
  const list = themesCache.filter((t) => {
    const catOk = currentCat === "all"
      ? true
      : currentCat === "fav"
        ? favoriteThemes.has(t.id)
        : t.category === currentCat;
    if (!catOk) return false;
    if (!q) return true;
    const hay = `${t.title || ""} ${t.id || ""} ${t.category || ""} ${t.emoji || ""}`.toLowerCase();
    return hay.includes(q);
  });
  const total = themesCache.length;
  const filtered = currentCat !== "all" || q.length > 0;
  if ($("themeCount")) $("themeCount").textContent = filtered ? `${list.length} / ${total}` : String(total);
  if (list.length === 0) {
    const empty = document.createElement("div");
    empty.className = "themes-empty";
    empty.textContent = currentCat === "fav" && !q
      ? "В избранном пока пусто — нажмите ☆ на любой теме"
      : "Темы не найдены — попробуйте другой запрос";
    grid.appendChild(empty);
    return;
  }
  for (const t of list) {
    const card = document.createElement("div");
    card.className = "theme-card";
    card.dataset.id = t.id;
    card.classList.toggle("active", Boolean(activeThemeId) && t.id === activeThemeId);

    const applyBtn = document.createElement("button");
    applyBtn.type = "button";
    applyBtn.className = "theme-apply";
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    drawMatrix(cv, t.thumb);
    const label = document.createElement("span");
    label.textContent = `${t.emoji} ${t.title}`;
    applyBtn.append(cv, label);
    applyBtn.onclick = () => applyTheme(t);

    const favBtn = document.createElement("button");
    favBtn.type = "button";
    favBtn.className = "theme-fav-btn";
    favBtn.dataset.id = t.id;
    updateFavButtonState(favBtn, t);
    favBtn.onclick = (e) => {
      e.stopPropagation();
      toggleThemeFavorite(t, favBtn);
    };

    card.append(applyBtn, favBtn);
    grid.appendChild(card);
  }
}

async function loadThemes() {
  const data = await api("/api/themes");
  themesCache = data.themes || [];
  renderThemesGrid();
}

let savedDiscoverMap = new Map();

async function loadMedia() {
  const data = await api("/api/media");
  const grid = $("mediaGrid");
  const items = data.items || [];
  savedDiscoverMap = new Map();
  for (const item of items) {
    if (item.source_key) savedDiscoverMap.set(String(item.source_key), String(item.id));
  }
  grid.replaceChildren();
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "media-card";
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    drawMatrix(cv, item.thumb);
    const name = document.createElement("div");
    name.className = "media-name";
    name.textContent = `${item.name} (${item.frame_count}к)`;
    const actions = document.createElement("div");
    actions.className = "media-actions";

    const play = document.createElement("button");
    play.type = "button";
    play.className = "btn btn-soft";
    play.textContent = "▶";
    play.title = "Показать";
    play.setAttribute("aria-label", `Показать ${item.name}`);
    play.onclick = async () => {
      try {
        await api(`/api/media/${item.id}/play`, { method: "POST" });
        toast(`Показываю: ${item.name}`);
        refreshStatus();
      } catch (e) {
        toast(e.message || "Не удалось показать GIF");
      }
    };

    const pl = document.createElement("button");
    pl.type = "button";
    pl.className = item.in_playlist ? "btn btn-accent" : "btn btn-ghost";
    pl.textContent = item.in_playlist ? "★" : "☆";
    pl.title = item.in_playlist ? "Убрать из плейлиста" : "В плейлист";
    pl.setAttribute("aria-label", item.in_playlist ? `Убрать ${item.name} из плейлиста` : `Добавить ${item.name} в плейлист`);
    pl.onclick = async () => {
      try {
        await api(`/api/media/${item.id}/playlist`, { method: "POST", body: JSON.stringify({ in_playlist: !item.in_playlist }) });
        await loadMedia();
      } catch (e) {
        toast(e.message || "Не удалось обновить плейлист");
      }
    };

    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn btn-danger";
    del.textContent = "🗑";
    del.title = "Удалить";
    del.setAttribute("aria-label", `Удалить ${item.name}`);
    del.onclick = async () => {
      del.disabled = true;
      try {
        await api(`/api/media/${item.id}`, { method: "DELETE" });
        toast(`Удалено: ${item.name}`);
        await loadMedia();
        await refreshStatus();
      } catch (e) {
        toast(e.message || "Не удалось удалить GIF");
        del.disabled = false;
      }
    };

    actions.append(play, pl, del);
    card.append(cv, name, actions);
    grid.appendChild(card);
  }
  syncDiscoverSavedButtons();
}

let initializedSettings = false;
async function refreshStatus() {
  try {
    const st = await api("/api/status");
    const pill = $("connPill");
    const ble = st.ble || {};
    pill.className = "pill " + (ble.state === "connected" ? "pill-ok" : ble.state === "error" ? "pill-err" : "pill-wait");
    pill.title = ble.message || ble.device_name || "";
    $("connText").textContent = ble.state === "connected"
      ? `${ble.device_name || "DitooPro-Light"} (${ble.firmware ? "FW " + ble.firmware : "BLE"})`
      : (ble.message || "Не подключено");

    const w = st.weather || {};
    $("weatherBadge").textContent = w.ok && w.temp_c !== null
      ? `${w.city}: ${Math.round(w.temp_c)}°C, ${w.description}`
      : `${w.city || "Город"}: ${w.description || "нет данных"}`;

    if (st.preview && st.preview.length > 0) {
      const sig = JSON.stringify(st.preview);
      if (sig !== previewSig) {
        previewSig = sig;
        setPreview(st.preview, st.preview_delay_ms);
      }
    }

    const s = st.settings || {};
    if (st.version) $("verBadge").textContent = `v${st.version}`;
    if ($("autostartToggle") && typeof st.autostart === "boolean") $("autostartToggle").checked = st.autostart;
    if (!initializedSettings) {
      $("brightnessRange").value = st.effective_brightness || s.brightness || 70;
      $("brightnessVal").textContent = `${$("brightnessRange").value}%`;
      $("autoBright").checked = !!s.auto_brightness;
      $("dayBr").value = s.day_brightness ?? 75;
      $("eveBr").value = s.evening_brightness ?? 40;
      $("nightBr").value = s.night_brightness ?? 15;
      $("cityInput").value = s.city || "Петрозаводск";
      $("plInterval").value = s.playlist_interval_sec ?? 45;
      initializedSettings = true;
    }

    activeThemeId = s.active_mode === "theme" ? (s.active_id || "") : "";
    const nextActiveSig = `${s.active_mode || ""}:${s.active_id || ""}`;
    const labelEl = $("activeLabel");
    if (labelEl && (labelEl.textContent === "Подключение…" || nextActiveSig !== lastActiveSig)) {
      const wasInitial = labelEl.textContent === "Подключение…";
      lastActiveSig = nextActiveSig;
      if (wasInitial || ["theme", "theme_mix", "playlist", "weather", "clock"].includes(s.active_mode)) {
        labelEl.textContent = describeActiveState(s);
      }
    }
    if (Array.isArray(s.favorite_themes)) {
      const nextSig = [...new Set(s.favorite_themes)].sort().join(",");
      if (nextSig !== favoriteSig) {
        favoriteSig = nextSig;
        favoriteThemes = new Set(s.favorite_themes);
        if (currentCat === "fav") {
          renderThemesGrid();
        } else {
          syncThemeFavoriteButtons();
        }
      }
    }
    syncThemeActiveCards();
  } catch (e) {
    $("connPill").className = "pill pill-err";
    $("connText").textContent = "Сервер недоступен";
  }
}

async function saveSettings() {
  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      city: $("cityInput").value.trim() || "Петрозаводск",
      auto_brightness: $("autoBright").checked,
      day_brightness: Number($("dayBr").value),
      evening_brightness: Number($("eveBr").value),
      night_brightness: Number($("nightBr").value),
      playlist_interval_sec: Number($("plInterval").value),
    }),
  });
  toast("Настройки сохранены");
  refreshStatus();
}

async function uploadFile(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("play", "1");
  toast("Конвертирую в 16×16…");
  try {
    const res = await api("/api/media", { method: "POST", body: fd });
    toast(`Загружено: ${res.item.name}`);
    await loadMedia();
    refreshStatus();
  } catch (e) { toast(e.message); }
}

function wireEvents() {
  let brTimer = null;
  $("brightnessRange").oninput = () => {
    const v = Number($("brightnessRange").value);
    $("brightnessVal").textContent = `${v}%`;
    clearTimeout(brTimer);
    brTimer = setTimeout(() => api("/api/controls", { method: "POST", body: JSON.stringify({ action: "brightness", value: v }) }), 140);
  };
  ["autoBright", "dayBr", "eveBr", "nightBr", "plInterval"].forEach((id) => {
    $(id).onchange = saveSettings;
  });
  $("saveCityBtn").onclick = saveSettings;
  $("sendTextBtn").onclick = async () => {
    const text = $("marqueeText").value.trim();
    if (!text) return toast("Введите текст");
    await api("/api/text", { method: "POST", body: JSON.stringify({ text, color: $("marqueeColor").value }) });
    $("activeLabel").textContent = `✍️ ${text}`;
    toast("Бегущая строка отправлена");
    refreshStatus();
  };
  $("nightlightBtn").onclick = async () => {
    await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "nightlight", color: $("nightColor").value, brightness: Number($("brightnessRange").value) }) });
    toast("Включён ночник");
  };
  $("weatherSceneBtn").onclick = async () => {
    await api("/api/weather", { method: "POST" });
    $("activeLabel").textContent = "🌤️ Сцена по погоде";
    toast("Включена сцена по погоде");
    refreshStatus();
  };
  $("themeMixBtn").onclick = async () => {
    await api("/api/themes/mix", { method: "POST" });
    $("activeLabel").textContent = "🔀 Микс живых тем";
    toast("Микс всех живых тем запущен!");
    refreshStatus();
  };
  const themeSearch = $("themeSearch");
  if (themeSearch) {
    themeSearch.oninput = () => {
      themeQuery = themeSearch.value;
      renderThemesGrid();
    };
  }
  const randomBtn = $("randomThemeBtn");
  if (randomBtn) {
    randomBtn.onclick = () => {
      if (!themesCache.length) return toast("Темы ещё не загружены");
      const pool = themesCache.length > 1
        ? themesCache.filter((t) => t.id !== activeThemeId)
        : themesCache;
      const pick = pool[Math.floor(Math.random() * pool.length)];
      if (pick) applyTheme(pick);
    };
  }
  document.querySelectorAll("#themeTabs .tab-btn").forEach((btn) => {
    btn.onclick = () => {
      currentCat = btn.dataset.cat;
      document.querySelectorAll("#themeTabs .tab-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderThemesGrid();
    };
  });
  $("startPlaylistBtn").onclick = async () => {
    await saveSettings();
    await api("/api/playlist/start", { method: "POST" });
    $("activeLabel").textContent = "▶ Плейлист";
    toast("Плейлист запущен");
    refreshStatus();
  };
  document.querySelectorAll("[data-action]").forEach((btn) => {
    btn.onclick = async () => {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: btn.dataset.action, value: "next" }) });
      toast("Готово");
      refreshStatus();
    };
  });
  document.querySelectorAll("[data-viz]").forEach((btn) => {
    btn.onclick = async () => {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "visualizer", index: Number(btn.dataset.viz) }) });
      toast("Эквалайзер включён");
    };
  });
  document.querySelectorAll("[data-timer]").forEach((btn) => {
    btn.onclick = async () => {
      const m = Number(btn.dataset.timer);
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "countdown", minutes: m, on: m > 0 }) });
      toast(m > 0 ? `Таймер на ${m} мин` : "Таймер остановлен");
    };
  });
  document.querySelectorAll("[data-clock]").forEach((btn) => {
    btn.onclick = async () => {
      const style = btn.dataset.clock;
      await api("/api/clock", { method: "POST", body: JSON.stringify({ style, native_index: 0, color: "#ff99cc" }) });
      $("activeLabel").textContent = btn.textContent;
      toast(`Часы: ${btn.textContent}`);
      refreshStatus();
    };
  });
  const dz = $("dropZone");
  $("fileInput").onchange = (e) => uploadFile(e.target.files[0]);
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); uploadFile(e.dataTransfer.files[0]); };
}

async function checkUpdates(force = false) {
  try {
    const info = await api(`/api/update/check${force ? "?force=1" : ""}`);
    if (info.update_available) {
      $("updateBanner").hidden = false;
      $("updateTitle").textContent = `✨ Доступно обновление v${info.latest_version} (сейчас v${info.current_version})`;
      $("updateNotes").textContent = (info.notes || "Улучшения и исправления").slice(0, 260);
      $("updateStatus").textContent = `Есть v${info.latest_version}`;
    } else if (info.ok) {
      $("updateBanner").hidden = true;
      $("updateStatus").textContent = `У вас актуальная версия v${info.current_version}`;
    } else {
      $("updateStatus").textContent = info.error || "Проверка недоступна";
    }
    if (force) toast(info.update_available ? `Найдена v${info.latest_version}!` : (info.ok ? "Обновлений пока нет" : (info.error || "Нет связи с GitHub")));
  } catch (e) {
    $("updateStatus").textContent = "Ошибка проверки";
  }
}

async function applyUpdate() {
  $("applyUpdateBtn").disabled = true;
  $("applyUpdateBtn").textContent = "Обновляю…";
  try {
    const res = await api("/api/update/apply", { method: "POST" });
    const oldInst = res.old_instance_id || "";
    toast("Устанавливаю обновление, перезагрузка через несколько секунд…", 10000);
    let tries = 0;
    const poll = setInterval(async () => {
      tries += 1;
      try {
        const r = await fetch("/api/health", { cache: "no-store" });
        if (r.ok) {
          const data = await r.json();
          if (data.ready && (!oldInst || data.instance_id !== oldInst)) {
            clearInterval(poll);
            location.reload();
          }
        }
      } catch {}
      if (tries > 40) {
        clearInterval(poll);
        toast("Не дождался перезапуска — обновите страницу вручную");
      }
    }, 1000);
  } catch (e) {
    toast(e.message);
    $("applyUpdateBtn").disabled = false;
    $("applyUpdateBtn").textContent = "Обновить";
  }
}

function initPainter() {
  const cv = $("paintCanvas");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  const px = new Array(256).fill("#000000");
  let drawing = false;
  let color = "#ff80bd";
  const swatches = ["#ff80bd", "#ff4d6d", "#ff9e44", "#ffe066", "#7debd8", "#5cd6ff", "#9b87ff", "#ffffff", "#000000"];
  const palRow = $("paintPalette");
  swatches.forEach((c) => {
    const b = document.createElement("button");
    b.className = "swatch";
    b.style.background = c;
    b.onclick = () => { color = c; $("paintColor").value = c; };
    palRow.appendChild(b);
  });
  const redraw = () => {
    drawMatrix(cv, px);
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    for (let i = 0; i <= 16; i++) {
      const p = i * (cv.width / 16);
      ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, cv.height); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(cv.width, p); ctx.stroke();
    }
  };
  const paintAt = (e) => {
    const rect = cv.getBoundingClientRect();
    const x = Math.floor(((e.clientX - rect.left) / rect.width) * 16);
    const y = Math.floor(((e.clientY - rect.top) / rect.height) * 16);
    if (x >= 0 && x < 16 && y >= 0 && y < 16) {
      px[y * 16 + x] = color;
      redraw();
    }
  };
  cv.onpointerdown = (e) => { drawing = true; paintAt(e); };
  cv.onpointermove = (e) => { if (drawing) paintAt(e); };
  window.addEventListener("pointerup", () => { drawing = false; });
  $("paintColor").oninput = (e) => { color = e.target.value; };
  $("paintEraserBtn").onclick = () => { color = "#000000"; $("paintColor").value = "#000000"; };
  $("paintFillBtn").onclick = () => { px.fill(color); redraw(); };
  $("paintClearBtn").onclick = () => { px.fill("#000000"); redraw(); };
  const submitPaint = async (save) => {
    const res = await api("/api/paint", { method: "POST", body: JSON.stringify({ pixels: px, save, name: $("paintName").value.trim() || "рисунок" }) });
    setPreview([px.slice()], 500);
    $("activeLabel").textContent = "🎨 Мой рисунок";
    toast(save ? "Сохранено и показано на колонке!" : "Рисунок отправлен на колонку!");
    if (save && res.item) loadMedia();
  };
  $("paintSendBtn").onclick = () => submitPaint(false);
  $("paintSaveBtn").onclick = () => submitPaint(true);
  redraw();
}

async function fetchDiagnostics(download = false) {
  const res = await api("/api/diagnostics");
  const report = res.report || "";
  if (download) {
    const blob = new Blob([report], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `ditoo-diagnostics-v${res.version || "1.0"}.txt`;
    a.click();
    toast("Отчёт сохранён — отправьте его в @Divolesyabot");
    return;
  }
  try {
    await navigator.clipboard.writeText(report);
    toast("Диагностика скопирована — вставьте в @Divolesyabot");
  } catch {
    toast("Не удалось скопировать — нажмите «Скачать отчёт»");
  }
}

function initHardware() {
  const games = [
    "Pixel Slot", "Pixel Dice", "Magic 8 Box", "Astro Battle", "Flappy Wings",
    "Pixel Snake", "Pixel Race", "Block Eliminator", "PixelFrog", "Gomoku",
    "Pixel Match", "Pixel Crush", "Pixel Fighter", "Pixel Bee", "Pixel Battle",
  ];
  const nc = $("nativeClockSel");
  if (nc) for (let i = 0; i <= 18; i++) nc.add(new Option(`Стиль #${i}`, String(i)));
  const vs = $("vizSel");
  if (vs) for (let i = 0; i <= 11; i++) vs.add(new Option(`Визуал #${i}`, String(i)));
  const vj = $("vjSel");
  if (vj) for (let i = 0; i <= 15; i++) vj.add(new Option(`VJ #${i}`, String(i)));
  const ss = $("sleepSoundSel");
  if (ss) {
    ss.add(new Option("Без звука", "0"));
    for (let i = 1; i <= 24; i++) ss.add(new Option(`Звук сна #${i}`, String(i)));
  }
  const gs = $("gameSel");
  if (gs) games.forEach((g, i) => gs.add(new Option(g, String(i + 1))));

  if ($("urlMediaBtn")) {
    $("urlMediaBtn").onclick = async () => {
      const url = $("urlMediaInput").value.trim();
      if (!url) return toast("Вставьте https:// ссылку");
      toast("Скачиваю и конвертирую…");
      try {
        const res = await api("/api/media/url", { method: "POST", body: JSON.stringify({ url, play: true }) });
        toast(`Добавлено: ${res.item.name}`);
        $("urlMediaInput").value = "";
        await loadMedia();
        refreshStatus();
      } catch (e) { toast(e.message); }
    };
  }
  document.querySelectorAll("[data-slot-show]").forEach((b) => {
    b.onclick = async () => {
      await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "show", slot: Number(b.dataset.slotShow) }) });
      toast(`Показан слот ${Number(b.dataset.slotShow) + 1}`);
    };
  });
  document.querySelectorAll("[data-hw]").forEach((b) => {
    b.onclick = async () => {
      const kind = b.dataset.hw;
      try {
        await api("/api/hardware", { method: "POST", body: JSON.stringify({ kind }) });
        $("activeLabel").textContent = b.textContent;
        toast(kind === "cloud_channel" ? "Включены родные гифки колонки (Cloud)" : "Открыты твои слоты (Custom)");
        refreshStatus();
      } catch (e) { toast(e.message); }
    };
  });
  document.querySelectorAll("[data-slot-save]").forEach((b) => {
    b.onclick = async () => {
      const n = Number(b.dataset.slotSave) + 1;
      if (!confirm(`Перезаписать слот памяти ${n} на колонке? Старая гифка в этом слоте заменится.`)) return;
      toast("Сохраняю в память колонки…");
      try {
        await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "save", slot: Number(b.dataset.slotSave) }) });
        toast(`Сохранено в слот ${n}!`);
      } catch (e) { toast(e.message); }
    };
  });
  if ($("nativeClockBtn")) $("nativeClockBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "native_clock", index: Number(nc.value), color: "#ff99cc" }) }).then(() => toast(`Встроенные часы #${nc.value}`));
  if ($("vizBtn")) $("vizBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "visualizer", index: Number(vs.value) }) }).then(() => toast(`Эквалайзер #${vs.value}`));
  if ($("vjBtn")) $("vjBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "vj", index: Number(vj.value) }) }).then(() => toast(`VJ #${vj.value}`));
  if ($("sleepStartBtn")) $("sleepStartBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "sleep_aid", sound_mode: Number(ss.value), minutes: 30, on: true }) }).then(() => toast("Режим сна включён (30 мин)"));
  if ($("sleepStopBtn")) $("sleepStopBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "sleep_aid", sound_mode: 0, minutes: 30, on: false }) }).then(() => toast("Режим сна выключен"));
  if ($("gameStartBtn")) $("gameStartBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "game", id: Number(gs.value) }) }).then(() => toast(`Игра: ${games[Number(gs.value) - 1]}`));
  if ($("gameExitBtn")) $("gameExitBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "game", id: 0 }) }).then(() => toast("Выход из игры"));
}

const DISCOVER_LIMIT = 18;
let discoverCat = "all";
let discoverQuery = "";
let discoverTotal = 0;
let discoverLoaded = 0;
let discoverOffline = false;
let discoverReqId = 0;
let discoverDebounce = null;

function safePreviewUrl(url) {
  const raw = String(url || "").trim();
  if (/^https?:\/\//i.test(raw) || raw.startsWith("/")) return raw;
  return "";
}

function formatDiscoverSource(src) {
  const s = String(src || "").toLowerCase();
  if (s.includes("noto")) return { label: "Noto", isPixel: false };
  if (s.includes("pixel") || s.includes("moon") || s.includes("github") || s.includes("curated")) {
    return { label: "Pixel", isPixel: true };
  }
  return { label: src ? String(src).slice(0, 12) : "GIF", isPixel: false };
}

function renderDiscoverStatus(text, isOffline = false) {
  const el = $("discoverStatus");
  if (!el) return;
  el.replaceChildren();
  const span = document.createElement("span");
  span.textContent = text;
  el.appendChild(span);
  if (isOffline) {
    const badge = document.createElement("span");
    badge.className = "offline-badge";
    badge.textContent = "офлайн-каталог";
    el.appendChild(badge);
  }
}

async function installDiscoverItem(item, play, btn, siblingBtn) {
  const origText = btn.textContent;
  btn.disabled = true;
  if (siblingBtn) siblingBtn.disabled = true;
  btn.textContent = "…";
  try {
    const res = await api("/api/discover/install", {
      method: "POST",
      body: JSON.stringify({
        url: item.url,
        title: item.title || "GIF",
        source_key: item.id || "",
        play: Boolean(play),
      }),
    });
    const savedName = res.item?.name || item.title || "GIF";
    if (play) {
      $("activeLabel").textContent = `✨ ${savedName}`;
      toast(res.sent === false ? `Сохранено: ${savedName} (колонка не в сети)` : `Показываю: ${savedName}`);
    } else {
      toast(`Сохранено в «Свои GIF»: ${savedName}`);
    }
    await loadMedia();
    await refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось загрузить GIF");
  } finally {
    btn.textContent = origText;
    btn.disabled = false;
    if (siblingBtn) siblingBtn.disabled = false;
  }
}
function setDiscoverSecondaryBtn(btn, item, playBtn) {
  const savedId = savedDiscoverMap.get(String(item.id || ""));
  const label = item.title || "GIF";
  if (savedId) {
    btn.className = "btn btn-danger discover-save";
    btn.textContent = "🗑";
    btn.title = "Удалить из «Свои GIF»";
    btn.setAttribute("aria-label", `Удалить ${label} из Свои GIF`);
    btn.onclick = () => deleteDiscoverItem(savedId, item, btn, playBtn);
  } else {
    btn.className = "btn btn-soft discover-save";
    btn.textContent = "💾";
    btn.title = "Сохранить в «Свои GIF»";
    btn.setAttribute("aria-label", `Сохранить ${label} в Свои GIF`);
    btn.onclick = () => installDiscoverItem(item, false, btn, playBtn);
  }
}

function syncDiscoverSavedButtons() {
  document.querySelectorAll("#discoverGrid .discover-card").forEach((card) => {
    const srcKey = card.dataset.sourceKey || "";
    const saveBtn = card.querySelector(".discover-save");
    const playBtn = card.querySelector(".discover-play");
    if (!srcKey || !saveBtn || !card._discoverItem) return;
    setDiscoverSecondaryBtn(saveBtn, card._discoverItem, playBtn);
  });
}

async function deleteDiscoverItem(mediaId, item, btn, siblingBtn) {
  const origText = btn.textContent;
  btn.disabled = true;
  if (siblingBtn) siblingBtn.disabled = true;
  btn.textContent = "…";
  try {
    await api(`/api/media/${encodeURIComponent(mediaId)}`, { method: "DELETE" });
    toast(`Удалено из «Свои GIF»: ${item.title || "GIF"}`);
    await loadMedia();
    await refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось удалить GIF");
    btn.textContent = origText;
  } finally {
    btn.disabled = false;
    if (siblingBtn) siblingBtn.disabled = false;
  }
}

function createDiscoverCard(item) {
  const card = document.createElement("article");
  card.className = "discover-card";
  card.dataset.sourceKey = String(item.id || "");
  card._discoverItem = item;

  const preview = document.createElement("div");
  preview.className = "discover-preview";
  const url = safePreviewUrl(item.url);
  const showFallback = () => {
    if (preview.querySelector(".discover-fallback")) return;
    const fb = document.createElement("span");
    fb.className = "discover-fallback";
    fb.setAttribute("aria-hidden", "true");
    fb.textContent = "✨";
    preview.appendChild(fb);
  };
  if (url) {
    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 72;
    img.height = 72;
    img.referrerPolicy = "no-referrer";
    img.alt = item.title ? String(item.title) : "GIF";
    img.onerror = () => {
      img.hidden = true;
      showFallback();
    };
    img.src = url;
    preview.appendChild(img);
  } else {
    showFallback();
  }

  const title = document.createElement("div");
  title.className = "discover-title";
  title.textContent = item.title || "GIF";

  const meta = document.createElement("div");
  meta.className = "discover-meta";
  const srcInfo = formatDiscoverSource(item.source);
  const badge = document.createElement("span");
  badge.className = srcInfo.isPixel ? "discover-source is-pixel" : "discover-source";
  badge.textContent = srcInfo.label;
  meta.appendChild(badge);

  const actions = document.createElement("div");
  actions.className = "discover-actions";

  const playBtn = document.createElement("button");
  playBtn.type = "button";
  playBtn.className = "btn btn-accent discover-play";
  playBtn.textContent = "▶ Показать";
  playBtn.setAttribute("aria-label", `Показать ${item.title || "GIF"} на колонке`);

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  setDiscoverSecondaryBtn(saveBtn, item, playBtn);

  playBtn.onclick = () => installDiscoverItem(item, true, playBtn, saveBtn);

  actions.append(playBtn, saveBtn);
  card.append(preview, title, meta, actions);
  return card;
}

async function loadDiscover({ append = false } = {}) {
  const grid = $("discoverGrid");
  const moreBtn = $("discoverMoreBtn");
  if (!grid) return;
  const reqId = ++discoverReqId;
  const offset = append ? discoverLoaded : 0;
  if (moreBtn) {
    moreBtn.disabled = true;
    if (!append) moreBtn.hidden = true;
  }
  renderDiscoverStatus(append ? "Подгружаю ещё…" : "Загрузка каталога…", false);
  const params = new URLSearchParams({
    q: discoverQuery.trim(),
    cat: discoverCat,
    offset: String(offset),
    limit: String(DISCOVER_LIMIT),
  });
  try {
    const data = await api(`/api/discover?${params.toString()}`);
    if (reqId !== discoverReqId) return;
    const items = Array.isArray(data.items) ? data.items : [];
    discoverTotal = Number(data.total || 0);
    discoverOffline = Boolean(data.offline);
    if (!append) {
      grid.replaceChildren();
      discoverLoaded = 0;
    }
    const baseOffset = typeof data.offset === "number" ? data.offset : offset;
    for (const item of items) grid.appendChild(createDiscoverCard(item));
    discoverLoaded = baseOffset + items.length;
    if (discoverLoaded === 0) {
      const empty = document.createElement("div");
      empty.className = "discover-empty";
      empty.textContent = "Ничего не найдено — попробуйте другое слово или категорию";
      grid.appendChild(empty);
      renderDiscoverStatus("Найдено: 0", discoverOffline);
    } else {
      renderDiscoverStatus(`Найдено: ${discoverTotal} · показано ${discoverLoaded}`, discoverOffline);
    }
    if (moreBtn) {
      moreBtn.hidden = discoverLoaded >= discoverTotal;
      moreBtn.disabled = false;
    }
  } catch (e) {
    if (reqId !== discoverReqId) return;
    if (!append) {
      grid.replaceChildren();
      const empty = document.createElement("div");
      empty.className = "discover-empty";
      empty.textContent = "Каталог временно недоступен — можно вставить https:// ссылку ниже";
      grid.appendChild(empty);
    }
    renderDiscoverStatus(`Ошибка: ${e.message || "нет связи"}`, false);
    if (moreBtn) {
      moreBtn.disabled = false;
      moreBtn.hidden = discoverLoaded >= discoverTotal;
    }
  }
}

function initDiscover() {
  const input = $("discoverSearch");
  const btn = $("discoverBtn");
  const moreBtn = $("discoverMoreBtn");
  const runSearch = () => {
    clearTimeout(discoverDebounce);
    discoverQuery = input ? input.value : "";
    loadDiscover({ append: false });
  };
  if (input) {
    input.oninput = () => {
      clearTimeout(discoverDebounce);
      discoverDebounce = setTimeout(() => {
        discoverQuery = input.value;
        loadDiscover({ append: false });
      }, 300);
    };
    input.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runSearch();
      }
    };
  }
  if (btn) btn.onclick = runSearch;
  if (moreBtn) moreBtn.onclick = () => loadDiscover({ append: true });
  document.querySelectorAll("#discoverCats .tab-btn").forEach((chip) => {
    chip.onclick = () => {
      discoverCat = chip.dataset.dcat || "all";
      document.querySelectorAll("#discoverCats .tab-btn").forEach((b) => {
        const active = b === chip;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      loadDiscover({ append: false });
    };
  });
}

(async () => {
  wireEvents();
  initPainter();
  initHardware();
  initDiscover();
  $("checkUpdateBtn").onclick = () => checkUpdates(true);
  $("applyUpdateBtn").onclick = applyUpdate;
  $("copyDiagBtn").onclick = () => fetchDiagnostics(false);
  $("downloadDiagBtn").onclick = () => fetchDiagnostics(true);
  if ($("autostartToggle")) {
    $("autostartToggle").onchange = async (e) => {
      try {
        const res = await api("/api/autostart", { method: "POST", body: JSON.stringify({ enabled: e.target.checked }) });
        toast(res.autostart ? "Автозапуск с Windows включён!" : "Автозапуск выключен");
      } catch (err) {
        toast(err.message);
        e.target.checked = !e.target.checked;
      }
    };
  }
  await loadThemes();
  await loadMedia();
  await refreshStatus();
  loadDiscover({ append: false });
  checkUpdates(false);
  setInterval(refreshStatus, 3000);
})();
